"""Fictional, offline examples. No game, web service or key required."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from narrative_evidence import Ledger, PathId, Span, screening


def harbor():
    night = PathId("harbor", "r1", "night")
    noon = PathId("harbor", "r1", "noon")
    stories = {
        night: ["dock", "choose:lantern", "ring", "wait", "ring", "meeting"],
        noon: ["dock", "choose:kite", "whistle", "meeting"],
    }
    return night, noon, stories


class CheckRecovery(unittest.TestCase):
    def setUp(self):
        self.n, self.d, self.stories = harbor()
        self.log = Ledger(self.stories)

    def test_false_join(self):
        ranks = [[Span(self.d, 1, 3)], [Span(self.n, 1, 4)]]
        score = self.log.locate(["choose:kite", "ring"], ranks)
        self.assertEqual(score.first, (1, 2))
        self.assertEqual(score.all_rank, 2)
        self.assertIsNone(score.ordered_rank)
        self.assertIsNone(score.one_result_rank)

    def test_each_occurrence_is_required(self):
        ranked = [[Span(self.n, 0, 3)], [Span(self.n, 2, 4)], [Span(self.n, 4, 6)]]
        score = self.log.locate(["ring", "wait", "ring"], ranked)
        self.assertEqual(score.first, (1, 2, 1))
        self.assertEqual(score.all_rank, 2)
        self.assertEqual(score.ordered_rank, 3)
        self.assertEqual(score.path, self.n)
        self.assertEqual(score.positions, (2, 3, 4))
        self.assertIsNone(score.one_result_rank)

    def test_retrieval_order_is_not_story_order(self):
        ranked = [[Span(self.n, 4, 5)], [Span(self.n, 1, 2)], [Span(self.n, 1, 6)]]
        score = self.log.locate(["choose:lantern", "ring"], ranked)
        self.assertEqual((score.ordered_rank, score.one_result_rank), (2, 3))
        self.assertEqual(score.positions, (1, 4))

    def test_returning_twice_to_same_position_does_not_duplicate_it(self):
        row = Span(self.n, 2, 3)
        score = self.log.locate(["ring", "ring"], [[row, row], [row]])
        self.assertEqual(score.all_rank, 1)
        self.assertIsNone(score.ordered_rank)
        self.assertIsNone(score.one_result_rank)

    def test_paired_excerpts_are_one_result(self):
        ranks = [[Span(self.d, 3, 4), Span(self.d, 1, 2)]]
        score = self.log.locate(["choose:kite", "meeting"], ranks)
        self.assertEqual((score.ordered_rank, score.one_result_rank), (1, 1))
        self.assertEqual(score.positions, (1, 3))

    def test_wrong_order_or_missing(self):
        score = self.log.locate(["meeting", "dock"], [[Span(self.n, 0, 6)]])
        self.assertIsNone(score.ordered_rank)
        score = self.log.locate(["whistle"], [])
        self.assertEqual(score.first, (None,))
        self.assertIsNone(score.all_rank)

    def test_frozen_copy(self):
        self.stories[self.n][0] = "revised"
        self.assertEqual(self.log.locate(["dock"], [[Span(self.n, 0, 1)]]).ordered_rank, 1)

    def test_reject_bad_inputs(self):
        foreign = PathId("harbor", "r2", "night")
        with self.assertRaises(ValueError):
            Ledger({**self.stories, foreign: ["wait"]})
        with self.assertRaises(ValueError):
            self.log.locate(["ring"], [[Span(foreign, 1, 2)]])
        with self.assertRaises(ValueError):
            self.log.locate(["ring"], [[Span(self.d, 1, 11)]])
        for args in ((-1, 2), (2, 2), (False, 1)):
            with self.assertRaises(ValueError):
                Span(self.n, *args)
        for target in ([], "a", [" "], [0]):
            with self.assertRaises(ValueError):
                self.log.locate(target, [])

    def test_scores(self):
        rows = [
            ("a", 4, [2, 3], 2), ("a", 5, [1], 1),
            ("b", 3, [1], None), ("c", 1, [], None),
            ("d", 1, [], 0), ("e", 3, [], 1), ("f", 2, [2], 4),
        ]
        self.assertEqual(screening(rows), dict(total=7, positives=4, tp=3, fp=1, fn=1, tn=1,
            exact=2, missing=2, outside=1, unique=3, detected=2, exact_unique=1))

    def test_scores_reject_ambiguity(self):
        for case in ([("a", 1, [1], False)], [("a", 2, [3], 1)],
                     [("a", 2, [1, 1], 1)], [("a", 1, [], 0), ("a", 1, [1], 0)]):
            with self.assertRaises(ValueError):
                screening(case)


if __name__ == "__main__":
    unittest.main()
