// 창이 살아 있다는 신호. 창(렌더러)이 멈추면 이 신호도 멈추고, main 이 alive 를 끊어 백엔드가 3초 뒤 GCS 하트비트를 끊는다.
// 🔴 신호의 근거는 콕핏이다 (2026-11-18) — cockpit.js 가 끝까지 불러와져 1초마다 'shadex-tick' 을 낼 때만 넘긴다.
//    예전엔 여기서 혼자 1초마다 보내, 콕핏이 불러오다 죽어 화면이 깨져도 하트비트가 나갔다.
//    DOM 이벤트는 격리된 preload 와 페이지가 같이 본다.
// 🔴 POST /api/alive 는 main 이 보낸다 (자기 http 연결) — 여기서 fetch 로 보내면 크롬의 호스트당 6연결을
//    타일·캠·점검 스트림과 나눠 써서, 그것들이 막히면 alive 가 줄 서 하트비트가 끊긴다 (2026-11-08 재현).
const { ipcRenderer } = require('electron');

window.addEventListener('shadex-tick', () => ipcRenderer.send('shadex-alive'));
