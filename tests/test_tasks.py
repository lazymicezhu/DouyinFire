import pytest

from douyinfire.browser import BrowserError, BrowserInterrupted, LoginRequired, SendRejected, SendUncertain
from douyinfire.config import AppConfig, ContactConfig, UserConfig, ScheduleConfig
from douyinfire.ledger import Ledger
from douyinfire.identities import group_identity
from douyinfire.tasks import run_user, sync_conversations, load_conversations


@pytest.fixture
def config(tmp_path):
    friend = ContactConfig('friend', 'https://www.douyin.com/user/friend123', 'custom', identity='friend123')
    user = UserConfig('main', [friend], 'global', identity='self123')
    return AppConfig([user], data_dir=tmp_path/'data', log_dir=tmp_path/'logs', screenshot_dir=tmp_path/'screenshots',
                     schedule=ScheduleConfig(min_contact_interval_seconds=1))


class FakeBrowser:
    mode = 'success'
    sends = []
    attempts = []
    targets = []
    conversations = []
    def __init__(self, **kwargs):
        self.expected = kwargs['expected_account_id']
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def verify_session(self): return {'identity': self.expected, 'name': 'main'}
    def resolve_video(self, url): return (url, '7709696442335644943')
    def sync_conversations(self):
        return {'account': {'identity': self.expected, 'name': 'main'}, 'conversations': list(self.conversations)}
    def send_message(self, contact, message, *, identity, kind='direct', before_send=None):
        kwargs = {'identity': identity, 'kind': kind}
        self.attempts.append(contact)
        self.targets.append(kwargs)
        if self.mode == 'uncertain_before': raise SendUncertain('submission may have occurred before callback')
        if self.mode == 'login_second_before' and len(self.attempts) == 2:
            raise LoginRequired('session expired before submitting the second contact')
        if self.mode == 'before': raise BrowserError('not found')
        if self.mode == 'cancel_before': raise BrowserInterrupted('stopped')
        before_send()
        if self.mode == 'rejected': raise SendRejected('platform refused')
        self.sends.append(message)
        if self.mode == 'after': raise SendUncertain('no confirmation')
        if self.mode == 'cancel_after': raise BrowserInterrupted('stopped after enter')
        if self.mode == 'missing_evidence': return None
        return {'status': 'confirmed', 'identity': kwargs['identity'], 'message_id': 'new-message'}
    def share_video(self, contact, video_url, item_id, *, identity, kind='direct', before_send=None):
        kwargs = {'identity': identity, 'kind': kind}
        self.attempts.append(contact)
        self.targets.append(kwargs)
        before_send()
        self.sends.append(('video', video_url))
        return {'status': 'confirmed', 'identity': kwargs['identity'], 'message_id': 'shared-video'}


@pytest.fixture(autouse=True)
def fake_browser(monkeypatch):
    FakeBrowser.sends = []
    FakeBrowser.attempts = []
    FakeBrowser.targets = []
    FakeBrowser.mode = 'success'
    FakeBrowser.conversations = []
    monkeypatch.setattr('douyinfire.tasks.DouyinBrowser', FakeBrowser)
    monkeypatch.setattr('douyinfire.tasks._sender_for', lambda browser, **kwargs: browser)


def test_only_confirmed_records_success_and_uses_custom_message(config):
    result = run_user(config, config.users[0])
    assert result.success_count == 1
    assert FakeBrowser.sends == ['custom']
    assert Ledger(config.data_dir).history()[0]['status'] == 'confirmed'
    assert list((config.data_dir/'runs').glob('*.json'))


@pytest.mark.parametrize('mode,status,sends', [
    ('before','failed',0), ('after','uncertain',1), ('missing_evidence','uncertain',1),
    ('cancel_before','cancelled',0), ('cancel_after','uncertain',1), ('rejected','failed',0),
])
def test_failures_respect_dispatch_boundary(config, mode, status, sends):
    FakeBrowser.mode = mode
    result = run_user(config, config.users[0])
    assert result.results[0].status == status
    assert result.success_count == 0
    assert Ledger(config.data_dir).history()[0]['status'] == status
    assert len(FakeBrowser.sends) == sends


def test_confirmed_today_is_not_resent_by_schedule_after_edit_or_restart(config):
    run_user(config, config.users[0])
    config.users[0].contacts[0].message = 'changed'
    result = run_user(config, config.users[0], source='scheduled')
    assert result.results[0].skipped
    assert result.success_count == 0
    assert FakeBrowser.sends == ['custom']


