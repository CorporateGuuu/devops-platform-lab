# Security from build to request

Imagine a warehouse. A packing list tells you what arrived. A signed receipt lets you check whether someone changed the list. A safety inspection checks how the box will be stored. A badge decides who can take something out. Each check answers a different question.

On a large program, a library advisory can affect dozens of teams. A machine-readable inventory lets them find affected builds quickly. Shared deployment rules catch risky changes before review turns into a line-by-line hunt. An API can enforce the same access rules for a browser and a batch job.

## Follow one change

1. After Maven tests, `.github/workflows/ci.yml` runs `scripts/sign-build.sh`. CycloneDX writes the aggregate Java software bill of materials (SBOM) to `target/bom.json`. Search it with `jq '.components[] | select(.name=="spring-security-oauth2-jose") | .version' target/bom.json`. Check the version against advisories separately. This inventory excludes the container OS and frontend.
2. The script hashes that inventory and the four service JARs into `target/SHA256SUMS`. Cosign signs the list, verifies the signature, checks each hash and rejects a changed copy. CI saves the list, inventory, signature and public key as `java-build-evidence`. The private key is temporary. Anyone able to replace the whole bundle could substitute a key. The lab skips the transparency log and signs files only. For a release, verify the image digest against an independently trusted signer and retain the transparency evidence.
3. Before deployment, `scripts/check-policy.sh` renders each Helm Deployment and asks Open Policy Agent (OPA) to evaluate `security/deployment.rego`. It checks non-root execution settings, privileges, capabilities and read-only root filesystems. It also checks the prod orchestrator enables JWT. This runs in CI. Direct cluster changes would need an admission controller for enforcement.
4. A client obtains an RS256-signed JWT access token from its OAuth2 authorization server and sends it as a Bearer token. In `orchestrator-service/src/main/java/com/platformlab/orchestrator/ApiSecurity.java`, Spring Security validates the signature, issuer, audience (`orchestrator-service`) and time window including required expiration. A GET on the needs collection or an individual need requires `needs.read`. A POST requires `needs.write`. Only then does `NeedController.java` read or store data.

## Try it

Use JDK 21, Maven 3.9+, Helm 3, OPA 1.4.2, Cosign 2.5.3, jq, OpenSSL and GNU sha256sum. CI includes the Linux binary URLs and checksums.

```bash
mvn -B -ntp verify
scripts/sign-build.sh
scripts/check-policy.sh
mvn -B -ntp -pl orchestrator-service -am -Dtest=ApiSecurityTest -Dsurefire.failIfNoSpecifiedTests=false test
```

The focused test generates keys, signs tokens and sends requests through Spring's actual filter chain using MockMvc. It needs no identity provider. Default local runs and dev remain open for practice. Keep them isolated. To enable checks locally, export JWT_ISSUER and JWT_PUBLIC_KEY (the full PEM public key from your provider), then run the built JAR with `SPRING_PROFILES_ACTIVE=memory,jwt`. Use TLS outside loopback.

`deploy/environments/prod/orchestrator-service.yaml` selects `postgres,jwt`. Before syncing, promote an image built with this code and provision the public settings in the destination namespace using the actual issuer URL and its RSA public key in SubjectPublicKeyInfo PEM format.

```bash
kubectl -n gitops-prod create configmap orchestrator-jwt \
  --from-literal=issuer="$JWT_ISSUER" --from-file=public.pem=public.pem
```

Keep the signing key at the provider. Roll the pods after changing the ConfigMap. This lab pins one public key, so coordinate rotation. Health probes and Prometheus remain readable within network reach. The scopes cover all needs. The requester field is supplied by the client and does not prove ownership. Other services have no JWT gate here.

## What breaks and how to notice

| Signal | First check |
|---|---|
| Signature fails | Stop promotion. Confirm the manifest and trusted public key belong to the expected build. |
| Signature passes but a checksum fails | Look for a rebuilt or changed JAR or inventory. |
| Helm job prints a policy violation | Check the named values file and the rendered pod spec. |
| CreateContainerConfigError | Inspect pod events for a missing ConfigMap or key. A malformed PEM instead fails application startup. |
| HTTP 401 | Check the Bearer header, key rotation, exact issuer, audience and expiration without logging tokens. |
| HTTP 403 | Check the granted scopes against the method. A read token cannot submit a need. |

## Say it in an interview

“In my practice lab I traced one build from its dependency list to a protected API call. I checked that a changed manifest failed signature verification, tested deployment rules against Helm output and used signed tokens to show why a valid reader gets a 403 on a write. For a real release I’d anchor trust in a controlled signing identity and enforce policy at cluster admission too.”
