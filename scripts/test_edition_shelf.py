"""Synthetic tests. No real catalogue, web services, or saved ratings are used."""
from pathlib import Path
import copy
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from edition_shelf import build_shelf, is_demo, review_identity, unique


def fixture():
    return {'a': 7, 'b': 4, 'sketch': 3, 'c': 6}, {
        'retired': ['sketch'],
        'families': [{'name': '合成作品', 'versions': [
            {'key': 'c', 'label': '原文'}, {'key': 'a', 'label': '译文'}]}]}


class TestShelf(unittest.TestCase):
    def test_canonical_totals_and_order(self):
        units, registry = fixture()
        before = copy.deepcopy(registry)
        item = build_shelf(units, registry)
        self.assertEqual((item['slots'], item['versions'], item['works'], item['reading']), (4, 3, 2, 10))
        self.assertEqual(item['titles'], ['c', 'b'])
        self.assertEqual(item['primary'], {'a': 'c', 'b': 'b', 'c': 'c'})
        self.assertEqual(item['hidden'], ['sketch'])
        self.assertEqual(before, registry)

    def test_partial_install(self):
        _, registry = fixture()
        with self.assertRaises(ValueError):
            build_shelf({'a': 7}, registry)
        reduced = build_shelf({'a': 7}, registry, partial=True)
        self.assertEqual(reduced['titles'], ['a'])
        self.assertEqual(reduced['reading'], 7)
        self.assertEqual(build_shelf({}, registry, partial=True)['works'], 0)

    def test_no_implicit_similarity(self):
        result = build_shelf({'east': 2, 'east-2': 2}, {'retired': [], 'families': []})
        self.assertEqual(result['works'], 2)

    def test_collisions(self):
        for case in ('edition', 'label', 'retired', 'unknown', 'family'):
            units, reg = fixture()
            versions = reg['families'][0]['versions']
            if case == 'edition':
                versions[0]['key'] = 'a'
            if case == 'label':
                versions[0]['label'] = '译文'
            if case == 'retired':
                versions[0]['key'] = 'sketch'
            if case == 'unknown':
                versions[0]['key'] = 'absent'
            if case == 'family':
                reg['families'] *= 2
            with self.assertRaises(ValueError, msg=case):
                build_shelf(units, reg)

    def test_labels_and_demo(self):
        for title in ('Paper (Demo)', '测试 · 體驗版', '序章／体験版', '短篇 试玩版', 'ＤＥＭＯ', '限定 Trial Ver.'):
            self.assertTrue(is_demo(title=title))
        self.assertTrue(is_demo(edition_kind='demo'))
        self.assertFalse(is_demo(title='Demonstration', original_title='完整版'))
        self.assertFalse(is_demo(edition='full-v1'))
        self.assertFalse(is_demo(title='The Trial of Monday'))
        self.assertTrue(is_demo(title='A [Trial]'))
        self.assertTrue(is_demo(edition='trial'))

    def test_same_language_does_not_merge_reviews(self):
        keys = {review_identity(s, 'published', 'zh-TW', 'group', track)
                for s in ('a', 'c') for track in ('cut-1', 'cut-2')}
        self.assertEqual(len(keys), 4)

    def test_format_errors(self):
        with self.assertRaises(ValueError):
            unique([('a', 1), ('a', 2)])
        for slug, units in (('x', True), ('x', -1), ('../x', 2), ('x', '3')):
            with self.assertRaises(ValueError):
                build_shelf({slug: units}, {'retired': [], 'families': []})


if __name__ == '__main__':
    unittest.main()
