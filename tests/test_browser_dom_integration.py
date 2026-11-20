"""Chromium checks against synthetic DOM; no accounts, live HTML or network."""

import time
import pytest

from douyinfire.browser import BrowserError, DouyinDOMAdapter, LoginRequired, TargetMissing, UnsupportedPage
from douyinfire.identities import group_identity


@pytest.fixture(scope="module")
def chromium():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True)
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def page(chromium):
    context = chromium.new_context(service_workers="block")
    context.route("**/*", lambda route: route.abort())
    page = context.new_page()
    page.set_content("""
        <!doctype html><html><head><meta charset="utf-8">
        <style>[contenteditable] { min-height: 40px; white-space: pre-wrap; }</style>
        </head><body>
        <section class="componentsRightPanelwrapper"><div data-e2e="msg-input">
          <div id="editor" contenteditable="true" data-slate-editor="true"></div>
        </div></section>
        <script>
          window.inputEvents = 0;
          document.addEventListener('input', () => window.inputEvents++);
        </script>
        </body></html>
    """)
    try:
        yield page
    finally:
        context.close()


@pytest.mark.parametrize("placeholder", ["", '<span data-slate-zero-width="n">\ufeff<br></span>'])
@pytest.mark.parametrize("message", [
    "第一行：你好 👋🏽\n第二行 👨‍👩‍👧‍👦 🔥",
    "第一行：你好 👋🏽\n\n第二段 👨‍👩‍👧‍👦 🔥\n  保留前后的空格  ",
])
def test_empty_slate_editor_preserves_multiline_and_emoji(page, placeholder, message):
    editor = page.locator("#editor")
    editor.evaluate("(element, html) => { element.innerHTML = html; }", placeholder)
    adapter = DouyinDOMAdapter()

    assert adapter.prepare_message(page, message) is None

    assert adapter._editor_text(editor) == message
    # Chromium's innerText counts a blank <div><br></div> as two line breaks.
    # Ordinary multiple lines have an independent native readback as well.
    if "\n\n" not in message:
        assert editor.inner_text() == message
    assert page.evaluate("window.inputEvents") > 0


@pytest.mark.parametrize("draft", ["原有草稿 📝\n请保留这行", "这次打算发送的消息"])
@pytest.mark.parametrize("inside_placeholder", [False, True])
def test_existing_draft_is_rejected_without_dom_or_input_changes(page, draft, inside_placeholder):
    editor = page.locator("#editor")
    editor.evaluate("""(element, {text, insidePlaceholder}) => {
        if (insidePlaceholder) {
            const span = document.createElement('span');
            span.dataset.slateZeroWidth = 'n';
            span.textContent = text;
            element.replaceChildren(span);
        } else {
            element.textContent = text;
        }
    }""", {"text": draft, "insidePlaceholder": inside_placeholder})
    before_html = editor.inner_html()

    with pytest.raises(BrowserError, match="草稿"):
        DouyinDOMAdapter().prepare_message(page, "这次打算发送的消息")

    assert editor.inner_text() == draft
    assert editor.inner_html() == before_html
    assert page.evaluate("window.inputEvents") == 0


def test_multiple_visible_editors_are_rejected_without_mutation(page):
    page.locator("#editor").evaluate("""element => {
        const second = element.cloneNode(false);
        second.id = 'second-editor';
        element.parentElement.appendChild(second);
    }""")

    with pytest.raises(UnsupportedPage, match="多个"):
        DouyinDOMAdapter().prepare_message(page, "不应填入任何输入框")

    assert page.locator("#editor").inner_text() == ""
    assert page.locator("#second-editor").inner_text() == ""
    assert page.evaluate("window.inputEvents") == 0


def test_hidden_editor_does_not_replace_the_unique_visible_editor(page):
    page.locator("#editor").evaluate("""element => {
        const hidden = element.cloneNode(false);
        hidden.id = 'hidden-editor';
        hidden.style.display = 'none';
        hidden.textContent = '隐藏输入框的草稿';
        element.parentElement.appendChild(hidden);
    }""")

    DouyinDOMAdapter().prepare_message(page, "可见输入框 👋\n第二行")

    assert page.locator("#editor").inner_text() == "可见输入框 👋\n第二行"
    assert page.locator("#hidden-editor").text_content() == "隐藏输入框的草稿"


