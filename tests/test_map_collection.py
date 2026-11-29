import json
import zlib

import pytest

from pbz_editor import map_collection
from pbz_editor.catalog import Catalog
from pbz_editor.core import EditorError, PBZSContainer, SaveChangedError, SaveSession
from pbz_editor.map_collection import CollectionRegion, Point, apply_collection, scan_collection


@pytest.fixture
def collection_case(tmp_path, monkeypatch):
    source = tmp_path / 'collection.sav'
    container = PBZSContainer(bytes(range(32)))
    data = {
        'PBZGameSystem': {'CycleCount': 1, 'CurrentLevelName': 'PBZ_HouJie_WP',
                          'CompleteAddItemMobDomainNames': ['existing-domain']},
        'Inventory': {
            'AccessoryInfos': {'AC_ResistRanged': {'CurrentLevel': 1, 'AcquiredCycle': 0, 'Note': 'keep'}},
            'AccessoryIDs': ['AC_ResistRanged'],
            'InventoryInfos': {'Item_Piece_001': {'CurrentAmount': 7, 'MaxAmount': 39, 'AcquiredCycle': 1}},
        },
        'EventPipeline': {'ExecuteNodeGuid': {'completed-challenge': {'flag': 1}}},
        'LevelActorManager': {'bp_rubbish_c_already': {'Destroy': True}},
        'BellManager': {'ActivateBellIDs': [], 'ActivateCraneBellIDs': []},
    }
    raw = json.dumps(data).encode()[:-1] + b', "Unrelated": 0.10000000000000001}'
    entries = []
    for name, slot_data in [('__Advanced__', b'{"LastContinueSlot":"AutoSave0"}'), ('AutoSave0', raw), ('ManualSave1', raw)]:
        entries.append({'name': name, 'raw': slot_data, 'json': json.loads(slot_data), 'algorithm': 1,
                        'flag': 1, 'block': container.seal(zlib.compress(slot_data))})
    source.write_bytes(container.encode(entries, {}))
    session = SaveSession(source, tmp_path / 'game', container, source.read_bytes(), tmp_path / 'private')
    catalog = Catalog([{'id': 'AC_ResistRanged', 'category': 'accessory', 'name': '避箭护符'},
                       {'id': 'F_06003', 'category': 'goods', 'name': '其一：断指'}])
    points = (
        Point('PangZhen', 'AccessoryItemDatas', 'AC_ResistRanged'),
        Point('HouJie', 'AccessoryItemDatas', 'ac_resistranged'),
        Point('PangZhen', 'MemoryFlowerData', 'F_06003'),
        Point('HouJie', 'HeiShiItemData', 'Item_Piece_001', domain='missing-domain'),
        Point('PangZhen', 'HeiShiItemData', 'Item_Piece_001', actor='MapA-BP_Rubbish_C_Already'),
        Point('PangZhen', 'BellDatas', 'bell-to-activate'),
        Point('HouJie', 'RongShu', 'None', nodes=('completed-challenge',)),
        Point('XiMeng', 'LongZhu', 'None', nodes=('unfinished-challenge',)),
    )
    mountain_points = (Point('DuanHunYa', 'MemoryFlowerData', 'F_06003'),
                       Point('DuanHunYa', 'HeiShiItemData', 'Item_Piece_001', actor='MapB-BP_Chest_C_New'))
    regions = {'pangzhen': CollectionRegion(('pangzhen', 'houjie', 'ximeng'), points),
               'duanhunshan': CollectionRegion(('duanhunshan', 'duanhunya'), mountain_points)}
    monkeypatch.setattr(map_collection, '_load_regions', lambda _: regions)
    monkeypatch.setattr('pbz_editor.core._game_processes', lambda _: [])
    return session, catalog


