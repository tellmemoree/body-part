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
from mathutils import Matrix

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


def box(name, w, h, d, hexcol, x=0.0, y=0.0, z=0.0, bevel=0.0, tilt=0.0, turn=0.0):
	"""Box of width w (x), height h (y) and depth d (z), centred on (x, y, z). Optional flat bevel.
	tilt turns it about its own x axis (positive lifts its front), turn about its own up axis (radians)."""
	bm = bmesh.new()
	bmesh.ops.create_cube(bm, size=1.0)
	bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts)
	if bevel > 0:
		bmesh.ops.bevel(bm, geom=bm.verts[:] + bm.edges[:], offset=bevel, segments=1, affect="EDGES")
	if tilt:
		bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(-tilt, 3, "X"), verts=bm.verts)
	if turn:
		bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(turn, 3, "Z"), verts=bm.verts)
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


def slab(name, outline, h, hexcol, y=0.0):
	"""Flat piece of height h centred at height y, cut to an outline [(x, z), ...] (Godot x and z, any order around)."""
	bm = bmesh.new()
	lo = [bm.verts.new(_bl(x, y - h / 2, z)) for x, z in outline]
	hi = [bm.verts.new(_bl(x, y + h / 2, z)) for x, z in outline]
	n = len(outline)
	for i in range(n):
		j = (i + 1) % n
		bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
	bm.faces.new(list(reversed(lo)))
	bm.faces.new(hi)
	bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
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


def skin_rubber():
	"""Floor drop of the rubber skin (view.gd mk_item "skin": slab 0.8 x 0.06 x 0.6 at y 0.4).
	A folded pink sheet: fold along the back, one front corner curling up, a small valve."""
	pink, dark = "e060a0", "b04080"
	parts = [
		box("pad", 0.8, 0.06, 0.56, pink, 0, 0.4, 0.02, bevel=0.02),
		box("fold", 0.8, 0.07, 0.08, dark, 0, 0.4, -0.26, bevel=0.03),
		lathe("valve", [(0.045, 0.0), (0.045, 0.025), (0.022, 0.025), (0.022, 0.08), (0.035, 0.08), (0.035, 0.1)], dark, -0.27, 0.43, 0.17, segments=8),
	]
	parts.append(box("flap", 0.22, 0.03, 0.18, pink, 0.28, 0.46, 0.22, bevel=0.01, tilt=0.35))  # curled front corner
	join("skin_rubber", parts)


def skin_stitched():
	"""Floor drop of the stitched skin: a folded sheet of mismatched flesh patches with ragged
	edges, held together by dark X stitches along the seams, and a loose thread over the front edge."""
	thread = "2a1a10"
	top = 0.43  # the pad's top face
	sheet = [(-0.4, -0.24), (-0.1, -0.27), (0.2, -0.25), (0.4, -0.22), (0.39, 0.05), (0.41, 0.28),
		(0.1, 0.3), (-0.2, 0.27), (-0.39, 0.3), (-0.41, 0.0)]
	parts = [
		slab("pad", sheet, 0.06, "b08a6a", 0.4),
		box("fold", 0.8, 0.07, 0.07, "8a6a50", 0, 0.4, -0.25, bevel=0.03),
		slab("patch_a", [(-0.37, -0.2), (-0.05, -0.22), (0.02, 0.05), (-0.08, 0.26), (-0.36, 0.26)], 0.012, "c99878", top + 0.006),
		slab("patch_b", [(0.06, -0.22), (0.37, -0.19), (0.36, 0.02), (0.1, 0.06)], 0.012, "946a50", top + 0.006),
		slab("patch_c", [(0.15, 0.12), (0.31, 0.1), (0.33, 0.24), (0.17, 0.26)], 0.012, "c27a6a", top + 0.006),
	]
	# X stitches along the seams: patch a's right edge and patch b's front edge.
	seams = [((-0.05, -0.22), (0.02, 0.05)), ((0.02, 0.05), (-0.08, 0.26)), ((0.1, 0.06), (0.36, 0.02))]
	for (x0, z0), (x1, z1) in seams:
		for t in (0.2, 0.5, 0.8):
			x, z = x0 + (x1 - x0) * t, z0 + (z1 - z0) * t
			for turn in (0.785, -0.785):
				parts.append(box("stitch", 0.075, 0.016, 0.018, thread, x, top + 0.016, z, turn=turn))
	parts.append(box("thread", 0.018, 0.14, 0.018, thread, -0.07, 0.37, 0.285))  # loose end over the front edge
	join("skin_stitched", parts)


def leg_flesh():
	"""The flesh leg (floor drop in view.gd: box 0.26 x 0.9 x 0.26), shaped from Valerii's leg drawing:
	thigh narrowing to the knee, kneecap in front, calf bulging at the back, thin ankle with the
	ankle bone on the outside, foot to the front with a raised big toe. 1.0 tall, origin on the ground."""
	flesh, shade, vein = "e9a98c", "d4897a", "a86a9a"
	z0 = -0.02  # the leg's axis sits a little behind the centre so the foot reaches forward
	parts = [
		box("foot", 0.2, 0.1, 0.34, flesh, 0, 0.05, 0.08, bevel=0.02),
		box("sole", 0.19, 0.02, 0.33, shade, 0, 0.01, 0.08),
		box("toe", 0.09, 0.07, 0.08, flesh, -0.045, 0.085, 0.235, bevel=0.015),
		lathe("ankle", [(0.075, 0.0), (0.07, 0.12)], flesh, 0, 0.1, z0, segments=8),
		ball("ankle_bone", 0.035, flesh, 0.07, 0.16, z0, detail=1),
		lathe("calf", [(0.07, 0.0), (0.11, 0.12), (0.125, 0.22), (0.11, 0.33), (0.095, 0.4)], flesh, 0, 0.22, z0, segments=10),
		ball("calf_back", 0.08, shade, 0, 0.45, z0 - 0.06, detail=1),
		lathe("knee", [(0.095, 0.0), (0.1, 0.1)], flesh, 0, 0.62, z0, segments=10),
		ball("kneecap", 0.05, flesh, 0, 0.67, z0 + 0.09, detail=1),
		lathe("thigh", [(0.1, 0.0), (0.13, 0.15), (0.145, 0.28)], flesh, 0, 0.72, z0, segments=10),
		# faint veins, half sunk into the surface
		box("vein", 0.008, 0.18, 0.01, vein, 0.03, 0.38, z0 + 0.113),
		box("vein", 0.008, 0.12, 0.01, vein, -0.05, 0.52, z0 + 0.1, turn=0.3),
		box("vein", 0.008, 0.14, 0.01, vein, 0.04, 0.82, z0 + 0.11),
	]
	join("leg_flesh", parts)


MODELS = {"barrel": barrel, "grunt": grunt, "skin_rubber": skin_rubber, "skin_stitched": skin_stitched, "leg_flesh": leg_flesh}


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
