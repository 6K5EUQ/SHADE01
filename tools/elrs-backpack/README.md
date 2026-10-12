# ELRS 백팩 AP 비번 패치

백팩(Boxer 내장, ESP8285, Backpack 1.5.9)의 AP 비번은 원래 펌웨어에 박힌 공개값
`expresslrs` 다. 비행 중에도 AP 가 켜져 있어(`Telemetry = WiFi`) 근처의 누구나 붙어
MAVLink 를 넣을 수 있었다. 2026-10-12 에 이 패치로 비번을 바꿔 올렸다.

🔴 **비번은 리포에 없다.** 빌드할 때만 넘긴다.

## 빌드

```bash
git clone https://github.com/ExpressLRS/Backpack.git bp && cd bp && git checkout 1.5.9
git apply ~/SHADE01/tools/elrs-backpack/ap-password.patch
read -rs -p 'AP 비번 (8~63자): ' PW; echo
PLATFORMIO_BUILD_FLAGS="-DWIFI_AP_PASSWORD=\\\"$PW\\\"" pio run -e ESP_TX_Backpack_via_WIFI
python python/binary_configurator.py --target radiomaster.txbp.boxer --phrase SHADE01 \
  --flash dir --out out/ .pio/build/ESP_TX_Backpack_via_WIFI/firmware.bin
```

- 🔴 **7자 이하면 AP 가 아예 안 뜬다.** ESP8266 `softAP()` 가 실패하고 펌웨어는 그 결과를 안 본다.
- 바인딩 문구는 대문자 `SHADE01` — UID `35:41:AA:17:B4:9E`, AP 이름 `…17B49E` 가 그대로 유지된다.
- 마지막 명령이 `firmware.bin` **자체**에 옵션을 써 넣는다. 올릴 파일은 그것이다.
- 패치 전 빌드는 공식 1.5.9 바이너리와 코드 영역이 바이트 단위로 같다 (끝의 옵션 JSON 만 다름).

## 올리기

백팩 AP 에 붙어 `http://10.0.0.1` → Backpack Firmware Update 에 **압축 안 한** `firmware.bin`.
`.gz` 는 타깃 검사를 건너뛴다. 끝나면 이 PC 의 프로파일 비번도 바꾼다:

```bash
nmcli con modify "ExpressLRS TX Backpack 17B49E" wifi-sec.psk "$PW"
```

AP 가 안 뜨면 EdgeTX 경유(`--flash etx`, 조종기 USB VCP)로 다시 올린다 — 시험 안 해 본 경로다.
