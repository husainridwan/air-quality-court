import bpy, bmesh, math, sys, os
from mathutils import Vector, Matrix
W = '/home/claude/court/work/'
bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
C = bpy.context.collection

# ---------- materials ----------
def mat(name, tex=None, col=(1, 1, 1), rough=.5, metal=0.):
    m = bpy.data.materials.new(name); m.use_nodes = True
    n = m.node_tree.nodes; b = n['Principled BSDF']
    b.inputs['Base Color'].default_value = (*col, 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if tex:
        i = n.new('ShaderNodeTexImage'); i.image = bpy.data.images.load(W + f'tex/{tex}_Diffuse.jpg')
        mx = n.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'; mx.inputs[0].default_value = 1; mx.inputs[7].default_value = (*col, 1)
        m.node_tree.links.new(i.outputs[0], mx.inputs[6]); m.node_tree.links.new(mx.outputs[2], b.inputs['Base Color'])
    return m
M = dict(
    wood=mat('wood', 'walnut_veneer', (.62, .40, .27), .38),
    dark=mat('dark', 'black_walnut_veneer_02', (.45, .33, .26), .35),
    floor=mat('floor', 'herringbone_parquet', (.75, .62, .5), .35),
    plaster=mat('plaster', None, (.055, .135, .10), .85),
    ceil=mat('ceil', None, (.42, .40, .33), .9),
    carpet=mat('carpet', None, (.05, .16, .115), .95),
    brass=mat('brass', None, (.80, .56, .24), .25, 1.),
    leather=mat('leather', 'brown_leather', (.35, .55, .42), .5),
    marble=mat('marble', 'marble_01', (.9, .88, .84), .3),
)
SCALE = dict(wood=1.4, dark=1.4, floor=2.2, plaster=2, ceil=2, carpet=1, brass=1, leather=.8, marble=1.6)
groups = {'shell': [], 'furn': []}
G = 'shell'

def add(me, m, name='o', smooth=False):
    o = bpy.data.objects.new(name, me); C.objects.link(o)
    me.materials.clear(); me.materials.append(M[m])
    for p in me.polygons: p.use_smooth = smooth
    if G: groups[G].append(o)
    return o

def boxuv(o, along=None):
    """world-scale box projection; wood grain follows the longest edge of each piece"""
    me = o.data; uv = me.uv_layers.get('UVMap') or me.uv_layers.new(name='UVMap')
    k = 1 / SCALE[me.materials[0].name]; d = [max(v.co[i] for v in me.vertices) - min(v.co[i] for v in me.vertices) for i in range(3)]
    seed = (hash(tuple(round(x, 2) for x in o.location)) % 997) / 997
    for p in me.polygons:
        n = p.normal; a = max(range(3), key=lambda i: abs(n[i])); ax = [i for i in range(3) if i != a]
        if d[ax[1]] < d[ax[0]]: ax = ax[::-1]          # ax[1] = longer = v = grain
        for li in p.loop_indices:
            c = me.vertices[me.loops[li].vertex_index].co
            uv.data[li].uv = (c[ax[0]] * k + seed, c[ax[1]] * k + seed * 3)

def box(sx, sy, sz, x, y, z, m, bev=.012, rot=0, seg=1):
    """box resting with its bottom at z"""
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1)
    for v in bm.verts: v.co = Vector((v.co.x * sx, v.co.y * sy, (v.co.z + .5) * sz))
    if bev: bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bev, .45 * min(sx, sy, sz)), segments=seg, affect='EDGES')
    me = bpy.data.meshes.new('b'); bm.to_mesh(me); bm.free()
    o = add(me, m); o.location = (x, y, z); o.rotation_euler.z = rot; boxuv(o); return o

def lathe(prof, x, y, z, m, n=16, name='l'):
    bm = bmesh.new(); rings = []
    for r, h in prof: rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), h)) for i in range(n)])
    for a, b in zip(rings, rings[1:]):
        for i in range(n): bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    bm.faces.new(rings[0][::-1]); bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = add(me, m, name, True); o.location = (x, y, z); boxuv(o); return o

