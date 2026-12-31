"""Build a work-level shelf without rewriting edition identities, data, or progress.
Input is reviewed metadata only. No filesystem access except the named JSON document.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import unicodedata


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}', value),
            'invalid stable identifier')
    require(value not in ('constructor', 'prototype'), 'reserved identifier')
    return value


def label(value):
    require(isinstance(value, str) and 0 < len(value) <= 300 and value.strip()
            and not any(ord(c) < 32 for c in value), 'invalid edition label')
    return value.strip()


def is_demo(*, title='', original_title='', edition='', edition_kind='', is_demo=False):
    """An explicit label vetoes an edition. Do not pass text from individual scenes."""
    require(type(is_demo) is bool, 'expected a demo flag')
    if is_demo or edition_kind in ('trial', 'demo', 'sample', 'teaser'):
        return True
    if isinstance(edition, str) and edition.casefold() in ('trial', 'sample', 'demo', 'teaser'):
        return True
    for value in (title, original_title, edition):
        require(isinstance(value, str), 'invalid title field')
        text = unicodedata.normalize('NFKC', value).casefold()
        if re.search(r'(?:^|[^a-z0-9])(?:demo|trial[ -]?ver(?:sion)?|demo[ -]?ver(?:sion)?)(?:$|[^a-z0-9])'
                     r'|[({【\[]\s*trial\s*[)}】\]]|体[験验]版|體驗版|試玩版|试玩版|お試し版', text):
            return True
    return False


def build_shelf(units, registry, *, partial=False):
    """units maps stable edition IDs, in acquisition order, to reading-unit counts.
    registry.families lists confirmed editions in preferred order. Omitted records remain singletons.
    partial=True is only for a deliberately reduced installation.
    """
    require(type(units) is dict and type(registry) is dict, 'expected two objects')
    require(set(registry) == {'retired', 'families'} and type(partial) is bool, 'unexpected registry fields')
    for slug, number in units.items():
        identifier(slug)
        require(type(number) is int and number > 0, 'a registered edition requires positive units')
    require(type(registry['retired']) is list and type(registry['families']) is list, 'invalid registry')
    gone = {identifier(s) for s in registry['retired']}
    require(len(gone) == len(registry['retired']), 'repeated retirement')
    require(partial or gone <= units.keys(), 'unknown retired edition')
    primary = {slug: slug for slug in units if slug not in gone}
    claimed = gone.copy()
    labels = {}
    for family in registry['families']:
        require(type(family) is dict and set(family) == {'name', 'versions'}, 'invalid family')
        name = label(family['name'])
        versions = family['versions']
        require(type(versions) is list and len(versions) >= 2, 'expected a confirmed group')
        available, captions = [], set()
        for value in versions:
            require(type(value) is dict and set(value) == {'key', 'label'}, 'invalid member')
            key, caption = identifier(value['key']), label(value['label'])
            require(key not in claimed and caption not in captions, 'duplicate, ambiguous, or retired edition')
            claimed.add(key)
            captions.add(caption)
            require(partial or key in units, 'unknown edition')
            if key in primary:
                available.append(key)
                labels[key] = name + ' · ' + caption
        for key in available:
            primary[key] = available[0]
    titles = list(dict.fromkeys(primary.values()))
    return dict(slots=len(units), works=len(titles), versions=len(primary),
                reading=sum(units[k] for k in titles), labels=labels, primary=primary,
                titles=titles, hidden=sorted(gone & units.keys()))


def review_identity(edition_id, channel, language, origin, release):
    """The owner edition and translation track are both part of the identity."""
    return (identifier(edition_id), label(channel), label(language), label(origin), label(release))


def unique(pairs):
    obj = {}
    for k, v in pairs:
        require(k not in obj, 'repeated JSON key')
        obj[k] = v
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('metadata', type=Path)
    parser.add_argument('--partial', action='store_true', help='accept a deliberately reduced local catalogue')
    args = parser.parse_args()
    if not args.metadata.is_file() or args.metadata.stat().st_size > 4 * 1024 * 1024:
        parser.error('provide a small metadata file')
    raw = json.loads(args.metadata.read_text('utf-8-sig'), object_pairs_hook=unique)
    require(type(raw) is dict and set(raw) == {'units', 'registry'}, 'unexpected metadata')
    print(json.dumps(build_shelf(**raw, partial=args.partial), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
