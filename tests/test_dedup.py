import os
import tempfile
import unittest
from dedup import AlertDeduplicator, compute_alert_hash


class TestDeduplication(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.dedup = AlertDeduplicator(db_path=self.tmp.name)

    def tearDown(self) -> None:
        if os.path.exists(self.tmp.name):
            os.remove(self.tmp.name)

    def test_hash_normalizes_case_whitespace_and_keyword_order(self) -> None:
        h1 = compute_alert_hash("OSINT-Feed", ["beta", "alpha"], "Leak   found\nnow")
        h2 = compute_alert_hash("  osint-feed ", ["ALPHA", "beta", "alpha"], "leak found now")
        self.assertEqual(h1, h2)

    def test_claim_once_blocks_duplicate_and_persists_across_instances(self) -> None:
        digest = compute_alert_hash("Feed-A", ["example.com"], "Match on example.com")
        self.assertTrue(self.dedup.claim_if_new(digest, "Feed-A", ["example.com"]))
        self.assertFalse(self.dedup.claim_if_new(digest, "Feed-A", ["example.com"]))

        reopened = AlertDeduplicator(db_path=self.tmp.name)
        self.assertFalse(reopened.claim_if_new(digest, "Feed-A", ["example.com"]))

    def test_release_allows_retry_after_failed_send(self) -> None:
        digest = compute_alert_hash("Feed-A", ["example.com"], "Retry test")
        self.assertTrue(self.dedup.claim_if_new(digest, "Feed-A", ["example.com"]))
        self.dedup.release(digest)
        self.assertTrue(self.dedup.claim_if_new(digest, "Feed-A", ["example.com"]))


if __name__ == "__main__":
    unittest.main()
