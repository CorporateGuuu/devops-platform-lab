"""Backup, verify and restore the dedicated Compose lab; never a production database."""

import argparse
import hashlib
from http.client import HTTPException
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import uuid

ROOT = Path(__file__).resolve().parents[1]
DATABASE = "platformlab"
ARCHIVE = "platformlab.dump"
MANIFEST = "manifest.json"
PROJECT = re.compile(r"platform-dr-[a-z0-9][a-z0-9-]{0,39}\Z")


class RecoveryError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise RecoveryError(message)


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def verify_backup(directory):
    """Verify metadata and all archive bytes before attempting any restore."""
    directory = Path(directory)
    manifest_path = directory / MANIFEST
    archive = directory / ARCHIVE
    require(manifest_path.is_file() and not manifest_path.is_symlink(), "Missing regular manifest")
    require(archive.is_file() and not archive.is_symlink(), "Missing regular archive")
    try:
        metadata = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise RecoveryError("Unreadable backup manifest") from exc
    require(isinstance(metadata, dict) and metadata.get("version") == 1
            and metadata.get("database") == DATABASE and metadata.get("archive") == ARCHIVE,
            "Unsupported backup manifest")
    start, end = metadata.get("started_epoch"), metadata.get("finished_epoch")
    require(finite_number(start) and finite_number(end) and end >= start, "Invalid backup time range")
    size = metadata.get("bytes")
    require(type(size) is int and size > 0 and size == archive.stat().st_size, "Archive size mismatch")
    expected_hash = metadata.get("sha256")
    require(isinstance(expected_hash, str) and re.fullmatch(r"[a-f0-9]{64}", expected_hash)
            and digest(archive) == expected_hash, "Archive checksum mismatch")
    return metadata


class Lab:
    def __init__(self, project):
        require(bool(PROJECT.fullmatch(project)), "Project must match platform-dr-<unique suffix>")
        self.command = ["docker", "compose", "--project-name", project, "--file", str(ROOT / "compose.dr.yaml")]

    def compose(self, *args, capture=False, stdin=None, stdout=None, timeout=240):
        return subprocess.run([*self.command, *args], cwd=ROOT, check=True, timeout=timeout,
                              stdin=stdin, stdout=subprocess.PIPE if capture else stdout)

    def text(self, *args):
        return self.compose(*args, capture=True).stdout.decode("utf-8").strip()

    def port(self, service, port):
        address = self.text("port", service, str(port))
        require(bool(re.fullmatch(r"127\.0\.0\.1:[0-9]+", address)), "Unexpected non-loopback port")
        return "http://" + address

    def wait_ready(self, service, port):
        base = self.port(service, port)
        deadline = time.monotonic() + 150
        last_error = None
        while time.monotonic() < deadline:
            try:
                if request_json(base + "/actuator/health/readiness").get("status") == "UP":
                    return base
            except (OSError, HTTPException, ValueError) as exc:
                # A container may accept TCP while its HTTP server is still starting.
                # Only this read-only readiness probe is retried.
                last_error = exc
            time.sleep(2)
        raise RecoveryError(f"{service} did not become ready: {last_error}")

    def psql(self, service, statement):
        return self.text("exec", "-T", service, "psql", "-X", "-v", "ON_ERROR_STOP=1",
                         "-U", DATABASE, "-d", DATABASE, "-tAc", statement)


