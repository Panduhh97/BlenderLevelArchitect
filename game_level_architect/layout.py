"""Layout check ("Check Layout" / "Spread Out") and ready parts (bridge, lantern, torii, pagoda, ruined columns)."""

import math
import random
import re

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty

from .common import (
    CASTLE_OBJECT_NAME, CAVE_OBJECT_NAME, HALL_PROPS_OBJECT_NAME, INTERIOR_PROPS_OBJECT_NAME, PROVING_OBJECT_NAME,
    TOWER_OBJECT_NAME, _set_input,
)
from .masonry import _TowerMesh
from .plan_format import (
    PLAN_BUILT_PREFIX, PlanError, _convex_gap, _convex_hull, _plan_key, _point_in_poly, plan_expand_layout, plan_iter,
    plan_list_ids, plan_read_from_blend, plan_resolve, plan_write_to_blend,
)

_LAYOUT_EXPORT_COPY_RE = re.compile(r"(_LOD\d+|[-_]col(only)?(\.\d+)?$|^UCX_)")

# ==============================================================================
# 4b. LAYOUT CHECK ("Check" / "Spread Out") AND READY PARTS
# ------------------------------------------------------------------------------
# The check looks at what is in the scene, however it got there. Every object is
# ground, water, a bridge, a "thing" (something that stands on the ground and can
# be moved) or ignored; `obj["gla_layout"]` = 'ground' | 'water' | 'ignore' |
# 'thing' overrides the guess. Nothing moves unless Spread Out is clicked.
# ==============================================================================
LAYOUT_FLOAT_GAP = 0.15        # metres of air under a thing before it counts as floating
LAYOUT_TOUCH = 0.15            # footprints may intrude this far before it counts as an overlap
LAYOUT_SHORE = 0.3             # dry margin round the base of a thing that is moved
LAYOUT_BRIDGE_CLEAR = 1.5      # free way needed in front of each end of a bridge
_LAYOUT_GROUND_RE = re.compile(r"(^|[^a-z])(terrain|ground|floor|land|teren|tlo|pod)", re.IGNORECASE)
_LAYOUT_WATER_RE = re.compile(r"(water|river|sea_|_sea|lake|pond|voda|jezero|rijeka)", re.IGNORECASE)


def _layout_world_mesh(obj, depsgraph):
    """(vertices, polygons) of the evaluated mesh in world coordinates (the terrain only exists after its Geometry Nodes)."""
    ev = obj.evaluated_get(depsgraph)
    try:
        mesh = ev.to_mesh()
    except RuntimeError:
        return [], []
    mw = ev.matrix_world
    verts = [mw @ v.co for v in mesh.vertices]
    polys = [tuple(p.vertices) for p in mesh.polygons]
    ev.to_mesh_clear()
    return verts, polys


def _layout_name_kind(obj):
    name = obj.name
    if _LAYOUT_WATER_RE.search(name):
        return 'water'
    if _LAYOUT_GROUND_RE.search(name):
        return 'ground'
    return None


def _layout_plan_index(scene):
    """{Built_ collection name: (kind, root_id, path)} for every collection a stored plan has built."""
    index = {}
    for plan_id in plan_list_ids():
        try:
            root, _w = plan_expand_layout(plan_read_from_blend(plan_id))
        except (PlanError, ValueError, KeyError):
            continue
        types = {_plan_key(path): node.get("type") for node, path in plan_iter(root)}
        prefix = PLAN_BUILT_PREFIX + plan_id
        for coll in bpy.data.collections:
            if coll.name != prefix and not coll.name.startswith(prefix + "."):
                continue
            key = coll.name[len(PLAN_BUILT_PREFIX):]
            kind = {"building": 'thing', "terrain": 'ground'}.get(types.get(key), None)
            index[coll.name] = (kind if key in types else 'extra', plan_id, tuple(key.split(".")))
    return index


