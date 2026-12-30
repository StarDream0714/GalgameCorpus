import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rehearsal_votes import audit, order

MASK = 0xFFFFFFFF
MIN_AT = 946684800000
MAX_AT = 4102444800000
DEFAULT_AT = 1600000000000
C1 = {"q": [2, 3]}
S1 = {"q": "frag"}


def _id(number):
    return format(number, "032x")


def _seen(number, scene="frag", at=DEFAULT_AT):
    return {"kind": "seen", "id": _id(number), "at": at, "scene": scene}


def _run(pages, scores=(3, 3, 3, 3)):
    return {
        "scores": list(scores),
        "comment": "",
        "elapsed": 0,
        "pages": pages,
        "back": 0,
        "replay": 0,
        "interrupt": 0,
        "manual": max(0, pages - 1),
        "auto": 0,
        "missing": [],
    }


def _vote(
    number,
    key,
    seed,
    rnd,
    first,
    counts,
    *,
    pick="first",
    repeat="",
    orig=(3, 3, 3, 3),
    changed=(3, 3, 3, 3),
    seen=False,
    note="",
    at=DEFAULT_AT,
    run_extra=None,
):
    by_version = {0: orig, 1: changed}
    versions = (first, 1 - first)
    runs = []
    for index, version in enumerate(versions):
        run = _run(counts[key][version], by_version[version])
        if run_extra and index in run_extra:
            run.update(run_extra[index])
        runs.append(run)
    return {
        "kind": "vote",
        "id": _id(number),
        "at": at,
        "key": key,
        "seed": seed,
        "round": rnd,
        "first": first,
        "repeat": repeat,
        "lang": "ja",
        "speed": "normal",
        "seen": seen,
        "runs": runs,
        "pick": pick,
        "note": note,
    }


def _use(number, ref, intent="adopt", memo="", at=DEFAULT_AT):
    return {
        "kind": "use",
        "id": _id(number),
        "at": at,
        "ref": ref,
        "intent": intent,
        "memo": memo,
    }


