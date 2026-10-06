#!/usr/bin/env python3
"""Stream ELRS demod stdout -> telem, in real time.

Reads the standalone demodulator's "PKT ... bits:<0/1>" lines from stdin one
line at a time and, per line, inverts the CR_LI linear map, checks parity, runs
the ELRS OTA CRC16 (nonce brute-force), and prints one telem line immediately.
With --mav it also reassembles DATA-DL payloads into MAVLink2 frames on the fly.

CR_LI map is generated once at startup by cr_li_model.build (no measurement).
CRC / reassembly logic is lifted verbatim from crli_decode.py and reasm.py.

Pipe usage:
  ./elrs_demod_r <iq> | python3 live_decode.py --sf 5 --cr 8 --plen 13 --mav
"""
import argparse
import struct
import sys

import numpy as np

import cr_li_model

TYPES = {0: "RC", 1: "DATA", 2: "SYNC", 3: "LINK"}

MAV_NAMES = {
    0: "HEARTBEAT", 1: "SYS_STATUS", 24: "GPS_RAW_INT", 30: "ATTITUDE",
    33: "GLOBAL_POSITION_INT", 36: "SERVO_OUTPUT_RAW", 42: "MISSION_CURRENT",
    65: "RC_CHANNELS", 74: "VFR_HUD", 141: "ALTITUDE", 147: "BATTERY_STATUS",
    230: "ESTIMATOR_STATUS", 241: "VIBRATION", 245: "EXTENDED_SYS_STATE",
    253: "STATUSTEXT",
}


