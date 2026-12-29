"""Strict policy for cryptographically verified OCI statements.

The caller must verify signatures with an independently trusted public key
before supplying the resulting DSSE payload. JSON alone is not proof.
"""
import base64
import hashlib
import json
import re

REPOSITORY = "https://github.com/CorporateGuuu/devops-platform-lab"
BUILDER = REPOSITORY + "/blob/main/supply_chain_lab/__main__.py"
BUILD_TYPE = REPOSITORY + "#catalog-docker-build-v1"
PREDICATE_TYPE = "https://slsa.dev/provenance/v1"
HEX = re.compile(r"[0-9a-f]{64}")
GIT = re.compile(r"[0-9a-f]{40}")
URI = re.compile(r"127\.0\.0\.1:(\d{1,5})/platform/catalog")


class GateError(ValueError):
    """Missing or inconsistent evidence is a hard release refusal."""


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise GateError(message)


def full_digest(value):
    require(isinstance(value, str) and value.startswith("sha256:") and
            HEX.fullmatch(value[7:]) is not None, "expected immutable sha256 digest")
    return value[7:]


def split_ref(ref):
    require(isinstance(ref, str) and ref.count("@") == 1, "digest reference required; tags are not accepted")
    name, value = ref.split("@")
    m = URI.fullmatch(name)
    require(m is not None and 0 < int(m.group(1)) < 65536, "only the disposable loopback lab registry is accepted")
    return name, full_digest(value)


def sbom_inventory(data):
    try:
        obj = json.loads(data)
        require(obj["bomFormat"] == "CycloneDX", "expected CycloneDX container SBOM")
        components = obj["components"]
        require(isinstance(components, list) and len(components) > 0, "empty SBOM")
        identifiers = [c.get("purl", "") for c in components if isinstance(c, dict)]
        require(any(isinstance(p, str) and p.startswith("pkg:maven/") for p in identifiers),
                "image SBOM lacks Java dependencies")
        require(any(isinstance(p, str) and p.startswith("pkg:apk/") for p in identifiers),
                "image SBOM lacks Alpine packages")
        return len(components)
    except (TypeError, KeyError, json.JSONDecodeError) as exc:
        raise GateError("invalid container SBOM") from exc


def checked_expected(ref, commit, jar_hash, base_digest, sbom, invocation):
    name, digest = split_ref(ref)
    require(isinstance(commit, str) and GIT.fullmatch(commit), "invalid approved source commit")
    require(isinstance(jar_hash, str) and HEX.fullmatch(jar_hash), "invalid approved JAR checksum")
    base = full_digest(base_digest)
    require(isinstance(invocation, str) and re.fullmatch(r"[0-9a-f]{32}", invocation), "invalid invocation ID")
    return {"repository": name, "digest": digest, "commit": commit, "jar": jar_hash,
            "base": base, "sbom": sha256_bytes(sbom), "invocation": invocation,
            "components": sbom_inventory(sbom)}


def predicate(expected):
    return {
        "buildDefinition": {
            "buildType": BUILD_TYPE,
            "externalParameters": {"repository": REPOSITORY, "revision": expected["commit"],
                                   "module": "catalog-service"},
            "resolvedDependencies": [
                {"uri": "git+" + REPOSITORY + "@" + expected["commit"], "digest": {"gitCommit": expected["commit"]}},
                {"name": "catalog-service.jar", "digest": {"sha256": expected["jar"]}},
                {"uri": "pkg:docker/eclipse-temurin@sha256:" + expected["base"], "digest": {"sha256": expected["base"]}},
            ],
        },
        "runDetails": {
            "builder": {"id": BUILDER},
            "metadata": {"invocationId": expected["invocation"]},
            "byproducts": [{"name": "sbom.cdx.json", "digest": {"sha256": expected["sbom"]}}],
        },
    }


def decode_verified_envelope(output):
    """Accept exactly one DSSE envelope emitted by successful Cosign verification."""
    try:
        envelope = json.loads(output)
        require(isinstance(envelope, dict) and envelope.get("payloadType") == "application/vnd.in-toto+json",
                "invalid verified DSSE envelope")
        require(isinstance(envelope.get("signatures"), list) and len(envelope["signatures"]) > 0,
                "no DSSE signature")
        statement = json.loads(base64.b64decode(envelope["payload"], validate=True))
        require(isinstance(statement, dict), "invalid in-toto statement")
        return statement
    except (TypeError, KeyError, ValueError) as exc:
        if isinstance(exc, GateError):
            raise
        raise GateError("missing, malformed or multiple verified statements") from exc


def verify_statement(statement, expected):
    """Check structure, identity, exact immutable subject, source and SBOM binding."""
    try:
        # Cosign v2.5.3 emits legacy Statement/v0.1 framing for the SLSA v1 predicate.
        require(statement["_type"] in ("https://in-toto.io/Statement/v0.1", "https://in-toto.io/Statement/v1"),
                "unexpected statement type")
        require(statement["predicateType"] == PREDICATE_TYPE, "unexpected predicate type")
        require(statement["subject"] == [{"name": expected["repository"], "digest": {"sha256": expected["digest"]}}],
                "subject does not match approved immutable image")
        actual = statement["predicate"]
        policy = predicate(expected)
        a, e = actual["buildDefinition"], policy["buildDefinition"]
        require(a["buildType"] == e["buildType"], "unapproved build type")
        require(a["externalParameters"] == e["externalParameters"], "unapproved source or module")
        require(a["resolvedDependencies"] == e["resolvedDependencies"], "dependency digest mismatch")
        a, e = actual["runDetails"], policy["runDetails"]
        require(a["builder"]["id"] == e["builder"]["id"], "unapproved builder")
        # Cosign v2.5.3 uses in-toto-golang v0.9, which emits invocationID.
        # Accept either spelling, but never conflicting duplicate spellings.
        metadata = a["metadata"]
        invocations = [metadata[k] for k in ("invocationId", "invocationID") if k in metadata]
        require(bool(invocations) and all(v == e["metadata"]["invocationId"] for v in invocations),
                "unapproved invocation")
        require(a["byproducts"] == e["byproducts"], "SBOM digest mismatch")
    except (TypeError, KeyError) as exc:
        raise GateError("incomplete provenance") from exc
    return True
