from copy import deepcopy
from unittest import TestCase

from app.domain.contracts import DEMOS, OTHER_POLICY, POLICY, RECORDS
from app.domain.engine import evaluate
from app.domain.workflow import apply


class AliasTests(TestCase):
    def test_demos(self):
        for query, expected in DEMOS:
            with self.subTest(query=query):
                items = evaluate(query, RECORDS, POLICY, {})["items"]
                self.assertEqual(items[0]["id"] if items else None, expected)

    def test_rewrite_trace_and_disambiguation(self):
        result = evaluate({"text": "River Cane"}, RECORDS, POLICY, {})
        self.assertEqual(result["metadata"]["warnings"], ["ambiguous_alias"])
        self.assertEqual(result["metadata"]["ask"], ["arundinaria gigantea", "arundo donax"])
        self.assertEqual(result["metadata"]["rewrites"][0]["alias"], "river cane")

    def test_stray_word_refines_or_rejects(self):
        self.assertEqual(evaluate({"text": "leaf rush marsh"}, RECORDS, POLICY, {})["items"][0]["id"], "AC-104")
        self.assertEqual(evaluate({"text": "leaf rush warehouse"}, RECORDS, POLICY, {})["items"], [])

    def test_scan_and_room_filter(self):
        self.assertEqual(evaluate({"text": "AC-222", "mode": "room"}, RECORDS, POLICY, {})["items"], [])
        result = evaluate({"text": "ＡＣ－２２２", "mode": "scan"}, RECORDS, POLICY, {})
        self.assertEqual(result["items"][0]["handoff"], "send_public_scan")

    def test_release_requires_current_preview(self):
        draft = deepcopy(OTHER_POLICY)
        check = apply("preview_dictionary", {"dictionary": draft}, RECORDS, POLICY, {})["response"]
        self.assertTrue(check["passed"])
        with self.assertRaises(ValueError):
            apply("publish_dictionary", {"dictionary": draft, "proof": "bad"}, RECORDS, POLICY, {})
        changed = apply("set_access", {"id": "AC-104", "status": "image_only"}, RECORDS, POLICY, {})["changes"][0]
        revised_catalog = [changed if row["id"] == changed["id"] else row for row in RECORDS]
        with self.assertRaises(ValueError):
            apply("publish_dictionary", {"dictionary": draft, "proof": check["proof"]}, revised_catalog, POLICY, {})
        live = apply("publish_dictionary", {"dictionary": draft, "proof": check["proof"]}, RECORDS, POLICY, {})["policy"]
        self.assertEqual(evaluate({"text": "ink reed"}, RECORDS, live, {})["items"][0]["id"], "AC-222")

    def test_failed_release_check_is_visible(self):
        draft = deepcopy(OTHER_POLICY)
        draft["checks"][-1]["expected_id"] = "AC-104"
        detail = apply("preview_dictionary", {"dictionary": draft}, RECORDS, POLICY, {})["response"]
        self.assertFalse(detail["passed"])
        self.assertEqual(detail["checks"][-1]["actual_id"], "AC-222")

    def test_normalization_collisions_fail(self):
        draft = deepcopy(OTHER_POLICY)
        draft["aliases"]["Ｌｅａｆ Ｒｕｓｈ"] = ["juncus articulatus"]
        with self.assertRaises(ValueError):
            apply("preview_dictionary", {"dictionary": draft}, RECORDS, POLICY, {})

    def test_chained_alias_and_bad_requests_fail(self):
        draft = deepcopy(OTHER_POLICY)
        draft["aliases"]["spring rush"] = ["leaf rush"]
        with self.assertRaises(ValueError):
            apply("preview_dictionary", {"dictionary": draft}, RECORDS, POLICY, {})
        for bad in ({"text": "..."}, {"text": "a", "mode": "outside"}, {"text": "q", "limit": True}):
            with self.assertRaises(ValueError):
                evaluate(bad, RECORDS, POLICY, {})
