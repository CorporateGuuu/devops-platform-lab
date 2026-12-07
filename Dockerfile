# One Dockerfile for every service. The pipeline builds the jars once with Maven,
# then builds one image per module:
#   docker build --build-arg MODULE=orchestrator-service -t orchestrator-service:<tag> .
#
# REGISTRY lets the same file work on a disconnected network: point it at the
# internal mirror (e.g. nexus.internal:8443/) instead of Docker Hub.
ARG REGISTRY=docker.io/
ARG JRE_IMAGE=eclipse-temurin:21-jre-alpine

# ---- stage 1: split the Spring Boot jar into layers so Docker can cache them ----
FROM ${REGISTRY}${JRE_IMAGE} AS layers
ARG MODULE
WORKDIR /build
COPY ${MODULE}/target/${MODULE}.jar app.jar
RUN java -Djarmode=tools -jar app.jar extract --layers --launcher --destination extracted

# ---- stage 2: minimal runtime, non-root ----
FROM ${REGISTRY}${JRE_IMAGE}
ARG MODULE
LABEL org.opencontainers.image.title="${MODULE}" \
      org.opencontainers.image.source="https://github.com/CorporateGuuu/devops-platform-lab"

RUN addgroup -S -g 10001 app && adduser -S -u 10001 -G app app
WORKDIR /app

# Least-changing layers first: dependencies rarely change, application code changes every build.
COPY --from=layers --chown=app:app /build/extracted/dependencies/ ./
COPY --from=layers --chown=app:app /build/extracted/spring-boot-loader/ ./
COPY --from=layers --chown=app:app /build/extracted/snapshot-dependencies/ ./
COPY --from=layers --chown=app:app /build/extracted/application/ ./

USER 10001
EXPOSE 8080
# Container-aware heap sizing; /tmp is an emptyDir in Kubernetes because the root FS is read-only.
ENV JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=75 -Djava.io.tmpdir=/tmp"
ENTRYPOINT ["java", "org.springframework.boot.loader.launch.JarLauncher"]