def test_scans_and_fills_only_verified_collection_records(collection_case):
    session, catalog = collection_case
    slot = 'AutoSave0'
    before = session.source
    previous = session._entry(slot)['json']
    other_slot = session._entry('ManualSave1')['block']
    scan = scan_collection(session, slot, catalog)
    assert scan['current_region'] == 'pangzhen'
    report = scan['scopes']['pangzhen']
    assert {key: report['totals'][key] for key in ('equipment', 'blackstone', 'flowers', 'challenges')} == {
        'equipment': [0, 1], 'blackstone': [1, 2], 'flowers': [0, 1], 'challenges': [1, 2],
    }
    assert len(report['fixable']) == 3
    assert [point[0] for point in report['unresolved']] == ['bells', 'challenges']
    assert session.save_path.read_bytes() == before and not session.backup_dir.exists()

    applied = apply_collection(session, slot, catalog, 'pangzhen', scan['source_sha256'])
    after = session._entry(slot)['json']
    assert applied['operation_count'] == 3 and applied['affected_slots'] == [slot]
    assert len(list(session.backup_dir.glob('*.sav'))) == 1
    assert next(session.backup_dir.glob('*.sav')).read_bytes() == before
    assert session._entry('ManualSave1')['block'] == other_slot
    assert b'0.10000000000000001' in session._entry(slot)['raw']
    assert after['Inventory']['AccessoryInfos']['AC_ResistRanged'] == {'CurrentLevel': 1, 'AcquiredCycle': 1, 'Note': 'keep'}
    assert after['Inventory']['InventoryInfos']['F_06003']['AcquiredCycle'] == 1
    assert after['Inventory']['InventoryInfos']['Item_Piece_001'] == previous['Inventory']['InventoryInfos']['Item_Piece_001']
    assert after['Inventory']['AccessoryIDs'] == previous['Inventory']['AccessoryIDs']
    assert after['PBZGameSystem']['CompleteAddItemMobDomainNames'] == ['existing-domain', 'missing-domain']
    assert after['EventPipeline'] == previous['EventPipeline'] and after['BellManager'] == previous['BellManager']
    assert after['LevelActorManager'] == previous['LevelActorManager']

    rescanned = scan_collection(session, slot, catalog)
    final = rescanned['scopes']['pangzhen']
    assert not final['fixable'] and final['unresolved'] == report['unresolved']
    assert final['totals']['blackstone'] == [2, 2]
    assert rescanned['scopes']['duanhunshan']['totals']['blackstone'] == [0, 1]
    assert apply_collection(session, slot, catalog, 'pangzhen', rescanned['source_sha256'])['operation_count'] == 0
    assert len(list(session.backup_dir.glob('*.sav'))) == 1


def test_batch_fills_all_regions_with_one_backup_and_no_double_grant(collection_case):
    session, catalog = collection_case
    slot = 'AutoSave0'
    scan = scan_collection(session, slot, catalog)
    assert len(scan['scopes'][None]['fixable']) == 5
    result = apply_collection(session, slot, catalog, None, scan['source_sha256'])
    assert result['operation_count'] == 5
    after = session._entry(slot)['json']
    assert after['Inventory']['InventoryInfos']['F_06003']['CurrentAmount'] == 1
    assert after['LevelActorManager']['MapB-BP_Chest_C_New'] == {'SwitchState': True}
    refreshed = scan_collection(session, slot, catalog)
    assert all(not report['fixable'] for report in refreshed['scopes'].values())
    assert len(list(session.backup_dir.glob('*.sav'))) == 1


def test_map_groups_match_cross_area_points_and_excluded_rows():
    points = {name: [Point(name, 'BellDatas', name)] for name in
              ('xigu', 'pangzhen', 'houjie', 'ximeng', 'duanhunya', 'test', 'legacy')}
    groups = {'XiGu': [], 'PangZhen': ['XiMeng', 'HouJie', 'PangZhen'], 'HouJie': [],
              'DuanHunShan': ['DuanHunShan', 'DuanHunYa'], 'Empty': [], 'Test': []}
    regions = map_collection._build_regions(points, groups, {'pangzhen': ['pangzhen', 'houjie']}, {'test', 'legacy'})
    assert set(regions) == {'xigu', 'pangzhen', 'duanhunshan'}
    assert set(regions['pangzhen'].map_ids) == {'pangzhen', 'houjie', 'ximeng'}
    assert regions['duanhunshan'].map_ids == ('duanhunshan', 'duanhunya')
    with pytest.raises(ValueError, match='Incomplete'):
        map_collection._build_regions(points, groups, {'pangzhen': ['pangzhen', 'houjie']}, {'test'})


@pytest.mark.parametrize('conflict,error', [('running', EditorError), ('disk', SaveChangedError), ('session', SaveChangedError)])
def test_map_fill_checks_game_and_both_source_snapshots(collection_case, monkeypatch, conflict, error):
    session, catalog = collection_case
    report = scan_collection(session, 'AutoSave0', catalog)
    if conflict == 'running':
        monkeypatch.setattr('pbz_editor.core._game_processes', lambda _: [123])
    elif conflict == 'disk':
        session.save_path.write_bytes(b'fresh game progress')
    else:
        report['source_sha256'] = '0' * 64
    before = session.save_path.read_bytes()
    with pytest.raises(error):
        apply_collection(session, 'AutoSave0', catalog, 'pangzhen', report['source_sha256'])
    assert session.save_path.read_bytes() == before
    assert not session.backup_dir.exists()
