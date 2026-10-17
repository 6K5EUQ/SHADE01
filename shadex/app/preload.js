// 창이 살아 있다는 신호. 창(렌더러)이 멈추면 이 신호도 멈추고, 백엔드가 3초 뒤 GCS 하트비트를 끊는다.
// cockpit.js 를 고치지 않으려고 preload 에 둔다.
const BASE = 'http://127.0.0.1:4500';

setInterval(() => {
  // 🔴 응답 본문을 반드시 읽는다. 안 읽으면 크롬이 응답마다 /dev/shm 을 ~2MB 씩 붙잡고 안 놓아
  //    초당 2MB 씩 차오른다 — 2시간이면 16G 가 꽉 차 Electron·크롬이 못 뜬다 (2026-10-17 실측).
  fetch(`${BASE}/api/alive`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-SHADEX': '1' }, body: '{}' })
    .then((r) => r.arrayBuffer()).catch(() => {});
}, 1000);
