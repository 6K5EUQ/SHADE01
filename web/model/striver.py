"""SHADE01 (Striver Mini VTOL 4+1, 신고번호 C2NV2850087) — 콕핏 화면용 3D 모델 (.glb).

    ~/tools/blender-4.5.9-linux-x64/blender -b -P web/model/striver.py -- web/public/model/striver.glb [preview.png]
    ~/tools/blender-4.5.9-linux-x64/blender -b -P web/model/striver.py -- web/public/model/striver_parts.glb --parts

기본은 겉모습만 있는 가벼운 모델(평소 화면). --parts 는 부품 탭이 처음 열릴 때 받는 정밀 모델 —
안쪽 부품, 분해 단위(part_*), 카본 질감, 볼트·연결대·전선까지 넣는다.

치수는 제조사 자료(airframes/striver-mini-vtol/images/02-structure 평면도,
README 제원)에서, 도색·표식은 실기 사진(2026-09-26)에서 뽑았다:
익폭 2.10 m, 동체 1.20 m, 동체 높이 0.156 m, 로터암 x=±0.43 m (카본 원형 파이프),
역T 꼬리, 기수 견인 모터. 전체 흰색이고 우익 윗면에 신고번호를 크게 쓴다.
좌익 윗면에는 같은 글씨로 기체명 SHADE01 을 쓴다.

좌표 (Blender): 기수 -Y, 위 +Z, 좌익 +X. glTF 로 내보내면 기수 +Z, 위 +Y.
three.js 쪽이 이름으로 찾는 노드: rotor_LF/RF/LB/RB, prop_nose, gps.
"""
import bpy, bmesh, math, sys
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
DETAIL = '--parts' in argv          # 부품 탭용 정밀 모델 — 안쪽 부품·분해 단위·질감. 없으면 겉모습만
argv = [a for a in argv if not a.startswith('--')]
OUT = argv[0] if argv else ('striver_parts.glb' if DETAIL else 'striver.glb')
PREVIEW = argv[1] if len(argv) > 1 else None

bpy.ops.wm.read_factory_settings(use_empty=True)
scn = bpy.context.scene

# ── 재질 ──────────────────────────────────────────────────────────────
def mat(name, rgb, rough=0.5, metal=0.0, clear=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*rgb, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    if clear:
        b.inputs['Coat Weight'].default_value = clear
    return m

def srgb(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)

FOAM = mat('foam', srgb('#f1f2f3'), 0.6)
BLACK = mat('black', srgb('#17181b'), 0.5)
INK = mat('ink', srgb('#111214'), 0.7)               # 표식 글씨
CARBON = mat('carbon', srgb('#202226'), 0.3, 0.3, 0.6)
GROOVE = mat('groove', srgb('#c9ccd0'), 0.6)         # 조종면 힌지 홈·판 이음새
ALU = mat('alu', srgb('#c3c7cc'), 0.28, 0.95)
GLASS = mat('dark_grey', srgb('#2e3238'), 0.35, 0.2)
BATT = mat('battery', srgb('#2a2e36'), 0.45)
LABEL = mat('label_red', srgb('#c8302d'), 0.5)
PCB = mat('pcb', srgb('#1f2a24'), 0.5)
GOLD = mat('gold', srgb('#c9a24a'), 0.3, 0.9)
PMBLUE = mat('pm_blue', srgb('#2b4c7e'), 0.4)
XT = mat('xt_yellow', srgb('#e0b51f'), 0.5)
BAYVOL = mat('bayvol', srgb('#3e6ae1'), 0.5)     # 탑재칸 클릭 영역 — 화면에서는 안 그린다
ANOD = mat('anodized', srgb('#1d1e22'), 0.34, 0.85)        # 검정 아노다이징 알루미늄 (모터 받침)
STEEL = mat('steel', srgb('#c4c8cd'), 0.2, 1.0)            # 나사·축
SILVER = mat('silver_alu', srgb('#c9ccd0'), 0.3, 0.95)     # 접이 관절 (무도장 CNC)
RUBBER = mat('rubber', srgb('#141414'), 0.85)
WHITE = mat('white_print', srgb('#ececec'), 0.55)
PROPGREY = mat('prop_grey', srgb('#8e9195'), 0.45)       # 기수 프롭 — APC 16x12E 회색 (실기 사진 2026-11-19)

def carbon_material():
    """2/2 능직 카본 — 이미지 질감 하나(한 칸 16 mm)로 굽는다. glTF 는 절차 질감을 못 싣는다."""
    import numpy as np
    N, T = 128, 32                                   # 칸 128 px = 8 mm, 토우 2 mm = 32 px
    yy, xx = np.mgrid[0:N, 0:N]
    i, j = xx // T, yy // T
    fx, fy = (xx % T + 0.5) / T, (yy % T + 0.5) / T
    warp = ((i - j) % 4) < 2                         # 대각선으로 흐르는 능직
    across = np.where(warp, fx, fy)                  # 토우 폭 방향 위치
    along = np.where(warp, yy, xx)
    v = 0.085 + 0.06 * np.sin(np.pi * across) ** 1.5  # 토우 가운데가 밝고 가장자리가 어둡다
    v += 0.012 * np.sin(along * 0.9 + across * 7)    # 섬유 결
    v = np.where(warp, v * 1.12, v * 0.94)           # 결 방향마다 빛을 다르게 받는다
    px = np.dstack([v * 0.93, v * 0.96, v * 1.02, np.ones_like(v)]).clip(0, 1)
    img = bpy.data.images.new('carbon_twill', N, N, alpha=False)
    img.pixels = px[::-1].astype('float32').ravel()
    img.pack()
    m = bpy.data.materials.new('carbon_twill')
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes['Principled BSDF']
    t = nt.nodes.new('ShaderNodeTexImage'); t.image = img
    nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = 0.34
    b.inputs['Metallic'].default_value = 0.1
    b.inputs['Coat Weight'].default_value = 0.45
    b.inputs['Coat Roughness'].default_value = 0.12
    return m
CARBON_T = carbon_material() if DETAIL else CARBON

def uv_project(o, tile=0.008):
    """면마다 가장 가까운 축 평면으로 펼친다 — 1 UV = tile (m). 튜브는 섬유가 길이 방향으로 간다."""
    me = o.data
    if not me.uv_layers:
        me.uv_layers.new(name='UVMap')
    uv = me.uv_layers.active.data
    for p in me.polygons:
        n = p.normal
        ax = max(range(3), key=lambda k: abs(n[k]))
        a, b = [k for k in range(3) if k != ax]
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            uv[li].uv = (co[a] / tile, co[b] / tile)
    return o

def autosmooth(o, deg=35):
    """부드럽게 칠하되 꺾인 모서리(deg 이상)는 날카롭게 — 원통 뚜껑·모따기가 번지지 않는다."""
    bm = bmesh.new()
    bm.from_mesh(o.data)
    lim = math.radians(deg)
    for f in bm.faces:
        f.smooth = True
    for e in bm.edges:
        if len(e.link_faces) == 2 and e.calc_face_angle(0) > lim:
            e.smooth = False
    bm.to_mesh(o.data)
    bm.free()
    return o

def obj(name, me, m=None, parent=None, smooth=True):
    o = bpy.data.objects.new(name, me)
    scn.collection.objects.link(o)
    if m:
        me.materials.append(m)
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    if parent:
        o.parent = parent
    return o

def modifier_apply(o, kind, **kw):
    md = o.modifiers.new(kind.lower(), kind)
    for k, v in kw.items():
        setattr(md, k, v)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.modifier_apply(modifier=md.name)
    o.select_set(False)

# ── 단면 도구 ─────────────────────────────────────────────────────────
def naca(n=36, t=0.12, m=0.02, p=0.4):
    """(u, v) 루프. u 0=앞전 1=뒷전, v 는 시위 대비 두께. 윗면 TE→LE, 아랫면 LE→TE."""
    def at(x):
        yt = 5 * t * (0.2969 * math.sqrt(x) - 0.126 * x - 0.3516 * x * x + 0.2843 * x ** 3 - 0.1036 * x ** 4)
        yc = (m / (p * p) * (2 * p * x - x * x)) if x < p else (m / ((1 - p) ** 2) * ((1 - 2 * p) + 2 * p * x - x * x))
        return yc + yt, yc - yt
    pts = []
    for i in range(n, -1, -1):
        x = (1 - math.cos(math.pi * i / n)) / 2
        pts.append((x, at(x)[0]))
    for i in range(1, n):
        x = (1 - math.cos(math.pi * i / n)) / 2
        pts.append((x, at(x)[1]))
    return pts

AF = naca(40, 0.125, 0.025, 0.38)
AFT = naca(30, 0.09, 0.0, 0.4)

def loft(name, rings, m, cap=True, parent=None, smooth=True):
    """rings: [[Vector,...], ...] 같은 개수의 닫힌 고리. 사이를 사각면으로 잇는다."""
    bm = bmesh.new()
    vs = [[bm.verts.new(p) for p in r] for r in rings]
    n = len(rings[0])
    for a, b in zip(vs, vs[1:]):
        for j in range(n):
            bm.faces.new((a[j], a[(j + 1) % n], b[(j + 1) % n], b[j]))
    if cap:
        bm.faces.new(list(reversed(vs[0])))
        bm.faces.new(vs[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return obj(name, me, m, parent, smooth)

def wing_ring(x, le_y, chord, z, prof=AF, thick=1.0, twist=0.0):
    r = []
    for u, v in prof:
        yy = le_y + u * chord
        zz = z + v * chord * thick
        # 비틀림(앞전 기준)
        dy, dz = yy - le_y, zz - z
        c, s = math.cos(twist), math.sin(twist)
        r.append(Vector((x, le_y + dy * c - dz * s, z + dy * s + dz * c)))
    return r

def airfoil_top(u, prof=AF):
    """윗면 v(u) — 데칼·힌지선 높이."""
    up = prof[:len(prof) // 2 + 1][::-1]  # LE→TE
    for (u0, v0), (u1, v1) in zip(up, up[1:]):
        if u0 <= u <= u1:
            return v0 + (v1 - v0) * (u - u0) / max(1e-9, u1 - u0)
    return 0.0

def split_prof(prof, uc, rear):
    """단면을 시위 uc 에서 자른다. rear=False 면 앞부분(0..uc), True 면 조종면(uc..1).
    둘 다 닫힌 고리이고 잘린 면은 평평하다. uc 가 같으면 고리 점 개수도 같다."""
    n = len(prof) // 2
    up = prof[:n + 1]                     # TE→LE (u 1→0)
    lo = prof[n + 1:]                     # LE→TE (u 0→1), 양 끝 제외
    lo_full = [prof[n]] + lo + [prof[0]]
    def at(seq, u):
        for (u0, v0), (u1, v1) in zip(seq, seq[1:]):
            if min(u0, u1) <= u <= max(u0, u1):
                return (u, v0 + (v1 - v0) * (u - u0) / ((u1 - u0) or 1e-9))
        return (u, 0.0)
    cu, cl = at(up, uc), at(lo_full, uc)
    if not rear:
        return [cu] + [q for q in up if q[0] < uc] + [q for q in lo if q[0] < uc] + [cl]
    return [q for q in up if q[0] > uc] + [cu, cl] + [q for q in lo if q[0] > uc]

def surface(name, rings, h0, h1, m=None):
    """조종면 — 힌지 h0→h1 을 로컬 Z 축으로 둔 객체로 만든다.
    화면(three.js)은 이 노드를 로컬 Y(= Blender 로컬 Z) 둘레로 돌린다."""
    axis = (h1 - h0).normalized()
    q = axis.to_track_quat('Z', 'Y')
    inv = q.inverted()
    piv = (h0 + h1) / 2
    o = loft(name, [[inv @ (v - piv) for v in r] for r in rings], m or FOAM, parent=root)
    o.location = piv
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = q
    return o

# ── 동체 ─────────────────────────────────────────────────────────────
# (y, 반폭, 윗면 z, 아랫면 z) — 기수(-Y)에서 꼬리로.
FUS = [
    (-0.520, 0.028, 0.020, -0.022),
    (-0.505, 0.036, 0.028, -0.030),
    (-0.470, 0.052, 0.044, -0.048),
    (-0.420, 0.070, 0.060, -0.064),
    (-0.350, 0.086, 0.074, -0.076),
    (-0.260, 0.097, 0.083, -0.080),
    (-0.150, 0.101, 0.086, -0.078),
    (-0.040, 0.098, 0.084, -0.072),
    (0.060, 0.088, 0.078, -0.062),
    (0.150, 0.070, 0.066, -0.048),
    (0.240, 0.050, 0.052, -0.034),
    (0.340, 0.036, 0.040, -0.026),
    (0.460, 0.029, 0.032, -0.021),
    (0.580, 0.025, 0.028, -0.018),
    (0.660, 0.022, 0.026, -0.016),
    (0.700, 0.016, 0.022, -0.012),
]
SEG = 48

def fus_ring(y, w, zt, zb, e=2.4, scale=1.0):
    r = []
    zc, h = (zt + zb) / 2, (zt - zb) / 2
    for i in range(SEG):
        a = 2 * math.pi * i / SEG
        c, s = math.cos(a), math.sin(a)
        x = w * scale * math.copysign(abs(c) ** (2 / e), c)
        z = zc + h * scale * math.copysign(abs(s) ** (2 / e), s)
        # 배를 약간 납작하게
        if z < zc:
            z = zc + (z - zc) * 0.92
        r.append(Vector((x, y, z)))
    return r

def fus_at(y):
    for a, b in zip(FUS, FUS[1:]):
        if a[0] <= y <= b[0]:
            t = (y - a[0]) / (b[0] - a[0])
            return tuple(a[i] + (b[i] - a[i]) * t for i in range(4))
    return FUS[-1]

root = bpy.data.objects.new('SHADE01', None)
scn.collection.objects.link(root)

fus = loft('fuselage', [fus_ring(*s) for s in FUS], FOAM, parent=root)
modifier_apply(fus, 'SUBSURF', levels=2)

def split_y(o, y, name):
    """o 를 y 평면에서 자른다 — 앞(-Y)은 o 에 남기고 뒤는 새 객체 name. 잘린 면은 평평하게 막는다."""
    me2 = o.data.copy()
    o2 = obj(name, me2, None, o.parent)
    for me, front in ((o.data, True), (me2, False)):
        bm = bmesh.new()
        bm.from_mesh(me)
        r = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, y, 0),
                                   plane_no=(0, 1, 0), clear_outer=front, clear_inner=not front)
        cut = [e for e in r['geom_cut'] if isinstance(e, bmesh.types.BMEdge)]
        for f in bmesh.ops.edgeloop_fill(bm, edges=cut)['faces']:
            f.smooth = False
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
    return o2

# 꼬리 뭉치(꼬리 동체 + 수직·수평꼬리)는 결합 링 뒤에서 통째로 빠진다 — 5점 퀵릴리즈 (제조사 images/17)
TAIL_Y = 0.226
split_y(fus, TAIL_Y, 'fuselage_tail')

def band(name, y, width, m, scale=1.004, parent=root):
    """동체를 감는 띠 (해치 이음새·결합부)."""
    rings = []
    for dy in (-width / 2, width / 2):
        yy, w, zt, zb = fus_at(y + dy)
        rings.append(fus_ring(yy, w, zt, zb, scale=scale))
    o = loft(name, rings, m, cap=False, parent=parent)
    modifier_apply(o, 'SOLIDIFY', thickness=0.0008)
    return o

# 꼬리붐 결합부 — 굵은 검정 링 하나와 가는 이음새
band('boom_ring', 0.215, 0.022, BLACK, scale=1.03)
band('boom_seam', 0.245, 0.004, BLACK, scale=1.02)

# 윗면 해치 이음새 — 가는 회색 선
def top_strip(name, y0, y1, xoff, m, wid=0.004, lift=0.0008):
    rings = []
    n = 14
    for k in range(n + 1):
        y = y0 + (y1 - y0) * k / n
        _, w, zt, zb = fus_at(y)
        x = math.copysign(min(abs(xoff), w * 0.8), xoff)
        zc, h = (zt + zb) / 2, (zt - zb) / 2
        z = zc + h * max(0.0, 1 - (abs(x) / w) ** 2.4) ** (1 / 2.4) + lift
        rings.append([Vector((x - wid / 2, y, z)), Vector((x + wid / 2, y, z)),
                      Vector((x + wid / 2, y, z - 0.002)), Vector((x - wid / 2, y, z - 0.002))])
    return loft(name, rings, m, parent=root, smooth=False)

top_strip('hatch_l', -0.43, -0.25, 0.045, GROOVE)
top_strip('hatch_r', -0.43, -0.25, -0.045, GROOVE)

def box(name, size, loc, m, parent=root, rot=(0, 0, 0), bevel=0.0):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    bm.to_mesh(me)
    bm.free()
    o = obj(name, me, m, parent, smooth=False)
    o.location = loc
    o.rotation_euler = rot
    if bevel:
        modifier_apply(o, 'BEVEL', width=bevel, segments=2)
    return o

def cyl(name, r, h, loc, m, parent=root, rot=(0, 0, 0), verts=32, r2=None):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=verts, radius1=r, radius2=r if r2 is None else r2, depth=h)
    bm.to_mesh(me)
    bm.free()
    o = obj(name, me, m, parent)
    o.location = loc
    o.rotation_euler = rot
    return o

def surf_z(y, x=0.0):
    _, w, zt, zb = fus_at(y)
    zc, h = (zt + zb) / 2, (zt - zb) / 2
    return zc + h * max(0.0, 1 - (abs(x) / w) ** 2.4) ** (1 / 2.4)

# 배 — 좌우 검정 타원 패드 두 개 (실기 사진 2026-11-19)
def belly_pad(name, xc, yc, L, W, n=16, k=6, lift=0.0012, th=0.003):
    me = bpy.data.meshes.new(name)
    V = []
    for i in range(n + 1):
        u = -1 + 2 * i / n
        hw = W / 2 * math.sqrt(max(0.0, 1 - u * u)) + 1e-4
        for j in range(k + 1):
            x = xc - hw + 2 * hw * j / k
            y = yc + u * L / 2
            ok, loc, _, _ = fus.ray_cast(Vector((x, y, -0.3)), Vector((0, 0, 1)))
            V.append((x, y, (loc.z if ok else -0.07) - lift))
    F = [(i * (k + 1) + j, (i + 1) * (k + 1) + j, (i + 1) * (k + 1) + j + 1, i * (k + 1) + j + 1) for i in range(n) for j in range(k)]
    me.from_pydata(V, [], F)
    o = obj(name, me, BLACK, root, smooth=True)
    modifier_apply(o, 'SOLIDIFY', thickness=th, offset=1.0)
    return o
for sgn in (-1, 1):
    belly_pad(f'belly_{"L" if sgn > 0 else "R"}', sgn * 0.045, -0.12, 0.17, 0.042)

# ── 기수 모터·프롭 (검정) ─────────────────────────────────────────────
if not DETAIL:
    cyl('nose_mount', 0.029, 0.010, (0, -0.522, -0.001), BLACK, rot=(math.pi / 2, 0, 0))
    cyl('nose_motor', 0.026, 0.030, (0, -0.542, -0.001), ANOD, rot=(math.pi / 2, 0, 0))
    cyl('nose_motor_band', 0.0265, 0.006, (0, -0.535, -0.001), BLACK, rot=(math.pi / 2, 0, 0))

def blade_mesh(name, R, root_c, tip_c, m, thick=0.004, pitch=0.25, n=14):
    """평면형 날 한 장 — 허브(원점)에서 +X 로 뻗는다. 뿌리에서 끝으로 비틀림이 준다."""
    rings = []
    for k in range(n + 1):
        t = k / n
        x = 0.012 + (R - 0.012) * t
        c = root_c + (tip_c - root_c) * t ** 0.8
        c *= (1 - (t ** 6) * 0.55)
        if t < 0.12:
            c = root_c * (0.55 + 0.45 * t / 0.12)
        tw = pitch * (1 - 0.6 * t)
        th = thick * (1 - 0.6 * t)
        prof = [(-0.3, 0), (0.0, 0.5), (0.5, 0.35), (0.7, 0.0), (0.5, -0.25), (0.0, -0.35)]
        ring = []
        for u, v in prof:
            yy, zz = u * c, v * th
            ring.append(Vector((x, yy * math.cos(tw) - zz * math.sin(tw), yy * math.sin(tw) + zz * math.cos(tw))))
        rings.append(ring)
    o = loft(name, rings, m)
    return o

def propeller(name, R, root_c, tip_c, m, hub_m, loc, axis='Z'):
    """2엽 프롭 — 빈 객체(회전축) 아래에 날 두 장과 허브. 회전은 이 객체의 로컬 Z(glTF Y)."""
    e = bpy.data.objects.new(name, None)
    scn.collection.objects.link(e)
    e.parent = root
    e.location = loc
    if axis == 'Y':
        e.rotation_euler = (math.pi / 2, 0, 0)
    for k in range(2):
        b = blade_mesh(f'{name}_b{k}', R, root_c, tip_c, m)
        b.parent = e
        b.rotation_euler = (0, 0, math.pi * k)
    hub = cyl(f'{name}_hub', 0.013, 0.012, (0, 0, 0), hub_m, parent=e)
    return e


# ── 날개 ─────────────────────────────────────────────────────────────
# 평면형은 제조사 평면도(airframes/striver-mini-vtol/images/02, 정사영)를 픽셀로 잰 값 — 날개폭 2100 mm 로
# 축척을 맞췄고 동체 길이가 1217 mm 로 나와 제원 1200 mm 와 1.4% 맞는다 (2026-10-03).
# 앞전은 곧고 뒷전만 줄어든다. 날개 면적 0.591 m² = 제원 59 dm².
LE0, C0, Z0 = -0.245, 0.300, 0.050       # 뿌리 앞전·시위·높이 — 윗면이 동체 등과 거의 같은 높이 (실기 사진 2026-11-19, 얹힌 날개 아님)
DIH = 0.022                              # 상반각 (z/x)
TWK = 0.2                                # 비틀림 반영 비율
def wing_sec(x):
    """(앞전 y, 시위, 높이 z, 비틀림) — 끝 0.12 m 는 둥글게 줄며 위로 휜다 (실기 정면 사진)."""
    ax = abs(x)
    if ax <= 0.93:
        c = C0 - (C0 - 0.262) * (ax / 0.93) ** 1.6     # 0.525 m 0.291 · 0.735 m 0.277 · 0.892 m 0.265
        le = LE0
        zup = 0.0
    else:
        t = (ax - 0.93) / 0.12
        c = 0.262 - 0.10 * t ** 2.2                    # 끝 1.045 m 에서 0.161
        le = LE0 + 0.093 * t ** 2.6                    # 둥근 끝 — 앞전만 뒤로 물린다
        zup = 0.032 * t ** 2
    return le, c, Z0 + ax * DIH + zup, -0.035 * ax / 1.05

XS = [-1.05, -1.045, -1.035, -1.02, -1.0, -0.975, -0.95, -0.93, -0.85, -0.6, -0.3, -0.1, 0.0,
      0.1, 0.3, 0.6, 0.85, 0.93, 0.95, 0.975, 1.0, 1.02, 1.035, 1.045, 1.05]
UA, AX0, AX1 = 0.72, 0.50, 0.95        # 에일러론 힌지 시위 비율, 스팬 구간
def wring(x, prof=AF):
    le, c, z, tw = wing_sec(x)
    return wing_ring(x, le, c, z, prof=prof, twist=tw * TWK)
def whinge(x):
    le, c, z, tw = wing_sec(x)
    return wring(x, [(UA, (airfoil_top(UA) + min(v for u, v in AF if abs(u - UA) < 0.05)) / 2)])[0]
# 좌우 날개는 뿌리(x=±0.10)에서 동체와 갈라진다 — 가운데는 동체 위 날개 안장
WROOT = 0.10
# 날개가 동체 옆에 수평으로 붙으므로 가운데 판은 없다 — 뿌리를 동체 속(x=±0.07)까지 넣어 틈을 막는다
def cut_prof(prof, uc):
    """점 개수는 prof 그대로, 시위 uc 뒤의 점을 힌지 위·아래 점으로 모은다 — 에일러론 칸."""
    cut = split_prof(prof, uc, False)
    cu, cl = cut[0], cut[-1]
    n = len(prof) // 2
    return [(q if q[0] <= uc else (cu if i <= n else cl)) for i, q in enumerate(prof)]

def wing_piece(name, sgn):
    """한쪽 날개 한 조각 — 뿌리부터 끝까지 점을 공유해 이음선 없이 빛이 이어진다. 에일러론 칸은 파낸다."""
    full = [0.07, WROOT, 0.3, 0.5]
    mid = [0.5, 0.6, 0.7, 0.85, 0.93, 0.95]
    tip = [0.95, 0.975, 1.0, 1.02, 1.035, 1.045, 1.05]
    rings = ([wring(sgn * x) for x in full] + [wring(sgn * x, cut_prof(AF, UA)) for x in mid]
             + [wring(sgn * x) for x in tip])
    if sgn < 0:
        rings.reverse()
    o = loft(name, rings, FOAM, parent=root)
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(o.data)
    bm.free()
    return autosmooth(o, 40)

for sgn in (-1, 1):
    s = 'L' if sgn > 0 else 'R'
    mid = sorted(sgn * x for x in (0.5, 0.6, 0.7, 0.85, 0.93, 0.95))
    wing_piece(f'wing_{s}', sgn)
    surface(f'aileron_{s}', [wring(x, split_prof(AF, UA, True)) for x in mid], whinge(mid[0]), whinge(mid[-1]))

def wing_top(x, y):
    """날개 윗면 높이 — 표식·선을 표면에 붙일 때 쓴다."""
    le, c, z, tw = wing_sec(x)
    u = min(1.0, max(0.0, (y - le) / c))
    t = tw * TWK
    return z + u * c * math.sin(t) + airfoil_top(u) * c * math.cos(t)

def airfoil_bot(u, prof=AF):
    """아랫면 v(u)."""
    n = len(prof) // 2
    lo = prof[n:] + [prof[0]]             # LE→TE
    for (u0, v0), (u1, v1) in zip(lo, lo[1:]):
        if u0 <= u <= u1:
            return v0 + (v1 - v0) * (u - u0) / max(1e-9, u1 - u0)
    return 0.0

def wing_bot(x, y):
    le, c, z, tw = wing_sec(x)
    u = min(1.0, max(0.0, (y - le) / c))
    t = tw * TWK
    return z + u * c * math.sin(t) + airfoil_bot(u) * c * math.cos(t)

def wing_mid(x, u):
    """시위 비율 u 자리의 (y, 두께 가운데 z)."""
    le, c, z, tw = wing_sec(x)
    t = tw * TWK
    return le + u * c, z + u * c * math.sin(t) + (airfoil_top(u) + airfoil_bot(u)) / 2 * c * math.cos(t)

def tube(name, r, p0, p1, m, parent=root, verts=20):
    d = p1 - p0
    o = cyl(name, r, d.length, (p0 + p1) / 2, m, parent=parent, verts=verts)
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(d.normalized())
    return o

def top_only(o):
    """아랫면을 지운다 — 실기의 결합 띠는 윗면에만 보인다 (밑에서 보면 다리처럼 보였다, 2026-11-19)."""
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.normal_update()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.normal.z < -0.1], context='FACES')
    bm.to_mesh(o.data)
    bm.free()
    return o

