from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Callable, Protocol
from urllib.parse import parse_qs, unquote, urljoin, urlsplit, urlunsplit

from .config import BrowserConfig, TimeoutsConfig
from .identities import group_conversation_id, group_identity

# The real signed-in headless session reached /jingxuan; the bare root routed
# the same profile to a verification interstitial. Use the observed entry route.
DOUYIN_URL = "https://www.douyin.com/jingxuan"
# All sending happens inside the web chat page; it loads every conversation in a
# virtualized list and opens a conversation in place (observed 2026-11-20).
CHAT_URL = "https://www.douyin.com/chat"
PRE_SUBMIT_ATTEMPTS = 3
# A /chat load that stalls rarely recovers on its own, while a fresh load usually
# shows the list within ~15s (observed 2026-11-20); reload early instead of waiting.
CHAT_ATTEMPTS = 4
CHAT_READY_SECONDS = 30
_PROFILE_HOSTS = frozenset({"www.douyin.com", "douyin.com"})
_CONTACT_HOSTS = _PROFILE_HOSTS | {"v.douyin.com"}
_IDENTITY = re.compile(r"[A-Za-z0-9_-]{1,256}\Z")
# Requests that never need the Python navigation guard: Douyin's own pages (always
# allowed) and its IM/CDN/telemetry hosts. Routing those through Python made the
# IM SDK's hundreds of startup requests crawl (chat list took ~45s, observed
# 2026-11-20). The regex is matched inside the browser driver, so excluded
# requests never round-trip; any top-level jump is still caught by _check_navigation.
_GUARDED_REQUESTS = re.compile(
    r"^(?!https://(?:(?:www\.|v\.|imapi\.)?douyin\.com"
    r"|[a-z0-9.-]+\.(?:douyinpic|douyinvod|douyinstatic|zijieapi|bytedance|byteimg|snssdk|amemv|pstatp|bytescm|ibytedtos|bytetos|bytegoofy)\.com"
    r")(?::443)?[/?#])"
)


class BrowserError(RuntimeError):
    """An operation failed before a message could be submitted."""


class BrowserInterrupted(BrowserError):
    """The user interrupted an operation before submission."""


class LoginRequired(BrowserError):
    """The saved profile needs the user's attention."""


class UnsupportedPage(BrowserError):
    """The observed page cannot provide the required identity or receipt."""


class SendUncertain(BrowserError):
    """Submission may have happened; do not retry automatically."""


class SendRejected(BrowserError):
    """The platform explicitly refused the message; nothing was delivered."""


class DraftPresent(BrowserError):
    """The conversation already holds a draft we must not overwrite."""


class TargetMissing(BrowserError):
    """The target conversation or share recipient does not exist on the page."""


class PageAdapter(Protocol):
    """Page observations and actions, separated from submission bookkeeping.

    Observations must come from the rendered website, not display-name guesses.
    read_account returns None only when the page is still waiting for login.
    confirm_message returns a durable platform receipt or None while pending.
    Implementations must never submit from any method except trigger_send.
    """

    def read_account(self, page: Any) -> dict[str, str] | None: ...
    def session_account(self, page: Any) -> dict[str, str] | None: ...
    def chat_ready(self, page: Any) -> bool: ...
    def scan_conversations(self, page: Any) -> list[dict[str, Any]]: ...
    def select_conversation(self, page: Any, kind: str, identity: str) -> None: ...
    def conversation_identity(self, page: Any) -> str: ...
    def prepare_message(self, page: Any, message: str) -> None: ...
    def message_snapshot(self, page: Any) -> set[str]: ...
    def trigger_send(self, page: Any) -> None: ...
    def confirm_message(self, page: Any, before: Any, message: str, identity: str) -> dict[str, str] | None: ...


