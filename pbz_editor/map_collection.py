"""Scan the game's collection regions and fill verified gaps in one save slot."""
from dataclasses import dataclass
import json
import re
import struct

from .core import CATEGORY_FIELDS, EditorError, LosslessJSON, SaveChangedError, edit_inventory, sha256
from .pak_reader import PakReader
from .region_builder import debug_map, fname, header, read_map_groups, u32
from .resources_reader import IoStore, Reader, name_batch, open_archive


BUCKETS = {
    'BellDatas': 'bells', 'WeaponItemDatas': 'weapons', 'ShaChiWeaponItemDatas': 'weapons',
    'AccessoryItemDatas': 'equipment', 'MedicineItemDatas': 'equipment',
    'RongShu': 'challenges', 'LongZhu': 'challenges', 'DaoCaoRen': 'challenges',
    'HupoItemData': 'amber', 'HeiShiItemData': 'blackstone', 'MemoryFlowerData': 'flowers',
}
ITEM_CATEGORIES = {
    'WeaponItemDatas': 'weapon', 'ShaChiWeaponItemDatas': 'phantom',
    'AccessoryItemDatas': 'accessory', 'MedicineItemDatas': 'medicine', 'MemoryFlowerData': 'goods',
}
NATIVE_ARRAYS = (
    'BellDatas', 'HeiShiItemData', 'HupoItemData', 'MemoryFlowerData', 'YaoShiItemData',
    'PrimaryItemData', 'WeaponItemDatas', 'ShaChiWeaponItemDatas', 'AccessoryItemDatas',
    'MedicineItemDatas', 'RongShu', 'LongZhu', 'DaoCaoRen',
)
RESOURCE_ERROR = '当前游戏版本的地图收集数据尚未验证，已取消扫描。'
SAVE_ERROR = '所选进度的地图收集记录无法识别。'


@dataclass(frozen=True)
class Point:
    map_id: str
    kind: str
    item_id: str
    actor: str = 'None'
    domain: str = 'None'
    nodes: tuple[str, ...] = ()


@dataclass(frozen=True)
class CollectionRegion:
    map_ids: tuple[str, ...]
    points: tuple[Point, ...]


def _decode_points(data):
    names, _ = name_batch(data)
    fields, zeros, pos = header(data, u32(data, 4))
    count = u32(data, pos + 4)
    if fields != [0, 1] or zeros or u32(data, pos) or not 1 <= count <= 30:
        raise ValueError('Invalid map item table')
    pos += 8
    maps = {}
    base = ('name', 'name', 'nodes', 'name', 'name', 'name', 'position')
    for _ in range(count):
        map_id, pos = fname(data, pos, names)
        fields, zeros, pos = header(data, pos)
        if fields != list(range(len(NATIVE_ARRAYS))) or zeros or map_id.casefold() in maps:
            raise ValueError('Invalid map item arrays')
        points = maps[map_id.casefold()] = []
        for kind in NATIVE_ARRAYS:
            length = u32(data, pos)
            pos += 4
            schema = ('name', 'name', 'position') if kind == 'BellDatas' else base
            if kind in ITEM_CATEGORIES and kind != 'MemoryFlowerData':
                schema = ('name',) + schema
            if length > 500:
                raise ValueError('Invalid collection array size')
            for _ in range(length):
                fields, zeros, pos = header(data, pos)
                if fields != list(range(len(schema))):
                    raise ValueError('Invalid collection point')
                values = []
                for i, field in enumerate(schema):
                    if i in zeros:
                        values.append(() if field == 'nodes' else 'None')
                    elif field == 'name':
                        # Native actor instance names use the full FName number range.
                        value, pos = fname(data, pos, names, max_number=0xffffffff)
                        values.append(value)
                    elif field == 'position':
                        pos += 12
                        values.append(None)
                    else:
                        reader = Reader(data, pos)
                        node_count = reader.u32()
                        if node_count > 100:
                            raise ValueError('Invalid collection node count')
                        values.append(tuple(reader.fstring() for _ in range(node_count)))
                        pos = reader.p
                if kind == 'BellDatas':
                    ident, point_map, _ = values
                    point = Point(map_id, kind, ident)
                else:
                    actor, item, nodes, domain, _, point_map, _ = values[-7:]
                    point = Point(map_id, kind, values[0] if len(values) == 8 else item, actor, domain, nodes)
                if point_map.casefold() != map_id.casefold():
                    raise ValueError('Mismatched collection map')
                if kind in BUCKETS:
                    points.append(point)
    _, end = debug_map(data, pos, names)
    if end != len(data) - 4 or data[end:] != b'\0' * 4:
        raise ValueError('Invalid map item table boundary')
    return maps


