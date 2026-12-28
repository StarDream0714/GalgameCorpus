"""Chinese/Japanese concordance search over strict JSONL data (stdlib only).

Each JSONL line must contain exactly: scope, id, locale, kind, speaker, text, scene.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator, Sequence

ALLOWED_LOCALES = ("zh-CN", "ja-JP")
REQUIRED_FIELDS = frozenset(
    {"scope", "id", "locale", "kind", "speaker", "text", "scene"}
)
_RECORD_KEYS = (
    "line_no",
    "scope",
    "work",
    "edition",
    "revision",
    "id",
    "locale",
    "kind",
    "speaker",
    "text",
    "scene",
)
_WS_RE = re.compile(r"\s+")
_NONNEG_RE = re.compile(r"^[0-9]+$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]")
_BAD_TEXT_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]")


class ConcordanceError(ValueError):
    """Base class for schema, duplicate, and query errors."""


class SchemaError(ConcordanceError):
    """Malformed JSONL schema or invalid field value."""


class DuplicateError(SchemaError):
    """Duplicate (scope, id) pair."""


class QueryError(ConcordanceError):
    """Invalid query or search option."""


def normalize(text: str, *, ignore_whitespace: bool = False) -> str:
    """Apply NFKC and casefold, then optionally remove all whitespace."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if not isinstance(ignore_whitespace, bool):
        raise TypeError("ignore_whitespace must be a boolean")
    out = unicodedata.normalize("NFKC", text).casefold()
    return _WS_RE.sub("", out) if ignore_whitespace else out


@dataclass(frozen=True, slots=True)
class Record:
    line_no: int
    scope: str
    work: str
    edition: str
    revision: str
    id: str
    locale: str
    kind: str
    speaker: str | None
    text: str
    scene: str

    def to_dict(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in _RECORD_KEYS}


@dataclass(frozen=True, slots=True)
class MatchSpan:
    start: int
    end: int
    term: str

    def to_dict(self) -> dict[str, Any]:
        return {"term": self.term, "start": self.start, "end": self.end}


@dataclass(frozen=True, slots=True)
class Kwic:
    left: str
    match: str
    right: str
    left_clipped: bool
    right_clipped: bool

    @property
    def snippet(self) -> str:
        left = ("…" if self.left_clipped else "") + self.left
        right = self.right + ("…" if self.right_clipped else "")
        return f"{left}[{self.match}]{right}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "left": self.left,
            "match": self.match,
            "right": self.right,
            "left_clipped": self.left_clipped,
            "right_clipped": self.right_clipped,
            "snippet": self.snippet,
        }


@dataclass(frozen=True, slots=True)
class Hit:
    line_no: int
    scope: str
    work: str
    edition: str
    revision: str
    id: str
    locale: str
    kind: str
    speaker: str | None
    scene: str
    text: str
    matches: tuple[MatchSpan, ...]
    kwic: Kwic
    before: tuple[Record, ...]
    after: tuple[Record, ...]

    def to_dict(self) -> dict[str, Any]:
        data = {key: getattr(self, key) for key in _RECORD_KEYS}
        data.update(
            {
                "matches": [item.to_dict() for item in self.matches],
                "kwic": self.kwic.to_dict(),
                "before": [item.to_dict() for item in self.before],
                "after": [item.to_dict() for item in self.after],
            }
        )
        return data


@dataclass(frozen=True, slots=True)
class SearchResult:
    query: str
    locale: str | None
    terms: tuple[str, ...]
    ignore_whitespace: bool
    hits: tuple[Hit, ...]
    missing_works: tuple[str, ...]
    missing_scopes: tuple[str, ...]

    def __len__(self) -> int:
        return len(self.hits)

    def __iter__(self) -> Iterator[Hit]:
        return iter(self.hits)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": {
                "locale": self.locale,
                "text": self.query,
                "terms": list(self.terms),
            },
            "count": len(self.hits),
            "ignore_whitespace": self.ignore_whitespace,
            "missing_works": list(self.missing_works),
            "missing_scopes": list(self.missing_scopes),
            "hits": [item.to_dict() for item in self.hits],
        }


