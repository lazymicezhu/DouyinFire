from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from douyinfire import __version__
from douyinfire.config import config_to_dict, load_config, parse_config, save_config
from douyinfire.gui import GuiServer, run_gui


class StubManager:
    """No browser, account, or network operations can leave this fake worker."""
    def __init__(self) -> None:
        self.operation_lock = threading.RLock()
        self.running = False
        self.started: list[dict[str, Any]] = []
        self.resolved: list[tuple[str, str]] = []
        self.attempts: list[dict[str, Any]] = []
        self.closed = False
        self.result = None
        self.user_id = ""
        self.kind = ""
        self.job_id = ""

    def snapshot(self) -> dict[str, Any]:
        return {"running": self.running, "kind": self.kind, "job_id": self.job_id, "auth": {},
                "message": "测试任务" if self.running else "", "progress": {}, "error": "", "next_run": "",
                "result": self.result, "user_id": self.user_id}

    def start(self, kind: str, user_id: str = "", contact_ids: list[str] | None = None,
              payload: dict[str, Any] | None = None) -> dict[str, Any]:
        self.started.append({"kind": kind, "user_id": user_id, "contact_ids": contact_ids, "payload": payload})
        self.kind, self.user_id = kind, user_id
        self.job_id = "fake-job-" + str(len(self.started))
        self.result = None
        self.running = True
        return self.snapshot()

    def cancel(self) -> bool:
        was_running = self.running
        self.running = False
        return was_running

    def history(self, user_id: str = "") -> list[dict[str, Any]]:
        return [row for row in self.attempts if not user_id or row.get("user_id") == user_id]

    def resolve_attempt(self, attempt_id: str, resolution: str) -> dict[str, Any]:
        self.resolved.append((attempt_id, resolution))
        for row in self.attempts:
            if row["id"] == attempt_id:
                row["status"] = resolution
                return row
        raise ValueError("记录不存在")

    def close(self) -> None:
        self.closed = True


def sample_config() -> dict[str, Any]:
    return {"schedule": {"time": "12:34", "jitter_minutes": 7, "min_contact_interval_seconds": 90},
            "users": [{"id": "account-a", "name": "日常", "identity": "identity-a", "message": "默认 A", "contacts": [
                {"id": "contact-a", "name": "好友", "identity": "target-a", "profile_url": "https://www.douyin.com/user/target-a", "message": "特定问候", "custom_extra": "keep"}]},
                {"id": "account-b", "name": "工作", "message": "默认 B", "contacts": []}]}


