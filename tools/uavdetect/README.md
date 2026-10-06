# uavdetect — ELRS 2.4GHz 수동 탐지 → `/uav-detect`

```
[bladeRF] ──USB──> [rim3: 1초 캡처 → elrs_demod] ──HTTPS POST──> [랩서버] ──> https://shade01.bewe.co.kr/uav-detect
```

- `elrs_demod_r.c` — C 복조기 (레이트 파라미터·스트리밍, FFT 필터뱅크로 61.44 MSPS
  전대역 80채널). 정본은 `~/KIMST/elrs_demod/`, 검증은 `~/KIMST/ELRS_DECODE_PROGRESS.md`.
  `uavdetect.py` 가 소스가 바이너리보다 새로우면 다시 빌드한다 (`libfftw3-dev` 필요).
- `live_decode.py` + `cr_li_model.py` — 복조 비트 → CR_LI 역맵(측정 없이 생성) →
  OTA CRC16 → MAVLink2 재조립. `--batch` 로 한 캡처를 JSON 한 줄로 요약한다.
  numpy 필요 → rim3 는 `~/SHADE01/.venv` 로 돈다.
- `uavdetect.py` — 캡처(bladeRF-cli, CF 2439.9 MHz, gain 33)와 복조·해독을 겹쳐 돌리고
  묶음마다 패킷 `[ms, ch, snr, cfo]`, UID 일치율, CRC 통과수, MAVLink 메시지 카운트,
  telem 값을 올린다. 키는 라이브 중계와 같은 `LIVE_PUSH_KEY` (`~/.config/shade-live.env`).
- 🔴 탐지는 웹 버튼으로 켠다. 서비스는 늘 떠서 1초 심박만 돌다가, 서버에 적힌
  on/off 를 가져가 SDR 을 켜고 끈다 (라이브 pin 과 같은 한 방향).
- 채널 번호는 |CFO| < 50 kHz 패킷만 쓴다 — 그 밖은 이웃·앨리어스 채널 사본 (FHSS 대조 실측).
- 홉 지도의 옅은 띠 = 실제로 들은 1초. 띠 사이 빈 곳은 복조하는 동안 안 들은 시간이다.

## 설치 (rim3, 1회)

```bash
sudo apt install libfftw3-dev            # 없으면
# bladeRF 를 SSH 세션에서도 열 수 있게 (uaccess 는 로컬 로그인에만 준다)
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="2cf0", ATTR{idProduct}=="5250", MODE="0666"' | sudo tee /etc/udev/rules.d/89-bladerf-ssh.rules
sudo udevadm control --reload && sudo udevadm trigger
ln -sf ~/SHADE01/tools/uavdetect/shade-uavdetect.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now shade-uavdetect
```

한 번만 잡아 보기(버튼 무관): `python3 uavdetect.py --once out.json`
