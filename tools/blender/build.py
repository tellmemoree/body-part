# Builds the game's 3D models in Blender and exports each one to assets/models/<name>.glb.
#
#   blender --background --python tools/blender/build.py            # every model
#   blender --background --python tools/blender/build.py -- grunt   # only the ones named
#
# Also runs as plain Python where Blender's `bpy` module is installed: python tools/blender/build.py grunt
#
# Conventions (see README.md): 1 unit = 1 m, origin on the ground at the model's centre,
# the model's front is Godot +Z. All sizes below are written in Godot coordinates
# (x right, y up, z towards the front) and turned into Blender's (z up, front is -Y) by `_bl()`.

import math
import os
import sys

import bpy  # first: bmesh is only importable once bpy is loaded
import bmesh

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "models")


# ---------------- helpers ----------------

def _bl(x, y, z):
	"""Godot position (y up, +Z front) -> Blender position (z up, -Y front)."""
	return (x, -z, y)


def reset():
	bpy.ops.wm.read_factory_settings(use_empty=True)


_mats = {}


def mat(hexcol):
	"""One plain material per colour. Blender stores linear colour; the hex values are sRGB, as in data.gd."""
	if hexcol not in _mats:
		m = bpy.data.materials.new(hexcol)
		m.use_nodes = True
		srgb = [int(hexcol[i:i + 2], 16) / 255 for i in (0, 2, 4)]
		lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
		bsdf = m.node_tree.nodes["Principled BSDF"]
		bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
		bsdf.inputs["Roughness"].default_value = 0.8
		bsdf.inputs["Metallic"].default_value = 0.0
		_mats[hexcol] = m
	return _mats[hexcol]


def _obj(name, bm, hexcol):
	me = bpy.data.meshes.new(name)
	bm.to_mesh(me)
	bm.free()
	me.materials.append(mat(hexcol))
	ob = bpy.data.objects.new(name, me)
	bpy.context.scene.collection.objects.link(ob)
	return ob


def box(name, w, h, d, hexcol, x=0.0, y=0.0, z=0.0, bevel=0.0):
	"""Box of width w (x), height h (y) and depth d (z), centred on (x, y, z). Optional flat bevel."""
	bm = bmesh.new()
	bmesh.ops.create_cube(bm, size=1.0)
	bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts)
	if bevel > 0:
		bmesh.ops.bevel(bm, geom=bm.verts[:] + bm.edges[:], offset=bevel, segments=1, affect="EDGES")
	bmesh.ops.translate(bm, vec=_bl(x, y, z), verts=bm.verts)
	return _obj(name, bm, hexcol)


def ball(name, r, hexcol, x=0.0, y=0.0, z=0.0, detail=2):
	"""Low-poly sphere (icosphere), flat shaded."""
	bm = bmesh.new()
	bmesh.ops.create_icosphere(bm, subdivisions=detail, radius=r)
	bmesh.ops.translate(bm, vec=_bl(x, y, z), verts=bm.verts)
	return _obj(name, bm, hexcol)


def lathe(name, profile, hexcol, x=0.0, y=0.0, z=0.0, segments=16):
	"""Round shape from a side profile: [(radius, height), ...] bottom to top, closed at both ends."""
	bm = bmesh.new()
	rings = []
	for r, h in profile:
		ring = []
		for i in range(segments):
			a = 2 * math.pi * i / segments
			ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), h)))
		rings.append(ring)
	for lo, hi in zip(rings, rings[1:]):
		for i in range(segments):
			j = (i + 1) % segments
			bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
	bm.faces.new(list(reversed(rings[0])))
	bm.faces.new(rings[-1])
	bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
	bmesh.ops.translate(bm, vec=_bl(x, y, z), verts=bm.verts)
	return _obj(name, bm, hexcol)


def join(name, objs):
	"""Merge several objects into one (keeps each part's material)."""
	bpy.ops.object.select_all(action="DESELECT")
	for o in objs:
		o.select_set(True)
	bpy.context.view_layer.objects.active = objs[0]
	bpy.ops.object.join()
	objs[0].name = name
	objs[0].data.name = name
	return objs[0]


def export(name):
	os.makedirs(OUT, exist_ok=True)
	path = os.path.normpath(os.path.join(OUT, name + ".glb"))
	bpy.ops.export_scene.gltf(
		filepath=path, export_format="GLB", export_apply=True, export_yup=True,
		export_cameras=False, export_lights=False, export_animations=False,
	)
	print("built", path)


# ---------------- models ----------------
# Each copies the primitive version in src/view.gd (same size, colours and parts).

def barrel():
	"""mk_prop "barrel": radius ~0.42, 1.1 tall, two dark hoops at y 0.3 and 0.8."""
	body = [(0.37, 0.0), (0.40, 0.15), (0.425, 0.35), (0.435, 0.55), (0.425, 0.75), (0.40, 0.95), (0.37, 1.1)]
	parts = [lathe("barrel", body, "6a4a2a")]
	for hy in (0.3, 0.8):
		r = 0.44
		parts.append(lathe("hoop", [(r, hy - 0.04), (r, hy + 0.04)], "3a3a3a"))
	join("barrel", parts)


def grunt():
	"""mk_enemy "grunt". Arms and legs stay separate objects named after their limb slots
	(D.ENEMY.grunt.limbs: la, ra, ll, rl), so the game can hide a cut-off limb by node name."""
	body, skin, legs = "cc4444", "e9a98c", "40304a"
	join("body", [box("torso", 1.0, 1.0, 0.7, body, 0, 1.2, 0, bevel=0.08), ball("head", 0.3, skin, 0, 2.0, 0)])
	box("la", 0.24, 0.24, 0.9, skin, 0.62, 1.3, 0.35, bevel=0.04)
	box("ra", 0.24, 0.24, 0.9, skin, -0.62, 1.3, 0.35, bevel=0.04)
	box("ll", 0.3, 0.7, 0.3, legs, 0.25, 0.35, 0, bevel=0.04)
	box("rl", 0.3, 0.7, 0.3, legs, -0.25, 0.35, 0, bevel=0.04)


MODELS = {"barrel": barrel, "grunt": grunt}


def main():
	argv = sys.argv
	if "--" in argv:
		names = argv[argv.index("--") + 1:]
	elif "blender" in os.path.basename(argv[0]).lower():
		names = []
	else:
		names = argv[1:]
	names = names or list(MODELS)
	bad = [n for n in names if n not in MODELS]
	if bad:
		print("unknown model(s): %s. Known: %s" % (", ".join(bad), ", ".join(MODELS)))
		sys.exit(1)
	for n in names:
		reset()
		_mats.clear()
		try:
			MODELS[n]()
			export(n)
		except Exception as e:  # a broken model must fail the build, not pass silently
			print("FAILED", n, e)
			sys.exit(1)


main()
