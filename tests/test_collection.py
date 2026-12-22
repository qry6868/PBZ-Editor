from types import SimpleNamespace
import struct
import pytest

from pbz_editor.catalog_builder import weapon_properties
from pbz_editor.collection import upgrade_limit, soul_materials, percent, differences
from pbz_editor.updates import newest_release


@pytest.mark.parametrize('copies,limit', [(0, 29), (1, 34), (3, 44), (6, 59), (12, 59), (-1, None), (True, None)])
def test_native_weapon_upgrades_use_reacquisitions_not_cycle_number(copies, limit):
    assert upgrade_limit({'upgrade_steps': 59}, {'ReincarnationCount': copies, 'AcquiredCycle': 9}) == limit
    assert upgrade_limit({'upgrade_steps': 9}, {}) == 9
    assert upgrade_limit({}, {}) is None


def test_extract_only_unique_materials_and_upgrade_headers():
    header = struct.pack('<I', 59) + bytes.fromhex('801510000000000002000000')
    names = ['None', 'TU', 'TU_01001']
    goods = {'TU_01001', 'TU_123'}
    part = struct.pack('<III', 1, 124, 1)
    assert weapon_properties(header + part, names, goods) == {'upgrade_steps': 59, 'soul_material': 'TU_123'}
    extra = struct.pack('<III', 2, 0, 1)
    assert weapon_properties(header * 2 + part + extra, names, goods) == {}
    assert weapon_properties(header + part, names, set()) == {'upgrade_steps': 59}


def test_tempered_items_and_lifetime_totals_do_not_inflate_or_hide_need():
    definitions, items = {}, {}
    for i in range(4):
        key = ('weapon', str(i))
        definitions[key] = {'name': str(i), 'soul_material': 'A' if i < 3 else None}
        items[key] = {'id': str(i), 'record': {'AlreadySnapSoul': 1 if i == 0 else 0}}
    definitions['goods', 'a'] = {'name': 'Test material'}
    items['goods', 'a'] = {'quantity': 1, 'record': {'MaxAmount': 9}}
    rows, tempered, unknown = soul_materials(SimpleNamespace(items=items, definitions=definitions))
    assert rows == [({'name': 'Test material'}, ['1', '2'], 1, 1)]
    assert tempered == ['0'] and unknown == ['3']


def test_compare_equipped_and_tempered_states_and_percentage_rounding():
    item = {'id': 'A', 'category': 'weapon', 'quantity': 1, 'record': {}}
    assert len(list(differences([item], [dict(item, record={'AlreadySnapSoul': 1})]))) == 1
    assert percent(0, 0) == '—'
    assert percent(9, 9) == '100%'
    assert percent(9999, 10000) != '100%'


def test_only_published_combined_windows_releases_are_updates():
    def release(tag, draft=False):
        return {'tag_name': tag, 'draft': draft, 'prerelease': True,
                'assets': [{'name': f'PBZ-Editor-{tag[1:]}-windows-x64.zip', 'state': 'uploaded'}]}
    choices = [release('v0.6.0'), release('achievements-v9.0.0'), release('v9.0.0', draft=True),
               release('v0.7.0/abc'), {'tag_name': 'v2.0.0', 'assets': []}]
    assert newest_release(choices, '0.6.0') is None
    assert newest_release(choices + [release('v0.10.0'), release('v0.9.0')], '0.6.0') == 'v0.10.0'
