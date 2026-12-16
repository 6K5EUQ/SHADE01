const { app, BrowserWindow, dialog, ipcMain, Menu, session } = require('electron');
const { spawn } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const path = require('path');

const PORT = 4500;
const BASE = `http://127.0.0.1:${PORT}`;
// SHADE01 저장소 (트래커·.venv·웹 콕핏). 이 앱은 그 안의 shadex/ 다.
const SHADE01 = process.env.SHADE01_ROOT || path.resolve(__dirname, '..', '..');
const PYTHON = path.join(SHADE01, '.venv', 'bin', 'python');
const SERVER = path.resolve(__dirname, '..', 'backend', 'server.py');
const NONCE = crypto.randomBytes(8).toString('hex');   // 이 앱이 띄운 백엔드인지 — /api/role 이 돌려준다
const PING_MAX_MS = 3000;                              // 창 신호가 이만큼 끊기면 alive 를 안 보낸다
const HANG_RELOAD_MS = 5000;                           // 응답 없음이 이만큼 이어지면 화면을 다시 띄운다
// 🔴 콕핏 신호가 끊긴 것을 main 이 직접 보고 화면을 다시 띄운다 (2026-11-18). 크롬의 「응답 없음」은 15초쯤 걸리고
//    입력이 있어야 나서, 그것만 기다리면 하트비트가 먼저 끊겨 RTL(약 13초)이 왔다. 3초 + 다시 뜨는 몇 초면 RTL 전이다.
const STALL_MS = 3000;                                 // 떠 있던 콕핏 신호가 이만큼 끊기면
const LOAD_GRACE_MS = 10000;                           // 새로 뜬 화면이 첫 신호를 낼 때까지 기다리는 한도
const RECOVER_GAP_MS = 20000;                          // 다시 띄우기는 이 간격에 한 번 — 계속 멈추면 되풀이하지 않는다

// 🔴 기록은 파일로 (2026-11-18) — 바탕화면 아이콘(DING)으로 띄우면 stdout 이 그 파이프라, 화면을 잠가 DING 이
//    내려간 뒤 한 줄만 써도 EPIPE 로 main 이 오류창에 멈춰 alive(하트비트)가 끊겼다.
const LOG_DIR = path.join(require('os').homedir(), '.cache', 'shadex');
const LOG_FILE = path.join(LOG_DIR, 'app.log');
let logFd = null;
try {
  fs.mkdirSync(LOG_DIR, { recursive: true });
  try { if (fs.statSync(LOG_FILE).size > 20 * 1024 * 1024) fs.renameSync(LOG_FILE, LOG_FILE + '.1'); } catch (_) { /* 없음 */ }
  logFd = fs.openSync(LOG_FILE, 'a');
} catch (_) { logFd = null; }
for (const s of [process.stdout, process.stderr]) if (s && s.on) s.on('error', () => {});   // 파이프가 끊겨도 무시
const writeLog = (...a) => {
  if (logFd === null) return;
  try { fs.writeSync(logFd, `${new Date().toISOString()} ${a.join(' ')}\n`); } catch (_) { /* 기록 실패는 무시 */ }
};
console.error = writeLog;
console.log = writeLog;

// 창 이름표(WM_CLASS)를 shadex 로 — 독이 shadex.desktop 아이콘(StartupWMClass)과 짝짓는다. 안 하면 electron 으로 떠 톱니바퀴가 된다
app.setName('shadex');

// 원격 디버깅 — 이 PC 의 루프백(127.0.0.1:9222)에만 연다. 다른 PC(gram)는 SSH 터널로 붙어
// chrome://inspect 로 실제 앱 창의 화면·콘솔·네트워크를 본다 (README "Debugging").
app.commandLine.appendSwitch('remote-debugging-port', '9222');
app.commandLine.appendSwitch('remote-debugging-address', '127.0.0.1');

