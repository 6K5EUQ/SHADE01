const { app, BrowserWindow, dialog } = require('electron');
const { spawn } = require('child_process');
const os = require('os');
const path = require('path');

const PORT = 4500;
const BASE = `http://127.0.0.1:${PORT}`;
const REPO = path.resolve(__dirname, '..', '..');
const PYTHON = path.join(os.homedir(), 'SHADE01', '.venv', 'bin', 'python');
const SERVER = path.join(os.homedir(), 'SHADE01', 'shadex', 'backend', 'server.py');
const TRACKER = path.join(os.homedir(), 'SHADE01', 'web', 'live', 'mav_live.py');
// master = rim3 (FC 와 양방향). viewer = ku·gram — rim3 가 공유로 보내 주는 MAVLink 원본을 받아 보기만 한다.
// 🔴 viewer 는 기체로 가는 길이 없다: 하트비트·미션 쓰기·링크 변경을 백엔드가 전부 막고, 트래커는 받기만 한다.
const ROLE = process.env.SHADEX_ROLE === 'viewer' ? 'viewer' : 'master';
const RIM3 = process.env.SHADEX_MASTER_IP || '100.117.47.105';
const VIEW_HTTP = 4420;

let backend = null;
let tracker = null;
let win = null;
let closing = false;

function tailscaleIp() {
  try {
    return require('child_process').execFileSync('tailscale', ['ip', '-4'], { encoding: 'utf8' }).trim().split('\n')[0];
  } catch (_) {
    return null;
  }
}

function startTracker() {
  // 보기 전용 트래커: 이 PC 의 Tailscale 주소 14551(USB)·14552(ELRS)에서 rim3 가 보낸 것만 받는다.
  const ip = tailscaleIp();
  if (!ip) {
    dialog.showErrorBox('SHADEX', 'Tailscale 주소를 못 찾았다 — rim3 공유를 받을 수 없다');
    return;
  }
  tracker = spawn(PYTHON, [TRACKER, '--http', String(VIEW_HTTP), '--listen', `${ip}:14551`, '--listen', `${ip}:14552`], {
    cwd: REPO,
    stdio: ['ignore', 'inherit', 'inherit'],
    env: { ...process.env, LIVE_ALLOW_SRC: RIM3, LIVE_BACKPACK_AUTOBIND: '0', LIVE_ELRS_PORTS: '14552' },
  });
}

function startBackend() {
  if (ROLE === 'viewer') startTracker();
  const env = ROLE === 'viewer'
    ? { ...process.env, SHADEX_ROLE: 'viewer', SHADEX_TRACKER: `http://127.0.0.1:${VIEW_HTTP}` }
    : { ...process.env, SHADEX_ROLE: 'master' };
  backend = spawn(PYTHON, [SERVER], { cwd: REPO, stdio: ['ignore', 'inherit', 'inherit'], env });
  backend.on('exit', (code) => {
    backend = null;
    if (!closing) {
      dialog.showErrorBox('SHADEX', `백엔드가 종료됐다 (code ${code})`);
      app.quit();
    }
  });
}

function stopBackend() {
  if (backend) backend.kill('SIGTERM');
  if (tracker) tracker.kill('SIGTERM');
}

async function waitBackend(timeoutMs = 15000) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    try {
      const r = await fetch(`${BASE}/api/role`);
      if (r.ok) return true;
    } catch (_) { /* 아직 안 떴다 */ }
    await new Promise((r) => setTimeout(r, 300));
  }
  return false;
}

// 시동 여부. 물어볼 수 없으면 null — 「모름」은 「꺼짐」이 아니다 (닫기 전에 묻는다).
async function isArmed() {
  try {
    const r = await fetch(`${BASE}/api/live/state`, { signal: AbortSignal.timeout(3000) });
    if (!r.ok) return null;
    const j = await r.json();
    return !!(j && j.live && j.d && j.d.armed);
  } catch (_) {
    return null;
  }
}

function createWindow() {
  win = new BrowserWindow({
    width: 1400,
    height: 900,
    backgroundColor: '#000000',
    // 🔴 backgroundThrottling 을 끈다 — 최소화된 창은 타이머가 분당 1번으로 늦춰져 alive 가 끊기고,
    //    백엔드가 3초 뒤 지상국 하트비트를 멈춘다 → 비행 중이면 약 10초 뒤 RTL.
    webPreferences: { preload: path.join(__dirname, 'preload.js'), backgroundThrottling: false },
  });
  win.setMenuBarVisibility(false);
  win.loadURL(`${BASE}/cockpit?app=1${ROLE === 'viewer' ? '&role=viewer' : ''}`);

  win.on('close', async (e) => {
    if (closing) return;
    e.preventDefault();
    const armed = ROLE === 'master' ? await isArmed() : false;
    if (armed !== false) {
      const r = await dialog.showMessageBox(win, {
        type: 'warning',
        buttons: ['취소', '닫기'],
        defaultId: 0,
        cancelId: 0,
        title: 'SHADEX',
        message: armed ? '시동 중입니다' : '시동 상태를 알 수 없습니다',
        detail: '닫으면 지상국 하트비트가 멈춰 10초 뒤 RTL 이 걸립니다.',
      });
      if (r.response !== 1) return;
    }
    closing = true;
    stopBackend();
    win.close();
  });
  win.on('closed', () => { win = null; });
}

app.whenReady().then(async () => {
  startBackend();
  if (!(await waitBackend())) {
    closing = true;
    stopBackend();
    dialog.showErrorBox('SHADEX', '백엔드가 15초 안에 뜨지 않았다');
    app.quit();
    return;
  }
  createWindow();
});

app.on('window-all-closed', () => {
  closing = true;
  stopBackend();
  app.quit();
});

app.on('before-quit', () => {
  closing = true;
  stopBackend();
});