def test_manual_run_sends_again_after_same_day_confirmation(config):
    run_user(config, config.users[0])
    result = run_user(config, config.users[0])
    assert result.success_count == 1 and not result.results[0].skipped
    assert FakeBrowser.sends == ['custom', 'custom']
    assert [r['status'] for r in Ledger(config.data_dir).history()] == ['confirmed', 'confirmed']


def test_uncertain_blocks_retry_even_on_a_later_day(config, monkeypatch):
    FakeBrowser.mode = 'after'
    run_user(config, config.users[0])
    monkeypatch.setattr('douyinfire.tasks._day', lambda c: '2099-01-01')
    FakeBrowser.mode = 'success'
    result = run_user(config, config.users[0])
    assert result.results[0].status == 'uncertain'
    assert len(FakeBrowser.sends) == 1


def test_user_must_explicitly_resolve_uncertain_before_retry(config):
    FakeBrowser.mode = 'after'
    run_user(config, config.users[0])
    ledger = Ledger(config.data_dir)
    attempt = ledger.history()[0]
    ledger.resolve(attempt['id'], 'retry_allowed')
    FakeBrowser.mode = 'success'
    result = run_user(config, config.users[0])
    assert result.success_count == 1
    assert FakeBrowser.sends == ['custom', 'custom']


def test_uncertain_stops_remaining_contacts(config):
    config.users[0].contacts.append(ContactConfig('second', 'https://www.douyin.com/user/second123', identity='second123'))
    FakeBrowser.mode = 'after'
    result = run_user(config, config.users[0])
    assert [r.status for r in result.results] == ['uncertain','cancelled']
    assert len(FakeBrowser.sends) == 1


def test_platform_refusal_fails_one_contact_and_continues(config, monkeypatch):
    monkeypatch.setattr('douyinfire.tasks._sleep_interruptible', lambda *args: True)
    config.users[0].contacts.append(ContactConfig('second', 'https://www.douyin.com/user/second123', identity='second123'))
    FakeBrowser.mode = 'rejected'
    result = run_user(config, config.users[0])
    assert [r.status for r in result.results] == ['failed', 'failed']
    assert [r['status'] for r in Ledger(config.data_dir).history()] == ['failed', 'failed']


def test_unbound_contact_is_never_sent(config):
    config.users[0].contacts[0].identity = ''
    result = run_user(config, config.users[0])
    assert result.failure_count == 1
    assert not FakeBrowser.sends


def test_unverified_account_never_sends(config):
    config.users[0].identity = ''
    result = run_user(config, config.users[0])
    assert result.failure_count == 1
    assert not FakeBrowser.sends


def test_manual_only_resolution_blocks_scheduled_send_across_days(config, monkeypatch):
    FakeBrowser.mode = 'after'
    first = run_user(config, config.users[0])
    assert first.results[0].status == 'uncertain'
    ledger = Ledger(config.data_dir)
    ledger.resolve(first.results[0].attempt_id, 'retry_allowed')
    monkeypatch.setattr('douyinfire.tasks._day', lambda _: '2099-01-01')
    FakeBrowser.mode = 'success'

    scheduled = run_user(config, config.users[0], source='scheduled')
    assert scheduled.results[0].status == 'skipped'
    assert scheduled.results[0].skipped
    assert scheduled.success_count == 0
    assert FakeBrowser.sends == ['custom']
    assert ledger.history()[0]['manual_only'] == 1

    manual = run_user(config, config.users[0], source='manual')
    assert manual.success_count == 1
    assert FakeBrowser.sends == ['custom', 'custom']
    assert ledger.attempt(manual.results[0].attempt_id)['status'] == 'confirmed'
    assert all(not row['manual_only'] for row in ledger.history())

    duplicate = run_user(config, config.users[0], source='scheduled')
    assert duplicate.results[0].skipped
    assert FakeBrowser.sends == ['custom', 'custom']


def test_dispatch_commit_then_exception_stays_uncertain_without_sending(config, monkeypatch):
    original_transition = Ledger.transition

    def commit_then_raise(self, attempt_id, status, *args, **kwargs):
        result = original_transition(self, attempt_id, status, *args, **kwargs)
        if status == 'dispatching':
            raise OSError('dispatch committed, then cleanup failed')
        return result

    monkeypatch.setattr(Ledger, 'transition', commit_then_raise)
    result = run_user(config, config.users[0])
    assert result.results[0].status == 'uncertain'
    assert result.success_count == 0
    assert FakeBrowser.sends == []
    ledger = Ledger(config.data_dir)
    assert ledger.attempt(result.results[0].attempt_id)['status'] == 'uncertain'

    retry = run_user(config, config.users[0])
    assert retry.results[0].status == 'uncertain' and retry.results[0].skipped
    assert FakeBrowser.sends == []


