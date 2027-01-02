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


def tube(name, points, r, hexcol, sides=6):
	"""Round bar of radius r along a path of Godot points [(x, y, z), ...], closed at both ends."""
	from mathutils import Vector
	pts = [Vector(_bl(*p)) for p in points]
	bm = bmesh.new()
	rings = []
	n = None
	for i, p in enumerate(pts):
		t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
		if n is None:  # first ring: any side vector; after that carry it along so the bar doesn't twist
			n = t.cross(Vector((0, 0, 1))) if abs(t.z) < 0.9 else t.cross(Vector((1, 0, 0)))
		n = (n - t * n.dot(t)).normalized()
		b = t.cross(n)
		rings.append([bm.verts.new(p + (n * math.cos(2 * math.pi * k / sides) + b * math.sin(2 * math.pi * k / sides)) * r) for k in range(sides)])
	for lo, hi in zip(rings, rings[1:]):
		for k in range(sides):
			j = (k + 1) % sides
			bm.faces.new((lo[k], lo[j], hi[j], hi[k]))
	bm.faces.new(list(reversed(rings[0])))
	bm.faces.new(rings[-1])
	bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
	return _obj(name, bm, hexcol)


def point_along(ob, godot_dir):
	"""Turns a lathe-built part (its axis points up) to point along a Godot direction, about its own base."""
	from mathutils import Vector
	rot = Vector((0, 0, 1)).rotation_difference(Vector(_bl(*godot_dir)).normalized()).to_matrix().to_4x4()
	ob.data.transform(rot)
	return ob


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
	"""Floor drop of the stitched skin: a folded sheet split into flesh patches by two straight seams,
	plus a small square patch, all held by dark X stitches, with a loose thread over the front edge."""
	thread, seam = "2a1a10", "6a4430"
	top = 0.43  # the pad's top face
	parts = [
		box("pad", 0.8, 0.06, 0.56, "b08a6a", 0, 0.4, 0.02, bevel=0.02),
		box("fold", 0.8, 0.07, 0.08, "8a6a50", 0, 0.4, -0.26, bevel=0.03),
		box("patch_a", 0.36, 0.012, 0.25, "c99878", -0.2, top + 0.006, 0.145, bevel=0.004),
		box("patch_b", 0.36, 0.012, 0.22, "946a50", 0.2, top + 0.006, -0.12, bevel=0.004),
		box("patch_c", 0.16, 0.014, 0.16, "c27a6a", 0.22, top + 0.007, 0.16, bevel=0.004),
		box("seam_x", 0.018, 0.008, 0.5, seam, 0, top + 0.004, 0.02),   # seam running front to back
		box("seam_z", 0.76, 0.008, 0.018, seam, 0, top + 0.004, 0.01),  # seam running left to right
	]
	stitches = [(0.0, z) for z in (-0.18, -0.09, 0.11, 0.2)]     # along seam_x, skipping the crossing
	stitches += [(x, 0.01) for x in (-0.31, -0.2, -0.09, 0.09, 0.2, 0.31)]  # along seam_z
	stitches += [(0.22 + dx, 0.16 + dz) for dx, dz in ((-0.08, 0.0), (0.08, 0.0), (0.0, 0.08), (0.0, -0.08))]  # round patch_c
	for x, z in stitches:
		for turn in (0.785, -0.785):
			parts.append(box("stitch", 0.07, 0.014, 0.016, thread, x, top + 0.018, z, turn=turn))
	parts.append(box("thread", 0.016, 0.14, 0.016, thread, -0.09, 0.37, 0.3))  # loose end over the front edge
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