let backend = null;
let win = null;
let role = 'master';   // rim3 = master, ku·gram·sw = remote (백엔드가 정한다)
let closing = false;
let lastPing = 0;      // 창(렌더러)이 마지막으로 살아 있다고 알린 때
let restarts = 0;      // 백엔드 연속 재시작 — 기다림을 1·2·4…15초로 늘린다
let pendingNotice = null;
let loadFailed = false;
let confirming = null; // 떠 있는 닫기 확인창 — 겹쳐 띄우지 않는다
let loadedAt = 0;      // 화면이 마지막으로 다 뜬 때
let lastRecover = 0;   // 마지막으로 화면을 다시 띄운 때

// 한 대에 하나만 — 두 번째 실행은 떠 있는 창을 앞으로 가져오고 끝난다
if (!app.requestSingleInstanceLock()) {
  closing = true;
  app.quit();
}
app.on('second-instance', () => {
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
});

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const pageURL = () => `${BASE}/cockpit?app=1${role === 'remote' ? '&remote=1' : ''}`;

function pidAlive(pid) {
  try { process.kill(pid, 0); return true; } catch (_) { return false; }
}

// 4500 을 쥐고 있는 SHADEX 백엔드(server.py) — 앞서 죽은 앱이 남긴 것이다. 남의 프로그램은 건드리지 않는다.
function stalePids() {
  const port = ':' + PORT.toString(16).toUpperCase().padStart(4, '0');
  const socks = new Set();
  for (const f of ['/proc/net/tcp', '/proc/net/tcp6']) {
    let txt = '';
    try { txt = fs.readFileSync(f, 'utf8'); } catch (_) { continue; }
    for (const line of txt.split('\n').slice(1)) {
      const c = line.trim().split(/\s+/);
      if (c.length > 9 && c[3] === '0A' && c[1].endsWith(port)) socks.add(`socket:[${c[9]}]`);   // 0A = LISTEN
    }
  }
  if (!socks.size) return [];
  let pids = [];
  try { pids = fs.readdirSync('/proc').filter((d) => /^\d+$/.test(d)).map(Number); } catch (_) { return []; }
  return pids.filter((pid) => {
    if (backend && pid === backend.pid) return false;
    try {
      const holds = fs.readdirSync(`/proc/${pid}/fd`).some((fd) => {
        try { return socks.has(fs.readlinkSync(`/proc/${pid}/fd/${fd}`)); } catch (_) { return false; }
      });
      return holds && fs.readFileSync(`/proc/${pid}/cmdline`, 'utf8').split('\0').join(' ').includes('shadex/backend/server.py');
    } catch (_) {
      return false;   // 남의 프로세스·이미 끝남
    }
  });
}

async function killStale() {
  const pids = stalePids();
  if (!pids.length) return;
  for (const pid of pids) {
    console.error(`SHADEX: 남아 있던 백엔드 pid ${pid} 를 내린다`);
    try { process.kill(pid, 'SIGTERM'); } catch (_) { /* 이미 끝남 */ }
  }
  for (let i = 0; i < 30 && pids.some(pidAlive); i++) await sleep(100);
  for (const pid of pids.filter(pidAlive)) {
    try { process.kill(pid, 'SIGKILL'); } catch (_) { /* 이미 끝남 */ }
  }
  await sleep(200);
}

function startBackend() {
  const child = spawn(PYTHON, [SERVER], {
    cwd: SHADE01,
    // stdin 은 파이프 — 이 main 이 죽으면 EOF 가 가서 백엔드도 내린다 (server.py exit_with_parent)
    stdio: ['pipe', logFd ?? 'ignore', logFd ?? 'ignore'],   // 백엔드 출력도 같은 기록 파일로
    env: { ...process.env, SHADEX_NONCE: NONCE, SHADEX_STDIN_WATCH: '1' },
  });
  backend = child;
  const t0 = Date.now();
  let gone = false;
  const onGone = (why) => {
    if (gone) return;
    gone = true;
    if (backend === child) backend = null;
    if (closing) return;
    console.error(`SHADEX: 백엔드 종료 (${why})`);
    if (!win) return;   // 창이 뜨기 전 — waitBackend 가 판정한다
    // 🔴 창은 그대로 두고 다시 띄운다 — 비행 중 앱이 통째로 꺼지면 하트비트가 안 돌아온다
    if (Date.now() - t0 > 30000) restarts = 0;
    const delay = Math.min(1000 * 2 ** restarts, 15000);
    restarts += 1;
    notice('백엔드 재시작');
    setTimeout(restartBackend, delay);
  };
  child.on('exit', (code, sig) => onGone(sig || `code ${code}`));
  child.on('error', (e) => onGone(e.message));
  if (child.stdin) child.stdin.on('error', () => {});
}