def install_controlled_ace_editor(page, initial_text=""):
    """Render fake controlled state from native beforeinput into the line shape."""
    page.locator("#editor").evaluate(r"""(editor, initialText) => {
        function render(text) {
            const lines = text.split('\n').map(value => {
                const line = document.createElement('div');
                line.className = 'ace-line';
                line.dataset.node = 'true';
                const body = document.createElement('span');
                body.dataset.string = 'true';
                body.dataset.leaf = 'true';
                body.textContent = value;
                const sentinel = document.createElement('span');
                sentinel.dataset.string = 'true';
                sentinel.dataset.enter = 'true';
                sentinel.dataset.leaf = 'true';
                sentinel.textContent = '\u200b';
                line.append(body, sentinel);
                return line;
            });
            editor.replaceChildren(...lines);
        }
        render(initialText);
        window.controlledInsertEvents = 0;
        window.backwardDeletionSelections = [];
        window.editorKeys = [];
        editor.addEventListener('keydown', event => window.editorKeys.push(event.key));
        editor.addEventListener('beforeinput', event => {
            if (event.inputType === 'insertText' && typeof event.data === 'string') {
                // One native beforeinput contains the complete multiline value;
                // Chromium's subsequent input events otherwise arrive per line.
                event.preventDefault();
                window.controlledInsertEvents++;
                render(event.data);
            } else if (event.inputType === 'deleteContentForward') {
                // The observed controlled editor leaves fill('') unchanged.
                event.preventDefault();
            } else if (event.inputType === 'deleteContentBackward') {
                event.preventDefault();
                window.backwardDeletionSelections.push(window.getSelection().toString());
                render('');
            }
        });
    }""", initial_text)


@pytest.mark.parametrize("message", [
    "合成火花测试 🔥",
    "第一行：你好 👋🏽\n第二行 👨‍👩‍👧‍👦",
    "第一段\n\n保留空白段落 🔥",
    "保留正文中的\u200b零宽字符 🔥",
])
def test_controlled_ace_editor_keeps_exact_body_and_ignores_line_sentinels(page, message):
    install_controlled_ace_editor(page)
    adapter = DouyinDOMAdapter()
    editor = page.locator("#editor")
    assert adapter._editor_text(editor) == ""

    adapter.prepare_message(page, message)

    assert adapter._editor_text(editor) == message
    body = editor.locator(".ace-line > span:not([data-enter])")
    assert body.all_text_contents() == message.split("\n")
    sentinels = editor.locator(".ace-line > span[data-enter='true']")
    assert sentinels.all_text_contents() == ["\u200b"] * len(message.split("\n"))
    assert page.evaluate("window.controlledInsertEvents") == 1


@pytest.mark.parametrize("draft", ["标记内的既有草稿", "\u200b标记内的草稿\u200b"])
def test_ace_line_marker_with_real_draft_is_not_discarded(page, draft):
    install_controlled_ace_editor(page)
    editor = page.locator("#editor")
    editor.locator("[data-enter]").evaluate("(node, text) => { node.textContent = text; }", draft)
    original = editor.inner_html()

    with pytest.raises(BrowserError, match="草稿"):
        DouyinDOMAdapter().prepare_message(page, "新的合成消息")

    assert editor.inner_html() == original
    assert editor.locator("[data-enter]").text_content() == draft
    assert page.evaluate("window.inputEvents") == 0


@pytest.mark.parametrize("draft", ["\u200b", "正文内的\u200b草稿"])
def test_zero_width_characters_in_ace_body_are_existing_draft(page, draft):
    install_controlled_ace_editor(page, draft)
    adapter = DouyinDOMAdapter()
    editor = page.locator("#editor")
    original = editor.inner_html()
    assert adapter._editor_text(editor) == draft

    with pytest.raises(BrowserError, match="草稿"):
        adapter.prepare_message(page, "不能覆盖正文")

    assert editor.inner_html() == original
    assert page.evaluate("window.inputEvents") == 0