def panel(w, h, x, y, z, m='wood', rot=0, d=.05, fr=.12, inner='wood'):
    """framed raised panel facing local -y, bottom centre at x,y,z"""
    R = Matrix.Rotation(rot, 3, 'Z')
    def L(dx, dy): v = R @ Vector((dx, dy, 0)); return x + v.x, y + v.y
    for dx in (-w / 2 + fr / 2, w / 2 - fr / 2): box(fr, d, h, *L(dx, -d / 2), z, m, .012, rot)
    for dz in (0, h - fr): box(w - 2 * fr, d, fr, *L(0, -d / 2), z + dz, m, .012, rot)
    g = .045
    box(w - 2 * fr - 2 * g, d * .75, h - 2 * fr - 2 * g, *L(0, -d * .37), z + fr + g, inner, .028, rot)
    box(w - .02, .02, h - .02, *L(0, -.005), z + .01, 'dark', 0, rot)

def flat(outline, holes, th, m, M4, name='w'):
    """2D outline with holes, extruded, placed by matrix"""
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '2D'; cu.fill_mode = 'BOTH'; cu.extrude = th / 2; cu.bevel_depth = 0
    for pts in [outline] + holes:
        s = cu.splines.new('POLY'); s.points.add(len(pts) - 1); s.use_cyclic_u = True
        for p, (a, b) in zip(s.points, pts): p.co = (a, b, 0, 1)
    o = bpy.data.objects.new(name, cu); C.objects.link(o)
    me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get())); bpy.data.objects.remove(o)
    me.transform(M4); o = add(me, m); boxuv(o); return o

def arch(cx, sill, w, spring, n=14, grow=0):
    r = w / 2 + grow
    return [(cx - r, sill - grow), (cx + r, sill - grow)] + [(cx + r * math.cos(a), spring + r * math.sin(a)) for a in [math.pi * i / n for i in range(n + 1)]]

def tube(pts, r, m, name='t', cyc=False, res=2):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = r; cu.bevel_resolution = res; cu.use_fill_caps = True
    s = cu.splines.new('POLY'); s.points.add(len(pts) - 1); s.use_cyclic_u = cyc
    for p, c in zip(s.points, pts): p.co = (*c[:3], 1); p.radius = c[3] if len(c) > 3 else 1
    o = bpy.data.objects.new(name, cu); C.objects.link(o)
    me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get())); bpy.data.objects.remove(o)
    o = add(me, m, name, True); boxuv(o); return o

# ---------- shell ----------
X, Y0, Y1, H = 7.5, -14.5, 9.0, 8.6
box(2 * X, Y1 - Y0, .1, 0, (Y0 + Y1) / 2, -.1, 'floor', 0)
box(2 * X, Y1 - Y0, .1, 0, (Y0 + Y1) / 2, H, 'ceil', 0)
WINY = [-9.4, -3.9, 1.6]; WW, SILL, SPR = 2.3, 3.35, 6.1
glass = []
def glassplane(name, cx, sill, w, spring, M4):
    pts = arch(cx, sill, w, spring, 24)
    bm = bmesh.new(); vs = [bm.verts.new((a, b, 0)) for a, b in pts]; f = bm.faces.new(vs)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    uv = me.uv_layers.new(name='UVMap'); top = spring + w / 2
    for p in me.polygons:
        for li in p.loop_indices:
            c = me.vertices[me.loops[li].vertex_index].co; uv.data[li].uv = ((c.x - cx) / w + .5, (c.y - sill) / (top - sill))
    me.transform(M4); o = bpy.data.objects.new(name, me); C.objects.link(o); glass.append(o)
