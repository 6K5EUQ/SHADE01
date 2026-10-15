const { app, BrowserWindow, dialog } = require('electron');
const { spawn } = require('child_process');
const os = require('os');
const path = require('path');

const PORT = 4500;
const BASE = `http://127.0.0.1:${PORT}`;
const REPO = path.resolve(__dirname, '..', '..');
const PYTHON = path.join(os.homedir(), 'SHADE01', '.venv', 'bin', 'python');
const SERVER = path.join(os.homedir(), 'SHADE01', 'shadex', 'backend', 'server.py');

let backend = null;
let win = null;
let closing = false;

function startBackend() {
  backend = spawn(PYTHON, [SERVER], { cwd: REPO, stdio: ['ignore', 'inherit', 'inherit'] });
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
      const r = await fetch(`${BASE}/api/hb`);
      if (r.ok) return true;
    } catch (_) { /* 아직 안 떴다 */ }
    await new Promise((r) => setTimeout(r, 300));
  }
  return false;
}

async function isArmed() {
  try {
    const j = await (await fetch(`${BASE}/api/live/state`)).json();
    return !!(j && j.d && j.d.armed);
  } catch (_) {
    return false;
  }
}

function createWindow() {
  win = new BrowserWindow({
    width: 1400,
    height: 900,
    backgroundColor: '#000000',
    webPreferences: { preload: path.join(__dirname, 'preload.js') },
  });
  win.setMenuBarVisibility(false);
  win.loadURL(`${BASE}/cockpit?app=1`);

  win.on('close', async (e) => {
    if (closing) return;
    e.preventDefault();
    if (await isArmed()) {
      const r = await dialog.showMessageBox(win, {
        type: 'warning',
        buttons: ['취소', '닫기'],
        defaultId: 0,
        cancelId: 0,
        title: 'SHADEX',
        message: '시동 중입니다',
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