@dataclass(frozen=True, slots=True)
class Query:
    locale: str | None
    text: str

    def __post_init__(self) -> None:
        if self.locale is not None and self.locale not in ALLOWED_LOCALES:
            raise QueryError(f"unsupported locale: {self.locale!r}")
        if not isinstance(self.text, str):
            raise QueryError("query text must be a string")


def _has_control(value: str) -> bool:
    return _CONTROL_RE.search(value) is not None


def _is_bad_ident_char(ch: str) -> bool:
    return ch.isspace() or unicodedata.category(ch).startswith("C")


def _nonblank(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not _has_control(value)


def _valid_text(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and _BAD_TEXT_RE.search(value) is None
    )


def _scope_parts(scope: Any) -> tuple[str, str, str] | None:
    if not isinstance(scope, str):
        return None
    parts = scope.split("/")
    if len(parts) != 3:
        return None
    if any(not part or any(_is_bad_ident_char(ch) for ch in part) for part in parts):
        return None
    return parts[0], parts[1], parts[2]


def _valid_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and all(0x21 <= ord(ch) <= 0x7E for ch in value)
    )


def _reject_constant(token: str) -> None:
    raise ValueError(f"illegal numeric constant {token!r}")


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _record_from_object(obj: Any, line_no: int) -> Record:
    if not isinstance(obj, dict):
        raise SchemaError(f"line {line_no}: expected a JSON object")
    keys = set(obj)
    if keys != REQUIRED_FIELDS:
        missing = sorted(REQUIRED_FIELDS - keys)
        extra = sorted(keys - REQUIRED_FIELDS)
        raise SchemaError(
            f"line {line_no}: schema keys mismatch "
            f"(missing={missing}, extra={extra})"
        )
    parts = _scope_parts(obj["scope"])
    if parts is None:
        raise SchemaError(
            f"line {line_no}: invalid scope (expected work/edition/revision)"
        )
    if not _valid_id(obj["id"]):
        raise SchemaError(
            f"line {line_no}: invalid id "
            "(expected non-empty printable ASCII without spaces)"
        )
    locale = obj["locale"]
    if not isinstance(locale, str) or locale not in ALLOWED_LOCALES:
        raise SchemaError(f"line {line_no}: invalid locale")
    kind = obj["kind"]
    if not _nonblank(kind):
        raise SchemaError(f"line {line_no}: invalid kind")
    speaker = obj["speaker"]
    if speaker is not None and not _nonblank(speaker):
        raise SchemaError(f"line {line_no}: invalid speaker")
    if not _valid_text(obj["text"]):
        raise SchemaError(f"line {line_no}: invalid text")
    if not _nonblank(obj["scene"]):
        raise SchemaError(f"line {line_no}: invalid scene")
    return Record(
        line_no, obj["scope"], *parts, obj["id"], locale, kind, speaker,
        obj["text"], obj["scene"]
    )


def iter_jsonl(lines: Iterable[str] | str) -> Iterator[Record]:
    """Validate JSONL lines incrementally; reject duplicate (scope, id)."""
    if isinstance(lines, str):
        # JSON Lines uses LF or CRLF. U+2028 and U+2029 are legal inside a string.
        lines = io.StringIO(lines, newline="\n")
    seen: set[tuple[str, str]] = set()
    for line_no, raw in enumerate(lines, 1):
        if not isinstance(raw, str):
            raise SchemaError(f"line {line_no}: expected a text line")
        line = raw.removesuffix("\n").removesuffix("\r")
        if line_no == 1:
            line = line.removeprefix("\ufeff")
        if not line.strip():
            raise SchemaError(f"line {line_no}: empty line")
        try:
            obj = json.loads(
                line,
                parse_constant=_reject_constant,
                object_pairs_hook=_strict_object,
            )
        except ValueError as exc:
            raise SchemaError(f"line {line_no}: invalid JSON: {exc}") from None
        record = _record_from_object(obj, line_no)
        key = (record.scope, record.id)
        if key in seen:
            raise DuplicateError(
                f"line {line_no}: duplicate (scope, id) = "
                f"({record.scope!r}, {record.id!r})"
            )
        seen.add(key)
        yield record


def _is_combining(ch: str) -> bool:
    return (
        unicodedata.combining(ch) != 0
        or unicodedata.category(ch) in ("Mn", "Mc", "Me")
        or ch in ("\uff9e", "\uff9f")
    )