async function restartBackend() {
  if (closing || backend) return;
  await killStale();
  if (closing || backend) return;
  startBackend();
  if ((await waitBackend()) && win && loadFailed) win.loadURL(pageURL());
}

// 백엔드는 SIGTERM 을 무시한다(앱이 띄운 것) — stdin 을 닫아 내리고, 3초 안에 안 내려가면 SIGKILL
function stopBackend() {
  const b = backend;
  if (!b) return;
  try { if (b.stdin) b.stdin.end(); } catch (_) { /* 이미 닫힘 */ }
  setTimeout(() => { if (b.exitCode === null && b.signalCode === null) { try { b.kill('SIGKILL'); } catch (_) { /* 끝남 */ } } }, 3000).unref();
}

// 우리 자식 백엔드가 뜰 때까지 — 다른 백엔드가 대답하면(nonce 가 다르다) 기다린다. 뜨면 /api/role 응답.
async function waitBackend(timeoutMs = 15000) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    try {
      const r = await fetch(`${BASE}/api/role`, { signal: AbortSignal.timeout(2000) });
      if (r.ok) {
        const j = await r.json();
        if (j && j.nonce === NONCE) return j;
      }
    } catch (_) { /* 아직 안 떴다 */ }
    await sleep(300);
  }
  return null;
}

// 🔴 alive 는 main 이 자기 http 연결로 보낸다 — 창의 fetch 는 크롬의 호스트당 6연결을 타일·캠과 나눠 써서 줄 선다.
//    콕핏(cockpit.js → preload)이 1초마다 알리고, 그 신호가 3초 넘게 없으면(창이 죽었거나 멈춤·콕핏이 못 떴음) 보내지 않는다 → 백엔드가 하트비트를 끊는다.
//    원격(ku·gram·sw) 앱은 alive 를 안 보낸다 — 하트비트는 rim3 창만.
const aliveAgent = new http.Agent({ keepAlive: true });

ipcMain.on('shadex-alive', (e) => {
  if (win && e.sender === win.webContents) lastPing = Date.now();
});

function sendAlive() {
  if (role !== 'master' || !backend || Date.now() - lastPing >= PING_MAX_MS) return;
  const req = http.request({
    host: '127.0.0.1', port: PORT, path: '/api/alive', method: 'POST', agent: aliveAgent, timeout: 2000,
    headers: { 'Content-Type': 'application/json', 'X-SHADEX': '1', 'Content-Length': 2 },
  }, (res) => res.resume());
  req.on('timeout', () => req.destroy());
  req.on('error', () => {});
  req.end('{}');
}

// 창 위에 잠깐 띄우는 알림 — 확인창처럼 막지 않는다. 화면이 아직 안 떴으면 뜬 뒤에.
function notice(text) {
  console.error(`SHADEX: ${text}`);
  if (!win) return;
  const wc = win.webContents;
  if (wc.isLoading() || wc.isCrashed()) {
    pendingNotice = text;
    return;
  }
  wc.executeJavaScript(`(() => {
    const d = document.createElement('div');
    d.textContent = ${JSON.stringify(text)};
    d.style.cssText = 'position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:2147483647;'
      + 'padding:8px 16px;border-radius:6px;background:rgba(180,40,40,.92);color:#fff;font:14px sans-serif;pointer-events:none';
    document.body.appendChild(d);
    setTimeout(() => d.remove(), 8000);
  })()`).catch(() => {});
}

