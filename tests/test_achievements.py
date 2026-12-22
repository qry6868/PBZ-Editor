"""Exercise Steam submission and the achievements dialog without changing an account."""

import ctypes as C
import os
from pathlib import Path
import struct
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from pbz_editor import achievement_app
from pbz_editor.achievement_steam import (APP_ID, Achievement, Snapshot, SteamError,
                                          SteamSession, StoreUnconfirmed, _Callback)


class FakeSteam(SteamSession):
    def __init__(self, _game_dir=None):
        self.user = self.stats = self.pipe = 1
        self.account = 123456789
        self.online = True
        self.states = {'ACH_A': False, 'ACH_B': False, 'ACH_C': True}
        self.staged = []
        self.rejected = set()
        self.store_calls = 0
        self.store_started = False
        self.responses = [1]
        self._get_id = lambda _: self.account
        self._logged_on = lambda _: self.online

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def snapshot(self):
        return Snapshot(self.account, 'Test account', self.online, tuple(
            Achievement(name, name, 'Test condition', unlocked) for name, unlocked in self.states.items()
        ))

    def _bind(self, name, *_):
        return {'SteamAPI_ISteamUserStats_SetAchievement': self._stage,
                'SteamAPI_ISteamUserStats_StoreStats': self._store}[name]

    def _stage(self, _, name):
        name = name.decode('utf-8')
        if name in self.rejected:
            return False
        self.staged.append(name)
        return True

    def _store(self, _):
        self.store_calls += 1
        self.store_started = True
        for name in self.staged:
            self.states[name] = True
        return True

    def _store_responses(self):
        return self.responses if self.store_started else []


def test_only_selected_missing_achievements_are_submitted_once():
    steam = FakeSteam()
    result = steam.unlock(steam.account, ('ACH_A', 'ACH_C'))
    assert steam.staged == ['ACH_A']
    assert steam.store_calls == 1
    assert result.confirmed == ('ACH_A',)
    assert result.already_unlocked == ('ACH_C',)
    assert result.failed == ()
    assert not steam.states['ACH_B']
    repeated = steam.unlock(steam.account, ('ACH_A',))
    assert repeated.already_unlocked == ('ACH_A',)
    assert steam.store_calls == 1


@pytest.mark.parametrize('account, online, ids', [
    (987654321, True, ('ACH_A',)), (123456789, False, ('ACH_A',)),
    (123456789, True, ('INVALID',)), (123456789, True, ('ACH_A', 'ACH_A')),
])
def test_unsafe_or_stale_selections_do_not_stage(account, online, ids):
    steam = FakeSteam()
    steam.online = online
    with pytest.raises(SteamError):
        steam.unlock(account, ids)
    assert steam.staged == []
    assert steam.store_calls == 0


def test_reports_partial_rejection():
    steam = FakeSteam()
    steam.rejected.add('ACH_A')
    result = steam.unlock(steam.account, ('ACH_A', 'ACH_B'))
    assert result.confirmed == ('ACH_B',)
    assert result.failed == ('ACH_A',)
    assert steam.store_calls == 1


@pytest.mark.parametrize('responses', [[], [8]])
def test_cache_change_without_success_callback_is_unconfirmed(responses):
    steam = FakeSteam()
    steam.responses = responses
    with pytest.raises(StoreUnconfirmed):
        steam.unlock(steam.account, ('ACH_A',), timeout=0)
    assert steam.states['ACH_A']
    assert steam.store_calls == 1


def test_store_callback_ignores_other_games_and_truncated_payloads():
    steam = SteamSession(Path('.'))
    steam.pipe = 1
    steam._frame = lambda _: None
    buffers = [C.create_string_buffer(payload) for payload in (
        struct.pack('<Qi', APP_ID + 1, 8), b'bad', struct.pack('<Qi', APP_ID, 1),
    )]
    callbacks = iter(buffers)
    freed = []

    def read(_, destination):
        payload = next(callbacks, None)
        if payload is None:
            return False
        callback = C.cast(destination, C.POINTER(_Callback)).contents
        callback.kind = 1102
        callback.data = C.addressof(payload)
        callback.size = C.sizeof(payload) - 1
        return True

    steam._next = read
    steam._free = freed.append
    assert steam._store_responses() == [1]
    assert freed == [1, 1, 1]


def test_windows_workflow_scans_filters_and_submits_checked_rows(monkeypatch):
    app = QApplication.instance() or QApplication([])
    steam = FakeSteam()

    monkeypatch.setattr(achievement_app, 'find_game', lambda: Path('game'))
    monkeypatch.setattr(achievement_app, 'SteamSession', lambda _: steam)
    window = achievement_app.AchievementWindow()

    def finish_task():
        deadline = time.monotonic() + 5
        while window.task is not None and time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(10)
        assert window.task is None

    window.scan.click()
    finish_task()
    assert window.counts.text() == '已解锁 1/3    还差 2 项'
    assert window.table.isRowHidden(2)
    assert window._selected_ids() == ('ACH_A', 'ACH_B')
    window.filter.setCurrentIndex(2)
    assert not window.unlock.isEnabled()
    window.filter.setCurrentIndex(0)
    assert window.unlock.isEnabled()
    window.table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
    monkeypatch.setattr(window, '_message', lambda *args, **kwargs: QMessageBox.StandardButton.Cancel)
    window.unlock.click()
    assert steam.store_calls == 0
    monkeypatch.setattr(window, '_message', lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    window.unlock.click()
    finish_task()
    assert steam.staged == ['ACH_A']
    assert window.counts.text() == '已解锁 2/3    还差 1 项'
    assert 'Steam 确认解锁 1 项' in window.status.text()
    assert not window.unlock.isEnabled()
    window.close()