def add_message(page, **overrides):
    """A deliberately tiny React-props contract attached to a synthetic row."""
    message = {
        "serverId": "200", "clientId": "new-client", "serverStatus": 0,
        "isFromMe": True, "secSender": "account_a",
        "createdAt": int(time.time() * 1000), "text": "本地测试消息 🔥",
    }
    message.update(overrides)
    page.evaluate("""message => {
        const row = document.createElement('article');
        row.className = 'messageMessageBoxmessageBox';
        const text = document.createElement('p');
        text.dataset.e2e = 'msg-item-content';
        text.textContent = message.text;
        row.appendChild(text);
        const metadata = document.createElement('span');
        metadata.textContent = '12:34 已读';
        row.appendChild(metadata);
        message.createdAt = new Date(message.createdAt);
        row.__reactProps$fixture = {children: [null, {props: {
            children: [{props: {children: [null, {props: {message}}]}}]
        }}]};
        document.querySelector('.componentsRightPanelwrapper').appendChild(row);
    }""", message)


@pytest.fixture
def conversation(page):
    page.evaluate("""() => {
        const dialog = document.querySelector('.componentsRightPanelwrapper');
        const header = document.createElement('header');
        header.className = 'RightPanelHeaderuser';
        header.textContent = '任意显示名，身份只由绑定字段决定';
        header.__reactProps$fixture = {children: [{props: {
            conversation: {type: 1, toParticipantSecUserId: 'contact_a'}
        }}]};
        dialog.prepend(header);
        const script = document.createElement('script');
        script.id = 'RENDER_DATA';
        script.type = 'application/json';
        script.textContent = JSON.stringify({app: {user: {
            isLogin: true, statusCode: 0, info: {secUid: 'account_a', nickname: '合成账号'}
        }}});
        document.head.appendChild(script);
        const button = document.createElement('button');
        button.className = 'e2e-send-msg-btn';
        button.textContent = '仅记录本地点击';
        window.syntheticClicks = 0;
        button.onclick = () => { window.syntheticClicks++; };
        document.querySelector('[data-e2e="msg-input"]').appendChild(button);
    }""")
    add_message(page, serverId="100", clientId="old-client", text="旧消息")
    adapter = DouyinDOMAdapter()
    before = adapter.message_snapshot(page)
    assert before == {"100"}
    assert adapter.conversation_identity(page) == "contact_a"
    adapter.prepare_message(page, "本地测试消息 🔥")
    return adapter, before


def test_receipt_reads_only_new_own_message_body_from_rendered_row(page, conversation):
    adapter, before = conversation
    adapter.trigger_send(page)
    assert page.evaluate("window.syntheticClicks") == 1
    assert adapter.confirm_message(page, before, "本地测试消息 🔥", "contact_a") is None
    add_message(page)

    receipt = adapter.confirm_message(page, before, "本地测试消息 🔥", "contact_a")

    assert receipt["status"] == "confirmed"
    assert receipt["message_id"] == "200"
    assert receipt["identity"] == "contact_a"


@pytest.mark.parametrize("overrides", [
    {"serverId": "100"},
    {"clientId": "old-client"},
    {"secSender": "another_account"},
    {"isFromMe": False},
    {"serverStatus": 1},
    {"createdAt": 1},
    {"text": "另一条消息"},
])
def test_unrelated_or_unacknowledged_rows_cannot_confirm(page, conversation, overrides):
    adapter, before = conversation
    adapter.trigger_send(page)
    add_message(page, **overrides)

    assert adapter.confirm_message(page, before, "本地测试消息 🔥", "contact_a") is None


def test_two_matching_new_receipts_remain_ambiguous(page, conversation):
    adapter, before = conversation
    adapter.trigger_send(page)
    add_message(page)
    add_message(page, serverId="201", clientId="another-new-client")

    with pytest.raises(UnsupportedPage, match="多个"):
        adapter.confirm_message(page, before, "本地测试消息 🔥", "contact_a")


def test_changed_conversation_cannot_trigger_button(page, conversation):
    adapter, _ = conversation
    page.locator("header").evaluate("""header => {
        header.__reactProps$fixture.children[0].props.conversation.toParticipantSecUserId = 'contact_b';
    }""")

    with pytest.raises(BrowserError, match="对象发生变化"):
        adapter.trigger_send(page)

    assert page.evaluate("window.syntheticClicks") == 0


def test_account_changed_after_submission_cannot_confirm_another_sender(page, conversation):
    adapter, before = conversation
    adapter.trigger_send(page)
    page.locator("#RENDER_DATA").evaluate("""script => {
        const state = JSON.parse(script.textContent);
        state.app.user.info.secUid = 'account_b';
        script.textContent = JSON.stringify(state);
    }""")
    add_message(page, secSender="account_b")

    with pytest.raises(LoginRequired):
        adapter.confirm_message(page, before, "本地测试消息 🔥", "contact_a")