def layout_collect(context):
    """Sorts the visible scene into {'things': [...], 'ground': [bvh], 'water': [bvh], 'bridges': [spans]}."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    scene = context.scene
    context.view_layer.update()
    deps = context.evaluated_depsgraph_get()
    plans = _layout_plan_index(scene)
    things, ground, water, bridges = {}, [], [], []
    for obj in context.view_layer.objects:
        if obj.type != 'MESH' or not obj.visible_get() or _LAYOUT_EXPORT_COPY_RE.search(obj.name):
            continue
        root = obj
        while root.parent is not None:
            root = root.parent
        entry = next((plans[c.name] for c in obj.users_collection if c.name in plans), None)
        kind = obj.get("gla_layout")
        if "gla_bridge_spans" in obj.keys():
            mw = obj.evaluated_get(deps).matrix_world
            flat = list(obj["gla_bridge_spans"])
            for i in range(0, len(flat) - 4, 5):
                a, b = mw @ Vector((flat[i], flat[i + 1], 0.0)), mw @ Vector((flat[i + 2], flat[i + 3], 0.0))
                bridges.append(((a.x, a.y), (b.x, b.y), flat[i + 4]))
            continue
        if kind is None and entry is not None:
            kind = entry[0]
            if kind == 'extra':                       # water, rivers, merged vegetation beside a terrain
                kind = _layout_name_kind(obj) or 'ignore'
            elif kind is None:                        # fences and roads of compounds and blocks
                kind = 'ignore'
        if kind is None:
            name = obj.name
            if name.startswith("Procedural_Level_"):
                if name.startswith((TOWER_OBJECT_NAME, CASTLE_OBJECT_NAME)):
                    kind = 'thing'
                elif name.startswith((INTERIOR_PROPS_OBJECT_NAME, HALL_PROPS_OBJECT_NAME)):
                    kind = 'ignore'
                else:
                    kind = 'ground'
            elif name.startswith((CAVE_OBJECT_NAME, PROVING_OBJECT_NAME)):
                kind = 'ground'
            elif name.startswith("WG_"):
                kind = _layout_name_kind(obj) or 'ignore'
            else:
                kind = _layout_name_kind(obj)
        if kind == 'ignore':
            continue
        verts, polys = _layout_world_mesh(obj, deps)
        if not verts:
            continue
        if kind is None:                              # a wide flat slab is something to stand on
            size = [max(v[i] for v in verts) - min(v[i] for v in verts) for i in range(3)]
            kind = 'ground' if size[0] * size[1] > 100.0 and size[2] < 0.1 * min(size[0], size[1]) else 'thing'
        if kind in ('ground', 'water'):
            (ground if kind == 'ground' else water).append(BVHTree.FromPolygons(verts, polys))
            continue
        key = entry[2] if entry else (root.name,)
        t = things.get(key)
        if t is None:
            t = things[key] = {"name": ".".join(key), "root": root, "objects": [], "verts": [], "polys": [],
                               "plan": (entry[1], entry[2]) if entry else None}
        base = len(t["verts"])
        t["objects"].append(obj)
        t["verts"].extend(verts)
        t["polys"].extend(tuple(i + base for i in p) for p in polys)
    out = []
    for t in things.values():
        hull = _convex_hull([(v.x, v.y) for v in t["verts"]])
        if len(hull) < 3:
            continue
        zmin, zmax = min(v.z for v in t["verts"]), max(v.z for v in t["verts"])
        low = [(v.x, v.y) for v in t["verts"] if v.z <= zmin + 0.1]
        low = low[::max(1, len(low) // 40)]
        cx, cy = sum(q[0] for q in hull) / len(hull), sum(q[1] for q in hull) / len(hull)
        area = 0.5 * abs(sum(hull[i - 1][0] * hull[i][1] - hull[i][0] * hull[i - 1][1] for i in range(len(hull))))
        t.update(hull=hull, zmin=zmin, zmax=zmax, low=low, centre=(cx, cy), area=area,
                 bvh=BVHTree.FromPolygons(t["verts"], t["polys"]))
        out.append(t)
    return {"things": out, "ground": ground, "water": water, "bridges": bridges}


def _layout_ray(trees, x, y, z):
    """Height of the highest surface of `trees` below (x, y, z), or None."""
    from mathutils import Vector
    best = None
    for tree in trees:
        hit = tree.ray_cast(Vector((x, y, z)), Vector((0.0, 0.0, -1.0)))[0]
        if hit is not None and (best is None or hit.z > best):
            best = hit.z
    return best


def layout_ground_height(scene_data, x, y, top=100000.0):
    """Ground height at (x, y); without any ground object in the scene, the z = 0 plane. None = off the ground."""
    if not scene_data["ground"]:
        return 0.0
    return _layout_ray(scene_data["ground"], x, y, top)


def _layout_wet(data, x, y, bottom):
    level = _layout_ray(data["water"], x, y, 100000.0)
    if level is None or level <= bottom + 0.05:
        return False
    floor = _layout_ray(data["ground"], x, y, 100000.0)
    return floor is None or level > floor + 0.05


def _layout_in_water(data, t, dx=0.0, dy=0.0, dz=0.0):
    if not data["water"]:
        return False
    pts = t["low"] + [t["centre"]]
    wet = sum(_layout_wet(data, x + dx, y + dy, t["zmin"] + dz) for x, y in pts)
    return wet >= max(1, 0.3 * len(pts))


def _layout_touches_water(data, t, dx, dy, dz):
    """Is any part of the base, plus a small shore margin, wet? Stricter than the check: a new place must be fully dry."""
    if not data["water"]:
        return False
    cx, cy = t["centre"]
    pts = [t["centre"]]
    for x, y in t["low"]:
        d = math.hypot(x - cx, y - cy)
        k = 1.0 + LAYOUT_SHORE / d if d > 1e-6 else 1.0
        pts.append((cx + (x - cx) * k, cy + (y - cy) * k))
    return any(_layout_wet(data, x + dx, y + dy, t["zmin"] + dz) for x, y in pts)


def _layout_overlap(a, b, dx=0.0, dy=0.0, dz=0.0):
    """Does thing `a`, shifted by (dx, dy, dz), run into thing `b`? A small thing wholly inside a much larger footprint is
    taken to be furniture or a yard's contents, not a collision."""
    if a["zmin"] + dz >= b["zmax"] - 0.05 or b["zmin"] >= a["zmax"] + dz - 0.05:
        return False
    hull = [(x + dx, y + dy) for x, y in a["hull"]]
    if _convex_gap(hull, b["hull"]) > -LAYOUT_TOUCH:
        return False
    small, large = (hull, b["hull"]) if a["area"] <= b["area"] else (b["hull"], hull)
    if min(a["area"], b["area"]) < 0.25 * max(a["area"], b["area"]) and all(_point_in_poly(q, large) for q in small):
        return False
    return True


