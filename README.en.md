# DouyinFire

[简体中文](README.md) | [English](README.en.md)

A local Mac app for keeping Douyin chat streaks alive. Sync your direct-message conversations in a web page, switch on the ones you want to keep going, and the app sends a message every day on schedule. You can also send a text or share a video by hand at any time. Everyday use does not require a terminal.

- **Talks to the messaging API directly:** Sending and confirmation go through the HTTP API used by Douyin's web messenger. Nothing is clicked and no page elements are read, so Douyin redesigning its pages does not break sending.
- **Conversation list:** Sync all direct chats and groups in one click, search them, and toggle the streak for each one.
- **Receipts for every send:** Each message is checked against the platform's receipt and read back from the chat. If the outcome is unclear, the app stops and asks you to check instead of resending blindly.
- **Multiple accounts:** Each account's login is stored separately on your Mac.

No large language models, no pixel coordinates.

## Installation

The app currently needs to be built from source on macOS. The steps below use **Python 3.13** and have been verified on Apple Silicon Macs. The generated app includes Python and Chromium, so everyday use requires no separate runtime installation.

Run once in Terminal:

```bash
git clone https://github.com/lazymicezhu/DouyinFire.git
cd DouyinFire
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r scripts/requirements-build.txt
python -m playwright install chromium
python scripts/build_macos.py --output "$HOME/Applications"
```

Then double-click `~/Applications/DouyinFire.app`. It opens the local control page at `http://127.0.0.1:8765/`. The app is locally signed and not notarized by Apple. Keep it in a folder on your Mac that is not synced, since iCloud and similar services can interfere with its signature and operation.

## Getting started

1. **Add an account and log in:** Name the account, click "扫码登录" (Scan to log in), and scan the QR code or complete the platform check in the browser window.
2. **Sync conversations:** Click "同步会话" (Sync conversations) to read all direct chats and groups for this account. This only reads; it never sends.
3. **Turn on streaks:** Find the conversations you want and switch on the toggle on the right. Use the search box and the All / Direct / Group / On filters, or select several and turn them on or off together.
4. **Set the message:** Fill in the default message at the top. Open a conversation to give it its own message; leave it empty to use the default.
5. **Test once:** Select a single conversation, click "发送给选中" (Send to selected) in the bottom bar, and check in Douyin that it arrived before turning on daily sending.

## Sending by hand

The bottom bar has two modes:

- **Text (发文字):** Conversations with their own message get that message; the rest get the default message.
- **Share video (分享视频):** Paste a Douyin video link or share code. Each conversation receives a video card with no text.

"发送给已开启" sends to every conversation with the streak switched on; "发送给选中" sends only to the selected ones. A manual send always goes out, even if that conversation already received a message today. Click "停止" (Stop) to cancel a run.

## Daily sending

In Settings → 每日自动续火 (Daily streaks), switch on "每天自动发送", pick a time, and save. It is off by default, and the default time zone is Hong Kong.

- **Random offset:** Sends at a random time within this many minutes of the set time. Default 20.
- **Interval:** Minimum number of seconds between two sends.
- **No duplicates:** The daily run only covers conversations with the streak switched on and skips any that already have a confirmed send today.
- **Multiple accounts:** Every account with "参与每日自动发送" switched on is included.

Background service:

- **Closing the page:** The background service keeps running.
- **After a restart:** In Settings → 后台服务, click "登录后自动运行" so the service starts when you log in to macOS.
- **Sleep:** Nothing runs while the Mac sleeps. After waking, a missed run is made up only within that day's catch-up window (180 minutes by default). Earlier days are not made up.
- **Quit background (退出后台):** Stops the background service, including daily sending. Open the app again to resume.

## Send results

| Status | Meaning |
| --- | --- |
| Sent (已发送) | The platform's receipt confirms the message is in the conversation. |
| Skipped (已跳过) | For example, the daily run found a send already made today. |
| Not sent (未发送) | The platform refused or something failed before sending. The message did not go out; you can send again after checking the reason. |
| Needs checking (待核实) | The message may have been sent, but no complete receipt came back, for example because the network dropped mid-send. |

Handle "Needs checking" entries under 发送记录 (History): look in Douyin first, then click "看到了，已发出" (It was sent) or "没发出，允许再发" (Not sent, allow resending). Choosing "not sent" only lifts the block. Nothing is resent automatically; it goes out the next time you send by hand.

## How it works

Sending does not go through the user interface. A run goes roughly like this:

1. Take the messaging API cookies from the login stored by the app.
2. Call the messenger's sync API to fetch all conversations, check which account is logged in, and find each target conversation by name.
3. When sharing a video, open the video page once in a headless browser and read the cover, title and other details from the page's own requests to build the card. Nothing is clicked.
4. For each conversation: get a fresh send ticket, call the send API, check the message ID in the receipt, and read recent messages to confirm it is in the chat.

The API uses protobuf; the code is in `douyinfire/imapi.py`. Logging in and syncing the conversation list still use the browser page.

This is an internal API of Douyin's web app, not a public one, and Douyin can change it at any time. If it changes, the app reports "login expired" or "refused by platform" and stops, without sending duplicates.

## FAQ

**A contact or group is missing from the list?**

Click "同步会话" again. If it is still missing, send the person a message or open the conversation in Douyin, then sync once more.

**Login expired or a CAPTCHA appeared?**

In Settings → 当前账号 (Current account), click "重新登录" (Log in again) and complete the platform check. The app does not bypass CAPTCHAs.

**Where are accounts and send records stored?**

In `~/Library/Application Support/DouyinFire/` by default. Configuration, login state and send records all stay on your Mac. Do not commit this folder to a repository, and do not sync or replace it while the app is running.

**How do I update or move the app?**

In Settings → 后台服务, click "退出后台" first, then rebuild or move the app. After reopening it, check that daily sending and start-at-login are still on if you want automatic runs.

## Development

In the project's virtual environment with dependencies installed, you can run the source or the tests directly:

```bash
python -m douyinfire.desktop
python -m pytest -q
python -m douyinfire.cli doctor
```

Automated tests use synthetic data and a simulated messaging API and never send messages to real contacts. `doctor` only checks the browser runtime; it does not log in to Douyin or send messages. See [config/douyinfire.example.yaml](config/douyinfire.example.yaml) for an example configuration.

<details>
<summary>A note from the author</summary>

> **A note from the author**
>
> Thank you all for your support! I started this project a year ago, when I was first learning Python and wanted to try building something that worked with a browser.
>
> I happened to need a way to keep my Douyin streaks going, so I built this project. I remember using very basic element locators back then. I never expected it to get so many stars—at least, it feels like a lot to me.
>
> An AI agent might now handle a request like this from a single sentence, but I still do not think everything needs to be connected to AI.
>
> I have rambled on a bit. I do not have a formal background in this field, and I often use AI to bring my ideas to life. I have done my best with this update, but there are still plenty of issues. Thank you for your understanding.

</details>
