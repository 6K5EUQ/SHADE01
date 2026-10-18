# ELRS 커스텀 펌웨어 — DroneCAN 배터리 텔레메트리 수정

Boxer 내장 ELRS TX 펌웨어를 1줄 패치해 **조종기 화면의 배터리 텔레메트리를 복구**한 작업 기록. 해결일 **2026-08-22**.

관련: [Boxer 조종기](README.md) · [RP4TD-M 수신기](../../receivers/radiomaster-rp4td-m/README.md) · [PM08-CAN](../../power/holybro-pm08-can/README.md) · [SHADE01 개요](../../../README.md)

## 증상

MAVLink over ELRS 전환 후, 조종기 텔레메트리 화면에서 **배터리 4개 센서만 값이 안 떴다**.

| 센서 | CRSF 프레임 | 상태 |
|---|---|---|
| `1RSS` `2RSS` `RQly` `RSNR` `TPWR` `TRSS` `TQly` `TSNR` | `0x14` Link Statistics | ✅ 정상 |
| `GPS` `GSpd` `Hdg` `GAlt` `Sats` | `0x02` GPS | ✅ 정상 |
| `Ptch` `Roll` `Yaw` | `0x1E` Attitude | ✅ 정상 |
| `FM` | `0x21` Flight Mode | ✅ 정상 |
| `Temp` | `0x10D` Baro/Vario | ✅ 정상 |
| **`RxBt` `Curr` `Capa` `Bat%`** | **`0x08` Battery Sensor** | ❌ **값 없음** |

같은 링크로 백팩 WiFi 에 붙은 QGC 에는 배터리가 떴다 — 조종기 내부 **MAVLink→CRSF 변환** 문제다.

## 원인

### 1. PX4가 DroneCAN 배터리 ID에 노드 ID를 그대로 쓴다

`PX4-Autopilot/src/drivers/uavcan/sensors/battery.cpp:131`

```c
_battery_status[instance].id = msg.getSrcNodeID().get();
```

[PM08-CAN](../../power/holybro-pm08-can/README.md)은 DroneCAN 파워모듈이고 노드 ID가 **124**다. 따라서 MAVLink `BATTERY_STATUS.id = 124`로 송신된다.

이 값을 바꾸는 파라미터는 **없다** (하드코딩). DroneCAN 노드 ID는 규격상 1~127이라 0으로 만들 수도 없다.

### 2. ELRS가 배터리 인스턴스 0만 변환한다

`ExpressLRS/src/lib/MAVLink/MAVLink.cpp:112` (4.1.0 기준)

```c
case MAVLINK_MSG_ID_BATTERY_STATUS: {
    mavlink_battery_status_t battery_status;
    mavlink_msg_battery_status_decode(&msg, &battery_status);
    if (battery_status.id != 0) {
        break;                    // ← 124이므로 여기서 탈출
    }
    ...                           // CRSF 0x08 프레임 생성 코드에 도달 못 함
```

`id != 0`이면 CRSF 배터리 프레임(`0x08`)을 만들지 않고 빠져나간다. 아날로그 파워모듈은 `id=0`이라 문제가 없지만, **DroneCAN 파워모듈은 전부 차단된다.**

GPS·자세·비행모드 변환에는 이런 ID 검사가 없어서 정상 통과한다 — 배터리 4개만 죽은 이유.

### 3. 우회 경로 없음

- **`SYS_STATUS` 폴백 없음** — ELRS는 `SYS_STATUS`를 아예 처리하지 않는다 (소스 전체 검색 결과 핸들러 부재). 배터리 경로는 `BATTERY_STATUS` 단일.
- **Yaapu passthrough도 같은 게이트 뒤** — `ap_send_crsf_passthrough_single(destination, 0x5003, ...)`(`MAVLink.cpp:138`)가 `break` 다음 줄에 있어 함께 차단된다. Yaapu 스크립트를 깔아도 배터리는 안 나온다.

## 패치

`ExpressLRS/src/lib/MAVLink/MAVLink.cpp` — 첫 수신 배터리 인스턴스를 기억해 그것만 통과시킨다.

