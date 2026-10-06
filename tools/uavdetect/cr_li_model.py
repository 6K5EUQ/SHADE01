"""Algorithmic generator for the ELRS (SX1280) CR_LI LoRa PHY linear map.

Reconstructs, without measurement, the affine map
    O = c  XOR  G . p      (GF(2))
that the standalone demodulator (elrs_demod.c) produces: O is the stream of
gray-decoded symbol bits, p is the OTA payload bits (little-endian per byte,
CRC included), c is the all-zero-payload output, G is nO x nb.

Verified exact (G, H, P bit-for-bit; c via p0) against four measured rates:
  build(5,4,8,13) == cr_li_G.npz       (SF5 / CR_LI_4_8 / OTA8, 13 B, 333Hz Full)
  build(7,4,8,13) == cr_li_G_100hz.npz (SF7 / CR_LI_4_8 / OTA8, 13 B, 100Hz Full)
  build(8,4,8, 8) == cr_li_G_50hz.npz  (SF8 / CR_LI_4_8 / OTA4,  8 B, 50Hz)
  build(5,4,6, 8) == cr_li_G_500hz.npz (SF5 / CR_LI_4_6 / OTA4,  8 B, 500Hz WMEAS)

PIPELINE (payload p -> demod bits O), with the SF dependence that was resolved
by inverting both measured G matrices:

  1. Hamming per nibble d0..d3 (SF-INDEPENDENT); cr_den-4 leave-one-out parities:
        pA = d0^d1^d2   pC = d1^d2^d3   pB = d0^d1^d3   pD = d0^d2^d3
     CR_LI_4_8 uses all four, planes [d0,d1,d2,d3,pA,pC,pB,pD] (8 planes/nibble).
     CR_LI_4_6 uses the first two of the SAME list, planes [d0,d1,d2,d3,pA,pC]
     (6 planes/nibble) -- recovered bit-exact from cr_li_G_500hz.npz; 4/6 is a
     truncation of the 4/8 parity set, not a distinct code.

  2. Plane-major serialize (SF-INDEPENDENT): the whole packet's planes are
     written contiguously (plane-major / "Long Interleaving"), producing a
     stream of `coded = 8*nnib` code bits, nnib = payload_bytes*2.

  3. Placement into the nsym x SF symbol grid, symbol-major (SF-DEPENDENT; the
     reserved-slot arrangement, now fixed by three points -- see _reserved):
        nsym = 2 + ceil(coded/SF).
        SF<=6 (SX1280 low-SF mode): first 2 whole symbols reserved (all zero).
        SF>=7 (standard):           k=0,1 columns of the first 8 symbols
                                    reserved (k0=0, k1=XOR of own k2..SF-1).
     Leftover non-reserved slots repeat the stream from index 1 (the "tail").

  4. Per-symbol gray residue (SF-INDEPENDENT once understood):
        the demod applies gray_decode = D (gray->binary, suffix XOR) to the
        received symbol; the remaining relation to the clean interleaver word W
        is a SECOND D, so  O_block = D^2 . W_block  per SF-bit symbol.  D^2 is
        the STRIDE-2 suffix XOR  O[m] = W[m]^W[m+2]^W[m+4]^...  -- this is why
        the stride is 2 for every SF, not SF-dependent.  (Earlier confusion:
        the stride-2 was mistaken for an SF artefact; it is D^2 = gray_decode^2,
        identical in form for SF5 and SF8.)

c / p0 (SF-INDEPENDENT): the additive constant is not produced by the linear
pipeline (which maps zero payload to zero). It equals G.p0 for a FIXED universal
byte sequence _P0_SEQ truncated to payload_bytes -- SF5 uses its first 13 bytes,
SF8 its first 8, both exact. Origin of the sequence is still unknown (not a short
LFSR / not whitening); only the sequence is stored.

RESOLVED by the SF7 third point (step 3, reserved-slot arrangement):
  The SF5 vs SF8 ambiguity (transpose of 2-full-symbols vs 2-columns-of-SF)
  is broken by SF7/OTA8, which shares SF5's payload (OTA8/13B) so only SF
  changes.  SF7 matches SF8's form exactly -- columns k=0,1 of the first 8
  symbols (NOT the first SF symbols: SF7 reserves 8, not 7) -- proving the
  leading-symbol count is the CONSTANT 8 (= cr_den / header length), which the
  SF8-only code had read as range(SF)=8 by coincidence.  SF5 keeps the distinct
  SX1280 low-SF arrangement (first 2 whole symbols), so the law is two regimes
  split at SF7; SF6 (unmeasured) is predicted to share SF5's low-SF form.

RESOLVED by the 4/6 point (cr_li_G_500hz.npz, SF5/CR_LI_4_6/OTA4):
  CR_LI_4_6 shares the whole 4/8 pipeline (plane-major serialize, SF5 first-2-
  symbols reserved, stride-2 D^2 gray, c = G.p0 same truncated _P0_SEQ). Only the
  parity count differs: 2 planes = [pA,pC], the first two 4/8 leave-one-out
  parities, so cr_den-4 parity planes with excl list _PARITY_EXCL[:cr_den-4].

UNRESOLVED:
  * The _P0_SEQ generating formula is unknown; stored as measured bytes.
"""
import numpy as np

