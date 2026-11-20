"""Send through Douyin's web IM endpoints directly instead of clicking the web page.

The web chat talks to imapi.douyin.com with protobuf over HTTPS, authenticated by
the logged-in cookies only (observed 2026-11-20: no request signature is needed).
The browser profile is still the source of the login and, for video cards, of the
video details; everything else is plain HTTP, which is much faster and steadier
than waiting for the chat page to render.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import ssl
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from .browser import BrowserError, BrowserInterrupted, LoginRequired, SendRejected, SendUncertain, TargetMissing
from .identities import group_conversation_id

IM_HOST = "https://imapi.douyin.com"
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36")
CMD_SEND, CMD_MESSAGES, CMD_INFO, CMD_INIT = 100, 301, 610, 2043
PATHS = {CMD_SEND: "/v1/message/send", CMD_MESSAGES: "/v1/message/get_by_conversation",
         CMD_INFO: "/v2/conversation/get_info_list", CMD_INIT: "/v1/message/get_message_by_init"}
MSG_TEXT, MSG_CARD = 7, 8
MAX_INIT_PAGES = 100
# The bundled python.org runtime ships without CA certificates; macOS always has these.
SYSTEM_CA_FILES = ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem")


def _tls_context() -> ssl.SSLContext:
    for path in SYSTEM_CA_FILES:
        if os.path.isfile(path):
            return ssl.create_default_context(cafile=path)
    return ssl.create_default_context()


def _urlopen(request: urllib.request.Request, timeout: float) -> Any:
    return urllib.request.urlopen(request, timeout=timeout, context=_tls_context())


# --- protobuf (schemaless) -------------------------------------------------

def _varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = value = 0
    while True:
        if i >= len(buf) or shift > 63:
            raise ValueError("truncated varint")
        byte = buf[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, i
        shift += 7


def pb_decode(buf: bytes) -> dict[int, list[Any]]:
    """Field number -> values (int for varints, bytes for everything else)."""
    out: dict[int, list[Any]] = {}
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        number, wire = key >> 3, key & 7
        if number == 0:
            raise ValueError("field number 0")
        if wire == 0:
            value, i = _varint(buf, i)
        elif wire == 1:
            value, i = buf[i:i + 8], i + 8
        elif wire == 2:
            length, i = _varint(buf, i)
            value, i = buf[i:i + length], i + length
        elif wire == 5:
            value, i = buf[i:i + 4], i + 4
        else:
            raise ValueError(f"wire type {wire}")
        if i > len(buf):
            raise ValueError("truncated field")
        out.setdefault(number, []).append(value)
    return out


def _enc_varint(value: int) -> bytes:
    if value < 0:
        value += 1 << 64
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def pb_field(number: int, value: int | str | bytes) -> bytes:
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, int):
        return _enc_varint(number << 3) + _enc_varint(value)
    if isinstance(value, str):
        value = value.encode("utf-8")
    return _enc_varint(number << 3 | 2) + _enc_varint(len(value)) + value


def _first(fields: dict[int, list[Any]], number: int, default: Any = None) -> Any:
    values = fields.get(number)
    return values[0] if values else default


def _text(value: Any) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else ""


# --- client ----------------------------------------------------------------

class ImError(BrowserError):
    """The IM server rejected a request; nothing was sent."""


@dataclass(slots=True)
class Conversation:
    conversation_id: str
    short_id: int
    conversation_type: int  # 1 = one-to-one, 2 = group
    ticket: str
    members: list[tuple[int, str]] = field(default_factory=list)  # (uid, sec_uid)
    name: str = ""


def _cookie_header(cookies: list[dict[str, Any]], host: str = "imapi.douyin.com") -> str:
    parts = []
    for cookie in cookies:
        domain = str(cookie.get("domain", "")).lstrip(".")
        if domain and (host == domain or host.endswith("." + domain)):
            parts.append(f"{cookie['name']}={cookie['value']}")
    return "; ".join(parts)


class ImClient:
    def __init__(self, cookies: list[dict[str, Any]], *, opener: Callable[..., Any] | None = None,
                 timeout: float = 20, user_agent: str = USER_AGENT) -> None:
        self.cookie = _cookie_header(cookies)
        if "sessionid" not in self.cookie:
            raise LoginRequired("浏览器里没有抖音登录信息，请在网页中重新登录。")
        self.opener = opener or _urlopen
        self.timeout = timeout
        self.user_agent = user_agent
        self._sequence = 10000 + int(time.time()) % 50000
        self.user_id = 0

    def _envelope(self, cmd: int, payload: bytes) -> bytes:
        self._sequence += 1
        meta = [("session_aid", "6383"), ("app_name", "douyin_pc"), ("priority_region", "cn"),
                ("user_agent", self.user_agent), ("cookie_enabled", "true"), ("browser_language", "zh-CN"),
                ("browser_platform", "MacIntel"), ("browser_name", "Mozilla"),
                ("browser_version", self.user_agent.split("/", 1)[1]), ("browser_online", "true"),
                ("screen_width", "1440"), ("screen_height", "1000"), ("referer", ""),
                ("timezone_name", "Asia/Shanghai")]
        return (pb_field(1, cmd) + pb_field(2, self._sequence) + pb_field(3, "0.1.8") + pb_field(4, "")
                + pb_field(5, 3) + pb_field(6, 0) + pb_field(7, "0d50935:feat/pc-im-group")
                + pb_field(8, pb_field(cmd, payload)) + pb_field(9, "0") + pb_field(11, "douyin_pc")
                + pb_field(14, "360000")
                + b"".join(pb_field(15, pb_field(1, k) + pb_field(2, v)) for k, v in meta)
                + pb_field(18, 1) + pb_field(21, "douyin_web") + pb_field(22, "web_sdk"))

    def call(self, cmd: int, payload: bytes) -> dict[int, list[Any]]:
        """POST one command. Network errors propagate unchanged so callers can tell
        'not sent' from 'maybe sent'."""
        request = urllib.request.Request(IM_HOST + PATHS[cmd], data=self._envelope(cmd, payload), method="POST", headers={
            "accept": "application/x-protobuf", "content-type": "application/x-protobuf",
            "origin": "https://www.douyin.com", "referer": "https://www.douyin.com/",
            "user-agent": self.user_agent, "cookie": self.cookie,
        })
        with self.opener(request, timeout=self.timeout) as response:
            data = response.read()
        try:
            top = pb_decode(data)
        except ValueError as exc:
            raise ImError(f"抖音私信接口返回了无法识别的数据（命令 {cmd}）。") from exc
        status, message = _first(top, 3, -1), _text(_first(top, 4, b""))
        if status != 0:
            if "session" in message.lower() or status == 1:
                raise LoginRequired(f"抖音登录已失效，请在网页中重新登录。（{message or status}）")
            raise ImError(f"抖音私信接口拒绝了请求：{message or status}")
        user_id = _first(top, 13)
        if isinstance(user_id, int) and user_id:
            self.user_id = user_id
        body = _first(top, 6)
        if not isinstance(body, bytes):
            return {}
        inner = _first(pb_decode(body), cmd)
        return pb_decode(inner) if isinstance(inner, bytes) else {}

    @staticmethod
    def _conversation(raw: bytes) -> Conversation:
        info = pb_decode(raw)
        members = []
        participants = _first(info, 6)
        if isinstance(participants, bytes):
            for member in pb_decode(participants).get(1, []):
                fields = pb_decode(member)
                members.append((_first(fields, 1, 0), _text(_first(fields, 5, b""))))
        core = _first(info, 50)
        name = _text(_first(pb_decode(core), 5, b"")) if isinstance(core, bytes) else ""
        return Conversation(_text(_first(info, 1, b"")), _first(info, 2, 0), _first(info, 3, 0),
                            _text(_first(info, 4, b"")), members, name)

    def conversations(self, should_stop: Callable[[], bool] | None = None) -> list[Conversation]:
        """Every conversation the account has, from the paged init sync."""
        result: list[Conversation] = []
        seen: set[str] = set()
        cursor, page = 0, 0
        for page in range(MAX_INIT_PAGES):
            if should_stop and should_stop():
                raise BrowserInterrupted("已中断，尚未触发发送。")
            payload = (pb_field(1, cursor) if cursor else b"") + pb_field(2, page)
            body = self.call(CMD_INIT, payload)
            for item in body.get(1, []):
                head = _first(pb_decode(item), 1)
                if not isinstance(head, bytes):
                    continue
                conversation = self._conversation(head)
                if conversation.conversation_id and conversation.conversation_id not in seen:
                    seen.add(conversation.conversation_id)
                    result.append(conversation)
            more, cursor = _first(body, 2, 0), _first(body, 3, 0)
            if not more or not cursor:
                break
        return result

    def refresh(self, conversation: Conversation) -> Conversation:
        """Current info (fresh send ticket) for one conversation."""
        body = self.call(CMD_INFO, pb_field(1, pb_field(1, conversation.conversation_id)
                                            + pb_field(2, conversation.short_id)
                                            + pb_field(3, conversation.conversation_type)))
        raw = _first(body, 1)
        if not isinstance(raw, bytes):
            raise ImError("抖音没有返回这个会话的信息。")
        fresh = self._conversation(raw)
        if fresh.conversation_id != conversation.conversation_id or not fresh.ticket:
            raise ImError("抖音返回的会话信息与目标不一致。")
        return fresh

    def recent_messages(self, conversation: Conversation, limit: int = 20) -> list[dict[str, Any]]:
        body = self.call(CMD_MESSAGES, pb_field(1, conversation.conversation_id)
                         + pb_field(2, conversation.conversation_type) + pb_field(3, conversation.short_id)
                         + pb_field(4, 0) + pb_field(5, 0) + pb_field(6, limit))
        rows = []
        for raw in body.get(1, []):
            fields = pb_decode(raw)
            rows.append({"server_id": _first(fields, 3, 0), "type": _first(fields, 6, 0),
                         "sender": _first(fields, 7, 0), "content": _text(_first(fields, 8, b""))})
        return rows

    def send(self, conversation: Conversation, content: dict[str, Any], message_type: int) -> dict[str, Any]:
        client_id = str(uuid.uuid4())

        def ext(key: str, value: str) -> bytes:
            return pb_field(5, pb_field(1, key) + pb_field(2, value))

        message = (pb_field(1, conversation.conversation_id) + pb_field(2, conversation.conversation_type)
                   + pb_field(3, conversation.short_id)
                   + pb_field(4, json.dumps(content, ensure_ascii=False, separators=(",", ":")))
                   + ext("a:chat_bubble", '{"bubble_id":"-1","bubble_source":"0"}') + ext("s:mentioned_users", "")
                   + ext("s:client_message_id", client_id) + ext("s:stime", "%.1f" % (time.time() * 1000))
                   + pb_field(6, message_type) + pb_field(7, conversation.ticket) + pb_field(8, client_id))
        body = self.call(CMD_SEND, message)
        server_id = _first(body, 1, 0)
        echoed = _text(_first(body, 4, b""))
        status = _first(body, 3, 0)
        extra = _first(body, 5, 0)
        if status or extra:
            raise SendRejected(f"抖音没有接受这条消息（代码 {status}/{extra}），可能被对方设置或平台限制拦截。")
        if not server_id or echoed != client_id:
            raise SendUncertain("抖音的发送回执不完整，结果待核实；系统不会自动重发。")
        return {"server_id": server_id, "client_id": client_id}


def text_content(text: str) -> dict[str, Any]:
    return {"aweType": 700, "type": 0, "richTextInfos": [], "text": text}


def _image(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict) and isinstance(value.get("uri"), str) and value["uri"] \
            and isinstance(value.get("url_list"), list) and value["url_list"]:
        return {"uri": value["uri"], "url_list": [str(u) for u in value["url_list"]]}
    return None


def video_card(item: dict[str, Any], item_id: str) -> dict[str, Any]:
    """The share-card content the web client sends for a video (aweType 800)."""
    if not isinstance(item, dict) or str(item.get("aweme_id")) != item_id:
        raise BrowserError("视频详情与链接不一致，已停止。")
    video, author = item.get("video") or {}, item.get("author") or {}
    cover = _image(video.get("cover_original_scale")) or _image(video.get("origin_cover")) or _image(video.get("cover"))
    thumb = _image(author.get("avatar_thumb"))
    uid = str(author.get("uid") or "")
    if not cover or not thumb or not uid.isdigit():
        raise BrowserError("没能读到这个视频的封面或作者信息，请换一个视频链接。")
    return {"aweType": 800, "content_thumb": thumb, "content_title": str(item.get("desc") or ""),
            "cover_height": int(video.get("height") or 0), "cover_url": cover,
            "cover_width": int(video.get("width") or 0), "itemId": item_id, "uid": uid}


def _maybe_sent(exc: BaseException) -> bool:
    """True when the request may have reached the server before failing."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code >= 500
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, (ConnectionRefusedError, socket.gaierror)):
            return False
        return True
    return isinstance(exc, (TimeoutError, socket.timeout, ConnectionError, OSError))


