import io
import json
import socket
import urllib.error

import pytest

from douyinfire.browser import LoginRequired, SendRejected, SendUncertain, TargetMissing
from douyinfire.identities import group_identity
from douyinfire.imapi import (CMD_INFO, CMD_INIT, CMD_MESSAGES, CMD_SEND, PATHS, ImClient, ImSender,
                              pb_decode, pb_field, video_card)

ME, ME_SEC = 59593896758, 'MS4wLjABAAAAme'
FRIEND, FRIEND_SEC = 3842114479728457, 'MS4wLjABAAAAfriend'
DIRECT = f'0:1:{ME}:{FRIEND}'
GROUP = '7525869727642649097'
COOKIES = [{'name': 'sessionid', 'value': 'abc', 'domain': '.douyin.com'},
           {'name': 'other', 'value': 'x', 'domain': 'www.example.com'}]


def conversation(conv_id, short_id, conv_type, members, ticket='ticket-1', name=''):
    parts = b''.join(pb_field(1, pb_field(1, uid) + pb_field(5, sec)) for uid, sec in members)
    core = pb_field(1, conv_id) + pb_field(5, name)
    return (pb_field(1, conv_id) + pb_field(2, short_id) + pb_field(3, conv_type) + pb_field(4, ticket)
            + pb_field(6, parts) + pb_field(50, core))


def response(cmd, body, status=0, message='OK'):
    return (pb_field(1, cmd) + pb_field(3, status) + pb_field(4, message)
            + pb_field(6, pb_field(cmd, body)) + pb_field(13, ME))


class FakeServer:
    def __init__(self):
        self.requests = []
        self.send_mode = 'ok'
        self.login_ok = True
        self.sent = []
        self.pages = [
            [conversation(DIRECT, 11, 1, [(ME, ME_SEC), (FRIEND, FRIEND_SEC)])],
            [conversation(GROUP, int(GROUP), 2, [(ME, ME_SEC), (7, 'x')], name='group')],
        ]

    def __call__(self, request, timeout=None):
        top = pb_decode(request.data)
        cmd = top[1][0]
        payload = pb_decode(top[8][0])[cmd][0]
        assert request.full_url.endswith(PATHS[cmd])
        assert 'sessionid=abc' in request.headers['Cookie'] and 'other=x' not in request.headers['Cookie']
        self.requests.append((cmd, payload))
        if not self.login_ok:
            return io.BytesIO(response(cmd, b'', status=1, message='unexepcted session length'))
        if cmd == CMD_INIT:
            page = pb_decode(payload)[2][0]
            items = b''.join(pb_field(1, pb_field(1, c)) for c in self.pages[page])
            more = page + 1 < len(self.pages)
            return io.BytesIO(response(cmd, items + pb_field(2, int(more)) + pb_field(3, 1000 - page if more else 0)))
        if cmd == CMD_INFO:
            req = pb_decode(pb_decode(payload)[1][0])
            conv_id = req[1][0].decode()
            members = [(ME, ME_SEC), (FRIEND, FRIEND_SEC)]
            return io.BytesIO(response(cmd, pb_field(1, conversation(conv_id, req[2][0], req[3][0], members, 'fresh-ticket'))))
        if cmd == CMD_SEND:
            if self.send_mode == 'timeout':
                raise socket.timeout('timed out')
            if self.send_mode == 'refused':
                raise urllib.error.URLError(ConnectionRefusedError(61, 'refused'))
            message = pb_decode(payload)
            client_id = message[8][0]
            self.sent.append(message)
            if self.send_mode == 'rejected':
                return io.BytesIO(response(cmd, pb_field(1, 0) + pb_field(3, 7) + pb_field(4, client_id)))
            body = pb_field(1, 777) + pb_field(3, 0) + pb_field(4, client_id) + pb_field(5, 0)
            return io.BytesIO(response(cmd, body))
        if cmd == CMD_MESSAGES:
            rows = pb_field(1, pb_field(3, 777) + pb_field(6, 7) + pb_field(7, ME) + pb_field(8, '{}'))
            return io.BytesIO(response(cmd, rows))
        raise AssertionError(cmd)


@pytest.fixture
def server():
    return FakeServer()


def sender(server, **kwargs):
    return ImSender(None, client=ImClient(COOKIES, opener=server), confirm_attempts=1, **kwargs)


