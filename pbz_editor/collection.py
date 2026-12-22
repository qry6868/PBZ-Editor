"""Read-only planning for collection, weapon upgrades and save comparisons."""
from collections import defaultdict

from .draft import item_key, signature

CATEGORIES = ('weapon', 'phantom', 'accessory', 'medicine', 'appearance')
WEAPONS = ('weapon', 'phantom')


def eligible(item):
    return (item['category'] in CATEGORIES and item.get('supported', True)
            and not item.get('experimental'))


def equipment(draft, category):
    return [item for item in draft.definitions.values()
            if item['category'] == category and eligible(item)]


def missing(draft, category):
    return [item for item in equipment(draft, category) if item_key(item) not in draft.items]


def fill_operations(draft, categories):
    for category in categories:
        if not draft.session.can_edit(draft.slot, category):
            continue
        for item in missing(draft, category):
            yield dict(item, action='add', level=0, quantity=0 if category == 'medicine' else 1)


def upgrade_limit(item, record):
    # InventoryDraft uses displayed increments (native rank 1 is +0).
    # NG+ only raises the limit for weapons actually reacquired.
    count = record.get('ReincarnationCount', 0)
    if type(count) is not int or count < 0:
        return None
    steps = item.get('upgrade_steps')
    if steps in (9, 59):
        return min(steps, 29 + 5 * min(count, 6))
    return item.get('max_level')


def upgrades(draft):
    for category in WEAPONS:
        if not draft.session.can_edit(draft.slot, category):
            continue
        for item in equipment(draft, category):
            owned = draft.items.get(item_key(item))
            if not owned:
                continue
            cap = upgrade_limit(item, owned['record'])
            if cap is not None and cap > owned['level']:
                yield dict(item, id=owned['id'], action='set', quantity=1, level=cap, max_level=cap)


def soul_materials(draft):
    """Group untempered weapons by material, spending each held unit once."""
    required = defaultdict(list)
    tempered, unknown = [], []
    for key, item in draft.items.items():
        if key[0] not in WEAPONS:
            continue
        info = draft.definitions.get(key, {})
        name = info.get('name', item['id'])
        soul = item['record'].get('AlreadySnapSoul', 0)
        material = info.get('soul_material')
        if type(soul) not in (int, bool) or soul < 0:
            unknown.append(name)
        elif soul:
            tempered.append(name)
        elif material and ('goods', material.casefold()) in draft.definitions:
            required[material.casefold()].append(name)
        else:
            unknown.append(name)
    rows = []
    for material, names in required.items():
        key = ('goods', material)
        definition = draft.definitions[key]
        stored = draft.items.get(key, {})
        amount = stored.get('quantity', 0)
        rows.append((definition, names, amount, max(0, len(names) - amount)))
    return sorted(rows, key=lambda r: (-r[3], r[0]['name'])), tempered, unknown


def differences(before, after):
    old, new = ({item_key(item): item for item in items} for items in (before, after))
    for key in sorted(old.keys() | new.keys()):
        left, right = old.get(key), new.get(key)
        if (signature(left) != signature(right)
                or (left and right and left['record'].get('AlreadySnapSoul', 0)
                    != right['record'].get('AlreadySnapSoul', 0))):
            yield key, left, right


def totals(scope):
    return tuple(sum(pair[i] for pair in scope['totals'].values()) for i in (0, 1))


def percent(current, total):
    if not total:
        return '—'
    if current == total:
        return '100%'
    return f'{current * 1000 // total / 10:g}%'
