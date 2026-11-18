# Tailscale 피어 릴레이 (central) — 시험 후 철회 (2026-11-18)

Pi5(LTE)↔rim3 가 도쿄 중계(DERP, TCP)를 타서 지연이 컸던 11/17 이후, 국내 공인 IP·UPnP 공유기인 **central**
(BEWE 운영 서버)을 Tailscale 피어 릴레이(UDP 40000)로 세워 비교했다. **이득이 작고 의존(BEWE 서버·가정 인터넷·
공유기 포트·cron·정책 규칙)만 늘어 같은 날 철회했다.** 지금은 그냥 Tailscale(도쿄 DERP)이다.

## 측정 — rim3 ↔ Pi5 왕복 (ping 40~80회, 2026-11-18 15:4x)

| 망 | 경로 | 부하 없음 | 400 KB/s | 1 MB/s |
|---|---|---|---|---|
| Pi5 LTE | central 중계 (UDP) | 평균 154 · 최대 401 ms | 평균 106 · 최대 268 | 평균 114 · 최대 162 |
| Pi5 LTE | 도쿄 DERP (TCP) | 평균 135 · 최대 210 | 평균 114 · 최대 191 | 평균 134 · 최대 471 |
| 같은 와이파이 (직접을 막고) | central 중계 | 평균 138 · 최대 213 | — | — |
| 같은 와이파이 (직접을 막고) | 도쿄 DERP | 평균 88 · 최대 99 | — | — |

- 부하는 Pi5 → rim3 Tailscale 위 TCP 를 실제 속도로 흘렸다 (받은 쪽 400·1000 KB/s 확인).
- 중계가 나은 것은 1 MB/s 의 최대값(TCP 줄 서기)뿐. 캠은 시동 중 360p 10 fps 상한·지연 시 멈춤으로 바뀌어(같은 날)
  비행 중 그런 부하가 거의 없다. 와이파이에서는 central 까지가 50~60 ms 라 도쿄보다 느렸다.
- 11/17 의 1.8~5.7 초 지연은 이날 두 경로 모두 재현되지 않았다 — 그 시각 LTE 셀 상황 탓이 컸던 것으로 본다(추정).

## 되돌린 것

central `tailscale set --relay-server-port=""` · cron 삭제 · 공유기 UPnP UDP 40000 매핑 삭제(조회로 없음 확인) ·
central `~/shade-relay` 삭제 · Tailscale 정책의 relay grant 삭제(원래 정책으로 복원, 되읽어 일치 확인).

다시 할 때: Tailscale KB 1591 (peer relays) · 관리 콘솔 grant `tailscale.com/cap/relay` (src 기기 → dst 중계) ·
중계 기기의 UDP 포트를 밖에서 열어야 한다.
