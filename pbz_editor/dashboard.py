"""Collection overview and reversible batch previews."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QPlainTextEdit, QProgressBar, QVBoxLayout, QWidget, QSizePolicy,
)
from .collection import CATEGORIES, equipment, fill_operations, missing, percent, soul_materials, totals, upgrades
from .draft import item_key
from .widgets import CATEGORIES as NAMES, button, label, tr, language


def map_names(catalog):
    names = {region['id'].casefold(): (region.get('name_en') or region['name']) if language() == 'en-US'
             else region['name'] for region in catalog.metadata.get('region_definitions', [])}
    names['houjie'] = tr('后街')
    return names


def map_lines(report, catalog):
    names = map_names(catalog)
    order = {ident: index for index, ident in enumerate(names)}
    scopes = report['scopes']
    for region in sorted((k for k in scopes if k is not None), key=lambda k: (order.get(k, len(order)), k)):
        done, total = totals(scopes[region])
        yield region, names.get(region, region), done, total


def progress_bar():
    bar = QProgressBar()
    bar.setTextVisible(False)
    bar.setStyleSheet('QProgressBar { min-height: 7px; max-height: 7px; border-radius: 3px; }'
                     'QProgressBar::chunk { border-radius: 3px; background: #0f6cbd; }')
    return bar


def stretch_grid(panel):
    # A bare nested layout inherits its buttons' maximum height from Qt.
    # A growing container lets the rows share the full available panel height.
    area = QWidget()
    area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    grid = QGridLayout(area)
    grid.setContentsMargins(0, 4, 0, 4)
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(2)
    grid.setColumnStretch(1, 1)
    panel.addWidget(area, 1)
    return grid


class Dashboard(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 14, 22, 16)
        layout.setSpacing(12)
        title = QHBoxLayout()
        title.addWidget(label(tr('收集总览'), 'section'))
        self.summary = label('', 'muted')
        title.addWidget(self.summary)
        title.addStretch()
        self.preview = button(tr('查看待保存修改'), self.preview_changes)
        title.addWidget(self.preview)
        layout.addLayout(title)
        columns = QHBoxLayout()
        columns.setSpacing(16)
        layout.addLayout(columns, 1)
        def panel():
            frame = QFrame()
            frame.setObjectName('overviewPanel')
            frame.setStyleSheet('QFrame#overviewPanel { background: white; border: 1px solid #e5e5e5; border-radius: 8px; }')
            columns.addWidget(frame, 1)
            box = QVBoxLayout(frame)
            box.setContentsMargins(18, 14, 18, 14)
            box.setSpacing(10)
            return box
        left, right = panel(), panel()
        left.addWidget(label(tr('装备与衣柜'), 'itemName'), 0, Qt.AlignmentFlag.AlignTop)
        grid = stretch_grid(left)
        self.rows = {}
        for n, category in enumerate(CATEGORIES):
            grid.setRowStretch(n, 1)
            count = label('', 'muted')
            action = button(tr('查看缺项'), lambda _=False, key=category: self.batch([key]))
            bar = progress_bar()
            for col, widget in enumerate((label(tr(NAMES[category])), bar, count, action)):
                grid.addWidget(widget, n, col)
            self.rows[category] = count, bar, action
        left.addWidget(label(tr('按可收集的物品记录统计，排除内部条目。衣柜在所有进度间共享。'), 'muted', True))
        self.fill = button(tr('补齐全部缺项'), lambda: self.batch(CATEGORIES))
        self.upgrade = button(tr('批量满强化'), lambda: self.batch((), True))
        actions = QHBoxLayout()
        actions.addWidget(self.fill)
        actions.addWidget(self.upgrade)
        left.addLayout(actions)
        self.map_heading = label(tr('地图收集'), 'itemName')
        right.addWidget(self.map_heading, 0, Qt.AlignmentFlag.AlignTop)
        self.maps = stretch_grid(right)
        self.map_rows = []
        self.map_note = label('', 'muted', True)
        right.addWidget(self.map_note)
        right.addWidget(button(tr('查看地图缺项'), window.scan_map_collection))
        tools = QHBoxLayout()
        tools.addWidget(button(tr('检查铸魂材料'), self.souls))
        tools.addWidget(button(tr('对比存档'), window.compare_save))
        self.steam = button(tr('检查 Steam 成就'), window.show_achievements)
        tools.addWidget(self.steam)
        layout.addLayout(tools)

    def refresh(self):
        draft = self.window.draft
        if not draft:
            return
        owned = total = 0
        for category, (count, bar, action) in self.rows.items():
            size = len(equipment(draft, category))
            num = size - len(missing(draft, category))
            count.setText(f'{num} / {size}' if size else '—')
            bar.setRange(0, max(1, size))
            bar.setValue(num)
            action.setEnabled(size > num)
            action.setText(tr('查看缺项') if size > num else tr('已齐全') if size else tr('暂无数据'))
            owned += num
            total += size
        self.preview.setVisible(bool(draft.changed_keys))
        self.summary.setText(tr('背包预览  {0} / {1}', owned, total))
        self.fill.setEnabled(any(fill_operations(draft, CATEGORIES)))
        self.upgrade.setEnabled(any(upgrades(draft)))
        snapshot = self.window.achievement_counts
        if snapshot:
            self.steam.setText(tr('Steam 成就  {0} / {1}', *snapshot))

    def show_maps(self, report=None, note=''):
        for row in self.map_rows:
            for widget in row:
                self.maps.removeWidget(widget)
                widget.deleteLater()
        for n in range(len(self.map_rows)):
            self.maps.setRowStretch(n, 0)
        self.map_rows.clear()
        self.map_heading.setText(tr('地图收集'))
        self.map_note.setText(note)
        if not report:
            return
        done, total = totals(report['scopes'][None])
        self.map_heading.setText(tr('地图收集  {0} / {1}    {2}', done, total, percent(done, total)))
        for n, (region, name, count, size) in enumerate(map_lines(report, self.window.catalog)):
            self.maps.setRowStretch(n, 1)
            link = button(name, lambda _=False, key=region: self.window.scan_map_collection(region=key))
            link.setStyleSheet('QPushButton { text-align: left; padding: 1px; border: 0; }'
                               'QPushButton:hover { color: #0f6cbd; background: #edf6ff; }')
            bar = progress_bar()
            bar.setRange(0, max(1, size))
            bar.setValue(count)
            row = (link, bar, label(f'{count} / {size}', 'muted'), label(percent(count, size), 'count'))
            for col, widget in enumerate(row):
                self.maps.addWidget(widget, n, col)
            self.map_rows.append(row)
        self.map_note.setText(tr('按已保存的领取记录统计。点击下方查看各区缺项。'))

    def preview_changes(self):
        from .comparison import describe
        draft = self.window.draft
        lines = []
        for key in sorted(draft.changed_keys):
            left, right = draft.original.get(key), draft.items.get(key)
            name = draft.definitions.get(key, {}).get('name', (left or right)['id'])
            lines.append(f'{name}    {describe(left)} → {describe(right)}')
        dialog = QDialog(self.window)
        dialog.setWindowTitle(tr('查看待保存修改'))
        dialog.resize(540, 430)
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setPlainText('\n'.join(lines))
        text.setReadOnly(True)
        layout.addWidget(text)
        layout.addWidget(button(tr('关闭'), dialog.accept), alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()
        dialog.deleteLater()

    def batch(self, categories, upgrade=False):
        editor = self.window
        draft = editor.draft
        ops = list(upgrades(draft) if upgrade else fill_operations(draft, categories))
        choices = {item_key(op): op for op in ops}
        items = ops if upgrade else [item for cat in categories for item in missing(draft, cat)]
        dialog = QDialog(editor)
        dialog.setWindowTitle(tr('批量满强化') if upgrade else tr('补齐缺项'))
        dialog.resize(590, 500)
        box = QVBoxLayout(dialog)
        box.addWidget(label(tr('只提升已拥有武器的强化等级，保留铸魂和更高等级。') if upgrade else
                            tr('只添加缺少的装备。已拥有的物品和药品快捷栏保持不变。'), '', True))
        listing = QListWidget()
        listing.setObjectName('batchItems')
        for item in items:
            key = item_key(item)
            text = f"{tr(NAMES[key[0]])}    {item['name']}"
            if upgrade:
                text += f"    +{draft.items[key]['level']} → +{item['level']}"
            entry = QListWidgetItem(text)
            if key in choices:
                entry.setData(Qt.ItemDataRole.UserRole, key)
                entry.setCheckState(Qt.CheckState.Checked)
            else:
                entry.setText(text + '    ' + tr('只读'))
                entry.setFlags(Qt.ItemFlag.NoItemFlags)
            listing.addItem(entry)
        box.addWidget(listing, 1)
        box.addWidget(label(tr('添加到预览后可整批撤销。点击主窗口的保存存档才会写入。'), 'muted', True))
        row = QHBoxLayout()
        def selected():
            return [choices[tuple(entry.data(Qt.ItemDataRole.UserRole))] for n in range(listing.count())
                    if (entry := listing.item(n)).checkState() == Qt.CheckState.Checked]
        def mark(state):
            listing.blockSignals(True)
            for n in range(listing.count()):
                entry = listing.item(n)
                if entry.data(Qt.ItemDataRole.UserRole):
                    entry.setCheckState(state)
            listing.blockSignals(False)
            update()
        row.addWidget(button(tr('全选'), lambda: mark(Qt.CheckState.Checked)))
        row.addWidget(button(tr('清空选择'), lambda: mark(Qt.CheckState.Unchecked)))
        row.addStretch()
        row.addWidget(button(tr('取消'), dialog.reject))
        confirm = button('', dialog.accept, True)
        confirm.setObjectName('primary')
        def update():
            count = len(selected())
            confirm.setText(tr('加入预览  {0} 项', count))
            confirm.setEnabled(count > 0)
        listing.itemChanged.connect(update)
        update()
        row.addWidget(confirm)
        box.addLayout(row)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            editor.stage_batch(selected())
        dialog.deleteLater()

    def souls(self):
        editor = self.window
        rows, tempered, unknown = soul_materials(editor.draft)
        dialog = QDialog(editor)
        dialog.setWindowTitle(tr('铸魂材料'))
        dialog.resize(610, 460)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label(tr('已铸魂 {0} 件    尚缺材料 {1} 个    待核实 {2} 件',
                                 len(tempered), sum(row[3] for row in rows), len(unknown)), 'itemName', True))
        lines = []
        for material, names, amount, lack in rows:
            state = tr('还缺 {0}', lack) if lack else tr('已备齐')
            lines.append(tr('{0}    持有 {1}    {2}    用于 {3}', material['name'], amount, state, ' / '.join(names)))
        if tempered:
            lines += ['', tr('已铸魂，不再计入材料需求'), ' / '.join(tempered)]
        if unknown:
            lines += ['', tr('未确认材料，未计入缺口'), ' / '.join(unknown)]
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText('\n'.join(lines))
        layout.addWidget(text)
        layout.addWidget(label(tr('仅检查当前背包中的武器，按现有成品材料计算，不会自动消耗或合成。'), 'muted', True))
        layout.addWidget(button(tr('关闭'), dialog.accept), alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()
        dialog.deleteLater()
