# RadioMaster RP4TD-M — ExpressLRS 2.4GHz Mini True Diversity Receiver

RadioMaster 의 ExpressLRS 2.4GHz 초소형 트루 다이버시티 수신기. [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)
의 RC·텔레메트리 링크 수신단이다. 송신기는 [RadioMaster Boxer](../../transmitters/radiomaster-boxer/README.md) 내장 ELRS.

## 현재 운용 상태

| 항목 | 값 |
|---|---|
| 수신기 펌웨어 | ExpressLRS **3.5.6** (ee188b) ISM2G4 — 공식 그대로 |
| Serial Protocol | **MAVLink** |
| 바인딩 | bind phrase 방식, Persistent 저장. **Bound UID `45,5,9,157,112,199`** |
| TX (Boxer 내장) | Unified 4.1.0 **커스텀 빌드**, Link Mode = **MAVLink** — [배터리 텔레메트리 패치](../../transmitters/radiomaster-boxer/elrs-battery-telemetry-fix.md) |
| 링크 | **Packet Rate 333Hz Full / Telem Ratio 1:2 / 13211bps** (하향 상한 1651 B/s) |
| 백팩 | 1.5.9, Telemetry = wifi — rim3 `shadex-link` 가 깨우고 받는다 ([DESIGN](../../../shadex/DESIGN.md)) |
| FC 포트 | **TELEM1 (UART7)**, `MAV_0_CONFIG=101`, `SER_TEL1_BAUD=460800`, `MAV_0_RATE=1400`, `MAV_0_FORWARD=0` |

RC 조종과 텔레메트리가 MAVLink 단일 링크로 흐른다. PX4 펌웨어(37e76b278a)에 `crsf_rc` 는 없다.

RX 는 배터리 텔레메트리 패치 대상이 아니다 — MAVLink→CRSF 변환은 TX 에서만 일어난다.

링크 대역폭·실측 송신량: [OPERATIONS.md](../../../OPERATIONS.md) ELRS 절.

## "Sensor lost" — 대역폭 포화가 아니었다

조종기에서 "Sensor lost" 가 반복되던 원인은 **`MAV_0_FORWARD=1`** 이었다 (2026-09-09).
USB 브리지 트래픽이 TELEM1 로 포워딩돼 링크의 95% 를 먹고 있었다. `0` 으로 바꾼 뒤
`txbuf` 100, `rate_multiplier` 1.000, `BAD_DATA` 0.

옛 「250Hz / 615 B/s / 96% 포화」 진단은 오진이다 — 인용하지 마라.
경위: [FC_CHANGELOG](../../../FC_CHANGELOG.md#-2026-09-09--sensor-lost-원인-규명과-해결-mav_0_forward--extrastxt--mav_0_rate).

알아 둘 것:
- `MAV_0_RATE` 는 TELEM1 인스턴스에만 적용되고 **FC 재부팅해야 반영**된다 (`_datarate` 는 기동 시 한 번 읽음). USB 로 보면서 검증할 수 없다.
- PX4 는 `RADIO_STATUS.txbuf` 로 송신률을 깎는다 — `txbuf<25` 면 ×0.80, `>50` 이면 ×1.025 로만 회복, 하한 0.05 (`mavlink_main.cpp`).
- Telem Ratio 1:2 가 이미 최대다. 더 늘리려면 Packet Rate 500Hz (수신 거리 감소).

## FC 연결 (Pixhawk 6C Mini TELEM1)

| RP4TD-M 패드 | → | TELEM1 핀 | 신호 |
|---|---|---|---|
| VCC (5V) | → | 1 | VCC +5V |
| GND | → | 6 | GND |
| **TX** | → | **3** | UART7_RX |
| **RX** | → | **2** | UART7_TX |
| — | | 4, 5 | 비움 (CTS/RTS) |

- TX/RX 교차. 동봉 케이블은 맨선 4가닥(적/초/흰/검)을 수신기 패드에 납땜, FC 쪽 JST-GH 6핀 압착.
- 초/흰 중 어느 쪽이 TX 인지 실크 판독은 안 했다 — **초↔흰을 바꿔 재결선한 상태에서 동작** (2026-08-19). 뒤바꿔도 손상은 없다 (3.3V 로직).
- 5V 는 TELEM1 1번 핀에서 받는다. 별도 BEC 없음.
- 납땜: 팁 1mm 이하, 300~330℃, 패드당 2초 이내. 작업 후 인접 패드 단락 확인, 열수축으로 기판째 절연.

## 바인딩

- Binding Phrase 방식. phrase 가 설정된 수신기는 **수동 바인딩 모드로 들어가지 않는다**. LED 가 `Green heartbeat`(Web update mode)에 머무르면 phrase 불일치.
- LED `Triple blink then pause` = Model Match 불일치. Model Match 는 미사용.
- TX 를 재플래시하면 TX 쪽 바인딩만 다시 한다 — [절차](../../transmitters/radiomaster-boxer/elrs-battery-telemetry-fix.md#-플래시-후-바인딩-재설정-필요).

## 사양

| 항목 | 값 |
|---|---|
| MCU / RF 칩 | ESP32 / SX1281 ×2 (트루 다이버시티) |
| 안테나 | 65mm 2.4GHz T타입 ×2 |
| 최대 갱신률 | 500Hz / F1000Hz |
| 텔레메트리 RF 출력 | 최대 2×10mW |
| 동작 전압 | DC 5.0V |
| 무게 | 1.00g (안테나 미포함) / 3.30g (안테나 포함) |
| 기판 | 18.10 × 16.00 × 2.00mm |
| FW 타깃 | RadioMaster RP4TD-M 2400 RX |

## 사진/자료

| 항목 | 파일 |
|---|---|
| 사양·치수 | [images/02-specifications-and-tcxo.png](images/02-specifications-and-tcxo.png), [images/03-specs-weight-size-package.png](images/03-specs-weight-size-package.png) |
| WebUI 메인 (3.5.6) | [images/webui-rx-main-fw356.jpg](images/webui-rx-main-fw356.jpg) |
| WebUI — Binding storage, Bound UID | [images/webui-rx-binding-storage.jpg](images/webui-rx-binding-storage.jpg) |
| WebUI — Serial Protocol | [images/webui-rx-serial-protocol.jpg](images/webui-rx-serial-protocol.jpg) |
| WebUI — Model Match / Force telemetry off | [images/webui-rx-modelmatch-forcetelem.jpg](images/webui-rx-modelmatch-forcetelem.jpg) |
| 제조사 매뉴얼 | [RP4TD-manual.pdf](RP4TD-manual.pdf) |

## 보유

1개 — 기체 장착 (TELEM1 결선·바인딩 2026-08-19~21).
