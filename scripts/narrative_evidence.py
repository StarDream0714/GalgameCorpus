"""Check retrieval and selection separately. Only caller-supplied, ordered observations count."""
from collections.abc import Mapping
from dataclasses import dataclass


def _key(value):
    if type(value) is not str or not value.strip() or value != value.strip():
        raise ValueError("expected a nonempty identifier")
    return value


def _positive(value):
    if type(value) is not int or value <= 0:
        raise ValueError("expected a positive integer")
    return value


def _seq(value, allow_empty=False):
    if type(value) not in (tuple, list) or (not allow_empty and not value):
        raise ValueError("expected an ordered sequence")
    return value


@dataclass(frozen=True)
class PathId:
    work: str
    edition: str
    history: str

    def __post_init__(self):
        for value in (self.work, self.edition, self.history):
            _key(value)


@dataclass(frozen=True)
class Span:
    path: PathId
    start: int
    stop: int

    def __post_init__(self):
        if not isinstance(self.path, PathId):
            raise TypeError("unqualified history")
        if type(self.start) is not int or type(self.stop) is not int or not 0 <= self.start < self.stop:
            raise ValueError("expected zero-based [start, stop)")


@dataclass(frozen=True)
class Coverage:
    first: tuple
    all_rank: int | None
    ordered_rank: int | None
    path: PathId | None
    positions: tuple
    one_result_rank: int | None


def _match(sequence, need, limit=None):
    matched = []
    for position, event, rank in sequence:
        if limit is not None and rank > limit:
            continue
        if event == need[len(matched)]:
            matched.append(position)
            if len(matched) == len(need):
                return tuple(matched)
    return ()


class Ledger:
    """An immutable copy of occurrence IDs for each visit history within one release."""

    def __init__(self, traces):
        if not isinstance(traces, Mapping) or not traces:
            raise ValueError("expected a nonempty mapping")
        self._paths = {}
        versions = set()
        for path, events in traces.items():
            if not isinstance(path, PathId):
                raise TypeError("unqualified history")
            versions.add((path.work, path.edition))
            self._paths[path] = tuple(_key(x) for x in _seq(events))
        if len(versions) != 1:
            raise ValueError("split work editions before comparing")

    def locate(self, need, ranked):
        """Each ranked result may contain several spans. Never stitch histories."""
        target = tuple(_key(x) for x in _seq(need))
        wanted = set(target)
        first, earliest, single = {}, {}, None
        for rank, spans in enumerate(_seq(ranked, allow_empty=True), 1):
            within = {}
            for part in _seq(spans):
                if not isinstance(part, Span) or part.path not in self._paths:
                    raise ValueError("unknown history")
                events = self._paths[part.path]
                if part.stop > len(events):
                    raise ValueError("out of bounds")
                for j in range(part.start, part.stop):
                    event = events[j]
                    if event in wanted:
                        first.setdefault(event, rank)
                        within.setdefault(part.path, {})[j] = (j, event, rank)
                        earliest.setdefault(part.path, {}).setdefault(j, (j, event, rank))
            if single is None and any(_match(sorted(v.values()), target) for v in within.values()):
                single = rank
        best, witness, positions = None, None, ()
        for path, items in earliest.items():
            values = sorted(items.values())
            if not _match(values, target):
                continue
            lo, hi = 1, len(ranked)
            while lo < hi:
                mid = (lo + hi) // 2
                if _match(values, target, mid):
                    hi = mid
                else:
                    lo = mid + 1
            if best is None or lo < best:
                best, witness, positions = lo, path, _match(values, target, lo)
        all_rank = max(first.values()) if len(first) == len(wanted) else None
        return Coverage(tuple(first.get(x) for x in target), all_rank, best, witness, positions, single)


def screening(rows):
    """Each row is (case ID, candidate length, accepted positions, reported position).

    Use an empty accepted list for a negative. None is missing, 0 is an explicit
    rejection. Count positive decisions separately from exact source positions.
    """
    by_key, caught, exact = set(), set(), set()
    counts = dict(total=0, positives=0, tp=0, fp=0, fn=0, tn=0, exact=0, missing=0, outside=0)
    truth = {}
    for row in _seq(rows, allow_empty=True):
        key, length, accepted, vote = _seq(row)
        _key(key)
        _positive(length)
        choices = {_positive(k) for k in _seq(accepted, allow_empty=True)}
        if len(choices) != len(accepted) or any(x > length for x in choices):
            raise ValueError("ambiguous or out-of-range reference")
        if truth.setdefault(key, bool(choices)) != bool(choices):
            raise ValueError("conflicting reference labels")
        if vote is not None and (type(vote) is not int or vote < 0):
            raise ValueError("expected None, zero or a line number")
        counts["total"] += 1
        counts["missing"] += int(vote is None)
        counts["outside"] += int(vote is not None and vote > length)
        if choices:
            by_key.add(key)
            counts["positives"] += 1
            if vote:
                caught.add(key)
                counts["tp"] += 1
                if vote in choices:
                    counts["exact"] += 1
                    exact.add(key)
            else:
                counts["fn"] += 1
        elif vote:
            counts["fp"] += 1
        elif vote == 0:
            counts["tn"] += 1
    return dict(**counts, unique=len(by_key), detected=len(caught), exact_unique=len(exact))