def _layout_blocks_bridge(data, t, dx=0.0, dy=0.0, dz=0.0):
    hull = [(x + dx, y + dy) for x, y in t["hull"]]
    for a, b, half in data["bridges"]:
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length < 1e-6:
            continue
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        for p, sign in ((a, -1.0), (b, 1.0)):
            q = (p[0] + sign * ux * LAYOUT_BRIDGE_CLEAR, p[1] + sign * uy * LAYOUT_BRIDGE_CLEAR)
            end = _layout_ray(data["ground"], p[0], p[1], 100000.0) or 0.0
            if t["zmin"] + dz > end + 3.0:            # well above the way
                continue
            apron = [(p[0] - uy * half, p[1] + ux * half), (q[0] - uy * half, q[1] + ux * half),
                     (q[0] + uy * half, q[1] - ux * half), (p[0] + uy * half, p[1] - ux * half)]
            if _convex_gap(hull, apron) <= -LAYOUT_TOUCH:
                return True
        deck = [(a[0] - uy * half, a[1] + ux * half), (b[0] - uy * half, b[1] + ux * half),
                (b[0] + uy * half, b[1] - ux * half), (a[0] + uy * half, a[1] - ux * half)]
        if _convex_gap(hull, deck) <= -LAYOUT_TOUCH and t["zmin"] + dz < t["zmax"]:
            return True
    return False


def _layout_air(data, t):
    """Metres of air under the thing (0 when it rests on the ground or on another thing), None when nothing is below it."""
    trees = data["ground"] + [o["bvh"] for o in data["things"] if o is not t]
    gaps = []
    for x, y in t["low"] + [t["centre"]]:
        z = _layout_ray(trees, x, y, t["zmin"] + 0.3)
        if not data["ground"] and t["zmin"] > -0.3:
            z = max(0.0, z) if z is not None else 0.0
        if z is not None:
            gaps.append(t["zmin"] - z)
    if not gaps:
        # under the surface (sunk) is not floating; over nothing at all is
        above = _layout_ray(data["ground"], t["centre"][0], t["centre"][1], 100000.0)
        return None if above is None else 0.0
    return max(0.0, min(gaps))


def layout_check(context):
    """Returns (data, issues): issues = [{'kind': 'floating'|'water'|'overlap'|'bridge', 'thing', 'other', 'text'}]."""
    data = layout_collect(context)
    issues = []

    def add(kind, t, text, other=None):
        issues.append({"kind": kind, "thing": t, "other": other, "text": text})
    things = sorted(data["things"], key=lambda t: (-t["area"], t["name"]))
    for i, t in enumerate(things):
        air = _layout_air(data, t)
        if air is None:
            add('floating', t, "%s has nothing under it" % t["name"])
        elif air > LAYOUT_FLOAT_GAP:
            add('floating', t, "%s floats %.2f m above its support" % (t["name"], air))
        if _layout_in_water(data, t):
            add('water', t, "%s stands in water" % t["name"])
        if _layout_blocks_bridge(data, t):
            add('bridge', t, "%s blocks a bridge" % t["name"])
        for big in things[:i]:
            if _layout_overlap(t, big):
                add('overlap', t, "%s overlaps %s" % (t["name"], big["name"]), big)
    return data, issues


