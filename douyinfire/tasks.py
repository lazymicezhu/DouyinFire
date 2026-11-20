"""One execution path for GUI, scheduled work and explicit retries."""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Callable
from uuid import uuid4
from zoneinfo import ZoneInfo

from .browser import BrowserError, BrowserInterrupted, DouyinBrowser, LoginRequired, SendRejected, SendUncertain
from .config import AppConfig, UserConfig, ensure_runtime_dirs
from .identities import validate_contact_identity
from .imapi import ImSender
from .ledger import Ledger
from .locking import FileLock


@dataclass(slots=True)
class ContactResult:
    contact: str
    success: bool
    reason: str = ''
    skipped: bool = False
    profile_url: str = ''
    status: str = 'failed'
    contact_id: str = ''
    attempt_id: str = ''


@dataclass(slots=True)
class UserRunResult:
    user: str
    started_at: str
    ended_at: str
    results: list[ContactResult]
    final_message_panel_screenshot: str = ''
    user_id: str = ''

    @property
    def success_count(self):
        return sum(r.status == 'confirmed' and not r.skipped for r in self.results)

    @property
    def failure_count(self):
        return sum(r.status in {'failed', 'uncertain'} for r in self.results)


@dataclass(slots=True)
class RunResult:
    run_id: str
    started_at: str
    ended_at: str
    users: list[UserRunResult]

    @property
    def failure_count(self):
        return sum(u.failure_count for u in self.users)


ProgressCallback = Callable[[str, str, str], None]
StopCallback = Callable[[], bool]


def setup_logging(config: AppConfig) -> None:
    config.log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = config.log_dir / 'douyinfire.log'
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[logging.FileHandler(path, encoding='utf-8')], force=True)
    path.chmod(0o600)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


def _day(config: AppConfig) -> str:
    return datetime.now(ZoneInfo(config.schedule.timezone)).date().isoformat()


def _account_lock(config, user):
    return FileLock(config.data_dir / 'locks' / f'account-{user.id}.lock')


def _browser(config, user, run_id, *, mode='run', progress=None, should_stop=None, expected=None):
    return DouyinBrowser(
        profile_dir=config.data_dir / 'profiles' / user.id,
        screenshot_dir=config.screenshot_dir / run_id / user.id,
        headless=True, timeouts=config.timeouts, browser_config=config.browser,
        storage_state_path=config.data_dir / 'states' / f'{user.id}.json',
        mode=mode, progress=progress, should_stop=should_stop,
        expected_account_id=user.identity if expected is None else expected,
    )


def _sender_for(browser, *, progress=None, should_stop=None):
    """Sends go straight to Douyin's IM endpoints with the profile's login; the
    browser only supplies the cookies and, for video cards, the video details."""
    return ImSender(browser, progress=progress, should_stop=should_stop)


def login_user(config: AppConfig, user: UserConfig, wait_seconds: int | None = 180,
               progress=None, should_stop=None) -> dict:
    ensure_runtime_dirs(config)
    setup_logging(config)
    ledger = Ledger(config.data_dir)
    with _account_lock(config, user):
        try:
            with _browser(config, user, 'login', mode='login', progress=progress, should_stop=should_stop) as browser:
                identity = browser.login(wait_seconds=wait_seconds or 180)
            if should_stop and should_stop():
                raise BrowserInterrupted('已取消登录')
            # The actual silent runtime must accept the same account before showing "ready".
            with _browser(config, user, 'login-check', expected=identity['identity'], progress=progress, should_stop=should_stop) as browser:
                identity = browser.verify_session()
            ledger.account(user.id, 'ready', identity['identity'], identity.get('name', user.name))
            return identity
        except Exception as exc:
            ledger.account(user.id, 'needs_login', user.identity, user.name, str(exc))
            raise


def check_user(config, user, *, progress=None, should_stop=None) -> dict:
    ensure_runtime_dirs(config)
    ledger = Ledger(config.data_dir)
    with _account_lock(config, user):
        try:
            with _browser(config, user, 'check', progress=progress, should_stop=should_stop) as browser:
                identity = browser.verify_session()
            ledger.account(user.id, 'ready', identity['identity'], identity.get('name', user.name))
            return identity
        except Exception as exc:
            ledger.account(user.id, 'needs_login', user.identity, user.name, str(exc))
            raise


def _conversation_cache_path(config, user_id):
    return config.data_dir / 'conversations' / f'{user_id}.json'


def load_conversations(config, user_id) -> dict:
    """Last synced conversation list for one account; empty when never synced."""
    path = _conversation_cache_path(config, user_id)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'synced_at': '', 'conversations': []}
    rows = []
    for row in data.get('conversations', []) if isinstance(data, dict) else []:
        try:
            validate_contact_identity(row.get('kind'), row.get('identity', ''), allow_empty=False)
        except (ValueError, AttributeError):
            continue
        rows.append({'kind': row['kind'], 'identity': row['identity'], 'name': str(row.get('name') or ''),
                     'spark': row.get('spark') if type(row.get('spark')) is int else None, 'time': str(row.get('time') or '')})
    return {'synced_at': str(data.get('synced_at', '')), 'conversations': rows}


