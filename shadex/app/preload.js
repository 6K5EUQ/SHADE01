// 창이 살아 있다는 신호. 창(렌더러)이 멈추면 이 신호도 멈추고, 백엔드가 3초 뒤 GCS 하트비트를 끊는다.
// cockpit.js 를 고치지 않으려고 preload 에 둔다.
const BASE = 'http://127.0.0.1:4500';

setInterval(() => {
  fetch(`${BASE}/api/alive`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-SHADEX': '1' }, body: '{}' }).catch(() => {});
}, 1000);