def create_backup(lab, directory):
    """Publish a complete, private backup directory only after a successful dump."""
    directory = Path(directory).absolute()
    require(not directory.exists(), "Backup directory already exists")
    directory.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    staging = Path(tempfile.mkdtemp(prefix=".backup-", dir=directory.parent))
    try:
        archive = staging / ARCHIVE
        started = time.time()
        with archive.open("xb") as stream:
            lab.compose("exec", "-T", "source-db", "pg_dump", "-U", DATABASE, "-d", DATABASE,
                        "--format=custom", "--no-owner", "--no-acl", stdout=stream)
        os.chmod(archive, 0o600)
        finished = time.time()
        metadata = {"version": 1, "database": DATABASE, "archive": ARCHIVE,
                    "started_epoch": started, "finished_epoch": finished,
                    "bytes": archive.stat().st_size, "sha256": digest(archive)}
        (staging / MANIFEST).write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        os.chmod(staging / MANIFEST, 0o600)
        verify_backup(staging)
        require(not directory.exists(), "Backup directory already exists")
        staging.rename(directory)
        return metadata
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def restore_backup(lab, directory):
    """Only the fresh recovery database is eligible; no DROP, --clean or overwrite."""
    directory = Path(directory)
    verify_backup(directory)
    require(not lab.text("ps", "--status", "running", "-q", "recovered-api"),
            "Stop recovered-api before restoring")
    # Refuse databases with user relations (including Flyway history or application tables).
    count = lab.psql("recovered-db",
                     "SELECT count(*) FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n "
                     "ON n.oid=c.relnamespace WHERE n.nspname NOT LIKE 'pg_%' "
                     "AND n.nspname <> 'information_schema'")
    require(count == "0", "Recovery database is not empty; refusing to overwrite")
    with (directory / ARCHIVE).open("rb") as stream:
        lab.compose("exec", "-T", "recovered-db", "pg_restore", "-U", DATABASE, "-d", DATABASE,
                    "--single-transaction", "--exit-on-error", "--no-owner", "--no-acl", stdin=stream)


def request_json(url, method="GET", payload=None, expected=200):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=10) as response:
            require(response.status == expected, f"Unexpected status {response.status} for {url}")
            return json.load(response)
    except HTTPError as exc:
        if exc.code == expected == 404:
            exc.close()
            return None
        raise


def submit(base, requester):
    return request_json(base + "/api/needs", "POST",
                        {"requester": requester, "productType": "imagery", "region": "east", "priority": 1},
                        expected=201)


def check_search(search, catalog_count):
    result = request_json(search + "/api/search/reindex", "POST")
    require(result.get("indexed") == catalog_count, "Reindex count differs from catalog")
    result = request_json(search + "/api/search?q=overhead")
    require(result.get("total") == 1 and result["products"][0]["type"] == "imagery", "Search result mismatch")
    result = request_json(search + "/api/search?q=overhead&type=report")
    require(result.get("total") == 0 and result.get("products") == [], "Search filter mismatch")


def check_targets(rpo, rto, search_rto, max_rpo, max_rto, max_search_rto):
    for value, limit, label in [(rpo, max_rpo, "PostgreSQL RPO bound"),
                                (rto, max_rto, "PostgreSQL recovery"),
                                (search_rto, max_search_rto, "Search recovery")]:
        require(finite_number(value) and finite_number(limit) and limit > 0 and value <= limit,
                f"{label} exceeded target: {value:.3f}s / {limit}s")


