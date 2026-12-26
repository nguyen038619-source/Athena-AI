"""Check lossless deduplication, public-only capture and verified compaction."""
import gzip
import importlib.util
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("vault", Path(__file__).resolve().parents[1]/"scripts/conversation_vault.py")
vault = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(vault)


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()

    def tearDown(self): self.temp.cleanup()

    def payload(self):
        return {"captured_at": "2026-12-26T12:00:00+00:00", "threads": [], "messages": [
            {"thread_id": "thread", "turn_id": "turn", "message_id": "z-user", "message_order": 0,
             "role": "user", "phase": "user", "text": "Please preserve the UI.\nNext line."},
            {"thread_id": "thread", "turn_id": "turn", "message_id": "a-reply", "message_order": 1,
             "role": "assistant", "phase": "final_answer", "text": "Done."},
            {"role": "assistant", "phase": "analysis", "text": "PRIVATE SHOULD NEVER BE STORED"}]}

    def test_public_only_lossless_and_deduplicated(self):
        payload = self.payload()
        self.assertEqual(vault.ingest(self.root, payload, "Asia/Saigon")["added_messages"], 2)
        path, _ = vault.daily_paths(self.root, "2026-12-26")
        first = path.read_bytes()
        self.assertEqual(vault.ingest(self.root, payload, "Asia/Saigon")["added_messages"], 0)
        self.assertEqual(first, path.read_bytes())
        rows = vault.load_messages(path)
        self.assertEqual(rows[0]["text"], payload["messages"][0]["text"])
        self.assertEqual([r["role"] for r in rows], ["user", "assistant"])
        self.assertNotIn("PRIVATE SHOULD", gzip.decompress(first).decode())

    def test_secret_redaction(self):
        result, changed = vault.redact("Bearer "+"a"*32+" and sk-"+"b"*32)
        self.assertTrue(changed); self.assertNotIn("a"*32, result); self.assertNotIn("b"*32, result)

    def test_progress_upsert_and_monthly_lossless_archive(self):
        vault.ingest(self.root, self.payload(), "Asia/Saigon")
        record = {"id": "work", "date": "2026-12-26", "status": "in_progress", "summary": "Testing"}
        vault.record(self.root, record, "Asia/Saigon")
        vault.record(self.root, dict(record, status="completed"), "Asia/Saigon")
        original = {p.name: p.read_bytes() for p in (self.root/"daily").iterdir()}
        self.assertEqual(len(json.loads(original["2026-12-26.work.json"])["work"]), 1)
        vault.compact(self.root, "2027-01")
        self.assertEqual(list((self.root/"daily").iterdir()), [])
        with tarfile.open(self.root/"archives/2026-12.tar.gz") as archive:
            self.assertEqual({m.name: archive.extractfile(m).read() for m in archive.getmembers()}, original)

    def test_traversal_and_symlink_refused(self):
        with self.assertRaises(ValueError): vault.daily_paths(self.root, "../2026-12-26")
        outside = self.root/"outside"; outside.mkdir()
        (self.root/"daily").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError): vault.ingest(self.root, self.payload(), "Asia/Saigon")
        self.assertEqual(list(outside.iterdir()), [])


if __name__ == "__main__": unittest.main()