def sync_conversations(config, user, *, progress=None, should_stop=None) -> dict:
    """Read every private and group conversation of this account and cache the list."""
    ensure_runtime_dirs(config)
    setup_logging(config)
    ledger = Ledger(config.data_dir)
    with _account_lock(config, user):
        try:
            with _browser(config, user, 'sync', progress=progress, should_stop=should_stop) as browser:
                result = browser.sync_conversations()
        except LoginRequired as exc:
            ledger.account(user.id, 'needs_login', user.identity, user.name, str(exc))
            raise
    account = result['account']
    if user.identity and account['identity'] != user.identity:
        raise LoginRequired('浏览器中的账号与已绑定账号不一致，请重新登录。')
    ledger.account(user.id, 'ready', account['identity'], account.get('name', user.name))
    conversations = [row for row in result['conversations'] if row['identity'] != account['identity']]
    path = _conversation_cache_path(config, user.id)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix('.tmp')
    synced_at = _now()
    temporary.write_text(json.dumps({'synced_at': synced_at, 'account': account, 'conversations': conversations},
                                    ensure_ascii=False), encoding='utf-8')
    temporary.chmod(0o600)
    temporary.replace(path)
    return {'identity': account['identity'], 'name': account.get('name', ''), 'synced_at': synced_at,
            'count': len(conversations)}


def run_all(config: AppConfig, progress=None, reset_progress=None, should_stop=None, source='manual', video_url='',
            on_result=None) -> RunResult:
    ensure_runtime_dirs(config)
    setup_logging(config)
    run_id = uuid4().hex
    started = _now()
    results = []
    for user in config.enabled_users:
        if should_stop and should_stop():
            break
        results.append(run_user(config, user, run_id, progress, reset_progress, should_stop, source=source,
                                video_url=video_url, on_result=on_result))
    result = RunResult(run_id, started, _now(), results)
    _write_run_record(config, result)
    return result


def run_user(config: AppConfig, user: UserConfig, run_id: str | None = None,
             progress=None, reset_progress=None, should_stop=None, source='manual', video_url='',
             on_result=None) -> UserRunResult:
    """One login session for the whole run; contacts are sent one after another over the IM endpoints."""
    ensure_runtime_dirs(config)
    setup_logging(config)
    run_id = run_id or uuid4().hex
    started = _now()
    results = []
    ledger = Ledger(config.data_dir)
    contacts = [c for c in user.contacts if c.enabled]

    def emit(result):
        results.append(result)
        if on_result:
            try:
                on_result({**asdict(result), 'user_id': user.id})
            except Exception:
                logging.warning('Could not report a contact result', exc_info=True)
        return result

    def cancel_rest(rest, status, reason):
        for c in rest:
            emit(_result(c, status, reason))

    try:
        with _account_lock(config, user):
            ledger.recover(user.id)
            if not user.identity:
                raise LoginRequired('请先在网页中登录该账号。')
            if not contacts:
                raise BrowserError('还没有开启任何会话。请在列表里打开要续火花的会话。')
            with _browser(config, user, run_id, progress=progress, should_stop=should_stop) as browser:
                sender = _sender_for(browser, progress=progress, should_stop=should_stop)
                if progress:
                    progress('open_chat', 'running', '连接抖音私信')
                identity = sender.verify_session()
                if identity['identity'] != user.identity:
                    raise LoginRequired('浏览器中的账号与已绑定账号不一致，请重新登录。')
                if progress:
                    progress('open_chat', 'done', '连接抖音私信')
                ledger.account(user.id, 'ready', identity['identity'], identity.get('name') or user.name)
                video = None
                if video_url:
                    if progress:
                        progress('open_video', 'running', '读取视频信息')
                    video = sender.resolve_video(video_url)
                for index, contact in enumerate(contacts):
                    if reset_progress:
                        reset_progress()
                    if should_stop and should_stop():
                        cancel_rest(contacts[index:], 'cancelled', '已停止，未发送')
                        break
                    if progress:
                        progress('contact', 'running', contact.name, contact_id=contact.id, index=index + 1, total=len(contacts))
                    result = emit(_send_contact(sender, config, user, contact, run_id, ledger, source=source,
                                                video_url=video_url, video=video))
                    if result.status == 'uncertain' and not result.skipped:
                        cancel_rest(contacts[index + 1:], 'cancelled', '有一条结果待核实，为安全起见本次停止后续发送')
                        break
                    if index < len(contacts) - 1 and not _sleep_interruptible(config.schedule.min_contact_interval_seconds, should_stop):
                        cancel_rest(contacts[index + 1:], 'cancelled', '已停止，未发送')
                        break
    except Exception as exc:
        status = 'cancelled' if isinstance(exc, BrowserInterrupted) else 'failed'
        if isinstance(exc, LoginRequired):
            ledger.account(user.id, 'needs_login', user.identity, user.name, str(exc))
        completed = {r.contact_id for r in results}
        cancel_rest([c for c in contacts if c.id not in completed], status, str(exc))
        if not contacts:
            results.append(ContactResult('', False, str(exc), status=status))
        logging.warning('User task %s stopped: %s', user.id, type(exc).__name__)
    result = UserRunResult(user.name, started, _now(), results, user_id=user.id)
    _write_run_record(config, result, run_id + '-' + user.id)
    return result