for sd in (-1, 1):
    # local (a,b) -> world (sd*X, a, b)
    M4 = Matrix(((0, 0, sd, sd * (X + .2)), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
    flat([(Y0, 0), (Y1, 0), (Y1, H), (Y0, H)], [arch(c, SILL, WW, SPR) for c in WINY], .4, 'plaster', M4)
    for i, c in enumerate(WINY):
        Mi = Matrix(((0, 0, sd, sd * (X + .02)), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
        flat(arch(c, SILL, WW, SPR, grow=.2), [arch(c, SILL, WW, SPR, grow=-.02)], .14, 'wood', Mi)
        box(.3, WW + .55, .12, sd * (X - .08), c, SILL - .3, 'wood', .03)
        for dy in (-WW / 6, WW / 6): box(.07, .05, SPR + math.sqrt((WW / 2) ** 2 - dy ** 2) - SILL, sd * (X + .16), c + dy, SILL, 'dark', 0)
        for dz in (.95, 1.9, 2.75): box(.06, WW, .05, sd * (X + .16), c, SILL + dz, 'dark', 0)
        glassplane(f'glass{"L" if sd < 0 else "R"}{i}', c, SILL, WW, SPR, Matrix(((0, 0, sd, sd * (X + .24)), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1))))
    # wainscot
    box(.03, Y1 - Y0, 2.7, sd * (X - .015), (Y0 + Y1) / 2, 0, 'dark', 0)
    n = 16; pw = (Y1 - Y0) / n
    for i in range(n): panel(pw - .03, 2.35, sd * X, Y0 + pw * (i + .5), .28, rot=-sd * math.pi / 2)
    box(.12, Y1 - Y0, .28, sd * (X - .05), (Y0 + Y1) / 2, 0, 'dark', .02)
    box(.16, Y1 - Y0, .12, sd * (X - .06), (Y0 + Y1) / 2, 2.63, 'dark', .035)
    # pilasters between windows
    for y in (-12.4, -6.65, -1.15, 4.4):
        box(.2, .62, H - 3.35, sd * (X - .08), y, 2.75, 'wood', .03)
        box(.24, .4, H - 4.2, sd * (X - .09), y, 3.1, 'wood', .02)
        box(.3, .8, .16, sd * (X - .12), y, 2.75, 'dark', .04)
        for k, (a, b) in enumerate(((.30, .72), (.38, .84), (.46, .96))): box(a, b, .1, sd * (X - a / 2 + .02), y, H - .92 + k * .11, 'wood', .03)
    # cornice
    for k, a in enumerate((.18, .30, .44)): box(a, Y1 - Y0, .17, sd * (X - a / 2), (Y0 + Y1) / 2, H - .55 + k * .18, 'wood', .035)
# coffered ceiling
for y in (-12.4, -9.5, -6.65, -3.9, -1.15, 1.6, 4.4, 7.1): box(2 * X, .32, .34, 0, y, H - .34, 'wood', .03)
for x in (-4.5, -1.5, 1.5, 4.5): box(.28, Y1 - Y0, .28, x, (Y0 + Y1) / 2, H - .28, 'wood', .03)
# front wall with lunette
LW, LS, LP = 4.4, 5.0, 5.35
flat([(-X, 0), (X, 0), (X, H), (-X, H)], [arch(0, LS, LW, LP, 24)], .4, 'plaster', Matrix(((1, 0, 0, 0), (0, 0, 1, Y1 + .2), (0, 1, 0, 0), (0, 0, 0, 1))))
flat(arch(0, LS, LW, LP, 24, .26), [arch(0, LS, LW, LP, 24, -.02)], .2, 'wood', Matrix(((1, 0, 0, 0), (0, 0, 1, Y1 - .03), (0, 1, 0, 0), (0, 0, 0, 1))))
for a in range(1, 6):
    t = math.pi * a / 6; box(.06, .06, LW / 2, 0, Y1 + .16, 0, 'dark', 0).matrix_world = Matrix.Translation((0, Y1 + .16, LP)) @ Matrix.Rotation(t - math.pi / 2, 4, 'Y')
tube([(1.0 * math.cos(math.pi * i / 16), Y1 + .16, LP + 1.0 * math.sin(math.pi * i / 16)) for i in range(17)], .035, 'dark')
box(LW, .06, .07, 0, Y1 + .16, LP - .03, 'dark', 0)
glassplane('glassF', 0, LS, LW, LP, Matrix(((1, 0, 0, 0), (0, 0, 1, Y1 + .24), (0, 1, 0, 0), (0, 0, 0, 1))))
for i in range(10):
    x = -X + 1.5 * (i + .5); panel(1.46, 2.0, x, Y1, .3); panel(1.46, 2.2, x, Y1, 2.36)
box(2 * X, .22, .16, 0, Y1 - .1, 4.6, 'dark', .04); box(2 * X, .32, .1, 0, Y1 - .15, 4.75, 'wood', .03)
for k, a in enumerate((.18, .30, .44)): box(2 * X, a, .17, 0, Y1 - a / 2, H - .55 + k * .18, 'wood', .035)
for x in (-3.4, 3.4): box(.7, .2, H - 5.4, x, Y1 - .08, 4.85, 'wood', .03); box(.46, .24, H - 5.8, x, Y1 - .09, 5.05, 'wood', .02)
box(2*X,.03,4.6,0,Y1-.015,0,'dark',0)
# back wall: double doors
box(2 * X, .2, H, 0, Y0 - .1, 0, 'plaster', 0)
for x in (-5.6, -4.1, -2.6, 2.6, 4.1, 5.6): panel(1.46, 2.35, x, Y0, .28, rot=math.pi)
for sd in (-1, 1):
    for z, h in ((.1, 1.2), (1.35, 2.2)): panel(.98, h, sd * .52, Y0 + .04, z, rot=math.pi)
    box(.3, .3, 4.0, sd * 1.25, Y0 + .1, 0, 'wood', .03)
box(3.1, .4, .35, 0, Y0 + .12, 4.0, 'wood', .05)

# ---------- furniture ----------
G = 'furn'
box(2.0, 12.4, .03, 0, -7.0, 0, 'carpet', .008)
# dais and steps
box(10.6, 4.3, .22, 0, 7.0, 0, 'wood', .02); box(9.6, 3.6, .22, 0, 7.3, .22, 'wood', .02)
D = .44
# judge's bench: centre + wings
def desk(w, dep, h, x, y, z, npan):
    box(w - .1, dep - .1, h - .1, x, y, z, 'dark', .01)
    pw = (w - .08) / npan
    for i in range(npan): panel(pw - .03, h - .5, x - w / 2 + .04 + pw * (i + .5), y - dep / 2 + .05, z + .2)
    for s in (-1, 1): panel(dep - .15, h - .5, x + s * (w / 2 - .05), y, z + .2, rot=s * math.pi / 2)
    box(w + .04, dep + .04, .18, x, y, z, 'dark', .03)
    box(w + .06, dep + .06, .1, x, y, z + h - .28, 'wood', .03)
    box(w + .16, dep + .16, .08, x, y, z + h - .18, 'wood', .03); box(w + .26, dep + .26, .09, x, y, z + h - .1, 'dark', .035)
desk(3.5, .95, 1.62, 0, 6.35, D, 3); desk(2.5, .85, 1.22, -3.05, 6.5, D, 2); desk(2.5, .85, 1.22, 3.05, 6.5, D, 2)
for s in (-1, 1):
    box(.24, .3, 1.7, s * 1.78, 5.95, D, 'wood', .03); lathe([(.0, 0), (.13, 0), (.13, .03), (.06, .06), (.05, .1), (.12, .16), (.15, .25), (.12, .34), (.03, .4), (.0, .41)], s * 1.78, 5.95, D + 1.72, 'brass', 20)
# clerk's desk, lower, in front
desk(3.0, .7, 1.0, 0, 4.75, 0, 4)
# canopy behind the chair
for s in (-1, 1):
    box(.62, .62, 1.3, s * 1.65, 8.55, D, 'wood', .03); box(.7, .7, .1, s * 1.65, 8.55, D + 1.3, 'dark', .03)
    prof = [(.24, 0), (.24, .06), (.2, .09), (.22, .14), (.185, .19)] + [(.185 - .03 * i / 8, .2 + 2.0 * i / 8) for i in range(9)] + [(.2, 2.24), (.16, 2.27), (.24, 2.42), (.25, 2.5)]
    lathe(prof, s * 1.65, 8.5, D + 1.4, 'wood', 24)
box(4.1, .72, .2, 0, 8.52, 4.32, 'wood', .03); box(4.3, .82, .12, 0, 8.5, 4.52, 'dark', .04)
ped = [(-2.15, 0), (2.15, 0), (2.15, .1), (0, .78), (-2.15, .1)]
flat(ped, [[(-1.5, .13), (1.5, .13), (0, .60)]], .6, 'wood', Matrix(((1, 0, 0, 0), (0, 0, 1, 8.45), (0, 1, 0, 4.64), (0, 0, 0, 1))))
flat([(-1.55, .1), (1.55, .1), (0, .63)], [], .3, 'dark', Matrix(((1, 0, 0, 0), (0, 0, 1, 8.5), (0, 1, 0, 4.64), (0, 0, 0, 1))))
box(3.0, .05, 2.75, 0, 8.72, D + 1.05, 'leather', .02)
# the bar
bal = [(.045, 0), (.045, .05), (.028, .07), (.024, .12), (.04, .2), (.05, .28), (.036, .38), (.022, .46), (.022, .52), (.034, .55), (.034, .6)]
YB = -1.6
for s in (-1, 1):
    x0, x1 = 1.35, 7.35; L = x1 - x0; cx = s * (x0 + x1) / 2
    box(L, .22, .16, cx, YB, 0, 'dark', .03); box(L, .16, .07, cx, YB, .76, 'wood', .02); box(L, .26, .08, cx, YB, .83, 'dark', .035)
    n = 26
    for i in range(n): lathe(bal, s * (x0 + .22 + (L - .4) * i / (n - 1)), YB, .16, 'wood', 10)
    for px in (x0, x0 + 3, x1 - .1):
        box(.3, .3, 1.02, s * px, YB, 0, 'wood', .025); box(.4, .4, .07, s * px, YB, 1.02, 'dark', .03)
    lathe([(0, 0), (.09, 0), (.09, .02), (.045, .05), (.04, .08), (.1, .14), (.125, .22), (.1, .3), (.03, .345), (0, .35)], s * x0, YB, 1.09, 'brass', 20)
# pews
for r in range(5):
    y = -3.5 - r * 1.75
    for s in (-1, 1):
        x0, x1 = 1.3, 6.9; L = x1 - x0; cx = s * (x0 + x1) / 2
        box(L, .46, .06, cx, y - .3, .44, 'wood', .02); box(L, .06, .4, cx, y - .1, .03, 'dark', 0)
        n = 5; pw = L / n
        box(L, .05, .92, cx, y - .56, .18, 'wood', .01)
        for i in range(n): panel(pw - .03, .82, cx - L / 2 + pw * (i + .5), y - .59, .2, d=.035, fr=.09)
        box(L, .11, .07, cx, y - .57, 1.08, 'dark', .03)
        for xx in (x0, x1):
            pts = [(-.68, 0), (.1, 0), (.1, .5), (.04, .62), (-.2, .66), (-.36, .8), (-.44, 1.16), (-.56, 1.26), (-.68, 1.2)]
            flat(pts, [], .08, 'wood', Matrix(((0, 0, 1, s * xx), (1, 0, 0, y), (0, 1, 0, 0), (0, 0, 0, 1))))
# lecterns + number boards
for s in (-1, 1):
    x, y, rot = s * 4.35, 1.9, -s * math.radians(17)
    R = Matrix.Rotation(rot, 3, 'Z')
    def L(dx, dy): v = R @ Vector((dx, dy, 0)); return x + v.x, y + v.y
    box(2.7, .75, .16, *L(0, 0), 0, 'dark', .03, rot); box(2.5, .55, .95, *L(0, 0), .16, 'dark', .02, rot)
    for i in range(3): panel(.8, .8, *L(-.82 + .82 * i, -.27), .24, rot=rot)
    box(2.72, .78, .09, *L(0, 0), 1.11, 'dark', .035, rot)
    # board: posts, frame, back
    for dx in (-1.22, 1.22):
        box(.13, .13, 2.55, *L(dx, .08), 1.2, 'wood', .025, rot)
        o = lathe([(0, 0), (.07, 0), (.03, .04), (.075, .11), (.05, .18), (0, .2)], *L(dx, .08), 3.75, 'brass', 16)
    box(2.4, .1, .16, *L(0, .08), 3.44, 'wood', .03, rot); box(2.4, .1, .12, *L(0, .08), 1.3, 'wood', .03, rot)
    box(2.34, .05, 2.05, *L(0, .11), 1.41, 'dark', 0, rot)
# scale plinth
lathe([(0, 0), (1.0, 0), (1.0, .1), (.92, .14), (.92, .2), (0, .2)], 0, 1.7, 0, 'marble', 48)
box(1.0, 1.0, .12, 0, 1.7, .2, 'marble', .03); box(.82, .82, .62, 0, 1.7, .32, 'marble', .02); box(.98, .98, .12, 0, 1.7, .94, 'marble', .035)
# bust pedestals
for s in (-1, 1):
    x, y = s * 5.6, 6.7
    box(.72, .72, .15, x, y, 0, 'marble', .03); box(.52, .52, 1.35, x, y, .15, 'marble', .02); box(.68, .68, .12, x, y, 1.5, 'marble', .035)

def join(objs, name):
    for o in objs:
        o.data.transform(o.matrix_world if o.parent else o.matrix_basis); o.matrix_basis = Matrix()
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]; bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active; o.name = name
    uv = o.data.uv_layers.new(name='LM'); o.data.uv_layers.active = uv
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=.0012, area_weight=0, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode='OBJECT'); print(name, len(o.data.polygons), 'polys')
    return o
bpy.context.view_layer.update()
shell = join(groups['shell'], 'shell'); furn = join(groups['furn'], 'furn')

# ---------- moving brass: the scale and the gavel (not baked) ----------
G = None
b0 = lathe([(0, 0), (.42, 0), (.44, .04), (.40, .09), (.30, .12), (.26, .18), (.12, .26), (.09, .34), (.13, .42), (.15, .5), (.10, .6), (.06, .72), (.055, .8)] +
           [(.055 - .012 * i / 5, .8 + 1.55 * i / 5) for i in range(1, 6)] + [(.075, 2.38), (.085, 2.44), (.06, 2.5), (.05, 2.62), (.1, 2.7), (.11, 2.78), (.05, 2.86), (.03, 2.92), (.06, 2.98), (.055, 3.05), (0, 3.12)], 0, 0, 0, 'brass', 40, 's_base')
arm = []
for s in (-1, 1):
    pts = []
    for i in range(25):
        t = i / 24; pts.append((s * 1.62 * t, 0, .10 * math.sin(t * math.pi * 1.5) - .02 * t, 1.6 - 1.05 * t))
    arm.append(tube(pts, .042, 'brass', 'a', res=4))
    # scroll at the tip and brace under the arm
    arm.append(tube([(s * (1.62 + .085 * (1 - i / 30) * math.cos(-math.pi / 2 + i * .42) * 1), 0, -.12 + .085 * (1 - i / 30) - .0 + .085 * (1 - i / 30) * math.sin(math.pi / 2 - i * .42) * .9, .55) for i in range(24)], .034, 'brass', 'a', res=3))
    arm.append(tube([(s * (.08 + .62 * i / 14), 0, -.17 + .19 * (i / 14) ** .6 + .05 * math.sin(i / 14 * math.pi), .8 - .3 * i / 14) for i in range(15)], .03, 'brass', 'a', res=3))
    arm.append(lathe([(0, -.05), (.03, -.04), (.045, 0), (.03, .04), (0, .05)], s * 1.62, 0, -.03, 'brass', 14, 'a'))
arm.append(lathe([(0, -.1), (.08, -.09), (.13, -.04), (.13, .04), (.08, .09), (0, .1)], 0, 0, 0, 'brass', 28, 'a')); arm[-1].rotation_euler.x = math.pi / 2
bpy.context.view_layer.update()
def joinraw(objs, name):
    for o in objs: o.data.transform(o.matrix_basis); o.matrix_basis = Matrix()
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]; bpy.ops.object.join(); o = bpy.context.view_layer.objects.active; o.name = name; return o
beam = joinraw(arm, 's_beam')
pr = .56; drop = 1.42
pan = [lathe([(0, -.17), (.12, -.168), (.3, -.13), (.45, -.06), (.55, .02), (.57, .05), (.585, .05), (.585, .03), (.56, 0), (.46, -.09), (.3, -.155), (.12, -.19), (.03, -.2), (.03, -.24), (0, -.25)][::-1], 0, 0, -drop, 'brass', 48, 'p')]
for k in range(3):
    a = 2 * math.pi * k / 3 + math.pi / 2; q = (.55 * math.cos(a), .55 * math.sin(a), -drop + .04)
    N = 30
    pan.append(tube([(q[0] * t, q[1] * t, -.1 + (q[2] + .1) * t, 1 + .5 * (j % 2)) for j, t in enumerate([i / N for i in range(N + 1)])], .0085, 'brass', 'p', res=1))
