# Tailscale peer relay (central): tested and withdrawn (2026-11-18)

After 11/17, when Pi5 (LTE) to rim3 traffic went through the Tokyo relay (DERP, TCP) with high latency, **central**
(the BEWE production server, with a domestic public IP and a UPnP router) was set up as a Tailscale peer relay
(UDP 40000) for comparison. **The gain was small and it only added dependencies (BEWE server, home internet, router
port, cron, policy rules), so it was withdrawn the same day.** The current setup is plain Tailscale (Tokyo DERP).

## Measurements: rim3 to Pi5 round trip (40 to 80 pings, 2026-11-18 15:4x)

| Network | Path | No load | 400 KB/s | 1 MB/s |
|---|---|---|---|---|
| Pi5 LTE | central relay (UDP) | avg 154, max 401 ms | avg 106, max 268 | avg 114, max 162 |
| Pi5 LTE | Tokyo DERP (TCP) | avg 135, max 210 | avg 114, max 191 | avg 134, max 471 |
| Same Wi-Fi (direct path blocked) | central relay | avg 138, max 213 | — | — |
| Same Wi-Fi (direct path blocked) | Tokyo DERP | avg 88, max 99 | — | — |

- Load was real TCP traffic from Pi5 to rim3 over Tailscale (400 and 1000 KB/s confirmed at the receiver).
- The relay was better only on the 1 MB/s maximum (TCP queueing). The camera was changed the same day to a
  360p 10 fps cap while armed and to pause when delayed, so that much load is rare in flight. On Wi-Fi, reaching
  central took 50 to 60 ms, slower than Tokyo.
- The 1.8 to 5.7 s delays of 11/17 did not reproduce on either path that day. The likely cause was the LTE cell
  conditions at that time (an estimate).

## What was reverted

- central: `tailscale set --relay-server-port=""`
- cron job deleted
- Router UPnP UDP 40000 mapping deleted (confirmed absent by query)
- central `~/shade-relay` deleted
- Relay grant removed from the Tailscale policy (original policy restored, read back and confirmed identical)

## Re-enabling

- Tailscale KB 1591 (peer relays)
- Admin console grant `tailscale.com/cap/relay` (src devices to dst relay)
- The relay device's UDP port must be reachable from outside.
