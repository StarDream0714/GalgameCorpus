"""Synthetic checkpoint round trip and negative tests. No provider or corpus dependencies."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from research_flow import Journal, Conflict, digest


class Checkpoints(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        self.addCleanup(self.tmp.cleanup)
        self.rows = [dict(id=i, flag=color) for i, color in enumerate(("red", "blue", "green"))]

    def book(self, work="flags", pin=None, task="scene", source="fixture.1"):
        return Journal(self.base, work, pin or digest(self.rows), task, 3, source=source)

    def test_resume(self):
        one = self.book()
        one.begin(None, 0, 3, 2, "旗色变化")
        self.assertEqual(one.window(), (0, 2))
        rows = self.rows[:2]
        one.commit(one.head, rows, one.ticket(rows), {"ids": [0, 1]})
        one.hold(one.head, "记录最后一面旗", {"ids": [2]})
        two = self.book()
        self.assertEqual(two.state["draft"], "记录最后一面旗")
        self.assertEqual(two.state["draftInfo"]["ids"], [2])
        self.assertEqual(two.window(), (2, 3))
        two.transition(two.head, "resume")
        end = self.rows[2:]
        two.commit(two.head, end, two.ticket(end), {"ids": [2]})
        self.assertEqual(two.state["state"], "review")
        self.assertNotIn("draft", two.state)
        two.transition(two.head, "accept")
        self.assertEqual(self.book().state["state"], "accepted")
        two.begin(two.head, 1, 2, 1, "只看第二面")
        self.assertEqual(len(self.book().logs), 7)

    def test_mismatch(self):
        one = self.book()
        one.begin(None, 0, 3, 2, "")
        rows = self.rows[:2]
        for other in (self.book(work="harbor"), self.book(pin=digest("edition2")), self.book(task="echo")):
            self.assertIsNone(other.head)
            other.begin(None, 0, 3, 2, "")
            with self.assertRaises(Conflict):
                other.commit(other.head, rows, one.ticket(rows), {"ids": [1]})
        changed = self.book(source="fixture.2")
        self.assertEqual(changed.state["state"], "stale")
        with self.assertRaises(Conflict):
            changed.window()
        with self.assertRaises(Conflict):
            one.commit(one.head, list(reversed(rows)), one.ticket(rows), {"ids": [0]})

    def test_two_windows(self):
        one, two = self.book(), self.book()
        one.begin(None, 0, 2, 1, "")
        with self.assertRaises(Conflict):
            two.begin(None, 1, 2, 1, "")
        before = one.head
        one.transition(before, "pause")
        with self.assertRaises(Conflict):
            one.transition(before, "resume")
        self.assertEqual(self.book().state["state"], "paused")

    def test_bad_range(self):
        one = self.book()
        for args in ((0, 4, 1), (True, 1, 1), (1, 1, 1), (0, 1, 0)):
            with self.assertRaises(Conflict):
                one.begin(None, *args, "")
        self.assertFalse(one.path.exists())

    def test_corrupt(self):
        one = self.book()
        one.begin(None, 0, 2, 1, "abc")
        p = one.path / "00000001.json"
        p.write_bytes(p.read_bytes().replace(b"abc", b"xyz"))
        with self.assertRaises(Conflict):
            self.book()


if __name__ == "__main__":
    unittest.main()