def hand_chainsaw():
	"""The chainsaw hand (worn in view.gd: box 0.14 x 0.32 x 1.1 reaching forward). Wrist socket at the
	back, yellow motor housing with a carry handle, long guide bar to the front with dark teeth along
	its top and bottom edges. 1.1 long overall, centred 0.5 above the origin like the other drops."""
	yellow, dark, grey = "d0d040", "2a2a2a", "8a94a0"
	y = 0.5
	parts = [
		box("socket", 0.12, 0.16, 0.08, grey, 0, y, -0.51, bevel=0.02),
		box("housing", 0.14, 0.32, 0.3, yellow, 0, y, -0.32, bevel=0.02),
		box("handle", 0.04, 0.04, 0.2, dark, 0, y + 0.22, -0.32),
		box("handle_post", 0.04, 0.06, 0.04, dark, 0, y + 0.18, -0.41),
		box("handle_post", 0.04, 0.06, 0.04, dark, 0, y + 0.18, -0.23),
		box("bar", 0.05, 0.15, 0.72, yellow, 0, y, 0.19, bevel=0.03),
	]
	z = -0.12
	while z <= 0.5:
		for ty in (y + 0.085, y - 0.085):  # teeth along the top and bottom edges of the bar
			parts.append(box("tooth", 0.06, 0.03, 0.03, dark, 0, ty, z, tilt=0.785))
		z += 0.07
	join("hand_chainsaw", parts)


def leg_robot():
	"""The robot leg (worn: box 0.28 x 1 x 0.28 in 5fb4e0). Hip mount, armoured thigh, grey knee joint,
	piston down the back, shin plate, ankle joint and a wide foot plate reaching forward (0.45 long,
	a guess: the game's leg has no foot). 1.0 tall, origin on the ground."""
	blue, dark, grey = "5fb4e0", "3a8ab8", "8a94a0"
	parts = [
		box("hip", 0.28, 0.12, 0.28, dark, 0, 0.94, 0, bevel=0.02),
		box("thigh", 0.24, 0.22, 0.24, blue, 0, 0.77, 0, bevel=0.02),
		ball("knee", 0.09, grey, 0, 0.62, 0, detail=1),
		box("piston", 0.04, 0.3, 0.04, grey, 0, 0.6, -0.14),
		box("shin", 0.18, 0.32, 0.18, blue, 0, 0.4, 0, bevel=0.02),
		ball("ankle", 0.06, grey, 0, 0.19, 0, detail=1),
		box("foot", 0.28, 0.1, 0.45, dark, 0, 0.05, 0.08, bevel=0.02),
		box("toe", 0.28, 0.06, 0.08, blue, 0, 0.11, 0.26, bevel=0.01),
	]
	join("leg_robot", parts)


def leg_wheel():
	"""The wheel leg (worn: wheel r 0.32, 0.14 wide, on a 0.1 post up to 1.0). Hip cap, post with clamp
	ring, fork, axle, grey hub and a dark tyre with tread blocks. 1.0 tall, origin on the ground."""
	tyre, grey, post = "303038", "b0b8c0", "555555"
	cy = 0.325  # tread blocks reach 0.325 out, so the tyre just touches the ground
	parts = []
	for name, prof, col in (("tyre", [(0.3, -0.07), (0.3, 0.07)], tyre), ("hub", [(0.18, -0.075), (0.18, 0.075)], grey)):
		o = lathe(name, prof, col, segments=16)
		o.data.transform(Matrix.Rotation(math.pi / 2, 4, "Y"))  # axle along x, like the game's wheel
		o.data.transform(Matrix.Translation(_bl(0, cy, 0)))
		parts.append(o)
	for i in range(12):  # tread blocks round the rim
		a = 2 * math.pi * i / 12
		parts.append(box("tread", 0.15, 0.03, 0.07, tyre, 0, cy + 0.31 * math.sin(a), 0.31 * math.cos(a), tilt=-a))
	parts += [
		box("axle", 0.24, 0.04, 0.04, post, 0, cy, 0),
		box("fork", 0.03, 0.36, 0.06, post, 0.105, 0.5, 0),
		box("fork", 0.03, 0.36, 0.06, post, -0.105, 0.5, 0),
		box("fork_top", 0.24, 0.04, 0.08, post, 0, 0.68, 0),
		box("post", 0.1, 0.28, 0.1, post, 0, 0.82, 0),
		box("clamp", 0.13, 0.04, 0.13, grey, 0, 0.8, 0),
		box("cap", 0.16, 0.04, 0.16, grey, 0, 0.98, 0, bevel=0.01),
	]
	join("leg_wheel", parts)