# universal additive-constant payload, truncated to payload_bytes (c = G.p0).
_P0_SEQ = bytes.fromhex("fffefcf8f0e1c2850b172f5ebc")

# parity plane order after the 4 data planes, and which data bit each excludes.
# CR_LI_4_8 uses all four leave-one-out parities [pA,pC,pB,pD]; CR_LI_4_6 uses
# the first two of the SAME list, [pA,pC] (recovered from cr_li_G_500hz.npz --
# the 4/6 planes are bit-for-bit the first two 4/8 parity planes, not a distinct
# 2-sum/3-sum set). The number of parity planes is cr_den - 4.
_PARITY_EXCL = [3, 0, 2, 1]   # planes pA,pC,pB,pD  (exclude d3,d0,d2,d1)


def _plane_major_stream(payload_bytes, cr_den):
    """Plane-major Hamming stream: list of payload-bit-index lists.

    Order [d0,d1,d2,d3] + (cr_den-4) parity planes, x nnib nibbles
    (SF-independent). 4/8 -> [d0,d1,d2,d3,pA,pC,pB,pD]; 4/6 -> [d0..d3,pA,pC]."""
    nnib = payload_bytes * 2
    stream = []
    for plane in range(cr_den):
        for n in range(nnib):
            dbits = [4 * n + i for i in range(4)]
            if plane < 4:
                stream.append([dbits[plane]])
            else:
                excl = _PARITY_EXCL[plane - 4]
                stream.append([dbits[j] for j in range(4) if j != excl])
    return stream


# number of leading symbols whose k=0,1 columns are reserved in the standard
# (SF>=7) arrangement. Fixed at 8 (= CR_LI_4_8 cr_den / header length); the
# SF7 third point proved it is a constant, not SF (the earlier SF8-only code
# read it as range(sf)=8 by coincidence -- see module docstring).
_HDR_SYMS = 8

# SF below this uses the SX1280 low-SF special interleaving: the first 2 whole
# symbols are reserved (all zero) instead of the 2-column header arrangement.
_LOW_SF_MAX = 6


def _reserved(sf, nsym):
    """(reserved_slots, sum_rows) -- the reserved-slot arrangement, SF general.

    reserved_slots: set of (symbol, k) that the plane-major stream skips.
    sum_rows: list of (symbol, k, [(s,k),...]) forced to XOR of other slots.

    Two regimes, fixed by the three measured points (SF5 / SF7 / SF8):
      sf <= 6 : first 2 whole symbols reserved, all zero (SF5 measured; SF6
                predicted, same SX1280 low-SF family, unmeasured).
      sf >= 7 : columns k=0,1 of the first _HDR_SYMS=8 symbols reserved; k=0 is
                zero, k=1 = XOR of that symbol's own data slots (k=2..SF-1).
                (SF7 and SF8 both measured, identical -> 8 is a constant.)"""
    if sf <= _LOW_SF_MAX:
        reserved = {(s, k) for s in range(2) for k in range(sf)}
        return reserved, []
    reserved = {(s, k) for s in range(_HDR_SYMS) for k in range(2)}
    sum_rows = [(s, 1, [(s, k) for k in range(2, sf)])
                for s in range(_HDR_SYMS)]
    return reserved, sum_rows


