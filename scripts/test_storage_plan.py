"""storage_plan 的纯合成单元测试，不访问真实数据或文件系统。"""

import copy
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import unittest

from storage_plan import plan

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64
SHA_D = "d" * 64
_ROLES = ("original", "text", "display", "research", "media", "model",
          "temporary", "export")


def row(work="w", edition="e", role="text", path="p.bin", size=1, sha=SHA_A):
    return {"work": work, "edition": edition, "role": role,
            "path": path, "size": size, "sha256": sha}


class PlanTests(unittest.TestCase):
    def test_metrics_objects_and_refs(self):
        rows = [
            row("w1", "e1", "original", "w1/a.png", 100, SHA_A),
            row("w1", "e1", "display", "w1/b.png", 100, SHA_A),
            row("w2", "e2", "text", "w2/t.txt", 100, SHA_B),
            row("w2", "e2", "media", "w2/m.bin", 300, SHA_C),
            row("w2", "e2", "model", "w2/shared.bin", 300, SHA_C),
            row("w1", "e1", "temporary", "w1/tmp.bin", 40, SHA_D),
            row("w1", "e1", "export", "w1/out.zip", 40, SHA_D),
            row("w2", "e2", "export", "w2/out-a.bin", 100, SHA_A),
        ]
        out = plan(rows)
        self.assertEqual(
            {k: out[k] for k in ("input_bytes", "resident_bytes", "unique_bytes",
                                 "avoidable_bytes", "transient_bytes")},
            {"input_bytes": 1080, "resident_bytes": 900, "unique_bytes": 500,
             "avoidable_bytes": 400, "transient_bytes": 180},
        )
        self.assertEqual([o["sha256"] for o in out["objects"]], [SHA_A, SHA_B, SHA_C])
        self.assertEqual(out["objects"][0]["refs"], [
            {"work": "w1", "edition": "e1", "role": "original", "path": "w1/a.png"},
            {"work": "w1", "edition": "e1", "role": "display", "path": "w1/b.png"},
        ])
        self.assertEqual(out["objects"][1]["size"], 100)  # 同大小不同摘要不合并
        self.assertEqual([r["path"] for r in out["objects"][2]["refs"]],
                         ["w2/m.bin", "w2/shared.bin"])

    def test_roles_empty_purity_and_determinism(self):
        for role in _ROLES:
            with self.subTest(role=role):
                out = plan([row(role=role, path="a/b.bin")])
                transient = role in ("temporary", "export")
                self.assertEqual(out["resident_bytes"], 0 if transient else 1)
                self.assertEqual(out["transient_bytes"], 1 if transient else 0)
                self.assertEqual(len(out["objects"]), 0 if transient else 1)
        self.assertEqual(plan([]), {
            "input_bytes": 0, "resident_bytes": 0, "unique_bytes": 0,
            "avoidable_bytes": 0, "transient_bytes": 0, "objects": [],
        })
        rows = [row("w1", "e1", "original", "a/b.bin", 7, SHA_A),
                row("w1", "e1", "display", "a/c.bin", 7, SHA_A)]
        snapshot = copy.deepcopy(rows)
        first = plan(rows)
        self.assertEqual(rows, snapshot)
        self.assertEqual(first, plan(rows))

    def test_field_and_value_validation(self):
        good = row(work="-w_1", edition="E_2", path=".hidden/文件 1.bin")
        self.assertEqual(plan([good])["resident_bytes"], 1)
        for bad in (None, [], {**good, "extra": 1},
                    {k: v for k, v in good.items() if k != "sha256"}):
            with self.assertRaises(ValueError):
                plan([bad])
        with self.assertRaises(ValueError):
            plan((good,))
        cases = [
            ("work", ""), ("work", "a b"), ("work", "a/b"), ("work", "é"),
            ("work", "a" * 33), ("edition", "a..b"), ("edition", ".a"), ("edition", "a."), ("edition", "nul.1"), ("edition", None),
            ("role", "archive"), ("role", ["text"]), ("path", 1),
            ("size", True), ("size", -1), ("size", 1.0), ("size", "1"),
            ("sha256", SHA_A.upper()), ("sha256", SHA_A[:-1]),
            ("sha256", "g" * 64),
        ]
        for field, bad in cases:
            with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                plan([{**good, field: bad}])

    def test_path_validation(self):
        bad_paths = [
            "", "/abs", "a//b", "a/./b", "a/../b", "a/", "a\\b",
            "C:/x", "C:x", "a:stream", "a\x00b", "a\nb", "a\x7fb",
            "CON", "con.txt", "a/NUL", "COM1.log", "a/LPT9",
            "a./b", "a /b", " a/b", "a/<b", 'a"b', "a|b", "a?b", "a*b",
        ]
        for path in bad_paths:
            with self.subTest(path=path), self.assertRaises(ValueError):
                plan([row(path=path)])
        plan([row(path=".hidden/a b/文件-1_2.txt")])
        for first, second in (("a/b", "a/b"), ("a/b", "A/B"), ("ü/ß", "Ü/SS")):
            with self.subTest(first=first, second=second):
                with self.assertRaises(ValueError):
                    plan([row(work="w1", path=first), row(work="w2", path=second)])

    def test_namespaces(self):
        for path in ['Nul.bin', 'cOm².txt', 'LPT0', 'a' * 256, '\ud800', 'prn .log']:
            with self.assertRaises(ValueError):
                plan([row(path=path)])
        for a, b in [('café', 'cafe\u0301'), ('a', 'A/b/c'), ('a/b', 'A')]:
            with self.assertRaises(ValueError):
                plan([row(path=a), row(path=b)])
        for key in ['work','edition']:
            with self.assertRaises(ValueError):
                plan([row(**{key:'con'})])

    def test_digest_size_conflict_and_transient_refs(self):
        with self.assertRaises(ValueError):
            plan([row("w1", "e1", "original", "a.bin", 10, SHA_A),
                  row("w2", "e2", "text", "b.bin", 11, SHA_A)])
        with self.assertRaises(ValueError):
            plan([row(role="temporary", path="t.bin", size=10, sha=SHA_A),
                  row(role="display", path="d.bin", size=99, sha=SHA_A)])
        out = plan([row(role="temporary", path="t.bin", size=10, sha=SHA_A),
                    row(role="display", path="d.bin", size=10, sha=SHA_A)])
        self.assertEqual((out["resident_bytes"], out["transient_bytes"]), (10, 10))
        self.assertEqual(out["objects"][0]["refs"], [
            {"work": "w", "edition": "e", "role": "display", "path": "d.bin"},
        ])


if __name__ == "__main__":
    unittest.main()
