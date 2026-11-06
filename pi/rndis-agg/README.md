# LTE 동글 드라이버 — `rndis_host` 수신 16 KB 백포트

Pi5 의 LTE 동글(LDW931-K, ZXIC 7520V3, `19d2:0536`, USB 는 RNDIS 하나뿐) 하향이 **약 90 KB/s** 에 묶였던 문제의 해결.
2026-11-06 적용 → 하향 **4.3~5.2 MB/s**, 상향 1.35 MB/s.

## 원인

동글이 RNDIS 패킷을 여러 개 묶어 보내는데, 커널 7.0 의 `rndis_host` 는 수신 버퍼(URB)가 **2048 B** 다.
경계에 걸친 패킷과 그 뒤 덩어리를 통째로 버린다 — 하향 손실 약 30%.

```
rndis_host 4-1:1.0 enx344b50000000: bad rndis message 1/1460/36/1414, len 588
```

- 동글은 LTE 에서 134 KB/s 를 받는데 Pi 에는 91 KB/s 만 도착했다. TCP 순서 어긋남 14%.
- ping 처럼 작은 패킷은 손실 0 — 몰려오는 대량 수신에서만 깨진다. 상향·LTE 신호(RSRP −70 dBm)·Tailscale 은 무관.
- 요금제 제한이 아니다. MTU 는 최대 1500 이라 설정으로는 버퍼를 못 키운다. 동글 USB 방식도 RNDIS 하나뿐이다.

## 해결

업스트림 v7.4 의 `RNDIS_DRIVER_DATA_RX_AGGREGATION`(수신 URB 최소 16 KB, 장치에도 그 크기를 알린다)을
v7.0 `rndis_host.c` 에 그대로 가져오고, **ZTE 항목(`zte_rndis_info`)에 켰다.** 바꾼 곳은 세 군데 —
플래그 정의, `rndis_bind_common` 의 `rx_urb_size` 확대, `zte_rndis_info.data`.

| | 이전 | 이후 |
|---|---|---|
| 하향 (cloudflare) | 91 KB/s | 4,666 KB/s |
| 하향 (국내 미러) | 23 KB/s | 5,174 KB/s |
| `bad rndis message` | 6초에 70건 | 0 |

재부팅 뒤에도 수정본이 실리는 것을 확인했다 (initramfs 에는 `rndis_host` 가 없다).

## 설치 (Pi)

```bash
sudo apt-get install -y linux-headers-$(uname -r)
cd ~/rndis-agg && make
K=/lib/modules/$(uname -r)
sudo mkdir -p $K/updates && sudo install -m 644 rndis_host.ko $K/updates/ && sudo depmod -a
```

원격으로 바꿀 때는 **되돌리기 타이머를 먼저 건다** — 동글이 Pi 의 유일한 인터넷이다.

```bash
sudo install -m 755 rndis-agg-rollback /usr/local/sbin/    # 안의 커널 경로를 맞춘다
sudo rm -f /run/rndis-ok
sudo systemd-run --unit=rndis-agg-rollback --on-active=180 /usr/local/sbin/rndis-agg-rollback
sudo systemd-run --unit=rndis-agg-swap sh -c "rmmod rndis_host; sleep 1; modprobe rndis_host"
# 다시 붙어서 속도를 확인했으면
sudo touch /run/rndis-ok && sudo systemctl stop rndis-agg-rollback.timer
```

확인: `modinfo -n rndis_host` 가 `.../updates/rndis_host.ko` 이고 `/sys/module/rndis_host/srcversion` 이
`modinfo -F srcversion rndis_host.ko` 와 같다.

## 🔴 커널이 바뀌면

`updates/` 는 커널 버전별이다. 커널이 올라가면 순정 드라이버가 실려 **연결은 되지만 다시 느려진다.**
위 「설치」를 새 커널에서 다시 한다. 업스트림 v7.4 이상 커널이면 ZTE 항목에 플래그만 켜져 있는지 본다
(업스트림은 OnePlus Nord CE 2 하나에만 켰다).
