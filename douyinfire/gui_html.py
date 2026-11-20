"""Single-page local UI. Plain HTML/CSS/JS, no build step, no external assets."""

HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>DouyinFire</title>
<style nonce="__CSP_NONCE__">
:root{--bg:#f5f5f7;--card:#fff;--elev:#fff;--text:#1d1d1f;--muted:#6e6e73;--faint:#a1a1a6;--line:rgba(0,0,0,.08);--hover:rgba(0,0,0,.035);
--accent:#f2542d;--accent-soft:rgba(242,84,45,.12);--primary:#1d1d1f;--on-primary:#fff;--ok:#1f9d55;--warn:#c77700;--bad:#d93025;
--shadow:0 1px 2px rgba(0,0,0,.04),0 8px 24px rgba(0,0,0,.06);--blur:rgba(245,245,247,.78);--r:14px}
@media (prefers-color-scheme:dark){:root{--bg:#0b0b0c;--card:#161618;--elev:#1c1c1f;--text:#f5f5f7;--muted:#8e8e93;--faint:#5c5c61;--line:rgba(255,255,255,.08);--hover:rgba(255,255,255,.04);
--accent:#ff6a45;--accent-soft:rgba(255,106,69,.16);--primary:#f5f5f7;--on-primary:#111;--ok:#34c76f;--warn:#f0a020;--bad:#ff5b4f;--shadow:0 1px 2px rgba(0,0,0,.3),0 12px 32px rgba(0,0,0,.35);--blur:rgba(11,11,12,.75)}}
*{box-sizing:border-box}html,body{margin:0}
body{background:var(--bg);color:var(--text);font:14px/1.5 -apple-system,BlinkMacSystemFont,"SF Pro Text","PingFang SC","Hiragino Sans GB","Microsoft YaHei",system-ui,sans-serif;-webkit-font-smoothing:antialiased;padding-bottom:150px}
button,input,select{font:inherit;color:inherit}
button{cursor:pointer;border:0;background:none}
button:disabled{cursor:default;opacity:.45}
input[type=text],input[type=url],input[type=number],input[type=time],input[type=search],select{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 11px;outline:none;min-width:0;transition:border-color .15s,box-shadow .15s}
input:focus,select:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.hidden{display:none!important}
.btn{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 14px;border-radius:10px;font-weight:500;white-space:nowrap;transition:background .15s,opacity .15s,transform .05s}
.btn:active:not(:disabled){transform:scale(.98)}
.btn.primary{background:var(--primary);color:var(--on-primary)}
.btn.accent{background:var(--accent);color:#fff}
.btn.ghost{background:var(--hover);}
.btn.ghost:hover:not(:disabled){background:var(--line)}
.btn.plain{padding:0 8px;color:var(--muted)}.btn.plain:hover{color:var(--text)}
.btn.danger{color:var(--bad);background:var(--hover)}
.btn.sm{height:28px;padding:0 10px;font-size:13px;border-radius:8px}
/* top bar */
header{position:sticky;top:0;z-index:20;background:var(--blur);backdrop-filter:saturate(180%) blur(20px);-webkit-backdrop-filter:saturate(180%) blur(20px);border-bottom:1px solid var(--line)}
.top{max-width:920px;margin:0 auto;height:56px;display:flex;align-items:center;gap:12px;padding:0 20px}
.brand{display:flex;align-items:center;gap:8px;font-weight:650;font-size:15px;letter-spacing:-.01em}
.brand i{width:22px;height:22px;border-radius:7px;background:linear-gradient(135deg,#ff8a3d,#f2542d 60%,#d9363e);display:inline-block;position:relative}
.brand i:after{content:"";position:absolute;inset:6px 7px 5px;border-radius:50% 50% 45% 45%;background:rgba(255,255,255,.9)}
.acct{border:0;background:transparent;font-weight:500;padding:6px 8px;color:var(--muted);max-width:180px}
.acct:hover{background:var(--hover)}
.spacer{flex:1}
.pill{display:inline-flex;align-items:center;gap:7px;height:28px;padding:0 11px;border-radius:999px;background:var(--hover);font-size:13px;color:var(--muted)}
.dot{width:7px;height:7px;border-radius:50%;background:var(--faint)}
.dot.ok{background:var(--ok);box-shadow:0 0 0 3px color-mix(in srgb,var(--ok) 20%,transparent)}
.dot.warn{background:var(--warn)}.dot.bad{background:var(--bad)}
.icon-btn{width:34px;height:34px;border-radius:10px;display:inline-grid;place-items:center;color:var(--muted)}
.icon-btn:hover{background:var(--hover);color:var(--text)}
.icon-btn svg{width:18px;height:18px}
/* main */
main{max-width:920px;margin:0 auto;padding:22px 20px 0}
.notice{display:flex;align-items:center;gap:10px;padding:11px 14px;border-radius:12px;margin-bottom:14px;background:var(--card);border:1px solid var(--line);box-shadow:var(--shadow)}
.notice.warn{border-color:color-mix(in srgb,var(--warn) 40%,transparent)}
.notice.bad{border-color:color-mix(in srgb,var(--bad) 40%,transparent)}
.notice .grow{flex:1;white-space:pre-wrap}
.title{display:flex;align-items:flex-end;gap:12px;margin:6px 0 16px}
.title h1{margin:0;font-size:26px;letter-spacing:-.02em;font-weight:680}
.title .sub{color:var(--muted);font-size:13px;padding-bottom:4px}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--shadow)}
.default-msg{display:flex;align-items:center;gap:12px;padding:12px 14px;margin-bottom:14px}
.default-msg label{color:var(--muted);font-size:13px;white-space:nowrap}
.default-msg input{flex:1;border-color:transparent;background:var(--hover)}
.default-msg .saved{font-size:12px;color:var(--faint);min-width:42px;text-align:right}
.toolbar{display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.search{position:relative;flex:1;min-width:180px}
.search input{width:100%;padding-left:32px;background:var(--hover);border-color:transparent}
.search svg{position:absolute;left:10px;top:50%;width:15px;height:15px;transform:translateY(-50%);color:var(--faint)}
.seg{display:inline-flex;background:var(--hover);border-radius:10px;padding:3px;gap:2px}
.seg button{height:28px;padding:0 11px;border-radius:8px;color:var(--muted);font-size:13px;font-weight:500;white-space:nowrap}
.seg button.on{background:var(--elev);color:var(--text);box-shadow:0 1px 3px rgba(0,0,0,.12)}
.seg button em{font-style:normal;color:var(--faint);margin-left:4px;font-size:12px}
.syncwrap{display:flex;align-items:center;gap:8px}
.synced{font-size:12px;color:var(--faint);white-space:nowrap}
.bulk{display:flex;align-items:center;gap:8px;padding:8px 14px;border-bottom:1px solid var(--line);background:var(--accent-soft);font-size:13px}
.bulk .grow{flex:1}
.list{min-height:120px}
.row{display:grid;grid-template-columns:22px 38px 1fr auto auto;align-items:center;gap:12px;padding:10px 14px;border-bottom:1px solid var(--line);transition:background .12s}
.row:last-child{border-bottom:0}
.row:hover{background:var(--hover)}
.row.sel{background:var(--accent-soft)}
.check{display:grid;place-items:center;cursor:pointer}
.check input{appearance:none;width:17px;height:17px;border-radius:5px;border:1.5px solid var(--faint);margin:0;display:grid;place-items:center;cursor:pointer;transition:all .12s}
.check input:checked{background:var(--accent);border-color:var(--accent)}
.check input:checked:after{content:"";width:5px;height:9px;border:solid #fff;border-width:0 2px 2px 0;transform:translateY(-1px) rotate(45deg)}
.check input:indeterminate{background:var(--accent);border-color:var(--accent)}
.check input:indeterminate:after{content:"";width:8px;height:2px;background:#fff}
.av{width:38px;height:38px;border-radius:50%;display:grid;place-items:center;font-weight:600;font-size:15px;color:#fff;background:hsl(var(--h) 45% 55%)}
.av.group{border-radius:11px}
.who{min-width:0;cursor:pointer}
.l1{display:flex;align-items:center;gap:6px;min-width:0}
.name{font-weight:550;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tag{font-size:11px;padding:1px 6px;border-radius:5px;background:var(--hover);color:var(--muted);white-space:nowrap;flex:none}
.l2{font-size:12.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.l2 .st-ok{color:var(--ok)}.l2 .st-bad{color:var(--bad)}.l2 .st-warn{color:var(--warn)}.l2 .st-run{color:var(--accent)}
.spark{font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap;min-width:48px;text-align:right}
.spark b{font-weight:600;color:var(--accent)}
.switch{position:relative;width:40px;height:24px;flex:none;cursor:pointer}
.switch input{position:absolute;opacity:0;inset:0;margin:0;cursor:pointer}
.switch span{position:absolute;inset:0;border-radius:999px;background:var(--line);transition:background .2s}
.switch span:after{content:"";position:absolute;top:2px;left:2px;width:20px;height:20px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.25);transition:transform .2s cubic-bezier(.3,.7,.4,1)}
.switch input:checked+span{background:var(--accent)}
.switch input:checked+span:after{transform:translateX(16px)}
.switch input:focus-visible+span{box-shadow:0 0 0 3px var(--accent-soft)}
.editor{display:flex;gap:8px;align-items:center;padding:0 14px 12px 98px;border-bottom:1px solid var(--line);background:var(--hover)}
.editor input{flex:1}
.editor small{color:var(--faint)}
.empty{padding:56px 20px;text-align:center;color:var(--muted)}
.empty h3{margin:0 0 6px;color:var(--text);font-size:17px;font-weight:600}
.empty p{margin:0 0 18px}
.empty .row-inline{display:flex;gap:8px;justify-content:center}
/* send bar */
.bar{position:fixed;left:0;right:0;bottom:0;z-index:15;padding:0 20px 18px;pointer-events:none}
.bar-in{pointer-events:auto;max-width:880px;margin:0 auto;background:var(--blur);backdrop-filter:saturate(180%) blur(24px);-webkit-backdrop-filter:saturate(180%) blur(24px);border:1px solid var(--line);border-radius:18px;box-shadow:0 10px 40px rgba(0,0,0,.14);padding:12px}
.bar-row{display:flex;align-items:center;gap:10px}
.bar-row .grow{flex:1;min-width:0}
.bar-hint{font-size:13px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bar input{width:100%}
.prog{height:4px;border-radius:999px;background:var(--line);overflow:hidden;margin-top:10px}
.prog i{display:block;height:100%;background:var(--accent);border-radius:999px;transition:width .4s}
.prog.indet i{width:30%!important;animation:ind 1.2s ease-in-out infinite}
@keyframes ind{0%{transform:translateX(-100%)}100%{transform:translateX(340%)}}
.status-line{font-size:13.5px;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.status-line small{color:var(--muted);font-weight:400;margin-left:6px}
.spin{width:14px;height:14px;border-radius:50%;border:2px solid var(--accent-soft);border-top-color:var(--accent);animation:sp .8s linear infinite;flex:none}
@keyframes sp{to{transform:rotate(360deg)}}
.sum b{font-weight:600}.sum .ok{color:var(--ok)}.sum .bad{color:var(--bad)}.sum .warn{color:var(--warn)}
/* drawer */
.scrim{position:fixed;inset:0;background:rgba(0,0,0,.25);z-index:30;opacity:0;pointer-events:none;transition:opacity .2s}
.scrim.on{opacity:1;pointer-events:auto}
.drawer{position:fixed;top:0;right:0;bottom:0;width:min(440px,100vw);z-index:31;background:var(--bg);border-left:1px solid var(--line);box-shadow:-20px 0 60px rgba(0,0,0,.15);transform:translateX(105%);transition:transform .28s cubic-bezier(.3,.7,.3,1);display:flex;flex-direction:column}
.drawer.on{transform:none}
.dhead{display:flex;align-items:center;gap:10px;padding:14px 16px;border-bottom:1px solid var(--line)}
.dbody{flex:1;overflow:auto;padding:16px}
.sect{margin-bottom:22px}
.sect h4{margin:0 0 10px;font-size:12px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.field{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:11px 14px;border-bottom:1px solid var(--line)}
.field:last-child{border-bottom:0}
.field span{color:var(--text)}
.field small{display:block;color:var(--muted);font-size:12px}
.field input[type=number]{width:90px}
.hist{padding:12px 14px;border-bottom:1px solid var(--line)}
.hist:last-child{border-bottom:0}
.hist .h1{display:flex;align-items:center;gap:8px}
.hist .h1 strong{flex:1;font-weight:550;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hist p{margin:3px 0 0;font-size:12.5px;color:var(--muted);word-break:break-all}
.badge{font-size:11.5px;padding:2px 8px;border-radius:999px;background:var(--hover);color:var(--muted);white-space:nowrap}
.badge.ok{color:var(--ok);background:color-mix(in srgb,var(--ok) 12%,transparent)}
.badge.bad{color:var(--bad);background:color-mix(in srgb,var(--bad) 12%,transparent)}
.badge.warn{color:var(--warn);background:color-mix(in srgb,var(--warn) 14%,transparent)}
.acts{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}
pre{white-space:pre-wrap;word-break:break-all;font:12px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px;max-height:340px;overflow:auto}
/* modal + toast */
dialog{border:0;padding:0;border-radius:18px;background:var(--elev);color:var(--text);box-shadow:0 30px 80px rgba(0,0,0,.35);width:min(420px,calc(100vw - 40px))}
dialog::backdrop{background:rgba(0,0,0,.3);backdrop-filter:blur(4px)}
.modal{padding:22px}
.modal h3{margin:0 0 8px;font-size:17px}
.modal p{margin:0 0 6px;color:var(--muted);word-break:break-all}
.modal .acts{justify-content:flex-end;margin-top:18px}
.toast{position:fixed;left:50%;bottom:120px;transform:translate(-50%,20px);opacity:0;z-index:40;background:var(--primary);color:var(--on-primary);padding:9px 16px;border-radius:12px;font-size:13.5px;box-shadow:var(--shadow);transition:all .25s;pointer-events:none;max-width:80vw}
.toast.on{opacity:1;transform:translate(-50%,0)}
.toast.bad{background:var(--bad);color:#fff}
@media (max-width:640px){.top{padding:0 12px;gap:6px}.brand span{display:none}main{padding:16px 12px 0}.row{grid-template-columns:22px 34px 1fr auto;gap:10px}.spark{display:none}.editor{padding-left:14px}.bar{padding:0 8px 10px}.title h1{font-size:22px}}
</style></head>
<body>
<header><div class="top">
 <div class="brand"><i></i><span>DouyinFire</span></div>
 <select id="acct" class="acct" aria-label="切换账号"></select>
 <div class="spacer"></div>
 <button id="conn" class="pill" title="点击检查登录状态"><span class="dot" id="connDot"></span><span id="connText">连接中…</span></button>
 <button id="loginBtn" class="btn accent sm hidden">扫码登录</button>
 <button id="openHistory" class="icon-btn" title="发送记录" aria-label="发送记录"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></button>
 <button id="openSettings" class="icon-btn" title="设置" aria-label="设置"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></svg></button>
</div></header>

<main>
 <div id="notices"></div>
 <section id="noUser" class="card empty hidden"><h3>添加一个抖音账号</h3><p>给它起个好认的名字，然后扫码登录。</p><div class="row-inline"><input id="firstName" type="text" maxlength="80" placeholder="例如：我的抖音"><button id="firstAdd" class="btn primary">添加</button></div></section>
 <div id="workspace" class="hidden">
  <div class="title"><h1>续火花</h1><div class="sub" id="titleSub"></div></div>
  <div class="card default-msg"><label for="defMsg">默认消息</label><input id="defMsg" type="text" maxlength="1000" placeholder="没有设置专属消息的会话，都发这一条"><span class="saved" id="defSaved"></span></div>
  <section class="card">
   <div class="toolbar">
    <div class="search"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg><input id="q" type="search" placeholder="搜索会话"></div>
    <div class="seg" id="filters"><button data-f="all" class="on">全部</button><button data-f="direct">私聊</button><button data-f="group">群聊</button><button data-f="on">已开启</button></div>
    <div class="syncwrap"><span class="synced" id="synced"></span><button id="syncBtn" class="btn ghost sm">同步会话</button></div>
   </div>
   <div id="bulk" class="bulk hidden"><label class="check"><input type="checkbox" id="selAll"></label><span class="grow" id="bulkText"></span><button class="btn sm ghost" data-bulk="on">开启续火</button><button class="btn sm ghost" data-bulk="off">关闭续火</button><button class="btn sm plain" data-bulk="clear">取消选择</button></div>
   <div id="list" class="list"></div>
  </section>
 </div>
</main>

<div class="bar" id="bar"><div class="bar-in">
 <div id="composer">
  <div class="bar-row">
   <div class="seg" id="mode"><button data-m="text" class="on">发文字</button><button data-m="video">分享视频</button></div>
   <div class="grow"><div class="bar-hint" id="textHint"></div><input id="videoUrl" class="hidden" type="url" placeholder="粘贴抖音视频链接或分享口令"></div>
   <button id="sendSel" class="btn ghost hidden"></button>
   <button id="sendOn" class="btn primary"></button>
  </div>
 </div>
 <div id="running" class="hidden">
  <div class="bar-row"><div class="spin"></div><div class="grow status-line" id="runText"></div><button id="stopBtn" class="btn danger sm">停止</button></div>
  <div class="prog" id="prog"><i id="progBar"></i></div>
 </div>
 <div id="summary" class="hidden"><div class="bar-row"><div class="grow sum" id="sumText"></div><button class="btn plain sm" id="sumHistory">查看记录</button><button class="btn ghost sm" id="sumClose">好</button></div></div>
</div></div>

<div class="scrim" id="scrim"></div>
<aside class="drawer" id="drawer" aria-label="记录与设置">
 <div class="dhead"><div class="seg" id="tabs"><button data-t="history" class="on">发送记录</button><button data-t="settings">设置</button></div><div class="spacer"></div><button class="icon-btn" id="closeDrawer" aria-label="关闭"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>
 <div class="dbody">
  <div id="tabHistory"><div class="card" id="history"></div></div>
  <div id="tabSettings" class="hidden">
   <div class="sect"><h4>每日自动续火</h4><div class="card">
    <div class="field"><div><span>每天自动发送</span><small id="nextRun"></small></div><label class="switch"><input type="checkbox" id="schEnabled"><span></span></label></div>
    <div class="field"><span>发送时间</span><input type="time" id="schTime"></div>
    <div class="field"><div><span>随机浮动</span><small>在设定时间前后随机，单位分钟</small></div><input type="number" id="schJitter" min="0" max="180"></div>
    <div class="field"><div><span>会话间隔</span><small>两次发送之间至少间隔，单位秒</small></div><input type="number" id="schInterval" min="1" max="3600"></div>
    <div class="field"><span class="synced" id="schState"></span><button class="btn primary sm" id="schSave">保存</button></div>
   </div></div>
   <div class="sect"><h4>当前账号</h4><div class="card">
    <div class="field"><span>显示名称</span><input type="text" id="acctName" maxlength="80"></div>
    <div class="field"><div><span>参与每日自动发送</span><small>关闭后只能手动发送</small></div><label class="switch"><input type="checkbox" id="acctEnabled"><span></span></label></div>
    <div class="field"><span id="acctWho" class="synced"></span><div class="acts" style="margin:0"><button class="btn ghost sm" id="relogin">重新登录</button><button class="btn primary sm" id="acctSave">保存</button></div></div>
   </div></div>
   <div class="sect"><h4>添加账号</h4><div class="card"><div class="field"><input type="text" id="newName" maxlength="80" placeholder="新账号名称" style="flex:1"><button class="btn ghost sm" id="addAcct">添加</button></div></div></div>
   <div class="sect"><h4>后台服务</h4><div class="card">
    <div class="field"><span id="svcStatus" class="synced"></span></div>
    <div class="field"><div class="acts" style="margin:0"><button class="btn ghost sm" id="svcEnable">登录后自动运行</button><button class="btn ghost sm" id="svcDisable">取消自动运行</button><button class="btn danger sm" id="svcExit">退出后台</button></div></div>
   </div></div>
   <div class="sect"><h4>日志</h4><button class="btn ghost sm" id="loadLogs">查看最近日志</button><pre id="logs" class="hidden"></pre></div>
  </div>
 </div>
</aside>

<dialog id="confirm"><div class="modal"><h3 id="cfTitle"></h3><p id="cfBody"></p><div class="acts"><button class="btn ghost" id="cfNo">取消</button><button class="btn primary" id="cfYes">确定</button></div></div></dialog>
<div class="toast" id="toast"></div>

<script nonce="__CSP_NONCE__">
'use strict';
let CSRF='__CSRF_TOKEN__';
const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const S={state:null,uid:localStorage.getItem('douyinfire.account')||'',conv:null,convUid:'',convLoading:false,filter:'all',q:'',sel:new Set(),open:'',mode:'text',
 history:[],histAt:0,lastJob:'',sumClosed:localStorage.getItem('douyinfire.sumClosed')||'',errClosed:'',online:true,listKey:'',pendingList:false};
const key=it=>it.kind+':'+it.identity;

async function api(path,body,retry=true){
 const opt=body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':CSRF},body:JSON.stringify(body)};
 let res;try{res=await fetch(path,opt);}catch{throw Error('连接不到本地服务，请确认 DouyinFire 正在运行。');}
 let data={};try{data=await res.json();}catch{}
 if(res.status===403&&retry&&body!==undefined&&/页面验证/.test(data.error||'')){const s=await api('/api/session');CSRF=s.csrf;return api(path,body,false);}
 if(!res.ok)throw Error(data.error||('请求失败（'+res.status+'）'));
 return data;
}
let toastTimer;
function toast(msg,bad){const t=$('toast');t.textContent=msg;t.className='toast on'+(bad?' bad':'');clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.className='toast'+(bad?' bad':''),bad?4200:2200);}
async function act(fn,okMsg){try{const r=await fn();if(okMsg)toast(okMsg);return r;}catch(e){toast(e.message,true);}finally{refresh();}}
function ask(title,body,yes='确定'){return new Promise(resolve=>{$('cfTitle').textContent=title;$('cfBody').textContent=body;$('cfYes').textContent=yes;const d=$('confirm');
 const done=v=>{d.close();$('cfYes').onclick=$('cfNo').onclick=null;d.oncancel=null;resolve(v);};$('cfYes').onclick=()=>done(true);$('cfNo').onclick=()=>done(false);d.oncancel=()=>done(false);d.showModal();$('cfYes').focus();});}
function rel(iso){if(!iso)return '';const t=new Date(iso);if(isNaN(t))return '';const s=(Date.now()-t)/1000;if(s<60)return '刚刚';if(s<3600)return Math.floor(s/60)+' 分钟前';if(s<86400)return Math.floor(s/3600)+' 小时前';return t.toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});}
function hue(s){let h=0;for(const c of String(s))h=(h*31+c.codePointAt(0))%360;return h;}
const users=()=>S.state?.config?.users||[];
const user=()=>users().find(u=>u.id===S.uid);
const mgr=()=>S.state?.manager||{};
const running=()=>!!mgr().running;
const auth=()=>(S.state?.manager?.auth||{})[S.uid]||{};

/* ---------- data ---------- */
async function refresh(){
 try{S.state=await api('/api/state');S.online=true;}catch(e){S.online=false;renderTop();return;}
 const us=users();if(!us.some(u=>u.id===S.uid)){S.uid=us[0]?.id||'';}
 const m=mgr(),jobKey=m.job_id+(m.running?':run':':done');
 if(S.lastJob&&jobKey!==S.lastJob&&!m.running){loadConv(true);S.histAt=0;}
 S.lastJob=jobKey;
 if(S.uid&&S.convUid!==S.uid&&!S.convLoading)loadConv();
 if(S.uid&&Date.now()-S.histAt>(m.running?3000:6000))loadHistory();
 render();
}
async function loadConv(quiet){
 if(!S.uid)return;const uid=S.uid;S.convLoading=true;
 try{const d=await api('/api/conversations?user_id='+encodeURIComponent(uid));if(uid!==S.uid)return;S.conv=d;S.convUid=uid;
  const keys=new Set(d.items.map(key));for(const k of [...S.sel])if(!keys.has(k))S.sel.delete(k);}
 catch(e){if(!quiet)toast(e.message,true);}
 finally{S.convLoading=false;render();}
}
async function loadHistory(){
 if(!S.uid)return;S.histAt=Date.now();const uid=S.uid;
 try{const d=await api('/api/history?user_id='+encodeURIComponent(uid));if(uid===S.uid){S.history=d.attempts||[];renderHistory();renderNotices();}}catch{}
}
function items(){return S.conv&&S.convUid===S.uid?S.conv.items:[];}
function visible(){const q=S.q.trim().toLowerCase();return items().filter(it=>(S.filter==='all'||(S.filter==='on'?it.enabled:it.kind===S.filter))&&(!q||(it.name||'').toLowerCase().includes(q)||(it.message||'').toLowerCase().includes(q)));}
function liveFor(){const m=mgr(),map={};for(const r of m.live||[])if(r.user_id===S.uid&&r.contact_id)map[r.contact_id]=r;return map;}

/* ---------- render ---------- */
function render(){renderTop();renderNotices();renderMain();renderBar();renderSettings();}
function renderTop(){
 const us=users(),sel=$('acct');
 const k=JSON.stringify(us.map(u=>[u.id,u.name]));if(sel.dataset.k!==k){sel.innerHTML=us.map(u=>`<option value="${esc(u.id)}">${esc(u.name)}</option>`).join('');sel.dataset.k=k;}
 sel.value=S.uid;sel.classList.toggle('hidden',us.length<2);sel.disabled=running();
 const a=auth(),dot=$('connDot'),txt=$('connText');
 if(!S.online){dot.className='dot bad';txt.textContent='本地服务未连接';$('loginBtn').classList.add('hidden');return;}
 if(!S.uid){dot.className='dot';txt.textContent='未添加账号';$('loginBtn').classList.add('hidden');return;}
 const ready=a.status==='ready',need=a.status==='needs_login'||!user()?.identity;
 dot.className='dot'+(ready&&!need?' ok':need?' warn':'');
 txt.textContent=ready&&!need?(a.name||user().name)+' · 已连接':need?'需要登录':'未检查';
 $('conn').title=a.reason||'点击检查登录状态';
 $('loginBtn').classList.toggle('hidden',!need);$('loginBtn').disabled=running();$('conn').disabled=running()||need;
}
function renderNotices(){
 const out=[];const m=mgr();
 if(S.state?.config_error)out.push(['bad',S.state.config_error,'']);
 for(const w of S.state?.config?.migration_warnings||[])out.push(['warn',w,'']);
 if(m.error&&!m.running&&m.job_id!==S.errClosed)out.push(['bad',m.error,'err']);
 const pend=S.history.filter(h=>['uncertain','dispatching','unknown','pending_confirmation'].includes(h.status));
 if(pend.length&&!m.running)out.push(['warn',`有 ${pend.length} 条消息结果未能确认，为防止重复发送，这些会话已暂停。请在抖音里看一眼后标记。`,'pend']);
 if(S.state?.schedule_error)out.push(['warn',S.state.schedule_error,'']);
 $('notices').innerHTML=out.map(([c,t,a])=>`<div class="notice ${c}"><span class="grow">${esc(t)}</span>${a==='err'?'<button class="btn plain sm" data-notice="err">关闭</button>':a==='pend'?'<button class="btn ghost sm" data-notice="pend">去核实</button>':''}</div>`).join('');
}
function renderMain(){
 const has=!!users().length;$('noUser').classList.toggle('hidden',has||!S.state);$('workspace').classList.toggle('hidden',!has);if(!has)return;
 const u=user(),all=items(),on=all.filter(i=>i.enabled).length;
 $('titleSub').textContent=all.length?`${all.length} 个会话 · ${on} 个每天续火`:'';
 const d=$('defMsg');if(document.activeElement!==d&&d.dataset.uid+d.dataset.v!==S.uid+(u.message||'')){d.value=u.message||'';d.dataset.uid=S.uid;d.dataset.v=u.message||'';}
 $('synced').textContent=S.conv?.synced_at&&S.convUid===S.uid?rel(S.conv.synced_at)+'同步':'';
 const syncing=running()&&mgr().kind==='sync';$('syncBtn').textContent=syncing?'同步中…':'同步会话';$('syncBtn').disabled=running()||!u?.identity;
 const counts={all:all.length,direct:all.filter(i=>i.kind==='direct').length,group:all.filter(i=>i.kind==='group').length,on};
 for(const b of $('filters').children){b.dataset.l=b.dataset.l||b.textContent;b.classList.toggle('on',b.dataset.f===S.filter);b.innerHTML=esc(b.dataset.l)+(counts[b.dataset.f]?`<em>${counts[b.dataset.f]}</em>`:'');}
 const vis=visible(),selVis=vis.filter(i=>S.sel.has(key(i))).length;
 $('bulk').classList.toggle('hidden',!S.sel.size);$('bulkText').textContent=`已选 ${S.sel.size} 个会话`;
 const sa=$('selAll');sa.checked=!!vis.length&&selVis===vis.length;sa.indeterminate=selVis>0&&selVis<vis.length;
 for(const b of document.querySelectorAll('[data-bulk=on],[data-bulk=off]'))b.disabled=!S.sel.size;
 renderList(vis);
}
function line2(it,live,cur){
 const m=mgr();
 if(cur&&m.running)return `<span class="st-run">● 正在${m.video?'分享':'发送'}…</span>`;
 if(live){const s=live.status;const cls=s==='confirmed'?'st-ok':s==='uncertain'?'st-warn':live.skipped||s==='cancelled'?'':'st-bad';
  const label=s==='confirmed'?'✓ 已发送':s==='uncertain'?'待核实':live.skipped?'已跳过':s==='cancelled'?'已取消':'未发送';
  return `<span class="${cls}">${label}</span>${live.reason&&s!=='confirmed'?' · '+esc(live.reason):''}`;}
 const parts=[];if(it.message)parts.push('专属：'+esc(it.message));if(it.time)parts.push(esc(it.time));if(!it.synced&&S.conv?.synced_at)parts.push('最近一次同步里没有出现');
 return parts.join(' · ')||'&nbsp;';
}
function renderList(vis){
 const box=$('list'),u=user(),live=liveFor(),cur=mgr().running?mgr().current?.contact_id:'';
 const k=JSON.stringify([vis,[...S.sel],S.open,live,cur,S.convLoading&&!S.conv,u?.identity,S.convUid,u?.message]);
 if(k===S.listKey)return;
 if(box.contains(document.activeElement)&&document.activeElement.tagName==='INPUT'&&document.activeElement.type==='text'){S.pendingList=true;return;}
 S.listKey=k;S.pendingList=false;
 if(!S.conv||S.convUid!==S.uid){box.innerHTML='<div class="empty">正在读取…</div>';return;}
 if(!items().length){box.innerHTML=u?.identity?'<div class="empty"><h3>还没有会话</h3><p>点“同步会话”，从抖音私信读取全部私聊和群聊。只读取，不会发消息。</p><button class="btn primary" data-empty="sync">同步会话</button></div>'
  :'<div class="empty"><h3>先登录抖音</h3><p>扫码登录后就能同步会话。登录窗口会在这台 Mac 上打开。</p><button class="btn accent" data-empty="login">扫码登录</button></div>';return;}
 if(!vis.length){box.innerHTML='<div class="empty">没有匹配的会话</div>';return;}
 const def=u?.message||'';
 box.innerHTML=vis.map(it=>{const k=key(it),l=it.contact_id?live[it.contact_id]:null,isCur=it.contact_id&&it.contact_id===cur,g=it.kind==='group',name=it.name||(g?'群聊':'联系人');
  const first=esc(Array.from(name.replace(/^[\s\p{P}\p{S}]+/u,'')||name)[0]||'?');
  let h=`<div class="row${S.sel.has(k)?' sel':''}" data-k="${esc(k)}"><label class="check"><input type="checkbox" data-a="sel"${S.sel.has(k)?' checked':''} aria-label="选择"></label>`+
  `<div class="av${g?' group':''}" style="--h:${hue(it.identity)}">${first}</div>`+
  `<div class="who" data-a="open" title="点击设置专属消息"><div class="l1"><span class="name">${esc(name)}</span>${g?'<span class="tag">群聊</span>':''}</div><div class="l2">${line2(it,l,isCur)}</div></div>`+
  `<div class="spark">${it.spark?`🔥 <b>${esc(it.spark)}</b>`:''}</div>`+
  `<label class="switch" title="每天续火"><input type="checkbox" data-a="toggle"${it.enabled?' checked':''} aria-label="每天续火"><span></span></label></div>`;
  if(S.open===k)h+=`<div class="editor" data-k="${esc(k)}"><input type="text" data-a="msg" maxlength="1000" value="${esc(it.message||'')}" placeholder="${esc(def?'留空则发默认消息：'+def:'专属消息')}"><button class="btn primary sm" data-a="savemsg">保存</button></div>`;
  return h;}).join('');
 if(S.open){const i=box.querySelector('.editor input');if(i&&!i.dataset.f){i.dataset.f=1;}}
}
const STEP={open_chat:'打开私信',sync:'读取会话',open_conversation:'打开会话',open_video:'打开视频',wait_im:'等待私信就绪',send:'发送中',confirm:'确认送达',retry:'重试',contact:''};
function renderBar(){
 const m=mgr(),u=user(),all=items(),on=all.filter(i=>i.enabled).length,sel=S.sel.size,video=S.mode==='video';
 const mine=m.user_id===S.uid||!m.user_id;
 const isRun=m.running;$('running').classList.toggle('hidden',!isRun);$('composer').classList.toggle('hidden',isRun);
 for(const b of $('mode').children)b.classList.toggle('on',b.dataset.m===S.mode);
 $('videoUrl').classList.toggle('hidden',!video);$('textHint').classList.toggle('hidden',video);
 $('textHint').textContent=u?(u.message?`每个会话发自己的专属消息，没有就发「${u.message}」`:'先在上面填写默认消息'):'';
 const ready=!!u?.identity;
 $('sendOn').textContent=video?`分享给已开启 · ${on}`:`发送给已开启 · ${on}`;$('sendOn').disabled=!ready||!on||!S.online;
 $('sendSel').textContent=video?`分享给选中 · ${sel}`:`发送给选中 · ${sel}`;$('sendSel').classList.toggle('hidden',!sel);$('sendSel').disabled=!ready||!S.online;
 if(isRun){const c=m.current||{},p=m.progress||{},who=users().find(x=>x.id===m.user_id);let t,pct=null;
  if(m.kind==='login')t='请在这台 Mac 弹出的窗口里扫码登录';
  else if(m.kind==='check')t='正在检查登录状态…';
  else if(m.kind==='sync')t='正在读取全部会话'+(p.detail?`<small>${esc(p.detail)}</small>`:'');
  else{if(c.total){pct=Math.round(((c.index-1)+(p.step==='confirm'?.7:p.step==='send'?.5:.2))/c.total*100);t=`${m.video?'正在分享':'正在发送'} ${c.index}/${c.total} · ${esc(c.detail||'')}`+(p.step&&p.step!=='contact'?`<small>${esc(STEP[p.step]??p.step)}</small>`:'');}
   else t=(STEP[p.step]||'准备中')+'…';}
  if(m.message==='正在停止'||m.message==='任务超时，正在停止')t=esc(m.message)+'…';
  if(who&&users().length>1)t=esc(who.name)+' · '+t;
  $('runText').innerHTML=t;$('prog').classList.toggle('indet',pct===null);$('progBar').style.width=(pct??30)+'%';$('stopBtn').disabled=m.message==='正在停止';
 }
 const live=(m.live||[]).filter(r=>r.user_id===S.uid);
 const showSum=!isRun&&mine&&['run','retry'].includes(m.kind)&&live.length&&m.job_id!==S.sumClosed;
 $('summary').classList.toggle('hidden',!showSum);if(showSum){$('composer').classList.add('hidden');
  const c={ok:0,bad:0,warn:0,skip:0};for(const r of live){if(r.status==='confirmed')c.ok++;else if(r.status==='uncertain')c.warn++;else if(r.skipped||r.status==='cancelled')c.skip++;else c.bad++;}
  $('sumText').innerHTML=`本次完成：<b class="ok">已发送 ${c.ok}</b>`+(c.bad?` · <b class="bad">未发送 ${c.bad}</b>`:'')+(c.warn?` · <b class="warn">待核实 ${c.warn}</b>`:'')+(c.skip?` · 跳过 ${c.skip}`:'');}
}
const NAMES={confirmed:'已发送',confirmed_sent:'已核实发送',reserved:'排队中',dispatching:'待核实',uncertain:'待核实',failed:'未发送',cancelled:'已取消',skipped:'已跳过',retry_allowed:'已允许重发'};
function renderHistory(){
 const box=$('history'),items=S.history;const k=JSON.stringify(items);if(box.dataset.k===k)return;box.dataset.k=k;
 if(!items.length){box.innerHTML='<div class="empty">还没有发送记录</div>';return;}
 box.innerHTML=items.slice(0,80).map(h=>{const s=h.status||'',pend=['uncertain','dispatching','unknown','pending_confirmation'].includes(s);
  const cls=s.startsWith('confirmed')?'ok':pend?'warn':s==='failed'?'bad':'';
  return `<div class="hist"><div class="h1"><strong>${esc(h.contact||'会话')}</strong><span class="badge ${cls}">${esc(NAMES[s]||s)}</span></div><p>${esc(h.message||'')}</p><p>${esc(h.reason||'')}${h.reason?' · ':''}${esc(rel(h.updated_at||h.created_at))}</p>`+
  (pend?`<p>结果没确认到。请先在抖音里看一下这条有没有发出去：</p><div class="acts"><button class="btn sm ghost" data-res="confirmed_sent" data-id="${esc(h.id)}">看到了，已发出</button><button class="btn sm ghost" data-res="retry_allowed" data-id="${esc(h.id)}">没发出，允许再发</button></div>`:'')+'</div>';}).join('');
}
function renderSettings(){
 const s=S.state?.config?.schedule||{},m=mgr(),u=user();
 const f=$('tabSettings');if(f.contains(document.activeElement)&&document.activeElement.tagName==='INPUT')return;
 if(f.dataset.rev!==S.state?.revision+S.uid){f.dataset.rev=S.state?.revision+S.uid;
  $('schEnabled').checked=!!s.enabled;$('schTime').value=s.time||'00:05';$('schJitter').value=s.jitter_minutes??20;$('schInterval').value=s.min_contact_interval_seconds||10;
  if(u){$('acctName').value=u.name;$('acctEnabled').checked=u.enabled!==false;}}
 const zone={'Asia/Hong_Kong':'香港时间','Asia/Shanghai':'北京时间'}[s.timezone]||s.timezone||'';
 $('nextRun').textContent=s.enabled?(m.next_run?'下一次：'+new Date(m.next_run).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})+(zone?'（'+zone+'）':''):'已开启'):'关闭中，只会在你点击时发送';
 const a=auth();$('acctWho').textContent=a.status==='ready'?'已登录：'+(a.name||''):'未登录';
 const svc=S.state?.service||{};const svcNames={'not installed':'未设置登录后自动运行','installed and loaded':'已设置登录后自动运行','running':'正在运行','unsupported platform':'当前系统不支持'};
 $('svcStatus').textContent=svc.error||svcNames[svc.status]||svc.status||'运行中';
 for(const id of ['schSave','svcEnable','svcDisable','svcExit','relogin','addAcct'])$(id).disabled=running();
}

/* ---------- actions ---------- */
function job(kind,extra={}){return api('/api/jobs',{kind,user_id:S.uid,...extra});}
async function setEnabled(list,enabled){
 const targets=list.map(it=>({kind:it.kind,identity:it.identity,name:it.name||''}));
 const prev=list.map(it=>it.enabled);list.forEach(it=>it.enabled=enabled);S.listKey='';render();
 try{await api('/api/conversations/update',{user_id:S.uid,targets,enabled});await loadConv(true);}
 catch(e){list.forEach((it,i)=>it.enabled=prev[i]);S.listKey='';render();toast(e.message,true);}
}
async function saveMsg(it,value){
 try{await api('/api/conversations/update',{user_id:S.uid,targets:[{kind:it.kind,identity:it.identity,name:it.name||''}],message:value});it.message=value.trim();S.open='';S.listKey='';await loadConv(true);toast('已保存');}
 catch(e){toast(e.message,true);}
}
async function send(selected){
 const u=user();if(!u)return;const video=S.mode==='video';const link=$('videoUrl').value.trim();
 if(video&&!link){toast('先粘贴视频链接',true);$('videoUrl').focus();return;}
 const list=selected?items().filter(i=>S.sel.has(key(i))):items().filter(i=>i.enabled);if(!list.length)return;
 const names=list.slice(0,6).map(i=>i.name||'会话').join('、')+(list.length>6?` 等 ${list.length} 个`:'');
 const ok=await ask(video?`把视频分享给 ${list.length} 个会话？`:`给 ${list.length} 个会话发消息？`,
  video?`${names}\n\n只发视频卡片，不附带文字。`:`${names}\n\n有专属消息的发专属消息，其余发「${u.message||'（未填写默认消息）'}」。`,video?'分享':'发送');
 if(!ok)return;
 const extra={payload:video?{video_url:link}:{}};if(selected)extra.targets=list.map(i=>({kind:i.kind,identity:i.identity,name:i.name||''}));
 await act(async()=>{await job('run',extra);S.sumClosed='';if(selected)S.sel.clear();});
}

$('acct').onchange=()=>{S.uid=$('acct').value;localStorage.setItem('douyinfire.account',S.uid);S.conv=null;S.convUid='';S.sel.clear();S.open='';S.history=[];S.histAt=0;S.listKey='';refresh();};
$('conn').onclick=()=>act(()=>job('check'));
$('loginBtn').onclick=()=>act(()=>job('login'),'请在这台 Mac 上扫码');
$('relogin').onclick=()=>act(()=>job('login'),'请在这台 Mac 上扫码');
$('syncBtn').onclick=()=>act(()=>job('sync'));
$('firstAdd').onclick=()=>act(async()=>{const d=await api('/api/users',{name:$('firstName').value});S.uid=d.user_id;localStorage.setItem('douyinfire.account',S.uid);});
$('addAcct').onclick=()=>act(async()=>{const d=await api('/api/users',{name:$('newName').value});S.uid=d.user_id;S.conv=null;S.convUid='';localStorage.setItem('douyinfire.account',S.uid);$('newName').value='';},'已添加，记得扫码登录');
$('defMsg').addEventListener('keydown',e=>{if(e.key==='Enter')e.target.blur();});
$('defMsg').addEventListener('blur',async()=>{const u=user(),v=$('defMsg').value;if(!u||v===(u.message||''))return;try{await api('/api/users/'+encodeURIComponent(u.id),{message:v});u.message=v;$('defSaved').textContent='已保存';setTimeout(()=>$('defSaved').textContent='',1800);}catch(e){toast(e.message,true);}refresh();});
$('q').addEventListener('input',e=>{S.q=e.target.value;renderMain();});
$('filters').onclick=e=>{const b=e.target.closest('[data-f]');if(!b)return;S.filter=b.dataset.f;renderMain();};
$('selAll').onchange=e=>{for(const it of visible())e.target.checked?S.sel.add(key(it)):S.sel.delete(key(it));render();};
$('bulk').onclick=e=>{const b=e.target.closest('[data-bulk]');if(!b)return;if(b.dataset.bulk==='clear'){S.sel.clear();render();return;}setEnabled(items().filter(i=>S.sel.has(key(i))),b.dataset.bulk==='on');};
$('list').addEventListener('change',e=>{const row=e.target.closest('[data-k]');if(!row)return;const it=items().find(i=>key(i)===row.dataset.k);if(!it)return;
 if(e.target.dataset.a==='sel'){e.target.checked?S.sel.add(row.dataset.k):S.sel.delete(row.dataset.k);render();}
 else if(e.target.dataset.a==='toggle')setEnabled([it],e.target.checked);});
$('list').addEventListener('click',e=>{const em=e.target.closest('[data-empty]');if(em){em.dataset.empty==='sync'?$('syncBtn').click():$('loginBtn').click();return;}
 const row=e.target.closest('[data-k]');if(!row)return;const it=items().find(i=>key(i)===row.dataset.k);if(!it)return;
 if(e.target.closest('[data-a=open]')){S.open=S.open===row.dataset.k?'':row.dataset.k;S.listKey='';renderMain();const i=$('list').querySelector('.editor input');if(i)i.focus();}
 else if(e.target.closest('[data-a=savemsg]'))saveMsg(it,row.querySelector('input').value);});
$('list').addEventListener('keydown',e=>{if(e.target.dataset.a!=='msg')return;const row=e.target.closest('[data-k]');const it=items().find(i=>key(i)===row.dataset.k);
 if(e.key==='Enter'&&it)saveMsg(it,e.target.value);else if(e.key==='Escape'){S.open='';S.listKey='';renderMain();}});
$('list').addEventListener('focusout',()=>setTimeout(()=>{if(S.pendingList&&!$('list').contains(document.activeElement))renderMain();},0));
$('mode').onclick=e=>{const b=e.target.closest('[data-m]');if(!b)return;S.mode=b.dataset.m;renderBar();if(S.mode==='video')$('videoUrl').focus();};
$('sendOn').onclick=()=>send(false);$('sendSel').onclick=()=>send(true);
$('stopBtn').onclick=()=>act(()=>api('/api/cancel',{}),'正在停止，已发出的不会撤回');
$('sumClose').onclick=()=>{S.sumClosed=mgr().job_id;localStorage.setItem('douyinfire.sumClosed',S.sumClosed);renderBar();};
$('notices').onclick=e=>{const b=e.target.closest('[data-notice]');if(!b)return;if(b.dataset.notice==='err'){S.errClosed=mgr().job_id;renderNotices();}else openDrawer('history');};
function openDrawer(tab){$('drawer').classList.add('on');$('scrim').classList.add('on');for(const b of $('tabs').children)b.classList.toggle('on',b.dataset.t===tab);$('tabHistory').classList.toggle('hidden',tab!=='history');$('tabSettings').classList.toggle('hidden',tab!=='settings');if(tab==='history')loadHistory();}
function closeDrawer(){$('drawer').classList.remove('on');$('scrim').classList.remove('on');}
$('openHistory').onclick=()=>openDrawer('history');$('openSettings').onclick=()=>openDrawer('settings');$('sumHistory').onclick=()=>openDrawer('history');
$('closeDrawer').onclick=closeDrawer;$('scrim').onclick=closeDrawer;
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('drawer').classList.contains('on')&&!$('confirm').open)closeDrawer();});
$('tabs').onclick=e=>{const b=e.target.closest('[data-t]');if(b)openDrawer(b.dataset.t);};
$('history').onclick=async e=>{const b=e.target.closest('[data-res]');if(!b)return;const yes=b.dataset.res==='confirmed_sent';
 if(!await ask(yes?'确认已经发出？':'确认没有发出？',yes?'标记后这条记为已发送。':'标记后，下次你点发送时会重新发给这个会话。'))return;
 act(async()=>{await api('/api/attempts/'+encodeURIComponent(b.dataset.id)+'/resolve',{resolution:b.dataset.res});S.histAt=0;},'已标记');};
$('schSave').onclick=()=>act(async()=>{await api('/api/schedule',{enabled:$('schEnabled').checked,time:$('schTime').value,jitter_minutes:Number($('schJitter').value),min_contact_interval_seconds:Number($('schInterval').value)});$('tabSettings').dataset.rev='';},'已保存');
$('acctSave').onclick=()=>act(async()=>{await api('/api/users/'+encodeURIComponent(S.uid),{name:$('acctName').value.trim(),enabled:$('acctEnabled').checked});$('tabSettings').dataset.rev='';},'已保存');
$('svcEnable').onclick=()=>act(()=>api('/api/service',{action:'enable'}),'已设置');
$('svcDisable').onclick=()=>act(()=>api('/api/service',{action:'disable'}),'已取消');
$('svcExit').onclick=async()=>{if(!await ask('退出后台？','退出后每日自动发送也会停止，重新打开 DouyinFire 即可恢复。','退出'))return;try{await api('/api/service',{action:'exit'});toast('后台已退出');}catch(e){toast(e.message,true);}};
$('loadLogs').onclick=()=>act(async()=>{const d=await api('/api/logs');$('logs').textContent=d.text;$('logs').classList.remove('hidden');$('logs').scrollTop=1e9;});
setInterval(()=>{if(!running()&&S.conv)renderMain();},30000);
(async function loop(){await refresh();setTimeout(loop,running()?1000:3000);})();
</script></body></html>'''
