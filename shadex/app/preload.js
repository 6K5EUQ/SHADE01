// 창이 살아 있다는 신호. 창(렌더러)이 멈추면 이 신호도 멈추고, main 이 alive 를 끊어 백엔드가 3초 뒤 GCS 하트비트를 끊는다.
// cockpit.js 를 고치지 않으려고 preload 에 둔다.
// 🔴 POST /api/alive 는 main 이 보낸다 (자기 http 연결) — 여기서 fetch 로 보내면 크롬의 호스트당 6연결을
//    타일·캠·점검 스트림과 나눠 써서, 그것들이 막히면 alive 가 줄 서 하트비트가 끊긴다 (2026-11-08 재현).
const { ipcRenderer } = require('electron');

setInterval(() => ipcRenderer.send('shadex-alive'), 1000);