@contextmanager
def running_server(tmp_path: Path, raw: dict[str, Any] | None = None):
    config_path = tmp_path / "config" / "douyinfire.yaml"
    if raw is not None:
        save_config(parse_config(raw, base_dir=tmp_path), config_path)
    manager = StubManager()
    actions = []

    def service(action: str) -> dict[str, Any]:
        actions.append(action)
        return {"status": "running", "action": action}

    gui = GuiServer(config_path, manager, service)
    server = ThreadingHTTPServer(("127.0.0.1", 0), gui.handler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield gui, manager, server, actions
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def request(server, gui, method, path, payload=None, headers=None):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    all_headers = {"Host": f"127.0.0.1:{server.server_port}"}
    body = None
    if method == "POST":
        all_headers.update({"Content-Type": "application/json", "X-CSRF-Token": gui.csrf_token,
                            "Origin": f"http://127.0.0.1:{server.server_port}"})
        body = json.dumps(payload).encode()
    all_headers.update(headers or {})
    connection.request(method, path, body, all_headers)
    response = connection.getresponse()
    content = response.read()
    result = json.loads(content) if response.getheader("Content-Type", "").startswith("application/json") else content.decode()
    status, response_headers = response.status, dict(response.getheaders())
    connection.close()
    return status, result, response_headers


def test_empty_setup_and_account_creation_are_safe(tmp_path):
    with running_server(tmp_path) as (gui, manager, server, _):
        status, state, _ = request(server, gui, "GET", "/api/state")
        assert status == 200 and state["config"]["users"] == []
        assert state["config"]["schedule"]["enabled"] is False
        status, result, _ = request(server, gui, "POST", "/api/users", {"name": "新账号", "revision": state["revision"]})
        assert status == 200 and result["user_id"]
        user = load_config(gui.config_path).users[0]
        assert user.name == "新账号" and user.contacts == [] and user.message == ""
        assert manager.started == []


@pytest.mark.parametrize("headers,expected", [
    ({"Host": "attacker.test:8765"}, 403),
    ({"Origin": "https://attacker.test"}, 403),
    ({"X-CSRF-Token": ""}, 403),
    ({"Content-Type": "text/plain"}, 415),
    ({"Sec-Fetch-Site": "cross-site"}, 403),
])
def test_mutations_reject_foreign_pages_and_invalid_headers(tmp_path, headers, expected):
    with running_server(tmp_path, sample_config()) as (gui, manager, server, _):
        before = gui.config_path.read_bytes()
        status, result, _ = request(server, gui, "POST", "/api/users", {"name": "恶意账号"}, headers)
        assert status == expected and result["error"]
        assert gui.config_path.read_bytes() == before
        assert manager.started == []


def test_html_embeds_token_and_disables_cross_origin_framing(tmp_path):
    with running_server(tmp_path) as (gui, _, server, _):
        status, html, headers = request(server, gui, "GET", "/")
        assert status == 200 and gui.csrf_token in html
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        status, _, _ = request(server, gui, "GET", "/", headers={"Host": "attacker.test"})
        assert status == 403


def test_save_one_account_preserves_others_schedule_identity_and_extras(tmp_path):
    with running_server(tmp_path, sample_config()) as (gui, _, server, _):
        before = config_to_dict(load_config(gui.config_path))
        contact = dict(before["users"][0]["contacts"][0])
        contact["message"] = "修改后的自选消息"
        contact["identity"] = "forged-identity"
        status, _, _ = request(server, gui, "POST", "/api/users/account-a", {"message": "新默认", "contacts": [contact], "identity": "forged-user"})
        assert status == 200
        after = config_to_dict(load_config(gui.config_path))
        assert after["users"][1] == before["users"][1]
        assert after["schedule"] == before["schedule"]
        assert after["users"][0]["identity"] == "identity-a"
        assert after["users"][0]["contacts"][0]["identity"] == "target-a"
        assert after["users"][0]["contacts"][0]["custom_extra"] == "keep"
        assert after["users"][0]["contacts"][0]["message"] == "修改后的自选消息"


def test_contact_change_requires_rebinding_and_unknown_ids_are_rejected(tmp_path):
    with running_server(tmp_path, sample_config()) as (gui, _, server, _):
        contact = {"id": "contact-a", "name": "另一个人", "profile_url": "https://www.douyin.com/user/new"}
        status, _, _ = request(server, gui, "POST", "/api/users/account-a", {"contacts": [contact]})
        assert status == 200
        assert load_config(gui.config_path).users[0].contacts[0].identity == ""
        status, _, _ = request(server, gui, "POST", "/api/users/account-a", {"contacts": [{"id": "not-owned", "name": "某人"}]})
        assert status == 400


def test_busy_and_stale_configuration_cannot_overwrite_saved_data(tmp_path):
    with running_server(tmp_path, sample_config()) as (gui, manager, server, _):
        manager.running = True
        status, _, _ = request(server, gui, "POST", "/api/users/account-a", {"contacts": []})
        assert status == 409
        status, _, _ = request(server, gui, "POST", "/api/jobs", {"kind": "run", "user_id": "account-a"})
        assert status == 409 and manager.started == []
        # A running worker keeps its own snapshot, so the default message can change now.
        status, _, _ = request(server, gui, "POST", "/api/users/account-a", {"message": "运行中也能改"})
        assert status == 200
        status, _, _ = request(server, gui, "POST", "/api/cancel", {})
        assert status == 200 and not manager.running
        status, _, _ = request(server, gui, "POST", "/api/users/account-a", {"revision": "stale", "message": "wrong"})
        assert status == 409
        saved = load_config(gui.config_path).users[0]
        assert saved.message == "运行中也能改" and len(saved.contacts) == 1


def test_job_dispatch_and_uncertain_resolution_are_explicit(tmp_path):
    with running_server(tmp_path, sample_config()) as (gui, manager, server, _):
        for kind in ("bind", "list_conversations", "anything"):
            status, _, _ = request(server, gui, "POST", "/api/jobs", {"kind": kind, "user_id": "account-a"})
            assert status == 400
        status, _, _ = request(server, gui, "POST", "/api/jobs", {"kind": "sync", "user_id": "account-a"})
        assert status == 200 and manager.started[0]["kind"] == "sync"
        assert manager.started[0]["user_id"] == "account-a"
        request(server, gui, "POST", "/api/cancel", {})
        manager.attempts = [{"id": "attempt-a", "user_id": "account-a", "status": "uncertain"}]
        status, _, _ = request(server, gui, "POST", "/api/attempts/attempt-a/resolve", {"resolution": "resend_now"})
        assert status == 400 and manager.resolved == []
        status, _, _ = request(server, gui, "POST", "/api/attempts/attempt-a/resolve", {"resolution": "retry_allowed"})
        assert status == 200 and manager.resolved == [("attempt-a", "retry_allowed")]
        assert len(manager.started) == 1  # Resolving never triggers another send.


def test_schedule_updates_do_not_replace_accounts(tmp_path):
    with running_server(tmp_path, sample_config()) as (gui, _, server, _):
        before = config_to_dict(load_config(gui.config_path))
        status, _, _ = request(server, gui, "POST", "/api/schedule", {"enabled": True, "time": "09:35"})
        assert status == 200
        after = config_to_dict(load_config(gui.config_path))
        assert after["users"] == before["users"]
        assert after["schedule"]["min_contact_interval_seconds"] == 90
        assert after["schedule"]["enabled"] and after["schedule"]["time"] == "09:35"


def test_gui_refuses_public_binding(tmp_path):
    with pytest.raises(ValueError, match="本机"):
        run_gui(tmp_path / "config.yaml", host="0.0.0.0", manager=StubManager())


def test_health_identifies_the_app_without_exposing_configuration(tmp_path):
    with running_server(tmp_path) as (gui, _, server, _):
        status, result, _ = request(server, gui, "GET", "/api/health")
        assert status == 200
        assert result["app"] == "DouyinFire" and result["version"] == __version__
        assert set(result) == {"app", "version", "pid", "config_id"}
        import hashlib
        assert result["config_id"] == hashlib.sha256(str(gui.config_path.resolve()).encode()).hexdigest()


def test_real_manager_can_initialize_empty_configuration(tmp_path):
    gui = GuiServer(tmp_path / "config" / "douyinfire.yaml", service_controller=lambda action: {"status": "test"})
    try:
        assert gui.state()["config"]["users"] == []
        assert gui.state()["manager"]["running"] is False
    finally:
        gui.manager.close()


@contextmanager
def real_manager_server(tmp_path, process_context=None):
    from douyinfire.manager import TaskManager
    path = tmp_path / "config" / "real.yaml"
    save_config(parse_config(sample_config(), base_dir=tmp_path), path)
    manager = TaskManager(path, schedule=False, process_context=process_context)
    gui = GuiServer(path, manager, lambda action: {"status": "test"})
    server = ThreadingHTTPServer(("127.0.0.1", 0), gui.handler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield gui, manager, server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        manager.close()


@pytest.mark.parametrize("resolution,expected_status", [("confirmed_sent", "confirmed"), ("retry_allowed", "failed")])
def test_real_manager_http_resolution_updates_ledger_without_sending(tmp_path, resolution, expected_status):
    with real_manager_server(tmp_path) as (gui, manager, server):
        config = load_config(gui.config_path)
        user = config.user("account-a")
        record, owned = manager.ledger.claim(user, user.contacts[0], "2026-10-10", "特定问候")
        assert owned
        manager.ledger.transition(record["id"], "dispatching")
        manager.ledger.transition(record["id"], "uncertain", "测试用不确定结果")
        status, history, _ = request(server, gui, "GET", "/api/history?user_id=account-a")
        assert status == 200 and history["attempts"][0]["status"] == "uncertain"
        status, result, _ = request(server, gui, "POST", f'/api/attempts/{record["id"]}/resolve', {"resolution": resolution})
        assert status == 200 and result["attempt"]["status"] == expected_status
        assert manager._active is None
        assert manager.history("account-a")[0]["reason"].startswith("用户已核实")
        assert bool(manager.history("account-a")[0]["manual_only"]) == (resolution == "retry_allowed")


def recording_context():
    import queue
    class FakeQueue(queue.Queue):
        def close(self):
            pass

    class FakeProcess:
        def __init__(self, context, args):
            self.context, self.args = context, args

        def start(self):
            self.context.started.set()

        def is_alive(self):
            return False

        def join(self, timeout=None):
            pass

    class FakeContext:
        def __init__(self):
            self.started = threading.Event()
            self.process = None

        def Event(self):
            return threading.Event()

        def Queue(self):
            return FakeQueue()

        def Process(self, target, args):
            self.process = FakeProcess(self, args)
            return self.process

    return FakeContext()


def test_real_manager_cannot_start_between_config_busy_check_and_atomic_save(tmp_path, monkeypatch):
    import queue
    import douyinfire.gui as gui_module

    context = recording_context()
    entered_save, release_save, start_attempted = threading.Event(), threading.Event(), threading.Event()
    original_save = gui_module.save_config

    def held_save(config, path):
        entered_save.set()
        assert release_save.wait(5)
        return original_save(config, path)

    with real_manager_server(tmp_path, process_context=context) as (gui, manager, server):
        monkeypatch.setattr(gui_module, "save_config", held_save)
        response, failures = [], []

        def update():
            response.append(request(server, gui, "POST", "/api/users/account-a", {"message": "已完整保存的新消息"}))

        def start():
            start_attempted.set()
            try:
                manager.start("run", user_id="account-a")
            except Exception as exc:
                failures.append(exc)

        writer = threading.Thread(target=update)
        writer.start()
        assert entered_save.wait(5)
        runner = threading.Thread(target=start)
        runner.start()
        assert start_attempted.wait(5)
        assert not context.started.wait(.1)
        release_save.set()
        writer.join(5)
        runner.join(5)
        assert response[0][0] == 200 and failures == []
        assert context.started.is_set()
        assert context.process.args[0].user("account-a").message == "已完整保存的新消息"


def test_real_manager_retry_includes_failures_before_ledger_and_keeps_contact_message(tmp_path):
    context = recording_context()
    with real_manager_server(tmp_path, process_context=context) as (gui, manager, server):
        with manager.operation_lock:
            manager._last["result"] = {"user_id": "account-a", "results": [{"contact_id": "contact-a", "status": "failed", "reason": "页面尚未就绪", "recipient": "target-a", "kind": "direct"}]}
        assert manager.history("account-a") == []
        status, _, _ = request(server, gui, "POST", "/api/jobs", {"kind": "retry", "user_id": "account-a"})
        assert status == 200
        assert context.process.args[3] == ["contact-a"]
        assert context.process.args[0].user("account-a").contacts[0].message == "特定问候"


def test_real_manager_retry_can_use_an_older_manually_verified_attempt(tmp_path):
    context = recording_context()
    with real_manager_server(tmp_path, process_context=context) as (gui, manager, server):
        user = load_config(gui.config_path).user("account-a")
        contact = user.contacts[0]
        record, _ = manager.ledger.claim(user, contact, "2000-01-01", "特定问候")
        manager.ledger.transition(record["id"], "dispatching")
        manager.ledger.transition(record["id"], "uncertain")
        status, _, _ = request(server, gui, "POST", f'/api/attempts/{record["id"]}/resolve', {"resolution": "retry_allowed"})
        assert status == 200 and manager._active is None
        held, owned = manager.ledger.claim(user, contact, "2099-01-01", "特定问候", source="scheduled")
        assert not owned and held["manual_only"]
        status, result, _ = request(server, gui, "POST", "/api/jobs", {"kind": "retry", "user_id": "account-a"})
        assert status == 200, result
        assert context.process.args[3] == ["contact-a"]


def group_config():
    raw = sample_config()
    raw['users'][0]['contacts'].append({'id': 'group-a', 'name': '待选择的群', 'kind': 'group'})
    return raw


def test_switching_contact_kind_clears_binding_without_overwriting_other_contacts(tmp_path):
    with running_server(tmp_path, group_config()) as (gui, _, server, _):
        before = config_to_dict(load_config(gui.config_path))
        contacts = before['users'][0]['contacts']
        contacts[0].update(kind='group', identity='forged-group')
        status, result, _ = request(server, gui, 'POST', '/api/users/account-a', {'contacts': contacts})
        assert status == 200, result
        saved = load_config(gui.config_path)
        changed = saved.user('account-a').contacts[0]
        assert changed.id == 'contact-a' and changed.kind == 'group'
        assert changed.identity == '' and changed.profile_url == ''
        assert saved.user('account-a').contacts[1].id == 'group-a'
        assert config_to_dict(saved)['users'][1] == before['users'][1]
        contacts = config_to_dict(saved)['users'][0]['contacts']
        contacts[0].update(kind='direct', profile_url='https://www.douyin.com/user/new-target')
        status, result, _ = request(server, gui, 'POST', '/api/users/account-a', {'contacts': contacts})
        assert status == 200, result
        restored = load_config(gui.config_path).user('account-a').contacts[0]
        assert restored.identity == '' and restored.profile_url == 'https://www.douyin.com/user/new-target'


def write_cache(gui, user_id, rows, synced_at="2026-11-20T10:00:00+08:00"):
    config = load_config(gui.config_path)
    path = config.data_dir / "conversations" / f"{user_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"synced_at": synced_at, "conversations": rows}, ensure_ascii=False), encoding="utf-8")


def cache_rows():
    from douyinfire.identities import group_identity
    return [
        {"kind": "direct", "identity": "target-a", "name": "好友新名字", "spark": 30, "time": "昨天"},
        {"kind": "direct", "identity": "new-b", "name": "新朋友", "spark": None, "time": "10:01"},
        {"kind": "direct", "identity": "identity-a", "name": "我自己", "spark": None, "time": ""},
        {"kind": "group", "identity": group_identity("9000000000000000001"), "name": "合成群", "spark": None, "time": ""},
    ]


def test_conversations_merge_synced_list_with_saved_settings(tmp_path):
    with running_server(tmp_path, sample_config()) as (gui, _, server, _):
        status, empty, _ = request(server, gui, "GET", "/api/conversations?user_id=account-a")
        assert status == 200 and empty["synced_at"] == ""
        assert [(i["identity"], i["synced"]) for i in empty["items"]] == [("target-a", False)]
        write_cache(gui, "account-a", cache_rows())
        status, result, _ = request(server, gui, "GET", "/api/conversations?user_id=account-a")
        items = {i["identity"]: i for i in result["items"]}
        assert "identity-a" not in items and len(items) == 3
        assert items["target-a"]["contact_id"] == "contact-a" and items["target-a"]["enabled"]
        assert items["target-a"]["message"] == "特定问候" and items["target-a"]["name"] == "好友新名字"
        assert items["new-b"]["contact_id"] == "" and not items["new-b"]["enabled"]
        status, _, _ = request(server, gui, "GET", "/api/conversations?user_id=missing")
        assert status == 404


def test_toggle_and_message_take_effect_immediately_even_while_running(tmp_path):
    with running_server(tmp_path, sample_config()) as (gui, manager, server, _):
        manager.running = True
        target = {"kind": "direct", "identity": "new-b", "name": "新朋友"}
        status, result, _ = request(server, gui, "POST", "/api/conversations/update",
                                    {"user_id": "account-a", "targets": [target], "enabled": True})
        assert status == 200
        contact = load_config(gui.config_path).user("account-a").contacts[-1]
        assert contact.id == result["contact_ids"][0] and contact.enabled
        assert contact.identity == "new-b" and contact.name == "新朋友"
        assert contact.profile_url == "https://www.douyin.com/user/new-b"
        status, _, _ = request(server, gui, "POST", "/api/conversations/update",
                               {"user_id": "account-a", "targets": [target], "message": "  专属的话 "})
        user = load_config(gui.config_path).user("account-a")
        assert status == 200 and len(user.contacts) == 2
        assert user.contacts[-1].message == "专属的话" and user.contacts[-1].enabled
        assert user.contacts[0].identity == "target-a" and user.contacts[0].message == "特定问候"
        assert manager.started == []


@pytest.mark.parametrize("payload", [
    {"targets": [{"kind": "direct", "identity": "new-b"}], "enabled": "yes"},
    {"targets": [{"kind": "direct", "identity": "new-b"}]},
    {"targets": [{"kind": "direct", "identity": "identity-a"}], "enabled": True},
    {"targets": [{"kind": "group", "identity": "not-a-group"}], "enabled": True},
    {"targets": [], "enabled": True},
    {"targets": ["new-b"], "enabled": True},
    {"targets": [{"kind": "direct", "identity": "new-b"}], "message": "x" * 1001},
])
def test_invalid_conversation_updates_change_nothing(tmp_path, payload):
    with running_server(tmp_path, sample_config()) as (gui, _, server, _):
        before = gui.config_path.read_bytes()
        status, result, _ = request(server, gui, "POST", "/api/conversations/update", {"user_id": "account-a", **payload})
        assert status == 400 and result["error"]
        assert gui.config_path.read_bytes() == before


def test_run_on_selected_targets_saves_them_and_passes_exact_ids(tmp_path):
    with running_server(tmp_path, sample_config()) as (gui, manager, server, _):
        targets = [{"kind": "direct", "identity": "target-a"}, {"kind": "direct", "identity": "new-c", "name": "C"}]
        url = "https://www.douyin.com/video/7709696442335644943"
        status, result, _ = request(server, gui, "POST", "/api/jobs", {"kind": "run", "user_id": "account-a",
                                                                       "targets": targets, "payload": {"video_url": url}})
        assert status == 200, result
        user = load_config(gui.config_path).user("account-a")
        new = next(c for c in user.contacts if c.identity == "new-c")
        assert not new.enabled  # selecting for one send does not turn on the daily job
        assert manager.started[0]["contact_ids"] == ["contact-a", new.id]
        assert manager.started[0]["payload"] == {"video_url": url}
        manager.running = False
        status, _, _ = request(server, gui, "POST", "/api/jobs", {"kind": "sync", "user_id": "account-a", "targets": targets})
        assert status == 400 and len(manager.started) == 1


def test_session_endpoint_lets_an_old_page_recover_its_token(tmp_path):
    with running_server(tmp_path) as (gui, _, server, _):
        status, result, _ = request(server, gui, "GET", "/api/session")
        assert status == 200 and result == {"csrf": gui.csrf_token}
        status, _, _ = request(server, gui, "GET", "/api/session", headers={"Host": "attacker.test"})
        assert status == 403


def test_html_has_no_unfilled_placeholders_or_inline_handlers(tmp_path):
    with running_server(tmp_path) as (gui, _, server, _):
        status, html, headers = request(server, gui, "GET", "/")
        assert status == 200
        assert "__CSRF_TOKEN__" not in html and "__CSP_NONCE__" not in html
        assert " onclick=" not in html and " onchange=" not in html
        assert "'unsafe-inline'" not in headers["Content-Security-Policy"].split("script-src")[-1].split(";")[0]


def test_real_html_lists_toggles_and_sends_with_confirmation(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    with running_server(tmp_path, sample_config()) as (gui, manager, server, _), playwright.sync_playwright() as p:
        write_cache(gui, "account-a", cache_rows())
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{server.server_port}")
        playwright.expect(page.locator("#list .row")).to_have_count(3)
        row = page.locator("#list .row", has_text="新朋友")
        row.locator(".switch").click()
        deadline = __import__("time").monotonic() + 5
        while __import__("time").monotonic() < deadline:
            contacts = load_config(gui.config_path).user("account-a").contacts
            if any(c.identity == "new-b" and c.enabled for c in contacts):
                break
            page.wait_for_timeout(50)
        assert any(c.identity == "new-b" and c.enabled for c in load_config(gui.config_path).user("account-a").contacts)
        page.locator("#q").fill("合成")
        playwright.expect(page.locator("#list .row")).to_have_count(1)
        page.locator("#q").fill("")
        page.locator("#sendOn").click()
        playwright.expect(page.locator("#confirm")).to_be_visible()
        page.locator("#cfYes").click()
        page.wait_for_function("() => true")
        deadline = __import__("time").monotonic() + 5
        while not manager.started and __import__("time").monotonic() < deadline:
            page.wait_for_timeout(50)
        assert manager.started and manager.started[0]["kind"] == "run"
        assert manager.started[0]["user_id"] == "account-a"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert errors == []
        browser.close()
