# Blender models

`build.py` builds the game's 3D models from code and exports them to `assets/models/<name>.glb`,
which Godot imports on its own. The `.glb` files are committed, so the game opens without Blender.

## Run

```bash
# macOS
/Applications/Blender.app/Contents/MacOS/Blender --background --python tools/blender/build.py            # every model
/Applications/Blender.app/Contents/MacOS/Blender --background --python tools/blender/build.py -- grunt   # only these

# or with Blender's Python module (pip install bpy, needs the Python version bpy is built for)
python tools/blender/build.py grunt
```

Built and checked with Blender 5.3.1 (the `bpy` module) and Godot 4.7. Running it twice gives the same files.
A model that fails stops the build with a non-zero exit code.

Then check in Godot:

```bash
Godot --headless --path . --import             # import new or changed models
Godot --headless --path . -- --smoke            # ends with one "model ..." line per model: glb size vs primitive size
Godot --path . -- --shot models.png models      # primitives on the left, Blender models on the right
```

Close-up of one model (Cycles on the CPU, a few seconds):

```bash
python tools/blender/preview.py assets/models/skin_stitched.glb closeup.png
```

## Conventions

- 1 unit = 1 m, the same as Godot.
- Origin on the ground (y = 0) at the model's centre, like the primitive groups in `src/view.gd`.
- The model's front is Godot **+Z**, which is Blender **-Y**. The helpers take Godot coordinates
  (x right, y up, z to the front) and convert, so sizes can be copied straight from `view.gd`.
- Low-poly and flat shaded, one plain material per colour (hex as in `data.gd`), no textures or UVs.
- Parts the game has to find keep their own object, named after their slot: the grunt's
  `la`, `ra`, `ll`, `rl` (see `D.ENEMY[...].limbs`), so a cut-off limb can be hidden by node name.

## Add a model

1. Write a function in `build.py` using the helpers (`box`, `ball`, `lathe`, `tube`, `point_along`, `join`).
2. Add it to `MODELS`.
3. Run the script, then `--import`; add the model to `MODELS` in `tests/smoke.gd` to get its check line.