def _build_regions(points, map_groups, merge_groups, excluded):
    # Match the game's map panel grouping. Some display maps contain several
    # native submaps, whose collection points appear on the same panel.
    groups = {key.casefold(): tuple(dict.fromkeys(name.casefold() for name in (members or [key])))
              for key, members in map_groups.items()}
    for key, members in merge_groups.items():
        merged = dict.fromkeys(members)
        for name in members:
            merged.update(dict.fromkeys(groups.get(name, ())))
            if name != key:
                groups.pop(name, None)
        groups[key] = tuple(merged)
    regions, included = {}, set()
    for key, members in groups.items():
        allowed = tuple(name for name in members if name not in excluded)
        entries = tuple(point for name in allowed for point in points.get(name, ()))
        if not entries:
            continue
        if included.intersection(allowed):
            raise ValueError('Overlapping collection maps')
        included.update(allowed)
        regions[key] = CollectionRegion(allowed, entries)
    if not regions or {name for name, entries in points.items() if entries and name not in excluded} - included:
        raise ValueError('Incomplete collection map coverage')
    return regions


def _load_regions(session):
    session._check_game()
    root = session.game_dir / 'ProjectPBZ/Content/Paks'
    codec = session.container.codec
    try:
        pak = open_archive(PakReader, root / 'ProjectPBZ-Windows.pak', codec)
        rules = pak.read_file('ProjectPBZ/Content/JavaScript/UI/Widget/Foundation/MapItemCompletion.js')
        map_panel = pak.read_file('ProjectPBZ/Content/JavaScript/UI/Widget/Map.js')
        total_rules = pak.read_file('ProjectPBZ/Content/JavaScript/Library/MapItemCompletionCalc.js')
        group_rules = pak.read_file('ProjectPBZ/Content/JavaScript/Library/MapAreaGroups.js')
        store = open_archive(IoStore, root / 'ProjectPBZ-Windows.utoc', codec)
        assets = {path.casefold(): path for path in store.files}
        data = store.read_file(assets['projectpbz/content/pbzcontent/maps/dt_mapitemdata.uasset'])
        groups_data = store.read_file(assets['projectpbz/content/pbzcontent/ui/ingame/map/da_mapidasset.uasset'])
        inventory = store.read_file(assets['projectpbz/content/pbzcontent/datatable/item/dt_inventorydata.uasset'])
        # These fingerprints bind point records, panel rules and the game's
        # exclusions. Flower points on the included maps are F_/FS_ entries.
        if (sha256(rules) not in ('031ff506593d2efb6ce7eda60e87cbecb8c58e137e1ca0f6a660dcde29144b8e',
                                 'dc7a7f44aa7af0e4f6816bed2c5afe3b6316fa7619de9ca25816f76c437f95f5')
                or sha256(map_panel) not in ('3ccc47ea79060153c8e824a16c0a358d208bb7dcab343fdf5b348b2cd1f87bb8',
                                             '44e6a10741403af0cc5dee63ec816dd2096a71d08668ec8f864994ceb945dc70')
                or sha256(total_rules) not in ('e1a363d0e5e00985338da53d628c3e861c6bb9b67b2098de8dbe6bf7a412dcf8',
                                               'cd832b207f1fe2a03126ec17d032acac9c1733c16f2766618b238d7842c6f4a7')
                or sha256(group_rules) not in ('dbeaca0b683da5fc5e9aae7d32a8254590130f0d67be590b1e7d9946952419e4',
                                               '3243861835d4d97545bbb8ff73d3cd2443fc228aa806db3b9193951a96323886')
                or sha256(data) != '64010746ef71ac987d9261c4251d733bacc4780feb44b5dbbe55c33bbe5624d1'
                or sha256(groups_data) != '08c28b715674bdeae1df52c7ffddba662b7d8b2676507320c64c3aa583c3f0c7'
                or sha256(inventory) != '9bd49f00745d39b08dde6fa3ef8ce1b7020baa00b5e1c5842293625facf6ab65'):
            raise ValueError('Unverified collection resources')
        excluded = json.loads(re.search(rb'const TOTAL_COMPLETION_EXCLUDED_MAP_IDS = (\[[^;]+\]);', total_rules).group(1))
        merge_literal = re.search(rb'const MAP_MERGE_GROUPS = (\{[^;]+\});', group_rules).group(1)
        merge_groups = json.loads(re.sub(rb',\s*}', b'}', merge_literal))
        regions = _build_regions(_decode_points(data), read_map_groups(groups_data), merge_groups, set(excluded))
        if any(point.kind == 'MemoryFlowerData' and not point.item_id.startswith(('F_', 'FS_'))
               for region in regions.values() for point in region.points):
            raise ValueError('Unverified flower point')
        return regions
    except (OSError, ValueError, AttributeError, IndexError, KeyError, struct.error) as error:
        raise EditorError(RESOURCE_ERROR) from error