// 시동 여부: true·false, 모르면 null — 「모름」은 「꺼짐」이 아니다 (닫기 전에 묻는다).
// lost: 트래커가 링크 끊김(live=false)이라 한다 — 마지막 시동 값은 믿지 않는다.
async function armedState() {
  try {
    const r = await fetch(`${BASE}/api/live/state`, { signal: AbortSignal.timeout(3000) });
    if (!r.ok) return { armed: null, lost: false };
    const j = await r.json();
    if (!j || !j.live) return { armed: null, lost: true };
    return { armed: !!(j.d && j.d.armed), lost: false };
  } catch (_) {
    return { armed: null, lost: false };
  }
}

// 창 닫기·Ctrl+Q·SIGTERM(세션 종료) 모두 여기를 지난다. 확인창은 하나만 — 겹쳐 부르면 같은 답을 기다린다.
function confirmQuit() {
  if (!confirming) {
    confirming = (async () => {
      // 원격(ku·gram·sw) 창은 하트비트와 무관하다 — 닫아도 기체에는 아무 일도 없다
      const st = role === 'remote' ? { armed: false } : await armedState();
      if (st.armed === false) return true;
      const o = {
        type: 'warning',
        buttons: ['취소', '닫기'],
        defaultId: 0,
        cancelId: 0,
        title: 'SHADEX',
        message: st.armed ? '[Warning] UAV armed' : st.lost ? '[Warning] Link lost · Check UAV status' : '[Warning] Check UAV status',
        detail: '닫으면 지상국 하트비트가 멈춰 10초 뒤 RTL 이 걸립니다.',
      };
      const r = await (win ? dialog.showMessageBox(win, o) : dialog.showMessageBox(o));
      return r.response === 1;
    })().catch(() => false).finally(() => { confirming = null; });
  }
  return confirming;
}

async function requestQuit() {
  if (closing) return;
  if (!(await confirmQuit()) || closing) return;
  closing = true;
  stopBackend();
  app.quit();
}

function createWindow() {
  win = new BrowserWindow({
    width: 1400,
    height: 900,
    backgroundColor: '#000000',
    icon: path.join(__dirname, 'icon.png'),
    // 🔴 backgroundThrottling 을 끈다 — 최소화된 창은 타이머가 분당 1번으로 늦춰져 alive 가 끊기고,
    //    백엔드가 3초 뒤 지상국 하트비트를 멈춘다 → 비행 중이면 약 10초 뒤 RTL.
    webPreferences: { preload: path.join(__dirname, 'preload.js'), backgroundThrottling: false },
  });
  win.setMenuBarVisibility(false);
  // 메뉴를 없애 F11 단축키도 사라졌다 — 전체화면만 직접 잇는다 (새로고침·종료 단축키는 일부러 안 살린다)
  win.webContents.on('before-input-event', (e, input) => {
    if (input.type === 'keyDown' && input.key === 'F11' && !input.control && !input.alt && !input.meta) {
      e.preventDefault();
      win.setFullScreen(!win.isFullScreen());
    }
  });
  win.loadURL(pageURL());

  const wc = win.webContents;
  wc.on('did-finish-load', () => {
    loadedAt = Date.now();
    loadFailed = false;
    if (pendingNotice) {
      const t = pendingNotice;
      pendingNotice = null;
      notice(t);
    }
  });
  wc.on('did-fail-load', (_e, code, _desc, _url, mainFrame) => {
    if (mainFrame && code !== -3) loadFailed = true;   // -3 = 다른 이동으로 취소
  });

  // 화면 프로세스가 죽거나 멈추면 — 창은 그대로 두고 다시 띄운다 (그동안 alive 가 끊겨 하트비트는 멈춘다)
  let hangTimer = null;
  wc.on('render-process-gone', (_e, d) => {
    clearTimeout(hangTimer);
    hangTimer = null;
    console.error(`SHADEX: 화면 프로세스 종료 (${d.reason}, ${d.exitCode})`);
    if (closing || !win || d.reason === 'clean-exit') return;
    pendingNotice = '화면 재시작';
    win.loadURL(pageURL());
  });
  win.on('unresponsive', () => {
    console.error('SHADEX: 화면 응답 없음');
    if (hangTimer) return;
    hangTimer = setTimeout(() => {
      hangTimer = null;
      if (!win || closing) return;
      console.error('SHADEX: 화면 응답 없음 — 다시 띄운다');
      win.webContents.forcefullyCrashRenderer();   // → render-process-gone 에서 다시 띄운다
    }, HANG_RELOAD_MS);
  });
  win.on('responsive', () => {
    clearTimeout(hangTimer);
    hangTimer = null;
  });

  win.on('close', (e) => {
    if (closing) return;
    e.preventDefault();
    requestQuit();
  });
  win.on('closed', () => { win = null; });
}

