# Tailscale 피어 릴레이 — central (2026-11-18)

Pi5(LTE)와 rim3 은 둘 다 NAT 뒤라 직접 못 붙고, Tailscale 도쿄 중계(DERP, TCP)를 탔다 — rim3 왕복 약 160 ms,
캠이 몰리면 1.8~5.7 초 (11/17 Pi5 net-log). 국내 공인 IP·UPnP 공유기인 **central** 을 중계로 지정해
UDP 로 국내에서 잇는다. 주소·접근 규칙·암호화는 Tailscale 그대로이고, central 이 죽으면 도쿄 중계로 돌아간다.

| 항목 | 값 |
|---|---|
| 중계 | `central` (100.87.138.109) — BEWE 운영 서버. 가정용 인터넷, 공유기 UPnP·NAT-PMP |
| 포트 | UDP **40000** — `sudo tailscale set --relay-server-port=40000` (설정은 Tailscale 이 기억한다) |
| 공유기 | UPnP 매핑 UDP 40000 → 192.168.201.200:40000 (기한 없음). central cron 이 30분마다·부팅 뒤 다시 연다 — [`upnp_map.py`](upnp_map.py), central `~/shade-relay/` |
| 쓰는 기기 | 아래 정책의 `src` 만 — Pi5(`shade01`)·rim3 |

## Tailscale 정책 (2026-11-18 적용됨)

정책 파일 `grants` 에 아래를 넣었다 — API(일회용 토큰, 사용 뒤 삭제)로 검증(`/acl/validate`) 후 ETag 를 맞춰 적용, 적용본이 의도본과 같음을 되읽어 확인. 전후 원본: [`tailnet-policy-before-20261118.hujson`](tailnet-policy-before-20261118.hujson) · [`after`](tailnet-policy-after-20261118.hujson). central 에서 `tailscale whois` 로 shade01·rim3 만 `tailscale.com/cap/relay` 를 가진 것 확인 (ku 없음). 기기는 Tailscale IP 로 고른다 — 태그를 달면
central 의 소유·SSH 규칙이 바뀌므로 쓰지 않는다.

```json
"grants": [
  {
    "src": ["100.113.82.108", "100.117.47.105"],
    "dst": ["100.87.138.109"],
    "app": { "tailscale.com/cap/relay": [] }
  }
]
```

- `src` 는 이 중계를 쓸 수 있는 기기. `*` 로 두지 마라 — 모든 기기가 central 로 몰린다.
- 기기 단위로만 고를 수 있다 (앱·포트 단위 없음). Pi5 의 다른 상대(웹 중계 등)도 이 중계를 쓸 수 있다.

## 확인

```bash
tailscale status | grep shade01        # "active; peer-relay 124.56.147.40:40000:vni:…" 이면 쓰는 중
tailscale ping shade01                 # 왕복
```

Pi5 가 LTE 로 붙어 있어야 의미가 있다 (와이파이면 직접 연결될 수 있다).

## 되돌리기

```bash
ssh central@central 'sudo tailscale set --relay-server-port=""; crontab -l | grep -v shade-relay | crontab -'
```

정책의 grant 도 지운다. UPnP 매핑은 공유기 관리 화면에서 `shade01-tailscale-peer-relay` 를 지운다.
