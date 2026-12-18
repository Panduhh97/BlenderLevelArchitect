# ==============================================================================
# ------------------------------------------------------------------------------
# Layout check / spread out, ready parts
# ------------------------------------------------------------------------------
for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o, do_unlink=True)
for _c in list(bpy.data.collections):
    bpy.data.collections.remove(_c)


def _lo_slab(name, sx, sy, z0, z1, x=0.0, y=0.0):
    s_ = addon._TowerMesh()
    addon._soup_box(s_, 0.0, 0.0, z0, sx, sy, z1 - z0, 1)
    o_ = bpy.data.objects.new(name, s_.to_mesh(name))
    bpy.context.scene.collection.objects.link(o_)
    o_.location = (x, y, 0.0)
    return o_


def _lo_kinds():
    return sorted((i_["kind"], i_["thing"]["name"]) for i_ in addon.layout_check(bpy.context)[1])


_lo_slab("Ground", 60, 60, -1.0, 0.0)
_lo_slab("Pond_water", 10, 10, -0.5, 0.2, 15, 0)
_lo_big = _lo_slab("House", 6, 6, 0.0, 4.0, -10, 0)
_lo_slab("Table", 2, 2, 0.0, 1.0, 0, 10)
_lo_slab("Vase", 0.4, 0.4, 1.0, 1.5, 0, 10)
_lo_slab("Chair", 0.5, 0.5, 0.0, 1.0, -10, 0)
check("Layout: a tidy scene (a vase on a table, a chair inside a house) has no problems", _lo_kinds() == [], str(_lo_kinds()))
_lo_air = _lo_slab("Floater", 1, 1, 2.0, 3.0, 0, -10)
_lo_wet = _lo_slab("Barrel", 1, 1, 0.0, 1.0, 15, 0)
_lo_over = _lo_slab("Cart", 3, 3, 0.0, 2.0, -6.5, 0)
_lo_want = [('floating', 'Floater'), ('overlap', 'Cart'), ('water', 'Barrel')]
check("Layout: finds what floats, stands in water and overlaps", _lo_kinds() == _lo_want, str(_lo_kinds()))
_lo_before = [tuple(o_.location) for o_ in (_lo_air, _lo_wet, _lo_over, _lo_big)]
bpy.ops.object.gla_layout_check()
check("Layout: Check selects the offenders and moves nothing", [tuple(o_.location) for o_ in (_lo_air, _lo_wet, _lo_over, _lo_big)] == _lo_before
      and sorted(o_.name for o_ in bpy.context.view_layer.objects if o_.select_get()) == ["Barrel", "Cart", "Floater"])
bpy.ops.object.gla_layout_spread()
check("Layout: Spread Out leaves no problems", _lo_kinds() == [], str(_lo_kinds()))
check("Layout: the floating box only drops, the large house stays, the smaller cart gives way",
      abs(_lo_air.location.z + 2.0) < 0.01 and _lo_air.location.x == _lo_before[0][0] and tuple(_lo_big.location) == _lo_before[3]
      and tuple(_lo_over.location) != _lo_before[2], str([tuple(o_.location) for o_ in (_lo_air, _lo_over)]))

_lo_cur = bpy.context.scene.cursor
_lo_cur.location = (15, 0, 0)
bpy.ops.object.gla_add_part(kind='BRIDGE', angle=0.0)
_lo_br = bpy.context.view_layer.objects.active
_lo_span = list(_lo_br["gla_bridge_spans"])
check("Parts: a bridge added over water reaches from bank to bank", 11.5 < _lo_span[2] - _lo_span[0] < 13.0 and abs(_lo_br.location.x - 15) < 0.3, str(_lo_span))
_lo_block = _lo_slab("Crate", 1, 1, 0.0, 1.0, 8.2, 0)
check("Layout: something in front of a bridge end is reported", ('bridge', 'Crate') in _lo_kinds(), str(_lo_kinds()))
bpy.ops.object.gla_layout_spread()
check("Layout: Spread Out clears the bridge", _lo_kinds() == [], str(_lo_kinds()))
for _i, _k in enumerate(('LANTERN', 'TORII', 'PAGODA', 'COLUMNS')):
    _lo_cur.location = (-20 + 13 * _i, -22, 7)
    bpy.ops.object.gla_add_part(kind=_k)
    _p = bpy.context.view_layer.objects.active
    check("Parts: %s stands on the ground with outward faces and materials" % _k,
          abs(_p.location.z) < 0.01 and abs(min(v.co.z for v in _p.data.vertices)) < 0.01 and len(_p.data.materials) == len(addon.PART_COLOURS))
check("Parts: freshly added parts pass the check", _lo_kinds() == [], str(_lo_kinds()))

for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o, do_unlink=True)
_lo_plan = {"schema": "gla-plan/1", "id": "lo", "type": "compound", "footprint": [[-30, -30], [30, -30], [30, 30], [-30, 30]],
            "children": [{"id": "a", "type": "building", "kind": "house", "transform": {"x": 0, "y": 0}},
                         {"id": "b", "type": "building", "kind": "house", "transform": {"x": 3, "y": 1}}]}
if "schema" in _lo_plan:
    addon.plan_write_to_blend(bpy.context.scene, _lo_plan)
    addon.plan_build(bpy.context, _lo_plan)
_lo_iss = _lo_kinds()
check("Layout: two plan houses on top of each other are one overlap", [k_ for k_, _n in _lo_iss] == ['overlap'], str(_lo_iss))
addon.layout_spread(bpy.context)
_lo_stored = addon.plan_read_from_blend("lo")
addon.plan_build(bpy.context, _lo_stored)
check("Layout: a moved plan house keeps its new place after Build", _lo_kinds() == [], str(_lo_kinds()))

for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o, do_unlink=True)
for _c in list(bpy.data.collections):
    bpy.data.collections.remove(_c)
_lo_slab("Ground", 60, 40, -1.0, 0.0)
_lo_slab("Pond_water", 14, 11, -0.5, 0.12, 8, -1)
_lo_gate = addon.part_create(bpy.context, 'TORII', (11.5, -4.8, 0.0), size=0.8)
addon.layout_spread(bpy.context)
bpy.context.view_layer.update()
_lo_base = [_lo_gate.matrix_world @ v.co for v in _lo_gate.data.vertices if v.co.z < 0.1]
_lo_wetv = [v for v in _lo_base if 1.0 < v.x < 15.0 and -6.5 < v.y < 4.5]
check("Layout: a gate moved out of a pond stands completely dry, not on the water's edge", not _lo_wetv, "%d of %d base vertices wet" % (len(_lo_wetv), len(_lo_base)))