def _layout_free_spot(data, t):
    """(dx, dy, dz) of the nearest place where the thing stands on the ground, dry, clear of other things and bridges."""
    others = [o for o in data["things"] if o is not t]
    size = math.sqrt(max(t["area"], 0.01))
    step = min(1.0, max(0.25, size * 0.25))
    for i in range(4000):
        r, a = step * 0.7 * i ** 0.5, i * 2.39996323                      # sunflower spiral: nearest first, evenly dense
        dx, dy = r * math.cos(a), r * math.sin(a)
        hs = [layout_ground_height(data, x + dx, y + dy) for x, y in t["low"] + [t["centre"]]]
        if any(h is None for h in hs) or max(hs) - min(hs) > max(1.0, 0.25 * size):
            continue
        dz = min(hs) - t["zmin"]
        if _layout_touches_water(data, t, dx, dy, dz) or _layout_blocks_bridge(data, t, dx, dy, dz):
            continue
        if any(_layout_overlap(t, o, dx, dy, dz) for o in others):
            continue
        return dx, dy, dz
    return None


def _layout_shift(t, dx, dy, dz):
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    t["root"].location += Vector((dx, dy, dz))
    t["verts"] = [v + Vector((dx, dy, dz)) for v in t["verts"]]
    t["hull"] = [(x + dx, y + dy) for x, y in t["hull"]]
    t["low"] = [(x + dx, y + dy) for x, y in t["low"]]
    t["centre"] = (t["centre"][0] + dx, t["centre"][1] + dy)
    t["zmin"] += dz
    t["zmax"] += dz
    t["bvh"] = BVHTree.FromPolygons(t["verts"], t["polys"])


def _layout_keep_in_plan(context, t, dx, dy, dz):
    """Writes the move of a hand-placed plan building into the stored plan, so that Build keeps it. Buildings generated by
    layout rules have no stored node: returns False for those (Freeze the plan first to keep their places)."""
    plan_id, path = t["plan"]
    root = plan_read_from_blend(plan_id)
    resolved = plan_resolve(root)
    for node, node_path in plan_iter(root):
        if node_path != path:
            continue
        prot = math.radians(resolved[path[:-1]]["world"][3]) if len(path) > 1 else 0.0
        c, s_ = math.cos(prot), math.sin(prot)
        tr = dict(node.get("transform") or {})
        tr["x"] = round(float(tr.get("x", 0.0)) + dx * c + dy * s_, 4)
        tr["y"] = round(float(tr.get("y", 0.0)) - dx * s_ + dy * c, 4)
        tr["z"] = round(float(tr.get("z", 0.0)) + dz, 4)
        node["transform"] = tr
        plan_write_to_blend(context.scene, root)
        return True
    return False


def layout_spread(context):
    """Moves only what the check complains about: floating things drop, the rest go to the nearest free spot (large things
    keep their place, smaller ones give way). Returns (moved names, stuck names, names a rebuild would put back)."""
    data, issues = layout_check(context)
    bad = {}
    for issue in issues:
        bad.setdefault(id(issue["thing"]), (issue["thing"], set()))[1].add(issue["kind"])
    moved, stuck, loose = [], [], []
    for t, kinds in sorted(bad.values(), key=lambda v: (-v[0]["area"], v[0]["name"])):
        others = [o for o in data["things"] if o is not t]
        still = (_layout_in_water(data, t) or _layout_blocks_bridge(data, t)
                 or any(_layout_overlap(t, o) for o in others if (-o["area"], o["name"]) < (-t["area"], t["name"])))
        if still:
            spot = _layout_free_spot(data, t)
        else:
            air = _layout_air(data, t)
            if air is not None and air <= LAYOUT_FLOAT_GAP:
                continue                                           # an earlier move already solved it
            spot = None if air is None else (0.0, 0.0, -air)
            if air is None:
                spot = _layout_free_spot(data, t)
        if spot is None:
            stuck.append(t["name"])
            continue
        _layout_shift(t, *spot)
        moved.append(t["name"])
        if t["plan"] and not _layout_keep_in_plan(context, t, *spot):
            loose.append(t["name"])
    context.view_layer.update()
    return moved, stuck, loose


