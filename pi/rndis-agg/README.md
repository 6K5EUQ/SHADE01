# LTE dongle driver: `rndis_host` 16 KB receive backport

Fix for the Pi5 LTE dongle (LDW931-K, ZXIC 7520V3, `19d2:0536`, USB mode RNDIS only) whose downlink was capped at about
90 KB/s. Applied 2026-11-06; downlink is now 4.3–5.2 MB/s, uplink 1.35 MB/s.

## Cause

The dongle aggregates several RNDIS packets per transfer, but `rndis_host` in kernel 7.0 uses a 2048 B receive buffer
(URB). A packet that crosses the boundary is dropped together with the rest of the chunk, losing about 30% of the
downlink.

```text
rndis_host 4-1:1.0 enx344b50000000: bad rndis message 1/1460/36/1414, len 588
```

- The dongle received 134 KB/s over LTE, but only 91 KB/s reached the Pi. TCP out-of-order: 14%.
- Small packets such as ping see 0 loss; only sustained bulk receive breaks. Uplink, LTE signal (RSRP −70 dBm) and
  Tailscale are unrelated.
- It is not a data-plan limit. MTU is at most 1500, so the buffer cannot be enlarged by configuration, and RNDIS is the
  dongle's only USB mode.

## Fix

Upstream v7.4 `RNDIS_DRIVER_DATA_RX_AGGREGATION` (receive URB at least 16 KB, and the device is told that size) is
backported unchanged into v7.0 `rndis_host.c` and enabled for the ZTE entry (`zte_rndis_info`). Three places change:
the flag definition, the `rx_urb_size` increase in `rndis_bind_common`, and `zte_rndis_info.data`.

| | Before | After |
|---|---|---|
| Downlink (cloudflare) | 91 KB/s | 4,666 KB/s |
| Downlink (domestic mirror) | 23 KB/s | 5,174 KB/s |
| `bad rndis message` | 70 in 6 s | 0 |

The patched module is confirmed to load after reboot (`rndis_host` is not in the initramfs).

## Installation (on the Pi)

```bash
sudo apt-get install -y linux-headers-$(uname -r)
cd ~/rndis-agg && make
K=/lib/modules/$(uname -r)
sudo mkdir -p $K/updates && sudo install -m 644 rndis_host.ko $K/updates/ && sudo depmod -a
```

> [!WARNING]
> When changing the module remotely, arm the rollback timer first. The dongle is the Pi's only internet connection.

```bash
sudo install -m 755 rndis-agg-rollback /usr/local/sbin/    # adjust the kernel path inside
sudo rm -f /run/rndis-ok
sudo systemd-run --unit=rndis-agg-rollback --on-active=180 /usr/local/sbin/rndis-agg-rollback
sudo systemd-run --unit=rndis-agg-swap sh -c "rmmod rndis_host; sleep 1; modprobe rndis_host"
# once reconnected and the speed is confirmed
sudo touch /run/rndis-ok && sudo systemctl stop rndis-agg-rollback.timer
```

Verify: `modinfo -n rndis_host` points to `.../updates/rndis_host.ko`, and `/sys/module/rndis_host/srcversion` equals
`modinfo -F srcversion rndis_host.ko`.

## Kernel upgrades

> [!IMPORTANT]
> `updates/` is per kernel version. After a kernel upgrade the stock driver loads: the link works but is slow again.

Repeat [Installation](#installation-on-the-pi) on the new kernel. On upstream v7.4 or later, only check that the flag is
enabled on the ZTE entry (upstream enables it only for the OnePlus Nord CE 2).

## Files

| File | Purpose |
|---|---|
| [`rndis_host.c`](rndis_host.c) | Patched driver source |
| [`Makefile`](Makefile) | Out-of-tree module build |
| [`rndis-agg-rollback`](rndis-agg-rollback) | Rollback script run by the timer |