def test_confirmation_commit_then_exception_preserves_confirmed_result(config, monkeypatch):
    original_transition = Ledger.transition

    def commit_then_raise(self, attempt_id, status, *args, **kwargs):
        result = original_transition(self, attempt_id, status, *args, **kwargs)
        if status == 'confirmed':
            raise OSError('confirmation committed, then cleanup failed')
        return result

    monkeypatch.setattr(Ledger, 'transition', commit_then_raise)
    result = run_user(config, config.users[0])
    assert result.results[0].status == 'confirmed'
    assert result.success_count == 1 and result.failure_count == 0
    assert FakeBrowser.sends == ['custom']
    stored = Ledger(config.data_dir).attempt(result.results[0].attempt_id)
    assert stored['status'] == 'confirmed'

    duplicate = run_user(config, config.users[0], source='scheduled')
    assert duplicate.results[0].status == 'confirmed' and duplicate.results[0].skipped
    assert FakeBrowser.sends == ['custom']


def test_mid_run_login_expiry_before_send_marks_auth_and_stops_remaining(config, monkeypatch):
    config.users[0].contacts.extend([
        ContactConfig('second', 'https://www.douyin.com/user/second123', identity='second123'),
        ContactConfig('third', 'https://www.douyin.com/user/third123', identity='third123'),
    ])
    monkeypatch.setattr('douyinfire.tasks._sleep_interruptible', lambda *args: True)
    FakeBrowser.mode = 'login_second_before'
    result = run_user(config, config.users[0])
    assert [item.status for item in result.results] == ['confirmed', 'failed', 'failed']
    assert FakeBrowser.attempts == ['friend', 'second']
    assert FakeBrowser.sends == ['custom']
    assert result.success_count == 1 and result.failure_count == 2
    ledger = Ledger(config.data_dir)
    assert ledger.accounts()[config.users[0].id]['status'] == 'needs_login'
    assert 'session expired' in ledger.accounts()[config.users[0].id]['reason']
    assert {row['contact']: row['status'] for row in ledger.history()} == {'friend': 'confirmed', 'second': 'failed'}


def test_uncertain_before_dispatch_callback_remains_uncertain(config):
    FakeBrowser.mode = 'uncertain_before'
    result = run_user(config, config.users[0])
    assert result.results[0].status == 'uncertain'
    assert result.success_count == 0
    assert FakeBrowser.sends == []
    assert Ledger(config.data_dir).attempt(result.results[0].attempt_id)['status'] == 'uncertain'


def group_contact():
    return ContactConfig('合成群聊', message='群测试', identity=group_identity('9000000000000000001'), kind='group')


def test_bound_group_uses_group_route_without_profile_and_preserves_dedup(config):
    contact = group_contact()
    config.users[0].contacts = [contact]
    first = run_user(config, config.users[0])
    assert first.results[0].status == 'confirmed'
    assert FakeBrowser.targets == [{'identity': contact.identity, 'kind': 'group'}]
    contact.name = '群改名'
    contact.id = 'renamed-local-id'
    contact.message = '改后的消息'
    second = run_user(config, config.users[0], source='scheduled')
    assert second.results[0].skipped
    assert FakeBrowser.sends == ['群测试']


def test_unbound_group_returns_group_instructions_without_sending(config):
    config.users[0].contacts = [ContactConfig('合成群聊', kind='group')]
    result = run_user(config, config.users[0])
    assert result.results[0].status == 'failed'
    assert '同步' in result.results[0].reason
    assert not FakeBrowser.sends and not Ledger(config.data_dir).history()


def test_group_uncertain_prevents_remaining_contacts_and_later_retry(config, monkeypatch):
    config.users[0].contacts.insert(0, group_contact())
    FakeBrowser.mode = 'after'
    result = run_user(config, config.users[0])
    assert [r.status for r in result.results] == ['uncertain', 'cancelled']
    monkeypatch.setattr('douyinfire.tasks._day', lambda c: '2099-02-01')
    FakeBrowser.mode = 'success'
    again = run_user(config, config.users[0])
    # The pending group is skipped (never resent); the other conversation still gets its message.
    assert [r.status for r in again.results] == ['uncertain', 'confirmed']
    assert again.results[0].skipped
    assert FakeBrowser.sends == ['群测试', 'custom']