class OBJECT_OT_LayoutCheck(bpy.types.Operator):
    """Report and select things that float, stand in water, overlap each other or block a bridge. Nothing is moved"""
    bl_idname = "object.gla_layout_check"
    bl_label = "Check Layout"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        data, issues = layout_check(context)
        for obj in context.view_layer.objects:
            obj.select_set(False)
        for issue in issues:
            for obj in issue["thing"]["objects"]:
                obj.select_set(True)
            context.view_layer.objects.active = issue["thing"]["objects"][0]
        context.scene["gla_layout_report"] = "\n".join(i["text"] for i in issues) or "No problems found."
        for issue in issues:
            print("Layout: " + issue["text"])
        self.report({'WARNING'} if issues else {'INFO'}, "%d thing%s checked, %d problem%s." % (
            len(data["things"]), "" if len(data["things"]) == 1 else "s", len(issues), "" if len(issues) == 1 else "s"))
        return {'FINISHED'}


class OBJECT_OT_LayoutSpread(bpy.types.Operator):
    """Move the things the check complains about to the nearest free, dry spot on the ground (Undo brings them back)"""
    bl_idname = "object.gla_layout_spread"
    bl_label = "Spread Out"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        moved, stuck, loose = layout_spread(context)
        lines = ["Moved %s" % n for n in moved] + ["No free spot for %s" % n for n in stuck]
        if loose:
            lines.append("Freeze the plan before moving, or Build puts back: %s" % ", ".join(loose))
        context.scene["gla_layout_report"] = "\n".join(lines) or "Nothing to move."
        self.report({'WARNING'} if stuck or loose else {'INFO'}, "Moved %d, no room for %d." % (len(moved), len(stuck)))
        return {'FINISHED'}


# ------------------------------------------------------------------------------
# Ready parts: arched bridge, stone lantern, torii, pagoda, ruined columns. Each
# is one mesh with its origin on the ground; the footprint is its own geometry.
# ------------------------------------------------------------------------------
PART_COLOURS = {"stone": (0.36, 0.35, 0.32), "wood": (0.25, 0.12, 0.06), "red": (0.50, 0.05, 0.03),
                "roof": (0.07, 0.08, 0.09), "wall": (0.70, 0.64, 0.50), "gold": (0.70, 0.48, 0.08), "light": (1.0, 0.62, 0.2)}
_PART_SLOTS = list(PART_COLOURS)
PART_ITEMS = [('BRIDGE', "Arched Bridge", "Red-railed arched bridge; over water it reaches from bank to bank"),
              ('LANTERN', "Stone Lantern", "Stone garden lantern"),
              ('TORII', "Torii Gate", "Red gate with a dark top beam"),
              ('PAGODA', "Pagoda", "Tiered tower with flared roofs"),
              ('COLUMNS', "Ruined Columns", "A broken colonnade with a fallen drum")]


def _part_material(name):
    mat = bpy.data.materials.get("LA_Part_" + name.title())
    if mat is not None:
        return mat
    mat = bpy.data.materials.new("LA_Part_" + name.title())
    mat.use_nodes = True
    rgb = PART_COLOURS[name]
    bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is not None:
        _set_input(bsdf, 'Base Color', (*rgb, 1.0))
        _set_input(bsdf, 'Roughness', 0.85)
        if name == "light":
            _set_input(bsdf, 'Emission Color', (*rgb, 1.0))
            _set_input(bsdf, 'Emission Strength', 3.0)
    mat.diffuse_color = (*rgb, 1.0)
    return mat


def _part_solid(soup, bottom, top, colour):
    """A closed solid between two rings of equal length (counter-clockwise, `bottom` first)."""
    group = len(soup.faces)
    mat = _PART_SLOTS.index(colour)
    n = len(bottom)
    mid = [sum(p[i] for p in bottom + top) / (2 * n) for i in range(3)]

    def face(pts):
        c = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
        uvs = [(p[0] + p[1], p[2]) if abs(pts[0][2] - pts[2][2]) > 1e-6 else (p[0], p[1]) for p in pts]
        soup.poly(group, pts, uvs, [c[i] - mid[i] for i in range(3)], mat)
    for i in range(n):
        face([bottom[i], bottom[(i + 1) % n], top[(i + 1) % n], top[i]])
    face(list(bottom))
    face(list(top))


