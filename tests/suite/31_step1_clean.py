# ------------------------------------------------------------------------------
# Step 1 again leaves nothing from the previous layout
# ------------------------------------------------------------------------------
for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o, do_unlink=True)
for _c in list(bpy.data.collections):
    bpy.data.collections.remove(_c)

_s1_built = (addon.WALLS_OBJECT_NAME, addon.WALLS_ROUND_OBJECT_NAME, addon.WINDOWS_OBJECT_NAME,
             addon.STAIRS_OBJECT_NAME, addon.DOORS_OBJECT_NAME, addon.DOORS_ROUND_OBJECT_NAME,
             addon.PROPS_TORCH_OBJECT_NAME, addon.PROPS_DECORATION_OBJECT_NAME, addon.PROPS_LIGHT_NAME_PREFIX)


def _s1_left():
    return sorted(o.name for o in bpy.data.objects if o.name.startswith(_s1_built))


bpy.ops.object.generate_game_blueprint()
for _op in (bpy.ops.object.generate_level_walls, bpy.ops.object.generate_level_stairs,
            bpy.ops.object.generate_level_doors, bpy.ops.object.generate_level_props):
    _op()
check("Step 1 again: there is something from Steps 2-5 to remove", len(_s1_left()) >= 3, str(_s1_left()))
_s1_kept = bpy.data.objects.new("Frozen_Seed1_" + addon.WALLS_OBJECT_NAME, None)
bpy.context.scene.collection.objects.link(_s1_kept)
bpy.ops.object.generate_game_blueprint()
check("Step 1 again: nothing of the old walls, stairs, doors or props stays", not _s1_left(), str(_s1_left()[:5]))
check("Step 1 again: a frozen object stays", bpy.data.objects.get("Frozen_Seed1_" + addon.WALLS_OBJECT_NAME) is not None)
