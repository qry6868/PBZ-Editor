"""Preview other files and backups without changing the editor session."""
from pathlib import Path
from PySide6.QtCore import Qt

from .collection import differences, totals
from .core import EditorError, MAX_FILE_BYTES, SaveSession
from .dashboard import map_names
from .map_collection import _load_regions, scan_collection
from .widgets import (QComboBox, QDialog, QHBoxLayout, QPlainTextEdit, QVBoxLayout,
                      QCheckBox, button, label, tr)


def read_comparison(session, path):
    path = Path(path)
    if path.stat().st_size > MAX_FILE_BYTES:
        raise EditorError('这不是支持的 PBZS 存档文件。')
    other = SaveSession(path, session.game_dir, session.container, path.read_bytes(), session.local_dir)
    if not other.slots:
        raise EditorError('此存档没有可读取的进度。')
    return other, False


def comparison_data(session, path, backup, catalog):
    other, newer = session.read_backup(path) if backup else read_comparison(session, path)
    reports = {}
    if catalog:
        try:
            regions = _load_regions(session)
            for snapshot in (session, other):
                for info in snapshot.slots:
                    slot = info['name']
                    try:
                        reports[snapshot, slot] = scan_collection(snapshot, slot, catalog, regions=regions)
                    except EditorError:
                        pass
        except (ValueError, OSError, AttributeError, KeyError):
            pass  # A map update should not prevent a verified inventory comparison.
    return other, newer, reports


def describe(item):
    if not item:
        return '—'
    category = item['category']
    if category == 'goods':
        return str(item['quantity'])
    if category == 'appearance':
        return tr('当前穿着') if item.get('wearing') else tr('衣柜记录')
    value = f"+{item['level']}"
    if item['record'].get('AlreadySnapSoul'):
        value += ' ' + tr('已铸魂')
    if category == 'medicine':
        value += ' ' + tr('{0} 次', item['quantity'])
        value += ''.join(' ' + (tr('上栏') if k == 'top' else tr('下栏')) for k in item['equipped_slots'])
    return value


def compare_dialog(window, data, backup):
    current = window.session
    other, newer, reports = data
    names = map_names(window.catalog) if window.catalog else {}
    dialog = QDialog(window)
    dialog.setWindowTitle(tr('恢复预览') if backup else tr('对比存档'))
    dialog.resize(850, 560)
    layout = QVBoxLayout(dialog)
    layout.addWidget(label(tr('当前文件  {0}    对比文件  {1}', current.save_path.name, other.save_path.name), 'muted', True))
    selectors = QHBoxLayout()
    layout.addLayout(selectors)
    def selector(session, selected):
        combo = QComboBox()
        for info in session.slots:
            level = info['level'].removeprefix('PBZ_').removesuffix('_WP')
            place = names.get(level.casefold(), level)
            minutes = int(info['playtime']) // 60
            combo.addItem(tr('{0}  {1}  {2} 时 {3} 分', info['name'], place, minutes // 60, minutes % 60),
                          info['name'])
            combo.setItemData(combo.count() - 1, info['date'], Qt.ItemDataRole.ToolTipRole)
        if combo.findData(selected) < 0:
            selected = session.current_slot
        combo.setCurrentIndex(combo.findData(selected))
        selectors.addWidget(combo, 1)
        return combo
    first, second = selector(current, window.slot_name()), selector(other, window.slot_name())
    summary = label('', 'muted', True)
    layout.addWidget(summary)
    text = QPlainTextEdit()
    text.setReadOnly(True)
    layout.addWidget(text, 1)
    def refresh():
        a, b = first.currentData(), second.currentData()
        rows = list(differences(current.inventory(a), other.inventory(b)))
        summary.setText(tr('按已保存的数据对比，共 {0} 项背包或衣柜差异。', len(rows)))
        before, after = reports.get((current, a)), reports.get((other, b))
        lines = []
        if before and after:
            for key in before['scopes']:
                if key in after['scopes']:
                    left, right = (totals(report['scopes'][key]) for report in (before, after))
                    if key is None or left != right:
                        name = names.get(key, key) if key else tr('全部地图')
                        lines.append(f'{name}    {left[0]}/{left[1]} → {right[0]}/{right[1]}')
        else:
            lines.append(tr('地图数据不可用，仅对比背包和衣柜。'))
        lines.append('')
        for key, old, new in rows:
            name = window.item_lookup.get(key, {}).get('name', (old or new)['id'])
            lines.append(f'{name}    {describe(old)} → {describe(new)}')
        text.setPlainText('\n'.join(lines))
    first.currentIndexChanged.connect(refresh)
    second.currentIndexChanged.connect(refresh)
    refresh()
    actions = QHBoxLayout()
    actions.addStretch()
    actions.addWidget(button(tr('取消') if backup else tr('关闭'), dialog.reject))
    if backup:
        layout.addWidget(label(tr('恢复会替换整个文件的所有进度槽和衣柜。当前文件会先自动备份。'), '', True))
        restore = button(tr('恢复整个备份'), dialog.accept, True)
        restore.setAutoDefault(False)
        if newer:
            check = QCheckBox(tr('我已核对差异，允许以此备份替换之后的新进度'))
            layout.addWidget(check)
            restore.setEnabled(False)
            check.toggled.connect(restore.setEnabled)
        actions.addWidget(restore)
    layout.addLayout(actions)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return accepted