def test_protobuf_round_trip_handles_large_and_text_fields():
    data = pb_field(1, 7621597505507131944) + pb_field(2, '雨夜') + pb_field(3, b'\x00\x01')
    assert pb_decode(data) == {1: [7621597505507131944], 2: ['雨夜'.encode()], 3: [b'\x00\x01']}


def test_verify_session_reads_every_page_and_finds_own_account(server):
    s = sender(server)
    assert s.verify_session() == {'identity': ME_SEC, 'name': ''}
    assert [c.conversation_id for c in s._conversations] == [DIRECT, GROUP]
    assert [cmd for cmd, _ in server.requests] == [CMD_INIT, CMD_INIT]
    assert pb_decode(server.requests[1][1])[1] == [1000]


def test_expired_login_is_reported_as_login_required(server):
    server.login_ok = False
    with pytest.raises(LoginRequired):
        sender(server).verify_session()


def test_missing_session_cookie_never_calls_the_server(server):
    with pytest.raises(LoginRequired):
        ImClient([{'name': 'ttwid', 'value': '1', 'domain': '.douyin.com'}], opener=server)
    assert not server.requests


def test_text_send_uses_fresh_ticket_and_confirms_with_server_id(server):
    s = sender(server)
    s.verify_session()
    calls = []
    receipt = s.send_message('friend', '1', identity=FRIEND_SEC, before_send=lambda: calls.append(1))
    assert calls == [1]
    assert receipt['status'] == 'confirmed' and receipt['message_id'] == '777'
    assert 'read-back found' in receipt['evidence']
    message = server.sent[0]
    assert message[1] == [DIRECT.encode()] and message[3] == [11] and message[6] == [7]
    assert message[7] == [b'fresh-ticket']
    assert json.loads(message[4][0])['text'] == '1'


def test_group_target_is_found_by_its_conversation_id(server):
    s = sender(server)
    s.verify_session()
    s.send_message('group', 'hi', identity=group_identity(GROUP), kind='group', before_send=lambda: None)
    assert server.sent[0][1] == [GROUP.encode()] and server.sent[0][2] == [2]


def test_unknown_conversation_is_missing_before_dispatch(server):
    s = sender(server)
    s.verify_session()
    calls = []
    with pytest.raises(TargetMissing):
        s.send_message('ghost', '1', identity='MS4wLjABAAAAghost', before_send=lambda: calls.append(1))
    assert not calls and not server.sent


@pytest.mark.parametrize('mode,error', [('rejected', SendRejected), ('refused', SendRejected), ('timeout', SendUncertain)])
def test_send_failures_keep_the_dispatch_boundary(server, mode, error):
    s = sender(server)
    s.verify_session()
    server.send_mode = mode
    with pytest.raises(error):
        s.send_message('friend', '1', identity=FRIEND_SEC, before_send=lambda: None)


def test_video_card_is_sent_as_message_type_8(server):
    s = sender(server)
    s.verify_session()

    class Browser:
        def video_card(self, url):
            return 'https://www.douyin.com/video/42', '42', {'aweType': 800, 'itemId': '42'}

    s.browser = Browser()
    link, item = s.resolve_video('https://v.douyin.com/x/')
    receipt = s.share_video('friend', link, item, identity=FRIEND_SEC, before_send=lambda: None)
    assert receipt['status'] == 'confirmed'
    assert server.sent[0][6] == [8] and json.loads(server.sent[0][4][0])['itemId'] == '42'


def test_video_card_builder_uses_original_cover_and_author():
    item = {'aweme_id': '42', 'desc': '雨夜',
            'author': {'uid': '3733595242117251', 'avatar_thumb': {'uri': 'a', 'url_list': ['https://a']}},
            'video': {'width': 3840, 'height': 2160, 'cover': {'uri': 'c', 'url_list': ['https://c']},
                      'cover_original_scale': {'uri': 'o', 'url_list': ['https://o']}}}
    card = video_card(item, '42')
    assert card == {'aweType': 800, 'content_thumb': {'uri': 'a', 'url_list': ['https://a']}, 'content_title': '雨夜',
                    'cover_height': 2160, 'cover_url': {'uri': 'o', 'url_list': ['https://o']}, 'cover_width': 3840,
                    'itemId': '42', 'uid': '3733595242117251'}
    with pytest.raises(Exception):
        video_card(item, '43')
