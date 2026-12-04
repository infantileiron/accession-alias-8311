from copy import deepcopy

from app import search as search_module
from app.domain.contracts import POLICY, RECORDS
from app.domain.engine import plan, render
from app.postings import MemoryIndex, catalog_for, lookup
from tests.support import CatalogCase, VIEWER, nonempty_example


class IndexTests(CatalogCase):
    def test_prefilter_matches_full_scan(self):
        self.seed()
        index = MemoryIndex.from_records(RECORDS)
        policy = deepcopy(POLICY)
        queries = [
            {"text": "leaf rush"},
            {"text": "leaf rush", "mode": "room"},
            {"text": "river cane"},
            {"text": "river cane", "origin": "south", "mode": "scan"},
            {"text": "river cane", "origin": "north"},
            {"text": "leaf rush marsh"},
            {"text": "leaf rush warehouse"},
            {"text": "AC-118"},
            {"text": "AC-222", "mode": "room"},
            {"text": "reed"},
            {"text": "marsh"},
            {"text": "restricted"},
            {"text": "leaf rush", "limit": 1},
            {"text": "leaf rush", "origin": "   "},
        ]
        for query in queries:
            with self.subTest(query=query):
                resolved = plan(query, policy, index)
                candidates = [row for row in RECORDS if row["id"] in resolved["ids"]]
                fast = render(candidates, resolved)
                slow = render(RECORDS, plan(query, policy, index))
                self.assertEqual(fast, slow)

    def test_origin_and_mode_filter_before_ambiguity(self):
        query = {"text": "river cane", "origin": "south", "mode": "scan"}
        resolved = plan(query, POLICY, MemoryIndex.from_records(RECORDS))
        # Filtering first leaves a single Arundo donax candidate, so no ambiguity is raised.
        self.assertNotIn("ambiguous_alias", resolved["metadata"]["warnings"])
        candidates = [row for row in RECORDS if row["id"] in resolved["ids"]]
        self.assertEqual(render(candidates, resolved)["items"][0]["id"], "AC-222")
        ambiguous = plan({"text": "river cane"}, POLICY, MemoryIndex.from_records(RECORDS))
        self.assertEqual(ambiguous["metadata"]["warnings"], ["ambiguous_alias"])

    def test_frequent_term_is_not_truncated(self):
        generation = self.seed()
        events = [{"id": f"F-{number:03d}", "sequence": 1,
                   "record": {"taxon": f"filler {number}", "common": ["leaf rush"],
                              "tags": ["marsh"], "origin": "east", "status": "available",
                              "shelf": "E09"}}
                  for number in range(300)]
        events.append({"id": "ZZZ-104", "sequence": 1,
                       "record": {"taxon": "juncus effusus", "common": ["soft rush"],
                                  "tags": ["marsh"], "origin": "east", "status": "available",
                                  "shelf": "B12"}})
        self.edit("ingest", {"events": events}, "bulk")
        published = self.edit("publish", {"expected_generation": generation, "revision": 1}, "bulk-publish")
        with self.catalog.store.transaction() as db:
            found = lookup(db, published["generation"], "leaf rush")
        # Every matching document is returned; a frequent term never hides the target.
        self.assertIn("ZZZ-104", found)
        self.assertGreaterEqual(len(found), 301)

    def test_dictionary_only_publish_reuses_catalog_index(self):
        generation = self.seed()
        staged = self.edit("stage", {"policy": {**POLICY, "revision": "winter-03",
                            "aliases": {**POLICY["aliases"], "ink reed": ["arundo donax"]}}}, "stage")
        published = self.edit("publish", {"expected_generation": generation,
                                           "revision": staged["revision"]}, "publish")
        with self.catalog.store.transaction() as db:
            first = catalog_for(db, generation)
            second = catalog_for(db, published["generation"])
            indexed = {row[0] for row in db.execute("SELECT DISTINCT catalog FROM postings").fetchall()}
        self.assertEqual(first, second)
        self.assertEqual(indexed, {first})
        self.assertEqual(self.catalog.search(VIEWER, {"text": "ink reed"})["items"][0]["id"], "AC-222")

    def test_catalog_change_rebuilds_only_new_index(self):
        generation = self.seed()
        self.edit("ingest", {"events": [{"id": "NEW-1", "sequence": 1,
                              "record": {"taxon": "carex lurida", "common": ["wool grass"],
                                         "tags": ["marsh"], "origin": "north",
                                         "status": "available", "shelf": "C07"}}]}, "ingest")
        published = self.edit("publish", {"expected_generation": generation, "revision": 1}, "publish")
        with self.catalog.store.transaction() as db:
            self.assertNotEqual(catalog_for(db, generation), catalog_for(db, published["generation"]))
        self.assertEqual(self.catalog.search(VIEWER, {"text": "carex lurida"})["items"][0]["id"], "NEW-1")

    def test_search_loads_only_candidates(self):
        self.seed()
        query, expected = nonempty_example()
        loaded = []
        original = search_module.snapshot_rows

        def watch(db, release, ids):
            loaded.append(sorted(ids))
            return original(db, release, ids)

        search_module.snapshot_rows = watch
        try:
            result = self.catalog.search(VIEWER, query)
        finally:
            search_module.snapshot_rows = original
        self.assertEqual(result["items"][0]["id"], expected)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0], ["AC-104"])