def test_discard_owned_draft_uses_selected_backspace_when_fill_empty_is_ignored(page, conversation):
    adapter, _ = conversation
    draft = "本地测试消息 🔥"
    install_controlled_ace_editor(page, draft)
    editor = page.locator("#editor")
    editor.fill("")
    assert adapter._editor_text(editor) == draft

    adapter.discard_prepared(page)

    assert adapter._editor_text(editor) == ""
    assert page.evaluate("window.editorKeys").count("Backspace") == 1
    assert page.evaluate("window.backwardDeletionSelections") == [draft + "\u200b"]
    assert editor.locator("[data-enter='true']").text_content() == "\u200b"


@pytest.mark.parametrize("changed", ["message", "identity", "submitted"])
def test_discard_does_not_touch_changed_or_already_submitted_draft(page, conversation, changed):
    adapter, _ = conversation
    draft = "用户改过的草稿" if changed == "message" else "本地测试消息 🔥"
    install_controlled_ace_editor(page, draft)
    if changed == "identity":
        page.locator("header").evaluate("""header => {
            header.__reactProps$fixture.children[0].props.conversation.toParticipantSecUserId = 'contact_b';
        }""")
    elif changed == "submitted":
        adapter.trigger_send(page)
    editor = page.locator("#editor")
    original = editor.inner_html()

    adapter.discard_prepared(page)

    assert editor.inner_html() == original
    assert page.evaluate("window.editorKeys") == []
    assert page.evaluate("window.backwardDeletionSelections") == []


@pytest.mark.parametrize("message_group,message_type", [("group-a", 2), ("group-b", 2), ("group-a", 1)])
def test_group_receipt_reads_message_conversation_id_and_type(page, conversation, message_group, message_type):
    adapter, _ = conversation
    page.evaluate("""() => {
        document.querySelector('#editor').textContent = '';
        document.querySelector('header').__reactProps$fixture.children[0].props.conversation = {
            id: 'group-a', type: 2, toParticipantSecUserId: ''
        };
        for (const row of document.querySelectorAll('.messageMessageBoxmessageBox')) {
            const m = row.__reactProps$fixture.children[1].props.children[0].props.children[1].props.message;
            m.conversationId = 'group-a';
            m.conversationType = 2;
        }
    }""")
    before = adapter.message_snapshot(page)
    adapter.prepare_message(page, "本地测试消息 🔥")
    adapter.trigger_send(page)
    add_message(page, conversationId=message_group, conversationType=message_type)
    receipt = adapter.confirm_message(page, before, "本地测试消息 🔥", group_identity("group-a"))
    assert bool(receipt) is (message_group == "group-a" and message_type == 2)


def install_chat_list(page, conversations, *, height=400, on_click="open"):
    """A virtualized conversation list like /chat: only rows in view are rendered."""
    page.evaluate("""([data, height, onClick]) => {
        const script = document.createElement('script');
        script.id = 'RENDER_DATA';
        script.type = 'application/json';
        script.textContent = JSON.stringify({app: {user: {
            isLogin: true, statusCode: 0, info: {secUid: 'account_a', nickname: '合成账号'}
        }}});
        document.head.appendChild(script);
        const panel = document.querySelector('.componentsRightPanelwrapper');
        const header = document.createElement('header');
        header.className = 'RightPanelHeaderuser';
        header.textContent = '会话头部';
        header.__reactProps$fixture = {children: [{props: {conversation: null}}]};
        panel.prepend(header);
        const wrap = document.createElement('div');
        wrap.className = 'conversationConversationListwrapper';
        wrap.style.cssText = `height:${height}px;overflow:auto;position:relative`;
        const inner = document.createElement('div');
        inner.style.position = 'relative';
        inner.style.height = (data.length * 60) + 'px';
        wrap.appendChild(inner);
        document.body.prepend(wrap);
        window.listClicks = [];
        function render() {
            inner.textContent = '';
            const first = Math.max(0, Math.floor(wrap.scrollTop / 60) - 2);
            const last = Math.min(data.length, Math.ceil((wrap.scrollTop + height) / 60) + 2);
            for (let i = first; i < last; i++) {
                const c = data[i];
                const row = document.createElement('div');
                row.dataset.e2e = 'conversation-item';
                row.style.cssText = `position:absolute;top:${i * 60}px;height:60px;left:0;right:0;overflow:hidden`;
                const title = document.createElement('div');
                title.className = 'conversationConversationItemtitle';
                title.textContent = c.name;
                row.appendChild(title);
                for (const text of [c.spark, c.time, '预览']) {
                    if (text === null || text === undefined) continue;
                    const line = document.createElement('div');
                    line.textContent = String(text);
                    row.appendChild(line);
                }
                row.__reactProps$fixture = {children: [{props: {children: {props: {conversation: c.conversation}}}}]};
                row.onclick = () => {
                    window.listClicks.push(i);
                    const shown = onClick === 'wrong'
                        ? {type: 1, toParticipantSecUserId: 'someone_else'} : c.conversation;
                    header.__reactProps$fixture.children[0].props.conversation = shown;
                };
                inner.appendChild(row);
            }
        }
        wrap.addEventListener('scroll', render);
        render();
    }""", [conversations, height, on_click])