def wing_band(name, x0, x1, m, grow=1.02, n=4):
    rs = []
    for k in range(n + 1):
        x = x0 + (x1 - x0) * k / n
        le, c, z, tw = wing_sec(x)
        cc = c * grow
        rs.append(wing_ring(x, le - (cc - c) * 0.5, cc, z - 0.0005, thick=grow, twist=tw * TWK))
    return loft(name, rs, m, parent=root)

def surface_line(name, x0, x1, u, m, wid=0.003, n=10):
    """날개 윗면을 따라 스팬 방향으로 가는 선 (시위 비율 u, x0→x1)."""
    rings = []
    for k in range(n + 1):
        x = x0 + (x1 - x0) * k / n
        le, c, _, _ = wing_sec(x)
        y = le + u * c
        z = wing_top(x, y) + 0.0006
        rings.append([Vector((x, y - wid / 2, z)), Vector((x, y + wid / 2, z)),
                      Vector((x, y + wid / 2, z - 0.0015)), Vector((x, y - wid / 2, z - 0.0015))])
    return loft(name, rings, m, parent=root, smooth=False)

for sgn in (-1, 1):
    s = 'L' if sgn > 0 else 'R'
    # 날개-동체 결합부 검정 띠
    xs = sorted((sgn * 0.100, sgn * 0.116))
    top_only(wing_band(f'root_band_{s}', xs[0], xs[1], BLACK, grow=1.03, n=1))
    # 에일러론 힌지 홈 · 힌지 세 개 · 서보 혼 덮개
    for k, xx in enumerate((0.56, 0.72, 0.88)):
        x = sgn * xx
        le, c, _, _ = wing_sec(x)
        y = le + 0.72 * c
        box(f'hinge_{s}{k}', (0.004, 0.022, 0.0015), (x, y, wing_top(x, y) + 0.0007), BLACK)
        box(f'hinge_{s}{k}a', (0.012, 0.003, 0.0015), (x, y - 0.011, wing_top(x, y - 0.011) + 0.0007), BLACK)
        box(f'hinge_{s}{k}b', (0.012, 0.003, 0.0015), (x, y + 0.011, wing_top(x, y + 0.011) + 0.0007), BLACK)
    x = sgn * 0.64
    le, c, _, _ = wing_sec(x)
    y = le + 0.84 * c
    box(f'servo_{s}', (0.028, 0.022, 0.0015), (x, y, wing_top(x, y) + 0.0007), BLACK)

# ── 표식 — 글자를 메시로 만들어 표면에 눌러 붙인다 ─────────────────────
FONT = None
# 실기 신고번호는 Arial Narrow Bold 계열 — 같은 폭의 Liberation Sans Narrow Bold 를 쓴다
import os
for f in ('/usr/share/fonts/truetype/liberation/LiberationSansNarrow-Bold.ttf',
          '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'):
    if os.path.exists(f):
        FONT = bpy.data.fonts.load(f)
        break

def lettering(name, body, length, place, m=INK, k=None):
    """body 를 폭 length 로 맞춘 평면 글자(+X 로 읽힘, 윗변 +Y)로 만들고
    place(tx, ty) → Vector 로 꼭짓점마다 옮긴다. 곡면을 따라가게 잘게 나눈다."""
    cu = bpy.data.curves.new(name, 'FONT')
    cu.body = body
    if FONT:
        cu.font = FONT
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    cu.fill_mode = 'BOTH'
    cu.resolution_u = 4
    o = bpy.data.objects.new(name, cu)
    scn.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.convert(target='MESH')
    o.select_set(False)
    me = o.data
    xs = [v.co.x for v in me.vertices]
    if k is None:
        k = length / (max(xs) - min(xs))
    half = (max(xs) - min(xs)) * k / 2
    bm = bmesh.new()
    bm.from_mesh(me)
    # 곡면을 따라가도록 1 cm 격자로 자른다 (글자 모양은 그대로 둔다)
    lo = [min(v.co[i] for v in bm.verts) for i in (0, 1)]
    hi = [max(v.co[i] for v in bm.verts) for i in (0, 1)]
    step = 0.01 / k
    for i, no in ((0, (1, 0, 0)), (1, (0, 1, 0))):
        t = lo[i] + step
        while t < hi[i]:
            co = [0, 0, 0]; co[i] = t
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no)
            t += step
    bmesh.ops.triangulate(bm, faces=bm.faces)
    for v in bm.verts:
        v.co = place(v.co.x * k, v.co.y * k, half)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    me.materials.append(m)
    for p in me.polygons:
        p.use_smooth = False
    o.parent = root
    return k

# 신고번호 — 우익(-X) 윗면, 뿌리→끝으로 읽히고 글자 윗변이 앞전 쪽 (실기와 같다)
REG = 'C2NV2850087'
RX0, RX1 = 0.21, 0.93            # 끝쪽으로 — 날개끝 곡면(0.93~)이 시작하기 전까지
def reg_place(tx, ty, half):
    x = -((RX0 + RX1) / 2 + tx)       # 읽는 방향 = -X
    le, c, _, _ = wing_sec(x)
    y = le + 0.38 * c - ty            # 윗변 = 앞전(-Y)
    return Vector((x, y, wing_top(x, y) + 0.0009))
REG_K = lettering('registration', REG, RX1 - RX0, reg_place)

# 기체명 — 좌익(+X) 윗면, 신고번호와 같은 글자 크기·방향 (뒤에서 읽힘), 가운데가 NX
NX = 0.58
def name_place(tx, ty, half):
    x = NX - tx          # 읽는 방향 = -X (끝→뿌리)
    le, c, _, _ = wing_sec(x)
    y = le + 0.38 * c - ty
    return Vector((x, y, wing_top(x, y) + 0.0009))
lettering('name', 'SHADE01', None, name_place, k=REG_K)

# ── 꼬리 ─────────────────────────────────────────────────────────────
HT_LE, HT_C, HT_Z = 0.510, 0.180, 0.010    # 평면도: 앞전 날개 앞전 +0.755 m, 뒷전 +0.933 m, 반폭 0.327 m
def ht_sec(x):
    ax = abs(x)
    if ax <= 0.28:
        return HT_LE + 0.031 * ax / 0.28, HT_C - 0.033 * ax / 0.28
    t = (ax - 0.28) / 0.055
    return HT_LE + 0.031 + 0.035 * t ** 2, HT_C - 0.033 - 0.05 * t ** 1.6
hx = [-0.335, -0.332, -0.325, -0.31, -0.28, -0.15, 0.0, 0.15, 0.28, 0.31, 0.325, 0.332, 0.335]
UE = 0.66
hring = lambda x, prof=AFT: wing_ring(x, *ht_sec(x), HT_Z, prof=prof)
def hhinge(x):
    le, c = ht_sec(x)
    return Vector((x, le + UE * c, HT_Z))
loft('htail', [hring(x) for x in (-0.03, 0.0, 0.03)], FOAM, parent=root)
for sgn in (-1, 1):
    s = 'L' if sgn > 0 else 'R'
    mid = sorted(sgn * x for x in (0.03, 0.1, 0.2, 0.28, 0.30))
    tip = sorted(sgn * x for x in (0.30, 0.31, 0.325, 0.332, 0.335))
    loft(f'htail_mid_{s}', [hring(x, split_prof(AFT, UE, False)) for x in mid], FOAM, parent=root)
    loft(f'htail_tip_{s}', [hring(x) for x in tip], FOAM, parent=root)
    surface(f'elevator_{s}', [hring(x, split_prof(AFT, UE, True)) for x in mid], hhinge(mid[0]), hhinge(mid[-1]))
# 수직꼬리 — 앞전이 크게 후퇴하고 위 뒤쪽이 둥글다
def vt_ring(z, le, c):
    return [Vector((v * c, le + u * c, z)) for u, v in AFT]
VT = [(0.012, 0.455, 0.235), (0.05, 0.475, 0.222), (0.12, 0.510, 0.195), (0.20, 0.548, 0.165),
      (0.255, 0.572, 0.143), (0.285, 0.588, 0.122), (0.300, 0.603, 0.098), (0.306, 0.618, 0.07)]
UR = 0.66
def vt_ring_p(z, le, c, prof):
    return [Vector((v * c, le + u * c, z)) for u, v in prof]
VT_R = [q for q in VT if q[0] <= 0.285]
loft('vtail', [vt_ring_p(*q, split_prof(AFT, UR, False)) for q in VT_R], FOAM, parent=root)
loft('vtail_top', [vt_ring(*q) for q in VT if q[0] >= 0.285], FOAM, parent=root)
rh = lambda q: Vector((0, q[1] + UR * q[2], q[0]))
surface('rudder', [vt_ring_p(*q, split_prof(AFT, UR, True)) for q in VT_R], rh(VT_R[0]), rh(VT_R[-1]))

def vt_at(z):
    for a, b in zip(VT, VT[1:]):
        if a[0] <= z <= b[0]:
            t = (z - a[0]) / (b[0] - a[0])
            return a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t
    return VT[-1][1], VT[-1][2]

def vt_side(y, z, sgn, lift=0.0008):
    le, c = vt_at(z)
    u = min(1.0, max(0.0, (y - le) / c))
    return Vector((sgn * (airfoil_top(u, AFT) * c + lift), y, z))

# 러더 서보 — 우면(-X) 고정면 뒤쪽 아래에 검정 덮개(50 mm 각), 연결대가 러더 혼으로 간다.
# 좌면(+X)은 러더 위 작은 검정 판뿐 (실기 사진 2026-11-19).
def rudder_hinge_y(z):
    le, c = vt_at(z)
    return le + UR * c
SVZ = 0.085
SVY = rudder_hinge_y(SVZ) - 0.085
box('rudder_servo_-1', (0.002, 0.05, 0.05), vt_side(SVY, SVZ, -1, 0.0012), BLACK, bevel=0.0006)
RHZ = SVZ + 0.018
_rh = rudder_hinge_y(RHZ)
_rud = bpy.data.objects['rudder']
for sgn, sz in ((-1, (0.002, 0.014, 0.022)), (1, (0.002, 0.020, 0.034))):
    o = box(f'rudder_servo_horn{sgn}', sz, vt_side(_rh + 0.004 + sz[1] / 2, RHZ - (0.0 if sgn < 0 else 0.012), sgn, 0.0012), BLACK)
    bpy.context.view_layer.update()
    o.parent = _rud
    o.matrix_parent_inverse = _rud.matrix_world.inverted()
tube('rudder_servo_rod', 0.0007, vt_side(SVY + 0.012, RHZ, -1, 0.0045), vt_side(_rh + 0.008, RHZ, -1, 0.0045), STEEL, verts=8)
for sgn in (-1, 1):
    # 힌지 세 개
    for k, zz in enumerate((0.07, 0.14, 0.21)):
        le, c = vt_at(zz)
        box(f'rudder_hinge_{sgn}{k}', (0.0015, 0.022, 0.004), vt_side(le + 0.66 * c, zz, sgn), BLACK)

# ── 크루즈 ESC 창 — 기수 좌측(+X) 옆구리, MFE 6100 방열판이 보인다 (실기 사진 2026-11-19)
def side_pt(y, z, lift=0.0):
    """동체 +X 옆면의 (y, z) 자리 — 다듬어진(SUBSURF) 실제 면에 광선을 쏘아 찾는다."""
    ok, loc, _, _ = fus.ray_cast(Vector((0.3, y, z)), Vector((-1, 0, 0)))
    return Vector((loc.x + lift, y, z)) if ok else Vector((0.09 + lift, y, z))
def side_patch(name, y0, y1, z0, z1, m, lift, n=12, k=8):
    """옆면(+X)에 붙는 얇은 판 — 곡면을 따르는 격자 한 장, 면은 바깥(+X)을 본다."""
    me = bpy.data.meshes.new(name)
    V = [tuple(side_pt(y0 + (y1 - y0) * i / n, z0 + (z1 - z0) * j / k, lift)) for i in range(n + 1) for j in range(k + 1)]
    F = [(i * (k + 1) + j, (i + 1) * (k + 1) + j, (i + 1) * (k + 1) + j + 1, i * (k + 1) + j + 1) for i in range(n) for j in range(k)]
    me.from_pydata(V, [], F)
    return obj(name, me, m, root, smooth=True)
EY0, EY1, EZ0, EZ1 = -0.372, -0.300, -0.044, 0.000
side_patch('esc_window', EY0 - 0.003, EY1 + 0.003, EZ0 - 0.003, EZ1 + 0.003, RUBBER, 0.0005)
for i in range(9):
    for j in range(6):
        y = EY0 + 0.004 + i * 0.0062
        z = EZ0 + 0.004 + j * 0.0072
        p_ = side_pt(y, z, 0.0014)
        box(f'esc_pin{i}{j}', (0.0012, 0.0044, 0.0054), tuple(p_), GLASS)
side_patch('esc_label', EY1 - 0.011, EY1, EZ0, EZ1, BLACK, 0.0010, n=2, k=8)

# 수직꼬리 글씨 — 실기 스티커 6K5EUQ, 좌면(+X)만. 뿌리→끝으로 읽힌다 (실기 사진 2026-11-19).
# 글자 윗변이 앞전 쪽.
FIN_FONT = bpy.data.fonts.load('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf') \
    if os.path.exists('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf') else FONT
# 글줄은 러더 힌지와 나란한 곧은 줄 — 힌지 앞 36 mm 를 가운데로 (글자는 기울이지 않고 줄째 돌린다).
FZ0, FZ1 = 0.035, 0.245
def fin_yc(z):
    le, c = vt_at(z)
    return le + UR * c - 0.036
_p0 = Vector((fin_yc(FZ0), FZ0)); _p1 = Vector((fin_yc(FZ1), FZ1))
_dv = (_p1 - _p0).normalized(); _nv = Vector((-_dv.y, _dv.x))      # 줄 방향 · 그 수직(앞전 쪽 = -Y)
_pm = (_p0 + _p1) / 2
_font_keep = FONT
FONT = FIN_FONT
for sgn in (1,):          # 실기는 좌면(+X)에만 붙어 있다 (2026-11-19)
    def _fin_place(tx, ty, half, sgn=sgn):
        q = _pm + _dv * tx + _nv * (ty * sgn)
        return vt_side(q.x, q.y, sgn, 0.0009)
    lettering(f'fin_text_{"L" if sgn > 0 else "R"}', '6K5EUQ', (_p1 - _p0).length, _fin_place)