def _key_index(value):
    if not isinstance(value, dict):
        raise EditorError(SAVE_ERROR)
    index = {key.casefold(): key for key in value}
    if len(index) != len(value):
        raise EditorError(SAVE_ERROR)
    return index


def _name_list(value):
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise EditorError(SAVE_ERROR)
    return {item.casefold() for item in value}


def _plan(session, slot, data, points, catalog):
    try:
        system = data['PBZGameSystem']
        cycle = system['CycleCount']
        if type(cycle) is not int or cycle < 0:
            raise EditorError(SAVE_ERROR)
        domains = _name_list(system.get('CompleteAddItemMobDomainNames', []))
        actors = _key_index(data['LevelActorManager'])
        nodes = _key_index(data['EventPipeline']['ExecuteNodeGuid'])
        bells = _name_list(data['BellManager']['ActivateBellIDs']) | _name_list(data['BellManager']['ActivateCraneBellIDs'])
        inventories = data['Inventory']
        indexes = {cat: _key_index(inventories.get(CATEGORY_FIELDS[cat], {})) for cat in ITEM_CATEGORIES.values()}
    except (TypeError, KeyError, AttributeError) as error:
        raise EditorError(SAVE_ERROR) from error
    totals = {bucket: [0, 0] for bucket in ('bells', 'weapons', 'equipment', 'challenges', 'amber', 'blackstone', 'flowers')}
    fixes, unresolved, seen = [], [], set()
    for point in points:
        kind, ident = point.kind, point.item_id.casefold()
        category = ITEM_CATEGORIES.get(kind)
        if kind == 'BellDatas' or category and category != 'goods':
            if (kind, ident) in seen:
                continue
            seen.add((kind, ident))
        bucket = BUCKETS[kind]
        label = point.item_id
        fix = None
        if category:
            field = CATEGORY_FIELDS[category]
            key = indexes[category].get(ident)
            record = inventories[field].get(key) if key else None
            acquired = record.get('AcquiredCycle') if isinstance(record, dict) else None
            collected = type(acquired) is int and acquired == cycle
            item = catalog.get(point.item_id, category)
            if not collected and item and item.get('supported', True) and not item.get('experimental') and session.can_edit(slot, category):
                if key is None:
                    operation = {'action': 'add', 'category': category, 'id': item['id'], 'name': item['name']}
                    if 'base_capacity' in item:
                        operation['base_capacity'] = item['base_capacity']
                    fix = ('inventory', operation)
                elif isinstance(record, dict) and (acquired is None or type(acquired) is int and acquired <= cycle):
                    fix = ('set', (['Inventory', field, key, 'AcquiredCycle'], cycle))
        elif kind == 'BellDatas':
            collected = ident in bells
        else:
            executed = any(node.casefold() in nodes for node in point.nodes)
            actor, domain = point.actor.casefold(), point.domain.casefold()
            if bucket == 'challenges':
                collected = executed
                label = point.nodes[0] if point.nodes else kind
            else:
                collected = (executed or (domain != 'none' and domain in domains) or
                             (actor != 'none' and (actor in actors or actor.split('-', 1)[-1] in actors)))
                label = point.actor if actor != 'none' else point.domain if domain != 'none' else point.item_id
                if not collected:
                    if domain != 'none' and actor == 'none' and not point.nodes:
                        fix = ('domain', point.domain)
                    elif actor != 'none' and domain == 'none' and not point.nodes:
                        actor_name = actor.split('-', 1)[-1]
                        state = {'SwitchState': True} if actor_name.startswith('bp_chest_c_') else {'Destroy': True} if actor_name.startswith('bp_rubbish_c_') else None
                        if state:
                            fix = ('set', (['LevelActorManager', point.actor], state))
        totals[bucket][0] += int(collected)
        totals[bucket][1] += 1
        if not collected:
            detail = (bucket, point.map_id, label)
            if fix and not session.read_only:
                fixes.append((detail, fix))
            else:
                unresolved.append(detail)
    return totals, fixes, unresolved