def hand_fist():
	"""The robot fist (worn in view.gd: box 0.5 x 0.5 x 0.55). Wrist socket and grey cuff at the back,
	a big blue block, four chunky fingers stacked down the front (the knuckle face) with light knuckle
	bumps and a darker thumb on the outer side. 0.55 long overall, centred 0.5 above the origin."""
	blue, dark, light, grey = "5fb4e0", "3a8ab8", "88c8ec", "8a94a0"
	y = 0.5
	parts = [
		box("socket", 0.12, 0.16, 0.05, grey, 0, y, -0.25, bevel=0.015),
		box("cuff", 0.28, 0.28, 0.11, grey, 0, y, -0.17, bevel=0.02),
		box("block", 0.5, 0.5, 0.3, blue, 0, y, 0.035, bevel=0.03),
		box("thumb", 0.05, 0.1, 0.26, dark, 0.27, y - 0.14, 0.02, bevel=0.015),
	]
	for fy in (0.18, 0.06, -0.06, -0.18):
		parts.append(box("finger", 0.44, 0.11, 0.09, blue, 0, y + fy, 0.23, bevel=0.03))
		parts.append(box("knuckle", 0.04, 0.08, 0.07, light, 0.25, y + fy, 0.2, bevel=0.01))
	join("hand_fist", parts)


def hand_hook():
	"""The hook hand (worn: cone r 0.08, 0.7 long). Socket and round silver cuff at the back, a thin
	shank, then a J hook curling down and back to a pointed tip. 0.7 long, the cuff
	0.16 across; the curl's 0.3 height is a guess (the game's hook is a plain cone). Centred 0.5 up."""
	silver, dark = "c9c9d6", "9a9aaa"
	y, wire, R = 0.5, 0.025, 0.125
	cz, cy = 0.2, y + wire - 0.15  # curl centre: outer edge 0.15 from it, top level with the shank's top
	parts = []
	for name, prof, col, z in (("socket", [(0.05, -0.015), (0.05, 0.015)], dark, -0.335),
			("cuff", [(0.08, -0.06), (0.08, 0.06)], dark, -0.26), ("collar", [(0.05, -0.01), (0.05, 0.01)], silver, -0.19)):
		o = lathe(name, prof, col, segments=12)
		o.data.transform(Matrix.Rotation(math.pi / 2, 4, "X"))  # axis along the arm
		o.data.transform(Matrix.Translation(_bl(0, y, z)))
		parts.append(o)
	path = [(0, y, -0.19), (0, y, 0.0), (0, y, cz)]
	for i in range(1, 15):  # from the top of the curl, over the front and round the bottom, back up
		a = math.radians(90 - 250 * i / 14)
		path.append((0, cy + (R + wire - 0.025) * math.sin(a), cz + (R + wire - 0.025) * math.cos(a)))
	parts.append(tube("hook", path, wire, silver, sides=8))
	a = math.radians(90 - 250)
	tip = path[-1]
	d = (0, -math.cos(a), math.sin(a))  # on along the curl: up and towards the back
	o = point_along(lathe("tip", [(wire, 0), (0.002, 0.07)], silver, segments=8), d)
	o.data.transform(Matrix.Translation(_bl(*tip)))
	parts.append(o)
	join("hand_hook", parts)


