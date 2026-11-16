# SHADE01

수직이착륙무인기를 제작해 비행 데이터 수집·분석·시각화 운용 체계 저장소입니다.

**[콕핏](https://shade01.shade-signals.com)** · **[비행 기록](https://shade01.shade-signals.com/analysis/log)** · **[체계 소개](https://shade01.shade-signals.com/intro)**

![비행 중](docs/images/00-flight.jpg)



```mermaid
flowchart LR
  FC["FC · PX4"] -- "USB / ELRS" --> PC["지상 PC<br/>MAVLink 수신"]
  FC -- "GPS2 UART" --> PI["기체 탑재 Pi5"]
  PI -- "LTE · Tailscale" --> PC
  PI -- 중계 --> SV["자체 서버"]
  LOG["비행 로그 .ulg"] -- 업로드 --> SV
  SV -- "Cloudflare Tunnel" --> WEB["shade01.shade-signals.com"]
```

---

## 1. 콕핏 — 3D 모니터링

**→ [shade01.shade-signals.com](https://shade01.shade-signals.com)**

![콕핏 시작 화면](docs/images/06-cockpit-start.jpg)

실시간이나 지난 비행 재생에서 기체 자세 · 모터 부하 · 예측 경로 · 홈 위치를 그립니다.

| 위성 지도 위 재생 | 모터 부하 · 예측 경로 · 홈 |
|:---:|:---:|
| ![콕핏 위성 지도](docs/images/07-cockpit-replay.jpg) | ![콕핏 3D 재생](docs/images/10-cockpit-replay-3d.jpg) |
| **동력 계통 · 로터 회전 방향** | |
| ![콕핏 동력](docs/images/09-cockpit-power.jpg) | |

---

## 2. 비행 기록 분석

**→ [shade01.shade-signals.com/analysis/log](https://shade01.shade-signals.com/analysis/log)**

로그를 올리면 자동으로 파싱해 비행별 최고 고도 · 최대 속도 · 비행 시간 · 최대 전류를 표시합니다.
위험 수준의 전류는 붉게 표시됩니다.

![비행 로그 목록](docs/images/02-loglist.png)

비행 경로를 지도에 그리고 그래프와 함께 재생합니다. 고도 · 속도 · 자세 · 조종 입력 · 모터 출력 ·
전력 · 진동 · 통신 · GPS 품질 · 센서 불일치를 겹쳐 특정 시점의 원인을 추적합니다.

![비행 분석 화면](docs/images/03-analysis.png)

---

## 3. 비행 전 점검

지상국 앱(SHADEX) 콕핏의 점검 탭에서 FC 를 읽어 failsafe · 지오펜스 · GPS · 배터리 · 센서 상태를 확인하고 비행 가능 여부를 판정합니다. 웹 콕핏에는 점검 탭이 없습니다.

---

## 4. 응용 체계 — 신호정보 무인 정찰기

**→ [shade01.shade-signals.com/intro](https://shade01.shade-signals.com/intro)**

![체계 소개](docs/images/05-intro.png)

---

## 기체 제원

| 항목 | 내용 |
|---|---|
| 기체 | Makeflyeasy [Striver Mini VTOL 4+1](airframes/striver-mini-vtol/README.md) — 익폭 2100mm, 동체 1200mm |
| 중량 | 최대 이륙 6.98kg · 최대 탑재 1kg |
| 순항 | 18–21 m/s · 최대 이륙고도 3000m |
| VTOL 모터 | [MFE M4112 KV460](components/motors/mfe-m4112-kv460/README.md) ×4 |
| 크루즈 모터 | [MFE X4120 KV430](components/motors/mfe-x4120-kv430/README.md) ×1 |
| VTOL ESC | [MFE ESC 650](components/esc/mfe-esc-650-50a/README.md) 6S 50A ×4 |
| 크루즈 ESC | [MFE ESC 6100](components/esc/mfe-esc-6s-100a/README.md) 6S 100A ×1 |
| 서보 | [MFE S3054](components/servos/mfe-s3054/README.md) 디지털 풀메탈 ×5 |
| 비행 제어 | PX4 v1.17.0 · [Holybro Pixhawk 6C Mini](components/fc/holybro-pixhawk-6c-mini/README.md) |
| GPS | [Holybro M10N](components/gps/holybro-m10n/README.md) (GNSS + 컴퍼스) |
| 전원 | [Holybro PM08](components/power/holybro-pm08-can/README.md) DroneCAN |
| 배터리 | [Fullymax 6S 16000mAh](components/batteries/fullymax-6s-16000mah/README.md) 25C (XT90S) |
| 조종기 | [RadioMaster Boxer](components/transmitters/radiomaster-boxer/README.md) (EdgeTX) |
| 수신기 | [RadioMaster RP4TD-M](components/receivers/radiomaster-rp4td-m/README.md) — ELRS 2.4GHz |
| 신고번호 | C2NV2850087 |
| 보험 | 대인 무제한(2억원) · 대물 5억원 |
