"""End-to-end tests of read-once ranges, hot/cold separation, replay and independent packaging."""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import storage_bundle as sb
from storage_capture import capture
from common import read_json


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = Path(self.tmp.name).resolve()
        self.src, self.out, self.exports = [home / n for n in ("source", "batch", "exports")]
        self.src.mkdir()
        self.exports.mkdir()
        self.data = b"123456789a"
        self.file = self.src / "letters.txt"
        self.file.write_bytes(self.data)
        items, uses = [], {}
        for key, role, lo, size in [("text", "text", 0, 6), ("line", "text", 2, 3),
                                     ("icon", "display", 0, 6), ("raw", "original", 0, 10),
                                     ("art", "media", 5, 5), ("raw2", "original", 1, 5)]:
            payload = self.data[lo:lo + size]
            h = hashlib.sha256(payload).hexdigest()
            items.append(dict(id=key, member=key, path=self.file.name, offset=lo, length=size,
                              container_bytes=10, sha256=h, kind="slice"))
            uses[key] = dict(path=key + "/example", role=role)
        self.spec = dict(schema="galgame.storage.capture.2", work="letters", uses=uses,
                         plan=dict(schema="galgame.ranges.1", edition="demo.jp", mode="sample", batch="sample",
                                   scope="synthetic ranges", max_members=6, max_bytes=35, items=items))

    def test_capture_export_without_originals(self):
        self.assertEqual(capture(self.spec, self.src)["primary_bytes"], 21)
        self.assertFalse(self.out.exists())
        result = capture(self.spec, self.src, self.out)
        self.assertEqual((result["references"], result["objects"], result["windows"]), (6, 3, 2))
        self.assertEqual((result["requested_bytes"], result["payload_bytes"]), (35, 21))
        self.assertEqual(len(list((self.out / "objects").glob("*/*"))), 3)
        self.assertEqual(capture(self.spec, self.src, self.out)["primary_reads"], 0)
        self.assertEqual(self.file.read_bytes(), self.data)
        rows = read_json(self.out / result["inventory"])
        original = self.out / sb.member(hashlib.sha256(self.data).hexdigest())
        original.unlink()
        self.file.unlink()
        r = sb.build(self.out, rows, destination=self.exports)
        self.assertEqual((r["references"], r["objects"]), (3, 2))
        with zipfile.ZipFile(self.exports / r["name"]) as z:
            self.assertEqual(z.read(sb.member(hashlib.sha256(b"345").hexdigest())), b"345")
            self.assertNotIn(b"original", z.read("selection.json"))
        with self.assertRaises(FileNotFoundError):
            sb.build(self.out, rows, roles=["original"], destination=self.exports)
        self.assertEqual(len(list(self.exports.iterdir())), 1)

    def test_wrong_child_digest_no_published_inventory(self):
        self.spec["plan"]["items"][1]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            capture(self.spec, self.src, self.out)
        self.assertFalse(list(self.out.rglob("inventory.json")))

    def test_bad_windows(self):
        result = capture(self.spec, self.src, self.out)
        doc = read_json(self.out / result["inventory"])
        for offset in [-1, True, 6, 10**100]:
            sample = deepcopy(doc)
            sample["windows"][self.spec["plan"]["items"][1]["sha256"]][1] = offset
            with self.assertRaises(ValueError):
                sb.build(self.out, sample)
        child = next(iter(doc["windows"]))
        doc["windows"][child][0] = child
        with self.assertRaises(ValueError):
            sb.build(self.out, doc)

    def test_incremental_same_work(self):
        first = capture(self.spec, self.src, self.out)
        newer = deepcopy(self.spec)
        newer["plan"]["mode"] = "incremental"
        newer["plan"]["edition"] = "demo.two"
        later = capture(newer, self.src, self.out)
        self.assertEqual(later["shared_hits"], 3)
        self.assertEqual(len(list((self.out / "objects").glob("*/*"))), 3)
        self.assertNotEqual(first["inventory"], later["inventory"])
        self.assertTrue((self.out / first["inventory"]).is_file())
        newer["work"] = "other"
        with self.assertRaises(ValueError):
            capture(newer, self.src, self.out)
        newer["work"] = "letters"
        newer["plan"]["edition"] = "demo.three"
        self.file.write_bytes(b"b" * len(self.data))
        with self.assertRaises(ValueError):
            capture(newer, self.src, self.out)
        self.assertEqual(len(list(self.out.rglob("inventory.json"))), 2)

    def test_standalone(self):
        info = capture(self.spec, self.src, self.out, work_store=False)
        self.assertEqual(info["inventory"], "inventory.json")
        self.assertTrue((self.out / info["inventory"]).is_file())

    def test_no_undeclared_or_transient_capture(self):
        for role in ("temporary", "export"):
            bad = deepcopy(self.spec)
            bad["uses"]["raw2"]["role"] = role
            with self.assertRaises(ValueError):
                capture(bad, self.src)
        del self.spec["uses"]["raw2"]
        with self.assertRaises(ValueError):
            capture(self.spec, self.src)


if __name__ == "__main__":
    unittest.main()
