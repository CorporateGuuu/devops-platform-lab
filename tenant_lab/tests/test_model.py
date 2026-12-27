import unittest
from tenant_lab.model import (
    TENANTS, CATALOG_LABEL, PROBE_LABEL, namespace, controls, policies,
    pod, admission_fixtures, denied_response, network_observation,
)


class ModelTest(unittest.TestCase):
    def test_namespace_restricted(self):
        for name in TENANTS:
            labels = namespace(name)["metadata"]["labels"]
            self.assertEqual(labels["pod-security.kubernetes.io/enforce"], "restricted")
            self.assertEqual(labels["pod-security.kubernetes.io/audit"], "restricted")
            self.assertEqual(labels["pod-security.kubernetes.io/warn"], "restricted")
            self.assertTrue(labels["pod-security.kubernetes.io/enforce-version"].startswith("v1."))

    def test_invalid_namespace(self):
        for invalid in ("default", "production", "kube-system", "", None):
            with self.assertRaises(ValueError):
                namespace(invalid)
            with self.assertRaises(ValueError):
                policies(invalid)

    def test_default_deny(self):
        spec = policies(TENANTS[0])[0]["spec"]
        self.assertEqual(spec["podSelector"], {})
        self.assertEqual(set(spec["policyTypes"]), {"Ingress", "Egress"})
        self.assertEqual(spec["ingress"], [])
        self.assertEqual(spec["egress"], [])

    def test_only_local_peers_and_port(self):
        _, ingress, egress = policies(TENANTS[0])
        self.assertEqual(ingress["spec"]["podSelector"]["matchLabels"], CATALOG_LABEL)
        self.assertEqual(egress["spec"]["podSelector"]["matchLabels"], PROBE_LABEL)
        self.assertEqual(ingress["spec"]["ingress"][0]["from"], [{"podSelector": {"matchLabels": PROBE_LABEL}}])
        self.assertEqual(egress["spec"]["egress"][0]["to"], [{"podSelector": {"matchLabels": CATALOG_LABEL}}])
        self.assertEqual(ingress["spec"]["ingress"][0]["ports"], [{"protocol": "TCP", "port": 8080}])
        self.assertEqual(egress["spec"]["egress"][0]["ports"], [{"protocol": "TCP", "port": 8080}])

    def test_rbac_exact_read(self):
        for tenant in TENANTS:
            objects = {o["kind"]: o for o in controls(tenant)}
            self.assertEqual(objects["Role"]["rules"], [{
                "apiGroups": [""], "resources": ["configmaps"], "resourceNames": ["tenant-info"], "verbs": ["get"],
            }])
            self.assertEqual(objects["RoleBinding"]["subjects"][0]["namespace"], tenant)
            self.assertFalse(objects["ServiceAccount"]["automountServiceAccountToken"])

    def test_quota_and_limits(self):
        objects = {o["kind"]: o for o in controls(TENANTS[0])}
        self.assertEqual(objects["ResourceQuota"]["spec"]["hard"]["requests.cpu"], "700m")
        self.assertEqual(objects["LimitRange"]["spec"]["limits"][0]["max"]["cpu"], "1")

    def test_probe_is_restricted_and_tokenless(self):
        spec = pod(TENANTS[0], "localhost/tenant:test")["spec"]
        self.assertFalse(spec["automountServiceAccountToken"])
        self.assertTrue(spec["securityContext"]["runAsNonRoot"])
        self.assertEqual(spec["containers"][0]["securityContext"]["capabilities"]["drop"], ["ALL"])
        self.assertFalse(spec["containers"][0]["securityContext"]["allowPrivilegeEscalation"])

    def test_independent_admission_fixtures(self):
        fixtures = admission_fixtures(TENANTS[0], "lab:test")
        def container(key):
            return fixtures[key]["spec"]["containers"][0]
        self.assertNotIn("resources", container("defaults"))
        self.assertTrue(container("podSecurity")["securityContext"]["privileged"])
        self.assertTrue(container("podSecurity")["securityContext"]["allowPrivilegeEscalation"])
        self.assertFalse(container("quota")["securityContext"]["allowPrivilegeEscalation"])
        self.assertNotIn("privileged", container("quota")["securityContext"])
        self.assertEqual(container("quota")["resources"]["requests"]["cpu"], "650m")
        self.assertEqual(container("limit")["resources"]["limits"]["cpu"], "1500m")

    def test_unknown_network_never_passes(self):
        for output, code in (("TIMEOUT", 1), ("HTTP_500", 0), ("", 0), ("connection refused", 1)):
            self.assertEqual(network_observation(output, code), "UNKNOWN")
        self.assertEqual(network_observation("HTTP_200\n", 0), "HTTP_200")
        self.assertEqual(network_observation("TIMEOUT\n", 0), "TIMEOUT")

    def test_denial_must_be_specific(self):
        self.assertTrue(denied_response(1, "Error (Forbidden): exceeded quota tenant-budget", "quota", "tenant-budget"))
        self.assertFalse(denied_response(0, "Forbidden: exceeded quota", "quota"))
        self.assertFalse(denied_response(1, "timeout", "quota"))
        self.assertFalse(denied_response(1, "Forbidden: violates PodSecurity", "quota"))


if __name__ == "__main__":
    unittest.main()