def _raw_spans(
    raw: str, ignore_whitespace: bool, normalized: str
) -> tuple[list[int], list[int]]:
    """Map each normalized code point back to [start, end) in raw text."""
    if normalized == raw:
        return list(range(len(raw))), list(range(1, len(raw) + 1))
    starts: list[int] = []
    ends: list[int] = []
    parts: list[str] = []
    i, n = 0, len(raw)
    while i < n:
        j = i + 1
        while j < n and _is_combining(raw[j]):
            j += 1
        chunk = unicodedata.normalize("NFKC", raw[i:j]).casefold()
        if ignore_whitespace:
            chunk = _WS_RE.sub("", chunk)
        for ch in chunk:
            parts.append(ch)
            starts.append(i)
            ends.append(j)
        i = j
    if "".join(parts) != normalized:
        # A compatibility decomposition can compose across two starters (e.g.
        # Hangul jamo). Keep source clusters together before case folding.
        # Never mark an entire line as the match just because offsets drifted.
        groups: list[tuple[int, int, str]] = []
        for at, char in enumerate(raw):
            lo, hi = at, at + 1
            projected = unicodedata.normalize("NFKC", char)
            while groups:
                prev_lo, _, prev = groups[-1]
                joined = unicodedata.normalize("NFC", prev + projected)
                if joined == prev + projected and not _is_combining(projected[0]):
                    break
                groups.pop()
                lo, projected = prev_lo, joined
            groups.append((lo, hi, projected))
        starts, ends, parts = [], [], []
        for lo, hi, projected in groups:
            piece = projected.casefold()
            if ignore_whitespace:
                piece = _WS_RE.sub("", piece)
            parts.append(piece)
            starts.extend([lo] * len(piece))
            ends.extend([hi] * len(piece))
        if "".join(parts) != normalized:
            raise QueryError("cannot trace normalized text to raw offsets")
    return starts, ends


@dataclass(slots=True)
class _Entry:
    record: Record
    ctx_key: tuple[str, str, str]
    ctx_pos: int
    norms: dict[bool, str] = field(default_factory=dict)
    maps: dict[bool, tuple[list[int], list[int]]] = field(default_factory=dict)

    def normalized(self, ignore_whitespace: bool) -> str:
        if ignore_whitespace not in self.norms:
            self.norms[ignore_whitespace] = normalize(
                self.record.text, ignore_whitespace=ignore_whitespace
            )
        return self.norms[ignore_whitespace]

    def mapped(self, ignore_whitespace: bool) -> tuple[str, list[int], list[int]]:
        normalized = self.normalized(ignore_whitespace)
        if ignore_whitespace not in self.maps:
            self.maps[ignore_whitespace] = _raw_spans(
                self.record.text, ignore_whitespace, normalized
            )
        starts, ends = self.maps[ignore_whitespace]
        return normalized, starts, ends


def _valid_work_filter(value: str) -> bool:
    return (
        bool(value)
        and "/" not in value
        and all(not _is_bad_ident_char(ch) for ch in value)
    )


def _valid_scope_filter(value: str) -> bool:
    return _scope_parts(value) is not None


def _valid_text_filter(value: str) -> bool:
    return bool(value.strip()) and not _has_control(value)


def _prepare_filter(
    values: Iterable[str] | str | None, name: str, validator: Any
) -> frozenset[str] | None:
    if values is None:
        return None
    if isinstance(values, str):
        items = [values]
    else:
        try:
            items = list(values)
        except TypeError:
            raise QueryError(f"{name} must be an iterable of strings") from None
    result: set[str] = set()
    for item in items:
        if not isinstance(item, str) or not validator(item):
            raise QueryError(f"invalid value in {name}: {item!r}")
        result.add(item)
    return frozenset(result)


