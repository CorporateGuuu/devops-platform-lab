import unittest
from types import SimpleNamespace

from admission_lab.policy import (OWNER, POLICIES, STAGE, REQUIRED_NEGATIVES,
                                  approved_image, bindings, policies, workload)
from admission_lab.__main__ import Lab

COMMIT = "a" * 40
REF = "127.0.0.1:5001/platform/catalog@sha256:" + "b" * 64

def evidence():
    return {"imageRef": REF, "expected": {"commit": COMMIT, "repository": REF.split("@")[0],
                                         "digest": REF.split("@sha256:")[1]},
            "status": "passed", "cleanupErrors": [], "renderedImage": REF,
            "positiveSignatureAndProvenance": True, "digestSurvivesTagSubstitution": True,
            "verifiedContainerReady": True,
            "negativeChecks": [{"check": n, "result": "denied"} for n in sorted(REQUIRED_NEGATIVES)]}

class PolicyTests(unittest.TestCase):
    def test_approved(self):
        self.assertEqual(approved_image(evidence(), COMMIT), REF)

    def test_invalid_report(self):
        for invalid in (None, [], "text", {}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                approved_image(invalid, COMMIT)

    def test_wrong_revision(self):
        with self.assertRaises(ValueError):
            approved_image(evidence(), "c" * 40)

    def test_bad_image(self):
        for image in (REF.split("@")[0] + ":latest", REF.replace("127.0.0.1", "other"),
                      REF.replace("5001", "65536"), REF[:-1], REF + "'"):
            with self.subTest(image=image), self.assertRaises(ValueError):
                approved_image({**evidence(), "imageRef": image}, COMMIT)

    def test_incomplete_checks(self):
        for key in ("positiveSignatureAndProvenance", "digestSurvivesTagSubstitution", "verifiedContainerReady"):
            for bad in (False, 1, "true", None):
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    approved_image({**evidence(), key: bad}, COMMIT)

    def test_inconsistent_evidence(self):
        for key, bad in (("status", "failed"), ("cleanupErrors", ["failure"]), ("renderedImage", REF[:-1])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                approved_image({**evidence(), key: bad}, COMMIT)
        for key, bad in (("repository", "fake"), ("digest", "a"*64)):
            report = evidence()
            report["expected"][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                approved_image(report, COMMIT)

    def test_negative_checks(self):
        for rows in ([], evidence()["negativeChecks"][:-1], [None]*6,
                     [{"check": "mutable-tag", "result": "denied"}]*6,
                     [{**row, "result": "allowed"} for row in evidence()["negativeChecks"]]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                approved_image({**evidence(), "negativeChecks": rows}, COMMIT)

    def test_native_policy_scope_and_actions(self):
        p = list(policies(REF))
        self.assertEqual(len(p), 2)
        for obj in p:
            self.assertEqual(obj["apiVersion"], "admissionregistration.k8s.io/v1")
            self.assertEqual(obj["spec"]["failurePolicy"], "Fail")
            rules = obj["spec"]["matchConstraints"]["resourceRules"][0]
            self.assertEqual(rules["operations"], ["CREATE", "UPDATE"])
            self.assertEqual(rules["scope"], "Namespaced")
            self.assertTrue(any(REF in v["expression"] for v in obj["spec"]["validations"]))
        self.assertIn("pods/ephemeralcontainers", p[0]["spec"]["matchConstraints"]["resourceRules"][0]["resources"])
        self.assertEqual(len(p[0]["spec"]["validations"]), 4)
        self.assertEqual(len(p[1]["spec"]["validations"]), 3)
        self.assertIn("object.spec.template.spec", p[1]["spec"]["validations"][0]["expression"])

    def test_bindings_scope(self):
        b = list(bindings())
        self.assertEqual(len(b), 4)
        for obj in b:
            match = obj["spec"]["matchResources"]["namespaceSelector"]["matchLabels"]
            self.assertEqual(set(match), {STAGE})
            self.assertEqual(obj["spec"]["validationActions"],
                             ["Warn" if match[STAGE] == "warn" else "Deny", "Audit"])
            self.assertIn(obj["spec"]["policyName"], POLICIES.values())

    def test_no_image_pull_fixtures(self):
        pod = workload("Pod", "policy-enforce", REF)
        dep = workload("Deployment", "policy-enforce", REF)
        self.assertTrue(pod["spec"]["schedulingGates"])
        self.assertFalse(pod["spec"]["automountServiceAccountToken"])
        self.assertEqual(dep["spec"]["replicas"], 0)
        self.assertTrue(dep["spec"]["template"]["metadata"]["labels"][OWNER])
        self.assertEqual(dep["spec"]["template"]["spec"]["containers"][0]["image"], REF)

    def test_denial_classifier_rejects_generic_failure(self):
        lab = Lab("/tmp/not-used", {"checks": []}, REF)
        for rc, msg in ((1, "connection refused"), (1, "platform policy: unapproved container image"),
                        (0, f"{POLICIES['Pod']} platform policy: unapproved container image")):
            with self.subTest(rc=rc, msg=msg), self.assertRaises(RuntimeError):
                lab.expect("gate", SimpleNamespace(returncode=rc, stderr=msg), "denied",
                           POLICIES["Pod"], "unapproved container image")
        self.assertEqual(lab.report["checks"], [])

    def test_warn_requires_warning_and_success(self):
        lab = Lab("/tmp/not-used", {"checks": []}, REF)
        with self.assertRaises(RuntimeError):
            lab.expect("warn", SimpleNamespace(returncode=1, stderr=f"Warning: {POLICIES['Pod']} unapproved container image"),
                       "warned", POLICIES["Pod"], "unapproved container image")

if __name__ == "__main__":
    unittest.main()