def leg_spring():
	"""The spring leg (worn: cylinder r 0.16, 1.0 tall, 6fd36f). Round top cap that plugs into the hip,
	six turns of thick green coil, round bottom cap and a dark rubber foot pad. 0.32 across, 1.0 tall,
	origin on the ground; the 0.1 cap height is a guess."""
	green, dark, light, rubber = "6fd36f", "48a848", "9ce49c", "303038"
	wire, R, y0, y1, turns = 0.025, 0.135, 0.14, 0.9, 6
	steps = turns * 12
	coil = [(R * math.sin(2 * math.pi * i / 12), y0 + (y1 - y0) * i / steps, R * math.cos(2 * math.pi * i / 12)) for i in range(steps + 1)]
	parts = [
		lathe("pad", [(0.14, 0.0), (0.14, 0.05)], rubber, segments=16),
		lathe("bottom_cap", [(0.16, 0.05), (0.16, 0.14)], dark, segments=16),
		tube("coil", coil, wire, green, sides=6),
		lathe("top_cap", [(0.16, 0.9), (0.16, 1.0)], dark, segments=16),
		lathe("top_plug", [(0.07, 1.0), (0.07, 1.005)], light, segments=12),
	]
	join("leg_spring", parts)


def hand_pincer():
	"""The crab pincer (worn in view.gd: two boxes 0.1 x 0.14 x 0.6 at x -0.13 and 0.13, e06030).
	Grey socket, bumpy shell palm (0.2 long, 0.2 tall: a guess, the game has no palm), then two prongs
	side by side with a 0.16 gap, their tips bent in towards each other, pale teeth along the inner
	faces and a pivot pin on one. 0.6 long, 0.36 wide, centred 0.5 above the origin."""
	red, dark, tooth, grey = "e06030", "b04020", "f6d2bc", "8a94a0"
	y = 0.5
	parts = [
		box("socket", 0.12, 0.12, 0.03, grey, 0, y, -0.285, bevel=0.01),
		box("palm", 0.36, 0.2, 0.2, red, 0, y, -0.17, bevel=0.04),
		box("belly", 0.3, 0.02, 0.16, dark, 0, y - 0.1, -0.17),
	]
	for bx, bz in ((-0.09, -0.2), (0.05, -0.13), (0.11, -0.22)):  # knobbly bumps on the shell
		parts.append(ball("bump", 0.025, dark, bx, y + 0.095, bz, detail=1))
	for sx in (-1, 1):
		x = 0.13 * sx
		parts.append(box("prong", 0.1, 0.14, 0.26, red, x, y, 0.06, bevel=0.02))
		parts.append(box("prong_tip", 0.08, 0.12, 0.12, red, x - 0.03 * sx, y, 0.235, bevel=0.02, turn=-0.6 * sx))
		for tz in (-0.03, 0.03, 0.09, 0.15):  # teeth on the inner face, pointing into the gap
			parts.append(box("tooth", 0.03, 0.05, 0.03, tooth, x - 0.055 * sx, y, tz, turn=0.785))
	parts.append(lathe("pivot", [(0.035, 0.0), (0.035, 0.015)], grey, -0.13, y + 0.07, -0.04, segments=10))
	join("hand_pincer", parts)


def hand_cannon():
	"""The wrist cannon (worn in view.gd: cylinder r 0.2, 0.8 long, e0a030). Grey cuff at the back
	(0.12 long, a guess) with a dark plug, thick orange barrel, a raised ring (0.06 wide, a guess),
	a pale muzzle lip and a hollow bore 0.24 across (a guess). 0.8 long, centred 0.5 above the origin."""
	orange, dark, light, grey, black = "e0a030", "b07a18", "f0c870", "8a94a0", "1a1a1a"
	y = 0.5
	parts = []
	for name, prof, col in (
			("plug", [(0.06, -0.4), (0.06, -0.39)], black),
			("cuff", [(0.2, -0.39), (0.2, -0.28)], grey),
			("barrel", [(0.18, -0.28), (0.18, 0.3)], orange),
			("ring", [(0.22, 0.12), (0.22, 0.18)], dark),
			("lip", [(0.12, 0.3), (0.12, 0.4), (0.2, 0.4), (0.2, 0.36), (0.18, 0.36), (0.18, 0.3)], light),  # muzzle with the bore cut in
			("bore", [(0.119, 0.3), (0.119, 0.305)], black)):
		o = lathe(name, prof, col, segments=16)
		o.data.transform(Matrix.Rotation(math.pi / 2, 4, "X"))  # axis along the arm, towards the front
		o.data.transform(Matrix.Translation(_bl(0, y, 0)))
		parts.append(o)
	join("hand_cannon", parts)