FONT = _font_keep
# 수평꼬리 뿌리 결합 띠 (검정, 시위 전체를 감는 가는 띠) · 엘리베이터 힌지 클립 둘씩
for sgn in (-1, 1):
    s = 'L' if sgn > 0 else 'R'
    xs = sorted((sgn * 0.030, sgn * 0.042))
    rs = []
    for x in xs:
        le, c = ht_sec(x)
        rs.append(wing_ring(x, le - 0.002, c * 1.01, HT_Z, prof=AFT, thick=1.3))
    top_only(loft(f'ht_root_{sgn}', rs, BLACK, parent=root))
    for k, xx in enumerate((0.13, 0.23)):
        hp = hhinge(sgn * xx)
        le, c = ht_sec(sgn * xx)
        hb = HT_Z - airfoil_top(UE, AFT) * c * 0.9
        box(f'hd_{s}_clip{k}', (0.008, 0.012, 0.004), (hp.x, hp.y, hb - 0.0015), BLACK, bevel=0.0008)

# ── VTOL 로터암 (카본 원형 파이프) ─────────────────────────────────────
ARM_Y0, ARM_Y1 = -0.562, 0.253
FRONT_Y, BACK_Y = -0.537, 0.228     # 평면도: 앞 로터 날개 앞전 −0.292 m, 뒤 +0.473 m
def pcyl(name, r, h, loc, m, axis='Z', verts=40, bevel=0.0, r2=None, parent=root):
    """원통 — 축 X/Y/Z, 모서리 모따기, 뚜껑은 날카롭게."""
    o = cyl(name, r, h, loc, m, parent=parent, verts=verts, r2=r2)
    o.rotation_euler = {'Z': (0, 0, 0), 'Y': (math.pi / 2, 0, 0), 'X': (0, math.pi / 2, 0)}[axis]
    if bevel:
        modifier_apply(o, 'BEVEL', width=bevel, segments=2, limit_method='ANGLE')
    return autosmooth(o)

def pbox(name, size, loc, m, bevel=0.0, parent=root, rot=(0, 0, 0)):
    o = box(name, size, loc, m, parent=parent, rot=rot)
    if bevel:
        modifier_apply(o, 'BEVEL', width=bevel, segments=2, limit_method='ANGLE')
    return autosmooth(o)

def screw(name, loc, down=True, r=0.0027, washer=True, parent=root):
    """육각 홈 볼트 머리 (+와셔). down 이면 머리가 아래를 본다."""
    sz = -1 if down else 1
    x, y, z = loc
    if washer:
        pcyl(f'{name}_w', r * 1.65, 0.0006, (x, y, z + sz * 0.0003), STEEL, verts=24, parent=parent)
    hz = z + sz * (0.0006 + 0.0011)
    pcyl(f'{name}_h', r, 0.0022, (x, y, hz), STEEL, verts=24, bevel=0.0005, parent=parent)
    pcyl(f'{name}_s', r * 0.45, 0.0008, (x, y, hz + sz * 0.0008), BLACK, verts=6, parent=parent)

def blade_detail(name, R, m, parent, P=0.127, croot=0.021, cmax=0.038, ctip=0.021, tmax=0.13, tex=True):
    """프롭 날 한 장 — +X 로 뻗는다. 피치 P(m) 의 실제 비틀림, 뿌리에서 넓어졌다 끝이 타원으로 준다."""
    rings = []
    N = 26
    for k in range(N + 1):
        t = k / N
        rad_ = 0.014 + (R - 0.014) * t
        if t < 0.3:
            c = croot + (cmax - croot) * math.sin(t / 0.3 * math.pi / 2)
        else:
            c = cmax - (cmax - ctip) * (t - 0.3) / 0.6
        if t > 0.9:
            c *= math.sqrt(max(0.02, 1 - ((t - 0.9) / 0.1) ** 2))
        beta = math.atan(P / (2 * math.pi * max(rad_, 0.03)))
        th = c * (tmax - 0.07 * t)
        ring = []
        for kk in range(16):
            a = 2 * math.pi * kk / 16
            u = (1 - math.cos(a)) / 2                     # 0 앞전 ~ 1 뒷전
            half = 5 * (0.2969 * math.sqrt(u) - 0.126 * u - 0.3516 * u * u + 0.2843 * u ** 3 - 0.1036 * u ** 4)
            zz = (0.5 * half * th / 0.6) * (1 if a < math.pi else -1) + th * 0.25 * math.sin(math.pi * u)   # 얇은 캠버
            yy = (u - 0.32) * c
            ring.append(Vector((rad_, yy * math.cos(beta) - zz * math.sin(beta), yy * math.sin(beta) + zz * math.cos(beta))))
        rings.append(ring)
    o = autosmooth(loft(name, rings, m, parent=parent), 50)
    return uv_project(o) if tex else o

def blade1550(name, R, m, parent):
    return blade_detail(name, R, m, parent)

def nose_motor_vents(pre, y, r):
    """X4120 벨 옆 통풍구 — 둘레에 검은 구멍 10개 (실기 사진 2026-11-19)."""
    for k in range(10):
        a = 2 * math.pi * k / 10
        cyl(f'{pre}{k}', 0.0034, 0.0012, (r * math.cos(a), y, -0.001 + r * math.sin(a)), RUBBER,
            rot=(0, math.pi / 2 - a, 0), verts=12)

def nose_prop(detail):
    """기수 프롭 APC 16x12E — 지름 406 mm, 피치 305 mm, 회색. 회전축 = prop_nose 의 로컬 Z (= 앞)."""
    pn = bpy.data.objects.new('prop_nose', None)
    scn.collection.objects.link(pn)
    pn.parent = root
    pn.location = (0, -0.563, -0.001)
    pn.rotation_euler = (math.pi / 2, 0, 0)
    if detail:
        pcyl('prop_nose_adapter', 0.012, 0.006, (0, 0, -0.003), SILVER, bevel=0.0008, parent=pn)
    for k in range(2):
        b = blade_detail(f'prop_nose_b{k}', 0.203, PROPGREY, pn, P=0.305, croot=0.017, cmax=0.034, ctip=0.016, tmax=0.11, tex=False)
        b.rotation_euler = (0, 0, math.pi * k)
    pcyl('prop_nose_hub', 0.014, 0.012, (0, 0, 0), PROPGREY, bevel=0.0015, parent=pn)
    pcyl('spinner', 0.0125, 0.03, (0, 0, 0.021), BLACK, r2=0.0045, verts=48, bevel=0.0008, parent=pn)
    return pn

if not DETAIL:
    nose_prop(False)
    nose_motor_vents('nose_vent', -0.548, 0.0258)

def wire(name, pts, r, m, n=8, seg=6, parent=root):
    """전선 — 점들을 부드럽게 잇는 관. 단면이 비틀리지 않게 법선을 끌고 간다."""
    P = [Vector(p) for p in pts]
    path = []
    for i in range(len(P) - 1):
        p0, p1, p2, p3 = P[max(0, i - 1)], P[i], P[i + 1], P[min(len(P) - 1, i + 2)]
        for k in range(seg):
            t = k / seg; t2 = t * t; t3 = t2 * t
            path.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    path.append(P[-1])
    rings, prev = [], None
    for i, p in enumerate(path):
        td = (path[min(len(path) - 1, i + 1)] - path[max(0, i - 1)]).normalized()
        if prev is None:
            ax = Vector((0, 0, 1)) if abs(td.z) < 0.9 else Vector((1, 0, 0))
            nv = td.cross(ax).normalized()
        else:
            nv = (prev - td * prev.dot(td)).normalized()
        prev = nv
        bv = td.cross(nv)
        rings.append([p + (nv * math.cos(2 * math.pi * k / n) + bv * math.sin(2 * math.pi * k / n)) * r for k in range(n)])
    return autosmooth(loft(name, rings, m, parent=parent), 60)

def screw_x(name, loc, sgn, r=0.0022, parent=root):
    """옆을 보는 볼트 머리 — sgn 쪽(±X)으로."""
    x, y, z = loc
    pcyl(f'{name}_h', r, 0.0016, (x + sgn * 0.0008, y, z), STEEL, axis='X', verts=20, bevel=0.0004, parent=parent)
    pcyl(f'{name}_s', r * 0.45, 0.0006, (x + sgn * 0.0017, y, z), BLACK, axis='X', verts=6, parent=parent)

def top_patch(name, x0, x1, u0, u1, m, lift=0.0006, n=10, bottom=False):
    """날개 윗면(또는 밑면)에 붙는 판 — 스팬 x0~x1, 시위 u0~u1."""
    rings = []
    for k in range(n + 1):
        u = u0 + (u1 - u0) * k / n
        q = []
        for x in (x0, x1):
            le, c, _, _ = wing_sec(x)
            y = le + u * c
            z = (wing_bot(x, y) - lift) if bottom else (wing_top(x, y) + lift)
            q.append(Vector((x, y, z)))
        dz = 0.0012 if bottom else -0.0012
        rings.append([q[0], q[1], q[1] + Vector((0, 0, dz)), q[0] + Vector((0, 0, dz))])
    return loft(name, rings, m, parent=root, smooth=False)

def vtol_arm_detail(sgn):
    """로터암 — 날개 밑 20 mm 각튜브, 앞전·뒷전 밖 알루미늄 접이 관절, 둥근 카본 튜브,
    검정 아노다이징 모터 받침(ESC 칸), M4112 모터, 1550 카본 프롭 (제조사 images/13·14, M4112 제품 사진)."""
    S = 'L' if sgn > 0 else 'R'
    x = sgn * 0.419
    le, c, z, tw = wing_sec(x)
    zb = z + min(v for u, v in AF) * c
    az = zb - 0.013
    te = le + c
    yfold = {'F': le - 0.028, 'B': te + 0.028}
    # 날개 밑 각튜브 — 두 접이 관절 사이
    sq0, sq1 = yfold['F'] + 0.03, yfold['B'] - 0.03
    o = pbox(f'armd_{S}_sq', (0.02, sq1 - sq0, 0.02), (x, (sq0 + sq1) / 2, az), CARBON_T, bevel=0.0015)
    uv_project(o)
    # 날개 탄소튜브 자리 두 곳 — 각튜브를 받치는 띠판과 와셔 단 볼트 4개
    for nm, u in (('main', 0.25), ('aux', 0.62)):
        yy, _ = wing_mid(x, u)
        pbox(f'armd_{S}_strap_{nm}', (0.046, 0.022, 0.0025), (x, yy, az - 0.0112), ANOD, bevel=0.0007)
        for kx in (-1, 1):
            for ky in (-1, 1):
                screw(f'armd_{S}_strap_{nm}{kx}{ky}', (x + kx * 0.017, yy + ky * 0.0075, az - 0.0125))
    for F, yy in (('F', FRONT_Y), ('B', BACK_Y)):
        d = 1 if F == 'F' else -1                 # 모터에서 날개 쪽 (+Y = 꼬리)
        yf = yfold[F]
        # 접이 관절 — 각튜브 소켓 · 힌지 · 둥근 튜브 소켓 · 잠금 링
        pbox(f'armd_{S}{F}_fold_sq', (0.026, 0.03, 0.026), (x, yf + d * 0.017, az), SILVER, bevel=0.002)
        pcyl(f'armd_{S}{F}_fold_rd', 0.0138, 0.02, (x, yf - d * 0.011, az), SILVER, axis='Y', bevel=0.001)
        pcyl(f'armd_{S}{F}_fold_ring', 0.0158, 0.013, (x, yf - d * 0.027, az), SILVER, axis='Y', verts=48, bevel=0.0012)
        for k in range(2):
            pcyl(f'armd_{S}{F}_fold_groove{k}', 0.0161, 0.0007, (x, yf - d * (0.023 + 0.008 * k), az), BLACK, axis='Y', verts=48)
        for kx in (-1, 1):
            pcyl(f'armd_{S}{F}_fold_knuckle{kx}', 0.0055, 0.009, (x + kx * 0.0085, yf, az - 0.0125), SILVER, axis='X', bevel=0.0008)
        pcyl(f'armd_{S}{F}_fold_pin', 0.0022, 0.03, (x, yf, az - 0.0125), STEEL, axis='X', verts=16)
        pbox(f'armd_{S}{F}_fold_latch', (0.022, 0.034, 0.003), (x, yf + d * 0.004, az - 0.0168), SILVER, bevel=0.0008)
        pcyl(f'armd_{S}{F}_fold_set', 0.0022, 0.002, (x + sgn * 0.0131, yf + d * 0.017, az + 0.004), BLACK, axis='X', verts=6)
        # 모터 받침 — 검정 아노다이징, 모터 쪽 반원, 팔 쪽 클램프 링과 볼트 2개
        # 실기 사진(2026-11-19): ESC 가 든 모서리 둥근 납작한 상자 (73 × 54 × 21), 모터는 가운데, 다리 없음
        L = 0.0405
        pbox(f'armd_{S}{F}_base', (0.054, 0.073, 0.021), (x, yy, az), ANOD, bevel=0.005)
        # ESC — MFE ESC 650 (6S 50A, 49 g) 가 받침 안에 방열 실리콘 패드와 함께 들어 있다 (부품 README). 분해도에서만 보인다
        ESCM = mat('esc650', srgb('#1b2433'), 0.55)
        PADM = mat('esc_pad', srgb('#3d7fd1'), 0.7)
        pbox(f'armd_{S}{F}_esc', (0.026, 0.058, 0.009), (x, yy - d * 0.004, az - 0.001), ESCM, bevel=0.0015)
        pbox(f'armd_{S}{F}_escpad', (0.024, 0.05, 0.0015), (x, yy - d * 0.004, az + 0.0045), PADM, bevel=0.0004)
        lettering(f'armd_{S}{F}_esclabel', 'MFE 650', 0.016, lambda tx, ty, half, x=x, yy=yy, d=d: Vector((x - ty, yy - d * 0.004 + tx, az - 0.0057)), m=WHITE)
        for k in range(3):
            wire(f'armd_{S}{F}_escmw{k}', [(x - 0.008 + k * 0.008, yy - d * 0.033, az - 0.001), (x - 0.008 + k * 0.008, yy - d * 0.04, az + 0.002)], 0.0016, BLACK)
        for k, m_ in enumerate((mat('esc_red', srgb('#b3261e'), 0.45), BLACK)):
            wire(f'armd_{S}{F}_escpw{k}', [(x - 0.004 + k * 0.008, yy + d * 0.025, az - 0.001), (x - 0.004 + k * 0.008, yy + d * 0.034, az)], 0.002, m_)
        ye = yy + d * L
        pcyl(f'armd_{S}{F}_collar', 0.0138, 0.02, (x, ye + d * 0.008, az), ANOD, axis='Y', bevel=0.0012)
        for k in range(2):
            pcyl(f'armd_{S}{F}_collar_g{k}', 0.0141, 0.0008, (x, ye + d * (0.004 + 0.008 * k), az), BLACK, axis='Y', verts=40)
        for k in range(2):
            screw(f'armd_{S}{F}_collar{k}', (x, ye + d * (0.004 + 0.009 * k), az - 0.0138), r=0.0022, washer=False)
        # 둥근 카본 튜브 — 받침 클램프에서 접이 관절까지
        y0, y1 = ye + d * 0.016, yf - d * 0.033
        o = pcyl(f'armd_{S}{F}_tube', 0.011, abs(y1 - y0), (x, (y0 + y1) / 2, az), CARBON_T, axis='Y', verts=40)
        uv_project(o)
        # 모터 M4112 — ⌀49.8 × 27, 플랜지 · 틈 · 벨 · 아래 홈 두 줄 · 윗면 구멍 8개 · 축
        zt = az + 0.0105
        pcyl(f'armd_{S}{F}_mflange', 0.0225, 0.002, (x, yy, zt + 0.001), ANOD, bevel=0.0004)
        for k in range(3):     # 통풍 링 — 얇은 판 셋과 틈
            pcyl(f'armd_{S}{F}_mfin{k}', 0.0238, 0.0011, (x, yy, zt + 0.0028 + k * 0.0019), ANOD, verts=64)
            pcyl(f'armd_{S}{F}_mslot{k}', 0.0215, 0.0008, (x, yy, zt + 0.0038 + k * 0.0019), RUBBER, verts=32)
        pcyl(f'armd_{S}{F}_mgap', 0.0232, 0.0015, (x, yy, zt + 0.00475), BLACK)
        pcyl(f'armd_{S}{F}_bell', 0.0249, 0.0215, (x, yy, zt + 0.01625), ANOD, verts=64, bevel=0.0018)
        for k, zz in enumerate((0.0085, 0.0104)):
            pcyl(f'armd_{S}{F}_mgroove{k}', 0.02505, 0.0006, (x, yy, zt + zz), BLACK, verts=64)
        top = zt + 0.027
        for k in range(8):
            a = math.pi / 4 * k + math.pi / 8
            rr_ = 0.0062 if k % 2 else 0.0076
            pcyl(f'armd_{S}{F}_mhole{k}', 0.0014, 0.0008, (x + rr_ * math.cos(a), yy + rr_ * math.sin(a), top - 0.0002), BLACK, verts=12)
        pcyl(f'armd_{S}{F}_mshaft', 0.0042, 0.003, (x, yy, top + 0.0015), STEEL, bevel=0.0005)
        lettering(f'armd_{S}{F}_mlabel', 'M4112', 0.013,
                  lambda tx, ty, half, x=x, yy=yy, top=top: Vector((x + tx, yy - 0.0158 + ty, top + 0.0002)), m=WHITE)
        # 프롭 1550 — 어댑터 원판 · 볼트 4 · 날 둘 · 너트. 회전축 = rotor_* 의 로컬 Z
        e = bpy.data.objects.new(f'rotor_{S}{F}', None)
        scn.collection.objects.link(e)
        e.parent = root
        e.location = (x, yy, top + 0.0045)
        e.rotation_euler = (0, 0, {'LF': 0.4, 'RF': 1.9, 'LB': 2.7, 'RB': 0.9}[S + F])
        pcyl(f'rotor_{S}{F}_adapter', 0.0128, 0.003, (0, 0, -0.0015), SILVER, bevel=0.0006, parent=e)
        for k in range(4):
            a = math.pi / 2 * k + math.pi / 4
            pcyl(f'rotor_{S}{F}_bolt{k}', 0.0016, 0.0012, (0.0085 * math.cos(a), 0.0085 * math.sin(a), 0.0006), STEEL, verts=12, parent=e)
        for k in range(2):
            b = blade1550(f'rotor_{S}{F}_b{k}', 0.215, CARBON_T, e)
            b.rotation_euler = (0, 0, math.pi * k)
            b.location = (0, 0, 0.0035)
        pcyl(f'rotor_{S}{F}_hub', 0.011, 0.007, (0, 0, 0.0035), CARBON, bevel=0.0012, parent=e)
        # 프롭 클램프 — 원판과 볼트 두 개 (실기 사진)
        pcyl(f'rotor_{S}{F}_clamp', 0.0105, 0.0025, (0, 0, 0.0083), ANOD, bevel=0.0006, parent=e)
        for k in (-1, 1):
            pcyl(f'rotor_{S}{F}_cbolt{k}', 0.0022, 0.002, (k * 0.0055, 0, 0.0105), BLACK, verts=16, bevel=0.0004, parent=e)

for sgn in (-1, 1):
    x = sgn * 0.419                       # 평면도: 동체 중심에서 0.419 m
    if DETAIL:
        vtol_arm_detail(sgn)
        continue
    le, c, z, tw = wing_sec(x)
    zb = z + min(v for u, v in AF) * c    # 날개 아랫면
    az = zb - 0.013
    cyl(f'arm_{"L" if sgn > 0 else "R"}', 0.011, ARM_Y1 - ARM_Y0, (x, (ARM_Y0 + ARM_Y1) / 2, az), CARBON,
        rot=(math.pi / 2, 0, 0), verts=24)
    # 날개 고정 클램프
    for yy in (le + 0.035, le + c - 0.045):
        box(f'clamp_{sgn}_{yy:.2f}', (0.032, 0.026, 0.030), (x, yy, az + 0.004), BLACK, bevel=0.003)
    for name_k, yy in (('F', FRONT_Y), ('B', BACK_Y)):
        s = ('L' if sgn > 0 else 'R') + name_k
        d = -1 if name_k == 'F' else 1
        # 접이 관절 — 검정 슬리브
        cyl(f'fold_{s}', 0.015, 0.05, (x, yy - d * 0.085, az), BLACK, rot=(math.pi / 2, 0, 0), verts=24)
        cyl(f'fold_knob_{s}', 0.009, 0.036, (x, yy - d * 0.085, az), BLACK, rot=(0, math.pi / 2, 0), verts=16)
        # 모터 받침 — ESC 가 든 납작한 검정 상자(모서리 둥근), 팔 쪽 클램프 링 (실기 사진 2026-11-19)
        box(f'mount_{s}', (0.054, 0.073, 0.021), (x, yy, az), BLACK, bevel=0.005)
        cyl(f'mount_collar_{s}', 0.0135, 0.022, (x, yy - d * 0.047, az), BLACK, rot=(math.pi / 2, 0, 0), verts=24)
        # 모터 (M4112) — 검정 벨, 아래 통풍 링, 위 프롭 클램프
        mz = az + 0.0105
        cyl(f'motor_base_{s}', 0.0235, 0.007, (x, yy, mz + 0.0035), RUBBER)
        cyl(f'motor_{s}', 0.025, 0.021, (x, yy, mz + 0.0175), ANOD)
        cyl(f'motor_cap_{s}', 0.009, 0.003, (x, yy, mz + 0.0295), BLACK, verts=20)
        # 프롭 (카본 2엽, 지름 ~0.43)
        p = propeller(f'rotor_{s}', 0.215, 0.038, 0.020, CARBON, BLACK, (x, yy, mz + 0.034))
        p.rotation_euler = (0, 0, {'LF': 0.4, 'RF': 1.9, 'LB': 2.7, 'RB': 0.9}[s])

