"""Standalone Windows interface for PBZ Steam achievements."""

from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtCore import QThread, Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from pbz_editor.achievement_steam import Snapshot, SteamError, SteamSession, UnlockResult
from pbz_editor.paths import find_game, resolve_game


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


class AchievementWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.game_dir = find_game()
        self.snapshot: Snapshot | None = None
        self.task: SteamTask | None = None
        self.setWindowTitle('影之刃零 Steam 成就工具')
        self.resize(840, 610)
        self.setMinimumSize(660, 460)

        panel = QVBoxLayout(self)
        panel.setContentsMargins(22, 20, 22, 18)
        panel.setSpacing(12)

        self.game_path = QLineEdit()
        self.game_path.setReadOnly(True)
        self.game_path.setAccessibleName('游戏目录')
        self.game_path.setPlaceholderText('请选择 Steam 游戏安装目录')
        if self.game_dir:
            self.game_path.setText(str(self.game_dir))
        self.browse = QPushButton('选择目录')
        self.browse.clicked.connect(self._choose_game)
        self.scan = QPushButton('检查成就')
        self.scan.clicked.connect(self._scan)
        location = QHBoxLayout()
        location.addWidget(self.game_path, 1)
        location.addWidget(self.browse)
        location.addWidget(self.scan)
        panel.addLayout(location)

        overview = QHBoxLayout()
        self.account = QLabel('Steam 账号尚未读取')
        self.account.setTextFormat(Qt.TextFormat.PlainText)
        self.account.setWordWrap(True)
        self.counts = QLabel()
        overview.addWidget(self.account, 1)
        overview.addWidget(self.counts)
        panel.addLayout(overview)

        scope = QHBoxLayout()
        self.filter = QComboBox()
        self.filter.setAccessibleName('成就筛选')
        self.filter.addItems(['未解锁', '全部成就', '已解锁'])
        self.filter.currentIndexChanged.connect(self._filter_rows)
        self.select = QPushButton('选中全部缺项')
        self.select.clicked.connect(lambda: self._select_missing(True))
        self.clear = QPushButton('取消全选')
        self.clear.clicked.connect(lambda: self._select_missing(False))
        scope.addWidget(self.filter)
        scope.addStretch()
        scope.addWidget(self.select)
        scope.addWidget(self.clear)
        panel.addLayout(scope)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['选中', '成就', '解锁条件', '状态'])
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
        self.status = QLabel('打开并登录 Steam，然后点击检查成就。')
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self.unlock = QPushButton('一键解锁')
        self.unlock.setMinimumWidth(140)
        self.unlock.clicked.connect(self._unlock)
        footer.addWidget(self.unlock)
        panel.addLayout(footer)
        self._update_actions()

    def _choose_game(self):
        selected = QFileDialog.getExistingDirectory(self, '选择《影之刃零》安装目录', str(self.game_dir or ''))
        if not selected:
            return
        game = resolve_game(Path(selected))
        if game is None:
            self._message('目录无效', '请选择 Steam 的《影之刃零》安装目录。')
            return
        if game != self.game_dir:
            self.game_dir = game
            self.game_path.setText(str(game))
            self._reset_results('点击检查成就。')

    def _reset_results(self, message):
        self.snapshot = None
        self.table.setRowCount(0)
        self.account.setText('Steam 账号尚未读取')
        self.counts.clear()
        self.status.setText(message)
        self._update_actions()

    def _scan(self):
        self._reset_results('正在读取 Steam 成就…')
        self._start_task(SteamSession.snapshot)

    def _fill(self, snapshot, *, check_missing):
        self.snapshot = snapshot
        account = f'{snapshot.account_name}（{snapshot.account_id}）' if snapshot.account_name else str(snapshot.account_id)
        self.account.setText(f'Steam 账号 {account}')
        unlocked = sum(row.unlocked for row in snapshot.achievements)
        total = len(snapshot.achievements)
        self.counts.setText(f'已解锁 {unlocked}/{total}    还差 {total - unlocked} 项')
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
            for column, text in enumerate((row.title, row.description, '已解锁' if row.unlocked else '未解锁'), 1):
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
        self.select.setEnabled(idle and missing)
        self.clear.setEnabled(idle and bool(selected))
        self.unlock.setEnabled(idle and bool(selected) and self.snapshot.online)
        self.unlock.setText(f'解锁所选 {selected} 项' if selected else '一键解锁')

    def _unlock(self):
        ids = self._selected_ids()
        account_id = self.snapshot.account_id
        answer = self._message('确认解锁 Steam 成就',
                               f'将为 Steam 账号 {self.snapshot.account_name}（{account_id}）解锁 {len(ids)} 项成就。'
                               '\n\nSteam 会记录解锁时间。确认后提交本次所选成就。', confirm=True)
        if answer == QMessageBox.StandardButton.Yes:
            self.status.setText('正在提交，等待 Steam 确认…')
            self._start_task(lambda session: session.unlock(account_id, ids))

    def _message(self, title, message, *, confirm=False):
        dialog = QMessageBox(self)
        dialog.setWindowTitle(title)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(message)
        if confirm:
            dialog.setIcon(QMessageBox.Icon.Question)
            dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
            dialog.button(QMessageBox.StandardButton.Yes).setText('确认解锁')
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
            self._reset_results('操作需要重新检查。')
            self._message('Steam 操作未完成', task.error)
        elif isinstance(task.result, UnlockResult):
            result = task.result
            self._fill(result.snapshot, check_missing=False)
            self.status.setText(f'Steam 确认解锁 {len(result.confirmed)} 项，原已解锁 {len(result.already_unlocked)} 项，'
                                f'未完成 {len(result.failed)} 项。')
            if all(row.unlocked for row in result.snapshot.achievements):
                self.filter.setCurrentIndex(1)
            if result.failed:
                names = {row.api_name: row.title for row in result.snapshot.achievements}
                self._message('这些成就未确认解锁', '\n'.join(names.get(key, key) for key in result.failed))
        else:
            snapshot = task.result
            self._fill(snapshot, check_missing=True)
            if not snapshot.online:
                self.status.setText('Steam 当前离线。恢复在线后重新检查即可解锁。')
            elif all(row.unlocked for row in snapshot.achievements):
                self.status.setText('全部成就已解锁。')
                self.filter.setCurrentIndex(1)
            else:
                self.status.setText('缺项已勾选，可以取消勾选暂时不想解锁的成就。')
        self._update_actions()

    def closeEvent(self, event):
        if self.task is not None:
            event.ignore()
        else:
            super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    window = AchievementWindow()
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
