"""Private, newly generated geometry. Never open an external .blend."""

import os
import sys

import bpy

if not (
    sys.platform == "linux"
    and os.getuid() == 65534
    and os.getcwd() == "/tmp/work"
    and os.uname().release.endswith("-yingtian-lab-suspend")
    and os.path.isfile("/yingtian.pyz")
):
    raise RuntimeError("Only run this script in the disposable test guest")

scene = bpy.context.scene
assert scene.camera and "Cube" in scene.objects
cube = scene.objects["Cube"]
cube.name = "TestBlock"
cube.rotation_euler.z = 0.36
mat = bpy.data.materials.new("Blue")
mat.use_nodes = True
mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = (0.04, 0.23, 0.92, 1)
cube.data.materials.clear()
cube.data.materials.append(mat)
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 2
scene.cycles.use_denoising = False
scene.render.resolution_x = 96
scene.render.resolution_y = 64
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.film_transparent = True
scene.render.filepath = "/tmp/work/render.png"
# Avoid a first-run dialog covering the viewport in our brand-new VM home.
bpy.context.preferences.view.show_splash = False
assert bpy.ops.wm.save_userpref() == {"FINISHED"}
scene.render.engine = "BLENDER_EEVEE"
assert bpy.ops.wm.save_as_mainfile(filepath="/tmp/work/block.blend") == {"FINISHED"}
assert bpy.ops.wm.open_mainfile(filepath="/tmp/work/block.blend", use_scripts=False) == {"FINISHED"}
assert bpy.data.objects["TestBlock"].data.materials[0].name == "Blue"
bpy.context.scene.render.engine = "CYCLES"
print("REOPEN_OK", flush=True)
assert bpy.ops.render.render(write_still=True) == {"FINISHED"}
print("RENDER_OK", flush=True)


# Exercise the publicly generated input as well. Do not resave the block after import.
assert bpy.ops.wm.obj_import(filepath="/tmp/work/cards/studio.obj") == {"FINISHED"}
objects = [o for o in bpy.context.selected_objects if o.type == "MESH"]
assert len(objects) == 61
assert sum(len(o.data.vertices) for o in objects) == 32042
assert sum(len(o.data.polygons) for o in objects) == 33920
materials = {m.name for o in objects for m in o.data.materials}
assert {name.partition(".")[0] for name in materials} == {"Pine", "Jade", "Ivory", "Coral", "Honey", "Blue"}
print("MODEL_OK", flush=True)
