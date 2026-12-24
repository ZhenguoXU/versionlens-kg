import copy
import unittest

from changes import load_change_events, validate_change_events
from evidence import load_evidence


class TestChangeEvents(unittest.TestCase):
    def setUp(self):
        self.evidence = load_evidence()
        self.events = load_change_events(evidence=self.evidence)

    def test_distinct_signature_and_behavior_events(self):
        self.assertEqual({event["change_type"] for event in self.events}, {"signature", "behavior"})
        behavior = next(e for e in self.events if e["change_type"] == "behavior")
        self.assertEqual(behavior["trigger"]["component"], "**")
        self.assertEqual(behavior["evidence_roles"]["before"], ["glob-terminal-star-312"])
        self.assertEqual(behavior["evidence_roles"]["after"], ["glob-terminal-star-313"])
        self.assertEqual(behavior["evidence_roles"]["downstream"], ["iterdir-nondirectory-313"])

    def test_wrong_version_fact_api_and_missing_evidence_are_rejected(self):
        for role, eid in [
            ("before", "glob-terminal-star-313"),
            ("after", "glob-signature-313"),
            ("after", "iterdir-nondirectory-313"),
            ("after", "missing-id"),
            ("downstream", "glob-terminal-star-313"),
        ]:
            with self.subTest(role=role, eid=eid):
                event = copy.deepcopy(self.events[1])
                event["evidence_roles"][role] = [eid]
                with self.assertRaises(ValueError):
                    validate_change_events([event], self.evidence)

    def test_invalid_direction_trigger_missing_roles_and_duplicate_id(self):
        for field, value in [
            ("source_version", "3.13"), ("target_version", "3.14"),
            ("api", "pathlib.Path.rglob"), ("trigger", {"kind": "anything"}),
            ("evidence_roles", {}), ("before", None),
        ]:
            with self.subTest(field=field):
                event = copy.deepcopy(self.events[1])
                event[field] = value
                with self.assertRaises(ValueError):
                    validate_change_events([event], self.evidence)
        with self.assertRaises(ValueError):
            validate_change_events([self.events[0], self.events[0]], self.evidence)

    def test_removed_required_evidence_fails_validation(self):
        evidence = [r for r in self.evidence if r["evidence_id"] != "glob-terminal-star-312"]
        with self.assertRaises(ValueError):
            load_change_events(evidence=evidence)

    def test_no_signature_fact_is_replaced_by_behavior_fact(self):
        event = copy.deepcopy(self.events[0])
        event["evidence_roles"]["after"] = ["glob-terminal-star-313"]
        with self.assertRaises(ValueError):
            validate_change_events([event], self.evidence)