def leg_tread():
	"""The tank tread leg (worn in view.gd: box 0.34 x 0.4 x 0.9 in 5a6a4a, on a 0.2 post in 555555).
	An open track loop (0.04 thick) with cleats on top and bottom, two drive sprockets (r 0.15) and two
	road wheels (r 0.08) inside, a mount plate, the post with a clamp collar and a hip cap (wheel and cap
	sizes are guesses). 0.9 long, 0.34 wide, 1.0 tall, origin on the ground."""
	olive, dark, grey, post = "5a6a4a", "444f38", "8a8a8a", "555555"
	w, cy, half = 0.34, 0.22, 0.25  # track width, centre height, distance to each end's centre
	outline = []  # stadium round the track's side, as (z, y) for the outer and inner surfaces
	for end, a0 in ((half, -90), (-half, 90)):
		for i in range(13):
			a = math.radians(a0 + 180 * i / 12)
			outline.append((end, math.cos(a), math.sin(a)))
	bm = bmesh.new()
	rings = []
	for ez, ca, sa in outline:
		rings.append([bm.verts.new(_bl(sx * w / 2, cy + r * sa, ez + r * ca)) for r in (0.2, 0.16) for sx in (1, -1)])
	for a, b in zip(rings, rings[1:] + rings[:1]):  # ring = outer+x, outer-x, inner+x, inner-x
		bm.faces.new((a[0], b[0], b[1], a[1]))  # outer surface
		bm.faces.new((a[2], a[3], b[3], b[2]))  # inner surface
		bm.faces.new((a[0], a[2], b[2], b[0]))  # side facing +x
		bm.faces.new((a[1], b[1], b[3], a[3]))  # side facing -x
	bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
	parts = [_obj("track", bm, olive)]
	for cz in (-0.2, -0.1, 0.0, 0.1, 0.2):  # cleats across the top and bottom runs
		parts.append(box("cleat", w, 0.02, 0.04, dark, 0, 0.01, cz))
		parts.append(box("cleat", w, 0.02, 0.04, dark, 0, cy + 0.21, cz))
	for name, r, wz, wy, col in (("sprocket", 0.15, -half, cy, grey), ("sprocket", 0.15, half, cy, grey),
			("road_wheel", 0.08, -0.07, 0.14, grey), ("road_wheel", 0.08, 0.07, 0.14, grey),
			("hub", 0.05, -half, cy, post), ("hub", 0.05, half, cy, post)):
		ww = 0.3 if name == "hub" else 0.28
		o = lathe(name, [(r, -ww / 2), (r, ww / 2)], col, segments=16 if r > 0.1 else 10)
		o.data.transform(Matrix.Rotation(math.pi / 2, 4, "Y"))  # axle along x
		o.data.transform(Matrix.Translation(_bl(0, wy, wz)))
		parts.append(o)
	parts += [
		box("mount", 0.3, 0.03, 0.3, "6a6a6a", 0, 0.435, 0),
		box("post", 0.2, 0.52, 0.2, post, 0, 0.71, 0),
		box("clamp", 0.24, 0.05, 0.24, grey, 0, 0.8, 0),
		box("cap", 0.24, 0.03, 0.24, grey, 0, 0.985, 0, bevel=0.01),
	]
	join("leg_tread", parts)


MODELS = {"barrel": barrel, "grunt": grunt, "skin_rubber": skin_rubber, "skin_stitched": skin_stitched, "leg_flesh": leg_flesh, "hand_chainsaw": hand_chainsaw, "leg_robot": leg_robot, "leg_wheel": leg_wheel, "hand_fist": hand_fist, "hand_hook": hand_hook, "leg_spring": leg_spring, "hand_pincer": hand_pincer, "hand_cannon": hand_cannon, "leg_tread": leg_tread}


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