def _nonneg(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise QueryError(f"{name} must be a non-negative integer")
    return value


def _opt_nonneg(value: Any, name: str) -> int | None:
    return None if value is None else _nonneg(value, name)


class Concordance:
    """In-memory concordance built from validated JSONL records."""

    def __init__(self, *, ignore_whitespace: bool = False) -> None:
        if not isinstance(ignore_whitespace, bool):
            raise QueryError("ignore_whitespace must be a boolean")
        self.ignore_whitespace = ignore_whitespace
        self._entries: list[_Entry] = []
        self._groups: dict[tuple[str, str, str], list[Record]] = {}
        self._works: set[str] = set()
        self._scopes: set[str] = set()

    @classmethod
    def from_jsonl(
        cls,
        source: str | os.PathLike[str] | Iterable[str],
        *,
        ignore_whitespace: bool = False,
    ) -> "Concordance":
        """Load a JSONL path, text stream, or iterable of text lines."""
        if not isinstance(ignore_whitespace, bool):
            raise QueryError("ignore_whitespace must be a boolean")
        if isinstance(source, (str, os.PathLike)):
            with open(source, "r", encoding="utf-8-sig", newline="") as handle:
                return cls._from_lines(handle, ignore_whitespace)
        return cls._from_lines(source, ignore_whitespace)

    @classmethod
    def _from_lines(cls, lines: Iterable[str], ignore_whitespace: bool) -> "Concordance":
        corpus = cls(ignore_whitespace=ignore_whitespace)
        for record in iter_jsonl(lines):
            corpus._append(record)
        return corpus

    def _append(self, record: Record) -> None:
        key = (record.scope, record.scene, record.locale)
        group = self._groups.setdefault(key, [])
        entry = _Entry(record, key, len(group))
        entry.norms[self.ignore_whitespace] = normalize(
            record.text, ignore_whitespace=self.ignore_whitespace
        )
        group.append(record)
        self._entries.append(entry)
        self._works.add(record.work)
        self._scopes.add(record.scope)

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self) -> Iterator[Record]:
        for entry in self._entries:
            yield entry.record

    @property
    def records(self) -> tuple[Record, ...]:
        return tuple(entry.record for entry in self._entries)

    def search(
        self,
        query: str,
        *,
        locale: str | None = None,
        works: Iterable[str] | str | None = None,
        scopes: Iterable[str] | str | None = None,
        speakers: Iterable[str] | str | None = None,
        kinds: Iterable[str] | str | None = None,
        ignore_whitespace: bool | None = None,
        kwic_chars: int = 24,
        context_lines: int = 1,
        limit: int | None = None,
        per_work_limit: int | None = None,
    ) -> SearchResult:
        if not isinstance(query, str):
            raise QueryError("query must be a string")
        if locale is not None and (
            not isinstance(locale, str) or locale not in ALLOWED_LOCALES
        ):
            raise QueryError(f"unsupported locale: {locale!r}")
        if ignore_whitespace is None:
            mode = self.ignore_whitespace
        elif isinstance(ignore_whitespace, bool):
            mode = ignore_whitespace
        else:
            raise QueryError("ignore_whitespace must be a boolean")
        kwic_chars = _nonneg(kwic_chars, "kwic_chars")
        context_lines = _nonneg(context_lines, "context_lines")
        limit = _opt_nonneg(limit, "limit")
        per_work_limit = _opt_nonneg(per_work_limit, "per_work_limit")
        tokens = query.split()
        if not tokens:
            raise QueryError("query must contain at least one non-whitespace term")
        terms_list: list[str] = []
        seen_terms: set[str] = set()
        for token in tokens:
            term = normalize(token, ignore_whitespace=mode)
            if not term:
                raise QueryError("query contains an empty normalized term")
            if term not in seen_terms:
                seen_terms.add(term)
                terms_list.append(term)
        terms = tuple(terms_list)
        works_set = _prepare_filter(works, "works", _valid_work_filter)
        scopes_set = _prepare_filter(scopes, "scopes", _valid_scope_filter)
        speakers_set = _prepare_filter(speakers, "speakers", _valid_text_filter)
        kinds_set = _prepare_filter(kinds, "kinds", _valid_text_filter)
        missing_works = (
            tuple(sorted(works_set - self._works))
            if works_set is not None else ()
        )
        missing_scopes = (
            tuple(sorted(scopes_set - self._scopes))
            if scopes_set is not None else ()
        )

        def result_for(hit_list: list[Hit]) -> SearchResult:
            return SearchResult(
                query.strip(), locale, terms, mode, tuple(hit_list),
                missing_works, missing_scopes,
            )

        if limit == 0 or per_work_limit == 0:
            return result_for([])
        hits: list[Hit] = []
        per_work: dict[str, int] = {}
        for entry in self._entries:
            if limit is not None and len(hits) >= limit:
                break
            record = entry.record
            if locale is not None and record.locale != locale:
                continue
            if speakers_set is not None and record.speaker not in speakers_set:
                continue
            if kinds_set is not None and record.kind not in kinds_set:
                continue
            if works_set is not None and record.work not in works_set:
                continue
            if scopes_set is not None and record.scope not in scopes_set:
                continue
            if per_work_limit is not None and per_work.get(record.work, 0) >= per_work_limit:
                continue
            normalized = entry.normalized(mode)
            if not all(term in normalized for term in terms):
                continue
            hits.append(self._make_hit(entry, terms, mode, kwic_chars, context_lines))
            per_work[record.work] = per_work.get(record.work, 0) + 1
        return result_for(hits)

    def _make_hit(
        self,
        entry: _Entry,
        terms: tuple[str, ...],
        mode: bool,
        kwic_chars: int,
        context_lines: int,
    ) -> Hit:
        record = entry.record
        normalized, starts, ends = entry.mapped(mode)
        raw = record.text
        found: set[tuple[int, int, int]] = set()
        for order, term in enumerate(terms):
            term_len = len(term)
            pos = normalized.find(term)
            while pos != -1:
                found.add((starts[pos], ends[pos + term_len - 1], order))
                pos = normalized.find(term, pos + 1)
        ordered = sorted(found)
        matches = tuple(
            MatchSpan(start, end, terms[order]) for start, end, order in ordered
        )
        primary_start, primary_end, _ = ordered[0]
        left_start = max(0, primary_start - kwic_chars)
        right_end = min(len(raw), primary_end + kwic_chars)
        kwic = Kwic(
            raw[left_start:primary_start],
            raw[primary_start:primary_end],
            raw[primary_end:right_end],
            left_start > 0,
            right_end < len(raw),
        )
        if context_lines:
            group = self._groups[entry.ctx_key]
            before = tuple(group[max(0, entry.ctx_pos - context_lines):entry.ctx_pos])
            after = tuple(
                group[entry.ctx_pos + 1:entry.ctx_pos + 1 + context_lines]
            )
        else:
            before, after = (), ()
        return Hit(
            record.line_no, record.scope, record.work, record.edition,
            record.revision, record.id, record.locale, record.kind,
            record.speaker, record.scene, record.text, matches, kwic,
            before, after,
        )

    def search_many(
        self, queries: Iterable[Query], **options: Any
    ) -> list[SearchResult]:
        results: list[SearchResult] = []
        for item in queries:
            if not isinstance(item, Query):
                raise QueryError("queries must contain Query objects")
            results.append(self.search(item.text, locale=item.locale, **options))
        return results


