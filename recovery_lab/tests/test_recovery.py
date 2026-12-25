"""Offline regression tests for archive integrity and recovery guardrails."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from recovery_lab.__main__ import (
    ARCHIVE, MANIFEST, Lab, RecoveryError, check_targets, create_backup, main,
    restore_backup, verify_backup,
)


class FakeLab:
    """Exercise file and command behavior without a Docker daemon."""

    def __init__(self, *, fail_dump=False, count="0", api_running=False):
        self.fail_dump = fail_dump
        self.count = count
        self.api_running = api_running
        self.commands = []
        self.restored = None

    def compose(self, *args, stdin=None, stdout=None):
        self.commands.append(args)
        if "pg_dump" in args:
            stdout.write(b"PGDMP-test-fixture")
            if self.fail_dump:
                raise subprocess.CalledProcessError(1, args)
        if "pg_restore" in args:
            self.restored = stdin.read()

    def text(self, *args):
        self.commands.append(args)
        return "container-id" if self.api_running else ""

    def psql(self, service, statement):
        self.commands.append((service, statement))
        return self.count


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.backup = self.root / "backup"

    def test_backup_round_trip_and_restore_flags(self):
        lab = FakeLab()
        metadata = create_backup(lab, self.backup)
        self.assertEqual(verify_backup(self.backup), metadata)
        self.assertEqual(metadata["bytes"], len(b"PGDMP-test-fixture"))
        self.assertEqual((self.backup / ARCHIVE).stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.backup / MANIFEST).stat().st_mode & 0o777, 0o600)
        restore_backup(lab, self.backup)
        self.assertEqual(lab.restored, b"PGDMP-test-fixture")
        self.assertIn("source-db", lab.commands[0])
        self.assertIn("recovered-db", lab.commands[-1])
        self.assertIn("--single-transaction", lab.commands[-1])
        self.assertIn("--exit-on-error", lab.commands[-1])
        self.assertNotIn("--clean", lab.commands[-1])

    def test_tampered_archive_rejected_before_docker(self):
        create_backup(FakeLab(), self.backup)
        (self.backup / ARCHIVE).write_bytes(b"PGDMP-test-fixturE")
        lab = FakeLab()
        with self.assertRaisesRegex(RecoveryError, "checksum"):
            restore_backup(lab, self.backup)
        self.assertEqual(lab.commands, [])

    def test_truncated_archive_rejected(self):
        create_backup(FakeLab(), self.backup)
        (self.backup / ARCHIVE).write_bytes(b"x")
        with self.assertRaisesRegex(RecoveryError, "size"):
            verify_backup(self.backup)

    def test_bad_manifest_rejected(self):
        create_backup(FakeLab(), self.backup)
        path = self.backup / MANIFEST
        metadata = json.loads(path.read_text())
        metadata["archive"] = "../another.dump"
        path.write_text(json.dumps(metadata))
        with self.assertRaisesRegex(RecoveryError, "manifest"):
            verify_backup(self.backup)

    def test_failed_dump_does_not_publish_partial_backup(self):
        with self.assertRaises(subprocess.CalledProcessError):
            create_backup(FakeLab(fail_dump=True), self.backup)
        self.assertFalse(self.backup.exists())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_refuse_overwrite_of_backup(self):
        create_backup(FakeLab(), self.backup)
        lab = FakeLab()
        with self.assertRaisesRegex(RecoveryError, "already exists"):
            create_backup(lab, self.backup)
        self.assertEqual(lab.commands, [])

    def test_refuse_nonempty_db(self):
        create_backup(FakeLab(), self.backup)
        lab = FakeLab(count="3")
        with self.assertRaisesRegex(RecoveryError, "not empty"):
            restore_backup(lab, self.backup)
        self.assertIsNone(lab.restored)

    def test_refuse_running_recovery_api(self):
        create_backup(FakeLab(), self.backup)
        lab = FakeLab(api_running=True)
        with self.assertRaisesRegex(RecoveryError, "Stop recovered-api"):
            restore_backup(lab, self.backup)
        self.assertIsNone(lab.restored)

    def test_explicit_project_scope(self):
        for bad in ("production", "../platform-dr-bad", "platform-dr-", "platform-dr-UPPER"):
            with self.subTest(bad=bad), self.assertRaises(RecoveryError):
                Lab(bad)
        lab = Lab("platform-dr-demo")
        self.assertEqual(lab.command[:4], ["docker", "compose", "--project-name", "platform-dr-demo"])
        self.assertTrue(lab.command[-1].endswith("/compose.dr.yaml"))

    def test_only_loopback_port_is_accepted(self):
        lab = Lab("platform-dr-demo")
        with patch.object(lab, "text", return_value="127.0.0.1:32100"):
            self.assertEqual(lab.port("source-api", 8080), "http://127.0.0.1:32100")
        with patch.object(lab, "text", return_value="0.0.0.0:32100"):
            with self.assertRaises(RecoveryError):
                lab.port("source-api", 8080)

    def test_readiness_retries_connection_reset_during_startup(self):
        lab = Lab("platform-dr-demo")
        with patch.object(lab, "port", return_value="http://127.0.0.1:32100"), \
                patch("recovery_lab.__main__.request_json",
                      side_effect=[ConnectionResetError("starting"), {"status": "UP"}]) as request, \
                patch("recovery_lab.__main__.time.sleep"):
            self.assertEqual(lab.wait_ready("search", 18082), "http://127.0.0.1:32100")
            self.assertEqual(request.call_count, 2)

    def test_rpo_and_rto_targets(self):
        check_targets(3, 10, 20, 3, 10, 20)
        for measurements in ((4, 10, 20), (3, 11, 20), (3, 10, 21), (-1, 10, 20), (float("nan"), 10, 20)):
            with self.subTest(measurements=measurements), self.assertRaises(RecoveryError):
                check_targets(*measurements, 3, 10, 20)

    def test_verify_cli_exit_status(self):
        create_backup(FakeLab(), self.backup)
        with patch("builtins.print"):
            self.assertEqual(main(["verify", str(self.backup)]), 0)
            (self.backup / ARCHIVE).unlink()
            self.assertEqual(main(["verify", str(self.backup)]), 1)


if __name__ == "__main__":
    unittest.main()
