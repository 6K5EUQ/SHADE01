// ── 3D 뷰 다리 — 브이월드 3D 지도 페이지(vworld3d.html)를 iframe 으로 끼우고 상태를 넘긴다 [globe]
// 브이월드 지형·사진·건물은 브이월드가 맞춘 그대로 쓴다. 이 파일과 vworld3d.html, cockpit.* 의 [globe] 줄만 지우면 제거된다.
// 타일은 iframe 안에서 브라우저가 브이월드에서 직접 받는다 — 서버에 저장하지 않는다(약관).

export async function createGlobe(container) {
  const f = document.createElement('iframe');
  f.src = '/vworld3d.html';
  f.style.cssText = 'border:0;width:100%;height:100%;display:block';
  container.append(f);
  let ready = false, pending = null, active = false;
  addEventListener('message', (e) => {
    if (e.source !== f.contentWindow || !e.data || e.data.globe !== 'ready') return;
    ready = true;
    f.contentWindow.postMessage({ active }, location.origin);
    if (pending) { f.contentWindow.postMessage({ snap: pending }, location.origin); pending = null; }
  });
  return {
    render(s) { if (ready) f.contentWindow.postMessage({ snap: s }, location.origin); else pending = s; },
    setActive(on) { active = on; if (ready) f.contentWindow.postMessage({ active: on }, location.origin); },
    destroy() { f.remove(); },
  };
}
