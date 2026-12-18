# ------------------------------------------------------------------------------
# Cave floors: the chamber discs never lie in the plane of the tiles or of each other
# ------------------------------------------------------------------------------
for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o, do_unlink=True)
for _c in list(bpy.data.collections):
    bpy.data.collections.remove(_c)

_cf_keep = (scene.wfc_room_shape, scene.wfc_seed, scene.wfc_random_seed, scene.wfc_height, scene.wfc_elevation_chance)
scene.wfc_room_shape, scene.wfc_seed, scene.wfc_random_seed, scene.wfc_height, scene.wfc_elevation_chance = 'CAVE', 11, False, 1, 0.0
bpy.ops.object.generate_game_blueprint()
_cf_discs = bpy.data.objects.get(addon.ROUND_FLOOR_OBJECT_NAME)
_cf_tops = []
for _p in (_cf_discs.data.polygons if _cf_discs else []):
    _v = [_cf_discs.data.vertices[i].co for i in _p.vertices]
    if _p.normal.z > 0.9:
        _cf_tops.append((min(v.x for v in _v), max(v.x for v in _v), min(v.y for v in _v), max(v.y for v in _v), _p.center.z))
check("Cave floor: there are chamber discs, all below the tile tops", len(_cf_tops) > 3 and all(t[4] < -0.01 for t in _cf_tops), str([round(t[4], 3) for t in _cf_tops]))
_cf_same = [(a, b) for i, a in enumerate(_cf_tops) for b in _cf_tops[i + 1:]
            if a[0] < b[1] - 0.01 and b[0] < a[1] - 0.01 and a[2] < b[3] - 0.01 and b[2] < a[3] - 0.01 and abs(a[4] - b[4]) < 0.01]
check("Cave floor: overlapping discs are never in one plane", not _cf_same, "%d pairs" % len(_cf_same))
scene.wfc_room_shape, scene.wfc_seed, scene.wfc_random_seed, scene.wfc_height, scene.wfc_elevation_chance = _cf_keep