pan.append(lathe([(0, 0), (.03, -.01), (.05, -.05), (.03, -.09), (.055, -.11), (0, -.125)][::-1], 0, 0, 0, 'brass', 16, 'p'))
pan = joinraw(pan, 's_pan')
g = [lathe([(0, -.2), (.1, -.2), (.115, -.185), (.115, -.13), (.1, -.115), (.088, -.1), (.095, -.06), (.095, .06), (.088, .1), (.1, .115), (.115, .13), (.115, .185), (.1, .2), (0, .2)], 0, 0, 0, 'wood', 28, 'g'),
     lathe([(0, 0), (.03, 0), (.022, .12), (.024, .3), (.032, .5), (.036, .62), (.022, .7), (.032, .74), (0, .77)], 0, 0, 0, 'wood', 16, 'g'),
     lathe([(.0955, -.03), (.1, -.025), (.1, .025), (.0955, .03)], 0, 0, 0, 'brass', 28, 'g')]
g[1].rotation_euler.x = math.pi / 2; g[1].location = (0, -.05, 0)
g = joinraw(g, 'gavel')
blk = lathe([(0, 0), (.2, 0), (.2, .03), (.18, .05), (.18, .08), (.16, .095), (0, .1)], 0, 0, 0, 'wood', 36, 'block')
ex = [b0, beam, pan, g, blk]
bpy.context.view_layer.update()
bpy.ops.wm.save_as_mainfile(filepath=W + 'room.blend')
print('saved', sum(len(o.data.polygons) for o in bpy.data.objects if o.type == 'MESH'))