def drill(output, max_rpo, max_rto, max_search_rto):
    # Random project, explicit file, loopback dynamic ports; never reuse a caller's stack.
    output = Path(output).absolute()
    output.mkdir(parents=True, mode=0o700)
    lab = Lab("platform-dr-" + uuid.uuid4().hex[:12])
    try:
        print("Building isolated recovery stack", flush=True)
        lab.compose("build", "source-api", "recovered-api", "catalog", "search", timeout=600)
        lab.compose("up", "-d", "source-api", "catalog", "search", timeout=300)
        source = lab.wait_ready("source-api", 8080)
        catalog = lab.wait_ready("catalog", 8080)
        search = lab.wait_ready("search", 18082)
        print("Seeding baseline search and database", flush=True)
        count = len(request_json(catalog + "/api/products"))
        require(count > 0, "Catalog is empty")
        check_search(search, count)
        first = submit(source, "dr-before-backup")
        require(first.get("status") == "TASKED", "Seed submission not tasked")
        metadata = create_backup(lab, output / "backup")
        print("Verified backup created; writing the post-backup marker", flush=True)
        later = submit(source, "dr-after-backup")
        require(later.get("status") == "TASKED" and later["id"] != first["id"], "Second marker missing")
        require(request_json(source + "/api/needs/" + later["id"]) == later, "Post-backup marker was not durable")

        # Stop rather than delete the source, preserving the original for diagnosis until cleanup.
        print("Simulating database/API loss and restoring a fresh database", flush=True)
        outage_epoch = time.time()
        started = time.monotonic()
        lab.compose("stop", "source-api", "source-db")
        lab.compose("up", "-d", "--wait", "recovered-db")
        restore_backup(lab, output / "backup")
        lab.compose("up", "-d", "recovered-api")
        recovered = lab.wait_ready("recovered-api", 8080)
        require(request_json(recovered + "/api/needs/" + first["id"]) == first, "Restored record differs")
        require(request_json(recovered + "/api/needs/" + later["id"], expected=404) is None,
                "Post-backup marker should not exist in restored database")
        recovered_rows = request_json(recovered + "/api/needs")
        require(recovered_rows == [first], "Unexpected restored records")
        fresh = submit(recovered, "dr-after-recovery")
        require(fresh.get("status") == "TASKED" and
                request_json(recovered + "/api/needs/" + fresh["id"]) == fresh, "Recovered writes failed")
        db_rto = time.monotonic() - started
        rpo_bound = outage_epoch - metadata["started_epoch"]

        # A separate incident: throw away only the disposable Elasticsearch anonymous volume.
        print("Database recovery verified; simulating loss of the search index", flush=True)
        started = time.monotonic()
        lab.compose("stop", "search", "elasticsearch")
        lab.compose("rm", "-f", "-v", "elasticsearch")
        lab.compose("up", "-d", "--wait", "elasticsearch")
        es = lab.port("elasticsearch", 9200)
        require(request_json(es + "/_alias/lab-products", expected=404) is None,
                "Search alias still exists on replacement Elasticsearch")
        lab.compose("up", "-d", "search")
        search = lab.wait_ready("search", 18082)
        check_search(search, count)
        require(len(request_json(es + "/_alias/lab-products")) == 1, "Missing rebuilt alias")
        search_rto = time.monotonic() - started

        report = {"scenario": "disposable logical backup and derived-index rebuild",
                  "backup_sha256": metadata["sha256"], "backup_bytes": metadata["bytes"],
                  "known_post_backup_records_lost": 1, "pre_backup_record_restored": True,
                  "new_write_verified": True, "catalog_records_reindexed": count,
                  "postgres_rpo_bound_seconds": round(rpo_bound, 3), "postgres_rto_seconds": round(db_rto, 3),
                  "search_rto_seconds": round(search_rto, 3),
                  "targets_seconds": {"postgres_rpo_bound": max_rpo, "postgres_rto": max_rto,
                                      "search_rto": max_search_rto}}
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        check_targets(rpo_bound, db_rto, search_rto, max_rpo, max_rto, max_search_rto)
    except Exception:
        # The project is unique and contains sample data only.
        try:
            lab.compose("logs", "--tail=60", timeout=30)
        except (OSError, subprocess.SubprocessError):
            pass
        raise
    finally:
        lab.compose("down", "-v", "--remove-orphans", timeout=120)


def positive_seconds(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("Expected a positive finite number of seconds")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("backup", "restore"):
        command = commands.add_parser(name)
        command.add_argument("--project", required=True)
        command.add_argument("directory", type=Path)
    command = commands.add_parser("verify")
    command.add_argument("directory", type=Path)
    command = commands.add_parser("drill")
    command.add_argument("--output", type=Path, required=True)
    command.add_argument("--max-rpo", type=positive_seconds, default=120)
    command.add_argument("--max-rto", type=positive_seconds, default=180)
    command.add_argument("--max-search-rto", type=positive_seconds, default=240)
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            print(json.dumps(create_backup(Lab(args.project), args.directory), indent=2))
        elif args.command == "restore":
            restore_backup(Lab(args.project), args.directory)
            print("Verified backup restored to fresh recovered-db")
        elif args.command == "verify":
            print(json.dumps(verify_backup(args.directory), indent=2))
        else:
            drill(args.output, args.max_rpo, args.max_rto, args.max_search_rto)
    except (RecoveryError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Recovery failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
