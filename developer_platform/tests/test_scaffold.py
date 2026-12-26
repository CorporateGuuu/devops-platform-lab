import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from developer_platform.__main__ import scaffold, main
from developer_platform.scorecard import score

SERVICE = "inquiry-service"
OWNER = "platform-team"
TAG = "7658eab4"


class ScaffoldTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.kit = self.root / "kit"
        scaffold(SERVICE, OWNER, TAG, self.kit)

    def test_complete_baseline(self):
        result = score(self.kit)
        self.assertTrue(result["ready_for_ci"])
        self.assertEqual((9, 9), (result["passed"], result["total"]))
        self.assertEqual(SERVICE, result["service"])
        self.assertTrue((self.kit / "scripts/verify-service.sh").stat().st_mode & 0o100)

    def test_deterministic(self):
        other = self.root / "other"
        scaffold(SERVICE, OWNER, TAG, other)
        a = {x.relative_to(self.kit): x.read_bytes() for x in self.kit.rglob("*") if x.is_file()}
        b = {x.relative_to(other): x.read_bytes() for x in other.rglob("*") if x.is_file()}
        self.assertEqual(a, b)

    def test_another_name_and_owner(self):
        other = self.root / "other"
        result = scaffold("repair-intake-service", "intake-ops", "abcdef123456", other)
        self.assertTrue(result["ready_for_ci"])
        self.assertEqual(json.loads((other / "service.json").read_text())["owner"], "intake-ops")
        self.assertTrue((other / "repair-intake-service/src/main/java/com/platformlab/repair_intake_service/ServiceApplication.java").is_file())

    def test_refuses_overwrite(self):
        before = (self.kit / "service.json").read_bytes()
        with self.assertRaises(FileExistsError):
            scaffold("another-service", OWNER, TAG, self.kit)
        self.assertEqual(before, (self.kit / "service.json").read_bytes())

    def test_rejects_invalid_identity(self):
        for service, owner, tag in (("../bad-service", OWNER, TAG), ("Bad-service", OWNER, TAG),
                                   ("inquiry", OWNER, TAG), (SERVICE, "bad/team", TAG),
                                   (SERVICE, OWNER, "latest"), (SERVICE, OWNER, "abcd")):
            with self.subTest(service=service, owner=owner, tag=tag):
                target = self.root / "invalid"
                with self.assertRaises(ValueError):
                    scaffold(service, owner, tag, target)
                self.assertFalse(target.exists())

    def assert_failed(self, label):
        result = score(self.kit)
        self.assertFalse(result["ready_for_ci"])
        self.assertIn(label, [c["check"] for c in result["checks"] if not c["passed"]])

    def test_network_policy_disabled(self):
        path = self.kit / "profiles/prod.json"
        data = json.loads(path.read_text())
        data["networkPolicy"]["enabled"] = False
        path.write_text(json.dumps(data))
        self.assert_failed("environment profiles")

    def test_missing_regression(self):
        path = self.kit / SERVICE / "src/test/java/com/platformlab/inquiry_service/ServiceApplicationTest.java"
        path.unlink()
        self.assert_failed("sample API and tests")

    def test_unsafe_deployment(self):
        path = self.kit / "deploy/helm/platform-service/templates/deployment.yaml"
        path.write_text(path.read_text().replace("runAsNonRoot: true", "runAsNonRoot: false"))
        self.assert_failed("Helm and policy baseline")

    def test_invalid_manifest(self):
        (self.kit / "service.json").write_text('{"service":"../../outside"}')
        self.assert_failed("service catalog and ownership")
        self.assertEqual(9, len(score(self.kit)["checks"]))

    def test_symlink_refused(self):
        path = self.kit / "service.json"
        outside = self.root / "outside.json"
        path.rename(outside)
        path.symlink_to(outside)
        self.assert_failed("service catalog and ownership")
        with self.assertRaises(FileExistsError):
            scaffold(SERVICE, OWNER, TAG, self.root / "kit")

    def test_cli_exit_codes_and_standalone(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(0, main(["score", str(self.kit)]))
            self.assertEqual(2, main(["scaffold", "--service", SERVICE, "--owner", OWNER,
                                     "--tag", TAG, "--output", str(self.kit)]))
        run = subprocess.run([sys.executable, str(self.kit / "tools/scorecard.py"), str(self.kit)],
                             check=True, capture_output=True, text=True)
        self.assertEqual(9, json.loads(run.stdout)["passed"])
        (self.kit / "RUNBOOK.md").unlink()
        fail = subprocess.run([sys.executable, str(self.kit / "tools/scorecard.py"), str(self.kit)],
                              capture_output=True, text=True)
        self.assertEqual(1, fail.returncode)
        self.assertFalse(json.loads(fail.stdout)["ready_for_ci"])

    def test_generated_script_syntax(self):
        subprocess.run(["bash", "-n", str(self.kit / "scripts/verify-service.sh")], check=True)


if __name__ == "__main__":
    unittest.main()