def _result(contact, status, reason='', *, skipped=False, attempt_id=''):
    return ContactResult(contact.name, status == 'confirmed', reason, skipped,
                         contact.profile_url, status, contact.id, attempt_id)


def _send_contact(browser, config, user, contact, run_id, ledger, source='manual', video_url='', video=None):
    try:
        validate_contact_identity(contact.kind, contact.identity, allow_empty=False)
        if contact.kind == 'group' and contact.profile_url:
            raise ValueError('群聊不能使用个人主页链接。')
    except ValueError as exc:
        return _result(contact, 'failed', f'会话身份无效，请重新同步会话：{exc}')
    if contact.kind == 'direct' and contact.identity == user.identity:
        return _result(contact, 'failed', '不能给当前账号自己发送。')
    # A manual run with a video link shares only that video card, no text.
    message = f'[分享视频] {video[0]}' if video else (contact.message or user.message)
    if not message.strip():
        return _result(contact, 'failed', '还没有设置要发送的文字。')
    attempt, owned = ledger.claim(user, contact, _day(config), message, source=source)
    attempt_id = attempt['id']
    if not owned:
        if attempt['status'] == 'confirmed':
            return _result(contact, 'confirmed', '今天已确认发送，跳过重复任务', skipped=True, attempt_id=attempt_id)
        if attempt.get('manual_only'):
            return _result(contact, 'skipped', '人工核实后仅允许手动重试，已跳过定时任务', skipped=True, attempt_id=attempt_id)
        return _result(contact, 'uncertain', '上一次结果还待核实，请先在历史记录里核实', skipped=True, attempt_id=attempt_id)
    dispatched = False

    def before_send():
        nonlocal dispatched
        if dispatched:
            raise SendUncertain('一次任务不能再次触发发送。')
        ledger.transition(attempt_id, 'dispatching')
        dispatched = True

    try:
        if video:
            evidence = browser.share_video(contact.name, video[0], video[1], identity=contact.identity,
                                           kind=contact.kind, before_send=before_send)
        else:
            evidence = browser.send_message(contact.name, message, identity=contact.identity,
                                            kind=contact.kind, before_send=before_send)
        if not dispatched or not isinstance(evidence, dict) or evidence.get('status') != 'confirmed':
            raise BrowserError('浏览器没有提供可核实的发送成功证据。')
        ledger.transition(attempt_id, 'confirmed', evidence=evidence)
        return _result(contact, 'confirmed', '已发送，平台已确认', attempt_id=attempt_id)
    except Exception as exc:
        # A database write can commit and then raise during cleanup. Read back
        # durable truth before choosing a recovery state or reporting failure.
        try:
            stored = ledger.attempt(attempt_id) or {}
        except Exception:
            stored = {}
        if stored.get('status') == 'confirmed':
            return _result(contact, 'confirmed', '已发送，平台已确认', attempt_id=attempt_id)
        if isinstance(exc, SendRejected) and stored.get('status') in {'reserved', 'dispatching'}:
            # The platform answered and refused it: definitely not delivered.
            status = 'failed'
        elif dispatched or isinstance(exc, SendUncertain) or stored.get('status') in {'dispatching', 'uncertain'}:
            status = 'uncertain'
        else:
            status = 'cancelled' if isinstance(exc, BrowserInterrupted) else 'failed'
        try:
            if stored.get('status') != status:
                ledger.transition(attempt_id, status, str(exc))
        except Exception:
            # Preserve the original failure. An unfinished durable dispatch is
            # recovered as uncertain after the worker exits, never retried.
            logging.exception('Could not persist result for attempt %s', attempt_id)
        if isinstance(exc, LoginRequired) and status != 'uncertain':
            raise
        return _result(contact, status, str(exc), attempt_id=attempt_id)


def _sleep_interruptible(seconds: float, should_stop=None) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if should_stop and should_stop():
            return False
        time.sleep(max(0, min(.1, deadline - time.monotonic())))
    return True


def _write_run_record(config, result, run_id=None):
    directory = config.data_dir / 'runs'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / f'{run_id or result.run_id}.json'
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(asdict(result), ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.chmod(0o600)
    temporary.replace(path)
    return path
