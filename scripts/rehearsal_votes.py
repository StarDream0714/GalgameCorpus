"""Anonymous dual-version ordering and aggregate audit helpers."""

_MASK = 0xFFFFFFFF
_HEX = frozenset("0123456789abcdef")
_ALLOWED_MISSING = frozenset(("scene", "bgm", "voice", "mute", "silent", "slow"))
_INTENTS = frozenset(("adopt", "test", "avoid", "wait"))
_LANGS = frozenset(("ja", "zh", "both"))
_SPEEDS = frozenset(("normal", "slow", "instant"))
_PICKS = frozenset(("first", "second", "same", "skip"))
_FIELDS = {
    "seen": frozenset(("kind", "id", "at", "scene")),
    "use": frozenset(("kind", "id", "at", "ref", "intent", "memo")),
    "vote": frozenset((
        "kind", "id", "at", "key", "seed", "round", "first", "repeat",
        "lang", "speed", "seen", "runs", "pick", "note",
    )),
}
_RUN_FIELDS = frozenset((
    "scores", "comment", "elapsed", "pages", "back", "replay",
    "interrupt", "manual", "auto", "missing",
))
_COUNTERS = ("back", "replay", "interrupt", "manual", "auto")


def _int_in(value, low, high):
    return type(value) is int and low <= value <= high


def _text(value):
    if type(value) is not str:
        return False
    for char in value:
        code = ord(char)
        if code == 0 or 0xD800 <= code <= 0xDFFF:
            return False
    return True


def _hex_id(value):
    return type(value) is str and len(value) == 32 and all(c in _HEX for c in value)