def _part_box(soup, cx, cy, z0, sx, sy, sz, colour):
    ring = [(cx - sx / 2, cy - sy / 2), (cx + sx / 2, cy - sy / 2), (cx + sx / 2, cy + sy / 2), (cx - sx / 2, cy + sy / 2)]
    _part_solid(soup, [(x, y, z0) for x, y in ring], [(x, y, z0 + sz) for x, y in ring], colour)


def _part_round(soup, cx, cy, z0, z1, r0, r1, sides, colour, turn=0.0, tops=None):
    """Frustum from radius r0 at z0 to r1 at z1; `tops` gives each top vertex its own height (a broken shaft)."""
    ang = [turn + 2 * math.pi * i / sides for i in range(sides)]
    _part_solid(soup, [(cx + r0 * math.cos(a), cy + r0 * math.sin(a), z0) for a in ang],
                [(cx + r1 * math.cos(a), cy + r1 * math.sin(a), tops[i] if tops else z1) for i, a in enumerate(ang)], colour)


def _part_beam(soup, p, q, width, thick, colour, side=0.0):
    """A square-ended beam from p to q, both (x, z) in the bridge's plane, offset sideways by `side`."""
    y0, y1 = side - width / 2, side + width / 2
    _part_solid(soup, [(p[0], y0, p[1]), (q[0], y0, q[1]), (q[0], y1, q[1]), (p[0], y1, p[1])],
                [(p[0], y0, p[1] + thick), (q[0], y0, q[1] + thick), (q[0], y1, q[1] + thick), (p[0], y1, p[1] + thick)], colour)


def _part_bridge(soup, length, width, rise):
    n = max(8, int(length / 0.9))
    pts = [(-length / 2 + length * i / n, 0.04 + rise * math.sin(math.pi * i / n)) for i in range(n + 1)]
    for p, q in zip(pts, pts[1:]):
        _part_beam(soup, p, q, width, 0.16, "wood")
        for side in (-width / 2, width / 2):
            _part_beam(soup, (p[0], p[1] + 0.95), (q[0], q[1] + 0.95), 0.14, 0.12, "red", side)
    for i in sorted(set(range(0, n + 1, 2)) | {n}):
        for side in (-width / 2, width / 2):
            _part_box(soup, pts[i][0], side, pts[i][1], 0.16, 0.16, 1.1, "red")


def _part_lantern(soup, s):
    _part_round(soup, 0, 0, 0.0, 0.25 * s, 0.55 * s, 0.4 * s, 8, "stone")
    _part_round(soup, 0, 0, 0.25 * s, 1.35 * s, 0.18 * s, 0.16 * s, 8, "stone")
    _part_box(soup, 0, 0, 1.35 * s, 0.8 * s, 0.8 * s, 0.15 * s, "stone")
    _part_box(soup, 0, 0, 1.5 * s, 0.45 * s, 0.45 * s, 0.42 * s, "light")
    for x in (-1, 1):
        for y in (-1, 1):
            _part_box(soup, x * 0.24 * s, y * 0.24 * s, 1.5 * s, 0.1 * s, 0.1 * s, 0.42 * s, "stone")
    _part_round(soup, 0, 0, 1.92 * s, 2.4 * s, 0.8 * s, 0.1 * s, 6, "stone")
    _part_round(soup, 0, 0, 2.4 * s, 2.6 * s, 0.12 * s, 0.04 * s, 6, "stone")


def _part_torii(soup, w, h):
    for side in (-1, 1):
        _part_round(soup, side * w / 2, 0, 0.0, h, 0.06 * w, 0.048 * w, 10, "red")
        _part_round(soup, side * w / 2, 0, 0.0, 0.3, 0.09 * w, 0.075 * w, 10, "stone")
    _part_box(soup, 0, 0, h * 0.74, w + 0.7, 0.2, 0.28, "red")
    _part_box(soup, 0, 0, h * 0.74 + 0.28, 0.25, 0.2, h - h * 0.74 - 0.28, "red")
    _part_box(soup, 0, 0, h, w + 1.4, 0.4, 0.3, "red")
    _part_box(soup, 0, 0, h + 0.3, w + 1.9, 0.5, 0.18, "roof")


