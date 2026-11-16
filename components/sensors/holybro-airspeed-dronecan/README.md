# Holybro Airspeed — 에어스피드 센서

차압식 에어스피드 센서. [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)의 [어댑터/에일러론 서보 캐빈](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료)에 달린다. 보유 1개 (이중화 없음, PNP 미포함).

> 폴더명은 `dronecan` 이지만 실물은 **I2C** 다 — CAN 아님.

## 실제 구성

| 항목 | 내용 |
|---|---|
| 센서 | **MS5525DSO** — `SENS_EN_MS5525DS=1`, `ms5525dso start -X -b 2 -a 0x76` (I2C 2 / 0x76) |
| FC 연결 | [Pixhawk 6C Mini](../../fc/holybro-pixhawk-6c-mini/README.md) **I2C 포트** (4핀 JST-GH) |
| 배관 | 정상 — 불면 양수로 오른다 |

FC I2C 포트 핀맵:

| 핀 | 신호 |
|---|---|
| 1 (red) | VCC +5V |
| 2 | I2C2_SCL (+3.3V) |
| 3 | I2C2_SDA (+3.3V) |
| 4 | GND |

- CAN1 에는 [PM08-CAN](../../power/holybro-pm08-can/README.md) 하나만 물린다.
- 원문 PDF 배선도의 날개 커넥터 1~4번 핀(`Airspeed− / SDA / SCL / 5V`)이 I2C 그대로 유효하다.

## 영점

`SENS_DPRES_OFF=22.41` (2026-11-09 SHADEX 피토 보정, 11월 기온에 맞음). 영점은 **센서 온도에 따라 움직인다** (1 °C 당 약 −2.5 ~ −2.8 Pa) —
**고정익 비행 당일 피토관 끝을 덮고 다시 보정**한다 (2026-11-16).
`-3.0643` (2026-09-11 ~ 11-09) 의 「판정 끝」(2026-10-13) 은 9~10월 기온에서만 맞았다 — 11월에 이 값이면 정지에서 +6.5 m/s 로 읽는다.
정본: [FC_CHANGELOG.md 「2026-10-13 — 에어스피드 영점 판정」](../../../FC_CHANGELOG.md#2026-10-13--에어스피드-영점-판정-fc-값은-안-바꿨다).

- 🔴 정지·저속 값은 영점 판정에 쓰지 마라 — 센서 온도에 따라 −5 ~ +4.6 m/s 로 흔들린다 (1 °C 당 약 −2.8 Pa, 32.8 °C 에서 0).
- 남은 것: 배율 `ASPD_SCALE_1=1.0` 미학습, 고속 구간 약 −10 %.
