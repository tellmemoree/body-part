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
from mathutils import Vector
pts = [o.matrix_world @ Vector(c) for o in sc.objects if o.type == "MESH" for c in o.bound_box]
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
mid, size = (lo + hi) / 2, max((hi - lo).x, (hi - lo).y, (hi - lo).z)
# from the front right, a little above (the model's front is Blender -Y), far enough to fit it
co.location = mid + Vector((0.55, -0.75, 0.6)).normalized() * size * 3.2
co.rotation_euler = (mid - co.location).to_track_quat("-Z", "Y").to_euler()
sc.camera = co
sun = bpy.data.lights.new("s", "SUN"); sun.energy = 3; so = bpy.data.objects.new("s", sun); sc.collection.objects.link(so)
so.rotation_euler = (math.radians(40), math.radians(10), math.radians(30))
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0.08, 0.08, 0.1, 1); w.node_tree.nodes["Background"].inputs[1].default_value = 0.6
sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"; sc.cycles.samples = 24
sc.render.resolution_x, sc.render.resolution_y = 900, 600
sc.render.filepath = out
bpy.ops.render.render(write_still=True)
