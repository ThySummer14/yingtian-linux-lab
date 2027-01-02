"""A real Blender UI context and material preview under software Wayland."""

import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import bpy
import gpu

if not (
    sys.platform == "linux"
    and os.getuid() == 65534
    and os.getcwd() == "/tmp/work"
    and os.uname().release.endswith("-yingtian-lab-suspend")
    and os.path.isfile("/yingtian.pyz")
):
    raise RuntimeError("Only run this script in the disposable test guest")
sys.path.insert(0, "/")
import art

assert not bpy.app.background
print("ADAPTER", gpu.platform.backend_type_get(), gpu.platform.renderer_get(), flush=True)
assert "llvmpipe" in gpu.platform.renderer_get().lower()
assert gpu.platform.backend_type_get() == os.environ["BACKEND"]

area = next(a for a in bpy.context.screen.areas if a.type == "VIEW_3D")
space = area.spaces.active
space.overlay.show_overlays = False
space.region_3d.view_perspective = "ORTHO"
space.region_3d.view_rotation = (1, 0, 0, 0)
space.region_3d.view_location = (0, 0, 0)
space.region_3d.view_distance = 6.8
bpy.context.scene.render.engine = "BLENDER_EEVEE"
bpy.context.scene.view_settings.view_transform = "Standard"
space.shading.type = "MATERIAL"
space.shading.use_scene_world = False
space.show_gizmo = False
obj = bpy.data.objects["TestBlock"]
obj.scale = (1.55, 0.63, 0.8)
mat = obj.data.materials[0]
tree = mat.node_tree
tree.nodes.clear()
target = tree.nodes.new("ShaderNodeOutputMaterial")
target.is_active_output = True
material = tree.nodes.new("ShaderNodeEmission")
tree.links.new(material.outputs["Emission"], target.inputs["Surface"])
count = 0
observations = 0


def show():
    channel, vertical = art.SEQUENCE[count]
    obj.rotation_euler.z = math.pi * 0.5 if vertical else 0.0
    tint = tuple(float(channel == c) for c in range(3)) + (1.0,)
    material.inputs["Color"].default_value = tint
    mat.diffuse_color = tint
    obj.update_tag()
    bpy.context.view_layer.update()
    area.tag_redraw()


def compositor(crop):
    # Read the guest compositor output independently, without tracing the
    # screenshot client into the Blender log. Both images die with the VM.
    env = dict(os.environ)
    env.pop("WAYLAND_DEBUG", None)
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(
            ["/usr/bin/weston-screenshooter"], cwd=folder, env=env, capture_output=True, timeout=8, check=True
        )
        (image,) = Path(folder).glob("*.png")
        return subprocess.check_output(
            ["/usr/bin/magick", str(image), "-crop", crop, "+repage", "-depth", "8", "rgba:-"]
        )


def step():
    global count, observations
    observations += 1
    region = next(region for region in area.regions if region.type == "WINDOW")
    win = bpy.context.window
    x = (region.x + region.width // 2) - art.SIDE // 2
    y = win.height - (region.y + region.height // 2) - art.SIDE // 2
    with bpy.context.temp_override(window=win, area=area, region=region):
        assert bpy.ops.screen.screenshot(filepath="/tmp/work/frame.png", check_existing=False) == {"FINISHED"}
    crop = f"{art.SIDE}x{art.SIDE}+{x}+{y}"
    buf = subprocess.check_output(
        ["/usr/bin/magick", "/tmp/work/frame.png", "-crop", crop, "+repage", "-depth", "8", "rgba:-"]
    )
    assert (win.width, win.height) == (960, 640)
    if art.matches(buf, count) and art.matches(compositor(crop), count):
        print("COMPOSED_OK", flush=True)
        with open(f"/tmp/work/view{count}.rgba", "xb") as f:
            f.write(buf)
        count += 1
        observations = 0
    if count == len(art.SEQUENCE) or observations >= 6:
        bpy.ops.wm.quit_blender()
        return None
    if not observations:
        show()
    return 1.0


show()
bpy.app.timers.register(step, first_interval=2.0)
