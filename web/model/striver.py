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
PANEL = mat('panel', srgb('#f7f7f8'), 0.35)          # 날개 가운데 판 — 광택이 조금 다르다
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
loft('wing_root_L', [wring(x) for x in (0.07, WROOT, 0.3, 0.5)], FOAM, parent=root)
loft('wing_root_R', [wring(x) for x in (-0.5, -0.3, -WROOT, -0.07)], FOAM, parent=root)
for sgn in (-1, 1):
    s = 'L' if sgn > 0 else 'R'
    mid = sorted(sgn * x for x in (0.5, 0.6, 0.7, 0.85, 0.93, 0.95))
    tip = sorted(sgn * x for x in (0.95, 0.975, 1.0, 1.02, 1.035, 1.045, 1.05))
    loft(f'wing_mid_{s}', [wring(x, split_prof(AF, UA, False)) for x in mid], FOAM, parent=root)
    loft(f'wing_tip_{s}', [wring(x) for x in tip], FOAM, parent=root)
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

def chord_line(name, x, u0, u1, m, wid=0.003, n=12):
    """날개 윗면 시위 방향의 가는 선 (판 이음새)."""
    rings = []
    for k in range(n + 1):
        le, c, _, _ = wing_sec(x)
        y = le + (u0 + (u1 - u0) * k / n) * c
        z = wing_top(x, y) + 0.0006
        rings.append([Vector((x - wid / 2, y, z)), Vector((x + wid / 2, y, z)),
                      Vector((x + wid / 2, y, z - 0.0015)), Vector((x - wid / 2, y, z - 0.0015))])
    return loft(name, rings, m, parent=root, smooth=False)

for sgn in (-1, 1):
    s = 'L' if sgn > 0 else 'R'
    # 날개-동체 결합부 검정 띠
    xs = sorted((sgn * 0.100, sgn * 0.116))
    top_only(wing_band(f'root_band_{s}', xs[0], xs[1], BLACK, grow=1.03, n=1))
    # 가운데 판(광택)과 바깥 판 이음새
    xs = sorted((sgn * 0.116, sgn * 0.47))
    wing_band(f'center_panel_{s}', xs[0], xs[1], PANEL, grow=1.004, n=6)
    chord_line(f'panel_seam_{s}', sgn * 0.47, 0.02, 0.98, GROOVE)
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

BAYS = {'head': (-0.525, -0.40), 'battery': (-0.40, -0.155), 'power': (-0.155, -0.05),
        'payload': (-0.05, 0.11), 'fc': (0.11, 0.20)}
