"""Steam achievements dialog shared with the PBZ editor."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Qt
from PySide6.QtWidgets import (QDialog, QComboBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from pbz_editor.achievement_steam import Snapshot, SteamError, SteamSession, UnlockResult
from pbz_editor.paths import find_game, resolve_game
from pbz_editor.i18n import tr, translate_message


class SteamTask(QThread):
    def __init__(self, window, game_dir, action):
        super().__init__(window)
        self.game_dir = game_dir
        self.action = action
        self.result = None
        self.error = None

    def run(self):
        try:
            with SteamSession(self.game_dir) as session:
                self.result = self.action(session)
        except SteamError as exc:
            self.error = str(exc)
        except Exception as exc:
            self.error = f'操作失败。请重新打开程序再试。\n\n{type(exc).__name__}: {exc}'


class AchievementWindow(QDialog):
    def __init__(self, parent=None, game_dir=None):
        super().__init__(parent)
        self.game_dir = Path(game_dir) if game_dir else find_game()
        self.snapshot: Snapshot | None = None
        self.task: SteamTask | None = None
        self.setWindowTitle(tr('Steam 成就'))
        self.resize(920, 640)
        self.setMinimumSize(660, 460)

        panel = QVBoxLayout(self)
        panel.setContentsMargins(22, 20, 22, 18)
        panel.setSpacing(12)

        self.game_path = QLineEdit()
        self.game_path.setReadOnly(True)
        self.game_path.setAccessibleName(tr('游戏目录'))
        self.game_path.setPlaceholderText(tr('请选择 Steam 游戏安装目录'))
        if self.game_dir:
            self.game_path.setText(str(self.game_dir))
        self.browse = QPushButton(tr('选择目录'))
        self.browse.clicked.connect(self._choose_game)
        self.scan = QPushButton(tr('检查成就'))
        self.scan.clicked.connect(self._scan)
        location = QHBoxLayout()
        location.addWidget(self.game_path, 1)
        location.addWidget(self.browse)
        location.addWidget(self.scan)
        panel.addLayout(location)

        overview = QHBoxLayout()
        self.account = QLabel(tr('Steam 账号尚未读取'))
        self.account.setTextFormat(Qt.TextFormat.PlainText)
        self.account.setWordWrap(True)
        self.counts = QLabel()
        overview.addWidget(self.account, 1)
        overview.addWidget(self.counts)
        panel.addLayout(overview)

        scope = QHBoxLayout()
        self.filter = QComboBox()
        self.filter.setAccessibleName(tr('成就筛选'))
        self.filter.addItems([tr('未解锁'), tr('全部成就'), tr('已解锁')])
        self.filter.currentIndexChanged.connect(self._filter_rows)
        self.select = QPushButton(tr('选中全部缺项'))
        self.select.clicked.connect(lambda: self._select_missing(True))
        self.clear = QPushButton(tr('取消全选'))
        self.clear.clicked.connect(lambda: self._select_missing(False))
        scope.addWidget(self.filter)
        scope.addStretch()
        scope.addWidget(self.select)
        scope.addWidget(self.clear)
        panel.addLayout(scope)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr('选中'), tr('成就'), tr('解锁条件'), tr('状态')])
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        for column in (0, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(1, 185)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._update_actions)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        panel.addWidget(self.table, 1)

        footer = QHBoxLayout()
        self.status = QLabel(tr('打开并登录 Steam，然后点击检查成就。'))
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self.unlock = QPushButton(tr('一键解锁'))
        self.unlock.setObjectName('primary')
        self.unlock.setAutoDefault(False)
        self.unlock.setMinimumWidth(140)
        self.unlock.clicked.connect(self._unlock)
        footer.addWidget(self.unlock)
        panel.addLayout(footer)
        self._update_actions()
        if parent is not None and self.game_dir:
            self._scan()

    def _choose_game(self):
        selected = QFileDialog.getExistingDirectory(self, tr('选择《影之刃零》安装目录'), str(self.game_dir or ''))
        if not selected:
            return
        game = resolve_game(Path(selected))
        if game is None:
            self._message(tr('目录无效'), tr('请选择 Steam 的《影之刃零》安装目录。'))
            return
        if game != self.game_dir:
            self.game_dir = game
            self.game_path.setText(str(game))
            self._reset_results(tr('点击检查成就。'))

    def _reset_results(self, message):
        self.snapshot = None
        self.table.setRowCount(0)
        self.account.setText(tr('Steam 账号尚未读取'))
        self.counts.clear()
        self.status.setText(message)
        self._update_actions()

    def _scan(self):
        self.filter.setCurrentIndex(0)
        self._reset_results(tr('正在读取 Steam 成就…'))
        self._start_task(lambda session: session.snapshot())

    def _fill(self, snapshot, *, check_missing):
        self.snapshot = snapshot
        account = f'{snapshot.account_name}（{snapshot.account_id}）' if snapshot.account_name else str(snapshot.account_id)
        self.account.setText(tr('Steam 账号 {0}', account))
        unlocked = sum(row.unlocked for row in snapshot.achievements)
        total = len(snapshot.achievements)
        self.counts.setText(tr('已解锁 {0}/{1}    还差 {2} 项', unlocked, total, total - unlocked))
        self.table.blockSignals(True)
        rows = sorted(snapshot.achievements, key=lambda row: row.unlocked)
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            selection = QTableWidgetItem()
            selection.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            if not row.unlocked:
                selection.setFlags(selection.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                selection.setCheckState(Qt.CheckState.Checked if check_missing else Qt.CheckState.Unchecked)
                selection.setData(Qt.ItemDataRole.UserRole, row.api_name)
            self.table.setItem(index, 0, selection)
            for column, text in enumerate((row.title, row.description, tr('已解锁') if row.unlocked else tr('未解锁')), 1):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.table.setItem(index, column, item)
        self.table.blockSignals(False)
        self._filter_rows()
        self._update_actions()

    def _filter_rows(self):
        mode = self.filter.currentIndex()
        for row in range(self.table.rowCount()):
            missing = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) is not None
            self.table.setRowHidden(row, (mode == 0 and not missing) or (mode == 2 and missing))
        self._update_actions()

    def _select_missing(self, checked):
        self.table.blockSignals(True)
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item.data(Qt.ItemDataRole.UserRole) is not None:
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self.table.blockSignals(False)
        self._update_actions()

    def _selected_ids(self):
        return tuple(item.data(Qt.ItemDataRole.UserRole) for row in range(self.table.rowCount())
                     if (item := self.table.item(row, 0)).checkState() == Qt.CheckState.Checked)

    def _update_actions(self):
        idle = self.task is None
        missing = self.snapshot is not None and any(not row.unlocked for row in self.snapshot.achievements)
        selected = len(self._selected_ids()) if missing else 0
        self.scan.setEnabled(idle and self.game_dir is not None)
        self.browse.setEnabled(idle)
        self.filter.setEnabled(idle and self.snapshot is not None)
        self.table.setEnabled(idle and self.snapshot is not None)
        show_missing = self.filter.currentIndex() != 2
        self.select.setEnabled(idle and show_missing and missing)
        self.clear.setEnabled(idle and show_missing and bool(selected))
        self.unlock.setEnabled(idle and show_missing and bool(selected) and self.snapshot.online)
        self.unlock.setText(tr('解锁所选 {0} 项', selected) if selected and show_missing else tr('一键解锁'))

    def _unlock(self):
        ids = self._selected_ids()
        account_id = self.snapshot.account_id
        answer = self._message(tr('确认解锁 Steam 成就'),
                               tr('将为 Steam 账号 {0}（{1}）解锁 {2} 项成就。Steam 会记录解锁时间。',
                                  self.snapshot.account_name, account_id, len(ids)), confirm=True)
        if answer == QMessageBox.StandardButton.Yes:
            self.status.setText(tr('正在提交，等待 Steam 确认…'))
            self._start_task(lambda session: session.unlock(account_id, ids))

    def _message(self, title, message, *, confirm=False):
        dialog = QMessageBox(self)
        dialog.setWindowTitle(title)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(message)
        if confirm:
            dialog.setIcon(QMessageBox.Icon.Question)
            dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
            dialog.button(QMessageBox.StandardButton.Yes).setText(tr('确认解锁'))
            dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
        else:
            dialog.setIcon(QMessageBox.Icon.Warning)
        return dialog.exec()

    def _start_task(self, action):
        self.task = SteamTask(self, self.game_dir, action)
        self.task.finished.connect(self._task_finished)
        self._update_actions()
        self.task.start()

    def _task_finished(self):
        task = self.task
        self.task = None
        task.deleteLater()
        if task.error:
            self._reset_results(tr('操作需要重新检查。'))
            self._message(tr('Steam 操作未完成'), translate_message(task.error))
        elif isinstance(task.result, UnlockResult):
            result = task.result
            self._fill(result.snapshot, check_missing=False)
            self.status.setText(tr('Steam 确认解锁 {0} 项，原已解锁 {1} 项，未完成 {2} 项。',
                                   len(result.confirmed), len(result.already_unlocked), len(result.failed)))
            if all(row.unlocked for row in result.snapshot.achievements):
                self.filter.setCurrentIndex(1)
            if result.failed:
                names = {row.api_name: row.title for row in result.snapshot.achievements}
                self._message(tr('这些成就未确认解锁'), '\n'.join(names.get(key, key) for key in result.failed))
        else:
            snapshot = task.result
            self._fill(snapshot, check_missing=True)
            if not snapshot.online:
                self.status.setText(tr('Steam 当前离线。恢复在线后重新检查即可解锁。'))
            elif all(row.unlocked for row in snapshot.achievements):
                self.status.setText(tr('全部成就已解锁。'))
                self.filter.setCurrentIndex(1)
            else:
                self.status.setText(tr('缺项已勾选，可以取消勾选暂时不想解锁的成就。'))
        self._update_actions()

    def reject(self):
        # Escape and the window close button both go through QDialog.reject.
        if self.task is None:
            super().reject()