def _query_arg(value: str) -> Query:
    locale, sep, text = value.partition(":")
    if not sep or locale not in ALLOWED_LOCALES:
        raise argparse.ArgumentTypeError(
            "expected LOCALE:TEXT with LOCALE zh-CN or ja-JP"
        )
    if not text.strip():
        raise argparse.ArgumentTypeError("query text must not be empty")
    return Query(locale, text)


def _cli_nonneg_int(value: str) -> int:
    if not _NONNEG_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("expected a non-negative integer")
    try:
        return int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a non-negative integer") from None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Search strict Chinese/Japanese JSONL concordance data. "
            "Each query is reported independently in argument order."
        )
    )
    parser.add_argument("source", nargs="?", help="JSONL path, or '-' for stdin")
    parser.add_argument(
        "-i", "--input", dest="source_opt", metavar="PATH",
        help="JSONL path, or '-' for stdin (alternative to positional path)",
    )
    parser.add_argument(
        "--query", action="append", dest="queries", required=True,
        type=_query_arg, metavar="LOCALE:TEXT",
        help="repeatable independent query, e.g. zh-CN:魔法",
    )
    parser.add_argument(
        "--ignore-whitespace", action="store_true",
        help="remove all whitespace during normalization",
    )
    parser.add_argument("--work", action="append", metavar="WORK")
    parser.add_argument("--scope", action="append", metavar="SCOPE")
    parser.add_argument("--speaker", action="append", metavar="SPEAKER")
    parser.add_argument("--kind", action="append", metavar="KIND")
    parser.add_argument(
        "--kwic-chars", type=_cli_nonneg_int, default=24, metavar="N",
        help="characters on each side of the keyword (default: 24)",
    )
    parser.add_argument(
        "--context-lines", type=_cli_nonneg_int, default=1, metavar="N",
        help="neighbours in the same scope/scene/locale (default: 1)",
    )
    parser.add_argument(
        "--limit", type=_cli_nonneg_int, default=None, metavar="N",
        help="total hit cap per query",
    )
    parser.add_argument(
        "--per-work-limit", type=_cli_nonneg_int, default=None, metavar="N",
        help="hit cap per work per query",
    )
    parser.add_argument(
        "--json", action="store_true", help="emit machine-readable JSON"
    )
    return parser