# 칸 영역은 동체 곡면을 그대로 따른다 — 그 구간의 동체 단면을 조금 키워 잇는다.
# 화면은 양 끝 단면의 테두리만 선으로 긋고 안을 옅게 칠한다.
for k, (y0, y1) in BAYS.items():
    ys = [y0 + (y1 - y0) * i / 8 for i in range(9)]
    loft(f'bay_{k}', [fus_ring(*fus_at(y), scale=1.03) for y in ys], BAYVOL, parent=root)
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
    # 탑재 — SDR 페이로드 (탑재칸 220×150×110) · 방열 핀 · SMA 단자
    pbox('in_payload_sdr', (0.09, 0.13, 0.045), (0, 0.03, -0.022), ALU, bevel=0.003)
    for k in range(8):
        pbox(f'in_payload_fin{k}', (0.082, 0.0028, 0.005), (0, -0.02 + k * 0.014, 0.0025), ALU, bevel=0.0006)
    for k in range(3):
        pcyl(f'in_payload_port{k}', 0.0035, 0.009, (-0.025 + k * 0.025, -0.039, -0.018), GOLD, axis='Y', verts=16)
        pcyl(f'in_payload_nut{k}', 0.0045, 0.003, (-0.025 + k * 0.025, -0.0365, -0.018), STEEL, axis='Y', verts=6)
        wire(f'in_payload_coax{k}', [(-0.025 + k * 0.025, -0.043, -0.018), (-0.03 + k * 0.03, -0.05, -0.006),
                                     (-0.04 + k * 0.04, -0.03, 0.012), (-0.045 + k * 0.045, 0.02, 0.018)], 0.0016, WK)
    # FC — Pixhawk 6C Mini (54×39×18) · 커넥터 · RP4TD-M 수신기 · 배전판에서 오는 CAN 선
    # 실기 사진(2026-11-19): 검정 몸체·흰 글씨·앞을 가리키는 흰 삼각형, 폼 받침 위 검정 벨크로 패드.
    # 앞쪽 끝에 GPS1·POWER·TELEM·CAN 흰 단자, 뒤쪽 끝에 서보 핀 헤더와 서보선 다발.
    FY = 0.15
    WY = mat('wire_yellow', srgb('#e2b520'), 0.45)
    FABRIC = mat('velcro_white', srgb('#e6e7e8'), 0.95)
    pbox('in_fc_shelf', (0.064, 0.082, 0.022), (0, FY, -0.034), FOAM, bevel=0.002)
    pbox('in_fc_pad', (0.06, 0.078, 0.002), (0, FY, -0.022), RUBBER, bevel=0.0005)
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
        wire(f'in_fc_can{nm}', [(0.02 + dx, -0.072, -0.03), (0.046 + dx, -0.02, -0.05), (0.05 + dx, 0.08, -0.048),
                                (0.008 + dx, FY - 0.04, -0.012), (0.004 + dx, FY - 0.031, -0.012)], 0.0011, m_)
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
        wire(f'in_fc_ribbon{k}', [(0.019, FY + 0.012, -0.010 + dz), (0.04, FY - 0.01, -0.004 + dz), (0.06, 0.06, 0.004 + dz),
                                  (0.062, 0.0, 0.004 + dz), (0.055, -0.05, -0.012 + dz)], 0.0007, mat(f'wire_rb{k}', srgb(h), 0.45), n=6)
    # TELEM1 — 검정 피복선과 흰 이름표 (ELRS 수신기로)
    wire('in_fc_telem1', [(-0.01, FY - 0.03, -0.012), (-0.02, FY - 0.045, -0.006), (-0.04, 0.08, -0.016), (-0.05, 0.0, -0.035)], 0.0018, WK)
    pbox('in_fc_tag_telem1', (0.0008, 0.024, 0.011), (-0.03, FY - 0.055, -0.006), WHITE, bevel=0.0003)
    lettering('in_fc_tag_telem1_t', 'TELEM 1', 0.02, lambda tx, ty, half: Vector((-0.0305, FY - 0.055 - tx, -0.006 + ty)), m=INK)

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
        ('wing_L', r'^(wd_L_.*|wing_root_L|wing_mid_L|wing_tip_L|aileron_L|root_band_L|center_panel_L|panel_seam_L|hinge_L\d|servo_L|name|spar_\w+_L|wconn\w*_L|sv_AL|sv_hatch_L|term\w*_L|bay_wing_L|bay_servo_AL)$'),
        ('wing_R', r'^(wd_R_.*|wing_root_R|wing_mid_R|wing_tip_R|aileron_R|root_band_R|center_panel_R|panel_seam_R|hinge_R\d|servo_R|registration|spar_\w+_R|wconn\w*_R|sv_AR|sv_hatch_R|term\w*_R|bay_wing_R|bay_servo_AR)$'),
        ('arm_L', r'^(armd_L.*|arm_L|clamp_1_.*|fold_L.|fold_knob_L.|mount_L.|pod_L.|pod_cap_L.|motor_base_L.|motor_L.|motor_label_L.|motor_cap_L.|rotor_L.|bay_arm_L)$'),
        ('arm_R', r'^(armd_R.*|arm_R|clamp_-1_.*|fold_R.|fold_knob_R.|mount_R.|pod_R.|pod_cap_R.|motor_base_R.|motor_R.|motor_label_R.|motor_cap_R.|rotor_R.|bay_arm_R)$'),
        ('tail', r'^(td_.*|fin_text_.|fuselage_tail|boom_seam|vtail|vtail_top|rudder|rudder_servo_.*|rudder_hinge_.*|htail|tail_\w+|sv_R|bay_tail|bay_tail_fin|bay_servo_R)$'),
        ('htail_L', r'^(hd_L_.*|htail_mid_L|htail_tip_L|elevator_L|ht_root_1|sv_EL|bay_htail_L|bay_servo_EL)$'),
        ('htail_R', r'^(hd_R_.*|htail_mid_R|htail_tip_R|elevator_R|ht_root_-1|sv_ER|bay_htail_R|bay_servo_ER)$'),
        ('nose', r'^(nd_.*|nose_mount|nose_motor|nose_motor_band|esc_.*)$'),
        ('prop', r'^prop_nose$'),
        ('hatch_F', r'^hatch_F.*$'),
        ('hatch_R', r'^hatch_R.*$'),
        ('gps', r'^(gps|gps_bracket|top_stub|top_stub_t|bay_gps)$'),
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