def test_manual_video_run_shares_only_the_video(config):
    url = 'https://www.douyin.com/video/7709696442335644943'
    result = run_user(config, config.users[0], video_url=url)
    assert result.success_count == 1
    assert FakeBrowser.sends == [('video', url)]
    row = Ledger(config.data_dir).history()[0]
    assert row['status'] == 'confirmed' and row['message'] == f'[分享视频] {url}'


def test_sync_caches_conversations_without_self_and_never_sends(config):
    group = group_identity('9000000000000000001')
    FakeBrowser.conversations = [
        {'kind': 'direct', 'identity': 'friend123', 'name': '朋友', 'spark': 12, 'time': '昨天'},
        {'kind': 'direct', 'identity': 'self123', 'name': '我', 'spark': None, 'time': ''},
        {'kind': 'group', 'identity': group, 'name': '群', 'spark': None, 'time': ''},
    ]
    summary = sync_conversations(config, config.users[0])
    assert summary['count'] == 2 and summary['identity'] == 'self123'
    cached = load_conversations(config, config.users[0].id)
    assert [row['identity'] for row in cached['conversations']] == ['friend123', group]
    assert cached['conversations'][0]['spark'] == 12 and cached['synced_at']
    assert not FakeBrowser.sends and Ledger(config.data_dir).history() == []


def test_sync_with_another_signed_in_account_is_rejected(config, monkeypatch):
    monkeypatch.setattr(FakeBrowser, 'sync_conversations',
                        lambda self: {'account': {'identity': 'other', 'name': 'x'}, 'conversations': []})
    with pytest.raises(LoginRequired):
        sync_conversations(config, config.users[0])
    assert load_conversations(config, config.users[0].id)['conversations'] == []


def test_corrupt_or_invalid_cache_rows_are_ignored(config):
    path = config.data_dir / 'conversations' / f'{config.users[0].id}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('not json', encoding='utf-8')
    assert load_conversations(config, config.users[0].id) == {'synced_at': '', 'conversations': []}
    path.write_text('{"synced_at": "t", "conversations": [{"kind": "group", "identity": "friend123"},'
                    ' {"kind": "direct", "identity": "ok123", "spark": "7"}]}', encoding='utf-8')
    rows = load_conversations(config, config.users[0].id)['conversations']
    assert rows == [{'kind': 'direct', 'identity': 'ok123', 'name': '', 'spark': None, 'time': ''}]


def test_each_contact_result_is_reported_live(config, monkeypatch):
    config.users[0].contacts.append(ContactConfig('second', 'https://www.douyin.com/user/second123', identity='second123'))
    monkeypatch.setattr('douyinfire.tasks._sleep_interruptible', lambda *args: True)
    seen = []
    run_user(config, config.users[0], on_result=seen.append)
    assert [(row['contact'], row['status'], row['user_id']) for row in seen] == [
        ('friend', 'confirmed', config.users[0].id), ('second', 'confirmed', config.users[0].id)]


def test_broken_result_callback_does_not_stop_the_run(config):
    def broken(row):
        raise RuntimeError('ui went away')
    result = run_user(config, config.users[0], on_result=broken)
    assert result.success_count == 1


def test_stop_request_between_contacts_cancels_the_rest_without_sending(config, monkeypatch):
    config.users[0].contacts.append(ContactConfig('second', 'https://www.douyin.com/user/second123', identity='second123'))
    monkeypatch.setattr('douyinfire.tasks._sleep_interruptible', lambda *args: False)
    result = run_user(config, config.users[0])
    assert [r.status for r in result.results] == ['confirmed', 'cancelled']
    assert FakeBrowser.sends == ['custom']


def test_default_message_is_used_when_contact_has_none(config):
    config.users[0].contacts[0].message = ''
    config.users[0].message = '默认的话'
    run_user(config, config.users[0])
    assert FakeBrowser.sends == ['默认的话']


def test_no_enabled_conversation_reports_a_clear_failure(config):
    config.users[0].contacts[0].enabled = False
    result = run_user(config, config.users[0])
    assert result.failure_count == 1 and '开启' in result.results[0].reason
    assert not FakeBrowser.sends
