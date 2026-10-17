const { app, BrowserWindow, dialog } = require('electron');
const { spawn } = require('child_process');
const path = require('path');

const PORT = 4500;
const BASE = `http://127.0.0.1:${PORT}`;
// SHADE01 저장소 (트래커·.venv·웹 콕핏). 이 앱은 그 안의 shadex/ 다.
const SHADE01 = process.env.SHADE01_ROOT || path.resolve(__dirname, '..', '..');
const PYTHON = path.join(SHADE01, '.venv', 'bin', 'python');
const SERVER = path.resolve(__dirname, '..', 'backend', 'server.py');

// 창 이름표(WM_CLASS)를 shadex 로 — 독이 shadex.desktop 아이콘(StartupWMClass)과 짝짓는다. 안 하면 electron 으로 떠 톱니바퀴가 된다
app.setName('shadex');

// 원격 디버깅 — 이 PC 의 루프백(127.0.0.1:9222)에만 연다. 다른 PC(gram)는 SSH 터널로 붙어
// chrome://inspect 로 실제 앱 창의 화면·콘솔·네트워크를 본다 (README 「디버깅」).
app.commandLine.appendSwitch('remote-debugging-port', '9222');
app.commandLine.appendSwitch('remote-debugging-address', '127.0.0.1');

let backend = null;
let win = null;
let role = 'master';   // rim3 = master, ku·gram = remote (백엔드가 정한다)
let closing = false;

function startBackend() {
  backend = spawn(PYTHON, [SERVER], { cwd: SHADE01, stdio: ['ignore', 'inherit', 'inherit'] });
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
    icon: path.join(__dirname, 'icon.png'),
    // 🔴 backgroundThrottling 을 끈다 — 최소화된 창은 타이머가 분당 1번으로 늦춰져 alive 가 끊기고,
    //    백엔드가 3초 뒤 지상국 하트비트를 멈춘다 → 비행 중이면 약 10초 뒤 RTL.
    webPreferences: { preload: path.join(__dirname, 'preload.js'), backgroundThrottling: false },
  });
  win.setMenuBarVisibility(false);
  win.loadURL(`${BASE}/cockpit?app=1${role === 'remote' ? '&remote=1' : ''}`);

  win.on('close', async (e) => {
    if (closing) return;
    e.preventDefault();
    // 원격(ku·gram) 창은 하트비트와 무관하다 — 닫아도 기체에는 아무 일도 없다
    const armed = role === 'remote' ? false : await isArmed();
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
  try { role = (await (await fetch(`${BASE}/api/role`)).json()).role || 'master'; } catch (_) { /* master */ }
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
