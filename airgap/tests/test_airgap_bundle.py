import json
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import airgap_bundle as ab  # noqa: E402


def make_repo(root: Path) -> Path:
    repo = root / "m2"
    files = {
        "org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar": b"slf4j",
        "org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.pom": b"<project/>",
        "com/platformlab/common/1.0.0/common-1.0.0.jar": b"common",
        # Maven bookkeeping that must be ignored:
        "org/slf4j/slf4j-api/2.0.16/_remote.repositories": b"x",
        "org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar.sha1": b"x",
        "org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar.lastUpdated": b"x",
    }
    for rel, data in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return repo


def test_manifest_hashes_real_artifacts_and_skips_bookkeeping(tmp_path):
    artifacts = ab.build_manifest(make_repo(tmp_path))
    assert [a.file for a in artifacts] == [
        "com/platformlab/common/1.0.0/common-1.0.0.jar",
        "org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar",
        "org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.pom",
    ]
    slf4j = artifacts[1]
    assert (slf4j.group_id, slf4j.artifact_id, slf4j.version) == ("org.slf4j", "slf4j-api", "2.0.16")
    assert len(slf4j.sha256) == 64


def test_diff_returns_only_what_the_high_side_lacks(tmp_path):
    artifacts = ab.build_manifest(make_repo(tmp_path))
    have = {"org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar", "org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.pom"}
    assert [a.artifact_id for a in ab.diff(artifacts, have)] == ["common"]


def test_bundle_round_trip_verifies(tmp_path):
    repo = make_repo(tmp_path)
    out = tmp_path / "bundle.tar.gz"
    ab.bundle(ab.build_manifest(repo), ["eclipse-temurin:21-jre-alpine"], repo, out)
    assert ab.verify(out) == []


def test_verify_catches_tampered_file(tmp_path):
    repo = make_repo(tmp_path)
    good = tmp_path / "good.tar.gz"
    ab.bundle(ab.build_manifest(repo), [], repo, good)

    # Rebuild the archive with one artifact swapped but the original manifest kept.
    bad = tmp_path / "bad.tar.gz"
    with tarfile.open(good, "r:gz") as src, tarfile.open(bad, "w:gz") as dst:
        for member in src.getmembers():
            data = src.extractfile(member).read()
            if member.name.endswith("common-1.0.0.jar"):
                data = b"malicious"
                member.size = len(data)
            import io
            dst.addfile(member, io.BytesIO(data))

    problems = ab.verify(bad)
    assert problems == ["checksum mismatch: m2/com/platformlab/common/1.0.0/common-1.0.0.jar"]


def test_bundle_refuses_files_changed_after_manifest(tmp_path):
    repo = make_repo(tmp_path)
    artifacts = ab.build_manifest(repo)
    (repo / "com/platformlab/common/1.0.0/common-1.0.0.jar").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed since the manifest"):
        ab.bundle(artifacts, [], repo, tmp_path / "x.tar.gz")


def test_cli_end_to_end(tmp_path, capsys):
    repo = make_repo(tmp_path)
    images = tmp_path / "images.txt"
    images.write_text("# base images\neclipse-temurin:21-jre-alpine\n\n")
    manifest = tmp_path / "manifest.json"
    have = tmp_path / "have.json"
    have.write_text(json.dumps(["org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.pom"]))
    missing = tmp_path / "missing.json"
    out = tmp_path / "bundle.tar.gz"

    assert ab.main(["manifest", "--repo", str(repo), "--images", str(images), "--out", str(manifest)]) == 0
    assert ab.main(["diff", "--manifest", str(manifest), "--have", str(have), "--out", str(missing)]) == 0
    assert ab.main(["bundle", "--manifest", str(missing), "--repo", str(repo), "--out", str(out)]) == 0
    assert ab.main(["verify", "--bundle", str(out)]) == 0

    data = json.loads(missing.read_text())
    assert len(data["artifacts"]) == 2
    assert data["images"] == ["eclipse-temurin:21-jre-alpine"]
    assert "OK" in capsys.readouterr().out