def synthetic_conversations(count):
    items = []
    for i in range(count):
        if i % 5 == 0:
            conversation = {"type": 2, "id": f"group-{i}", "toParticipantSecUserId": ""}
        else:
            conversation = {"type": 1, "id": f"0:1:{i}", "toParticipantSecUserId": f"contact_{i}"}
        items.append({"name": f"会话{i}", "spark": i if i % 3 == 0 else None, "time": f"{i}分钟前",
                      "conversation": conversation})
    return items


def test_scan_reads_every_conversation_from_a_virtualized_list(page):
    items = synthetic_conversations(60)
    items.insert(7, {"name": "我自己", "spark": None, "time": "",
                     "conversation": {"type": 1, "id": "self", "toParticipantSecUserId": "account_a"}})
    items.insert(9, {"name": "坏数据", "spark": None, "time": "", "conversation": {"type": 3, "id": "x"}})
    install_chat_list(page, items)

    found = DouyinDOMAdapter().scan_conversations(page)

    identities = {row["identity"] for row in found}
    assert len(found) == 60 == len(identities)
    assert "account_a" not in identities
    assert group_identity("group-0") in identities and "contact_59" in identities
    by_id = {row["identity"]: row for row in found}
    assert by_id["contact_3"] == {"kind": "direct", "identity": "contact_3", "name": "会话3", "spark": 3, "time": "3分钟前"}
    assert by_id[group_identity("group-5")]["kind"] == "group"
    assert by_id["contact_1"]["spark"] is None and by_id["contact_1"]["time"] == "1分钟前"
    assert page.evaluate("window.listClicks") == []


def test_select_scrolls_to_a_far_target_and_verifies_the_header(page):
    install_chat_list(page, synthetic_conversations(60))
    adapter = DouyinDOMAdapter()

    adapter.select_conversation(page, "direct", "contact_58")

    assert page.evaluate("window.listClicks") == [58]
    assert adapter.conversation_identity(page) == "contact_58"


def test_select_group_uses_conversation_id(page):
    install_chat_list(page, synthetic_conversations(30))

    DouyinDOMAdapter().select_conversation(page, "group", group_identity("group-25"))

    assert page.evaluate("window.listClicks") == [25]


def test_already_open_target_is_reused_without_clicking(page):
    install_chat_list(page, synthetic_conversations(10))
    adapter = DouyinDOMAdapter()
    adapter.select_conversation(page, "direct", "contact_2")

    adapter.select_conversation(page, "direct", "contact_2")

    assert page.evaluate("window.listClicks") == [2]


def test_missing_target_is_reported_without_clicking(page):
    install_chat_list(page, synthetic_conversations(20))

    with pytest.raises(TargetMissing):
        DouyinDOMAdapter().select_conversation(page, "direct", "contact_404")

    assert page.evaluate("window.listClicks") == []


def test_duplicate_identity_in_list_is_rejected_without_clicking(page):
    items = synthetic_conversations(6)
    items.append(dict(items[2]))
    install_chat_list(page, items, height=600)

    with pytest.raises(UnsupportedPage, match="重复"):
        DouyinDOMAdapter().select_conversation(page, "direct", "contact_2")

    assert page.evaluate("window.listClicks") == []


def test_header_for_another_conversation_after_click_stops(page):
    install_chat_list(page, synthetic_conversations(6), on_click="wrong")

    with pytest.raises(BrowserError, match="不一致"):
        DouyinDOMAdapter().select_conversation(page, "direct", "contact_1")
