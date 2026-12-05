"""Read and unlock Phantom Blade Zero achievements through the local Steam client."""

from __future__ import annotations

import ctypes as C
from dataclasses import dataclass
import os
from pathlib import Path
import struct
import time

from pbz_editor.paths import resolve_game

APP_ID = 4115450
STORE_CALLBACK = 1102  # UserStatsStored_t
RESULT_OK = 1  # k_EResultOK


class SteamError(RuntimeError):
    pass


class StoreUnconfirmed(SteamError):
    pass


@dataclass(frozen=True)
class Achievement:
    api_name: str
    title: str
    description: str
    unlocked: bool


@dataclass(frozen=True)
class Snapshot:
    account_id: int
    account_name: str
    online: bool
    achievements: tuple[Achievement, ...]


@dataclass(frozen=True)
class UnlockResult:
    snapshot: Snapshot
    confirmed: tuple[str, ...]
    already_unlocked: tuple[str, ...]
    failed: tuple[str, ...]


class _Callback(C.Structure):
    _fields_ = [('user', C.c_int), ('kind', C.c_int), ('data', C.c_void_p), ('size', C.c_int)]


def _decode(value: bytes | None) -> str:
    return value.decode('utf-8', errors='replace') if value else ''


class SteamSession:
    """One Steamworks session. Call and close it from the same worker thread."""

    def __init__(self, game_dir: Path):
        self.game_dir = game_dir

    def _bind(self, name, result, *arguments):
        try:
            function = getattr(self.dll, name)
        except AttributeError as exc:
            raise SteamError(f'游戏附带的 Steam 接口缺少 {name}。请通过 Steam 验证游戏文件。') from exc
        function.restype = result
        function.argtypes = arguments
        return function

    def __enter__(self):
        game = resolve_game(self.game_dir)
        library = game / 'platform/steam/steam_api64.dll' if game else None
        if library is None or not library.is_file():
            raise SteamError('找不到游戏的 Steam 接口。请选择《影之刃零》的 Steam 安装目录。')
        try:
            self.dll = C.CDLL(str(library))
        except OSError as exc:
            raise SteamError('无法加载游戏的 Steam 接口。请通过 Steam 验证游戏文件。') from exc

        self._shutdown = self._bind('SteamAPI_Shutdown', None)
        init = self._bind('SteamAPI_InitFlat', C.c_int, C.c_char_p)
        self._initialized = False
        self._environment = {name: os.environ.get(name) for name in ('SteamAppId', 'SteamGameId')}
        for name in self._environment:
            os.environ[name] = str(APP_ID)
        try:
            detail = C.create_string_buffer(1024)
            if init(detail) != 0:
                raise SteamError('连接 Steam 失败。请打开 Steam 并登录拥有游戏的账号，然后重新检查。'
                                 f'\n\n{_decode(detail.value)}')
            self._initialized = True
            self._bind_interfaces()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_):
        try:
            if self._initialized:
                self._shutdown()
        finally:
            for name, value in self._environment.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def _bind_interfaces(self):
        pointer, integer, string = C.c_void_p, C.c_uint32, C.c_char_p
        self.stats = self._bind('SteamAPI_SteamUserStats_v013', pointer)()
        self.user = self._bind('SteamAPI_SteamUser_v023', pointer)()
        utils = self._bind('SteamAPI_SteamUtils_v011', pointer)()
        friends = self._bind('SteamAPI_SteamFriends_v018', pointer)()
        app_id = self._bind('SteamAPI_ISteamUtils_GetAppID', integer, pointer)
        if not all((self.stats, self.user, utils, friends)) or app_id(utils) != APP_ID:
            raise SteamError('Steam 未连接到《影之刃零》。请重启 Steam 后重新检查。')
        self._get_id = self._bind('SteamAPI_ISteamUser_GetSteamID', C.c_uint64, pointer)
        self._logged_on = self._bind('SteamAPI_ISteamUser_BLoggedOn', C.c_bool, pointer)
        persona = self._bind('SteamAPI_ISteamFriends_GetPersonaName', string, pointer)
        self.persona = _decode(persona(friends))
        self._count = self._bind('SteamAPI_ISteamUserStats_GetNumAchievements', integer, pointer)
        self._name = self._bind('SteamAPI_ISteamUserStats_GetAchievementName', string, pointer, integer)
        self._attribute = self._bind('SteamAPI_ISteamUserStats_GetAchievementDisplayAttribute',
                                     string, pointer, string, string)
        self._get = self._bind('SteamAPI_ISteamUserStats_GetAchievement', C.c_bool,
                               pointer, string, C.POINTER(C.c_bool))
        self._bind('SteamAPI_ManualDispatch_Init', None)()
        self.pipe = self._bind('SteamAPI_GetHSteamPipe', C.c_int)()
        if not self.pipe:
            raise SteamError('Steam 连接已断开。请重新检查。')
        self._frame = self._bind('SteamAPI_ManualDispatch_RunFrame', None, C.c_int)
        self._next = self._bind('SteamAPI_ManualDispatch_GetNextCallback', C.c_bool,
                                C.c_int, C.POINTER(_Callback))
        self._free = self._bind('SteamAPI_ManualDispatch_FreeLastCallback', None, C.c_int)

    def _store_responses(self):
        self._frame(self.pipe)
        callback = _Callback()
        responses = []
        while self._next(self.pipe, C.byref(callback)):
            try:
                if callback.kind == STORE_CALLBACK and callback.data and callback.size >= 12:
                    game_id, result = struct.unpack('<Qi', C.string_at(callback.data, 12))
                    if game_id == APP_ID:
                        responses.append(result)
            finally:
                self._free(self.pipe)
        return responses

    def _get_state(self, api_name: bytes) -> bool | None:
        value = C.c_bool()
        if self._get(self.stats, api_name, C.byref(value)):
            return value.value
        return None

    def snapshot(self, timeout: float = 12) -> Snapshot:
        account_id = self._get_id(self.user)
        if not account_id:
            raise SteamError('Steam 没有登录账号。请登录后重新检查。')
        deadline = time.monotonic() + timeout
        while True:
            self._store_responses()
            names = [self._name(self.stats, index) for index in range(self._count(self.stats))]
            if names and all(names) and len(set(names)) == len(names):
                values = [self._get_state(name) for name in names]
                if all(value is not None for value in values):
                    break
            if time.monotonic() >= deadline:
                raise SteamError('Steam 没有返回完整的成就列表。请确认 Steam 在线后重新检查。')
            time.sleep(0.1)
        achievements = tuple(
            Achievement(name.decode('utf-8'),
                        _decode(self._attribute(self.stats, name, b'name')) or _decode(name),
                        _decode(self._attribute(self.stats, name, b'desc')), unlocked)
            for name, unlocked in zip(names, values, strict=True)
        )
        if self._get_id(self.user) != account_id:
            raise SteamError('Steam 账号已切换。请重新检查成就。')
        return Snapshot(account_id, self.persona, self._logged_on(self.user), achievements)

    def unlock(self, account_id: int, ids: tuple[str, ...], timeout: float = 20) -> UnlockResult:
        before = self.snapshot()
        if before.account_id != account_id:
            raise SteamError('Steam 账号已切换。请重新检查并确认账号。')
        if not before.online:
            raise SteamError('Steam 当前离线。请恢复在线连接后重新检查。')
        states = {row.api_name: row.unlocked for row in before.achievements}
        if not ids or len(set(ids)) != len(ids) or not states.keys() >= set(ids):
            raise SteamError('所选成就已失效。请重新检查后再选择。')

        already = tuple(name for name in ids if states[name])
        pending = tuple(name for name in ids if not states[name])
        if not pending:
            return UnlockResult(before, (), already, ())

        set_achievement = self._bind('SteamAPI_ISteamUserStats_SetAchievement', C.c_bool,
                                     C.c_void_p, C.c_char_p)
        store = self._bind('SteamAPI_ISteamUserStats_StoreStats', C.c_bool, C.c_void_p)
        self._store_responses()
        if self._get_id(self.user) != account_id or not self._logged_on(self.user):
            raise SteamError('Steam 账号或在线状态已变化。请重新检查。')

        staged = tuple(name for name in pending if set_achievement(self.stats, name.encode('utf-8')))
        if not staged:
            return UnlockResult(before, (), already, pending)
        if not store(self.stats):
            raise StoreUnconfirmed('Steam 未接受本次提交。请在 Steam 成就页面核对结果。')

        deadline = time.monotonic() + timeout
        while True:
            responses = self._store_responses()
            if responses:
                if responses[-1] != RESULT_OK:
                    raise StoreUnconfirmed(f'Steam 未确认解锁结果（返回码 {responses[-1]}）。'
                                           '请在 Steam 成就页面核对结果。')
                break
            if time.monotonic() >= deadline:
                raise StoreUnconfirmed('没有收到 Steam 的提交确认。请在 Steam 成就页面核对结果。')
            time.sleep(0.1)

        try:
            after = self.snapshot()
        except SteamError as exc:
            raise StoreUnconfirmed('Steam 已接受提交，但无法核对成就状态。请在 Steam 成就页面核对结果。') from exc
        if after.account_id != account_id:
            raise StoreUnconfirmed('提交后 Steam 账号已切换。请在原账号的成就页面核对结果。')
        unlocked = {row.api_name for row in after.achievements if row.unlocked}
        confirmed = tuple(name for name in staged if name in unlocked)
        failed = tuple(name for name in pending if name not in confirmed)
        return UnlockResult(after, confirmed, already, failed)