def _points_in_scope(regions, scope):
    if scope is None:
        return tuple(point for region in regions.values() for point in region.points)
    if scope not in regions:
        raise EditorError('所选地图不在当前的收集数据中。')
    return regions[scope].points


def scan_collection(session, slot, catalog, *, regions=None):
    data = session._entry(slot)['json']
    if regions is None:
        regions = _load_regions(session)

    def describe(scope):
        totals, fixes, unresolved = _plan(session, slot, data, _points_in_scope(regions, scope), catalog)
        return {'totals': totals, 'fixable': [detail for detail, _ in fixes], 'unresolved': unresolved}

    reports = {scope: describe(scope) for scope in regions}
    reports[None] = describe(None)
    level = data['PBZGameSystem'].get('CurrentLevelName', '')
    level_id = level.casefold().removeprefix('pbz_').removesuffix('_wp') if isinstance(level, str) else ''
    current_region = next((key for key, region in regions.items() if level_id in region.map_ids), None)
    return {'scopes': reports, 'current_region': current_region, 'source_sha256': session.source_sha256}


def apply_collection(session, slot, catalog, scope, expected_source_sha256):
    if session.source_sha256 != expected_source_sha256:
        raise SaveChangedError('存档已被游戏或其他程序更新。请重新打开存档，再应用修改。')

    def candidate():
        points = _points_in_scope(_load_regions(session), scope)
        entry = session._entry(slot)
        _, fixes, unresolved = _plan(session, slot, entry['json'], points, catalog)
        if not fixes:
            return session.source, []
        plans = [fix for _, fix in fixes]
        inventory_ops = {(value['category'], value['id'].casefold()): value for kind, value in plans if kind == 'inventory'}
        raw = entry['raw']
        if inventory_ops:
            raw, _ = edit_inventory(raw, list(inventory_ops.values()))
        editor = LosslessJSON(raw)
        domains = [value for kind, value in plans if kind == 'domain']
        if domains:
            original = entry['json']['PBZGameSystem'].get('CompleteAddItemMobDomainNames', [])
            editor.set(['PBZGameSystem', 'CompleteAddItemMobDomainNames'], original + list(dict.fromkeys(domains)))
        updates = {}
        for kind, value in plans:
            if kind == 'set':
                path, field = value
                updates[tuple(path)] = field
        for path, field in updates.items():
            editor.set(path, field)
        modified = editor.bytes()
        _, remaining, unresolved_after = _plan(session, slot, json.loads(modified), points, catalog)
        if remaining or unresolved_after != unresolved:
            raise EditorError('地图收集校验未通过，已取消写入。')
        changes = [{'slot': slot} for _ in fixes]
        return session._encode_checked({slot: modified}), changes

    return session._apply_candidate(slot, candidate, running_message='游戏仍在运行。请完全退出游戏到桌面，再扫描并补齐。')