# GPS — 날개 앞 동체 윗면의 검정 모듈 · 흰 안테나 받침
gy = -0.285
gps = box('gps', (0.042, 0.036, 0.012), (0, gy, surf_z(gy) + 0.004), BLACK, bevel=0.003)
box('gps_bracket', (0.05, 0.008, 0.01), (0, gy + 0.03, surf_z(gy + 0.03) + 0.003), BLACK, bevel=0.002)
cyl('top_stub', 0.004, 0.016, (0, gy + 0.075, surf_z(gy + 0.075) + 0.008), FOAM, verts=12)
box('top_stub_t', (0.018, 0.004, 0.004), (0, gy + 0.075, surf_z(gy + 0.075) + 0.016), FOAM)

# ── 탑재칸 · 해치 · 내부 부품 ─────────────────────────────────────────
# 칸 구획은 제조사 캐빈 구성(airframes/striver-mini-vtol/README.md 「구조/캐빈별 사양」)
# 순서를 따르고, 부품은 components/*/README.md 의 치수다. 화면이 칸을 누르면
# 해치를 들고 동체를 반투명하게 해 이것들이 보인다.
def fus_arc(y, a0, a1, scale, n=20):
    _, w, zt, zb = fus_at(y)
    zc, h = (zt + zb) / 2, (zt - zb) / 2
    e = 2.4
    out = []
    for k in range(n + 1):
        a = a0 + (a1 - a0) * k / n
        c, s_ = math.cos(a), math.sin(a)
        out.append(Vector((w * scale * math.copysign(abs(c) ** (2 / e), c), y,
                           zc + h * scale * math.copysign(abs(s_) ** (2 / e), s_))))
    return out

def hatch(name, y0, y1, n=10):
    rings = []
    for k in range(n + 1):
        y = y0 + (y1 - y0) * k / n
        outer = fus_arc(y, math.radians(22), math.radians(158), 1.014)
        inner = fus_arc(y, math.radians(22), math.radians(158), 1.002)
        rings.append(outer + inner[::-1])
    o = loft(name, rings, FOAM, parent=root)
    return o

hatch('hatch_F', -0.44, -0.255)
hatch('hatch_R', 0.055, 0.19)

# 배 탑재칸 — 날개 밑 배(패드 뒤)에 SDR 이 들어가는 움푹한 칸과 덮개 (실기 사진 2026-11-21).
# 덮개 겉에 ELRS 수신 안테나 두 개(T자 다이폴, 서로 직각)가 붙어 있다. 덮개는 아래로 열린다.
BY0, BY1 = 0.075, 0.195
def belly_arc(y, a0, a1, scale, n=16):
    """fus_ring 과 같은 단면(배를 납작하게)의 아랫부분 호."""
    _, w, zt, zb = fus_at(y)
    zc, h = (zt + zb) / 2, (zt - zb) / 2
    e = 2.4
    out = []
    for k in range(n + 1):
        a = a0 + (a1 - a0) * k / n
        c, s_ = math.cos(a), math.sin(a)
        z = zc + h * scale * math.copysign(abs(s_) ** (2 / e), s_)
        if z < zc:
            z = zc + (z - zc) * 0.92
        out.append(Vector((w * scale * math.copysign(abs(c) ** (2 / e), c), y, z)))
    return out
rings = []
for k in range(11):
    y = BY0 + (BY1 - BY0) * k / 10
    outer = belly_arc(y, math.radians(212), math.radians(328), 1.014)
    inner = belly_arc(y, math.radians(212), math.radians(328), 1.002)
    rings.append(outer + inner[::-1])
hatch_B = loft('hatch_B', rings, FOAM, parent=root)

def belly_z(y, x=0.0):
    _, w, zt, zb = fus_at(y)
    zc, h = (zt + zb) / 2, (zt - zb) / 2
    return zc - 0.92 * h * max(0.0, 1 - (abs(x) / w) ** 2.4) ** (1 / 2.4) - 0.0012
ELRS_M = mat('elrs_ant', srgb('#141416'), 0.6)
for k, (cx, cy, yaw) in enumerate(((0.012, 0.165, 0.0), (-0.012, 0.118, math.pi / 2))):
    z = belly_z(cy, cx) * 1.014 - 0.003
    o = cyl(f'hatch_B_ant{k}', 0.0016, 0.05, (cx, cy, z), ELRS_M, parent=hatch_B, rot=(0, math.pi / 2, yaw), verts=10)
    o = cyl(f'hatch_B_ant{k}_hub', 0.0045, 0.006, (cx, cy, z + 0.002), ELRS_M, parent=hatch_B, verts=16)
    for sgn in (-1, 1):
        dx, dy = (0.026 * math.cos(yaw) * sgn, 0.026 * math.sin(yaw) * sgn)
        cyl(f'hatch_B_ant{k}_tip{sgn}', 0.0028, 0.008, (cx + dx, cy + dy, z), ELRS_M, parent=hatch_B, rot=(0, math.pi / 2, yaw), verts=10)

# ── 장비 정밀 모형 도구 — 구멍 뚫린 판·회전체·상자 묶음 (Pi 케이스·bladeRF·OmniLOG, 2026-11-21) ──
mm = 0.001
def rrect(cx, cy, lx, ly, r=None, n=3):
    """둥근 모서리 사각 고리(반시계). r 을 안 주면 양 끝이 반원인 긴 구멍(또는 원)."""
    if r is None:
        r = min(lx, ly) / 2
    r = min(r, lx / 2, ly / 2)
    if r <= 0:
        return [(cx - lx / 2, cy - ly / 2), (cx + lx / 2, cy - ly / 2), (cx + lx / 2, cy + ly / 2), (cx - lx / 2, cy + ly / 2)]
    pts = []
    for sx, sy, a0 in ((1, -1, -90), (1, 1, 0), (-1, 1, 90), (-1, -1, 180)):
        ox, oy = cx + sx * (lx / 2 - r), cy + sy * (ly / 2 - r)
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            p = (ox + r * math.cos(a), oy + r * math.sin(a))
            if not pts or abs(p[0] - pts[-1][0]) + abs(p[1] - pts[-1][1]) > 1e-6:
                pts.append(p)
    if abs(pts[0][0] - pts[-1][0]) + abs(pts[0][1] - pts[-1][1]) < 1e-6:
        pts.pop()
    return pts

def stroke(pts, w):
    """꺾은선을 폭 w 의 띠 고리로."""
    P = [Vector(p) for p in pts]
    L, R = [], []
    for i, p in enumerate(P):
        d0 = (p - P[i - 1]).normalized() if i > 0 else (P[1] - p).normalized()
        d1 = (P[i + 1] - p).normalized() if i < len(P) - 1 else d0
        n0, n1 = Vector((-d0.y, d0.x)), Vector((-d1.y, d1.x))
        nm = (n0 + n1).normalized()
        k = (w / 2) / max(0.3, nm.dot(n0))
        L.append(p + nm * k); R.append(p - nm * k)
    return [tuple(v) for v in L] + [tuple(v) for v in reversed(R)]

def inset(poly, d):
    """볼록 다각형(반시계)을 d 만큼 안으로."""
    out = []
    n = len(poly)
    for i in range(n):
        p0, p1, p2 = Vector(poly[i - 1]), Vector(poly[i]), Vector(poly[(i + 1) % n])
        e0, e1 = (p1 - p0).normalized(), (p2 - p1).normalized()
        n0, n1 = Vector((-e0.y, e0.x)), Vector((-e1.y, e1.x))
        out.append(tuple(p1 + (n0 + n1) * (d / (1 + n0.dot(n1)))))
    return out

def basis(o, ex, ey):
    """원점 o, 축 ex·ey (ez = ex × ey) 인 자리 행렬."""
    ex, ey = Vector(ex).normalized(), Vector(ey).normalized()
    ez = ex.cross(ey)
    M = Matrix.Identity(4)
    for i, c in enumerate((ex, ey, ez)):
        for j in range(3):
            M[j][i] = c[j]
    for j in range(3):
        M[j][3] = o[j]
    return M

def mscale(o):
    """mm 로 만든 것을 원점 o(미터)에 놓는 행렬."""
    return Matrix.Translation(Vector(o)) @ Matrix.Scale(mm, 4)

