"""Game updates, catalog comparison and patch precedence."""
import json

import pytest

from pbz_editor.bootstrap import mark_new_items, sha
from pbz_editor.catalog_builder import item_metadata
from pbz_editor.icons import UTOC, index_digest
from pbz_editor.resources_reader import open_archive


@pytest.mark.parametrize('category', ['weapon', 'phantom'])
def test_untranslated_weapon_title_does_not_use_a_skill_name(category):
    row = {'id': 'example', 'row_name': '原始武器名', 'text_keys': ['Title', 'Skill'],
           'start': 0, 'end': 100, 'id_offset': 76}
    item = item_metadata(row, category, 'table', {'Skill': '伤害能力'}, {'Title': 'Example'})
    assert item['name'] == '原始武器名'
    assert item['name_en'] == 'Example'


def test_catalog_marks_only_additions_in_previously_available_categories(tmp_path):
    def save_previous(data):
        raw = json.dumps(data).encode()
        (tmp_path / 'catalog.json').write_bytes(raw)
        (tmp_path / 'manifest.json').write_text(json.dumps({'files': {'catalog.json': sha(raw)}}))

    save_previous({'available_categories': ['weapon'], 'sources': [{'category': 'weapon', 'sha256': 'old'}],
                   'items': [{'id': 'First', 'category': 'weapon'}]})
    current = {'available_categories': ['weapon', 'phantom'],
               'sources': [{'category': 'weapon', 'sha256': 'new'}],
               'items': [{'id': 'first', 'category': 'weapon', 'supported': True},
                         {'id': 'second', 'category': 'weapon', 'supported': True},
                         {'id': 'third', 'category': 'phantom', 'supported': True}]}
    mark_new_items(current, tmp_path)
    assert [item['id'] for item in current['items'] if item.get('new_since_update')] == ['second']
    save_previous(current)
    current['items'][1].pop('new_since_update')
    mark_new_items(current, tmp_path)
    assert current['items'][1].pop('new_since_update')
    (tmp_path / 'catalog.json').write_text('{}')
    mark_new_items(current, tmp_path)
    assert not any(item.get('new_since_update') for item in current['items'])


def test_numeric_patches_overlay_only_the_members_they_supply(tmp_path):
    base = tmp_path / UTOC
    base.parent.mkdir(parents=True)
    base.write_bytes(b'base')
    old_digest = index_digest(tmp_path)
    for suffix in ('_2_P', '_10_P', '_P', '_other_P'):
        base.with_stem(base.stem + suffix).write_bytes(suffix.encode())

    class Reader:
        mount = '../../../'

        def __init__(self, path, codec):
            self.content = path.read_bytes()
            self.files = ['Weapon'] if path != base else ['weapon', 'Goods', 'Removed']
            self.deleted = ['Removed'] if self.content == b'_2_P' else []

        def read_file(self, path):
            assert path in self.files
            return self.content

    store = open_archive(Reader, base, None)
    assert store.read_file('weapon') == b'_10_P'
    assert store.read_file('Goods') == b'base'
    with pytest.raises(KeyError):
        store.read_file('Removed')
    assert index_digest(tmp_path) != old_digest
