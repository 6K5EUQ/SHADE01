// ── 3D 뷰 다리 — 브이월드 3D 지도 페이지(vworld3d.html)를 iframe 으로 끼우고 상태를 넘긴다 [globe]
// 브이월드 지형·사진·건물은 브이월드가 맞춘 그대로 쓴다. 이 파일과 vworld3d.html, cockpit.* 의 [globe] 줄만 지우면 제거된다.
// 타일은 iframe 안에서 브라우저가 브이월드에서 직접 받는다 — 서버에 저장하지 않는다(약관).
//
// 갱신은 증분이다. cockpit 이 바뀐 것만 담아 update({ac?, trackReset?, trackAppend?, home?, mission?}) 를 부른다.
// iframe 이 아직 안 떴으면 하나로 합쳐 뒀다가 준비되면 한 번에 보낸다.

export async function createGlobe(container) {
  const f = document.createElement('iframe');
  f.src = '/vworld3d.html?v=2';
  f.style.cssText = 'border:0;width:100%;height:100%;display:block';
  container.append(f);

  let ready = false, active = false;
  const pend = {};   // iframe 준비 전 합쳐 두는 메시지
  function merge(m) {
    if ('ac' in m) pend.ac = m.ac;
    if ('home' in m) pend.home = m.home;
    if (m.mission) pend.mission = m.mission;
    if (m.trackReset) { pend.trackReset = m.trackReset.slice(); delete pend.trackAppend; }
    if (m.trackAppend) {
      if (pend.trackReset) pend.trackReset.push(...m.trackAppend);
      else (pend.trackAppend = pend.trackAppend || []).push(...m.trackAppend);
    }
  }
  const post = (o) => f.contentWindow.postMessage(o, location.origin);

  addEventListener('message', (e) => {
    if (e.source !== f.contentWindow || !e.data || e.data.globe !== 'ready') return;
    ready = true;
    post({ active });
    if (Object.keys(pend).length) { post({ u: pend }); for (const k in pend) delete pend[k]; }
  });

  return {
    update(m) { if (ready) post({ u: m }); else merge(m); },
    setActive(on) { active = on; if (ready) post({ active: on }); },
    destroy() { f.remove(); },
  };
}