def _part_pagoda(soup, floors, s):
    q = math.pi / 4
    _part_box(soup, 0, 0, 0.0, s * 1.05, s * 1.05, 0.35, "stone")
    z = 0.35
    for i in range(floors):
        k = max(0.3, 1.0 - i * 0.14)
        body, h = s * k * 0.7, s * 0.5 * k
        _part_box(soup, 0, 0, z, body, body, h, "wall")
        for x in (-1, 1):
            for y in (-1, 1):
                _part_box(soup, x * body / 2, y * body / 2, z, 0.14, 0.14, h, "red")
        z += h
        eave, top = body * 0.98, body * 0.3
        _part_round(soup, 0, 0, z, z + 0.14, eave, eave * 0.96, 4, "roof", q)
        _part_round(soup, 0, 0, z + 0.14, z + 0.14 + s * 0.2 * k, eave * 0.96, top, 4, "roof", q)
        z += 0.14 + s * 0.2 * k - 0.05
    _part_round(soup, 0, 0, z, z + s * 0.4, 0.1, 0.03, 6, "gold")
    for i in range(3):
        _part_round(soup, 0, 0, z + s * 0.08 * (i + 1), z + s * 0.08 * (i + 1) + 0.06, 0.2, 0.2, 8, "gold")


def _part_columns(soup, count, height, seed):
    rng = random.Random(seed)
    r, gap, sides = height * 0.08, height * 0.55, 12
    length = gap * (count - 1)
    _part_box(soup, 0, 0, 0.0, length + 6 * r, 4.5 * r, 0.25, "stone")
    for i in range(count):
        x = -length / 2 + gap * i
        whole = rng.random() < 0.3
        h = height if whole else height * rng.uniform(0.2, 0.75)
        _part_box(soup, x, 0, 0.25, 2.7 * r, 2.7 * r, 0.2, "stone")
        tops = None if whole else [0.45 + h + rng.uniform(-0.6, 0.6) * r for _ in range(sides)]
        _part_round(soup, x, 0, 0.45, 0.45 + h, r, r * 0.86, sides, "stone", tops=tops)
        if whole:
            _part_box(soup, x, 0, 0.45 + h, 2.6 * r, 2.6 * r, 0.22, "stone")
    _part_round(soup, length * rng.uniform(-0.35, 0.35), 4.2 * r, 0.0, height * 0.18, r, r * 0.95, sides, "stone")


def part_create(context, kind, location, angle=0.0, size=1.0, length=10.0, width=2.0, count=5, seed=1, name=None, collection=None):
    """Makes a ready part with its origin at `location` (on the ground). Returns the object."""
    soup = _TowerMesh()
    if kind == 'BRIDGE':
        rise = max(0.5, min(2.2, 0.14 * length))
        _part_bridge(soup, length, width, rise)
    elif kind == 'LANTERN':
        _part_lantern(soup, size)
    elif kind == 'TORII':
        _part_torii(soup, 4.0 * size, 4.5 * size)
    elif kind == 'PAGODA':
        _part_pagoda(soup, max(1, count), 4.0 * size)
    elif kind == 'COLUMNS':
        _part_columns(soup, max(2, count), 5.0 * size, seed)
    else:
        raise ValueError("unknown part %r" % (kind,))
    name = name or "Part_" + kind.title()
    mesh = soup.to_mesh(name)
    for colour in _PART_SLOTS:
        mesh.materials.append(_part_material(colour))
    obj = bpy.data.objects.new(name, mesh)
    (collection or context.scene.collection).objects.link(obj)
    obj.location = location
    obj.rotation_euler = (0.0, 0.0, angle)
    obj["gla_part"] = kind
    if kind == 'BRIDGE':
        obj["gla_bridge_spans"] = [-length / 2, 0.0, length / 2, 0.0, width / 2]
    else:
        obj["gla_layout"] = 'thing'
    return obj


def _part_bank_span(data, x, y, angle, limit=80.0):
    """(centre x, centre y, length) of the crossing through water at (x, y) along `angle`, ending 1 m up each bank; None on land."""
    def wet(px, py):
        return _layout_wet(data, px, py, -1e9)
    if not data["water"] or not wet(x, y):
        return None
    ux, uy = math.cos(angle), math.sin(angle)
    ends = []
    for sign in (-1.0, 1.0):
        d = 0.0
        while d < limit and wet(x + sign * ux * d, y + sign * uy * d):
            d += 0.25
        ends.append(sign * (d + 1.0))
    mid = (ends[0] + ends[1]) / 2.0
    return x + ux * mid, y + uy * mid, ends[1] - ends[0]


