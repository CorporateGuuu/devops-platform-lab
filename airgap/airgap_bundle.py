#!/usr/bin/env python3
"""Move build dependencies across an air gap without guessing.

Low side (internet-connected):
  1. Resolve everything the build needs into a clean, dedicated local repo:
       mvn -Dmaven.repo.local=airgap/out/m2 dependency:go-offline verify
  2. manifest  -> list every artifact in that repo with its SHA-256
  3. diff      -> compare against what the high-side repository already has
  4. bundle    -> pack only the missing artifacts + manifest into one archive

High side (disconnected):
  5. verify    -> check every file against its recorded hash BEFORE importing
  6. import    -> push into the internal Nexus (see import-to-nexus.sh)

The same flow covers container images listed in images.txt (moved with
`skopeo copy` into OCI archives, recorded in the manifest by digest).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tarfile
from dataclasses import asdict, dataclass
from pathlib import Path

# Files Maven writes for its own bookkeeping; they must not cross the gap.
SKIP_SUFFIXES = (".lastUpdated", ".sha1", ".md5", ".sha256", ".sha512", ".asc")
SKIP_NAMES = {"_remote.repositories", "resolver-status.properties", "maven-metadata-local.xml"}


@dataclass(frozen=True, order=True)
class Artifact:
    group_id: str
    artifact_id: str
    version: str
    file: str  # path relative to the repo root, e.g. org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar
    sha256: str
    size: int

    @property
    def key(self) -> str:
        return self.file


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def coordinates_from_path(rel: Path) -> tuple[str, str, str]:
    """Maven layout: <group as dirs>/<artifactId>/<version>/<file>."""
    parts = rel.parts
    if len(parts) < 4:
        raise ValueError(f"not a Maven repository path: {rel}")
    group_id = ".".join(parts[:-3])
    return group_id, parts[-3], parts[-2]


def build_manifest(repo: Path) -> list[Artifact]:
    if not repo.is_dir():
        raise FileNotFoundError(f"repository directory not found: {repo}")
    artifacts = []
    for path in sorted(p for p in repo.rglob("*") if p.is_file()):
        if path.name in SKIP_NAMES or path.name.endswith(SKIP_SUFFIXES):
            continue
        rel = path.relative_to(repo)
        group_id, artifact_id, version = coordinates_from_path(rel)
        artifacts.append(Artifact(group_id, artifact_id, version, rel.as_posix(),
                                  sha256_of(path), path.stat().st_size))
    return artifacts


def read_images(images_file: Path | None) -> list[str]:
    if images_file is None:
        return []
    lines = images_file.read_text().splitlines()
    return sorted({ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")})


def write_json(data: dict, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def load_manifest(path: Path) -> tuple[list[Artifact], list[str]]:
    data = json.loads(path.read_text())
    return [Artifact(**a) for a in data.get("artifacts", [])], data.get("images", [])


def diff(manifest: list[Artifact], have: set[str]) -> list[Artifact]:
    """Artifacts the high side does not already have. `have` holds repo-relative file paths."""
    return [a for a in manifest if a.key not in have]


def bundle(artifacts: list[Artifact], images: list[str], repo: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest_bytes = (json.dumps({"artifacts": [asdict(a) for a in artifacts], "images": images},
                                 indent=2, sort_keys=True) + "\n").encode()
    sums = "".join(f"{a.sha256}  m2/{a.file}\n" for a in artifacts).encode()
    with tarfile.open(out, "w:gz") as tar:
        for name, payload in (("manifest.json", manifest_bytes), ("SHA256SUMS", sums)):
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
        for a in artifacts:
            src = repo / a.file
            if sha256_of(src) != a.sha256:
                raise ValueError(f"file changed since the manifest was built: {a.file}")
            tar.add(src, arcname=f"m2/{a.file}")


def verify(bundle_path: Path) -> list[str]:
    """Returns a list of problems; empty means the bundle is intact."""
    problems = []
    with tarfile.open(bundle_path, "r:gz") as tar:
        members = {m.name: m for m in tar.getmembers() if m.isfile()}
        if "manifest.json" not in members:
            return ["manifest.json missing from bundle"]
        data = json.loads(tar.extractfile(members["manifest.json"]).read())
        expected = {f"m2/{a['file']}": a["sha256"] for a in data.get("artifacts", [])}

        for name, want in sorted(expected.items()):
            member = members.get(name)
            if member is None:
                problems.append(f"missing: {name}")
                continue
            got = hashlib.sha256(tar.extractfile(member).read()).hexdigest()
            if got != want:
                problems.append(f"checksum mismatch: {name}")

        for name in sorted(members):
            if name.startswith("m2/") and name not in expected:
                problems.append(f"unexpected file (not in manifest): {name}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("manifest", help="hash every artifact in a resolved local repo")
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--images", type=Path, help="text file of container images, one per line")
    p.add_argument("--out", type=Path, required=True)

    p = sub.add_parser("diff", help="list artifacts the high side is missing")
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--have", type=Path, required=True,
                   help="JSON list of repo-relative paths already present on the high side")
    p.add_argument("--out", type=Path, required=True)

    p = sub.add_parser("bundle", help="pack the artifacts listed in a manifest")
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)

    p = sub.add_parser("verify", help="check a bundle before importing it")
    p.add_argument("--bundle", type=Path, required=True)

    args = parser.parse_args(argv)

    if args.command == "manifest":
        artifacts = build_manifest(args.repo)
        images = read_images(args.images)
        write_json({"artifacts": [asdict(a) for a in artifacts], "images": images}, args.out)
        print(f"{len(artifacts)} artifacts, {len(images)} images -> {args.out}")
    elif args.command == "diff":
        artifacts, images = load_manifest(args.manifest)
        have = set(json.loads(args.have.read_text()))
        missing = diff(artifacts, have)
        write_json({"artifacts": [asdict(a) for a in missing], "images": images}, args.out)
        print(f"{len(missing)} of {len(artifacts)} artifacts missing on the high side -> {args.out}")
    elif args.command == "bundle":
        artifacts, images = load_manifest(args.manifest)
        bundle(artifacts, images, args.repo, args.out)
        print(f"bundled {len(artifacts)} artifacts -> {args.out}")
    elif args.command == "verify":
        problems = verify(args.bundle)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            print(f"FAILED: {len(problems)} problem(s); do not import this bundle", file=sys.stderr)
            return 1
        print("OK: every file matches the manifest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