app.whenReady().then(async () => {
  if (closing) return;   // 두 번째 실행
  // 기본 메뉴를 없앤다 — Ctrl+Q(메뉴 Quit)가 닫기 확인을 건너뛰지 않게
  Menu.setApplicationMenu(null);
  await killStale();
  startBackend();
  const r = await waitBackend();
  if (!r) {
    closing = true;
    stopBackend();
    dialog.showErrorBox('SHADEX', '백엔드가 15초 안에 뜨지 않았다');
    app.quit();
    return;
  }
  role = r.role || 'master';
  // 창이 웹(shade01.shade-signals.com)에서 직접 불러오는 것에만 Cloudflare Access 서비스 토큰 헤더를 붙인다.
  // 지금 콕핏은 전부 백엔드(127.0.0.1:4500)를 거치므로 걸리는 요청이 없다 — 웹 주소를 직접 여는 경우의 대비다. 토큰이 없으면 그대로.
  try {
    require(path.resolve(__dirname, '..', '..', 'tools', 'access', 'cf_access.js')).installOnSession(session.defaultSession);
  } catch (e) { console.error(`SHADEX: cf_access 못 붙임 (${e.message})`); }
  createWindow();
  setInterval(sendAlive, 1000);
  setInterval(watchCockpit, 1000);
});

// 콕핏 신호(1초마다)가 끊기면 화면을 다시 띄운다 — 멈춘 화면이든, 불러오다 죽은 콕핏이든.
function watchCockpit() {
  if (closing || !win || !loadedAt) return;
  const now = Date.now();
  const tickSinceLoad = lastPing >= loadedAt;
  const quiet = now - (tickSinceLoad ? lastPing : loadedAt);
  if (quiet < (tickSinceLoad ? STALL_MS : LOAD_GRACE_MS) || now - lastRecover < RECOVER_GAP_MS) return;
  lastRecover = now;
  const why = tickSinceLoad ? '화면 멈춤' : '콕핏 못 뜸';
  console.error(`SHADEX: ${why} ${Math.round(quiet / 1000)}초 — 다시 띄운다`);
  pendingNotice = `${why} — 다시 띄움`;
  loadedAt = 0;   // 다시 뜰 때까지 지켜보지 않는다 (did-finish-load 가 다시 잡는다)
  // 멈춘 화면은 이동이 안 먹으니 프로세스를 내리고(→ render-process-gone 이 다시 띄운다), 살아 있으면 그냥 다시 연다
  if (win.webContents.isCrashed()) win.loadURL(pageURL());
  else win.webContents.forcefullyCrashRenderer();
}

// 🔴 종료 신호도 창 닫기와 같은 확인을 지난다 (2026-11-18) — 예전엔 SIGTERM 에 바로 꺼져 하트비트가 멈췄다.
//    SIGKILL(kill -9)은 막을 수 없다.
for (const sig of ['SIGTERM', 'SIGINT', 'SIGHUP']) {
  process.on(sig, () => { console.error(`SHADEX: ${sig} 받음 — 닫기 확인`); requestQuit(); });
}

app.on('window-all-closed', () => {
  closing = true;
  stopBackend();
  app.quit();
});

// Ctrl+Q·SIGTERM·app.quit() — 확인을 거치지 않았으면 멈추고 창 닫기와 같은 확인을 한다
app.on('before-quit', (e) => {
  if (closing) {
    stopBackend();
    return;
  }
  e.preventDefault();
  requestQuit();
});