class DouyinDOMAdapter:
    """Conservative production adapter; unfamiliar pages fail before sending.

    These paths were observed on the signed-in website. Read only the necessary
    fields attached to specific rendered nodes; never inspect a global store,
    invoke an internal API, or identify a conversation from its display name.
    Historical receipts establish a schema, not a live-send acceptance test.
    """

    # /chat page layout (observed 2026-11-20): the right panel holds the header,
    # the message list and the input; the left panel holds the conversation list.
    _DIALOG = ".componentsRightPanelwrapper"
    _HEADER = _DIALOG + " .RightPanelHeaderuser"
    _SEND_BUTTON = _DIALOG + " [data-e2e='msg-input'] .e2e-send-msg-btn"
    _CONV_SCAN = r"""(want) => {
        const w = document.querySelector('.conversationConversationListwrapper');
        if (!w) return null;
        document.querySelectorAll('[data-df-conv]').forEach(e => e.removeAttribute('data-df-conv'));
        const rows = []; let marked = 0;
        for (const e of w.querySelectorAll("[data-e2e='conversation-item']")) {
            const key = Object.keys(e).find(k => k.startsWith('__reactProps'));
            const c = e[key]?.children?.[0]?.props?.children?.props?.conversation;
            if (!c) { rows.push(null); continue; }
            const id = typeof c.id === 'string' ? c.id : (typeof c.id === 'number' && Number.isSafeInteger(c.id) ? String(c.id) : null);
            const direct = typeof c.toParticipantSecUserId === 'string' ? c.toParticipantSecUserId : '';
            const names = e.querySelectorAll('.conversationConversationItemtitle');
            // Rendered lines: name, [spark days], time, preview, [unread].
            const lines = (e.innerText || '').split('\n').map(s => s.trim()).filter(Boolean);
            const spark = lines.length >= 3 && /^[0-9]{1,5}$/.test(lines[1]) ? Number(lines[1]) : null;
            rows.push({type: c.type, id, direct_id: direct,
                       name: names.length === 1 ? names[0].innerText.trim() : null,
                       spark, time: lines[spark === null ? 1 : 2] || ''});
            if (want && c.type === want.type && (want.type === 1 ? direct === want.id : id === want.id)) {
                e.setAttribute('data-df-conv', '1'); marked++;
            }
        }
        return {rows, marked, top: w.scrollTop, height: w.clientHeight, total: w.scrollHeight};
    }"""
    _CONV_SCROLL = """(y) => {
        const w = document.querySelector('.conversationConversationListwrapper');
        if (w) w.scrollTop = y;
    }"""
    _EDITOR = _DIALOG + " [data-e2e='msg-input'] [contenteditable='true'][data-slate-editor]"
    _EDITOR_TEXT = """element => {
        // innerText adds an extra newline for Chromium's <div><br></div>.
        // Preserve each logical block/BR so blank lines and emoji stay exact.
        function read(node) {
            if (node.nodeType === Node.TEXT_NODE) return node.nodeValue.replace(/\\uFEFF/g, '');
            if (node.nodeType !== Node.ELEMENT_NODE) return '';
            if (node.hasAttribute('data-slate-zero-width') && /^[\\uFEFF\\u200B]*$/.test(node.textContent || '')) return '';
            // Observed live editor: ace-line ends with this dedicated empty
            // leaf even after input. Its ZWSP is a caret sentinel, not text.
            // Never trim zero-width characters from an ordinary text leaf.
            if (node.matches('span[data-string="true"][data-enter="true"][data-leaf="true"]')
                && node.parentElement?.matches('.ace-line[data-node="true"]')
                && node.childElementCount === 0 && /^[\\uFEFF\\u200B]+$/.test(node.textContent || '')) return '';
            if (node.tagName === 'BR') return '\\n';
            let result = '', previousBlock = false;
            for (const [index, child] of [...node.childNodes].entries()) {
                const block = child.nodeType === Node.ELEMENT_NODE && ['DIV', 'P'].includes(child.tagName);
                if (index > 0 && (block || previousBlock)) result += '\\n';
                let value = read(child);
                if (block && value === '\\n') value = '';
                result += value;
                previousBlock = block;
            }
            return result;
        }
        return read(element);
    }"""
    _HEADER_TARGET = """e => {
        const key = Object.keys(e).find(k => k.startsWith('__reactProps'));
        const c = e[key]?.children?.[0]?.props?.conversation;
        if (!c) return null;
        return {type: c.type, id: c.id, direct_id: c.toParticipantSecUserId};
    }"""
    _MESSAGES = """elements => elements.map(e => {
        const key = Object.keys(e).find(k => k.startsWith('__reactProps'));
        // Douyin removed one wrapper level (observed 2026-11-20); keep the older path as a fallback.
        const inner = e[key]?.children?.[1]?.props?.children?.[0]?.props;
        const m = inner?.message ?? inner?.children?.[1]?.props?.message;
        if (!m) return null;
        const contents = e.querySelectorAll('[data-e2e="msg-item-content"]');
        return {
            server_id: typeof m.serverId === 'string' ? m.serverId : null,
            client_id: typeof m.clientId === 'string' ? m.clientId : null,
            server_status: typeof m.serverStatus === 'number' ? m.serverStatus : null,
            from_me: typeof m.isFromMe === 'boolean' ? m.isFromMe : null,
            sender: typeof m.secSender === 'string' ? m.secSender : null,
            conversation_id: typeof m.conversationId === 'string' ? m.conversationId : null,
            conversation_type: typeof m.conversationType === 'number' ? m.conversationType : null,
            created_at: m.createdAt instanceof Date ? m.createdAt.getTime() : null,
            text: contents.length === 1 ? contents[0].innerText : null,
            // Shared video/post cards carry the item id at the top level of parsedContent.
            // Text replies keep it nested under related_share_video and must not match.
            item_id: (() => {
                const v = m.parsedContent && typeof m.parsedContent === 'object' ? m.parsedContent.itemId : null;
                if (typeof v === 'string' && /^[0-9]{6,32}$/.test(v)) return v;
                if (typeof v === 'number' && Number.isSafeInteger(v)) return String(v);
                return null;
            })()
        };
    })"""

    def __init__(self, check_interrupted: Callable[[], None] | None = None, expected_account_id: str = "") -> None:
        self._check_interrupted = check_interrupted or (lambda: None)
        self.expected_account_id = expected_account_id
        self._own_page: Any = None
        self._own_page_url = ""
        self._snapshot_page: Any = None
        self._snapshot_identity = ""
        self._snapshot_account = ""
        self._snapshot_ids: set[str] = set()
        self._snapshot_clients: set[str] = set()
        self._prepared_page: Any = None
        self._prepared_message = ""
        self._triggered_at: float | None = None

    def _wait(self, page: Any, observe: Callable[[], Any], seconds: float = 15, required: bool = True) -> Any:
        deadline = time.monotonic() + seconds
        while True:
            self._check_interrupted()
            if _verification_required(page):
                raise LoginRequired("抖音要求人工验证，请从网页重新打开登录窗口。")
            result = observe()
            if result:
                return result
            if time.monotonic() >= deadline:
                if not required:
                    return None
                raise UnsupportedPage("会话页面尚未就绪或页面结构已变化，已停止发送。")
            page.wait_for_timeout(200)

    def read_account(self, page: Any) -> dict[str, str] | None:
        if not _allowed_navigation_url(page.url) or urlsplit(page.url).hostname not in _PROFILE_HOSTS:
            raise UnsupportedPage("当前页面不是可核验的抖音账号页面。")
        # Observed on the signed-in site: /user/self navigation + the document's
        # RENDER_DATA.app.user (isLogin, statusCode, info.secUid, info.nickname).
        # Never substitute a feed author's profile, nickname or avatar for this.
        account = self._rendered_account(page)
        if page is not self._own_page or page.url != self._own_page_url:
            self._own_page = None
            entries = []
            links = page.locator("a[href]")
            for index in range(min(links.count(), 500)):
                link = links.nth(index)
                if not link.is_visible():
                    continue
                href = link.get_attribute("href", timeout=1000) or ""
                target = urljoin(page.url, href)
                try:
                    parts = urlsplit(target)
                except ValueError:
                    continue
                if _allowed_navigation_url(target) and parts.hostname in _PROFILE_HOSTS and parts.path.rstrip("/") == "/user/self":
                    # The real site renders the same self-profile entry in the
                    # sidebar, avatar menu and history tabs with different query
                    # parameters. They all identify the same signed-in profile.
                    entries.append("https://www.douyin.com/user/self")
            if len(set(entries)) > 1:
                raise UnsupportedPage("页面出现多个不同的个人主页入口，无法可靠核对账号。")
            if not entries:
                if account is None:
                    return None
                if _one_visible(page.get_by_role("button", name="登录", exact=True)) is not None:
                    return None
                raise UnsupportedPage("页面没有可核验的本人主页入口，暂时无法绑定登录账号。")
            if account:
                return self._record_account(account)
            # Login can update the live page without replacing its initial SSR
            # document. Following the observed self entry obtains a fresh one.
            page.goto(entries[0], wait_until="domcontentloaded", timeout=10_000)
            if not _allowed_navigation_url(page.url):
                raise LoginRequired("个人主页跳转异常，请在登录窗口重新登录。")
            if _verification_required(page):
                return None
            self._own_page = page
            self._own_page_url = page.url
            account = self._rendered_account(page)
        if account is False:
            raise UnsupportedPage("页面缺少已验证格式的稳定账号标识，登录态尚未绑定。")
        return self._record_account(account) if account else None

    def _record_account(self, account: dict[str, str]) -> dict[str, str]:
        if self.expected_account_id and account["identity"] != self.expected_account_id:
            raise LoginRequired("当前账号与本次已核对的账号不一致，请重新登录正确账号。")
        self.expected_account_id = account["identity"]
        return account

    @staticmethod
    def _rendered_account(page: Any) -> dict[str, str] | None | bool:
        scripts = page.locator("script#RENDER_DATA[type='application/json']")
        if scripts.count() != 1:
            return False
        raw = scripts.nth(0).text_content(timeout=1000) or ""
        if not raw or len(raw) > 4_000_000:
            return False
        try:
            data = json.loads(unquote(raw))
            user = data["app"]["user"]
            if user.get("isLogin") is False:
                return None
            if user.get("isLogin") is not True or type(user.get("statusCode")) is not int or user["statusCode"] != 0:
                return False
            info = user["info"]
            identity, name = info["secUid"], info["nickname"]
            if not isinstance(identity, str) or not _IDENTITY.fullmatch(identity) or not isinstance(name, str) or not name.strip():
                return False
            return {"identity": identity, "name": name.strip()}
        except (KeyError, TypeError, ValueError, AttributeError):
            return False

    def session_account(self, page: Any) -> dict[str, str] | None:
        """Signed-in account from the current document; None while still loading."""
        account = self._rendered_account(page)
        if account is None:
            raise LoginRequired("抖音登录已失效，请在网页上点「登录」重新登录。")
        if account is False:
            return None
        return self._record_account(account)

    def _current_account_identity(self, page: Any) -> str:
        account = self._rendered_account(page)
        if not account:
            raise LoginRequired("无法核对当前账号，请重新登录。")
        return self._record_account(account)["identity"]

    def _scan(self, page: Any, want: dict[str, Any] | None = None) -> dict[str, Any] | None:
        result = page.evaluate(self._CONV_SCAN, want)
        if result is None:
            return None
        if (
            not isinstance(result, dict) or not isinstance(result.get("rows"), list) or len(result["rows"]) > 500
            or any(type(result.get(key)) not in (int, float) for key in ("marked", "top", "height", "total"))
        ):
            raise UnsupportedPage("会话列表结构已变化，已停止操作。")
        return result

    def chat_ready(self, page: Any) -> bool:
        result = self._scan(page)
        return bool(result and any(isinstance(row, dict) for row in result["rows"]))

    def _scroll_list(self, page: Any, top: float) -> None:
        self._check_interrupted()
        page.evaluate(self._CONV_SCROLL, max(0, int(top)))

    def _walk_list(self, page: Any, want: dict[str, Any] | None, visit: Callable[[dict[str, Any]], bool]) -> bool:
        """Scroll the virtualized list from the top; stop when visit returns True or at the end."""
        self._wait(page, lambda: self.chat_ready(page), seconds=60)
        self._scroll_list(page, 0)
        page.wait_for_timeout(300)
        for _ in range(500):
            self._check_interrupted()
            result = self._scan(page, want)
            if result is None:
                raise UnsupportedPage("会话列表已消失，已停止操作。")
            if visit(result):
                return True
            if result["top"] + result["height"] >= result["total"] - 2:
                # Older conversations load when the end is reached.
                page.wait_for_timeout(1500)
                again = self._scan(page, want)
                if again is None:
                    raise UnsupportedPage("会话列表已消失，已停止操作。")
                if visit(again):
                    return True
                if again["total"] <= result["total"]:
                    return False
            self._scroll_list(page, result["top"] + max(150, int(result["height"] * 0.7)))
            page.wait_for_timeout(350)
        raise UnsupportedPage("会话列表过长，无法完整读取。")

    @staticmethod
    def _candidate(row: Any, account_id: str) -> dict[str, Any] | None:
        if not isinstance(row, dict) or type(row.get("type")) is not int:
            return None
        name = row.get("name") if isinstance(row.get("name"), str) else ""
        spark = row.get("spark") if type(row.get("spark")) is int and 0 <= row["spark"] < 100000 else None
        when = row.get("time") if isinstance(row.get("time"), str) else ""
        if row["type"] == 2:
            try:
                identity = group_identity(row.get("id"))
            except (ValueError, TypeError):
                return None
            kind = "group"
        elif row["type"] == 1:
            identity = row.get("direct_id")
            if not isinstance(identity, str) or not _IDENTITY.fullmatch(identity) or identity in {account_id, "self", "me"}:
                return None
            kind = "direct"
        else:
            return None
        return {"kind": kind, "identity": identity, "name": name.strip()[:80], "spark": spark, "time": when.strip()[:20]}

    def scan_conversations(self, page: Any) -> list[dict[str, Any]]:
        account_id = self._current_account_identity(page)
        found: dict[str, dict[str, Any]] = {}

        def visit(result: dict[str, Any]) -> bool:
            for row in result["rows"]:
                candidate = self._candidate(row, account_id)
                if candidate is None:
                    continue
                previous = found.get(candidate["identity"])
                if previous is None or (not previous["name"] and candidate["name"]):
                    found[candidate["identity"]] = candidate
            if len(found) > 2000:
                raise UnsupportedPage("会话数量超出可处理范围。")
            return False

        self._walk_list(page, None, visit)
        self._scroll_list(page, 0)
        return list(found.values())

    def select_conversation(self, page: Any, kind: str, identity: str) -> None:
        _validate_target_identity(kind, identity)
        want = {"type": 1, "id": identity} if kind == "direct" else {"type": 2, "id": group_conversation_id(identity)}
        if self._header_identity(page) == identity and _one_visible(page.locator(self._EDITOR)) is not None:
            return

        def visit(result: dict[str, Any]) -> bool:
            if result["marked"] > 1:
                raise UnsupportedPage("会话列表出现重复的会话身份，已停止操作。")
            return result["marked"] == 1

        if not self._walk_list(page, want, visit):
            raise TargetMissing("抖音会话列表里找不到这个会话，可能已被删除或隐藏，请重新同步会话。")
        item = page.locator("[data-df-conv]")
        if item.count() != 1:
            raise UnsupportedPage("会话列表发生变化，已停止操作。")
        self._check_interrupted()
        item.click(timeout=3000)

        def ready() -> bool:
            return self._header_identity(page) == identity and _one_visible(page.locator(self._EDITOR)) is not None

        if not self._wait(page, ready, seconds=20, required=False):
            observed = self._header_identity(page)
            if observed and observed != identity:
                raise BrowserError("打开的会话与目标不一致，已停止操作。")
            raise UnsupportedPage("会话没有打开，已停止操作。")

    def _header_identity(self, page: Any) -> str:
        try:
            return self.conversation_identity(page)
        except UnsupportedPage:
            return ""

    def conversation_identity(self, page: Any) -> str:
        header = _one_visible(page.locator(self._HEADER))
        target = header.evaluate(self._HEADER_TARGET) if header is not None else None
        if not isinstance(target, dict) or type(target.get("type")) is not int:
            raise UnsupportedPage("当前会话没有可核对的稳定身份，已停止发送。")
        if target["type"] == 2:
            try:
                return group_identity(target.get("id"))
            except (ValueError, TypeError) as exc:
                raise UnsupportedPage("群聊头部缺少可靠的会话标识，已停止发送。") from exc
        identity = target.get("direct_id") if target["type"] == 1 else None
        if not isinstance(identity, str) or not _IDENTITY.fullmatch(identity):
            raise UnsupportedPage("当前会话没有可核对的稳定身份，已停止发送。")
        return identity

    def prepare_message(self, page: Any, message: str) -> None:
        editor = _one_visible(page.locator(self._EDITOR))
        if editor is None:
            raise UnsupportedPage("当前会话没有唯一的消息输入框，已停止发送。")
        existing = self._editor_text(editor)
        expected = message.replace("\r\n", "\n").strip("\n")
        if existing:
            raise DraftPresent("会话中已有未发送的草稿，请先在抖音处理草稿，避免覆盖。")
        editor.fill(message, timeout=1500)
        actual = self._editor_text(editor)
        if actual != expected:
            raise BrowserError("输入内容未能与待发消息一致，已停止发送。")
        self._prepared_page, self._prepared_message = page, expected

    def discard_prepared(self, page: Any) -> None:
        """Only remove this attempt's unchanged draft before the send boundary."""
        if page is not self._prepared_page or page is not self._snapshot_page or self._triggered_at is not None:
            return
        if self.conversation_identity(page) != self._snapshot_identity:
            return
        account = self._rendered_account(page)
        if not account or account["identity"] != self._snapshot_account:
            return
        editor = _one_visible(page.locator(self._EDITOR))
        if editor is not None and self._editor_text(editor) == self._prepared_message:
            # The live controlled editor ignored fill("") but accepted ordinary
            # Select All + Backspace. Never use Enter or its internal handlers.
            editor.press("ControlOrMeta+A", timeout=1500)
            account = self._rendered_account(page)
            if (
                self.conversation_identity(page) != self._snapshot_identity
                or not account or account["identity"] != self._snapshot_account
                or self._editor_text(editor) != self._prepared_message
            ):
                return
            editor.press("Backspace", timeout=1500)
            deadline = time.monotonic() + 1.5
            while self._editor_text(editor):
                if time.monotonic() >= deadline:
                    raise BrowserError("本次未发送的草稿未能清空，请在抖音核对并处理。")
                # Cleanup also runs after cancellation; finish this bounded,
                # non-submitting check without performing another deletion.
                page.wait_for_timeout(100)
        self._prepared_page, self._prepared_message = None, ""

    @staticmethod
    def _editor_text(editor: Any) -> str:
        result = editor.evaluate(DouyinDOMAdapter._EDITOR_TEXT)
        if not isinstance(result, str):
            raise UnsupportedPage("输入框的文本结构无法可靠读取，已停止发送。")
        return result.replace("\r\n", "\n").strip("\n")

    def _messages(self, page: Any) -> list[dict[str, Any]]:
        rows = page.locator(self._DIALOG + " .messageMessageBoxmessageBox").evaluate_all(self._MESSAGES)
        if not isinstance(rows, list) or any(
            not isinstance(row, dict) or not isinstance(row.get("client_id"), str)
            or not row["client_id"] or not isinstance(row.get("server_id"), str)
            or type(row.get("from_me")) is not bool or not isinstance(row.get("sender"), str)
            or type(row.get("server_status")) is not int
            or type(row.get("created_at")) not in (int, float)
            for row in rows
        ):
            raise UnsupportedPage("页面消息结构已变化，无法可靠读取发送回执。")
        return rows

    def message_snapshot(self, page: Any) -> set[str]:
        identity = self.conversation_identity(page)
        account = self._rendered_account(page)
        if not account:
            raise LoginRequired("消息准备前无法核对本人身份，请重新登录。")
        self._record_account(account)
        rows = self._messages(page)
        if identity.startswith("group:"):
            raw_id = group_conversation_id(identity)
            if any(row.get("conversation_id") != raw_id or type(row.get("conversation_type")) is not int or row["conversation_type"] != 2 for row in rows):
                raise UnsupportedPage("消息列表与当前群聊身份不一致，已停止发送。")
        self._snapshot_page, self._snapshot_identity = page, identity
        self._snapshot_account = account["identity"]
        self._snapshot_ids = {row["server_id"] for row in rows if re.fullmatch(r"[1-9][0-9]*", row["server_id"])}
        self._snapshot_clients = {row["client_id"] for row in rows}
        self._prepared_page, self._prepared_message = None, ""
        self._triggered_at = None
        return set(self._snapshot_ids)

    def trigger_send(self, page: Any) -> None:
        if page is not self._snapshot_page or page is not self._prepared_page:
            raise BrowserError("消息准备状态已失效，已停止发送。")
        if self.conversation_identity(page) != self._snapshot_identity:
            raise BrowserError("发送前聊天对象发生变化，已停止发送。")
        account = self._rendered_account(page)
        if not account or account["identity"] != self._snapshot_account:
            raise LoginRequired("发送前登录账号发生变化，已停止发送。")
        editor = _one_visible(page.locator(self._EDITOR))
        if editor is None or self._editor_text(editor) != self._prepared_message:
            raise BrowserError("发送前消息内容发生变化，已停止发送。")
        button = _one_visible(page.locator(self._SEND_BUTTON))
        if button is None or button.get_attribute("aria-disabled", timeout=1000) == "true":
            raise BrowserError("当前会话没有可用的发送按钮。")
        self._check_interrupted()
        self._triggered_at = time.time() * 1000
        button.click(timeout=1500)

    def confirm_message(self, page: Any, before: Any, message: str, identity: str) -> dict[str, str] | None:
        if page is not self._snapshot_page or identity != self._snapshot_identity or before != self._snapshot_ids or self._triggered_at is None:
            raise UnsupportedPage("本次发送缺少可靠的基准记录，结果待核实。")
        if self.conversation_identity(page) != identity:
            raise UnsupportedPage("会话身份发生变化，结果待核实。")
        account = self._rendered_account(page)
        if not account or account["identity"] != self._snapshot_account:
            raise LoginRequired("发送后无法重新核对本人身份，结果待核实。")
        matches = []
        expected = message.replace("\r\n", "\n").strip("\n")
        group_id = group_conversation_id(identity) if identity.startswith("group:") else None
        for row in self._messages(page):
            text = row.get("text")
            if (
                re.fullmatch(r"[1-9][0-9]*", row["server_id"])
                and row["server_id"] not in before
                and row["client_id"] not in self._snapshot_clients
                and row["server_status"] == 0
                and row["from_me"] is True and row["sender"] == account["identity"]
                and (group_id is None or (row.get("conversation_id") == group_id and type(row.get("conversation_type")) is int and row["conversation_type"] == 2))
                # A previously unmounted historical duplicate must never pass.
                # Round down only to account for server timestamp precision.
                and int(self._triggered_at // 1000) * 1000 <= row["created_at"] <= time.time() * 1000 + 1000
                and isinstance(text, str) and text.replace("\r\n", "\n").strip("\n") == expected
            ):
                matches.append(row)
        if len(matches) > 1:
            raise UnsupportedPage("出现多个符合条件的发送回执，结果待核实。")
        if not matches:
            return None
        return {"status": "confirmed", "identity": identity, "message_id": matches[0]["server_id"],
                "evidence": "new serverId/clientId; own sender; exact rendered text; current createdAt; serverStatus=0"}


    # Observed 2026-11-20 on a video detail page: hovering the share entry opens
    # a "分享给朋友" panel; each friend row's React props carry `user` with
    # type "1" (sec_uid) or type "2" (group conversationShortId) and its own 分享 button.
    _SHARE_ENTRY = "[data-e2e='video-share-icon-container']"
    _SHARE_ROWS = r"""() => {
        const visible = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
        const title = [...document.querySelectorAll('div,span')].find(e => visible(e) && e.children.length === 0 && e.textContent.trim() === '分享给朋友');
        if (!title) return null;
        let panel = title.parentElement;
        while (panel && !panel.querySelector('input')) panel = panel.parentElement;
        if (!panel) return null;
        document.querySelectorAll('[data-df-share],[data-df-share-search]').forEach(e => { e.removeAttribute('data-df-share'); e.removeAttribute('data-df-share-search'); });
        panel.querySelector('input').setAttribute('data-df-share-search', '1');
        const asId = v => typeof v === 'string' ? v : (typeof v === 'number' && Number.isSafeInteger(v) ? String(v) : '');
        const buttons = [...panel.querySelectorAll('div,span,button')].filter(e => visible(e) && e.children.length === 0 && e.textContent.trim() === '分享');
        const rows = buttons.map((button, index) => {
            let user = null;
            for (let el = button, up = 0; el && el !== panel && !user && up < 8; el = el.parentElement, up++) {
                const fk = Object.keys(el).find(k => k.startsWith('__reactFiber'));
                for (let f = fk && el[fk], d = 0; f && d < 12 && !user; f = f.return, d++) {
                    const u = f.memoizedProps && f.memoizedProps.user;
                    if (u && typeof u === 'object' && ['1', '2'].includes(String(u.type))) user = u;
                }
            }
            if (!user) return {index, type: ''};
            button.setAttribute('data-df-share', String(index));
            return {index, type: String(user.type), sec_uid: asId(user.sec_uid),
                    conversation_id: asId(user.conversationShortId),
                    nickname: typeof user.nickname === 'string' ? user.nickname : ''};
        });
        return {rows};
    }"""

    def share_entry_ready(self, page: Any) -> bool:
        return _one_visible(page.locator(self._SHARE_ENTRY)) is not None

    def open_share_panel(self, page: Any) -> None:
        entry = _one_visible(page.locator(self._SHARE_ENTRY))
        if entry is None:
            raise UnsupportedPage("视频页没有可用的分享入口，已停止分享。")
        self._check_interrupted()
        entry.hover(timeout=3000)

    def close_share_panel(self, page: Any) -> None:
        page.mouse.move(5, 5)

    def share_search_empty(self, page: Any) -> bool:
        return bool(page.evaluate("""() => {
            const box = document.querySelector('[data-df-share-search]');
            let panel = box;
            for (let i = 0; i < 8 && panel; i++) panel = panel.parentElement;
            return !!panel && /没有搜索到/.test(panel.innerText || '');
        }"""))

    def share_targets(self, page: Any) -> list[dict[str, str]] | None:
        result = page.evaluate(self._SHARE_ROWS)
        if result is None:
            return None
        rows = result.get("rows") if isinstance(result, dict) else None
        if not isinstance(rows, list) or len(rows) > 200 or not all(isinstance(r, dict) for r in rows):
            raise UnsupportedPage("分享面板结构已变化，已停止分享。")
        return rows

    def search_share_target(self, page: Any, keyword: str) -> None:
        box = _one_visible(page.locator("[data-df-share-search]"))
        if box is None:
            raise UnsupportedPage("分享面板没有搜索框，已停止分享。")
        self._check_interrupted()
        box.click(timeout=1500)
        box.fill("", timeout=1500)
        # The panel's search ignores programmatic fill; it reacts to typed keys,
        # and only queries the server after Enter (observed 2026-11-20).
        box.press_sequentially(keyword, delay=90, timeout=15000)
        page.wait_for_timeout(800)
        self._check_interrupted()
        box.press("Enter", timeout=1500)

    def share_done(self, page: Any, index: int) -> bool:
        # After a successful share the row's button turns into 捎句话 (observed 2026-11-20).
        try:
            texts = page.locator(f"[data-df-share='{int(index)}']").evaluate_all("els => els.map(e => (e.innerText || '').trim())")
        except Exception:
            return False
        return isinstance(texts, list) and any(isinstance(t, str) and t and t != "分享" for t in texts)

    def trigger_share(self, page: Any, index: int) -> None:
        if page is not self._snapshot_page:
            raise BrowserError("分享准备状态已失效，已停止分享。")
        button = _one_visible(page.locator(f"[data-df-share='{int(index)}']"))
        if button is None:
            raise BrowserError("分享按钮已变化，已停止分享。")
        self._check_interrupted()
        self._triggered_at = time.time() * 1000
        button.click(timeout=1500)

    def confirm_share(self, page: Any, before: Any, item_id: str, identity: str) -> dict[str, str] | None:
        if page is not self._snapshot_page or identity != self._snapshot_identity or before != self._snapshot_ids or self._triggered_at is None:
            raise UnsupportedPage("本次分享缺少可靠的基准记录，结果待核实。")
        if self.conversation_identity(page) != identity:
            raise UnsupportedPage("会话身份发生变化，结果待核实。")
        account = self._rendered_account(page)
        if not account or account["identity"] != self._snapshot_account:
            raise LoginRequired("分享后无法重新核对本人身份，结果待核实。")
        group_id = group_conversation_id(identity) if identity.startswith("group:") else None
        matches = [
            row for row in self._messages(page)
            if re.fullmatch(r"[1-9][0-9]*", row["server_id"])
            and row["server_id"] not in before
            and row["client_id"] not in self._snapshot_clients
            and row["server_status"] == 0
            and row["from_me"] is True and row["sender"] == account["identity"]
            and (group_id is None or (row.get("conversation_id") == group_id and type(row.get("conversation_type")) is int and row["conversation_type"] == 2))
            and int(self._triggered_at // 1000) * 1000 <= row["created_at"] <= time.time() * 1000 + 1000
            and row.get("item_id") == item_id
        ]
        if len(matches) > 1:
            raise UnsupportedPage("出现多个符合条件的分享回执，结果待核实。")
        if not matches:
            return None
        return {"status": "confirmed", "identity": identity, "message_id": matches[0]["server_id"],
                "evidence": f"new serverId/clientId; own sender; shared itemId={item_id}; current createdAt; serverStatus=0"}


class DouyinBrowser(AbstractContextManager["DouyinBrowser"]):
    def __init__(
        self,
        profile_dir: Path,
        screenshot_dir: Path,
        headless: bool = False,
        timeouts: TimeoutsConfig | None = None,
        browser_config: BrowserConfig | None = None,
        storage_state_path: Path | None = None,
        mode: str = "run",
        progress: Callable[[str, str, str], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
        expected_account_id: str = "",
        page_adapter: PageAdapter | None = None,
    ) -> None:
        self.profile_dir = Path(profile_dir)
        self.screenshot_dir = Path(screenshot_dir)
        self.timeouts = timeouts or TimeoutsConfig()
        self.browser_config = browser_config or BrowserConfig()
        # Compatibility only: login and run share the same persistent profile.
        # Cross-browser state exports are no longer a source of account identity.
        self.storage_state_path = storage_state_path or self.browser_config.storage_state_path
        self.mode = mode
        self.headless = mode != "login"
        self.progress = progress
        self.should_stop = should_stop
        self.expected_account_id = expected_account_id
        self.adapter = page_adapter or DouyinDOMAdapter(
            check_interrupted=self._check_interrupted, expected_account_id=expected_account_id,
        )
        self._playwright: Any = None
        self.browser: Any = None
        self.context: Any = None
        self.page: Any = None
        self._contact_navigation = False
        self._blocked_navigation = False
        self._chat_account: dict[str, str] | None = None
        # IM traffic seen by the page: the share panel silently drops clicks while
        # the IM SDK is still syncing (observed 2026-11-20), so shares wait for it.
        self._im_last_activity = 0.0
        self._im_sends: list[tuple[float, int]] = []

    def __enter__(self) -> "DouyinBrowser":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()

    def start(self) -> None:
        self._check_interrupted()
        if self.context is not None:
            raise BrowserError("浏览器已经打开。")
        try:
            self._start_playwright_persistent(headless=self.headless)
        except BaseException:
            # __exit__ is not invoked when __enter__ fails.
            self.close()
            raise

    def _start_playwright_persistent(self, headless: bool) -> None:
        sync_playwright = _load_sync_playwright()
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()
        self.context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(self.profile_dir),
            channel="chromium",
            headless=headless,
            viewport={"width": 1440, "height": 1000},
            timeout=30_000,
        )
        self.context.route(_GUARDED_REQUESTS, self._guard_navigation)
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.set_default_timeout(1500)
        self.page.set_default_navigation_timeout(15_000)
        self._watch_im(self.page)

    def _watch_im(self, page: Any) -> None:
        def on_request(request: Any) -> None:
            try:
                if urlsplit(request.url).hostname == "imapi.douyin.com":
                    self._im_last_activity = time.monotonic()
            except Exception:
                pass

        def on_response(response: Any) -> None:
            try:
                parts = urlsplit(response.url)
                if parts.hostname == "imapi.douyin.com" and parts.path == "/v1/message/send":
                    self._im_sends.append((time.monotonic(), int(response.status)))
            except Exception:
                pass

        page.on("request", on_request)
        page.on("response", on_response)

    def _wait_im_idle(self, quiet: float = 4.0, minimum: float = 5.0, limit: float = 50.0) -> None:
        started = time.monotonic()
        while True:
            now = time.monotonic()
            if now - started >= limit:
                logging.info("IM traffic did not settle within %ss; continuing", limit)
                return
            if now - started >= minimum and now - self._im_last_activity >= quiet:
                return
            self._pause(0.5)

    def _share_dispatched(self, page: Any, index: int, since: float) -> bool:
        if any(at >= since and status == 200 for at, status in self._im_sends):
            return True
        done = getattr(self.adapter, "share_done", None)
        return bool(done and done(page, index))

    def _guard_navigation(self, route: Any) -> None:
        request = route.request
        if self._contact_navigation and request.is_navigation_request() and request.frame.parent_frame is None:
            try:
                valid = _allowed_navigation_url(request.url)
            except (TypeError, ValueError):
                valid = False
            if not valid:
                self._blocked_navigation = True
                route.abort("blockedbyclient")
                return
        route.continue_()

    def close(self) -> None:
        # Attempt every cleanup even when a disconnected browser raises on close.
        for attribute, method in (("context", "close"), ("browser", "close"), ("_playwright", "stop")):
            resource = getattr(self, attribute)
            setattr(self, attribute, None)
            if resource is not None:
                try:
                    getattr(resource, method)()
                except Exception:
                    logging.warning("Browser cleanup failed for %s", attribute, exc_info=True)
        self.page = None

    def login(self, wait_seconds: int | None = 180) -> dict[str, str]:
        if self.mode != "login":
            raise BrowserError("请从网页点击登录，打开专用登录窗口。")
        self._goto(DOUYIN_URL)
        deadline = time.monotonic() + min(max(float(wait_seconds or 180), 1), 600)
        last_unsupported: UnsupportedPage | None = None
        while True:
            self._check_interrupted()
            if _verification_required(self._require_page()):
                account = None
                last_unsupported = None
            else:
                try:
                    account = self.adapter.read_account(self._require_page())
                except UnsupportedPage as exc:
                    # Keep the explicit login window available during hydration
                    # or while the user finishes logging in.
                    account = None
                    last_unsupported = exc
            if account:
                account = _validated_identity(account, "账号")
                self._check_account(account)
                # Chromium persists the entire account profile when it closes.
                # Never export an unauthenticated or unverified shared state file.
                return account
            if time.monotonic() >= deadline:
                if last_unsupported is not None:
                    raise last_unsupported
                raise LoginRequired("尚未确认登录成功，请重新打开登录窗口完成登录。")
            self._pause(min(0.25, deadline - time.monotonic()))

    def verify_session(self) -> dict[str, str]:
        """Open the web chat, check the signed-in account and wait for the conversation list."""
        return self.open_chat(force=True)

    def _check_account(self, account: dict[str, str]) -> None:
        if self.expected_account_id and account["identity"] != self.expected_account_id:
            raise LoginRequired("当前浏览器账号与已绑定账号不一致，请重新登录正确账号。")

    def _on_chat_page(self) -> bool:
        try:
            parts = urlsplit(self._require_page().url)
        except ValueError:
            return False
        return parts.hostname in _PROFILE_HOSTS and parts.path.rstrip("/") == "/chat"

    def open_chat(self, force: bool = False) -> dict[str, str]:
        page = self._require_page()
        if not force and self._chat_account and self._on_chat_page():
            return self._chat_account
        self._chat_account = None
        last: BaseException | None = None
        for attempt in range(CHAT_ATTEMPTS):
            self._contact_navigation = True
            self._blocked_navigation = False
            try:
                self._goto(CHAT_URL, timeout=45_000)
                self._check_login_gate()
                self._check_navigation()

                def observe_account() -> dict[str, str] | None:
                    self._check_login_gate()
                    return self.adapter.session_account(page)

                account = self._poll(observe_account, 30, retry_unsupported=True)
                if not account:
                    raise UnsupportedPage("抖音页面没有显示登录账号信息。")
                account = _validated_identity(account, "账号")
                self._check_account(account)
                if not self._poll(lambda: self.adapter.chat_ready(page), CHAT_READY_SECONDS, retry_unsupported=True):
                    raise UnsupportedPage(f"抖音私信列表 {CHAT_READY_SECONDS} 秒内没有加载出来。")
                self._check_navigation()
                self._chat_account = account
                return account
            except (BrowserInterrupted, LoginRequired):
                raise
            except Exception as exc:
                last = exc
                logging.info("Chat page not ready (attempt %s): %s", attempt + 1, exc)
                if attempt + 1 < CHAT_ATTEMPTS:
                    self._step_start("retry", f"私信页面未就绪，第 {attempt + 2} 次尝试")
        if isinstance(last, BrowserError):
            raise last
        raise BrowserError(f"无法打开抖音私信页面：{last}")

    def sync_conversations(self) -> dict[str, Any]:
        self._step_start("open_chat", "打开抖音私信")
        account = self.open_chat()
        self._step_done("open_chat", "打开抖音私信")
        self._step_start("sync", "读取全部会话")
        rows = self.adapter.scan_conversations(self._require_page())
        self._check_login_gate()
        self._check_navigation()
        if not isinstance(rows, list):
            raise UnsupportedPage("会话列表结构无法核对，请稍后重试。")
        result, seen = [], set()
        for row in rows:
            if not isinstance(row, dict) or row.get("kind") not in {"direct", "group"}:
                raise UnsupportedPage("会话列表结构无法核对，请稍后重试。")
            _validate_target_identity(row["kind"], row.get("identity", ""))
            if row["identity"] in seen or row["identity"] == account["identity"]:
                continue
            seen.add(row["identity"])
            result.append({"kind": row["kind"], "identity": row["identity"], "name": str(row.get("name") or ""),
                           "spark": row.get("spark"), "time": str(row.get("time") or "")})
        self._step_done("sync", f"共 {len(result)} 个会话")
        return {"account": account, "conversations": result}

    def _discard_draft(self) -> None:
        if hasattr(self.adapter, "discard_prepared"):
            try:
                self.adapter.discard_prepared(self._require_page())
            except Exception:
                logging.warning("Could not clear this attempt's draft; please inspect the conversation.")

    def _prepare_target(self, contact: str, kind: str, identity: str, message: str | None = None) -> Any:
        """Open the conversation in /chat, snapshot it and optionally type the message.

        Nothing is submitted here, so transient page failures are retried with a reload.
        """
        page = self._require_page()
        last: BaseException | None = None
        for attempt in range(PRE_SUBMIT_ATTEMPTS):
            try:
                if attempt:
                    self._step_start("retry", f"{contact}：第 {attempt + 1} 次尝试")
                self.open_chat(force=attempt > 0)
                self.adapter.select_conversation(page, kind, identity)
                self._check_login_gate()
                self._check_navigation()
                self._check_conversation(identity)
                before = self.adapter.message_snapshot(page)
                if not isinstance(before, (set, frozenset)) or not all(isinstance(item, str) and item for item in before):
                    raise UnsupportedPage("当前会话没有可比较的消息标识，已停止发送。")
                if message is not None:
                    self.adapter.prepare_message(page, message)
                    self._check_navigation()
                    self._check_conversation(identity)
                return before
            except (BrowserInterrupted, LoginRequired, DraftPresent, TargetMissing, SendUncertain):
                raise
            except Exception as exc:
                last = exc
                logging.info("Preparing %s failed (attempt %s): %s", kind, attempt + 1, exc)
                self._discard_draft()
        if isinstance(last, BrowserError):
            raise last
        raise BrowserError(f"尚未触发发送：{last}")

    def send_message(
        self,
        contact: str,
        message: str,
        *,
        identity: str,
        kind: str = "direct",
        before_send: Callable[[], None] | None = None,
    ) -> dict[str, str]:
        submitted = False
        try:
            _validate_target_identity(kind, identity)
            if not message.strip():
                raise BrowserError("发送内容不能为空。")
            self._step_start("open_conversation", contact)
            page = self._require_page()
            before = self._prepare_target(contact, kind, identity, message)
            self._step_done("open_conversation", contact)
            self._step_start("send", contact)
            self._check_interrupted()
            # The callback can fail after committing the durable transition.
            # Treat that boundary conservatively even if trigger_send is not run.
            submitted = True
            if before_send is not None:
                before_send()
            # Once the durable ledger has been marked, any exception is uncertain.
            self._check_interrupted()
            self.adapter.trigger_send(page)
            self._step_done("send", contact)
            self._step_start("confirm", contact)
            receipt = self._poll(
                lambda: self._read_receipt(before, message, identity),
                max(20, self.timeouts.after_send_seconds),
                retry_unsupported=True,
            )
            if not receipt:
                raise SendUncertain("发送动作已触发，但平台结果尚未确认，请核实会话后处理，系统不会自动重发。")
            self._step_done("confirm", contact)
            return receipt
        except BaseException as exc:
            if submitted:
                if isinstance(exc, SendUncertain):
                    raise
                raise SendUncertain("发送动作可能已发生，结果待核实；系统不会自动重发。") from exc
            if isinstance(exc, (BrowserError, KeyboardInterrupt, SystemExit)):
                raise
            raise BrowserError(f"尚未触发发送：{exc}") from exc
        finally:
            if not submitted:
                self._discard_draft()

    def resolve_video(self, video_url: str) -> tuple[str, str]:
        """Return (canonical link, item id). Short links are followed once."""
        link = parse_video_link(video_url)
        if urlsplit(link).hostname == "v.douyin.com":
            # Short share links redirect through other hosts before landing.
            self._contact_navigation = False
            self._goto(link, timeout=45_000)

            def landed() -> str | None:
                try:
                    return parse_video_link(self._require_page().url, resolved=True)
                except BrowserError:
                    return None

            resolved = self._poll(landed, 20)
            if not resolved:
                raise BrowserError("分享短链没有打开抖音视频，请换一个视频链接。")
            link = resolved
        self._chat_account = None
        return link, link.rstrip("/").rsplit("/", 1)[1]

    def video_card(self, video_url: str) -> tuple[str, str, dict[str, Any]]:
        """Return (link, item id, share-card content) for a video.

        The details come from the video page's own (signed) detail request; nothing
        on the page is clicked.
        """
        from .imapi import video_card

        page = self._require_page()
        responses: list[Any] = []

        def on_response(response: Any) -> None:
            try:
                if urlsplit(response.url).path.rstrip("/") == "/aweme/v1/web/aweme/detail" and response.status == 200:
                    responses.append(response)
            except Exception:
                pass

        page.on("response", on_response)
        try:
            self._step_start("open_video", "读取视频信息")
            link, item_id = self.resolve_video(video_url)
            last: BaseException | None = None
            for attempt in range(PRE_SUBMIT_ATTEMPTS):
                try:
                    if attempt or urlsplit(page.url).path.rstrip("/") != f"/video/{item_id}":
                        responses.clear()
                        self._contact_navigation = False
                        self._goto(f"https://www.douyin.com/video/{item_id}", timeout=45_000)

                    def detail() -> dict[str, Any] | None:
                        for response in list(responses):
                            try:
                                item = response.json().get("aweme_detail")
                            except Exception:
                                continue
                            if isinstance(item, dict) and str(item.get("aweme_id")) == item_id:
                                return item
                        return None

                    item = self._poll(detail, 25)
                    if not item:
                        raise BrowserError("视频页面没有返回视频详情。")
                    card = video_card(item, item_id)
                    self._step_done("open_video", str(item.get("desc") or item_id)[:30])
                    return link, item_id, card
                except (BrowserInterrupted, LoginRequired):
                    raise
                except Exception as exc:
                    last = exc
                    logging.info("Reading video details failed (attempt %s): %s", attempt + 1, exc)
            raise BrowserError(f"读取视频信息失败：{last}")
        finally:
            try:
                page.remove_listener("response", on_response)
            except Exception:
                pass

    @staticmethod
    def _match_share(rows: list[dict[str, Any]], kind: str, identity: str) -> dict[str, Any] | None:
        if kind == "group":
            wanted = group_conversation_id(identity)
            found = [r for r in rows if r.get("type") == "2" and r.get("conversation_id") == wanted]
        else:
            found = [r for r in rows if r.get("type") == "1" and r.get("sec_uid") == identity]
        # Search results are listed above the recent list, so one identity can appear
        # twice. Identical identities are the same recipient; any of them is correct.
        return found[0] if found else None

    def _prepare_share(self, contact: str, link: str, item_id: str, kind: str, identity: str) -> int:
        page = self._require_page()
        last: BaseException | None = None
        for attempt in range(PRE_SUBMIT_ATTEMPTS):
            try:
                if attempt:
                    self._step_start("retry", f"{contact}：第 {attempt + 1} 次打开视频")
                self._chat_account = None
                self._contact_navigation = True
                self._blocked_navigation = False
                self._goto(link, timeout=45_000)
                self._check_login_gate()
                self._check_navigation()
                if item_id not in urlsplit(page.url).path:
                    raise BrowserError("视频页面跳转到了其他内容，已停止分享。")
                if not self._poll(lambda: self.adapter.share_entry_ready(page), 40, retry_unsupported=True):
                    raise UnsupportedPage("视频页没有出现分享按钮。")
                self._pause(1.5)
                self._locate_share_target(page, contact, kind, identity)
                # Opening the panel starts the IM sync; clicks made before it settles are dropped.
                self._step_start("wait_im", contact)
                self._wait_im_idle()
                target = self._locate_share_target(page, contact, kind, identity)
                return int(target["index"])
            except (BrowserInterrupted, LoginRequired, TargetMissing):
                raise
            except Exception as exc:
                last = exc
                logging.info("Preparing share failed (attempt %s): %s", attempt + 1, exc)
        if isinstance(last, BrowserError):
            raise last
        raise BrowserError(f"尚未触发分享：{last}")

    def _locate_share_target(self, page: Any, contact: str, kind: str, identity: str) -> dict[str, Any]:
        rows = self.adapter.share_targets(page)
        if rows is None:
            for _ in range(3):
                self.adapter.open_share_panel(page)
                panel = self._poll(lambda: (lambda r: {"rows": r} if r is not None else None)(self.adapter.share_targets(page)), 8)
                if panel:
                    rows = panel["rows"]
                    break
                self.adapter.close_share_panel(page)
                self._pause(1)
        if rows is None:
            raise UnsupportedPage("没有打开视频的分享面板。")
        target = self._match_share(rows, kind, identity)
        if target is None and contact.strip():
            self.adapter.search_share_target(page, contact.strip())
            target = self._poll(lambda: self._match_share(self.adapter.share_targets(page) or [], kind, identity), 12)
            if target is None:
                if self.adapter.share_search_empty(page):
                    raise TargetMissing(f"分享面板搜不到「{contact}」。抖音只能把视频分享给互相关注的朋友或群聊。")
                raise TargetMissing(f"分享面板里找不到「{contact}」，已停止分享。")
        if target is None:
            raise TargetMissing("分享面板里找不到这个会话，已停止分享。")
        return target

    def share_video(
        self,
        contact: str,
        link: str,
        item_id: str,
        *,
        identity: str,
        kind: str = "direct",
        before_send: Callable[[], None] | None = None,
    ) -> dict[str, str]:
        """Share a Douyin video card through the platform's own 分享给朋友 panel."""
        submitted = False
        try:
            _validate_target_identity(kind, identity)
            page = self._require_page()
            self._step_start("open_conversation", contact)
            before = self._prepare_target(contact, kind, identity)
            self._step_done("open_conversation", contact)
            self._step_start("open_video", contact)
            index = self._prepare_share(contact, link, item_id, kind, identity)
            self._step_done("open_video", contact)
            self._step_start("send", contact)
            self._check_interrupted()
            submitted = True
            if before_send is not None:
                before_send()
            self._check_interrupted()
            since = time.monotonic()
            self.adapter.trigger_share(page, index)
            # Stay on the video page until the platform has actually sent the card;
            # leaving early cancels a share that is still queued behind the IM sync.
            if self._poll(lambda: self._share_dispatched(page, index, since), 25):
                self._pause(1.5)
            else:
                logging.info("Share click for %s showed no send activity within 25s", contact)
            self._step_done("send", contact)
            self._step_start("confirm", contact)
            receipt = None
            for attempt in range(PRE_SUBMIT_ATTEMPTS):
                try:
                    self.open_chat(force=True)
                    self.adapter.select_conversation(page, kind, identity)
                    receipt = self._poll(
                        lambda: self._read_share_receipt(before, item_id, identity),
                        max(20, self.timeouts.after_send_seconds),
                        retry_unsupported=True,
                    )
                    break
                except (BrowserInterrupted, LoginRequired, SendUncertain):
                    raise
                except Exception:
                    if attempt + 1 >= PRE_SUBMIT_ATTEMPTS:
                        raise
            if not receipt:
                raise SendUncertain("分享动作已触发，但会话中尚未确认这条视频，请核实后处理，系统不会自动重发。")
            self._step_done("confirm", contact)
            return receipt
        except BaseException as exc:
            if submitted:
                if isinstance(exc, SendUncertain):
                    raise
                raise SendUncertain("分享动作可能已发生，结果待核实；系统不会自动重发。") from exc
            if isinstance(exc, (BrowserError, KeyboardInterrupt, SystemExit)):
                raise
            raise BrowserError(f"尚未触发分享：{exc}") from exc
        finally:
            self._contact_navigation = False

    def _read_share_receipt(self, before: Any, item_id: str, identity: str) -> dict[str, str] | None:
        self._check_login_gate()
        self._check_navigation()
        self._check_conversation(identity)
        receipt = self.adapter.confirm_share(self._require_page(), before, item_id, identity)
        if receipt is None:
            return None
        if (
            not isinstance(receipt, dict)
            or receipt.get("status") != "confirmed"
            or receipt.get("identity") != identity
            or not receipt.get("message_id")
            or receipt.get("message_id") in before
            or not receipt.get("evidence")
        ):
            raise SendUncertain("页面没有提供完整的分享确认，结果待核实。")
        return dict(receipt)

    def _read_receipt(self, before: Any, message: str, identity: str) -> dict[str, str] | None:
        self._check_login_gate()
        self._check_navigation()
        self._check_conversation(identity)
        receipt = self.adapter.confirm_message(self._require_page(), before, message, identity)
        if receipt is None:
            return None
        if (
            not isinstance(receipt, dict)
            or receipt.get("status") != "confirmed"
            or receipt.get("identity") != identity
            or not receipt.get("message_id")
            or receipt.get("message_id") in before
            or not receipt.get("evidence")
        ):
            raise SendUncertain("页面没有提供完整的发送确认，结果待核实。")
        return dict(receipt)

    def _check_conversation(self, identity: str) -> None:
        self._check_interrupted()
        if self.adapter.conversation_identity(self._require_page()) != identity:
            raise BrowserError("当前聊天对象身份与联系人不一致，已停止操作。")

    def _check_navigation(self) -> None:
        if self._blocked_navigation or not _allowed_navigation_url(self._require_page().url):
            raise BrowserError("页面跳转到了不受支持的地址，已停止操作。")

    def _goto(self, url: str, timeout: int = 15_000) -> None:
        self._check_interrupted()
        self._require_page().goto(url, wait_until="domcontentloaded", timeout=timeout)
        self._check_interrupted()

    def _check_login_gate(self) -> None:
        if _verification_required(self._require_page()):
            raise LoginRequired("抖音要求验证码或安全验证，请从网页点击登录，在可见窗口完成人工验证。")

    def _poll(self, observe: Callable[[], Any], seconds: float, retry_unsupported: bool = False) -> Any:
        deadline = time.monotonic() + min(max(float(seconds), 0), 60)
        last_unsupported: UnsupportedPage | None = None
        while True:
            self._check_interrupted()
            try:
                value = observe()
            except UnsupportedPage as exc:
                if not retry_unsupported:
                    raise
                last_unsupported = exc
                value = None
            if value:
                return value
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if last_unsupported is not None:
                    raise last_unsupported
                return None
            self._pause(min(0.25, remaining))

    def _pause(self, seconds: float) -> None:
        self._check_interrupted()
        self._require_page().wait_for_timeout(max(0, seconds) * 1000)
        self._check_interrupted()

    def screenshot(self, name: str) -> Path:
        path = self.screenshot_dir / f"{_safe_name(name)}.png"
        try:
            self.screenshot_dir.mkdir(parents=True, exist_ok=True)
            self._require_page().screenshot(path=str(path), full_page=True, timeout=3000)
        except Exception:
            logging.warning("Could not capture diagnostic screenshot", exc_info=True)
        return path

    def capture_final_message_panel(self, screenshot_name: str) -> Path:
        self._check_interrupted()
        # Preserve the current verified conversation; do not reopen by nickname.
        return self.screenshot(screenshot_name)

    def _require_page(self) -> Any:
        if self.page is None:
            raise BrowserError("浏览器尚未启动。")
        return self.page

    def _step_start(self, step: str, detail: str = "") -> None:
        self._check_interrupted()
        if self.progress:
            self.progress(step, "running", detail)

    def _step_done(self, step: str, detail: str = "") -> None:
        if self.progress:
            self.progress(step, "done", detail)

    def _check_interrupted(self) -> None:
        if self.should_stop and self.should_stop():
            raise BrowserInterrupted("已中断，尚未触发发送。")


def validate_contact_url(value: str) -> str:
    if not isinstance(value, str) or len(value) > 2048 or any(ch.isspace() for ch in value.strip()):
        raise BrowserError("请输入完整的抖音用户主页或分享链接。")
    try:
        parts = urlsplit(value.strip())
        valid = _allowed_navigation_url(value.strip())
    except (TypeError, ValueError):
        valid = False
        parts = None
    if not valid or parts is None:
        raise BrowserError("仅支持 HTTPS 抖音用户主页及 v.douyin.com 分享链接。")
    if parts.hostname in _PROFILE_HOSTS:
        identity = _profile_identity(value.strip())
        if not identity:
            raise BrowserError("请使用抖音用户主页链接，不能使用视频或其他页面链接。")
        return _canonical_profile(identity)
    if not re.fullmatch(r"/[A-Za-z0-9_-]+/?", parts.path):
        raise BrowserError("抖音分享链接格式无效。")
    return urlunsplit(("https", "v.douyin.com", parts.path, "", ""))


_VIDEO_PATH = re.compile(r"/(?:share/)?(video|note)/([0-9]{6,32})/?")


def parse_video_link(value: str, resolved: bool = False) -> str:
    """Return a canonical www.douyin.com video/note URL, or a v.douyin.com short link to resolve.

    Accepts pasted share text: the first https URL in it is used.
    """
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise BrowserError("请粘贴抖音视频链接。")
    found = re.search(r"https://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+", value)
    if not found:
        raise BrowserError("请粘贴抖音视频链接（www.douyin.com/video/… 或 v.douyin.com 分享链接）。")
    url = found.group(0)
    try:
        parts = urlsplit(url)
    except ValueError:
        raise BrowserError("抖音视频链接格式无效。") from None
    host = parts.hostname or ""
    douyin = host in _PROFILE_HOSTS or (resolved and (host.endswith(".douyin.com") or host.endswith(".iesdouyin.com") or host == "iesdouyin.com"))
    if douyin and parts.username is None and parts.password is None and parts.port in (None, 443):
        match = _VIDEO_PATH.fullmatch(parts.path)
        if match:
            return f"https://www.douyin.com/{match.group(1)}/{match.group(2)}"
        modal = parse_qs(parts.query).get("modal_id", [""])[0]
        if re.fullmatch(r"[0-9]{6,32}", modal):
            return f"https://www.douyin.com/video/{modal}"
        raise BrowserError("链接里没有找到抖音视频编号，请复制视频的分享链接。")
    if not resolved and _allowed_navigation_url(url) and host == "v.douyin.com" and re.fullmatch(r"/[A-Za-z0-9_-]+/?", parts.path):
        return urlunsplit(("https", "v.douyin.com", parts.path, "", ""))
    raise BrowserError("仅支持抖音视频链接（www.douyin.com 或 v.douyin.com）。")


def _allowed_navigation_url(value: str) -> bool:
    parts = urlsplit(value)
    return (
        parts.scheme == "https"
        and parts.hostname in _CONTACT_HOSTS
        and parts.username is None
        and parts.password is None
        and parts.port in (None, 443)
    )


def _profile_identity(value: str) -> str:
    try:
        parts = urlsplit(value)
        if not _allowed_navigation_url(value) or parts.hostname not in _PROFILE_HOSTS:
            return ""
        match = re.fullmatch(r"/user/([A-Za-z0-9_-]{1,256})/?", parts.path)
        return match.group(1) if match and match.group(1) not in {"self", "me"} else ""
    except (TypeError, ValueError):
        return ""


def _canonical_profile(identity: str) -> str:
    return f"https://www.douyin.com/user/{identity}"


def _validated_identity(value: Any, label: str) -> dict[str, str]:
    if not isinstance(value, dict) or not isinstance(value.get("identity"), str) or not _IDENTITY.fullmatch(value["identity"]):
        raise UnsupportedPage(f"无法从页面可靠读取{label}身份，已停止操作。")
    return {"identity": value["identity"], "name": str(value.get("name", "")).strip()}


def _validate_target_identity(kind: str, identity: str) -> None:
    if kind == "group":
        try:
            group_conversation_id(identity)
        except (TypeError, ValueError) as exc:
            raise BrowserError("群聊尚未绑定可靠身份，请从会话列表重新选择群聊。") from exc
    elif kind != "direct" or not isinstance(identity, str) or not _IDENTITY.fullmatch(identity):
        raise BrowserError("联系人类型或身份无效，请在网页重新绑定。")


def _one_visible(locator: Any) -> Any | None:
    visible = [locator.nth(index) for index in range(locator.count()) if locator.nth(index).is_visible()]
    if len(visible) > 1:
        raise UnsupportedPage("页面出现多个候选元素，无法安全继续。")
    return visible[0] if visible else None


def _verification_required(page: Any) -> bool:
    # The title "验证码中间页" was observed on the real site with an empty body.
    # Keep checking the title even when no challenge widgets have rendered.
    title = page.title().strip().lower()
    if any(marker in title for marker in ("验证码中间页", "安全验证", "人机验证", "captcha")):
        return True
    frames = page.locator("iframe[src]")
    for index in range(min(frames.count(), 30)):
        frame = frames.nth(index)
        if not frame.is_visible():
            continue
        source = (frame.get_attribute("src", timeout=1000) or "").lower()
        label = (frame.get_attribute("title", timeout=1000) or "").lower()
        if "captcha" in source or any(marker in label for marker in ("验证码", "安全验证", "captcha")):
            return True
    return False


def _safe_name(value: str) -> str:
    name = "".join(ch if ch.isalnum() else "_" for ch in value)[:60] or "diagnostic"
    return f"{name}_{hashlib.sha256(value.encode()).hexdigest()[:8]}"


def _load_sync_playwright() -> Any:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserError(_playwright_install_message()) from exc
    return sync_playwright


def _playwright_install_message() -> str:
    return "浏览器运行环境尚未准备好，请从本地网页完成浏览器安装。"