class OBJECT_OT_AddPart(bpy.types.Operator):
    """Add a ready part at the 3D cursor, standing on the ground below it"""
    bl_idname = "object.gla_add_part"
    bl_label = "Add Part"
    bl_options = {'REGISTER', 'UNDO'}

    kind: EnumProperty(name="Part", items=PART_ITEMS)
    angle: FloatProperty(name="Angle", default=0.0, subtype='ANGLE')
    size: FloatProperty(name="Size", default=1.0, min=0.25, max=5.0)
    length: FloatProperty(name="Bridge Length", default=10.0, min=3.0, max=200.0)
    width: FloatProperty(name="Bridge Width", default=2.0, min=1.0, max=8.0)
    count: IntProperty(name="Floors / Columns", default=4, min=1, max=20)
    seed: IntProperty(name="Seed", default=1)
    reach_banks: BoolProperty(name="Bridge: bank to bank", default=True,
                              description="Over water, stretch the bridge to reach both banks")

    def execute(self, context):
        data = layout_collect(context)
        x, y, cz = context.scene.cursor.location
        length = self.length
        if self.kind == 'BRIDGE':
            span = _part_bank_span(data, x, y, self.angle) if self.reach_banks else None
            if span:
                x, y, length = span
            ends = [layout_ground_height(data, x + sign * math.cos(self.angle) * length / 2,
                                         y + sign * math.sin(self.angle) * length / 2) for sign in (-1, 1)]
            z = min((h for h in ends if h is not None), default=cz)
        else:
            z = layout_ground_height(data, x, y)
            z = cz if z is None else z
        obj = part_create(context, self.kind, (x, y, z), self.angle, self.size, length, self.width, self.count, self.seed)
        for other in context.view_layer.objects:
            other.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {'FINISHED'}


def _world_bridges(context, w, chunks, coll, chunk_cells):
    """An arched bridge wherever a generated road crosses a river, turned along the road."""
    res, n = w["res"], w["height"].shape[0]
    cx = (n - 1) / 2.0
    n_c = int(math.ceil((n - 1) / float(chunk_cells)))

    def wet(x, y):
        i, j = int(round(x / res + cx)), int(round(y / res + cx))
        return 0 <= i < n and 0 <= j < n and bool(w["river"][j, i])
    count = 0
    for road in w["roads"]:
        pts = road["points"]
        for bx, by, bz in road["bridges"]:
            k = min(range(len(pts)), key=lambda i: math.hypot(pts[i][0] - bx, pts[i][1] - by))
            a, b = pts[max(0, k - 1)], pts[min(len(pts) - 1, k + 1)]
            angle = math.atan2(b[1] - a[1], b[0] - a[0])
            ux, uy = math.cos(angle), math.sin(angle)
            ends = []
            for sign in (-1.0, 1.0):
                d = 0.0
                while d < 60.0 and wet(bx + sign * ux * d, by + sign * uy * d):
                    d += res / 2.0
                ends.append(sign * (d + res / 2.0))
            x, y = bx + ux * sum(ends) / 2.0, by + uy * sum(ends) / 2.0
            ci = min(max(int((x / res + cx) // chunk_cells), 0), n_c - 1)
            cj = min(max(int((y / res + cx) // chunk_cells), 0), n_c - 1)
            cid = "c%d_%d" % (ci, cj)
            count += 1
            obj = part_create(context, 'BRIDGE', (x, y, max(bz, 0.0) + 0.1), angle, length=ends[1] - ends[0], width=5.2,
                              name="WG_%s_Bridge%d" % (cid, count), collection=coll)
            chunks[cid]["objects"].append(obj)
    return count


class VIEW3D_PT_GLALayout(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Game Architect'
    bl_label = "Layout & Parts"
    bl_parent_id = "VIEW3D_PT_GameLevelArchitect"

    def draw(self, context):
        layout = self.layout
        row = layout.row(align=True)
        row.operator("object.gla_layout_check", icon='VIEWZOOM')
        row.operator("object.gla_layout_spread", icon='PIVOT_INDIVIDUAL')
        report = context.scene.get("gla_layout_report")
        if report:
            box = layout.box()
            lines = report.split("\n")
            for line in lines[:8]:
                box.label(text=line)
            if len(lines) > 8:
                box.label(text="... %d more (see the console)" % (len(lines) - 8))
        col = layout.column(align=True)
        col.label(text="Add a part at the 3D cursor:")
        for kind, label, _tip in PART_ITEMS:
            col.operator("object.gla_add_part", text=label).kind = kind


LAYOUT_CLASSES = (OBJECT_OT_LayoutCheck, OBJECT_OT_LayoutSpread, OBJECT_OT_AddPart, VIEW3D_PT_GLALayout)
