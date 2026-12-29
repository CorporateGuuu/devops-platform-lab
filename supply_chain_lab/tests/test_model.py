import base64
from copy import deepcopy
import json
import unittest
from supply_chain_lab import model as m


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.ref = "127.0.0.1:5000/platform/catalog@sha256:" + "a" * 64
        self.commit = "b" * 40
        self.sbom = json.dumps({"bomFormat": "CycloneDX", "components": [
            {"purl": "pkg:maven/example/test@1"}, {"purl": "pkg:apk/alpine/busybox@1"}]}).encode()
        self.expected = m.checked_expected(self.ref, self.commit, "c" * 64,
                                           "sha256:" + "d" * 64, self.sbom, "e" * 32)
        self.stmt = {"_type": "https://in-toto.io/Statement/v0.1", "predicateType": m.PREDICATE_TYPE,
                     "subject": [{"name": self.expected["repository"], "digest": {"sha256": "a" * 64}}],
                     "predicate": m.predicate(self.expected)}

    def test_positive(self):
        self.assertTrue(m.verify_statement(self.stmt, self.expected))
        self.assertEqual(self.expected["components"], 2)

    def test_mutable_and_external_refs_refused(self):
        for ref in ("127.0.0.1:5000/platform/catalog:latest",
                    self.ref.replace("127.0.0.1", "example.com"),
                    self.ref.replace("5000", "99999"), self.ref.replace("sha256:", "sha512:")):
            with self.subTest(ref=ref), self.assertRaises(m.GateError):
                m.split_ref(ref)

    def test_subject_mismatch(self):
        self.stmt["subject"][0]["digest"]["sha256"] = "f" * 64
        with self.assertRaisesRegex(m.GateError, "subject"):
            m.verify_statement(self.stmt, self.expected)

    def test_subject_name_mismatch(self):
        self.stmt["subject"][0]["name"] = "other"
        with self.assertRaisesRegex(m.GateError, "subject"):
            m.verify_statement(self.stmt, self.expected)

    def test_duplicate_subject(self):
        self.stmt["subject"] *= 2
        with self.assertRaises(m.GateError):
            m.verify_statement(self.stmt, self.expected)

    def test_wrong_commit(self):
        expected = {**self.expected, "commit": "f" * 40}
        with self.assertRaisesRegex(m.GateError, "source"):
            m.verify_statement(self.stmt, expected)

    def test_dependency_mismatch(self):
        expected = {**self.expected, "jar": "e" * 64}
        with self.assertRaisesRegex(m.GateError, "dependency"):
            m.verify_statement(self.stmt, expected)

    def test_wrong_builder(self):
        self.stmt["predicate"]["runDetails"]["builder"]["id"] = "not trusted"
        with self.assertRaisesRegex(m.GateError, "builder"):
            m.verify_statement(self.stmt, self.expected)

    def test_invocation_replay(self):
        with self.assertRaisesRegex(m.GateError, "invocation"):
            m.verify_statement(self.stmt, {**self.expected, "invocation": "a" * 32})

    def test_cosign_legacy_invocation_spelling(self):
        metadata = self.stmt["predicate"]["runDetails"]["metadata"]
        metadata["invocationID"] = metadata.pop("invocationId")
        self.assertTrue(m.verify_statement(self.stmt, self.expected))
        metadata["invocationId"] = "a" * 32
        with self.assertRaisesRegex(m.GateError, "invocation"):
            m.verify_statement(self.stmt, self.expected)

    def test_sbom_tampering(self):
        altered = self.sbom + b" "
        expected = m.checked_expected(self.ref, self.commit, "c" * 64, "sha256:" + "d"*64, altered, "e"*32)
        with self.assertRaisesRegex(m.GateError, "SBOM"):
            m.verify_statement(self.stmt, expected)

    def test_empty_or_partial_sbom(self):
        for data in (b"{}", b'{"bomFormat":"CycloneDX","components":[]}', b"bad"):
            with self.subTest(data=data), self.assertRaises(m.GateError):
                m.sbom_inventory(data)

    def test_missing_provenance(self):
        del self.stmt["predicate"]["runDetails"]["byproducts"]
        with self.assertRaises(m.GateError):
            m.verify_statement(self.stmt, self.expected)

    def test_dsse_envelope_only(self):
        envelope = {"payloadType": "application/vnd.in-toto+json",
                    "payload": base64.b64encode(json.dumps(self.stmt).encode()).decode(),
                    "signatures": [{"sig": "already-verified-by-cosign"}]}
        output = json.dumps(envelope)
        self.assertEqual(m.decode_verified_envelope(output), self.stmt)
        for bad in (output + "\n" + output, json.dumps(self.stmt), "{}", "", '{"payload":"!"}'):
            with self.subTest(bad=bad[:50]), self.assertRaises(m.GateError):
                m.decode_verified_envelope(bad)

    def test_wrong_predicate_type(self):
        self.stmt["predicateType"] = "custom"
        with self.assertRaises(m.GateError):
            m.verify_statement(self.stmt, self.expected)


if __name__ == "__main__":
    unittest.main()
