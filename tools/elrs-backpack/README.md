# ELRS backpack AP password patch

Patch that replaces the built-in Wi-Fi AP password of the ELRS backpack (built into the Boxer, ESP8285, Backpack 1.5.9)
with one supplied at build time.

## Overview

The backpack AP password is the public default `expresslrs`, compiled into the firmware. The AP stays on in flight
(`Telemetry = WiFi`), so anyone nearby could join and inject MAVLink. On 2026-10-12 the backpack was reflashed with this
patch and a new password.

> [!IMPORTANT]
> The password is not in the repository. It is passed only at build time.

## Build

```bash
git clone https://github.com/ExpressLRS/Backpack.git bp && cd bp && git checkout 1.5.9
git apply ~/SHADE01/tools/elrs-backpack/ap-password.patch
read -rs -p 'AP password (8-63 chars): ' PW; echo
PLATFORMIO_BUILD_FLAGS="-DWIFI_AP_PASSWORD=\\\"$PW\\\"" pio run -e ESP_TX_Backpack_via_WIFI
python python/binary_configurator.py --target radiomaster.txbp.boxer --phrase SHADE01 \
  --flash dir --out out/ .pio/build/ESP_TX_Backpack_via_WIFI/firmware.bin
```

- With 7 characters or fewer the AP does not start at all: ESP8266 `softAP()` fails and the firmware does not check the
  result.
- The binding phrase is uppercase `SHADE01`, so UID `35:41:AA:17:B4:9E` and the AP name `…17B49E` stay the same.
- The last command writes the options into `firmware.bin` itself. That is the file to flash.
- A build without the patch is byte-identical to the official 1.5.9 binary in the code region (only the trailing option
  JSON differs).

## Flashing

Join the backpack AP, open `http://10.0.0.1`, Backpack Firmware Update, and upload the uncompressed `firmware.bin`.
A `.gz` file skips the target check. Afterwards update the password in this PC's connection profile:

```bash
nmcli con modify "ExpressLRS TX Backpack 17B49E" wifi-sec.psk "$PW"
```

If the AP does not come up, reflash through EdgeTX (`--flash etx`, transmitter USB VCP). This path has not been tested.

## Files

| File | Purpose |
|---|---|
| [`ap-password.patch`](ap-password.patch) | Takes the AP password from `-DWIFI_AP_PASSWORD`, defaulting to `expresslrs` |