def _load_cli_corpus(source: str, ignore_whitespace: bool) -> Concordance:
    if source != "-":
        return Concordance.from_jsonl(source, ignore_whitespace=ignore_whitespace)
    if hasattr(sys.stdin, "buffer"):
        stream = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8-sig", newline="")
        try:
            return Concordance.from_jsonl(stream, ignore_whitespace=ignore_whitespace)
        finally:
            stream.detach()
    return Concordance.from_jsonl(sys.stdin, ignore_whitespace=ignore_whitespace)


def _missing_union(results: Sequence[SearchResult]) -> tuple[list[str], list[str]]:
    works = sorted({w for result in results for w in result.missing_works})
    scopes = sorted({s for result in results for s in result.missing_scopes})
    return works, scopes


def _speaker_label(speaker: str | None) -> str:
    return "-" if speaker is None else speaker


def _render_text(results: Sequence[SearchResult]) -> str:
    lines: list[str] = []
    for index, result in enumerate(results, 1):
        lines.append(
            f"=== query {index}: locale={result.locale or '*'} "
            f"text={result.query!r} terms={list(result.terms)!r} "
            f"hits={len(result.hits)} ==="
        )
        if result.missing_works:
            lines.append("missing works: " + ", ".join(result.missing_works))
        if result.missing_scopes:
            lines.append("missing scopes: " + ", ".join(result.missing_scopes))
        for hit in result.hits:
            lines.append(
                f"[{hit.id}] line={hit.line_no} scope={hit.scope} "
                f"scene={hit.scene} kind={hit.kind} "
                f"speaker={_speaker_label(hit.speaker)}"
            )
            lines.append(f"  {hit.kwic.snippet}")
            for label, neighbours in (("before", hit.before), ("after", hit.after)):
                for neighbour in neighbours:
                    lines.append(
                        f"  {label} [{neighbour.id}] line={neighbour.line_no} "
                        f"speaker={_speaker_label(neighbour.speaker)}: "
                        f"{neighbour.text}"
                    )
        if not result.hits:
            lines.append("(no hits)")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.source is not None and args.source_opt is not None:
        parser.error("provide input either positionally or with --input, not both")
    source = args.source if args.source is not None else args.source_opt
    if source is None:
        parser.error("input path is required (use '-' for stdin)")
    try:
        corpus = _load_cli_corpus(source, args.ignore_whitespace)
        results = corpus.search_many(
            args.queries,
            works=args.work,
            scopes=args.scope,
            speakers=args.speaker,
            kinds=args.kind,
            ignore_whitespace=args.ignore_whitespace,
            kwic_chars=args.kwic_chars,
            context_lines=args.context_lines,
            limit=args.limit,
            per_work_limit=args.per_work_limit,
        )
    except (ConcordanceError, OSError, UnicodeError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
    missing_works, missing_scopes = _missing_union(results)
    if missing_works:
        sys.stderr.write("warning: missing works: " + ", ".join(missing_works) + "\n")
    if missing_scopes:
        sys.stderr.write("warning: missing scopes: " + ", ".join(missing_scopes) + "\n")
    if args.json:
        payload = {
            "queries": [result.to_dict() for result in results],
            "missing_works": missing_works,
            "missing_scopes": missing_scopes,
        }
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(_render_text(results) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
