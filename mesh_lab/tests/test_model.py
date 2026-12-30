import unittest
from mesh_lab.model import (MESH, PLAIN, SERVER, PRINCIPAL, PUBLIC, PRIVATE, fixtures,
                            peer, authorization, classify, mutual_tls_approved_total)

def sample(value, **updates):
    labels = {"reporter": "destination", "connection_security_policy": "mutual_tls",
              "source_principal": "spiffe://" + PRINCIPAL, "destination_service_name": SERVER,
              "destination_service_namespace": MESH, "response_code": "200"}
    labels.update(updates)
    return "istio_requests_total{" + ",".join(f'{k}="{v}"' for k,v in labels.items()) + "} " + str(value)

class MeshTests(unittest.TestCase):
    def test_namespace_injection_scope(self):
        namespaces = {r["metadata"]["name"]: r["metadata"]["labels"] for r in fixtures() if r["kind"]=="Namespace"}
        self.assertEqual(namespaces, {MESH: {"istio-injection":"enabled"}, PLAIN: {"istio-injection":"disabled"}})

    def test_distinct_real_service_accounts(self):
        pods = {r["metadata"]["name"]: r["spec"] for r in fixtures() if r["kind"]=="Pod"}
        self.assertEqual(pods["approved-client"]["serviceAccountName"], "approved")
        self.assertEqual(pods["untrusted-client"]["serviceAccountName"], "untrusted")
        self.assertEqual(pods["plain-client"]["serviceAccountName"], "plain")
        self.assertTrue(all(p["automountServiceAccountToken"] is False for p in pods.values()))

    def test_http_service_protocol(self):
        for obj in fixtures():
            if obj["kind"] == "Service":
                self.assertEqual(obj["spec"]["ports"][0], {"name":"http","port":8080,
                    "targetPort":"http","protocol":"TCP"})

    def test_policy_scoped_to_server(self):
        for mode in ("PERMISSIVE","STRICT"):
            p=peer(mode)
            self.assertEqual(p["metadata"]["namespace"], MESH)
            self.assertEqual(p["spec"], {"selector":{"matchLabels":{"app":SERVER}},"mtls":{"mode":mode}})
        with self.assertRaises(ValueError):
            peer("DISABLE")

    def test_authorization_identity_and_method_path(self):
        a=authorization()
        self.assertEqual(a["apiVersion"], "security.istio.io/v1")
        self.assertEqual(a["spec"]["action"], "ALLOW")
        self.assertEqual(a["spec"]["rules"], [{"from":[{"source":{"principals":[PRINCIPAL]}}],
            "to":[{"operation":{"methods":["GET"],"paths":["/public"]}}]}])
        self.assertEqual(a["spec"]["selector"], {"matchLabels":{"app":SERVER}})

    def test_positive_requires_body_status_and_exit(self):
        self.assertTrue(classify(0, PUBLIC+"\n\n200","public"))
        self.assertTrue(classify(0, PRIVATE+"\n200","private"))
        for rc, body in ((1,PUBLIC+"\n200"),(0,PRIVATE+"\n200"),(0,PUBLIC+"\n403"),(0,"200")):
            self.assertFalse(classify(rc,body,"public"))

    def test_rbac_specific_denial(self):
        self.assertTrue(classify(0, "RBAC: access denied\n403","rbac"))
        for rc, body in ((0,"Forbidden\n403"), (1,"RBAC: access denied\n403"),
                         (0,"RBAC: access denied\n500"),(0,"\n403")):
            self.assertFalse(classify(rc,body,"rbac"))

    def test_plaintext_specific_failure(self):
        for rc in (52,56):
            self.assertTrue(classify(rc,"\n000","plaintext-rejected"))
        for rc, body in ((28,"\n000"),(6,"\n000"),(7,"\n000"),(0,"\n000"),
                         (56,"unexpected\n000"),(56,"\n403")):
            self.assertFalse(classify(rc,body,"plaintext-rejected"))

    def test_mtls_counter_accepts_exact_destination(self):
        self.assertEqual(mutual_tls_approved_total(sample(3)+"\n"+sample(2,source_principal=PRINCIPAL)),5)

    def test_mtls_counter_rejects_wrong_labels(self):
        for label,value in (("reporter","source"),("connection_security_policy","none"),
                            ("source_principal","spiffe://cluster.local/ns/mesh-demo/sa/untrusted"),
                            ("destination_service_name","other"),("destination_service_namespace",PLAIN),
                            ("response_code","403")):
            self.assertEqual(mutual_tls_approved_total(sample(99,**{label:value})),0)

    def test_mtls_counter_ignores_other_metrics(self):
        self.assertEqual(mutual_tls_approved_total(sample(1).replace("istio_requests_total","other_metric")),0)

    def test_mtls_counter_no_negative(self):
        with self.assertRaises(ValueError):
            mutual_tls_approved_total(sample(-1))

if __name__=="__main__":
    unittest.main()
