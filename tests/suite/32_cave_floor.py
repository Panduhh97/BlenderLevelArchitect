# ------------------------------------------------------------------------------
# Cave floors: the chambers add floor only where there is no tile
# ------------------------------------------------------------------------------
for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o, do_unlink=True)
for _c in list(bpy.data.collections):
    bpy.data.collections.remove(_c)

_cf_keep = (scene.wfc_room_shape, scene.wfc_seed, scene.wfc_random_seed, scene.wfc_height, scene.wfc_elevation_chance)
scene.wfc_room_shape, scene.wfc_seed, scene.wfc_random_seed, scene.wfc_height, scene.wfc_elevation_chance = 'CAVE', 11, False, 1, 0.0
bpy.ops.object.generate_game_blueprint()
_cf_discs = bpy.data.objects.get(addon.ROUND_FLOOR_OBJECT_NAME)
_cf_bp = bpy.data.objects[addon.BLUEPRINT_OBJECT_NAME]
_cf_tiles = {(round(v.co.x / scene.wfc_tile_size), round(v.co.y / scene.wfc_tile_size)) for v in _cf_bp.data.vertices}
_cf_cells = []
for _p in (_cf_discs.data.polygons if _cf_discs else []):
    _cf_cells.append((round(_p.center.x / scene.wfc_tile_size), round(_p.center.y / scene.wfc_tile_size)))
check("Cave floor: the chambers have a rim, none of it over a tile", len(_cf_cells) > 3 and not set(_cf_cells) & _cf_tiles, "%d faces, %d over tiles" % (len(_cf_cells), len(set(_cf_cells) & _cf_tiles)))
check("Cave floor: no two rim faces in one cell", len(_cf_cells) == len(set(_cf_cells)))
scene.wfc_room_shape, scene.wfc_seed, scene.wfc_random_seed, scene.wfc_height, scene.wfc_elevation_chance = _cf_keep