```diff
                 mavlink_msg_battery_status_decode(&msg, &battery_status);
-                if (battery_status.id != 0) {
+                // Accept the first battery instance we see and stick to it.
+                // DroneCAN power modules report the node ID as the battery id
+                // (e.g. 124), so a hardcoded 0 would drop them entirely.
+                static uint8_t primary_batt_id = 0xFF;
+                if (primary_batt_id == 0xFF) {
+                    primary_batt_id = battery_status.id;
+                }
+                if (battery_status.id != primary_batt_id) {
                     break;
                 }
```

게이트를 통째로 지우지 않은 것은 배터리가 2개 이상일 때 값이 교대로 덮어써지지 않게 하려는 것. DroneCAN(124)·아날로그(0) 양쪽에서 동작한다.

## 빌드

ELRS 소스는 이 저장소에 없다 (`ExpressLRS/` 는 `.gitignore`). 4.1.0(`5909f771`)을 따로 클론해 위 패치를 넣고:

```bash
cd ExpressLRS/src
pio run -e Unified_ESP32_2400_TX_via_WIFI
# 산출물: .pio/build/Unified_ESP32_2400_TX_via_WIFI/firmware.bin
```

2026-08-22 빌드: `firmware.bin` 1,622,288 bytes, md5 `d6d7b8e2dbe0f60dadee9183c8feeb34`.
반영 확인: `xtensa-esp32-elf-nm firmware.elf | grep primary_batt` 에 `.data`(`d`) 심볼이 나오면 된다.

## 플래시

Boxer WiFi 웹UI 경유:

1. Boxer ELRS Lua → **WiFi Connectivity** → **Enable WiFi**
2. PC를 `ExpressLRS TX` AP에 접속 (비번 `expresslrs`)
3. 브라우저 `http://10.0.0.1` → **Update Firmware** → `.bin` 업로드
4. 재부팅

⚠️ 업로드 중 전원이 끊기지 않도록 조종기 배터리 잔량을 먼저 확인할 것.

**되돌리기**: ELRS Configurator로 공식 4.1.0 재플래시, 또는 같은 웹UI에 공식 펌웨어 업로드.

## ⚠️ 플래시 후 바인딩 재설정 필요

CLI 비대화형 빌드는 **바인딩 문구가 비어 있는(bare) 펌웨어**를 만든다. 빌드 로그에 명시된다:

```
Not running in an interactive shell, leaving the firmware "bare".
You will be able to configure the hardware via the web UI on the device.
```

공식 ELRS Configurator는 바인딩 문구를 **컴파일 타임에 펌웨어에 박아 넣지만**, CLI 빌드에는 그 단계가 없다. 따라서 플래시 직후 TX는 바인딩 정보를 잃고 **RX와 자동으로 붙지 않는다.**

**RX는 건드릴 필요 없다** — Binding storage가 `Persistent`라 UID를 유지하고 있다.

### 복구 방법

TX 웹UI(`http://10.0.0.1`)의 Binding Phrase 섹션에서 **RX의 Bound UID를 직접 입력**한다.

```
Bound UID: 45,5,9,157,112,199
```

이 값은 RX 웹UI 하단 `Bound` 배지 아래에 표시된다 ([webui-rx-binding-storage.jpg](../../receivers/radiomaster-rp4td-m/images/webui-rx-binding-storage.jpg)).

phrase 문자열은 기록이 없다. 알면 `-DMY_BINDING_PHRASE="..."` 를 빌드에 넣어 이 단계를 없앨 수 있다.

## 결과

✅ **조종기 화면과 QGC 양쪽에서 배터리 정상 표시** (2026-08-22 확인).

`RxBt` `Curr` `Capa` `Bat%` 4개 센서가 모두 살아났다.

## 유지보수 주의

- **ELRS 공식 업데이트 시마다 재패치 필요.** 커스텀 빌드이므로 Configurator로 공식 펌웨어를 올리면 수정이 사라진다.
- **RX는 이 패치와 무관.** 변환은 TX에서만 일어난다 — `tx_main.cpp:1544`가 `convert_mavlink_to_crsf_telem()`의 유일한 호출부이며, `rx_main.cpp`에는 해당 코드가 없다. RX 펌웨어는 공식 3.5.6 그대로 두면 된다.
- 재플래시할 때마다 위 **바인딩 재설정**이 반복된다.
- TELEM1 MAVLink 인스턴스는 `MAV_0_CONFIG=101` 하나다. `MAV_2_CONFIG` 는 `0` (2026-09-02 이후 모든 스냅샷).
