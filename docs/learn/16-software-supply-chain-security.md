# Milestone 16 — software supply chain security

## Why this matters

Imagine a sealed shipping box. Its tracking number is the immutable image
digest. The packing list is the container SBOM. A signed receipt identifies
the signer and describes which source and inputs produced the box. Before
opening it, compare the receipt with an independently approved order.

Teams use this evidence to prevent accidental mutable-tag promotion, track
dependency exposure, and reject releases built from unexpected source. A
signature alone is not a vulnerability scan or evidence that a build is safe.

## Follow the release

1. Build the real catalog JAR with Maven. In `supply_chain_lab/__main__.py`
   identify the checked-out commit, hash the JAR, resolve the JRE base
   image tag to a digest, and build the image using that exact base. Push
   only to a randomly named local registry published on loopback. Read
   the registry manifest and verify its bytes against its returned digest.
2. Syft inventories the exact image by digest into `sbom.cdx.json`, requiring
   nonempty Maven and Alpine package evidence. This complements Milestone
   8's aggregate Java SBOM. It does not perform CVE scanning.
3. Cosign signs the actual OCI digest and attaches a signed DSSE attestation
   with a SLSA v1 provenance predicate. It records the source revision,
   JAR checksum, resolved base image digest, invocation, builder and SBOM
   checksum. Cosign 2.5.3 uses the legacy in-toto Statement/v0.1 envelope.
   The lab creates separate ephemeral trusted and untrusted keys and keeps
   the private keys outside the report. It does not contact Rekor or obtain
   a keyless certificate.
4. `supply_chain_lab/model.py` checks only output from successful Cosign
   verification using the independently passed lab public key. The release
   gate checks exact subject, source commit, input digests, builder, invocation
   and SBOM hash against the expected build. The JSON report and bundled
   public key alone are not a trustworthy release approval.
5. Negative tests reject an untrusted key, modified SBOM, wrong source
   commit, mutable tag, unsigned tag substitution and malformed Helm
   digest. A second verification proves that the original signed digest
   survives tag substitution. The Helm chart optionally accepts a digest
   instead of a tag; no default environment is changed. The rendered image
   must equal the verified digest. Finally start only that immutable
   image in a disposable hardened Docker container and check HTTP readiness.

## Try it

Requires Python 3.12, JDK 21, Maven, Docker, Helm, Cosign 2.5.3 and Syft 1.31.0.
The CI job downloads and verifies pinned tool checksums. Run from a clean
checkout of this repo:

```bash
python -m unittest discover -s supply_chain_lab/tests -v
mvn -B -ntp -pl catalog-service -am package
mkdir -p supply-evidence
python -m supply_chain_lab --output supply-evidence/rehearsal-01
cat supply-evidence/rehearsal-01/report.json
```

Choose a new output directory. Only the lab's own loopback registry, image
tags and smoke container are used. The report includes the container
SBOM, verified statement, predicate and public lab key; never publish
private signing material. Shared base and registry image caches may remain.

## When verification fails

| Signal | Response |
|---|---|
| Signature absent or wrong key | Stop promotion and check the approved signer and exact digest. |
| Source or input mismatch | Rebuild from approved source and verify the dependency record. |
| SBOM checksum differs | Treat the inventory as altered; regenerate and reattest the actual image. |
| Tag points elsewhere | Do not use the tag to promote; verify the approved digest again. |
| Malformed digest in Helm | Fix values, not the digest gate. |
| Image readiness fails | Investigate the built artifact; signature success is not service health. |

## Boundaries and production design

The registry and ephemeral keys are a controlled rehearsal, not a trusted
production signing infrastructure. Registry HTTP and transparency-log
verification exceptions apply only to this loopback lab. The self-generated
provenance records selected build inputs; it is not hermetic, independently
generated or a claim of certified SLSA Build L2/L3. It does not guarantee a
complete dependency closure, a vulnerability-free image, independent
review, admission enforcement or production deployment. The pre-deployment
Helm gate and live Docker smoke are not Kubernetes admission control.
A real program would use isolated trusted builders, independently governed
trust roots and release approvals, keyless OIDC or controlled signing keys,
transparency or separately managed offline trust, vulnerability management,
registry TLS, immutable release controls and a cluster admission policy that
rejects unsigned or noncompliant workloads.

References: [SLSA v1 provenance](https://slsa.dev/spec/v1.0/provenance),
[Cosign signing containers](https://docs.sigstore.dev/cosign/signing/signing_with_containers/),
[Cosign 2.5.3 command reference](https://github.com/sigstore/cosign/tree/v2.5.3/doc),
[Syft 1.31.0 release](https://github.com/anchore/syft/releases/tag/v1.31.0).

## Interview answer

> I extended JAR signature verification to a real OCI image. After resolving
> the base image digest, I recorded the checked-out source and JAR hash,
> scanned the resulting container with Syft, signed its immutable digest
> and attached SLSA provenance. A release gate cryptographically verifies
> the identity and checks the signed claims, rejects tampering and unsigned
> tag substitution, renders the approved digest into Helm, and starts that
> image for a health check. I would not claim a SLSA level from a
> self-attested lab; production requires a controlled builder, independent
> trust and cluster admission policy.
