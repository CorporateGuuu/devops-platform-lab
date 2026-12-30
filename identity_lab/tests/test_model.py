import base64
import json
import unittest

from identity_lab.model import (NS, SA, POD, AUDIENCE, SUBJECT, fixtures, pod, secret,
                                bound_claims, valid_review, rejected_review, api_outcome,
                                loopback_endpoint)

UID = "fixture-uid"

def token(**override):
    payload = {"sub": SUBJECT, "aud": [AUDIENCE], "exp": 1600, "iat": 1000,
               "kubernetes.io": {"namespace": NS, "serviceaccount": {"name": SA},
                                 "pod": {"name": POD, "uid": UID}}}
    payload.update(override)
    return "header." + base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=") + ".signature"

class IdentityTests(unittest.TestCase):
    def test_claims_bound(self):
        self.assertEqual(bound_claims(token(), UID, AUDIENCE),
                         {"audiences": [AUDIENCE], "lifetimeSeconds": 600})

    def test_wrong_uid_rejected(self):
        with self.assertRaises(ValueError):
            bound_claims(token(), "other", AUDIENCE)

    def test_invalid_claims_rejected(self):
        for t in (token(sub="other"), token(aud=["other"]), token(exp=999),
                  token(exp=True), token(iat=None), "bad", token(**{"kubernetes.io": {}})):
            with self.subTest(), self.assertRaises(ValueError):
                bound_claims(t, UID, AUDIENCE)

    def test_positive_review_requires_authenticated_identity_and_audience(self):
        good = {"authenticated": True, "user": {"username": SUBJECT}, "audiences": [AUDIENCE]}
        self.assertTrue(valid_review(good, audience=AUDIENCE))
        for bad in ({}, {"authenticated": True}, {**good, "authenticated": 1},
                    {**good, "user": {"username": "other"}}, {**good, "audiences": ["other"]}):
            self.assertFalse(valid_review(bad, audience=AUDIENCE))

    def test_negative_review(self):
        for result in ({"authenticated": False}, {}, {"error": "token invalidated"}):
            self.assertTrue(rejected_review(result))
        for result in (None, {"authenticated": True}, {"user": {"username": SUBJECT}},
                       {"audiences": [AUDIENCE]}, {"error": "connection timeout"},
                       {"error": "webhook unavailable"}, {"authenticated": 0}):
            self.assertFalse(rejected_review(result))

    def test_api_positive(self):
        good = {"kind": "ConfigMap", "data": {"marker": "local-positive"}}
        self.assertTrue(api_outcome(200, good, "allowed"))
        self.assertFalse(api_outcome(200, {"data": {"marker": "local-positive"}}, "allowed"))
        self.assertFalse(api_outcome(200, {"kind": "ConfigMap", "data": {"marker": "wrong"}}, "allowed"))

    def test_api_denial_specific(self):
        good = {"reason": "Forbidden", "message": f"User {SUBJECT} cannot get resource"}
        self.assertTrue(api_outcome(403, good, "forbidden"))
        for code, body in ((401, good), (500, good), (403, {"reason": "Forbidden"}),
                           (403, {**good, "message": "other identity"})):
            self.assertFalse(api_outcome(code, body, "forbidden"))
        self.assertTrue(api_outcome(401, {"reason": "Unauthorized"}, "unauthorized"))
        self.assertFalse(api_outcome(403, good, "unauthorized"))

    def test_scope(self):
        role = next(x for x in fixtures() if x["kind"] == "Role")
        self.assertEqual(role["rules"], [{"apiGroups": [""], "resources": ["configmaps"],
                                         "resourceNames": ["allowed"], "verbs": ["get"]}])
        self.assertEqual(role["metadata"]["namespace"], NS)

    def test_explicit_token_projection(self):
        spec = pod()["spec"]
        self.assertFalse(spec["automountServiceAccountToken"])
        self.assertEqual(spec["serviceAccountName"], SA)
        sources = spec["volumes"][0]["projected"]["sources"]
        self.assertNotIn("audience", sources[0]["serviceAccountToken"])
        self.assertEqual(sources[1]["serviceAccountToken"]["audience"], AUDIENCE)
        self.assertEqual(sources[1]["serviceAccountToken"]["expirationSeconds"], 600)
        self.assertEqual(spec["containers"][0]["imagePullPolicy"], "Never")
        self.assertTrue(all(m["readOnly"] for m in spec["containers"][0]["volumeMounts"]))

    def test_update_has_resource_version(self):
        obj = secret("synthetic", "12")
        self.assertEqual(obj["metadata"]["resourceVersion"], "12")
        self.assertEqual(base64.b64decode(obj["data"]["credential"]), b"synthetic")
        self.assertNotIn("stringData", obj)

    def test_endpoint_scope(self):
        self.assertEqual(loopback_endpoint("https://127.0.0.1:12345"), "https://127.0.0.1:12345")
        for bad in ("http://localhost:12345", "https://example.com", "https://127.0.0.1/x",
                    "https://user@127.0.0.1", "https://localhost?a=1"):
            with self.assertRaises(ValueError):
                loopback_endpoint(bad)

if __name__ == "__main__":
    unittest.main()