def _order_values(n, seed, round_no):
    values = [0] * ((n + 1) // 2) + [1] * (n // 2)
    x = seed ^ (((round_no // 2 + 1) * 0x9E3779B1) & _MASK)
    for i in range(n - 1, 0, -1):
        x = (x + 0x6D2B79F5) & _MASK
        t = ((x ^ (x >> 15)) * (x | 1)) & _MASK
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & _MASK)) & _MASK
        j = (t ^ (t >> 14)) % (i + 1)
        values[i], values[j] = values[j], values[i]
    flip = (seed & 1) ^ (round_no & 1)
    return [v ^ flip for v in values]


def order(keys, seed, round_no) -> list[int]:
    try:
        if not isinstance(keys, list) or not keys:
            raise ValueError
        seen = set()
        for key in keys:
            if not _text(key) or not key or key in seen:
                raise ValueError
            seen.add(key)
        if not _int_in(seed, 0, _MASK) or not _int_in(round_no, 0, 9999):
            raise ValueError
        return _order_values(len(keys), seed, round_no)
    except Exception:
        raise ValueError("invalid order input") from None


def _audit(events, counts, scenes):
    if not isinstance(counts, dict) or not isinstance(scenes, dict):
        raise ValueError
    for mapping in (counts, scenes):
        for key in mapping:
            if not _text(key) or not key:
                raise ValueError
    if set(counts) != set(scenes):
        raise ValueError
    for pages in counts.values():
        if not (
            isinstance(pages, list)
            and len(pages) == 2
            and all(type(v) is int and v >= 0 for v in pages)
        ):
            raise ValueError
    for scene_id in scenes.values():
        if not _text(scene_id):
            raise ValueError
    if not isinstance(events, list) or len(events) > 6000:
        raise ValueError

    keys = list(counts)
    key_index = {key: index for index, key in enumerate(keys)}
    fragments = set(scenes.values())
    event_ids = set()
    seen_scenes = set()
    vote_info = {}
    last_intent = {}
    primary_keys = set()
    order_cache = {}

    events_count = len(events)
    vote_count = primary = baseline = changed = tie = 0
    skip = retests = comparable = stable = known = 0
    exposures = notes = 0
    delta_sums = [0, 0, 0, 0]

    for event in events:
        if not isinstance(event, dict):
            raise ValueError
        kind = event.get("kind")
        if type(kind) is not str or kind not in _FIELDS:
            raise ValueError
        if set(event) != _FIELDS[kind]:
            raise ValueError
        event_id = event["id"]
        if not _hex_id(event_id) or event_id in event_ids:
            raise ValueError
        if not _int_in(event["at"], 946684800000, 4102444800000):
            raise ValueError

        if kind == "seen":
            scene = event["scene"]
            if not _text(scene) or scene not in fragments:
                raise ValueError
            exposures += 1
            seen_scenes.add(scene)

        elif kind == "use":
            ref = event["ref"]
            if not _hex_id(ref) or ref not in vote_info:
                raise ValueError
            intent = event["intent"]
            if type(intent) is not str or intent not in _INTENTS:
                raise ValueError
            memo = event["memo"]
            if not _text(memo) or len(memo) > 1000:
                raise ValueError
            notes += 1
            last_intent[ref] = intent

        else:
            key = event["key"]
            if not _text(key) or key not in key_index:
                raise ValueError
            seed = event["seed"]
            if not _int_in(seed, 0, _MASK):
                raise ValueError
            rnd = event["round"]
            if not _int_in(rnd, 0, 9999):
                raise ValueError
            first = event["first"]
            if not _int_in(first, 0, 1):
                raise ValueError
            repeat = event["repeat"]
            if not _text(repeat):
                raise ValueError
            is_normal = (rnd & 1) == 0
            parent = None
            if is_normal:
                if repeat != "":
                    raise ValueError
            else:
                if repeat == "" or not _hex_id(repeat):
                    raise ValueError
                parent = vote_info.get(repeat)
                if (
                    parent is None
                    or not parent["normal"]
                    or parent["key"] != key
                    or parent["seed"] != seed
                    or parent["round"] + 1 != rnd
                    or first != 1 - parent["first"]
                ):
                    raise ValueError
            cached = order_cache.get((seed, rnd))
            if cached is None:
                cached = _order_values(len(keys), seed, rnd)
                order_cache[(seed, rnd)] = cached
            if first != cached[key_index[key]]:
                raise ValueError

            lang = event["lang"]
            if type(lang) is not str or lang not in _LANGS:
                raise ValueError
            speed = event["speed"]
            if type(speed) is not str or speed not in _SPEEDS:
                raise ValueError
            self_seen = event["seen"]
            if type(self_seen) is not bool:
                raise ValueError
            pick = event["pick"]
            if type(pick) is not str or pick not in _PICKS:
                raise ValueError
            if pick == "skip":
                side = None
            elif pick == "same":
                side = 2
            else:
                side = first if pick == "first" else 1 - first

            runs = event["runs"]
            if not isinstance(runs, list) or len(runs) != 2:
                raise ValueError
            run_scores = []
            low_score = 0 if pick == "skip" else 1
            for run_index, run in enumerate(runs):
                if not isinstance(run, dict) or set(run) != _RUN_FIELDS:
                    raise ValueError
                scores = run["scores"]
                if (
                    not isinstance(scores, list)
                    or len(scores) != 4
                    or any(not _int_in(score, low_score, 5) for score in scores)
                ):
                    raise ValueError
                run_scores.append(scores)
                comment = run["comment"]
                if not _text(comment) or len(comment) > 500:
                    raise ValueError
                if not _int_in(run["elapsed"], 0, 86400000):
                    raise ValueError
                version = first if run_index == 0 else 1 - first
                pages = run["pages"]
                if type(pages) is not int or pages != counts[key][version]:
                    raise ValueError
                for field in _COUNTERS:
                    if not _int_in(run[field], 0, 99999):
                        raise ValueError
                if run["manual"] + run["auto"] < pages - 1:
                    raise ValueError
                missing = run["missing"]
                if not isinstance(missing, list):
                    raise ValueError
                found = set()
                for item in missing:
                    if (
                        type(item) is not str
                        or item not in _ALLOWED_MISSING
                        or item in found
                    ):
                        raise ValueError
                    found.add(item)
                if missing and pick != "skip":
                    raise ValueError
            note = event["note"]
            if not _text(note) or len(note) > 1000:
                raise ValueError

            vote_count += 1
            if pick == "skip":
                skip += 1
            if is_normal:
                if side is not None and key not in primary_keys:
                    primary_keys.add(key)
                    primary += 1
                    if side == 0:
                        baseline += 1
                    elif side == 1:
                        changed += 1
                    else:
                        tie += 1
                    if self_seen or scenes[key] in seen_scenes:
                        known += 1
                    if first == 1:
                        new_scores, old_scores = run_scores[0], run_scores[1]
                    else:
                        old_scores, new_scores = run_scores[0], run_scores[1]
                    for index in range(4):
                        delta_sums[index] += new_scores[index] - old_scores[index]
            else:
                retests += 1
                if parent["side"] in (0, 1) and side in (0, 1):
                    comparable += 1
                    if parent["side"] == side:
                        stable += 1
            vote_info[event_id] = {
                "normal": is_normal,
                "key": key,
                "seed": seed,
                "round": rnd,
                "first": first,
                "side": side,
            }
        event_ids.add(event_id)

    adopt = sum(1 for intent in last_intent.values() if intent == "adopt")
    return {
        "events": events_count,
        "votes": vote_count,
        "primary": primary,
        "baseline": baseline,
        "changed": changed,
        "tie": tie,
        "skip": skip,
        "retests": retests,
        "comparable": comparable,
        "stable": stable,
        "known": known,
        "exposures": exposures,
        "notes": notes,
        "adopt": adopt,
        "delta_sums": delta_sums,
    }


def audit(events, counts, scenes) -> dict:
    try:
        return _audit(events, counts, scenes)
    except Exception:
        raise ValueError("invalid audit input") from None