class ImSender:
    """Runs a send job over the IM endpoints with the same interface the run loop
    used with the page-driven browser."""

    def __init__(self, browser: Any, *, client: ImClient | None = None,
                 progress: Callable[..., None] | None = None, should_stop: Callable[[], bool] | None = None,
                 confirm_attempts: int = 3) -> None:
        self.browser = browser
        self.progress = progress
        self.should_stop = should_stop
        self.client = client
        self.confirm_attempts = confirm_attempts
        self.account: dict[str, str] | None = None
        self._conversations: list[Conversation] = []
        self._cards: dict[str, dict[str, Any]] = {}

    # progress / interruption helpers
    def _step(self, step: str, state: str, detail: str = "") -> None:
        if self.progress:
            self.progress(step, state, detail)

    def _check_interrupted(self) -> None:
        if self.should_stop and self.should_stop():
            raise BrowserInterrupted("已中断，尚未触发发送。")

    def _client(self) -> ImClient:
        if self.client is None:
            self.client = ImClient(self.browser.context.cookies())
        return self.client

    def verify_session(self) -> dict[str, str]:
        self._check_interrupted()
        client = self._client()
        try:
            self._conversations = client.conversations(self.should_stop)
        except (BrowserError, KeyboardInterrupt):
            raise
        except Exception as exc:
            raise BrowserError(f"连不上抖音私信接口：{exc}") from exc
        own = {sec for c in self._conversations for uid, sec in c.members if uid == client.user_id and sec}
        if len(own) != 1:
            raise LoginRequired("无法从抖音私信接口核对当前登录账号，请在网页中重新登录。")
        self.account = {"identity": own.pop(), "name": ""}
        logging.info("IM session ok: %s conversations", len(self._conversations))
        return self.account

    def resolve_video(self, video_url: str) -> tuple[str, str]:
        link, item_id, card = self.browser.video_card(video_url)
        self._cards[item_id] = card
        return link, item_id

    def _find(self, kind: str, identity: str) -> Conversation:
        if kind == "group":
            wanted = group_conversation_id(identity)
            found = [c for c in self._conversations if c.conversation_type == 2 and c.conversation_id == wanted]
        else:
            found = [c for c in self._conversations if c.conversation_type == 1
                     and any(sec == identity for _, sec in c.members)]
        if not found:
            raise TargetMissing("抖音会话列表里没有这个会话（可能已删除、被移出群聊，或从没聊过天）。")
        return found[0]

    def _deliver(self, contact: str, kind: str, identity: str, content: dict[str, Any], message_type: int,
                 before_send: Callable[[], None] | None, describe: str) -> dict[str, str]:
        if self.account is None:
            raise BrowserError("还没有核对登录账号。")
        client = self._client()
        self._step("send", "running", contact)
        self._check_interrupted()
        try:
            conversation = client.refresh(self._find(kind, identity))
        except (BrowserError, KeyboardInterrupt):
            raise
        except Exception as exc:
            raise BrowserError(f"读取会话信息失败，尚未发送：{exc}") from exc
        self._check_interrupted()
        if before_send is not None:
            before_send()
        try:
            ack = client.send(conversation, content, message_type)
        except (SendUncertain, SendRejected):
            raise
        except (ImError, LoginRequired) as exc:
            # The server answered with an error status: the message was refused.
            raise SendRejected(str(exc)) from exc
        except BrowserError as exc:
            raise SendUncertain(f"发送请求结果不明，待核实；系统不会自动重发：{exc}") from exc
        except Exception as exc:
            if _maybe_sent(exc):
                raise SendUncertain(f"发送请求中途出错，结果待核实；系统不会自动重发：{exc}") from exc
            raise SendRejected(f"连不上抖音私信接口，尚未发送：{exc}") from exc
        self._step("send", "done", contact)
        self._step("confirm", "running", contact)
        seen = False
        for attempt in range(self.confirm_attempts):
            try:
                rows = client.recent_messages(conversation)
                seen = any(r["server_id"] == ack["server_id"] and r["sender"] == client.user_id for r in rows)
            except Exception:
                logging.info("Read-back after send failed for %s", contact, exc_info=True)
            if seen:
                break
            time.sleep(1)
        if not seen:
            logging.warning("Server acknowledged %s for %s but it was not in the read-back yet",
                            ack["server_id"], contact)
        self._step("confirm", "done", contact)
        return {"status": "confirmed", "identity": identity, "message_id": str(ack["server_id"]),
                "evidence": f"imapi send status=0; server id {ack['server_id']}; client id {ack['client_id']}; "
                            f"{describe}; read-back {'found' if seen else 'pending'}"}

    def send_message(self, contact: str, message: str, *, identity: str, kind: str = "direct",
                     before_send: Callable[[], None] | None = None) -> dict[str, str]:
        if not message.strip():
            raise BrowserError("发送内容不能为空。")
        return self._deliver(contact, kind, identity, text_content(message), MSG_TEXT, before_send, "text")

    def share_video(self, contact: str, video_url: str, item_id: str, *, identity: str, kind: str = "direct",
                    before_send: Callable[[], None] | None = None) -> dict[str, str]:
        card = self._cards.get(item_id)
        if card is None:
            raise BrowserError("还没有读取这个视频的信息。")
        return self._deliver(contact, kind, identity, card, MSG_CARD, before_send, f"video card itemId={item_id}")