def _reference_order(keys, seed, round_no):
    n = len(keys)
    values = [0] * ((n + 1) // 2) + [1] * (n // 2)
    x = seed ^ (((round_no // 2 + 1) * 0x9E3779B1) & MASK)
    for i in range(n - 1, 0, -1):
        x = (x + 0x6D2B79F5) & MASK
        t = ((x ^ (x >> 15)) * (x | 1)) & MASK
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & MASK)) & MASK
        j = (t ^ (t >> 14)) % (i + 1)
        values[i], values[j] = values[j], values[i]
    flip = (seed & 1) ^ (round_no & 1)
    return [v ^ flip for v in values]


class OrderTests(unittest.TestCase):
    def test_formula_parity_and_adjacent_rounds(self):
        for n in range(1, 8):
            keys = [f"k{i}" for i in range(n)]
            for seed in (0, 1, 2, 0xFFFFFFFF, 123456789):
                for rnd in (0, 1, 2, 3, 17, 9998, 9999):
                    with self.subTest(n=n, seed=seed, rnd=rnd):
                        got = order(keys, seed, rnd)
                        self.assertIsInstance(got, list)
                        self.assertTrue(
                            all(type(v) is int and v in (0, 1) for v in got)
                        )
                        self.assertEqual(got, _reference_order(keys, seed, rnd))
        keys = ["a", "b", "c", "d"]
        for seed in (0, 1, 0xFFFFFFFF):
            for even in (0, 2, 998, 9998):
                forward = order(keys, seed, even)
                reverse = order(keys, seed, even + 1)
                self.assertEqual(
                    [a ^ b for a, b in zip(forward, reverse)], [1] * len(keys)
                )
        self.assertEqual(order(["only"], 0, 0), [0])
        self.assertEqual(order(["only"], 0, 1), [1])
        self.assertEqual(order(["only"], 1, 0), [1])
        self.assertEqual(order(["only"], 1, 1), [0])
        snapshot = list(keys)
        self.assertEqual(order(keys, 7, 4), order(keys, 7, 4))
        self.assertEqual(keys, snapshot)

    def test_rejects_invalid_inputs_without_echo(self):
        bad = [
            ([], 0, 0),
            (["a", "a"], 0, 0),
            (["a", 1], 0, 0),
            ([""], 0, 0),
            (["a\x00"], 0, 0),
            (["a\ud800"], 0, 0),
            (("a",), 0, 0),
            (None, 0, 0),
            (["a"], True, 0),
            (["a"], -1, 0),
            (["a"], 1 << 32, 0),
            (["a"], 1.0, 0),
            (["a"], "1", 0),
            (["a"], 0, True),
            (["a"], 0, -1),
            (["a"], 0, 10000),
            (["a"], 0, 1.0),
        ]
        for keys, seed, rnd in bad:
            with self.subTest(keys=keys, seed=seed, rnd=rnd):
                with self.assertRaises(ValueError):
                    order(keys, seed, rnd)
        with self.assertRaises(ValueError) as ctx:
            order(["secret-token", "secret-token"], 0, 0)
        self.assertNotIn("secret-token", str(ctx.exception))


class AuditTests(unittest.TestCase):
    def assertRejected(self, events, counts=C1, scenes=S1):
        with self.assertRaises(ValueError):
            audit(events, counts, scenes)

    def test_normalizes_order_choices_and_delta(self):
        keys = ["k1", "k2", "k3"]
        counts = {"k1": [2, 3], "k2": [3, 2], "k3": [4, 4]}
        scenes = {"k3": "s3", "k1": "s1", "k2": "s2"}
        bits = order(keys, 0, 0)
        self.assertIn(0, bits)
        self.assertIn(1, bits)
        orig = {
            "k1": (1, 2, 3, 4),
            "k2": (2, 2, 2, 2),
            "k3": (3, 3, 3, 3),
        }
        changed = {
            "k1": (5, 4, 3, 2),
            "k2": (4, 4, 4, 4),
            "k3": (1, 1, 1, 1),
        }

        def pick_for(side, first):
            return "first" if side == first else "second"

        later_pick = (
            "second" if pick_for(0, bits[0]) == "first" else "first"
        )
        events = [
            _vote(
                1, "k1", 0, 0, bits[0], counts,
                pick=pick_for(0, bits[0]),
                orig=orig["k1"], changed=changed["k1"],
            ),
            _vote(
                2, "k2", 0, 0, bits[1], counts,
                pick=pick_for(1, bits[1]),
                orig=orig["k2"], changed=changed["k2"],
            ),
            _vote(
                3, "k3", 0, 0, bits[2], counts,
                pick="same", orig=orig["k3"], changed=changed["k3"],
            ),
            _vote(
                4, "k1", 0, 0, bits[0], counts,
                pick=later_pick, orig=(5, 5, 5, 5), changed=(1, 1, 1, 1),
            ),
        ]
        result = audit(events, counts, scenes)
        self.assertEqual(
            result,
            {
                "events": 4,
                "votes": 4,
                "primary": 3,
                "baseline": 1,
                "changed": 1,
                "tie": 1,
                "skip": 0,
                "retests": 0,
                "comparable": 0,
                "stable": 0,
                "known": 0,
                "exposures": 0,
                "notes": 0,
                "adopt": 0,
                "delta_sums": [4, 2, 0, -2],
            },
        )

    def test_abstention_and_missing_media(self):
        events = [
            _vote(
                1, "q", 0, 0, 0, C1,
                pick="skip", orig=(0, 1, 0, 1), changed=(0, 0, 0, 0),
            ),
            _vote(
                2, "q", 0, 2, 0, C1,
                pick="second", orig=(1, 2, 3, 4), changed=(2, 4, 4, 4),
            ),
            _vote(
                3, "q", 0, 4, 0, C1,
                pick="skip", orig=(0, 0, 0, 0), changed=(0, 0, 0, 0),
                run_extra={
                    0: {"missing": ["voice", "bgm"]},
                    1: {"missing": ["mute"]},
                },
            ),
            _vote(4, "q", 0, 6, 0, C1, pick="same"),
        ]
        result = audit(events, C1, S1)
        self.assertEqual(
            result,
            {
                "events": 4,
                "votes": 4,
                "primary": 1,
                "baseline": 0,
                "changed": 1,
                "tie": 0,
                "skip": 2,
                "retests": 0,
                "comparable": 0,
                "stable": 0,
                "known": 0,
                "exposures": 0,
                "notes": 0,
                "adopt": 0,
                "delta_sums": [1, 2, 1, 0],
            },
        )

    def test_retests_comparability_and_stability(self):
        events = [
            _vote(
                1, "q", 0, 0, 0, C1,
                pick="first", orig=(1, 1, 1, 1), changed=(2, 2, 2, 2),
            ),
            _vote(2, "q", 0, 1, 1, C1, pick="first", repeat=_id(1)),
            _vote(3, "q", 0, 2, 0, C1, pick="first"),
            _vote(4, "q", 0, 3, 1, C1, pick="second", repeat=_id(3)),
            _vote(5, "q", 0, 4, 0, C1, pick="same"),
            _vote(6, "q", 0, 5, 1, C1, pick="first", repeat=_id(5)),
            _vote(7, "q", 0, 6, 0, C1, pick="first"),
            _vote(
                8, "q", 0, 7, 1, C1,
                pick="skip", repeat=_id(7),
                orig=(0, 0, 0, 0), changed=(0, 0, 0, 0),
                run_extra={0: {"missing": ["scene"]}},
            ),
            _vote(9, "q", 0, 8, 0, C1, pick="first"),
            _vote(10, "q", 0, 9, 1, C1, pick="same", repeat=_id(9)),
            _vote(11, "q", 0, 10, 0, C1, pick="skip"),
            _vote(12, "q", 0, 11, 1, C1, pick="first", repeat=_id(11)),
        ]
        result = audit(events, C1, S1)
        self.assertEqual(
            result,
            {
                "events": 12,
                "votes": 12,
                "primary": 1,
                "baseline": 1,
                "changed": 0,
                "tie": 0,
                "skip": 2,
                "retests": 6,
                "comparable": 2,
                "stable": 1,
                "known": 0,
                "exposures": 0,
                "notes": 0,
                "adopt": 0,
                "delta_sums": [1, 1, 1, 1],
            },
        )

    def test_seen_use_adopt_and_known(self):
        keys = ["q1", "q2", "q3"]
        counts = {"q1": [2, 3], "q2": [3, 2], "q3": [2, 2]}
        scenes = {"q1": "f1", "q2": "f2", "q3": "f3"}
        bits = order(keys, 0, 0)
        events = [
            _seen(1, "f2"),
            _vote(2, "q1", 0, 0, bits[0], counts, seen=False),
            _use(3, _id(2), "adopt", memo="m1"),
            _vote(4, "q2", 0, 0, bits[1], counts, seen=False),
            _use(5, _id(4), "adopt"),
            _use(6, _id(4), "test"),
            _vote(7, "q3", 0, 0, bits[2], counts, seen=True),
            _seen(8, "f1"),
            _vote(9, "q1", 0, 0, bits[0], counts, seen=True),
            _use(10, _id(9), "adopt"),
        ]
        result = audit(events, counts, scenes)
        self.assertEqual(
            result,
            {
                "events": 10,
                "votes": 4,
                "primary": 3,
                "baseline": 2,
                "changed": 1,
                "tie": 0,
                "skip": 0,
                "retests": 0,
                "comparable": 0,
                "stable": 0,
                "known": 2,
                "exposures": 2,
                "notes": 4,
                "adopt": 2,
                "delta_sums": [0, 0, 0, 0],
            },
        )

    def test_rejects_bad_containers_shared_fields_and_use(self):
        vote = _vote(1, "q", 0, 0, 0, C1)
        seen = _seen(2)
        use = _use(3, _id(99), "adopt")
        self.assertRejected((seen,))
        self.assertRejected(None)
        self.assertRejected([1])
        self.assertRejected([vote], {"q": [2, 3]}, {"x": "frag"})
        self.assertRejected(
            [vote], {"q": [2, 3]}, {"q": "frag", "x": "frag"}
        )
        self.assertRejected([vote], {"q": [2]}, {"q": "frag"})
        self.assertRejected([vote], {"q": [-1, 3]}, {"q": "frag"})
        self.assertRejected([vote], {"q": [True, 3]}, {"q": "frag"})
        self.assertRejected([vote], {"q": [2, 3]}, {"q": "frag\x00"})
        self.assertRejected([vote], {"": [2, 3]}, {"": "frag"})

        seen_cases = [
            ("extra", lambda e: e.update(extra=1)),
            ("no-scene", lambda e: e.pop("scene")),
            ("kind", lambda e: e.update(kind="other")),
            ("id-upper", lambda e: e.update(id="F" * 32)),
            ("id-short", lambda e: e.update(id="0" * 31)),
            ("id-long", lambda e: e.update(id="0" * 33)),
            ("id-hex", lambda e: e.update(id="g" * 32)),
            ("id-type", lambda e: e.update(id=1)),
            ("at-low", lambda e: e.update(at=MIN_AT - 1)),
            ("at-high", lambda e: e.update(at=MAX_AT + 1)),
            ("at-bool", lambda e: e.update(at=True)),
            ("at-float", lambda e: e.update(at=float(MIN_AT))),
            ("scene-unknown", lambda e: e.update(scene="other")),
            ("scene-type", lambda e: e.update(scene=1)),
            ("scene-nul", lambda e: e.update(scene="bad\x00")),
            ("scene-surrogate", lambda e: e.update(scene="bad\ud800")),
        ]
        base_seen = _seen(1)
        for name, mutate in seen_cases:
            with self.subTest(case=name):
                event = copy.deepcopy(base_seen)
                mutate(event)
                self.assertRejected([event])
        self.assertRejected([copy.deepcopy(base_seen), copy.deepcopy(base_seen)])

        use_cases = [
            ("extra", lambda e: e.update(extra=1)),
            ("no-memo", lambda e: e.pop("memo")),
            ("bad-id", lambda e: e.update(id="0" * 31)),
            ("ref-short", lambda e: e.update(ref="0" * 31)),
            ("ref-missing", lambda e: e.update(ref=_id(99))),
            ("ref-type", lambda e: e.update(ref=1)),
            ("intent", lambda e: e.update(intent="other")),
            ("intent-type", lambda e: e.update(intent=1)),
            ("memo-long", lambda e: e.update(memo="m" * 1001)),
            ("memo-type", lambda e: e.update(memo=1)),
            ("memo-nul", lambda e: e.update(memo="m\x00")),
            ("memo-surrogate", lambda e: e.update(memo="m\ud800")),
        ]
        base_use = _use(2, _id(1), "adopt", memo="ok")
        for name, mutate in use_cases:
            with self.subTest(case=name):
                event = copy.deepcopy(base_use)
                mutate(event)
                self.assertRejected([vote, event])
        self.assertRejected([seen, _use(3, _id(2), "adopt")])
        self.assertRejected([base_use, vote])
        self.assertRejected([vote, use])

    def test_rejects_bad_vote_scalars_and_fields(self):
        base = _vote(1, "q", 0, 0, 0, C1)
        cases = [
            ("extra", lambda e: e.update(extra=1)),
            ("missing-field", lambda e: e.pop("note")),
            ("key-unknown", lambda e: e.update(key="x")),
            ("key-type", lambda e: e.update(key=1)),
            ("key-nul", lambda e: e.update(key="q\x00")),
            ("key-surrogate", lambda e: e.update(key="q\ud800")),
            ("seed-bool", lambda e: e.update(seed=True)),
            ("seed-neg", lambda e: e.update(seed=-1)),
            ("seed-high", lambda e: e.update(seed=1 << 32)),
            ("seed-float", lambda e: e.update(seed=1.0)),
            ("seed-text", lambda e: e.update(seed="1")),
            ("round-bool", lambda e: e.update(round=True)),
            ("round-neg", lambda e: e.update(round=-1)),
            ("round-high", lambda e: e.update(round=10000)),
            ("round-float", lambda e: e.update(round=1.0)),
            ("round-odd-empty", lambda e: e.update(round=1)),
            ("first-mismatch", lambda e: e.update(first=1)),
            ("first-bool", lambda e: e.update(first=True)),
            ("first-two", lambda e: e.update(first=2)),
            ("first-neg", lambda e: e.update(first=-1)),
            ("first-float", lambda e: e.update(first=0.0)),
            ("repeat-even-nonempty", lambda e: e.update(repeat=_id(9))),
            ("lang", lambda e: e.update(lang="en")),
            ("lang-type", lambda e: e.update(lang=1)),
            ("speed", lambda e: e.update(speed="fast")),
            ("speed-type", lambda e: e.update(speed=True)),
            ("seen-zero", lambda e: e.update(seen=0)),
            ("seen-one", lambda e: e.update(seen=1)),
            ("seen-text", lambda e: e.update(seen="false")),
            ("seen-none", lambda e: e.update(seen=None)),
            ("pick", lambda e: e.update(pick="other")),
            ("pick-type", lambda e: e.update(pick=1)),
            ("note-long", lambda e: e.update(note="n" * 1001)),
            ("note-type", lambda e: e.update(note=1)),
            ("note-nul", lambda e: e.update(note="n\x00")),
            ("note-surrogate", lambda e: e.update(note="n\ud800")),
        ]
        for name, mutate in cases:
            with self.subTest(case=name):
                event = copy.deepcopy(base)
                mutate(event)
                self.assertRejected([event])

    def test_rejects_bad_runs_and_missing(self):
        base = _vote(1, "q", 0, 0, 0, C1)
        cases = [
            ("runs-tuple", lambda e: e.update(runs=tuple(e["runs"]))),
            ("runs-len", lambda e: e["runs"].pop()),
            ("run-type", lambda e: e["runs"].__setitem__(0, [])),
            ("run-extra", lambda e: e["runs"][0].update(extra=1)),
            ("run-missing", lambda e: e["runs"][0].pop("missing")),
            ("scores-len", lambda e: e["runs"][0]["scores"].pop()),
            ("scores-bool", lambda e: e["runs"][0]["scores"].__setitem__(0, True)),
            ("scores-float", lambda e: e["runs"][0]["scores"].__setitem__(0, 3.0)),
            ("scores-zero", lambda e: e["runs"][0]["scores"].__setitem__(0, 0)),
            ("scores-six", lambda e: e["runs"][0]["scores"].__setitem__(0, 6)),
            ("scores-neg", lambda e: e["runs"][1]["scores"].__setitem__(1, -1)),
            ("comment-long", lambda e: e["runs"][0].update(comment="c" * 501)),
            ("comment-type", lambda e: e["runs"][0].update(comment=1)),
            ("comment-nul", lambda e: e["runs"][0].update(comment="c\x00")),
            ("comment-surrogate", lambda e: e["runs"][0].update(comment="c\ud800")),
            ("elapsed-neg", lambda e: e["runs"][0].update(elapsed=-1)),
            ("elapsed-high", lambda e: e["runs"][0].update(elapsed=86400001)),
            ("elapsed-bool", lambda e: e["runs"][0].update(elapsed=True)),
            ("elapsed-float", lambda e: e["runs"][0].update(elapsed=1.0)),
            ("pages-float", lambda e: e["runs"][0].update(pages=2.0)),
            ("pages-wrong", lambda e: e["runs"][0].update(pages=3)),
            ("pages-second-wrong", lambda e: e["runs"][1].update(pages=2)),
            ("back-neg", lambda e: e["runs"][0].update(back=-1)),
            ("replay-high", lambda e: e["runs"][0].update(replay=100000)),
            ("interrupt-bool", lambda e: e["runs"][0].update(interrupt=True)),
            ("manual-float", lambda e: e["runs"][0].update(manual=1.0)),
            ("auto-type", lambda e: e["runs"][0].update(auto="0")),
            ("manual-auto-short", lambda e: e["runs"][1].update(manual=1, auto=0)),
            ("missing-tuple", lambda e: e["runs"][0].update(missing=("scene",))),
            ("missing-dup", lambda e: e["runs"][0].update(missing=["scene", "scene"])),
            ("missing-unknown", lambda e: e["runs"][0].update(missing=["other"])),
            ("missing-type", lambda e: e["runs"][0].update(missing=[1])),
            ("missing-nul", lambda e: e["runs"][0].update(missing=["scene\x00"])),
            ("missing-forces-skip", lambda e: e["runs"][0].update(missing=["voice"])),
        ]
        for name, mutate in cases:
            with self.subTest(case=name):
                event = copy.deepcopy(base)
                mutate(event)
                self.assertRejected([event])

        skip_base = _vote(2, "q", 0, 0, 0, C1, pick="skip")
        for name, bad_score in (("skip-six", 6), ("skip-neg", -1), ("skip-bool", True)):
            with self.subTest(case=name):
                event = copy.deepcopy(skip_base)
                event["runs"][0]["scores"][0] = bad_score
                self.assertRejected([event])

    def test_rejects_bad_retests_and_order_mismatches(self):
        parent = _vote(1, "q", 0, 0, 0, C1)
        retest = _vote(2, "q", 0, 1, 1, C1, repeat=_id(1))
        self.assertEqual(audit([parent, retest], C1, S1)["retests"], 1)
        self.assertRejected([retest, parent])
        self.assertRejected([parent, _vote(2, "q", 0, 1, 1, C1, repeat="")])
        self.assertRejected([parent, _vote(2, "q", 0, 1, 1, C1, repeat=_id(9))])
        self.assertRejected(
            [parent, _vote(2, "q", 0, 1, 1, C1, repeat="0" * 31)]
        )
        self.assertRejected([parent, _vote(2, "q", 0, 1, 0, C1, repeat=_id(1))])
        self.assertRejected([parent, _vote(2, "q", 0, 3, 1, C1, repeat=_id(1))])
        self.assertRejected([parent, _vote(2, "q", 1, 1, 0, C1, repeat=_id(1))])

        counts = {"a": [2, 3], "b": [2, 3], "c": [2, 3]}
        scenes = {"a": "fa", "b": "fb", "c": "fc"}
        bits = order(["a", "b", "c"], 0, 0)
        keys = ["a", "b", "c"]
        first_key, other = next(
            (i, j)
            for i in range(3)
            for j in range(i + 1, 3)
            if bits[i] == bits[j]
        )
        wrong_key_parent = _vote(
            1, keys[first_key], 0, 0, bits[first_key], counts
        )
        wrong_key_retest = _vote(
            2, keys[other], 0, 1, 1 - bits[other], counts, repeat=_id(1)
        )
        self.assertRejected([wrong_key_parent, wrong_key_retest], counts, scenes)

    def test_boundaries_idempotence_and_record_limit(self):
        vote = _vote(
            2, "q", 0, 0, 0, C1,
            note="n" * 1000, at=MIN_AT,
            run_extra={
                0: {
                    "comment": "c" * 500,
                    "elapsed": 86400000,
                    "back": 99999,
                    "replay": 99999,
                    "interrupt": 99999,
                    "manual": 99999,
                    "auto": 99999,
                },
                1: {
                    "comment": "d" * 500,
                    "elapsed": 86400000,
                    "manual": 99999,
                    "auto": 0,
                },
            },
        )
        events = [
            _seen(1, "frag", at=MIN_AT),
            vote,
            _use(3, _id(2), "adopt", memo="m" * 1000, at=MAX_AT),
            _seen(4, "frag", at=MAX_AT),
        ]
        result = audit(events, C1, S1)
        self.assertEqual(
            result,
            {
                "events": 4,
                "votes": 1,
                "primary": 1,
                "baseline": 1,
                "changed": 0,
                "tie": 0,
                "skip": 0,
                "retests": 0,
                "comparable": 0,
                "stable": 0,
                "known": 1,
                "exposures": 2,
                "notes": 1,
                "adopt": 1,
                "delta_sums": [0, 0, 0, 0],
            },
        )
        self.assertRejected([_seen(1, "frag", at=MIN_AT - 1)])
        self.assertRejected([_seen(1, "frag", at=MAX_AT + 1)])
        self.assertRejected([_vote(2, "q", 0, 0, 0, C1, note="n" * 1001)])
        self.assertRejected(
            [_vote(2, "q", 0, 0, 0, C1, run_extra={0: {"comment": "c" * 501}})]
        )
        self.assertRejected(
            [
                _vote(1, "q", 0, 0, 0, C1),
                _use(2, _id(1), "adopt", memo="m" * 1001),
            ]
        )
        self.assertRejected(
            [_vote(2, "q", 0, 0, 0, C1, run_extra={0: {"back": 100000}})]
        )
        self.assertRejected(
            [
                _vote(
                    2, "q", 0, 0, 0, C1,
                    run_extra={0: {"manual": 0, "auto": 0}},
                )
            ]
        )

        counts = {"q": [2, 3]}
        scenes = {"q": "frag"}
        base_events = [
            _seen(1, "frag"),
            _vote(
                2, "q", 0, 0, 0, counts,
                orig=(1, 2, 3, 4), changed=(2, 4, 3, 5),
            ),
            _use(3, _id(2), "adopt"),
        ]
        snapshot = copy.deepcopy((base_events, counts, scenes))
        first = audit(base_events, counts, scenes)
        second = audit(base_events, counts, scenes)
        self.assertEqual(first, second)
        self.assertEqual((base_events, counts, scenes), snapshot)
        self.assertEqual(first["delta_sums"], [1, 2, 0, 1])
        first["delta_sums"][0] = 99
        first["votes"] = 99
        self.assertEqual(audit(base_events, counts, scenes), second)
        self.assertRejected(
            [base_events[0], copy.deepcopy(base_events[0])], counts, scenes
        )

        empty = audit([], {}, {})
        self.assertEqual(
            empty,
            {
                "events": 0,
                "votes": 0,
                "primary": 0,
                "baseline": 0,
                "changed": 0,
                "tie": 0,
                "skip": 0,
                "retests": 0,
                "comparable": 0,
                "stable": 0,
                "known": 0,
                "exposures": 0,
                "notes": 0,
                "adopt": 0,
                "delta_sums": [0, 0, 0, 0],
            },
        )
        many = [_seen(i, "frag", at=MIN_AT) for i in range(6000)]
        summary = audit(many, C1, S1)
        self.assertEqual(summary["events"], 6000)
        self.assertEqual(summary["exposures"], 6000)
        self.assertEqual(summary["votes"], 0)
        self.assertRejected(many + [_seen(6000, "frag", at=MIN_AT)])

    def test_errors_do_not_echo_input(self):
        secret = "private-question-7f3a"
        event = _vote(1, "q", 0, 0, 0, C1)
        event["key"] = secret
        with self.assertRaises(ValueError) as ctx:
            audit([event], C1, S1)
        self.assertNotIn(secret, str(ctx.exception))
        use = _use(2, _id(1), "adopt", memo=secret * 100)
        with self.assertRaises(ValueError) as ctx:
            audit([_vote(1, "q", 0, 0, 0, C1), use], C1, S1)
        self.assertNotIn(secret, str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
