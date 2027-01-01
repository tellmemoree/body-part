# Renders a close-up PNG of one built model, to check details too small to see in the game camera.
#
#   python tools/blender/preview.py assets/models/skin_stitched.glb out.png   (needs the bpy module)
#   blender --background --python tools/blender/preview.py -- assets/models/skin_stitched.glb out.png

import bpy, sys, math
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
src, out = args[0], args[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
sc = bpy.context.scene
cam = bpy.data.cameras.new("c"); co = bpy.data.objects.new("c", cam); sc.collection.objects.link(co)
co.location = (0.75, -1.05, 1.35); co.rotation_euler = (math.radians(52), 0, math.radians(35))
sc.camera = co
sun = bpy.data.lights.new("s", "SUN"); sun.energy = 3; so = bpy.data.objects.new("s", sun); sc.collection.objects.link(so)
so.rotation_euler = (math.radians(40), math.radians(10), math.radians(30))
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0.08, 0.08, 0.1, 1); w.node_tree.nodes["Background"].inputs[1].default_value = 0.6
sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"; sc.cycles.samples = 24
sc.render.resolution_x, sc.render.resolution_y = 900, 600
sc.render.filepath = out
bpy.ops.render.render(write_still=True)