def build_crc_table(poly):
    tab = []
    for i in range(256):
        r = i << 8
        for _ in range(8):
            r = ((r << 1) ^ (poly if r & 0x8000 else 0)) & 0xFFFF
        tab.append(r)
    return tab


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sf", type=int, required=True)
    ap.add_argument("--cr", type=int, required=True, choices=(8, 6))
    ap.add_argument("--plen", type=int, required=True, choices=(8, 13))
    ap.add_argument("--uid", default="45,5,9,157,112,199")
    ap.add_argument("--mav", action="store_true")
    # --batch: per input file emit ONE json line {pkts, crc, mav}. The
    # demodulator prints a blank line between files is not used; instead the
    # caller sends one capture's PKT lines then EOF, and we flush on EOF.
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--gmap", help="measured CR_LI npz (c,H,P) when build() has no formula, e.g. CR_4/6")
    args = ap.parse_args()

    uid = [int(v) for v in args.uid.split(",")]

    # --- CR_LI map, generated once (algorithmic, no measurement) -------------
    if args.gmap:
        z = np.load(args.gmap)
        c, G, H, P = z["c"], z["G"], z["H"], z["P"]
    else:
        try:
            c, G, H, P = cr_li_model.build(args.sf, 4, args.cr, args.plen)
        except NotImplementedError as e:
            sys.stderr.write(
                f"live_decode: cr_li_model.build(sf={args.sf},4,{args.cr},"
                f"{args.plen}) not available: {e}\n")
            sys.exit(2)
    H = H.astype(np.int64)
    P = P.astype(np.int64)

    # --- ELRS OTA CRC16 (poly 0x3D65) ---------------------------------------
    POLY, OTA_VER = 0x3D65, 4
    TAB = build_crc_table(POLY)

    def crc16(data, crc):
        for b in data:
            crc = ((crc << 8) ^ TAB[((crc >> 8) ^ b) & 0xFF]) & 0xFFFF
        return crc

    INIT = ((uid[4] << 8) | uid[5]) ^ (OTA_VER << 8)
    plen = args.plen
    crc_lo, crc_hi = plen - 2, plen - 1   # last two CRC bytes (LE)

    # --- MAVLink2 streaming reassembler (DATA-DL, pkgIdx/arrival order) ------
    mav_buf = bytearray()
    mav_pos = 0
    mav_msgs = {}        # msgid -> count (batch)
    telem = {}           # last sane value per field (batch)

    # 물리 범위 — 재조립 오정렬로 깨진 프레임을 버린다 (pkgIdx 미정렬, 에이전트 경고).
    RANGE = {
        'lat': (-90, 90), 'lon': (-180, 180), 'alt': (-500, 20000),
        'roll': (-3.2, 3.2), 'pitch': (-3.2, 3.2), 'yaw': (-3.2, 3.2),
        'asp': (0, 120), 'gsp': (0, 120), 'hdg': (0, 360), 'climb': (-30, 30),
        'volt': (0, 60), 'cur': (-300, 300),
    }

    def _sane(d):
        for k, v in d.items():
            if v != v:
                return None                       # NaN
            lo, hi = RANGE.get(k, (-1e12, 1e12))
            if not (lo <= v <= hi):
                return None
        return d

    def feed_mav(buf):
        nonlocal mav_pos
        # DATA DL: type==1; payload = byte1 .. byte(plen-3)  (reasm.py: buf[1:11])
        mav_buf.extend(buf[1:plen - 2])
        n = len(mav_buf)
        while mav_pos + 2 <= n:
            if mav_buf[mav_pos] != 0xFD:
                mav_pos += 1
                continue
            ln = mav_buf[mav_pos + 1]
            end = mav_pos + 12 + ln
            if end > n:
                break                      # frame incomplete -> wait for more
            base = mav_pos + 10
            msgid = (mav_buf[mav_pos + 7] | (mav_buf[mav_pos + 8] << 8)
                     | (mav_buf[mav_pos + 9] << 16))
            name = MAV_NAMES.get(msgid, "?")
            vals = {}
            # 콕핏 전시용 값 — payload 시작(base)에서 common.xml 오프셋으로.
            if msgid == 24 and base + 16 <= n:       # GPS_RAW_INT
                lat, lon = struct.unpack_from("<ii", mav_buf, base + 8)
                vals = {'lat': lat / 1e7, 'lon': lon / 1e7}
            elif msgid == 33 and base + 20 <= n:     # GLOBAL_POSITION_INT
                lat, lon, alt = struct.unpack_from("<iii", mav_buf, base + 4)
                vals = {'lat': lat / 1e7, 'lon': lon / 1e7, 'alt': alt / 1000}
            elif msgid == 30 and base + 16 <= n:     # ATTITUDE: time(4) roll pitch yaw (rad)
                roll, pitch, yaw = struct.unpack_from("<fff", mav_buf, base + 4)
                vals = {'roll': roll, 'pitch': pitch, 'yaw': yaw}
            elif msgid == 74 and base + 20 <= n:     # VFR_HUD: airspd grndspd(f) hdg alt climb
                asp, gsp = struct.unpack_from("<ff", mav_buf, base)
                hdg = struct.unpack_from("<h", mav_buf, base + 8)[0]
                alt, climb = struct.unpack_from("<ff", mav_buf, base + 12)
                vals = {'asp': asp, 'gsp': gsp, 'hdg': hdg, 'alt': alt, 'climb': climb}
            elif msgid == 1 and base + 16 <= n:      # SYS_STATUS: volt(u16@14mV) cur(s16@10mA)
                volt, cur = struct.unpack_from("<Hh", mav_buf, base + 14)
                vals = {'volt': volt / 1000, 'cur': cur / 100}
            if args.batch:
                mav_msgs[msgid] = mav_msgs.get(msgid, 0) + 1
                s = _sane(vals)
                if s:
                    telem.update(s)
            else:
                extra = ''.join(f" {k}{v:.3f}" if isinstance(v, float) else f" {k}{v}"
                                for k, v in vals.items())
                print(f"MAV msgid{msgid} {name} len{ln}{extra}", flush=True)
            mav_pos = end

    # --- line-by-line stdin stream ------------------------------------------
    import json
    bpkts = []            # batch: [ms, ch, snr, cfo]
    bsyncs = []           # batch: [UID4, UID5, fhssIndex, nonce, rfRate] (CRC-ok SYNCs)
    bstat = {'n': 0, 'crc': 0}
    for line in sys.stdin:
        if not line.startswith("PKT"):
            continue
        try:
            bitstr = line.split("bits:")[1].strip()
        except IndexError:
            continue
        O = np.frombuffer(bitstr.encode(), dtype=np.uint8) - ord("0")
        if O.size != G.shape[0]:
            sys.stderr.write(
                f"live_decode: bits len {O.size} != expected {G.shape[0]} "
                f"(sf{args.sf} plen{plen}); skipping\n")
            continue
        O = O.astype(np.int64)
        e = (O ^ c) % 2
        par_ok = not ((P @ e) % 2).any()
        p = ((H @ e) % 2).astype(np.uint8)
        buf = np.packbits(p, bitorder="little").tobytes()

        rx = buf[crc_lo] | (buf[crc_hi] << 8)
        typ = buf[0] & 3
        if typ == 2:                               # SYNC: nonce = 0, init from
            # the packet's OWN UID4,5 (buf[5],buf[6]) so SYNC validates even
            # when --uid is unknown/wrong (blind mode). Known-uid behaviour is
            # unchanged because then buf[5],buf[6] == uid[4],uid[5].
            isync = ((buf[5] << 8) | buf[6]) ^ (OTA_VER << 8)
            nonce = 0 if crc16(buf[:crc_lo], isync) == rx else None
        else:                                      # RC/DATA/LINK: brute nonce
            hits = [n for n in range(256)
                    if crc16(buf[:crc_lo], INIT ^ n) == rx]
            nonce = hits[0] if len(hits) == 1 else None
        crc_ok = nonce is not None

        f = line.split()
        ch, t = f[1], f[2]        # "PKT ch<N> t<sec> cfo<k>k snr<v>"
        if args.batch:
            try:
                chn = int(ch[2:]); ts = float(t[1:])
                cfo = float(f[3][3:-1]); snr = float(f[4][3:])
            except (ValueError, IndexError):
                continue
            bstat['n'] += 1
            bstat['crc'] += crc_ok
            if abs(cfo) < 50:     # 채널을 믿을 수 있는 것만 (FHSS 대조 실측)
                bpkts.append([round(ts * 1000, 1), chn, round(snr, 1), round(cfo, 1)])
            if typ == 2 and crc_ok:   # SYNC: UID4,5 + fhssIndex/nonce/rfRate
                bsyncs.append([buf[5], buf[6], buf[1], buf[2], buf[3]])
            if (typ == 1 or typ == 0) and crc_ok:
                feed_mav(buf) if typ == 1 else None
            continue

        print(f"{t} {ch} {TYPES[typ]} "
              f"par{'ok' if par_ok else 'bad'} "
              f"crc{'ok' if crc_ok else 'bad'} "
              f"n{nonce if crc_ok else '-'} {buf.hex()}", flush=True)

        if args.mav and typ == 1 and crc_ok:
            feed_mav(buf)

    if args.batch:
        print(json.dumps({
            'pkts': bpkts, 'syncs': bsyncs, 'crc_n': bstat['n'], 'crc_ok': bstat['crc'],
            'mav': {str(k): v for k, v in mav_msgs.items()}, 'telem': telem,
        }, separators=(',', ':')), flush=True)


if __name__ == "__main__":
    main()
