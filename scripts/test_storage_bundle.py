"""Small synthetic fixtures only. Test real file IO, deterministic packaging and reuse."""
from pathlib import Path
import hashlib
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import storage_bundle as sb


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.store = root / "batch"
        self.out = root / "export"
        self.out.mkdir()
        self.rows = []
        for label, path, payload in [
            ("text", "story/one.txt", b"entry"),
            ("text", "story/copy.txt", b"entry"),
            ("display", "covers/thumb.png", b"thumb"),
            ("media", "art/view.png", b"thumb"),
            ("media", "voice/a.ogg", b"sound"),
            ("original", "source/track", b"sound"),
            ("research", "evidence/topic", b"field"),
            ("export", "old/demo.zip", b"private"),
            ("temporary", "tmp/debug.bin", b"trace"),
        ]:
            h = hashlib.sha256(payload).hexdigest()
            self.rows.append(dict(work="river", edition="en", role=label, path=path, sha256=h, size=len(payload)))
            if label in ("export", "temporary"):
                continue
            p = self.store / sb.member(h)
            if not p.is_file():
                p.parent.mkdir(parents=True)
                p.write_bytes(payload)

    def make(self, **kwargs):
        return sb.build(self.store, self.rows, destination=self.out, **kwargs)

    def test_preview_does_not_materialize(self):
        preview = sb.build(self.store / "missing", self.rows)
        self.assertEqual(preview["state"], "preview")
        self.assertEqual(preview["objects"], 2)
        self.assertEqual(preview["references"], 3)
        self.assertFalse(list(self.out.iterdir()))

    def test_dedup_determinism_and_reuse(self):
        first = self.make(tracks=["voice"])
        target = self.out / first["name"]
        identity = target.stat()
        self.assertEqual(first["objects"], 3)
        self.assertEqual(first["references"], 4)
        self.rows.reverse()
        again = self.make(tracks=["voice"])
        self.assertEqual(again["state"], "reused")
        self.assertEqual(again["sha256"], first["sha256"])
        self.assertEqual(target.stat().st_mtime_ns, identity.st_mtime_ns)
        with zipfile.ZipFile(target) as z:
            self.assertEqual(len(z.infolist()), 4)
            doc = json.loads(z.read("selection.json"))
            values = {r["path"]: z.read(sb.member(t["sha256"])) for t in doc["objects"] for r in t["refs"]}
            self.assertEqual(values["voice/a.ogg"], b"sound")
            self.assertEqual(values["story/copy.txt"], values["story/one.txt"])
            self.assertEqual(set(values), {"voice/a.ogg", "story/one.txt", "story/copy.txt", "covers/thumb.png"})
        extra = self.make(roles=["media", "original", "research"])
        self.assertNotEqual(extra["name"], first["name"])
        self.assertEqual((extra["references"], extra["objects"]), (7, 4))

    def test_cold_original_not_required_for_reading(self):
        (self.store / sb.member(self.rows[5]["sha256"])).unlink()
        self.assertEqual(self.make()["state"], "created")
        with self.assertRaises(FileNotFoundError):
            self.make(roles=["original"])
        self.assertEqual(len(list(self.out.iterdir())), 1)

    def test_reject_tamper(self):
        target = self.out / self.make()["name"]
        with target.open("r+b") as f:
            f.seek(60)
            f.write(b"!")
        altered = target.read_bytes()
        with self.assertRaises((ValueError, zipfile.BadZipFile)):
            self.make()
        self.assertEqual(target.read_bytes(), altered)

    def test_bad_source_no_partial_and_no_alias(self):
        f = self.store / sb.member(self.rows[0]["sha256"])
        f.write_bytes(b"other")
        with self.assertRaises(ValueError):
            self.make()
        self.assertFalse(list(self.out.iterdir()))
        with self.assertRaises(ValueError):
            sb.build(self.store, self.rows, destination=self.store)
        with patch.object(sb.shutil, "disk_usage", return_value=type("FS", (), {"free": 0})):
            with self.assertRaises(ValueError):
                self.make()
        self.assertFalse(list(self.out.iterdir()))

    def test_unknown_or_ambiguous_coverage(self):
        for kwargs in [{"roles": ["temporary"]}, {"tracks": ["absent"]},
                       {"roles": ["media"], "tracks": ["voice"]}]:
            with self.assertRaises(ValueError):
                self.make(**kwargs)
        self.rows[3]["work"] = "other"
        with self.assertRaises(ValueError):
            self.make()
        self.assertFalse(list(self.out.iterdir()))


if __name__ == "__main__":
    unittest.main()
