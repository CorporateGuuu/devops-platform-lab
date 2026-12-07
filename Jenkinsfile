// Declarative pipeline for the aggregate build.
// Build once, scan, push one immutable image per service, then promote the SAME
// image through environments; only the Helm values change per environment.

pipeline {
  agent {
    kubernetes {
      // Build agents run as pods, so capacity scales with load instead of a fixed pool.
      yaml '''
        apiVersion: v1
        kind: Pod
        spec:
          containers:
            - name: maven
              image: maven:3.9-eclipse-temurin-21
              command: ["sleep"]
              args: ["infinity"]
              volumeMounts:
                - name: m2-cache
                  mountPath: /root/.m2/repository
            - name: kaniko
              image: gcr.io/kaniko-project/executor:v1.23.2-debug
              command: ["sleep"]
              args: ["infinity"]
              volumeMounts:
                - name: registry-creds
                  mountPath: /kaniko/.docker
            - name: trivy
              image: aquasec/trivy:0.57.1
              command: ["sleep"]
              args: ["infinity"]
            - name: helm
              image: alpine/k8s:1.31.2
              command: ["sleep"]
              args: ["infinity"]
          volumes:
            - name: m2-cache
              persistentVolumeClaim:
                claimName: maven-repo-cache
            - name: registry-creds
              secret:
                secretName: registry-push-creds
                items:
                  - key: .dockerconfigjson
                    path: config.json
      '''
    }
  }

  options {
    timestamps()
    timeout(time: 30, unit: 'MINUTES')
    disableConcurrentBuilds()
    buildDiscarder(logRotator(numToKeepStr: '30'))
  }

  environment {
    REGISTRY   = 'ghcr.io/corporateguuu'
    SERVICES   = 'catalog-service orchestrator-service'
    // On the disconnected side this settings file mirrors every repo to the internal Nexus.
    MAVEN_ARGS = '-B -ntp -s airgap/maven/settings-airgap.xml'
  }

  stages {
    stage('Build & unit test') {
      steps {
        container('maven') {
          script {
            env.IMAGE_TAG = sh(script: 'git rev-parse --short=12 HEAD', returnStdout: true).trim()
            // Pull requests only rebuild what changed (+ upstream deps); main always builds everything.
            def modules = env.CHANGE_ID ? sh(script: 'scripts/changed-modules.sh origin/main', returnStdout: true).trim() : 'ALL'
            if (modules == 'ALL' || modules == '') {
              sh "mvn ${MAVEN_ARGS} verify"
            } else {
              sh "mvn ${MAVEN_ARGS} -pl ${modules} -am verify"
            }
          }
        }
      }
      post {
        always { junit allowEmptyResults: true, testResults: '**/target/surefire-reports/*.xml' }
      }
    }

    stage('Security scans') {
      parallel {
        stage('Dependencies (SCA)') {
          steps {
            container('trivy') {
              sh 'trivy fs --scanners vuln --severity HIGH,CRITICAL --exit-code 1 --skip-dirs airgap .'
            }
          }
        }
        stage('Secrets') {
          steps {
            container('trivy') {
              sh 'trivy fs --scanners secret --exit-code 1 .'
            }
          }
        }
        stage('Helm / IaC config') {
          steps {
            container('helm') {
              sh 'helm lint deploy/helm/platform-service'
            }
            container('trivy') {
              sh 'trivy config --severity HIGH,CRITICAL --exit-code 1 deploy/ infra/terraform/'
            }
          }
        }
      }
    }

    stage('Images') {
      when { branch 'main' }
      steps {
        script {
          // Kaniko builds images inside a pod without a Docker daemon (no privileged containers).
          for (svc in env.SERVICES.split(' ')) {
            container('kaniko') {
              sh "/kaniko/executor --context ${env.WORKSPACE} --build-arg MODULE=${svc} --destination ${REGISTRY}/${svc}:${IMAGE_TAG} --cache=true"
            }
            container('trivy') {
              // Gate: an image with a critical CVE never gets deployed.
              sh "trivy image --severity CRITICAL --exit-code 1 ${REGISTRY}/${svc}:${IMAGE_TAG}"
            }
          }
        }
      }
    }

    stage('Deploy dev') {
      when { branch 'main' }
      steps {
        container('helm') {
          script {
            for (svc in env.SERVICES.split(' ')) {
              // --atomic rolls back automatically if the pods never become ready.
              sh """
                helm upgrade --install ${svc} deploy/helm/platform-service \
                  --namespace dev --create-namespace \
                  -f deploy/environments/dev/${svc}.yaml \
                  --set image.registry=${REGISTRY} --set image.tag=${IMAGE_TAG} \
                  --atomic --timeout 5m --wait
              """
            }
          }
        }
      }
    }

    stage('Promote to prod') {
      when { branch 'main' }
      steps {
        input message: "Promote ${env.IMAGE_TAG} to prod?", ok: 'Deploy'
        container('helm') {
          script {
            for (svc in env.SERVICES.split(' ')) {
              sh """
                helm upgrade --install ${svc} deploy/helm/platform-service \
                  --namespace prod \
                  -f deploy/environments/prod/${svc}.yaml \
                  --set image.registry=${REGISTRY} --set image.tag=${IMAGE_TAG} \
                  --atomic --timeout 10m --wait
              """
            }
          }
        }
      }
    }
  }

  post {
    failure { echo "Build failed. If a deploy failed, Helm already rolled back: check 'helm history <svc> -n <env>'." }
  }
}