def plate(name, outline, holes, t, m, M=None, z=0.0):
    """구멍이 실제로 뚫린 판 — outline·holes 는 2D 고리, 두께 t 는 +Z 로. M 으로 옮긴다."""
    bm = bmesh.new()
    for lp in [outline] + list(holes):
        vs = [bm.verts.new((x, y, z)) for x, y in lp]
        for i in range(len(vs)):
            bm.edges.new((vs[i], vs[(i + 1) % len(vs)]))
    bmesh.ops.triangle_fill(bm, use_beauty=True, use_dissolve=False, edges=bm.edges[:])
    r = bmesh.ops.extrude_face_region(bm, geom=bm.faces[:])
    bmesh.ops.translate(bm, vec=(0, 0, t), verts=[e for e in r['geom'] if isinstance(e, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if M is not None:
        me.transform(M)
    return autosmooth(obj(name, me, m, root, smooth=False))

def lathe(name, prof, m, loc=(0, 0, 0), axis='Z', verts=16, M=None, knurl=0.0):
    """회전체 — prof: [(축 방향 거리, 반지름), ...]. knurl 이면 한 칸 걸러 반지름을 줄인다(톱니)."""
    rings = [[Vector((r * (1 - knurl * (k % 2)) * math.cos(2 * math.pi * k / verts),
                      r * (1 - knurl * (k % 2)) * math.sin(2 * math.pi * k / verts), d)) for k in range(verts)] for d, r in prof]
    o = loft(name, rings, m, parent=root)
    R = {'Z': Matrix.Identity(4), 'Y': Matrix.Rotation(-math.pi / 2, 4, 'X'), 'X': Matrix.Rotation(math.pi / 2, 4, 'Y')}[axis]
    o.data.transform(Matrix.Translation(Vector(loc)) @ R)
    if M is not None:
        o.data.transform(M)
    return autosmooth(o)

def thread(d0, d1, r, depth=0.32, pitch=0.6):
    """나사산 단면 — d0 에서 d1 까지 지그재그."""
    n = max(2, int(abs(d1 - d0) / pitch))
    return [(d0 + (d1 - d0) * i / n, r - depth * (i % 2)) for i in range(n + 1)]

def boxes(name, items, m, M=None):
    """작은 상자 여럿을 한 메시로 — items: [(크기, 자리), ...]."""
    bm = bmesh.new()
    for size, loc in items:
        r = bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=Vector(size), verts=r['verts'])
        bmesh.ops.translate(bm, vec=Vector(loc), verts=r['verts'])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if M is not None:
        me.transform(M)
    return obj(name, me, m, root, smooth=False)

def dots(name, pts, s, z, m, M=None, down=False):
    """납작한 네모 점 여럿(면 하나씩) — 비아·패드. down 이면 아래를 본다."""
    bm = bmesh.new()
    for x, y in pts:
        vs = [bm.verts.new((x + dx * s / 2, y + dy * s / 2, z)) for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        bm.faces.new(vs[::-1] if down else vs)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if M is not None:
        me.transform(M)
    return obj(name, me, m, root, smooth=False)

def mbox(name, size, loc, m, bevel=0.0, O=(0, 0, 0), rot=(0, 0, 0)):
    """pbox 의 mm 판 — 원점 O(미터) 기준."""
    return pbox(name, tuple(s * mm for s in size), tuple(O[i] + loc[i] * mm for i in range(3)), m, bevel=bevel * mm, rot=rot)

def ribbon(name, pts, wdir, w, th, m, seg=5):
    """납작한 띠 케이블 — 폭 방향 wdir 고정."""
    P = [Vector(p) for p in pts]
    path = []
    for i in range(len(P) - 1):
        p0, p1, p2, p3 = P[max(0, i - 1)], P[i], P[i + 1], P[min(len(P) - 1, i + 2)]
        for k in range(seg):
            t = k / seg; t2 = t * t; t3 = t2 * t
            path.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    path.append(P[-1])
    W = Vector(wdir).normalized() * (w / 2)
    rings = []
    for i, p in enumerate(path):
        td = (path[min(len(path) - 1, i + 1)] - path[max(0, i - 1)]).normalized()
        nv = td.cross(W).normalized() * (th / 2)
        rings.append([p - W - nv, p + W - nv, p + W + nv, p - W + nv])
    return autosmooth(loft(name, rings, m, parent=root), 60)

def mark():
    return {o.name for o in scn.objects}

def since(s):
    return [o for o in scn.objects if o.name not in s]

def join(name, objs):
    """여러 객체를 하나로 (재질은 칸으로 남는다) — glTF 노드 수를 줄인다."""
    objs = [o for o in objs if o.type == 'MESH']
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    o = objs[0]
    o.select_set(False)
    o.name = name
    o.data.name = name
    return o

# 오른쪽(-X) 옆면 — Aaronia OmniLOG 70600 (173 × 62 × 9 mm, 680 MHz–6 GHz). 날개 뒤 꼬리 결합 링 바로 앞에서 끝나고,
# SMA 단자는 기수 쪽, 화살촉 끝은 꼬리 쪽 (실기 사진 2026-11-21 — 바깥에서 글씨가 바로 읽힌다).
# 검정 몸체(모따기) · 파란 홈 줄무늬와 화살촉 쪽 꺾쇠 · 흰 글씨 · 검정 관절 → 파란 톱니 너트 → 금색 SMA → 동체로 들어가는 선
def omnilog(L=0.173, W=0.062, T=0.009):
    ya = 0.190                 # 꼬리 쪽 끝 — 꼬리 결합 링(y 0.215) 바로 앞 (사용자 지정 2026-11-21)
    yf = ya - L                # 기수 쪽 끝
    zc = 0.014                 # 옆면 위쪽 절반
    xa, xf = -side_pt(ya, zc).x, -side_pt(yf, zc).x     # 오른쪽 면은 -X
    tn = (xa - xf) / (ya - yf)                           # 기수가 좁아 비스듬히 붙는다
    # 동체가 볼록해 가운데가 뚫고 나오지 않게 — 안쪽 면을 가장 많이 나온 곳에 맞춘다
    push = min(-side_pt(y, zc + dz).x - (xf + (y - yf) * tn)
               for y in [yf + L * i / 12 for i in range(13)] for dz in (-W / 2, 0, W / 2))
    xline = lambda y: xf + (y - yf) * tn + push - 0.0005
    yaw = math.atan(tn)
    cy = (ya + yf) / 2
    # 안테나 자리 — 원점은 안쪽 면 가운데, +X 기수 쪽, +Y 위, +Z 바깥 (mm)
    U = Vector((math.sin(yaw), math.cos(yaw), 0))
    M = basis((xline(cy), cy, zc), -U, (0, 0, 1)) @ Matrix.Scale(mm, 4)
    hl, hw, t = L / mm / 2, W / mm / 2, T / mm
    BLUE = mat('omni_blue', srgb('#2b3a9a'), 0.5)
    BODY = mat('omni_body', srgb('#141517'), 0.55)
    P = [(hl, -hw + 6), (hl, hw - 6), (hl - 6, hw), (-hl + 22, hw), (-hl, hw - 12), (-hl, -hw + 12), (-hl + 22, -hw), (hl - 6, -hw)]
    ring = lambda poly, z: [M @ Vector((x, y, z)) for x, y in poly]
    g = mark()
    loft('sdr_ant_back', [ring(inset(P, 0.3), 0.0), ring(inset(P, 0.3), 1.0)], BLUE, parent=root, smooth=False)   # 뒤판 (파란 테두리)
    autosmooth(loft('sdr_ant_body', [ring(P, 1.0), ring(P, t - 1.6), ring(inset(P, 1.4), t - 0.5)], BODY, parent=root))
    slots = []
    for sg in (-1, 1):
        for x0, x1, y in ((-74, 69, 22), (-66, 37, 17), (-52, 43, 12)):
            slots.append(rrect((x0 + x1) / 2, sg * y, x1 - x0, 1.5))
    for k in range(3):                                   # 화살촉 쪽 꺾쇠 세 겹
        xk, hk = -81 + 5.5 * k, 9 - 2.0 * k
        slots.append(stroke([(xk + 5, hk + 5), (xk, hk), (xk, -hk), (xk + 5, -hk - 5)], 1.5))
    plate('sdr_ant_face', inset(P, 1.4), slots, 0.5, BODY, M, z=t - 0.5)
    plate('sdr_ant_groove', inset(P, 3.0), [], 0.08, BLUE, M, z=t - 0.5)        # 홈 바닥 — 구멍으로만 보인다
    boxes('sdr_ant_hinge', [((9, 10, 7), (hl + 3.5, 0, t / 2))], BODY, M)
    lathe('sdr_ant_barrel', [(hl + 6, 3.4), (hl + 6.6, 4.0), (hl + 27, 4.0), (hl + 27.6, 3.5)], BODY, (0, 0, t / 2), 'X', 20, M)
    join('sdr_ant', since(g))
    g = mark()
    lettering('sdr_ant_t1', 'OmniLOG 70600', 0.098, lambda tx, ty, half: M @ Vector((-7 + tx / mm, ty / mm, t + 0.05)), m=WHITE)
    lettering('sdr_ant_t2', 'AARONIA AG', 0.022, lambda tx, ty, half: M @ Vector((53 - ty / mm, -6 + tx / mm, t + 0.05)), m=WHITE)
    dots('sdr_ant_logo', [(56.5 + 3.6 * math.cos(a * math.pi / 5), 12 + 3.6 * math.sin(a * math.pi / 5)) for a in range(10)], 0.9, t + 0.05, BLUE, M)
    join('sdr_ant_print', since(g))
    # SMA (기수 쪽 끝) — 파란 톱니 너트 · 금색 육각 · 압착관 · 검정 선
    g = mark()
    lathe('sdr_ant_nut', [(hl + 27.6, 4.5), (hl + 28.3, 5.2), (hl + 34.3, 5.2), (hl + 35, 4.5)], mat('omni_nut', srgb('#2f5bd6'), 0.4),
          (0, 0, t / 2), 'X', 28, M, knurl=0.09)
    lathe('sdr_ant_hex', [(hl + 35, 4.5), (hl + 42.5, 4.5)], GOLD, (0, 0, t / 2), 'X', 6, M)
    lathe('sdr_ant_ferrule', [(hl + 42.5, 2.9), (hl + 49, 2.9), (hl + 49.6, 2.2)], GOLD, (0, 0, t / 2), 'X', 14, M)
    a, b = M @ Vector((hl + 49.5, 0, t / 2)), M @ Vector((hl + 60, 0, t / 2))
    y3 = (M @ Vector((hl + 72, 0, 0))).y
    s = Vector((-side_pt(y3, zc).x, y3, zc))             # 동체 겉면으로 들어가는 자리
    inside = s + Vector((0.006, -0.004, 0))
    wire('sdr_ant_cable', [tuple(a), tuple(b), tuple(s + Vector((-0.0015, 0.004, 0))), tuple(inside)], 0.0014, BODY)
    join('sdr_ant_sma', since(g))
    return inside
OMNI_SMA = omnilog()

BAYS = {'head': (-0.525, -0.40), 'battery': (-0.40, -0.155), 'power': (-0.155, -0.05),
        'payload': (-0.05, 0.11), 'fc': (0.11, 0.20)}
# 칸 영역은 동체 곡면을 그대로 따른다 — 그 구간의 동체 단면을 조금 키워 잇는다.
# 화면은 양 끝 단면의 테두리만 선으로 긋고 안을 옅게 칠한다.
for k, (y0, y1) in BAYS.items():
    ys = [y0 + (y1 - y0) * i / 8 for i in range(9)]
    loft(f'bay_{k}', [fus_ring(*fus_at(y), scale=1.03) for y in ys], BAYVOL, parent=root)
box('bay_sdr', (0.10, BY1 - BY0, 0.035), (0, (BY0 + BY1) / 2, -0.05), BAYVOL)
# GPS — 모듈 모양(둥근 판)에 맞춘다
cyl('bay_gps', 0.034, 0.03, (0, gy, surf_z(gy) + 0.006), BAYVOL, verts=32)

if DETAIL:   # 안쪽 부품은 부품 탭 모델에만 — 평소 화면은 겉모습만
    WR = mat('wire_red', srgb('#b3261e'), 0.45)
    WK = mat('wire_black', srgb('#151517'), 0.5)
    WG = mat('wire_grey', srgb('#8c9096'), 0.5)
    COPPER = mat('copper', srgb('#c27a4a'), 0.3, 1.0)
    # 기수 — 크루즈 ESC (MFE ESC 6100, 74×37×16) · 알루미늄 방열판 · 모터선 3가닥
    # 실기: 좌측 옆구리 창에 방열판이 닿게 세워 놓았다 (사진 2026-11-19)
    pbox('in_head_esc', (0.016, 0.074, 0.037), (0.074, -0.336, -0.022), BLACK, bevel=0.002)
    for k, zz in enumerate((-0.03, -0.022, -0.014)):
        wire(f'in_head_mw{k}', [(0.066, -0.373, zz), (0.04, -0.42, zz * 0.6), (0.012, -0.49, -0.006), (0.004 * (k - 1), -0.518, -0.002)], 0.0019, WK)
    # 배터리 — Fullymax 6S 16000mAh (196.5×89×59), 인쇄, XT90, 밸런스 리드
    pbox('in_battery', (0.089, 0.1965, 0.059), (0, -0.285, -0.012), BATT, bevel=0.005)
    pbox('in_battery_label', (0.0905, 0.03, 0.0605), (0, -0.25, -0.012), LABEL, bevel=0.005)
    lettering('in_battery_print', 'FULLYMAX', 0.095, lambda tx, ty, half: Vector((-0.012 - ty, -0.318 + tx, 0.0176)), m=WHITE)
    lettering('in_battery_spec', '6S 16000mAh 25C', 0.075, lambda tx, ty, half: Vector((0.016 - ty, -0.325 + tx, 0.0176)), m=WHITE)
    pbox('in_battery_xt90', (0.021, 0.02, 0.011), (0.015, -0.392, -0.004), XT, bevel=0.0015)
    wire('in_battery_lr', [(0.019, -0.383, -0.004), (0.02, -0.387, -0.004)], 0.004, WR)
    wire('in_battery_bal', [(-0.025, -0.383, 0.010), (-0.03, -0.392, 0.016), (-0.032, -0.402, 0.012)], 0.0022, WG)
    pbox('in_battery_balplug', (0.016, 0.006, 0.006), (-0.032, -0.405, 0.011), WHITE, bevel=0.0006)
    # 배터리 → 배전판 굵은 선 (XT90 짝 커넥터에서 배 밑으로 돌아간다)
    pbox('in_power_xt90m', (0.021, 0.016, 0.011), (0.015, -0.409, -0.004), XT, bevel=0.0015)
    for nm, dx, m_ in (('r', 0.0, WR), ('k', 0.008, WK)):
        wire(f'in_power_bat{nm}', [(0.011 + dx, -0.416, -0.004), (0.03 + dx, -0.42, -0.03), (0.05 + dx, -0.38, -0.056),
                                   (0.054 + dx, -0.22, -0.06), (0.03 + dx, -0.142, -0.047)], 0.0034, m_)
    # 배전 — PDB 300A (구리 패드) · XT60 다섯 · PM08-CAN · UBEC
    pbox('in_power_pdb', (0.06, 0.075, 0.004), (0, -0.10, -0.05), PCB, bevel=0.0008)
    for k in range(4):
        pbox(f'in_power_pad{k}', (0.012, 0.016, 0.0008), (-0.021 + k * 0.014, -0.08, -0.0476), COPPER)
    for k in range(5):
        pbox(f'in_power_xt{k}', (0.011, 0.009, 0.008), (-0.024 + k * 0.012, -0.132, -0.044), XT, bevel=0.001)
    pbox('in_power_pm08', (0.036, 0.045, 0.016), (0.02, -0.095, -0.036), PMBLUE, bevel=0.002)
    lettering('in_power_pm08_print', 'PM08', 0.02, lambda tx, ty, half: Vector((0.02 + tx, -0.095 + ty, -0.0278)), m=WHITE)
    pbox('in_power_ubec', (0.033, 0.055, 0.013), (-0.022, -0.095, -0.037), BLACK, bevel=0.002)
    pbox('in_power_ubec_label', (0.0332, 0.024, 0.0132), (-0.022, -0.1, -0.037), LABEL, bevel=0.002)
    # 배전판 → 크루즈 ESC
    for nm, dx, m_ in (('r', 0.0, WR), ('k', -0.008, WK)):
        wire(f'in_power_esc{nm}', [(-0.012 + dx, -0.137, -0.046), (0.02 + dx, -0.2, -0.058), (0.05 + dx, -0.27, -0.05),
                                   (0.068 + dx * 0.3, -0.297, -0.03)], 0.0028, m_)
    FY = 0.15
    DARK = mat('cavity_dark', srgb('#070708'), 0.85)
    CHIP = mat('chip_black', srgb('#111214'), 0.42)
    TAN = mat('fpc_tan', srgb('#b08a5e'), 0.5)
    MLCC = mat('smd_tan', srgb('#a88a63'), 0.5)
    BRASS = mat('brass', srgb('#b99647'), 0.35, 0.9)
    # ── 쌓임 (2026-11-21 사용자 확인): Pi 칸 바닥(폼) → 한 단 높은 FC 받침판 → 그 밑에 bladeRF 가 벨크로로 매달리고 → 배 덮개.
    # FC 받침판 밑면 PBZ 는 bladeRF 케이스(24 mm)가 배 덮개 안쪽 면에 안 닿는 높이로 잡았다 (뒤쪽 모서리가 가장 빠듯하다).
    FLOOR_Z = -0.023
    PBZ = -0.004                                  # FC 받침판 밑면
    FZ = (PBZ + 0.003) - (-0.023)                 # FC 묶음을 옛 자리(받침 윗면 −0.023)에서 올리는 높이
    SY0 = 0.0785                                  # bladeRF 케이스 기수 쪽 끝
    SZ0 = PBZ - 0.0015 - 0.024                    # 케이스 밑면 (받침판 − 벨크로 1.5 − 케이스 24)
    # Raspberry Pi 5 + Geekworm X1202 UPS(18650 × 4) 철제 케이스 X1202-C1 — 100 × 90.8 × 62.8 mm.
    # USB·랜 면이 기수 쪽, LTE 동글이 거기 직결. 뚜껑(윗면+앞·뒤 면을 한 장으로 접은 판)은 타공, 안에 구리 방열판 (실기 사진 2026-11-21).
    # 아래 치수는 mm — 원점은 케이스 앞(기수)면·밑면·가운데, +Y 꼬리 쪽.
    PCX, PCY, PCH = 0.0908, 0.100, 0.0628
    py0 = -0.045                                  # 기수 쪽 면
    cbot = FLOOR_Z + 0.002
    ctop = cbot + PCH
    OP = (0, py0, cbot)
    MP = mscale(OP)
    WP = lambda x, y, z: (x * mm, py0 + y * mm, cbot + z * mm)
    CASE = mat('pi_case', srgb('#1b1c1f'), 0.62, 0.55)
    T_, HX, HZ, RB = 1.2, 45.4, 62.8, 3.0          # 철판 두께 · 반폭 · 높이 · 접힌 모서리 반지름
    bt, xb = 28.0, -10.0                          # Pi 기판 윗면 높이 · 기판 중심 x (HDMI 쪽 벽으로 치우쳐 있다)
    plate('in_payload_floor', rrect(0, 49, 110, 108, 1.0), [rrect(-27.5, 101.5, 19, 2.2)], 4, FOAM, MP, z=-4)
    # 케이스 몸통 — 바닥 + 양 옆
    g = mark()
    cross = lambda cx, cy: [(cx - 1, cy - 6), (cx + 1, cy - 6), (cx + 1, cy - 1), (cx + 5, cy - 1), (cx + 5, cy + 1), (cx + 1, cy + 1),
                            (cx + 1, cy + 6), (cx - 1, cy + 6), (cx - 1, cy + 1), (cx - 5, cy + 1), (cx - 5, cy - 1), (cx - 1, cy - 1)]
    plate('pi_bottom', rrect(0, 50, 2 * (HX - T_), 100 - 2 * T_, 0), [rrect(x, 54, 3, 46) for x in (-16, -8, 0, 8, 16)] + [cross(0, 14), cross(0, 90)],
          T_, CASE, MP)
    row = lambda z, spans, h=2.6: [rrect((a + b) / 2, z, b - a, h) for a, b in spans]
    hole = lambda x, z, r=1.3: rrect(x, z, 2 * r, 2 * r)
    side_out = lambda notch: ([(T_, 0), (100 - T_, 0), (100 - T_, HZ - T_)] + notch + [(T_, HZ - T_)])
    # +X (GPIO 쪽) — 위쪽 긴 구멍 두 줄, 작은 구멍 둘
    plate('pi_side_p', side_out([]),
          row(50, ((16, 32), (35.5, 50), (53.5, 66), (69.5, 79.5), (83, 89.5))) + [hole(93.5, 50)] +
          [hole(20.5, 44.5)] + row(44.5, ((24.5, 32), (35.5, 46), (49.5, 62), (65.5, 80), (83.5, 93))) + [hole(77, 17, 0.8), hole(82, 17, 0.8)],
          T_, CASE, MP @ basis((HX - T_, 0, 0), (0, 1, 0), (0, 0, 1)))
    # −X (HDMI 쪽) — Pi USB-C · micro-HDMI 둘 · UPS USB-C, 위쪽 구멍 몇 개
    plate('pi_side_n', side_out([]),
          [rrect(76.8, bt + 1.6, 9.8, 4.0), rrect(62.2, bt + 1.5, 7.6, 4.0, 0.9), rrect(48.8, bt + 1.5, 7.6, 4.0, 0.9), rrect(38, 24.1, 9.8, 4.0),
           hole(82.6, 51.8), rrect(76, 51.8, 6, 2.6), rrect(76, 46, 14, 2.6)],
          T_, CASE, MP @ basis((-HX, 0, 0), (0, 1, 0), (0, 0, 1)))
    lathe('pi_plug', [(HX, 4.0), (HX + 1.6, 4.0), (HX + 2.0, 3.4)], RUBBER, (0, 93, 5.5), 'X', 16, MP)
    join('in_payload_pi', since(g))
    # 뚜껑 — 윗면(타공 12줄 + 꼬리 쪽 긴 틈) + 앞면(랜·USB 자리) + 뒷면(LED 창·버튼) + 둥글게 접힌 모서리
    g = mark()
    top_h = [rrect(0, 87, 74, 2.4)]
    for i in range(12):
        x = -30.3 + 5.84 * i
        seq = [('s', 15), ('s', 9), ('s', 9), ('s', 12), ('s', 9), ('h', 3)]
        y = 76.0
        for kind, ln in (seq if i % 2 == 0 else seq[::-1]):
            top_h.append(rrect(x, y - ln / 2, 3.0, ln))
            y -= ln + 2.2
    plate('pi_top', rrect(0, 50, 2 * HX, 100 - 2 * RB, 0), top_h, T_, CASE, MP, z=HZ - T_)
    ETH_X, U3_X, U2_X = xb - 17.75, xb + 1.0, xb + 19.0
    face = [(-HX, 0), (HX, 0), (HX, HZ - RB), (-HX, HZ - RB)]
    plate('pi_front', face,
          [rrect(ETH_X, bt + 6.75, 16.9, 14.3, 0.4), rrect(U3_X, bt + 7.8, 14.0, 16.5, 0.4), rrect(U2_X, bt + 7.8, 14.0, 16.5, 0.4), rrect(-6, 50.5, 66, 2.4)] +
          [hole(-24.1, 16.5)] + row(16.5, ((-20.7, -14.5), (-11.6, -3.3), (-0.4, 8.3), (12.8, 26))) +
          row(12.7, ((-24.8, -12.4), (-9.5, 0.4), (3.3, 11.2), (14, 19))) + [hole(23.6, 12.7)],
          T_, CASE, MP @ basis((0, T_, 0), (1, 0, 0), (0, 0, 1)))
    plate('pi_back', face,
          [hole(30.7, 45.1)] + row(45.1, ((19, 26), (5.4, 15.4), (-10.4, 1.8), (-29.6, -14.3))) +
          row(39.7, ((16.4, 31.4), (3.2, 13.2), (-11.4, -2.5), (-23.2, -15.7))) + [hole(-27.1, 39.7)] +
          [hole(29.3 - 5.53 * k, 31, 1.4) for k in range(11)] + [rrect(-2.85, 23.6, 14.3, 2.2)] +
          [hole(x, 20.2, 0.9) for x in (2.5, -1.8, -6.1, -10.7)] + [hole(13.4, 17, 2.6), hole(-20, 26, 1.0), hole(-22.5, 20.2, 0.9)],
          T_, CASE, MP @ basis((0, 100, 0), (1, 0, 0), (0, 0, 1)))
    for nm, yc, a0 in (('f', RB, 90), ('b', 100 - RB, 0)):
        arc = lambda r: [(yc + r * math.cos(math.radians(a0 + 90 * k / 5)), HZ - RB + r * math.sin(math.radians(a0 + 90 * k / 5))) for k in range(6)]
        sec = arc(RB) + arc(RB - T_)[::-1]
        autosmooth(loft(f'pi_bend_{nm}', [[MP @ Vector((x, y, z)) for y, z in sec] for x in (-HX, HX)], CASE, parent=root))
    join('in_payload_pi_lid', since(g))
    # 뚜껑 나사 — 앞·뒤 면 네 귀퉁이 (검정 십자 접시머리)
    g = mark()
    SCREWK = mat('screw_black', srgb('#0d0d0f'), 0.4, 0.8)
    for yy, sg in ((0, -1), (100, 1)):
        for sx in (-39, 39):
            for sz in (5.5, 55.5):
                lathe('pi_scr', [(yy, 2.7), (yy + sg * 0.9, 2.4), (yy + sg * 1.2, 1.5)], SCREWK, (sx, 0, sz), 'Y', 14, MP)
                boxes('pi_scr_x', [((2.6, 0.3, 0.5), (sx, yy + sg * 1.15, sz)), ((0.5, 0.3, 2.6), (sx, yy + sg * 1.15, sz))], DARK, MP)
    join('in_payload_pi_lid_screws', since(g))

    # 안 — 18650 × 4 (바닥) · X1202 UPS 기판 · Pi 5 기판(85 × 56) · 구리 방열판과 팬
    g = mark()
    CELL = mat('cell_blue', srgb('#1f9fc4'), 0.38)
    CELLW = mat('cell_white', srgb('#e9ecee'), 0.5)
    for k in range(4):
        xc = -27.9 + 18.6 * k
        lathe('pi_cell', [(-32.5, 7.8), (-32.0, 9.0), (-31.2, 9.2), (31.2, 9.2), (32.0, 9.0), (32.5, 7.8)], CELL, (xc, 50, 11), 'Y', 24, MP)
        lathe('pi_cell_band', [(-27, 9.26), (-21, 9.26)], CELLW, (xc, 50, 11), 'Y', 24, MP)
        lathe('pi_cell_cap', [(32.5, 4.0), (33.6, 4.0), (33.9, 3.3)], STEEL, (xc, 50, 11), 'Y', 12, MP)
        lettering('pi_cell_t', 'Li-ion 18650', 0.032,
                  lambda tx, ty, half, xc=xc: MP @ Vector((xc + 9.3 * math.sin(ty / mm / 9.3), 53 + tx / mm, 11 - 9.3 * math.cos(ty / mm / 9.3))), m=CELLW)
    boxes('pi_cell_holder', [((80, 2.4, 17), (0, 15.2, 9.8)), ((80, 2.4, 17), (0, 85.8, 9.8))], CHIP, MP)
    boxes('pi_cell_tab', [((8, 0.4, 10), (-27.9 + 18.6 * k, yy, 11)) for k in range(4) for yy in (17.2, 84.3)], STEEL, MP)
    join('in_payload_pi_cells', since(g))

    g = mark()
    UPSPCB = mat('pcb_black', srgb('#15171a'), 0.45)
    LED = mat('led_green', srgb('#3ddc5a'), 0.3)
    LED.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value = (*srgb('#3ddc5a'), 1)
    LED.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 1.5
    plate('pi_ups', rrect(0, 50, 86, 92, 2), [], 1.6, UPSPCB, MP, z=20.8)
    lathe_at = lambda nm, prof, m_, x, y, v=12: lathe(nm, prof, m_, (x, y, 0), 'Z', v, MP)
    for sx in (-40.6, 40.6):
        for yy in (9, 91):
            lathe_at('pi_post', [(T_, 1.6), (20.8, 1.6)], STEEL, sx, yy, 8)
            lathe_at('pi_post_s', [(22.4, 2.4), (23.5, 2.2)], STEEL, sx, yy, 10)
    HOLES = [(xb + sx, 3 + u) for sx in (-24.5, 24.5) for u in (3.5, 61.5)]
    for hx, hy in HOLES:
        lathe_at('pi_standoff', [(22.4, 2.6), (26.4, 2.6)], BRASS, hx, hy, 6)
        lathe_at('pi_standoff_s', [(bt, 2.5), (bt + 1.2, 2.3), (bt + 1.5, 1.4)], STEEL, hx, hy, 12)
    plate('pi_ups_usbc', rrect(0, 0, 8.9, 3.2), [rrect(0, 0, 8.2, 2.5)], 7.5, STEEL, MP @ basis((-45.2, 38, 24.1), (0, 1, 0), (0, 0, 1)))
    boxes('pi_ups_dark', [((6.5, 6.5, 0.7), (-41.6, 38, 24.1)), ((1.5, 8.4, 2.6), (-37.6, 38, 24.1)),
                          ((6, 5, 5), (13.4, 95, 18.3)), ((5, 12, 2.5), (xb + 24.5, 55.5, 23.65)),
                          ((9, 9, 3.6), (31, 28, 24.2)), ((5, 5, 1.2), (30, 45, 23.0)), ((4, 6, 1.4), (33, 58, 23.1))], CHIP, MP)
    lathe('pi_btn', [(97.5, 2.2), (100.4, 2.2), (100.7, 1.8)], CHIP, (13.4, 0, 17), 'Y', 14, MP)
    boxes('pi_ups_led', [((1.6, 4.4, 1.5), (x, 96.4, 23.5)) for x in (2.5, -1.0, -4.5, -8.0)], LED, MP)
    boxes('pi_ups_white', [((6, 8, 6), (33, 74, 25.4))], WHITE, MP)
    boxes('pi_pogo', [((0.8, 0.8, 4), (xb + 24.5 + dx, 55.5 + dy, 24.4)) for dx in (-1.27, 1.27) for dy in (-3.8, -1.27, 1.27, 3.8)], GOLD, MP)
    join('in_payload_pi_ups', since(g))

    g = mark()
    GREEN = mat('pcb_green', srgb('#23934f'), 0.45)
    BLUEP = mat('usb_blue', srgb('#2a4fc9'), 0.45)
    cir = lambda x, y, r, n=3: rrect(x, y, 2 * r, 2 * r, n=n)
    plate('pi_board', rrect(xb, 45.5, 56, 85, 3.0), [cir(hx, hy, 1.35) for hx, hy in HOLES], 1.6, GREEN, MP, z=bt - 1.6)
    for hx, hy in HOLES:
        plate('pi_ring', cir(hx, hy, 3.0), [cir(hx, hy, 1.36)], 0.04, GOLD, MP, z=bt)
    PBX = lambda u, v: (xb + v, 3 + u)             # 기판 좌표 (u: 앞끝에서 뒤로, v: +X) → 케이스 좌표
    st, dk, ch, gd, wh, tn_, al, occ = [], [], [], [], [], [], [], []
    def part(lst, sx, sy, sz, x, y, z0=0.0):
        lst.append(((sx, sy, sz), (x, y, bt + z0 + sz / 2)))
        occ.append((x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2))
    def usb_stack(xc, used):
        """2단 USB-A — 철 껍데기 안이 실제로 비어 있고 혀가 들어 있다. used: 플러그가 꽂힌 칸(혀를 뺀다)."""
        for size, loc in (((13.1, 17.5, 0.4), (xc, 9.25, 15.4)), ((13.1, 17.5, 0.4), (xc, 9.25, 0.2)), ((0.4, 17.5, 15.6), (xc - 6.35, 9.25, 7.8)),
                          ((0.4, 17.5, 15.6), (xc + 6.35, 9.25, 7.8)), ((13.1, 17.5, 2.2), (xc, 9.25, 7.8))):
            st.append((size, (loc[0], loc[1], bt + loc[2])))
        dk.append(((12.3, 9, 14.8), (xc, 13.5, bt + 7.8)))
        occ.append((xc - 6.6, 0, xc + 6.6, 18))
        return [((11, 7.5, 1.8), (xc, 5.2, bt + z)) for k, z in enumerate((5.2, 13.7)) if k not in used]
    boxes('pi_usb2_tongue', usb_stack(U2_X, (1,)), CHIP, MP)
    boxes('pi_usb3_tongue', usb_stack(U3_X, (0,)), BLUEP, MP)
    for size, loc in (((15.9, 21, 0.5), (ETH_X, 11.5, 13.25)), ((15.9, 21, 0.5), (ETH_X, 11.5, 0.25)), ((0.5, 21, 13.5), (ETH_X - 7.7, 11.5, 6.75)),
                      ((0.5, 21, 13.5), (ETH_X + 7.7, 11.5, 6.75))):
        st.append((size, (loc[0], loc[1], bt + loc[2])))
    dk.append(((14.9, 13, 12.5), (ETH_X, 15.5, bt + 6.75)))
    dk.append(((14.9, 8, 2.6), (ETH_X, 5.0, bt + 1.8)))
    occ.append((ETH_X - 8, 0, ETH_X + 8, 22))
    boxes('pi_eth_pins', [((0.5, 6, 0.35), (ETH_X - 3.5 + k, 6, bt + 11.6)) for k in range(8)], GOLD, MP)
    boxes('pi_eth_led_g', [((2.4, 0.5, 1.6), (ETH_X - 5.6, 0.95, bt + 1.8))], LED, MP)
    boxes('pi_eth_led_y', [((2.4, 0.5, 1.6), (ETH_X + 5.6, 0.95, bt + 1.8))], mat('led_yellow', srgb('#e0b62a'), 0.3), MP)
    # 40핀 헤더
    part(ch, 5.0, 50.8, 2.5, *PBX(52.5, 24.5))
    boxes('pi_gpio_pins', [((0.64, 0.64, 6.0), (xb + 24.5 + dx, 3 + 52.5 + (k - 9.5) * 2.54, bt + 5.5)) for dx in (-1.27, 1.27) for k in range(20)], GOLD, MP)
    # 칩 — BCM2712(은색 뚜껑) · RAM · RP1 · 무선 모듈 · PMIC
    part(al, 17, 17, 1.0, *PBX(53.5, -4), z0=0.6)
    boxes('pi_soc_sub', [((21, 21, 0.6), (*PBX(53.5, -4), bt + 0.3))], PCB, MP)
    part(ch, 11, 14, 1.0, *PBX(54, 12))
    part(ch, 12, 12, 1.0, *PBX(29, 7))
    part(al, 12, 10, 1.6, *PBX(73.5, 15.5))
    part(ch, 7, 7, 0.9, *PBX(74, -11))
    part(ch, 5, 5, 0.8, *PBX(20.5, -5))
    for k in range(4):
        part(ch, 3.0, 3.0, 1.4, *PBX(64.5 + 3.6 * k, -2))
    # micro-HDMI 둘 · USB-C — 옆 벽까지 나간다
    for u in (59.2, 45.8):
        st.append(((13, 6.5, 3.0), (-38.5, 3 + u, bt + 1.5)))
        dk.append(((0.3, 5.6, 2.0), (-45.05, 3 + u, bt + 1.5)))
        occ.append((-45, 3 + u - 3.5, -32, 3 + u + 3.5))
    plate('pi_usbc', rrect(0, 0, 8.9, 3.2), [rrect(0, 0, 8.2, 2.5)], 12, STEEL, MP @ basis((-45.2, 76.8, bt + 1.6), (0, 1, 0), (0, 0, 1)))
    dk.append(((7, 6.5, 0.7), (-41.2, 76.8, bt + 1.6)))
    dk.append(((5, 8.4, 2.6), (-35.7, 76.8, bt + 1.6)))
    occ.append((-45, 71.8, -33, 81.8))
    # FPC 단자 (CAM/DISP × 2 · PCIe) · 흰 JST (팬 · UART · RTC) · PoE 핀
    for u in (36.0, 29.5):
        part(tn_, 15, 3, 4.5, *PBX(u, -17.5))
        dk.append(((15, 0.8, 0.7), (xb - 17.5, 3 + u + 1.1, bt + 4.85)))
    part(tn_, 13, 3, 4.0, *PBX(82.5, 1.5))
    dk.append(((13, 0.8, 0.7), (xb + 1.5, 3 + 82.5 - 1.1, bt + 4.35)))
    part(wh, 5, 2.5, 4.0, *PBX(20.5, 24))
    part(wh, 3, 4.5, 3.2, *PBX(66, -25.5))
    part(wh, 3, 4.5, 3.2, *PBX(52.5, -25.5))
    part(ch, 5, 5, 2.5, *PBX(24.5, -18.5))
    boxes('pi_poe_pins', [((0.64, 0.64, 5.5), (xb - 18.5 + dx, 3 + 24.5 + dy, bt + 5.2)) for dx in (-1.27, 1.27) for dy in (-1.27, 1.27)], GOLD, MP)
    # 방열판 자리는 비워 두고 작은 부품을 흩뿌린다
    import random
    rnd = random.Random(5)
    occ.append((xb - 9.5, 38, xb + 21.5, 82))
    occ.append((xb + 18.2, 28, xb + 21, 48))
    smd_t, smd_k = [], []
    while len(smd_t) + len(smd_k) < 90:
        x, y = rnd.uniform(xb - 26.5, xb + 26.5), rnd.uniform(5, 86.5)
        if any(a - 0.9 < x < c + 0.9 and b - 0.9 < y < d + 0.9 for a, b, c, d in occ) or any(abs(x - hx) < 4 and abs(y - hy) < 4 for hx, hy in HOLES):
            continue
        s_ = (1.0, 0.5, 0.5) if rnd.random() < 0.5 else (0.5, 1.0, 0.5)
        (smd_t if rnd.random() < 0.6 else smd_k).append((s_, (x, y, bt + 0.25)))
        occ.append((x - 0.6, y - 0.6, x + 0.6, y + 0.6))
    for nm, lst, m_ in (('steel', st, STEEL), ('dark', dk, DARK), ('chip', ch, CHIP), ('white', wh, WHITE), ('tan', tn_, TAN), ('alu', al, ALU),
                        ('smd_t', smd_t, MLCC), ('smd_k', smd_k, CHIP)):
        boxes(f'pi_b_{nm}', lst, m_, MP)
    lettering('pi_silk', 'Raspberry Pi 5', 0.017, lambda tx, ty, half: MP @ Vector((xb + 19.6 + ty / mm, 3 + 35 - tx / mm, bt + 0.03)), m=WHITE)
    join('in_payload_pi_board', since(g))

    # 방열판(구리) + 팬 — SoC 위. 뚜껑 타공으로 구리 핀과 검정 날개가 보인다
    g = mark()
    COP = mat('copper_hs', srgb('#c98a5c'), 0.32, 1.0)
    HSX, HSY = -4.0, 58.0
    boxes('pi_hs', [((30, 44, 2.5), (HSX, HSY, bt + 2.95))] + [((30, 0.9, 13), (HSX, 37 + 3.0 * k, bt + 10.7)) for k in range(15)], COP, MP)
    plate('pi_fan_frame', rrect(HSX, HSY, 30, 30, 3), [rrect(HSX, HSY, 27, 27, n=6)], 8, CHIP, MP, z=bt + 17.3)
    lathe('pi_fan_hub', [(bt + 18, 6.5), (bt + 24.6, 6.5), (bt + 25.0, 5.9)], CHIP, (HSX, HSY, 0), 'Z', 20, MP)
    for k in range(7):
        a = 2 * math.pi * k / 7
        mbox('pi_fan_blade', (7.2, 5.2, 0.5), (HSX + 9.8 * math.cos(a), HSY + 9.8 * math.sin(a), bt + 21.3), CHIP, O=OP, rot=(0.55, 0, a))
    boxes('pi_fan_strut', [((30, 1.6, 1.0), (HSX, HSY, bt + 17.8)), ((1.6, 30, 1.0), (HSX, HSY, bt + 17.8))], CHIP, MP)
    join('in_payload_pi_cooler', since(g))

    # FC 선 — 검정 천 피복선이 USB2 위 긴 틈으로 들어가 40핀 헤더로 (UART). 안에서는 네 가닥으로 풀린다
    g = mark()
    wire('pi_fcline', [WP(20, -3, 50.5), WP(27, -11, 50), (0.051, py0 - 0.006, cbot + 0.046), (0.053, py0 + 0.03, cbot + 0.04),
                       (0.052, py0 + PCY + 0.006, cbot + 0.037), (0.03, FY - 0.047, 0.016), (0.002, FY - 0.036, 0.0145), (0.0, FY - 0.0305, 0.014)], 0.002, WK)
    for k, h in enumerate(('#e07b1a', '#c0392b', '#7a4a1e', '#151517')):
        wire(f'pi_fcw{k}', [WP(20 + 0.6 * (k - 1.5), -4, 50.5), WP(19, 6, 50.3), WP(16.5, 24, 46 + 0.4 * k), WP(xb + 24.5 + (1.27 if k % 2 else -1.27), 31.4 + 2.54 * (k // 2) * 2, bt + 8.6)],
             0.00055, mat(f'wire_fc{k}', srgb(h), 0.45), n=5, seg=4)
    join('in_payload_fcline', since(g))

    # LTE 동글 — miniduct LDW931-K (88 × 28 × 12.3, 흰색). 위 USB2 칸에 직결돼 기수 쪽으로 나온다.
    # 둥근 끝 · 덮개 이음선 · 회색 「4G LTE」 표 · LED 창 · 금속 USB-A 플러그
    g = mark()
    DONGLE = mat('dongle', srgb('#eef0f2'), 0.42)
    DGREY = mat('dongle_badge', srgb('#3a3c40'), 0.5)
    dx_, dz_ = U2_X, bt + 11.6                    # 플러그 중심
    plate('lte_plug', rrect(0, 0, 12, 4.5, 0.3, n=1), [rrect(0, 0, 11.2, 3.7, 0.2, n=1)], 12.5, STEEL, MP @ basis((dx_, 8, dz_), (1, 0, 0), (0, 0, 1)))
    boxes('lte_tongue', [((10.6, 11, 1.7), (dx_, 2.2, dz_ - 0.95))], WHITE, MP)
    bx, y0_, y1_ = dx_ + 2.3, -4.5, -80.5          # 몸통 (플러그보다 2 mm 옆으로 — 옆 칸 USB3 플러그와 나란히)
    arc_ = lambda cx, cy, r, a0, n: [(cx + r * math.cos(math.radians(a0 + 90 * k / n)), cy + r * math.sin(math.radians(a0 + 90 * k / n))) for k in range(n + 1)]
    body = arc_(bx + 12, y0_ - 2, 2, 0, 2) + arc_(bx - 12, y0_ - 2, 2, 90, 2) + arc_(bx - 4, y1_ + 10, 10, 180, 6) + arc_(bx + 4, y1_ + 10, 10, 270, 6)
    o = plate('lte_body', body, [], 12.3, DONGLE, MP, z=dz_ - 6.15)
    modifier_apply(o, 'BEVEL', width=0.0016, segments=3, limit_method='ANGLE', angle_limit=math.radians(50))
    autosmooth(o)
    zt = dz_ + 6.15
    boxes('lte_seam', [((28.08, 0.25, 9.0), (bx, y0_ - 13, dz_))], mat('dongle_seam', srgb('#b9bdc2'), 0.5), MP)
    plate('lte_badge', rrect(bx, y0_ - 40.5, 10.5, 10.5, 1.6), [], 0.03, DGREY, MP, z=zt)
    plate('lte_led', rrect(bx, y0_ - 55, 7, 1.2), [], 0.03, DARK, MP, z=zt)
    for r in (1.6, 3.0, 4.4):
        plate('lte_wifi', stroke([(bx + r * math.sin(math.radians(a)), y0_ - 39 - r * math.cos(math.radians(a))) for a in (-42, -21, 0, 21, 42)], 0.7), [], 0.02, WHITE, MP, z=zt + 0.03)
    plate('lte_wifi', rrect(bx, y0_ - 39, 1.1, 1.1), [], 0.02, WHITE, MP, z=zt + 0.03)
    dtext = lambda nm, s_, ln, yy, m_, dz=0.03: lettering(nm, s_, ln, lambda tx, ty, half: MP @ Vector((bx - tx / mm, yy - ty / mm, zt + dz)), m=m_)
    dtext('lte_t1', '4G LTE', 0.007, y0_ - 36.8, WHITE, 0.06)
    dtext('lte_t2', 'LDW931-K', 0.013, y0_ - 66, DGREY)
    dtext('lte_t3', 'miniduct', 0.015, y0_ - 7.5, DGREY)
    join('in_payload_lte', since(g))

    # 파란 USB3 선 — 아래 USB3 칸에서 바닥 밑으로 돌아 bladeRF 뒤쪽 USB-B 로
    g = mark()
    ux_, uz_ = U3_X, bt + 4.2
    plate('usb3_plug', rrect(0, 0, 12, 4.5, 0.3, n=1), [rrect(0, 0, 11.2, 3.7, 0.2, n=1)], 11.5, STEEL, MP @ basis((ux_, 8, uz_), (1, 0, 0), (0, 0, 1)))
    boxes('usb3_tongue', [((10.6, 10, 1.7), (ux_, 2.6, uz_ - 0.95))], BLUEP, MP)
    mbox('usb3_mold', (12, 24, 6), (ux_, -15.5, uz_), BLUEP, bevel=1.2, O=OP)
    lathe('usb3_relief', [(-27.5, 3.0), (-33, 2.7), (-38, 2.3)], BLUEP, (ux_, 0, uz_), 'Y', 12, MP)
    UBX, UBZ = 0.0105, SZ0 + 0.0088 + 0.00545                      # bladeRF USB-B 중심
    UBY = SY0 + 0.1105
    mbox('usb3_bmold', (11.5, 16, 10), (UBX / mm, (UBY + 0.008 - py0) / mm, (UBZ - cbot) / mm), BLUEP, bevel=1.2, O=OP)
    wire('usb3_cable', [WP(ux_, -38, uz_), WP(ux_, -47, 26), WP(ux_, -44, 10), WP(ux_, -24, 0), WP(ux_, -13, -12), WP(2, -6, -21), WP(16, 12, -21),
                        WP(24, 40, -20), (0.031, 0.064, -0.038), (0.0335, 0.095, SZ0 - 0.004), (0.0335, 0.15, SZ0 - 0.0028), (0.027, 0.168, SZ0 - 0.0026),
                        (0.018, 0.176, SZ0 - 0.0026), (0.0125, 0.19, SZ0 - 0.0026), (UBX, 0.207, SZ0 - 0.0023), (UBX, 0.2172, SZ0 + 0.0015),
                        (UBX, 0.2178, UBZ - 0.005), (UBX, UBY + 0.021, UBZ), (UBX, UBY + 0.015, UBZ)], 0.0022, BLUEP)
    boxes('usb3_bplug', [((8, 4.5, 7), (10.5, 108.6, 14.25))], STEEL, mscale((0, SY0, SZ0)))
    join('in_payload_usb3', since(g))

    # Pi 카메라 — 25 × 24 mm 기판, 케이스 밑 바닥 아래에서 배 구멍으로 아래를 본다. 흰 FFC 는 CAM 단자에서
    # 뚜껑 긴 틈으로 나와 뒷면을 타고 내려가 바닥 틈을 지난다
    g = mark()
    FFC = mat('ffc', srgb('#e4e6e8'), 0.6)
    CAMX, CAMY = -0.012, py0 + 0.050
    cz_ = belly_z(CAMY, CAMX) + 0.009
    cl = (cz_ - cbot) / mm
    pbox('cam_pcb', (0.025, 0.024, 0.0016), (CAMX, CAMY, cz_), PCB, bevel=0.0004)
    pbox('cam_holder', (0.0088, 0.0088, 0.0034), (CAMX, CAMY, cz_ - 0.0025), CHIP, bevel=0.0004)
    pcyl('cam_lens', 0.0036, 0.0024, (CAMX, CAMY, cz_ - 0.0054), CHIP, verts=20, bevel=0.0003)
    pcyl('cam_glass', 0.0019, 0.0003, (CAMX, CAMY, cz_ - 0.0066), mat('lens_glass', srgb('#1a2238'), 0.08, 0.3), verts=16)
    pbox('cam_conn', (0.0175, 0.0032, 0.0026), (CAMX, CAMY + 0.0098, cz_ + 0.0021), TAN)
    FX = -27.5
    ribbon('cam_ffc', [WP(FX, 39, bt + 4.4), WP(FX, 39.5, 44), WP(FX, 46, 56), WP(FX, 62, 59.3), WP(FX, 80, 59.5), WP(FX, 86.6, 60.4), WP(FX, 87.1, 63.4),
                       WP(FX, 90, 64.5), WP(FX, 97, 64.4), WP(FX, 101.4, 61), WP(FX, 101.6, 40), WP(FX, 101.6, 5), WP(FX, 101.5, -9),
                       WP(-25, 96, -21), WP(-17, 82, cl + 4.5), WP(-12, 66, cl + 3.6), WP(-12, 61, cl + 3.5)], (1, 0, 0), 0.016, 0.0002, FFC)
    join('in_payload_cam', since(g))

    # 배 탑재칸 — Nuand bladeRF 2.0 micro xA9 (기판 63 × 102, SMA 포함 117) 투명 케이스(약 110 × 74 × 24).
    # FC 받침판 밑에 벨크로로 붙어 부품 면이 위(받침판), 기판 밑면이 아래(덮개)를 본다. SMA 4개는 기수 쪽 — 왼쪽(+X)부터
    # TX1·RX1·RX2·TX2, RX1 직각 어댑터에서 분홍 동축선이 오른쪽 OmniLOG 로 간다 (실기 사진 2026-11-21).
    # 치수는 mm — 원점은 케이스 기수 쪽 끝·밑면·가운데.
    SCY = SY0 + 0.055                             # 케이스 가운데
    SDRZ = SZ0 + 0.012
    OS = (0, SY0, SZ0)
    MS_ = mscale(OS)
    sdr_root = bpy.data.objects.new('in_sdr', None); scn.collection.objects.link(sdr_root); sdr_root.parent = root
    CLEAR = mat('sdr_case', srgb('#9aa5ac'), 0.1)
    bs = CLEAR.node_tree.nodes['Principled BSDF']
    bs.inputs['Alpha'].default_value = 0.12
    CLEAR.blend_method = 'BLEND'
    SH = [(sx, p) for sx in (-26, 26) for p in (16, 99)]         # 고정 구멍 넷
    g = mark()
    for z in (0, 22):
        plate('sdr_case_p', rrect(0, 55, 74, 110, 5), [cir(x, p, 1.7) for x, p in SH], 2, CLEAR, MS_, z=z)
    for sx in (-1, 1):
        plate('sdr_case_r', rrect(sx * 35.5, 55, 3, 100, 0.8, n=1), [], 20, CLEAR, MS_, z=2)
    join('in_sdr_case', since(g))
    g = mark()
    for x, p in SH:
        lathe('sdr_screw', [(-1.5, 1.7), (-1.2, 2.7), (0, 2.7)], STEEL, (x, p, 0), 'Z', 12, MS_)
        lathe('sdr_screw_s', [(0, 1.3), (24, 1.3)], STEEL, (x, p, 0), 'Z', 8, MS_)
        lathe('sdr_nut', [(24, 2.8), (25.2, 2.8)], STEEL, (x, p, 0), 'Z', 6, MS_)
        for z0, z1 in ((2, 7.2), (8.8, 22)):
            lathe('sdr_spacer', [(z0, 2.6), (z1, 2.6)], WHITE, (x, p, 0), 'Z', 10, MS_)
    join('in_sdr_screws', since(g))

    g = mark()
    SPCB = mat('sdr_pcb', srgb('#131518'), 0.42)
    SHIELD = mat('shield_tin', srgb('#b9bcc0'), 0.42, 0.9)
    TANT = mat('tantalum', srgb('#d99a1b'), 0.5)
    zt_, zb_ = 8.8, 7.2                           # 기판 윗면 · 밑면
    plate('sdr_pcb', rrect(0, 55, 63, 102, 1.0, n=1), [cir(x, p, 1.6) for x, p in SH], 1.6, SPCB, MS_, z=zb_)
    for x, p in SH:
        for z in (zt_, zb_ - 0.04):
            plate('sdr_ring', cir(x, p, 3.0), [cir(x, p, 1.61)], 0.04, GOLD, MS_, z=z)
    mbox('sdr_shield', (35, 26, 2.6), (-2, 31, zt_ + 1.3), SHIELD, bevel=0.4, O=OS)
    mbox('sdr_fpga', (21, 21, 1.1), (-6, 57, zt_ + 1.05), CHIP, bevel=0.3, O=OS)
    mbox('sdr_usb', (12, 16, 10.9), (10.5, 99, zt_ + 5.45), STEEL, bevel=0.5, O=OS)
    mbox('sdr_dc', (9, 14, 11), (-10.5, 100, zt_ + 5.5), CHIP, bevel=0.5, O=OS)
    lathe('sdr_dc_hole', [(107.0, 3.1), (107.12, 3.1)], DARK, (-10.5, 0, zt_ + 6.5), 'Y', 16, MS_)
    lathe('sdr_dc_pin', [(104, 1.0), (107.4, 1.0)], STEEL, (-10.5, 0, zt_ + 6.5), 'Y', 8, MS_)
    for x, p in ((19, 88), (8, 82.5)):
        lathe('sdr_ind', [(zt_, 3.3), (zt_ + 2.7, 3.3), (zt_ + 3.0, 2.9)], CHIP, (x, p, 0), 'Z', 16, MS_)
    occ = [(-19.5, 18, 15.5, 44), (-17.5, 45.5, 5.5, 68.5), (4.5, 91, 16.5, 107), (-15, 93, -6, 107), (15.7, 84.7, 22.3, 91.3), (4.7, 79.2, 11.3, 85.8)]
    ch, gd, tn_ = [], [], []
    def spart(lst, sx, sy, sz, x, p, up=True):
        lst.append(((sx, sy, sz), (x, p, zt_ + sz / 2 if up else zb_ - sz / 2)))
        if up:
            occ.append((x - sx / 2, p - sy / 2, x + sx / 2, p + sy / 2))
    boxes('sdr_fpga_sub', [((23, 23, 0.5), (-6, 57, zt_ + 0.25))], PCB, MS_)
    spart(ch, 5.5, 22, 3.5, 17, 59)                              # 확장 단자
    gd.append(((1.2, 19, 0.2), (17, 59, zt_ + 3.55)))
    spart(ch, 10, 10, 1.2, -8, 84)                               # FX3
    spart(ch, 5, 5, 0.9, 22, 76)
    spart(ch, 4, 6, 1.0, -22, 72)
    spart(ch, 3, 3, 0.8, 24, 22)
    spart(ch, 5.1, 12.7, 2.5, -24, 52)                           # JTAG 2×5
    gd += [((0.64, 0.64, 8.6), (-24 + dx, 52 + (k - 2) * 2.54, 10.5)) for dx in (-1.27, 1.27) for k in range(5)]
    for k in range(3):                                           # U.FL (CLKIN·CLKOUT·REFIN)
        spart(gd, 2.6, 2.6, 1.25, 28, 29 + 10 * k)
    tt = []
    spart(tt, 3.5, 6, 2.8, 25, 98)
    spart(tt, 6, 3.5, 2.8, 16, 73)
    # SMA 4개 — 네모 턱 + 다리 넷 (나사산 몸통은 아래 in_sdr_sma)
    SMAX = (-24, -8, 8, 24)
    for x in SMAX:
        gd.append(((6.35, 1.7, 6.35), (x, 3.15, 8)))
        for dx in (-2.6, 2.6):
            gd += [((1.0, 5, 0.8), (x + dx, 6.5, zt_ + 0.4)), ((1.0, 5, 0.8), (x + dx, 6.5, zb_ - 0.4))]
        gd.append(((0.9, 3.5, 0.3), (x, 5.7, zt_ + 0.15)))
        occ.append((x - 3.6, 4, x + 3.6, 9.5))
        occ.append((x * 0.8 - 2.8, 11.6, x * 0.8 + 2.8, 14.8))
    occ.append((26.8, 65, 30.6, 91))
    # 밑면 — FPGA 비아 밭 · 칩 · 스티커 · 납땜 자국
    spart(ch, 6, 6, 0.9, 15, 40, up=False)
    spart(ch, 5, 5, 0.9, -14, 84, up=False)
    spart(ch, 4, 4, 0.8, 18, 70, up=False)
    dots('sdr_vias', [(-6 + (i - 7.5) * 1.0, 57 + (j - 7.5) * 1.0) for i in range(16) for j in range(16) if (i * 7 + j * 3) % 5], 0.42, zb_ - 0.02, GOLD, MS_, down=True)
    boxes('sdr_blob', [((1.7, 1.7, 0.9), (x, p, zb_ - 0.45)) for x, p in ((5.5, 94), (15.5, 94), (5.5, 104), (15.5, 104), (8.5, 97), (10.5, 97), (12.5, 97),
                                                                         (-10.5, 95), (-10.5, 105), (-14.5, 100))], STEEL, MS_)
    boxes('sdr_label', [((6, 15, 0.08), (15, 84, zb_ - 0.04)), ((14, 5, 0.08), (-2, 30, zb_ - 0.04))], WHITE, MS_)
    lettering('sdr_label_t', 'bladeRF micro A9', 0.0125, lambda tx, ty, half: MS_ @ Vector((15 + ty / mm, 84 + tx / mm, zb_ - 0.1)), m=INK)
    rnd = random.Random(11)
    smd_t, smd_k, smd_b = [], [], []
    while len(smd_t) + len(smd_k) < 110:
        x, p = rnd.uniform(-29.5, 29.5), rnd.uniform(10, 104)
        if any(a - 0.8 < x < c + 0.8 and b - 0.8 < p < d + 0.8 for a, b, c, d in occ) or any(abs(x - hx) < 3.8 and abs(p - hp) < 3.8 for hx, hp in SH):
            continue
        s_ = (1.0, 0.5, 0.5) if rnd.random() < 0.5 else (0.5, 1.0, 0.5)
        (smd_t if rnd.random() < 0.65 else smd_k).append((s_, (x, p, zt_ + 0.25)))
        occ.append((x - 0.6, p - 0.6, x + 0.6, p + 0.6))
    while len(smd_b) < 90:
        x, p = rnd.uniform(-29.5, 29.5), rnd.uniform(10, 104)
        if any(abs(x - hx) < 3.8 and abs(p - hp) < 3.8 for hx, hp in SH) or (abs(x + 6) < 9 and abs(p - 57) < 9) or (x > 10 and 75 < p < 93) or (x > 3 and p > 91) \
                or (-17 < x < -5 and p > 91) or (-10 < x < 6 and 26 < p < 34) or (4 < x < 26 and 30 < p < 44) \
                or (abs(x - 18) < 3.5 and abs(p - 70) < 3.5) or (abs(x + 14) < 4 and abs(p - 84) < 4):
            continue
        smd_b.append(((1.0, 0.5, 0.45) if rnd.random() < 0.5 else (0.5, 1.0, 0.45), (x, p, zb_ - 0.22)))
    for nm, lst, m_ in (('chip', ch, CHIP), ('gold', gd, GOLD), ('tant', tt, TANT), ('smd_t', smd_t, MLCC), ('smd_k', smd_k, CHIP), ('smd_b', smd_b, MLCC)):
        boxes(f'sdr_b_{nm}', lst, m_, MS_)
    SILK = mat('silk', srgb('#d9dcdc'), 0.6)
    lettering('sdr_silk0', 'Cyclone V', 0.012, lambda tx, ty, half: MS_ @ Vector((-6 + ty / mm, 57 - tx / mm, zt_ + 1.63)), m=mat('chip_mark', srgb('#8a8d91'), 0.5))
    lettering('sdr_silk1', 'bladeRF 2.0 micro', 0.024, lambda tx, ty, half: MS_ @ Vector((28.6 + ty / mm, 78 - tx / mm, zt_ + 0.03)), m=SILK)
    for x, s_ in zip(SMAX, ('TX2', 'RX2', 'RX1', 'TX1')):
        lettering('sdr_silk2', s_, 0.0048, lambda tx, ty, half, x=x: MS_ @ Vector((x * 0.8 + tx / mm, 13.2 + ty / mm, zt_ + 0.03)), m=SILK)
    join('in_sdr_pcb', since(g))

    # SMA 몸통(나사산) · 마개(빨강·노랑·빨강) · RX1 의 직각 어댑터와 동축선 플러그
    g = mark()
    CAPR, CAPY = mat('cap_red', srgb('#d23a2c'), 0.5), mat('cap_yellow', srgb('#e8c21c'), 0.5)
    cap = [(2.0, 4.7), (1.2, 4.7), (1.2, 4.25), (-7.0, 4.25), (-8.2, 3.7), (-8.6, 2.2)]
    for x, cm in zip(SMAX, (CAPR, CAPY, None, CAPR)):
        lathe('sdr_sma', [(2.3, 3.17)] + thread(1.6, -6.8, 3.17) + [(-7.2, 2.8)], GOLD, (x, 0, 8), 'Y', 14, MS_)
        if cm:
            lathe('sdr_cap', cap, cm, (x, 0, 8), 'Y', 16, MS_)
    xr = SMAX[2]
    lathe('sdr_ra_nut', [(2.0, 4.3), (1.6, 4.6), (-6.2, 4.6), (-6.6, 4.3)], GOLD, (xr, 0, 8), 'Y', 6, MS_)
    mbox('sdr_ra', (7, 11.5, 7), (xr, -12.25, 8), GOLD, bevel=0.6, O=OS)
    lathe('sdr_ra_arm', [(xr - 3.5, 3.17)] + thread(xr - 4.0, xr - 12, 3.17) + [(xr - 12.3, 2.8)], GOLD, (0, -14, 8), 'X', 14, MS_)
    lathe('sdr_ra_plug', [(xr - 9.5, 4.3), (xr - 9.9, 4.6), (xr - 17.6, 4.6), (xr - 18, 4.3)], GOLD, (0, -14, 8), 'X', 6, MS_)
    lathe('sdr_ra_ferrule', [(xr - 18, 2.9), (xr - 25, 2.9)], GOLD, (0, -14, 8), 'X', 12, MS_)
    lathe('sdr_ra_shrink', [(xr - 25, 2.2), (xr - 36.5, 2.2), (xr - 37, 1.5)], RUBBER, (0, -14, 8), 'X', 12, MS_)
    join('in_sdr_sma', since(g))
    mbox('in_sdr_velcro', (40, 80, 1.5), (0, 55, 24.75), RUBBER, bevel=0.3, O=OS)
    for o in list(scn.objects):
        if o.name.startswith('in_sdr_') and o.parent is root:
            o.parent = sdr_root
            o.location -= Vector((0, SCY, SDRZ))
    sdr_root.location = (0, SCY, SDRZ)
    bpy.context.view_layer.update()
    ra_w = Vector(((xr - 37) * mm, SY0 - 0.014, SZ0 + 0.008))
    wire('in_sdr_coax', [tuple(ra_w), (-0.040, 0.0625, -0.0262), (-0.062, 0.035, -0.012),
                         (OMNI_SMA.x + 0.012, OMNI_SMA.y - 0.012, OMNI_SMA.z), tuple(OMNI_SMA)], 0.0013, mat('coax_pink', srgb('#d9a08f'), 0.5))

    # FC — Pixhawk 6C Mini (54×39×18) · 커넥터 · RP4TD-M 수신기 · 배전판에서 오는 CAN 선
    # 실기 사진(2026-11-19): 검정 몸체·흰 글씨·앞을 가리키는 흰 삼각형, 폼 받침 위 검정 벨크로 패드.
    # 앞쪽 끝에 GPS1·POWER·TELEM·CAN 흰 단자, 뒤쪽 끝에 서보 핀 헤더와 서보선 다발.
    FY = 0.15
    WY = mat('wire_yellow', srgb('#e2b520'), 0.45)
    FABRIC = mat('velcro_white', srgb('#e6e7e8'), 0.95)
    pbox('in_fc_pad', (0.06, 0.078, 0.003), (0, FY, -0.0215), RUBBER, bevel=0.0005)
    pbox('in_fc_fmu', (0.039, 0.054, 0.016), (0, FY, -0.012), ANOD, bevel=0.003)
    pbox('in_fc_cap', (0.037, 0.050, 0.0012), (0, FY, -0.0037), BLACK, bevel=0.0005)
    lettering('in_fc_print', 'pixhawk 6C mini', 0.026, lambda tx, ty, half: Vector((-ty, FY + 0.004 + tx, -0.0029)), m=WHITE)
    cyl('in_fc_arrow', 0.0035, 0.0004, (0, FY - 0.017, -0.0029), WHITE, rot=(0, 0, -math.pi / 2), verts=3)
    for k, (xx, zz) in enumerate([(-0.012, -0.008), (0.0, -0.008), (0.012, -0.008), (-0.012, -0.015), (0.0, -0.015), (0.012, -0.015)]):
        pbox(f'in_fc_jst{k}', (0.010, 0.004, 0.005), (xx, FY - 0.0285, zz), WHITE, bevel=0.0004)
    pbox('in_fc_header', (0.034, 0.006, 0.009), (0, FY + 0.03, -0.011), BLACK, bevel=0.0006)
    for k in range(4):
        pbox(f'in_fc_port{k}', (0.004, 0.008, 0.005), (0.0215, FY - 0.02 + k * 0.012, -0.013), WHITE, bevel=0.0005)
    pbox('in_fc_rx', (0.018, 0.03, 0.007), (0.03, FY, -0.014), BLACK, bevel=0.001)
    for sgn in (-1, 1):
        cyl(f'in_fc_rx_ant{sgn}', 0.0015, 0.05, (0.03 + sgn * 0.006, FY + 0.03, -0.008), BLACK, rot=(math.pi / 2 - 0.3, 0, 0), verts=8)
    for nm, dx, m_ in (('r', 0.0, WR), ('k', 0.003, WK)):
        wire(f'in_fc_can{nm}', [(0.02 + dx, -0.072, -0.03), (0.05 + dx, -0.035, -0.028), (0.057 + dx, 0.03, -0.016), (0.05 + dx, 0.075, 0.004),
                                (0.02 + dx, FY - 0.045, -0.012 + FZ), (0.004 + dx, FY - 0.031, -0.012 + FZ)], 0.0011, m_)
    # 서보선 — 헤더에서 뒤로 (검정·빨강·노랑 세 가닥씩), 흰 이름표 AILE 2 · ELEV
    for k in range(6):
        xx = -0.0125 + k * 0.005
        for j, m_ in enumerate((WK, WR, WY)):
            dz = (j - 1) * 0.0014
            wire(f'in_fc_servo{k}{j}', [(xx, FY + 0.033, -0.008 + dz), (xx * 1.3, FY + 0.045, -0.002 + dz),
                                        (xx * 1.8 + (0.012 if k > 2 else -0.012), FY + 0.07, 0.004 + dz)], 0.0007, m_, n=6)
    for nm, xx in (('AILE 2', -0.022), ('ELEV', 0.022)):
        pbox(f'in_fc_tag_{nm[:4]}', (0.012, 0.0008, 0.022), (xx, FY + 0.062, 0.012), WHITE, bevel=0.0003)
        lettering(f'in_fc_tag_{nm[:4]}_t', nm, 0.016, lambda tx, ty, half, xx=xx: Vector((xx + ty, FY + 0.0614, 0.012 - tx)), m=INK)
    # 무지개 리본 — FC 옆에서 왼쪽 벽을 따라 앞으로
    RAINBOW = ['#c0392b', '#e67e22', '#f1c40f', '#27ae60', '#2980b9', '#8e44ad']
    for k, h in enumerate(RAINBOW):
        dz = k * 0.0013
        wire(f'in_fc_ribbon{k}', [(0.019, FY + 0.012, -0.010 + dz + FZ), (0.04, FY - 0.01, -0.004 + dz + FZ), (0.06, 0.06, 0.02 + dz),
                                  (0.062, 0.0, 0.014 + dz), (0.055, -0.05, -0.012 + dz)], 0.0007, mat(f'wire_rb{k}', srgb(h), 0.45), n=6)
    # TELEM1 — 검정 피복선과 흰 이름표 (ELRS 수신기로)
    wire('in_fc_telem1', [(-0.01, FY - 0.03, -0.012 + FZ), (-0.02, FY - 0.045, -0.006 + FZ), (-0.05, 0.072, 0.004), (-0.06, 0.0, -0.012)], 0.0018, WK)
    pbox('in_fc_tag_telem1', (0.0008, 0.024, 0.011), (-0.03, FY - 0.055, -0.006), WHITE, bevel=0.0003)
    lettering('in_fc_tag_telem1_t', 'TELEM 1', 0.02, lambda tx, ty, half: Vector((-0.0305, FY - 0.055 - tx, -0.006 + ty)), m=INK)
    # FC 묶음을 받침판 위로 올린다 — 다른 칸으로 가는 선(CAN·리본·TELEM1)은 위에서 FC 쪽 끝만 올려 놓았다
    for o in scn.objects:
        if o.name.startswith('in_fc_') and not o.name.startswith(('in_fc_can', 'in_fc_ribbon', 'in_fc_telem1')):
            o.location.z += FZ
    # FC 받침판 — 한 장. 위에 FC, 밑에 bladeRF (벨크로)
    pbox('in_fc_shelf', (0.096, 0.132, 0.003), (0, 0.132, PBZ + 0.0015), FOAM, bevel=0.0008)

    # 탑재칸 골조 — 카본 가로봉 두 개, 구멍 뚫린 검정 옆레일, 앞 검정 판 「STRIVER MINI」, 흰 벨크로 띠
    def inner_x(y, z, wall=0.007):
        return side_pt(y, z).x - wall      # 다듬어진 실제 겉면에서 벽 두께만큼 안쪽 — 레일이 겉으로 비죽 나오지 않게
    ROD_Y = (-0.005, 0.108)
    for k, ry in enumerate(ROD_Y):
        rz = surf_z(ry) - 0.022
        xi = inner_x(ry, rz + 0.0095)      # 끝 마개 윗변에서 잰다
        tube(f'in_frame_rod{k}', 0.0065, Vector((-xi, ry, rz)), Vector((xi, ry, rz)), CARBON_T)
        for sgn in (-1, 1):
            pcyl(f'in_frame_rodend{k}{sgn}', 0.0095, 0.004, (sgn * (xi - 0.002), ry, rz), BLACK, axis='X', bevel=0.0006)
    RY0, RY1, RH = -0.05, 0.125, 0.026
    ys = [RY0 + (RY1 - RY0) * i / 9 for i in range(10)]
    for sgn in (-1, 1):
        s_ = 'L' if sgn > 0 else 'R'
        pts = []
        for y in ys:
            zc_ = surf_z(y) - 0.026
            pts.append((sgn * inner_x(y, zc_ + RH / 2, wall=0.005), y, zc_))   # 레일 윗변에서 잰다 — 위로 갈수록 동체가 좁다
        for i, (x, y, z) in enumerate(pts):
            pbox(f'in_frame_rail{s_}_post{i}', (0.0025, 0.004, RH), (x, y, z), ANOD)
        for i in range(len(pts) - 1):
            (x0, y0, z0), (x1, y1, z1) = pts[i], pts[i + 1]
            L = math.hypot(x1 - x0, y1 - y0)
            yaw = math.atan2(-(x1 - x0), y1 - y0)
            for dz, nm in ((RH / 2 - 0.002, 't'), (-RH / 2 + 0.002, 'b')):
                pbox(f'in_frame_rail{s_}_{nm}{i}', (0.0025, L + 0.001, 0.004), ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2 + dz), ANOD,
                     rot=(0, 0, yaw))
    PY0, PY1 = -0.058, -0.016
    pz = surf_z((PY0 + PY1) / 2) - 0.012
    pw = inner_x(PY0, pz, wall=0.004) * 2
    pbox('in_frame_plate', (pw, PY1 - PY0, 0.002), (0, (PY0 + PY1) / 2, pz), ANOD, bevel=0.0006)
    cyl('in_frame_plate_hole', 0.0075, 0.0022, (0.012, (PY0 + PY1) / 2, pz), FOAM, verts=32)
    for sx in (-1, 1):
        for sy in (-1, 1):
            screw(f'in_frame_plate_s{sx}{sy}', (sx * (pw / 2 - 0.007), (PY0 + PY1) / 2 + sy * 0.015, pz + 0.001), down=False, r=0.0016, washer=False)
    lettering('in_frame_plate_t', 'STRIVER', 0.034, lambda tx, ty, half: Vector((-0.032 - ty, (PY0 + PY1) / 2 + tx, pz + 0.0012)), m=WHITE)
    lettering('in_frame_plate_t2', 'MakeFlyEasy', 0.03, lambda tx, ty, half: Vector((0.036 - ty, (PY0 + PY1) / 2 + tx, pz + 0.0012)), m=WG)
    rz0 = surf_z(ROD_Y[0]) - 0.022
    pbox('in_frame_strap', (0.06, 0.0015, 0.05), (0, ROD_Y[0] + 0.0075, rz0 - 0.024), FABRIC, bevel=0.0005)
    pbox('in_frame_strap_top', (0.06, 0.016, 0.0015), (0, ROD_Y[0], rz0 + 0.0072), FABRIC, bevel=0.0005)

# ── 피토 (좌익, 동체 중심에서 56 cm) — 앞전 프로브만 (튜브·센서는 화면에 넣지 않는다, 2026-11-19)
if DETAIL:
    PX = 0.56
    le_, c_, _, _ = wing_sec(PX)
    _, zl = wing_mid(PX, 0.0)
    pcyl('wd_L_pitot_base', 0.006, 0.012, (PX, le_ + 0.003, zl), BLACK, axis='Y', bevel=0.001)
    pcyl('wd_L_pitot_probe', 0.0025, 0.07, (PX, le_ - 0.035, zl), STEEL, axis='Y', verts=20)

# ── 분해도 부품 — 실기가 갈라지는 단위 (제조사 images/04·12·13·16·17·18, README 「구조/캐빈별 사양」) ──
# 날개·꼬리는 공구 없이 빠지고, 로터암은 날개 탄소튜브에 붙어 통째로 빠진다. 화면(부품 탭)은
# part_* 노드를 벌려 분해도를 그린다. 아래 안쪽 부품은 평소 겉면에 가려 있다.
if DETAIL:
    SERVO = (0.035, 0.018, 0.0126)           # MFE S3054 — 35 × 18 × 12.6 mm (components/servos/mfe-s3054)
    for sgn in (-1, 1):
        s = 'L' if sgn > 0 else 'R'
        # 날개 탄소튜브 — 주 φ12×900, 보조 φ10×530. 뿌리 밖으로 나와 동체에 꽂힌다 (images/12)
        for nm, u, L, r in (('main', 0.25, 0.90, 0.006), ('aux', 0.62, 0.53, 0.005)):
            y0, z0 = wing_mid(0.0, u)
            y1, z1 = wing_mid(sgn * L, u)
            tube(f'spar_{nm}_{s}', r, Vector((0, y0, z0)), Vector((sgn * L, y1, z1)), CARBON)
        # 날개-동체 9+2 커넥터 — 뿌리 면 (images/12)
        y, z = wing_mid(sgn * WROOT, 0.45)
        box(f'wconn_{s}', (0.004, 0.032, 0.012), (sgn * (WROOT - 0.0015), y, z), BLACK, bevel=0.001)
        box(f'wconn_pin_{s}', (0.0046, 0.022, 0.006), (sgn * (WROOT - 0.0015), y, z), GOLD)
        # 에일러론 서보 캐빈 — 날개 밑면 덮개와 서보 (images/16)
        x = sgn * 0.64
        y, z = wing_mid(x, 0.50)
        box(f'sv_A{s}', (SERVO[0], SERVO[1], SERVO[2]), (x, y, z), BLACK, bevel=0.0015)
        box(f'sv_hatch_{s}', (0.05, 0.036, 0.0012), (x, y, wing_bot(x, y) - 0.0006), BLACK)
        # 어댑터 캐빈 — 로터암 안쪽 밑면 덮개와 날개 터미널 (images/13·16)
        x = sgn * 0.34
        y, z = wing_mid(x, 0.45)
        box(f'term_{s}', (0.032, 0.04, 0.005), (x, y, z), PCB)
        box(f'term_hatch_{s}', (0.05, 0.062, 0.0012), (x, y, wing_bot(x, y) - 0.0006), BLACK)
        # 수평꼬리 서보 — 뿌리 레일 안 (images/18)
        box(f'sv_E{s}', (SERVO[0], SERVO[1], SERVO[2]), (sgn * 0.075, HT_LE + 0.40 * HT_C, HT_Z), BLACK, bevel=0.0015)
    # 러더 서보 — 수직꼬리 안, 바깥 서보 판 자리 (images/17)
    box('sv_R', (SERVO[2], SERVO[0], 0.027), (0, 0.64, 0.05), BLACK, bevel=0.0015)

    # 꼬리 결합부 — 꼬리 쪽 원판, 동체로 꽂히는 카본 핀, 9핀 금도금 커넥터 (images/17)
    _, _, zt, zb = fus_at(TAIL_Y)
    zc = (zt + zb) / 2
    loft('tail_plate', [fus_ring(*fus_at(y), scale=1.0) for y in (TAIL_Y + 0.0005, TAIL_Y + 0.004)], BLACK, parent=root)
    tube('tail_peg', 0.006, Vector((0, TAIL_Y - 0.085, zc)), Vector((0, TAIL_Y + 0.002, zc)), CARBON)
    box('tail_conn', (0.026, 0.004, 0.01), (0, TAIL_Y - 0.001, zc + 0.02), BLACK, bevel=0.001)
    box('tail_conn_pin', (0.018, 0.0046, 0.005), (0, TAIL_Y - 0.001, zc + 0.02), GOLD)

    # 고를 수 있는 부품의 영역 — 화면에서는 안 그리고, 누를 곳과 강조 테두리로만 쓴다
    for sgn in (-1, 1):
        s = 'L' if sgn > 0 else 'R'
        xs = sorted(sgn * x for x in (WROOT, 0.3, 0.5, 0.7, 0.93, 0.975, 1.02, 1.05))
        rs = []
        for x in xs:
            le, c, z, tw = wing_sec(x)
            rs.append(wing_ring(x, le - 0.008, c + 0.016, z, thick=1.35, twist=tw * TWK))
        loft(f'bay_wing_{s}', rs, BAYVOL, parent=root)
        xs = sorted(sgn * x for x in (0.03, 0.15, 0.28, 0.31, 0.335))
        loft(f'bay_htail_{s}', [wing_ring(x, ht_sec(x)[0] - 0.006, ht_sec(x)[1] + 0.012, HT_Z, prof=AFT, thick=1.6) for x in xs],
             BAYVOL, parent=root)
        x = sgn * 0.419
        le, c, z, tw = wing_sec(x)
        az = z + min(v for u, v in AF) * c - 0.013
        box(f'bay_arm_{s}', (0.07, ARM_Y1 - ARM_Y0 + 0.06, 0.11), (x, (ARM_Y0 + ARM_Y1) / 2, az - 0.012), BAYVOL)
        for k, o in ((f'A{s}', bpy.data.objects[f'sv_A{s}']), (f'E{s}', bpy.data.objects[f'sv_E{s}'])):
            box(f'bay_servo_{k}', (0.05, 0.03, 0.022), tuple(o.location), BAYVOL)
    box('bay_servo_R', (0.022, 0.05, 0.04), (0, 0.64, 0.05), BAYVOL)
    ys = [TAIL_Y + (0.70 - TAIL_Y) * k / 10 for k in range(11)]
    loft('bay_tail', [fus_ring(*fus_at(y), scale=1.08) for y in ys], BAYVOL, parent=root)
    loft('bay_tail_fin', [[Vector((v * c * 1.6, le - 0.006 + u * (c + 0.012), z)) for u, v in AFT] for z, le, c in VT], BAYVOL, parent=root)

    # ── 겉 디테일 — 기수 모터·프롭, 서보 덮개·연결대, 꼬리 서보·연결대·걸쇠, 해치 걸쇠
    PROPBLK = mat('prop_black', srgb('#1a1b1e'), 0.42)
    def stick(o, parent_obj):
        """세계 자리 그대로 parent_obj 밑으로 (조종면과 함께 움직이게)."""
        bpy.context.view_layer.update()
        o.parent = parent_obj
        o.matrix_parent_inverse = parent_obj.matrix_world.inverted()
        return o

    # 기수 — MFE X4120 (⌀50 × 47.5, 전부 검정·옆 통풍구) 와 APC 16x12E 회색, 스피너. 회전축 = prop_nose 의 로컬 Z (= 앞)
    pcyl('nd_mount', 0.029, 0.010, (0, -0.522, -0.001), BLACK, axis='Y', bevel=0.0015)
    pcyl('nd_flange', 0.0235, 0.004, (0, -0.529, -0.001), ANOD, axis='Y', bevel=0.0006)
    pcyl('nd_gap', 0.024, 0.0015, (0, -0.5315, -0.001), BLACK, axis='Y')
    pcyl('nd_bell', 0.025, 0.024, (0, -0.5445, -0.001), ANOD, axis='Y', verts=64, bevel=0.0018)
    for k, yy in enumerate((-0.535, -0.537)):
        pcyl(f'nd_groove{k}', 0.02505, 0.0006, (0, yy, -0.001), BLACK, axis='Y', verts=64)
    for k in range(8):
        a = math.pi / 4 * k + math.pi / 8
        rr_ = 0.0062 if k % 2 else 0.0076
        pcyl(f'nd_hole{k}', 0.0014, 0.0008, (rr_ * math.cos(a), -0.5563, -0.001 + rr_ * math.sin(a)), BLACK, axis='Y', verts=12)
    lettering('nd_label', 'X4120', 0.013, lambda tx, ty, half: Vector((tx, -0.5567, -0.0165 + ty)), m=WHITE)
    nose_motor_vents('nd_vent', -0.548, 0.0248)
    nose_prop(True)

    for sgn in (-1, 1):
        s = 'L' if sgn > 0 else 'R'
        # 뿌리 리브 — 검정 판 (images/12)
        le, c, z, tw = wing_sec(sgn * WROOT)
        loft(f'wd_{s}_rootrib', [wing_ring(sgn * (WROOT + k * 0.0025), le, c, z, twist=tw * TWK) for k in ((0, 1) if sgn > 0 else (1, 0))], BLACK, parent=root)
        y, zz = wing_mid(sgn * WROOT, 0.45)
        for k in (-1, 1):
            screw_x(f'wd_{s}_connscrew{k}', (sgn * (WROOT - 0.0035), y + k * 0.021, zz), -sgn, r=0.0018)
        # 에일러론 서보 덮개 볼트 · 서보 혼 · 연결대 · 에일러론 혼 (images/12·16)
        x = sgn * 0.64
        y, zz = wing_mid(x, 0.50)
        zb_ = wing_bot(x, y)
        for kx in (-1, 1):
            for ky in (-1, 1):
                screw(f'wd_{s}_svscrew{kx}{ky}', (x + kx * 0.021, y + ky * 0.0145, zb_ - 0.0012), r=0.0015, washer=False)
        pbox(f'wd_{s}_svhorn', (0.003, 0.02, 0.002), (x + sgn * 0.006, y + 0.012, zb_ - 0.004), WHITE, bevel=0.0005)
        le, c, _, _ = wing_sec(x)
        yh = le + 0.77 * c
        ail = bpy.data.objects[f'aileron_{s}']
        stick(pbox(f'wd_{s}_ailhorn', (0.0016, 0.012, 0.011), (x + sgn * 0.006, yh, wing_bot(x, yh) - 0.0055), BLACK, bevel=0.0004), ail)
        wire(f'wd_{s}_pushrod', [(x + sgn * 0.006, y + 0.021, zb_ - 0.0045), (x + sgn * 0.006, (y + yh) / 2 + 0.01, (zb_ + wing_bot(x, yh)) / 2 - 0.007),
                                 (x + sgn * 0.006, yh - 0.003, wing_bot(x, yh) - 0.0085)], 0.0007, STEEL, n=6)
        # 어댑터 캐빈 덮개 볼트
        x = sgn * 0.34
        y, zz = wing_mid(x, 0.45)
        for kx in (-1, 1):
            for ky in (-1, 1):
                screw(f'wd_{s}_tmscrew{kx}{ky}', (x + kx * 0.021, y + ky * 0.027, wing_bot(x, y) - 0.0012), r=0.0015, washer=False)
        # 수평꼬리 — 승강타 혼과 연결대 (서보는 뿌리 레일 안, images/18)
        x = sgn * 0.075
        yh = ht_sec(x)[0] + 0.74 * ht_sec(x)[1]
        zl = HT_Z - 0.008
        pbox(f'hd_{s}_svhorn', (0.003, 0.018, 0.002), (x, HT_LE + 0.40 * HT_C + 0.012, zl), WHITE, bevel=0.0005)
        stick(pbox(f'hd_{s}_horn', (0.0016, 0.012, 0.01), (x, yh, zl - 0.001), BLACK, bevel=0.0004), bpy.data.objects[f'elevator_{s}'])
        wire(f'hd_{s}_pushrod', [(x, HT_LE + 0.40 * HT_C + 0.021, zl - 0.001), (x, yh - 0.004, zl - 0.004)], 0.0007, STEEL, n=6)

    # 수직꼬리 — 러더 서보 덮개 볼트·서보 혼 (우면), 결합판 걸쇠
    for ky in (-1, 1):
        for kz in (-1, 1):
            q = vt_side(SVY + ky * 0.021, SVZ + kz * 0.021, -1, 0.0022)
            screw_x(f'td_svscrew{ky}{kz}', tuple(q), -1, r=0.0014)
    q = vt_side(SVY + 0.006, RHZ, -1, 0.0035)
    pbox('td_svhorn', (0.002, 0.018, 0.003), tuple(q), BLACK, bevel=0.0005)
    _, w, zt, zb = fus_at(TAIL_Y)
    for sgn in (-1, 1):
        pbox(f'td_latch{sgn}', (0.007, 0.014, 0.012), (sgn * (w + 0.0025), TAIL_Y + 0.004, (zt + zb) / 2), BLACK, bevel=0.0012)
        screw_x(f'td_latchscrew{sgn}', (sgn * (w + 0.006), TAIL_Y + 0.004, (zt + zb) / 2), sgn, r=0.0016)

    # 해치 걸쇠
    for nm, yy in (('hatch_F_latch', -0.262), ('hatch_R_latch', 0.062)):
        pbox(nm, (0.018, 0.008, 0.003), (0, yy, surf_z(yy) + 0.002), BLACK, bevel=0.0008)

    # 부품 묶음 — 이름 규칙으로 SHADE01 바로 밑 객체를 part_* 밑으로 옮긴다 (빈 노드는 원점·무회전이라 자리는 그대로)
    import re
    PART_RULES = [
        ('wing_L', r'^(wd_L_.*|wing_L|aileron_L|root_band_L|hinge_L\d|servo_L|name|spar_\w+_L|wconn\w*_L|sv_AL|sv_hatch_L|term\w*_L|bay_wing_L|bay_servo_AL)$'),
        ('wing_R', r'^(wd_R_.*|wing_R|aileron_R|root_band_R|hinge_R\d|servo_R|registration|spar_\w+_R|wconn\w*_R|sv_AR|sv_hatch_R|term\w*_R|bay_wing_R|bay_servo_AR)$'),
        ('arm_L', r'^(armd_L.*|arm_L|clamp_1_.*|fold_L.|fold_knob_L.|mount_L.|pod_L.|pod_cap_L.|motor_base_L.|motor_L.|motor_label_L.|motor_cap_L.|rotor_L.|bay_arm_L)$'),
        ('arm_R', r'^(armd_R.*|arm_R|clamp_-1_.*|fold_R.|fold_knob_R.|mount_R.|pod_R.|pod_cap_R.|motor_base_R.|motor_R.|motor_label_R.|motor_cap_R.|rotor_R.|bay_arm_R)$'),
        ('tail', r'^(td_.*|fin_text_.|fuselage_tail|boom_seam|vtail|vtail_top|rudder|rudder_servo_.*|rudder_hinge_.*|htail|tail_\w+|sv_R|bay_tail|bay_tail_fin|bay_servo_R)$'),
        ('htail_L', r'^(hd_L_.*|htail_mid_L|htail_tip_L|elevator_L|ht_root_1|sv_EL|bay_htail_L|bay_servo_EL)$'),
        ('htail_R', r'^(hd_R_.*|htail_mid_R|htail_tip_R|elevator_R|ht_root_-1|sv_ER|bay_htail_R|bay_servo_ER)$'),
        ('nose', r'^(nd_.*|nose_mount|nose_motor|nose_motor_band|esc_.*)$'),
        ('prop', r'^prop_nose$'),
        ('hatch_F', r'^hatch_F.*$'),
        ('hatch_R', r'^hatch_R.*$'),
        ('hatch_B', r'^hatch_B.*$'),
        ('gps', r'^(gps|gps_bracket|top_stub|top_stub_t|bay_gps)$'),
        # 내부 탑재체 — 분해도에서 덩어리째 빠진다 (골조·바닥판·FC 받침판·기수 ESC 는 제자리)
        ('battery', r'^in_battery.*$'),
        ('power', r'^in_power_.*$'),
        ('payload', r'^in_payload_(?!floor).*$'),
        ('fc', r'^in_fc_(?!shelf).*$'),
        ('sdr', r'^in_sdr(_.*)?$'),
    ]
    PART = {}
    for k, _ in PART_RULES:
        e = bpy.data.objects.new(f'part_{k}', None)
        scn.collection.objects.link(e)
        e.parent = root
        PART[k] = e
    for o in list(scn.objects):
        if o.parent is not root or o.name.startswith('part_'):
            continue
        for k, rx in PART_RULES:
            if re.match(rx, o.name):
                o.parent = PART[k]
                break
    for k, e in PART.items():
        if not e.children:
            raise SystemExit(f'part_{k} 이 비었다 — 이름 규칙을 확인하라')

    # 부품 안의 부품 — 분해도에서 부모 덩어리를 따라 나간 뒤 한 번 더 빠진다 (서보·덮개·조종면·모터·프롭·탄소튜브)
    SUB_RULES = []     # (찾을 부모, 이름, 규칙, 붙일 부모 — 없으면 찾을 부모)
    for s_ in ('L', 'R'):
        SUB_RULES += [
            (f'wing_{s_}', f'wsvh_{s_}', rf'^sv_hatch_{s_}$', None),
            (f'wing_{s_}', f'wsvs_{s_}', rf'^wd_{s_}_svscrew.*$', f'wsvh_{s_}'),
            (f'wing_{s_}', f'wsv_{s_}', rf'^(sv_A{s_}|bay_servo_A{s_})$', None),
            (f'wing_{s_}', f'wsvhorn_{s_}', rf'^wd_{s_}_svhorn$', f'wsv_{s_}'),
            (f'wing_{s_}', f'wtermh_{s_}', rf'^term_hatch_{s_}$', None),
            (f'wing_{s_}', f'wterms_{s_}', rf'^wd_{s_}_tmscrew.*$', f'wtermh_{s_}'),
            (f'wing_{s_}', f'wterm_{s_}', rf'^term_{s_}$', None),
            (f'wing_{s_}', f'wail_{s_}', rf'^(aileron_{s_}|hinge_{s_}\d+)$', None),
            (f'wing_{s_}', f'wspar_{s_}', rf'^spar_(main|aux)_{s_}$', None),
            (f'htail_{s_}', f'hsv_{s_}', rf'^(sv_E{s_}|bay_servo_E{s_})$', None),
            (f'htail_{s_}', f'hsvhorn_{s_}', rf'^(hd_{s_}_svhorn|hd_{s_}_clip\d*)$', f'hsv_{s_}'),
            (f'htail_{s_}', f'hel_{s_}', rf'^elevator_{s_}$', None),
        ]
        for fb in ('F', 'B'):
            k_ = s_ + fb
            SUB_RULES += [
                (f'arm_{s_}', f'amot_{k_}', rf'^armd_{k_}_(bell|m\w*)$', None),
                (f'arm_{s_}', f'arot_{k_}', rf'^rotor_{k_}$', f'amot_{k_}'),
                (f'arm_{s_}', f'aesc_{k_}', rf'^armd_{k_}_esc\w*$', None),
            ]
    SUB_RULES += [
        ('tail', 'tsv', r'^(sv_R|rudder_servo_-?\d+|bay_servo_R)$', None),
        ('tail', 'tsvs', r'^(td_svscrew.*|td_svhorn)$', 'tsv'),
        ('tail', 'trud', r'^(rudder|rudder_hinge_-?\d+)$', None),
    ]
    for par, k, rx, under in SUB_RULES:
        P = PART[par]
        e = bpy.data.objects.new(f'part_{k}', None)
        scn.collection.objects.link(e)
        e.parent = PART[under] if under else P
        PART[k] = e
        for o in list(P.children):
            if not o.name.startswith('part_') and re.match(rx, o.name):
                o.parent = e
        if not e.children:
            raise SystemExit(f'part_{k} 이 비었다 — 이름 규칙을 확인하라')
    # 기수 ESC (동체 안) — 따로 옆으로 빠진다
    e = bpy.data.objects.new('part_head', None); scn.collection.objects.link(e); e.parent = root
    for o in list(root.children):
        if o.name == 'in_head_esc':
            o.parent = e

# ── 내보내기 ─────────────────────────────────────────────────────────
bpy.ops.object.select_all(action='SELECT')
bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', use_selection=False,
                          export_yup=True, export_apply=True, export_materials='EXPORT')
print('wrote', OUT)

if PREVIEW:
    for o in scn.objects:
        if o.name.startswith('bay_'):
            o.hide_render = True
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    scn.collection.objects.link(cam)
    cam.data.lens = 55
    cam.location = (-2.3, 2.2, 1.7)
    d = Vector((0, 0, 0.05)) - cam.location
    cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    scn.camera = cam
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    sun.data.energy = 3.5
    sun.rotation_euler = (0.6, 0.3, 0.8)
    scn.collection.objects.link(sun)
    w = bpy.data.worlds.new('w'); scn.world = w
    w.use_nodes = True
    w.node_tree.nodes['Background'].inputs[0].default_value = (0.9, 0.88, 0.89, 1)
    w.node_tree.nodes['Background'].inputs[1].default_value = 0.8
    scn.render.engine = 'CYCLES'
    scn.cycles.samples = 48
    scn.cycles.device = 'CPU'
    scn.render.resolution_x, scn.render.resolution_y = 1400, 900
    scn.render.filepath = PREVIEW
    bpy.ops.render.render(write_still=True)
    # 위에서
    cam.location = (0, 0, 4.2); cam.rotation_euler = (0, 0, 0); cam.data.lens = 50
    scn.render.filepath = PREVIEW.replace('.png', '_top.png')
    bpy.ops.render.render(write_still=True)
