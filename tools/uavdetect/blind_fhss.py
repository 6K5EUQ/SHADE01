#!/usr/bin/env python3
"""Vectorized blind ELRS FHSS seed recovery.

Given hop observations (ms, channel) and the SYNC-derived UID bytes 4,5, brute
all 2^16 (UID2,UID3) candidates at once with numpy and return the best match.

Same math as blind_poc.py (LCG 214013/2531011/2^31 + per-block Fisher-Yates,
FC_N=80 SYNC_CH=40 SEQ_LEN=240, HOP_S=4*0.003003), vectorized on the seed axis.
"""
import numpy as np

FC_N, SYNC_CH, SEQ_LEN = 80, 40, 240
HOP_S = 4 * 0.003003
N = 65536  # all (u2,u3)


def build_all_sequences(u4, u5):
    """(65536,240) int16: channel sequence for every (u2,u3). row = u2<<8|u3."""
    idx = np.arange(N, dtype=np.int64)
    u2 = idx >> 8
    u3 = idx & 0xFF
    seed = (((u2 << 24) | (u3 << 16) | (u4 << 8) | (u5 ^ 4)) & 0x7FFFFFFF)
    base = np.array([SYNC_CH if i % FC_N == 0 else 0 if i % FC_N == SYNC_CH
                     else i % FC_N for i in range(SEQ_LEN)], dtype=np.int16)
    seq = np.tile(base, (N, 1))
    rows = np.arange(N)
    for i in range(SEQ_LEN):
        if i % FC_N == 0:
            continue
        seed = (214013 * seed + 2531011) % 2147483648
        r = (seed >> 16) % (FC_N - 1) + 1
        j = (i // FC_N) * FC_N + r
        tmp = seq[:, i].copy()
        seq[rows, i] = seq[rows, j]
        seq[rows, j] = tmp
    return seq


def _pos_table(seq):
    """(65536,80,3) int16: the 3 positions of each channel 0..79 in each seq."""
    rows = np.arange(N)
    pos = np.empty((N, 80, 3), np.int16)
    cnt = np.zeros((N, 80), np.int8)
    for j in range(SEQ_LEN):
        cj = seq[:, j]
        cc = cnt[rows, cj]
        pos[rows, cj, cc] = j
        cnt[rows, cj] += 1
    return pos


def _score_seeds(pos_sub, ms, ch, nphase):
    """Max hop-match count over `nphase` sub-hop phases, for the given seeds.
    pos_sub: (nseed,80,3). Returns (nseed,) int."""
    nseed = pos_sub.shape[0]
    best = np.zeros(nseed, np.int32)
    for ph in range(nphase):
        k = np.floor((ms / 1000 - ph * HOP_S / nphase) / HOP_S).astype(np.int64)
        cand = (pos_sub[:, ch, :].astype(np.int64) - k[None, :, None]) % SEQ_LEN
        flat = (np.arange(nseed)[:, None, None] * SEQ_LEN + cand).ravel()
        h = np.bincount(flat, minlength=nseed * SEQ_LEN).reshape(nseed, SEQ_LEN)
        best = np.maximum(best, h.max(1))
    return best


def recover(pk, u4, u5, topk=16, nphase_fine=16, chunk=8192):
    """Blind brute all 2^16 (u2,u3). Two stage: a single-phase full scan to
    rank seeds (the winner stands out ~100x over noise), then a fine sub-hop
    phase search on the top-k only, which recovers the exact PoC match count.
    pk: iterable of (ms, ch). Returns (u2, u3, score, npk)."""
    ms = np.asarray([p[0] for p in pk], np.float64)
    ch = np.asarray([p[1] for p in pk], np.int64)
    npk = ms.size
    seq = build_all_sequences(u4, u5)
    pos = _pos_table(seq)
    coarse = np.zeros(N, np.int32)
    for s0 in range(0, N, chunk):
        s1 = min(s0 + chunk, N)
        coarse[s0:s1] = _score_seeds(pos[s0:s1], ms, ch, 1)
    cand = np.argpartition(coarse, -topk)[-topk:]
    fine = _score_seeds(pos[cand], ms, ch, nphase_fine)
    # seed is 31-bit (&0x7FFFFFFF), so bit7 of u2 is masked out: u2 and u2^0x80
    # give the identical sequence and score. Pick the smallest tied seed.
    winners = cand[fine == fine.max()]
    b = int(winners.min())
    return b >> 8, b & 0xFF, int(fine.max()), npk


def build_sequence_single(u2, u3, u4, u5):
    """Scalar channel sequence (list[240]) for one known seed. Matches the
    firmware FHSS builder (same as uavdetect.build_sequence)."""
    seed = ((u2 << 24) | (u3 << 16) | (u4 << 8) | (u5 ^ 4)) & 0x7FFFFFFF
    seq = [SYNC_CH if i % FC_N == 0 else 0 if i % FC_N == SYNC_CH else i % FC_N
           for i in range(SEQ_LEN)]
    for i in range(SEQ_LEN):
        if i % FC_N:
            seed = (214013 * seed + 2531011) % 2147483648
            r = (seed >> 16) % (FC_N - 1) + 1
            off = (i // FC_N) * FC_N
            seq[i], seq[off + r] = seq[off + r], seq[i]
    return seq


def pos_of(seq):
    """{channel: [positions]} for a scalar sequence (for uid_match)."""
    pos = {}
    for i, ch in enumerate(seq):
        pos.setdefault(ch, []).append(i)
    return pos


class BlindTracker:
    """Stateful blind FHSS lock, driven capture-by-capture.

    SYNC packets are rare on a connected link, so UID4,5 is accumulated across
    captures. Once a UID4,5 is seen (CRC-verified), each capture with enough
    hops triggers a blind brute of UID2,3; a high match ratio locks the link.
    One blind link per UID4,5 (multi-drone: several UID4,5 -> several links)."""

    MIN_PKTS = 150        # ~0.5 s at 333 Hz; recovery is already clean by here
    LOCK_Q = 0.90         # match ratio needed to lock

    def __init__(self):
        from collections import Counter
        self.sync_votes = Counter()      # (u4,u5) -> count
        self.links = {}                  # (u4,u5) -> dict(u2,u3,q,pos)

    def add_syncs(self, syncs):
        for s in syncs:
            self.sync_votes[(int(s[0]), int(s[1]))] += 1

    def update(self, pk):
        """pk: list of (ms, ch). Try to lock any seen-but-unlocked UID4,5."""
        if len(pk) < self.MIN_PKTS:
            return
        for (u4, u5) in list(self.sync_votes):
            if (u4, u5) in self.links:
                continue
            u2, u3, sc, npk = recover(pk, u4, u5)
            q = sc / npk if npk else 0.0
            if q >= self.LOCK_Q:
                seq = build_sequence_single(u2, u3, u4, u5)
                self.links[(u4, u5)] = {
                    'u2': u2, 'u3': u3, 'q': round(q, 3), 'pos': pos_of(seq)}

    def primary(self):
        """The one locked link (lowest UID4,5 if several), or None."""
        if not self.links:
            return None
        k = min(self.links)
        return k, self.links[k]


def read_st(path, cfo_ok=50.0):
    """Parse elrs_demod 'PKT ch<N> t<sec> cfo<k>k ... bits:...' lines.
    Returns (pk, syncs) where pk=[(ms,ch)] and syncs=[(u4,u5)]."""
    import cr_li_model as m
    c, G, H, P = m.build(5, 4, 8, 13)
    H = H.astype(np.int64); P = P.astype(np.int64); c = c.astype(np.int64)
    pk, syncs = [], []
    for l in open(path):
        if not l.startswith("PKT"):
            continue
        f = l.split()
        cfo = float(l.split("cfo")[1].split("k")[0])
        if abs(cfo) >= cfo_ok:
            continue
        t = float(f[2][1:]); chn = int(f[1][2:])
        bits = l.split("bits:")[1].strip()
        O = np.frombuffer(bits.encode(), np.uint8) - ord("0")
        if O.size != G.shape[0]:
            continue
        e = (O.astype(np.int64) ^ c) % 2
        if ((P @ e) % 2).any():
            continue
        buf = np.packbits(((H @ e) % 2).astype(np.uint8), bitorder="little").tobytes()
        pk.append((t * 1000, chn))
        if buf[0] & 3 == 2:
            syncs.append((buf[5], buf[6]))
    return pk, syncs


if __name__ == "__main__":
    import sys, time
    from collections import Counter
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/st3.txt"
    nph = int(sys.argv[2]) if len(sys.argv) > 2 else 16
    pk, syncs = read_st(path)
    print("parity-valid pkts", len(pk), "SYNC packets", len(syncs))
    if syncs:
        u45 = Counter(syncs).most_common(2)
        print("SYNC UID4,5:", u45)
        u4, u5 = u45[0][0]
    else:
        print("no SYNC; using known 112,199")
        u4, u5 = 112, 199
    t0 = time.time()
    u2, u3, sc, npk = recover(pk, u4, u5, nphase_fine=nph)
    dt = time.time() - t0
    print("recovered UID2,3 = (%d,%d)  score %d/%d (%.0f%%)  | known=(9,157)"
          % (u2, u3, sc, npk, 100 * sc / npk))
    print("nphase=%d  recover time %.2fs" % (nph, dt))