def build(sf, cr_num, cr_den, payload_bytes):
    """Return (c, G, H, P) for the given rate, generated algorithmically.

    Exact for the measured rates (5,4,8,13), (7,4,8,13), (8,4,8,8) and the 4/6
    point (5,4,6,8)."""
    if cr_num != 4 or cr_den not in (6, 8):
        raise NotImplementedError(
            "only CR_LI_4_8 and CR_LI_4_6 Hamming parity are reverse-engineered")

    nb = payload_bytes * 8
    stream = _plane_major_stream(payload_bytes, cr_den)
    coded = len(stream)                         # cr_den * nnib
    nsym = 2 + -(-coded // sf)                  # 2 pad-equivalent + ceil(coded/sf)
    nO = nsym * sf

    reserved, sum_rows = _reserved(sf, nsym)

    # --- step 3: place plane-major stream into the W (interleaver-word) grid,
    #     symbol-major over the non-reserved slots.
    W = np.zeros((nO, nb), dtype=np.uint8)
    slot_src = {}                               # (s,k) -> stream index
    free = [(s, k) for s in range(nsym) for k in range(sf)
            if (s, k) not in reserved]
    for idx, (s, k) in enumerate(free):
        if idx < coded:
            for b in stream[idx]:
                W[s * sf + k, b] ^= 1
            slot_src[(s, k)] = idx
        else:
            # tail: leftover non-reserved slots repeat the stream from index 1
            for b in stream[1 + (idx - coded)]:
                W[s * sf + k, b] ^= 1

    # sum rows (SF8): a reserved column carries the XOR of other slots' sources
    for s, k, srcs in sum_rows:
        acc = np.zeros(nb, dtype=np.uint8)
        for (ss, kk) in srcs:
            if (ss, kk) in slot_src:
                for b in stream[slot_src[(ss, kk)]]:
                    acc[b] ^= 1
        W[s * sf + k] = acc

    # --- step 4: forward per-symbol gray  O = D^2 . W  (stride-2 suffix XOR)
    G = np.zeros_like(W)
    for s in range(nsym):
        b = s * sf
        for m in range(sf):
            acc = np.zeros(nb, dtype=np.uint8)
            t = m
            while t < sf:
                acc ^= W[b + t]
                t += 2
            G[b + m] = acc

    # --- constant c = G.p0 (universal sequence truncated to payload_bytes)
    p0 = np.unpackbits(np.frombuffer(_P0_SEQ[:payload_bytes], dtype=np.uint8),
                       bitorder='little')
    c = ((G.astype(np.int64) @ p0) % 2).astype(np.uint8)

    H, P = _left_inverse_and_parity(G)
    return c, G, H, P


# --- GF(2) left inverse + parity, identical routine to wmeas_solve.py ----------
def _gf2_inv(S):
    n = S.shape[0]
    A = np.concatenate([S % 2, np.eye(n, dtype=np.uint8)], axis=1)
    for col in range(n):
        piv = np.nonzero(A[col:, col])[0]
        assert len(piv), 'singular'
        p = col + piv[0]
        A[[col, p]] = A[[p, col]]
        rows = np.nonzero(A[:, col])[0]
        rows = rows[rows != col]
        A[rows] ^= A[col]
    return A[:, n:]


def _left_inverse_and_parity(G):
    nO, nb = G.shape
    M = G.T.copy() % 2
    piv_cols = []
    r = 0
    for col in range(nO):
        piv = np.nonzero(M[r:, col])[0]
        if len(piv) == 0:
            continue
        p = r + piv[0]
        M[[r, p]] = M[[p, r]]
        rows = np.nonzero(M[:, col])[0]
        rows = rows[rows != r]
        M[rows] ^= M[r]
        piv_cols.append(col)
        r += 1
        if r == nb:
            break
    assert r == nb, f'G rank {r} < {nb}'
    Sinv = _gf2_inv(G[piv_cols] % 2)
    H = np.zeros((nb, nO), dtype=np.uint8)
    H[:, piv_cols] = Sinv
    P = []
    for j in range(nO):
        if j in piv_cols:
            continue
        coef = (G[j].astype(np.int64) @ Sinv) % 2
        prow = np.zeros(nO, dtype=np.uint8)
        prow[j] = 1
        prow[piv_cols] ^= coef.astype(np.uint8)
        P.append(prow)
    return H, np.array(P, dtype=np.uint8)


if __name__ == '__main__':
    all_ok = True
    for (sf, cn, cd, pb), fn in [((5, 4, 8, 13), 'cr_li_G.npz'),
                                 ((7, 4, 8, 13), 'cr_li_G_100hz.npz'),
                                 ((8, 4, 8, 8), 'cr_li_G_50hz.npz'),
                                 ((5, 4, 6, 8), 'cr_li_G_500hz.npz')]:
        c, G, H, P = build(sf, cn, cd, pb)
        d = np.load(fn)
        print(f'== build({sf},{cn},{cd},{pb}) vs {fn} ==')
        for name, got in [('c', c), ('G', G), ('H', H), ('P', P)]:
            exp = d[name]
            ok = got.shape == exp.shape and np.array_equal(got, exp)
            rate = ((got.flatten() == exp.flatten()).mean()
                    if got.shape == exp.shape else float('nan'))
            all_ok &= ok
            print(f'  {name}: shape {got.shape} vs {exp.shape}  '
                  f'exact={ok}  match={rate:.4%}')
    print(f'\nALL MEASURED POINTS (3x4/8 + 1x4/6): '
          f'{"100% OK" if all_ok else "FAILED"}')

    # SF6 (250Hz) -- no measured G; must generate without NotImplementedError.
    c6, G6, H6, P6 = build(6, 4, 8, 8)
    colw = (H6.astype(np.int64) @ G6) % 2  # H.G == I sanity
    ident = np.array_equal(colw, np.eye(G6.shape[1], dtype=np.int64))
    pz = (P6.astype(np.int64) @ G6 % 2).any()
    print(f'\n== build(6,4,8,8) generated: c{c6.shape} G{G6.shape} '
          f'H{H6.shape} P{P6.shape} ==')
    print(f'  G col weights: min={G6.sum(0).min()} max={G6.sum(0).max()} '
          f'mean={G6.sum(0).mean():.2f}')
    print(f'  G row weights: min={G6.sum(1).min()} max={G6.sum(1).max()}')
    print(f'  rank==nb (H.G==I): {ident}   P.G==0: {not pz}')
