"""Material layers and hand painting for TEXTERIAL.

Upgrade 3 of 3.  The material the user picked stays the base, exactly
as before; a stack exists only when the user explicitly adds a layer
or picks something to paint.  Each layer is a library material, the
user's photo material, a plain colour and finish, a clear finish, or
a decal/label image, with a mask the user chose: full cover, chipped
cover, scratch lines, the model's own edges or creases, patchy
breakup, or a mask painted by hand.

Compositing is done in the shader, one layer at a time from the
bottom up, and it is real PBR compositing: colour, roughness,
metalness, height (the same bump the base uses), clear layer and
transmission are all mixed by the same mask, so a chip in paint over
primer over steel really breaks through to the primer, and where the
primer is chipped too, to bare metallic steel.  Chip fields are one
monotonic field per seed, so a primer given fewer chips than the
paint above it, at the same seed and size, shows as a ring around
each chip with steel in the middle -- the way real chipped paint
fails.  Wear (upgrade 2) then runs over the finished stack through
the same socket seam, and edge/crease masks read the same shared
shape measurement, so photo, layers, painting and wear coexist.

Hand painting uses Blender's own texture paint, not a home-made
painter: the wheel sets up the mask picture, the UV map and the
brush, then steps aside into Blender's Texture Paint mode, where the
user paints on the actual model with Blender's brush, undo and
viewport.  A painted mask belongs to one model's UV map; its UV
fingerprint travels with it, and on a different model it is left off
with a plain message, never smeared on wrong.

Nothing is selected here either.  No layer, role, source, mask,
brush or paint target exists until the user clicks it; dial values
start at authored values at that moment, exactly as a picked
material carries its recipe.
"""

import hashlib
import math
import os
import shutil
import uuid

import bpy

from . import core
from . import photo as photo_module
from . import presets as presets_module
from . import source as source_module
from . import wear as wear_module

NODE_PREFIX = "TEXTERIAL Layer"
PAINT_UV = "TEXTERIAL Paint"
# Painted mask size across, by the quality the user chose.  Same
# visible ladder as wear detail, stated in the README.
PAINT_RESOLUTIONS = {"Draft": 512, "Balanced": 1024, "Final": 2048}


def _p(name, page, help_text, minimum=0.0, maximum=1.0, unit="%",
       decimals=0):
    return {"name": name, "page": page, "min": minimum, "max": maximum,
            "unit": unit, "decimals": decimals, "help": help_text}


PARAMETERS = {
    "layer_opacity": _p(
        "Layer Opacity", "Layers",
        "How strongly this layer covers what is under it, where its "
        "mask lets it show."),
    "layer_thickness": _p(
        "Layer Thickness", "Layers",
        "How much this layer stands proud of the one under it in the "
        "light, so a chip edge catches light like a real one.",
        maximum=0.30),
    "layer_clear": _p(
        "Clear Layer", "Layers",
        "The clear gloss this layer carries, from none to a full "
        "clear coat."),
    "mask_amount": _p(
        "Mask Amount", "Layers",
        "How much of the mask there is: more chips, more scratches, "
        "wider patches."),
    "mask_size": _p(
        "Mask Size", "Layers",
        "How big the chips, patches or spread are on the model."),
    "mask_softness": _p(
        "Mask Edge Softness", "Layers",
        "How soft the mask's edges are. Low is a hard broken edge, "
        "high fades in."),
    "mask_breakup": _p(
        "Mask Breakup", "Layers",
        "How patchy and knocked the mask is, against one smooth shape."),
    "mask_direction": _p(
        "Scratch Direction", "Layers",
        "Which way the scratch lines run, in degrees.",
        minimum=-180.0, maximum=180.0, unit="degrees"),
    "mask_length": _p(
        "Scratch Length", "Layers",
        "How long the scratch lines run before they break off."),
    "mask_seed": _p(
        "Mask Seed", "Layers",
        "Rearranges this mask. Layers given the same seed and size "
        "chip in the same places, which is how primer shows as a "
        "ring around paint chips.",
        minimum=0.0, maximum=999.0, unit=""),
    "decal_across": _p(
        "Decal Across", "Layers",
        "Where the decal sits across its UV map, left to right."),
    "decal_up": _p(
        "Decal Up and Down", "Layers",
        "Where the decal sits up and down its UV map."),
    "decal_width": _p(
        "Decal Width", "Layers",
        "How wide the decal is, as a share of the UV map.",
        minimum=0.02, maximum=2.0),
    "decal_height": _p(
        "Decal Height", "Layers",
        "How tall the decal is, as a share of the UV map.",
        minimum=0.02, maximum=2.0),
    "decal_rotation": _p(
        "Decal Rotation", "Layers",
        "Turns the decal in its UV map, in degrees.",
        minimum=-180.0, maximum=180.0, unit="degrees"),
    "brush_size": _p(
        "Brush Size", "Paint",
        "How wide the brush is on the screen, in pixels. Blender's "
        "own brush keys still work while you paint.",
        minimum=4.0, maximum=500.0, unit="px"),
    "brush_softness": _p(
        "Brush Softness", "Paint",
        "How soft the brush edge is, from a hard stamp to a gentle "
        "fade."),
    "brush_strength": _p(
        "Brush Strength", "Paint",
        "How much one pass of the brush lays down."),
}

ROLES = {
    "primer": {"name": "Primer", "color": (0.48, 0.23, 0.16),
               "help": "The coat under the paint: red oxide, grey "
                       "primer, e-coat. Chips in the paint above show "
                       "this first."},
    "paint": {"name": "Paint", "color": (0.55, 0.10, 0.09),
              "help": "A colour coat over what is under it, whole, "
                      "chipped, or worn where you say."},
    "clearcoat": {"name": "Clear Layer", "color": (0.80, 0.85, 0.90),
                  "help": "Clear gloss only: it changes the shine, "
                          "not the colour under it."},
    "rust": {"name": "Rust", "color": (0.45, 0.22, 0.11),
             "help": "Rough rust over the surface, in creases, "
                     "patches, or where you paint it."},
    "dirt": {"name": "Dirt", "color": (0.16, 0.13, 0.10),
             "help": "Dirt and grime over the surface, in creases, "
                     "patches, or where you paint it."},
    "decal": {"name": "Decal or Label", "color": (0.85, 0.80, 0.65),
              "help": "Your own image -- a label, stencil, badge or "
                      "warning plate -- placed on a UV map you "
                      "choose, transparency and all."},
    "custom": {"name": "Custom Layer", "color": (0.45, 0.48, 0.52),
               "help": "Any material over any other, with any mask. "
                       "Wood over steel, fabric over plastic, "
                       "whatever the job is."},
}

MASKS = {
    "full": {"name": "Full Cover",
             "help": "This layer covers the whole model. Opacity "
                     "still says how strongly."},
    "chipped": {"name": "Chipped Cover",
                "help": "Covers the model with chips broken out of "
                        "it, showing the layer under. The same seed "
                        "and size as the layer under, with more "
                        "chips, leaves that layer as a ring around "
                        "each chip."},
    "scratches": {"name": "Scratch Lines",
                  "help": "This layer shows only in real scratch "
                          "lines, running the direction you set."},
    "edges": {"name": "Model Edges",
              "help": "This layer shows on the model's own exposed "
                      "edges and corners, measured from the shape."},
    "creases": {"name": "Model Creases",
                "help": "This layer settles in the model's creases, "
                        "recesses and the lines where parts meet."},
    "patchy": {"name": "Patchy Breakup",
               "help": "This layer shows in uneven patches, like "
                       "blooming rust or worn-through colour."},
    "hand": {"name": "Hand Painted",
             "help": "This layer shows only where you paint it on "
                     "the model yourself, on Paint. It starts "
                     "showing nowhere."},
}

_MASK_CONTROLS = {
    "full": [],
    "chipped": ["mask_amount", "mask_size", "mask_softness", "mask_seed"],
    "scratches": ["mask_amount", "mask_size", "mask_direction",
                  "mask_length", "mask_seed"],
    "edges": ["mask_amount", "mask_size", "mask_breakup", "mask_seed"],
    "creases": ["mask_amount", "mask_size", "mask_breakup", "mask_seed"],
    "patchy": ["mask_amount", "mask_size", "mask_softness", "mask_seed"],
    "hand": ["mask_breakup", "mask_seed"],
}

# Plain colour starting points, loaded only after the user picks the
# role and Plain Colour: (colour, roughness, metalness, clear).
_COLOUR_STARTS = {
    "primer": ((0.48, 0.23, 0.16), 0.78, 0.0, 0.0),
    "paint": ((0.55, 0.10, 0.09), 0.32, 0.0, 0.55),
    "rust": ((0.45, 0.22, 0.11), 0.95, 0.0, 0.0),
    "dirt": ((0.16, 0.13, 0.10), 0.97, 0.0, 0.0),
    "custom": ((0.45, 0.48, 0.52), 0.55, 0.0, 0.0),
}

# What the brush can lay down directly.  Picking one makes a real
# layer with a hand-painted mask, so it can be reordered, hidden,
# adjusted and saved like every other layer.  Brush dials start
# authored for the job (scratches want a small hard brush); the user
# changes every one.
PAINT_EFFECTS = {
    "paint_dirt": {"name": "Paint Dirt", "role": "dirt",
                   "color": (0.16, 0.13, 0.10), "roughness": 0.97,
                   "metalness": 0.0, "clear": 0.0, "thickness": 0.03,
                   "brush": (90.0, 0.75, 0.65),
                   "help": "Brush dirt and grime onto the model where "
                           "you want it. Rough and dull, like dirt."},
    "paint_rust": {"name": "Paint Rust", "role": "rust",
                   "color": (0.45, 0.22, 0.11), "roughness": 0.95,
                   "metalness": 0.0, "clear": 0.0, "thickness": 0.06,
                   "brush": (70.0, 0.60, 0.80),
                   "help": "Brush rust onto the model where you want "
                           "it. Rough, crusty and raised a little."},
    "paint_wear": {"name": "Paint Rubbed Wear", "role": "custom",
                   "color": (0.68, 0.70, 0.72), "roughness": 0.28,
                   "metalness": 1.0, "clear": 0.0, "thickness": 0.0,
                   "brush": (55.0, 0.55, 0.85),
                   "help": "Brush rubbed-bare places on by hand: "
                           "bright metal that behaves like metal in "
                           "the light. Colour and metal are dials on "
                           "the layer if your surface is not steel."},
    "paint_scratches": {"name": "Paint Scratches", "role": "custom",
                        "color": (0.75, 0.77, 0.79), "roughness": 0.22,
                        "metalness": 1.0, "clear": 0.0,
                        "thickness": 0.0, "brush": (10.0, 0.15, 1.0),
                        "help": "Draw scratch lines by hand with a "
                                "small hard brush: bright bare metal "
                                "in the line."},
}


def new_uid():
    return uuid.uuid4().hex[:12]


def mask_starting_values(role, mask):
    """Authored mask dials, loaded when the user picks the mask.

    Primer chips less than paint at the same seed and size, so the
    ordinary paint-over-primer stack shows the primer ring and bare
    metal in the deepest chips without the user having to know why.
    """
    values = {"mask_seed": 7.0, "mask_softness": 0.18,
              "mask_breakup": 0.50, "mask_direction": 20.0,
              "mask_length": 0.45}
    if mask == "chipped":
        values.update(mask_amount=0.24 if role == "primer" else 0.40,
                      mask_size=0.58, mask_softness=0.10)
    elif mask == "patchy":
        values.update(mask_amount=0.42, mask_size=0.55,
                      mask_softness=0.45)
    elif mask == "scratches":
        values.update(mask_amount=0.55, mask_size=0.30)
    elif mask in ("edges", "creases"):
        values.update(mask_amount=0.80, mask_size=0.42)
    elif mask == "hand":
        values.update(mask_breakup=0.0)
    return {k: v for k, v in values.items()
            if k in _MASK_CONTROLS.get(mask, [])}


def make_layer(role, kind, name, values=None, **extra):
    layer = {
        "uid": new_uid(), "role": role, "type": kind, "name": name,
        "visible": True, "mask": None, "inverted": False,
        "values": {"layer_opacity": 1.0,
                   "layer_thickness": {"primer": 0.025, "paint": 0.035,
                                       "clearcoat": 0.012,
                                       "rust": 0.06, "dirt": 0.03,
                                       "decal": 0.012}.get(role, 0.03)},
        "painted": None,
    }
    layer["values"].update(values or {})
    layer.update(extra)
    return layer


def colour_layer(role):
    colour, roughness, metalness, clear = _COLOUR_STARTS.get(
        role, _COLOUR_STARTS["custom"])
    return make_layer(role, "colour",
                      "%s Colour" % ROLES[role]["name"],
                      {"colour_red": colour[0], "colour_green": colour[1],
                       "colour_blue": colour[2], "roughness": roughness,
                       "metalness": metalness, "layer_clear": clear})


def clear_layer():
    return make_layer("clearcoat", "clear", "Clear Layer",
                      {"layer_clear": 0.85})


def paint_effect_layer(effect_id):
    effect = PAINT_EFFECTS[effect_id]
    layer = make_layer(
        effect["role"], "colour", effect["name"].replace("Paint ", "")
        + " (painted)",
        {"colour_red": effect["color"][0],
         "colour_green": effect["color"][1],
         "colour_blue": effect["color"][2],
         "roughness": effect["roughness"],
         "metalness": effect["metalness"],
         "layer_clear": effect["clear"],
         "layer_thickness": effect["thickness"],
         "mask_breakup": 0.0 if effect_id == "paint_scratches" else 0.55,
         "mask_seed": 7.0})
    layer["mask"] = "hand"
    layer["paint_effect"] = effect_id
    return layer


def control_keys(layer):
    """Every dial that belongs to this layer: its own, its mask's,
    and its material's full controls."""
    keys = ["layer_opacity", "layer_thickness"]
    keys += _MASK_CONTROLS.get(layer.get("mask"), [])
    kind = layer["type"]
    if kind == "library":
        recipe = core.get_material(layer.get("material_id"))
        if recipe:
            keys += list(core.parameters_for(recipe) or [])
    elif kind == "photo":
        keys += photo_module.parameters_for(layer.get("photo_kind"))
    elif kind == "colour":
        keys += ["colour_red", "colour_green", "colour_blue",
                 "roughness", "metalness", "layer_clear"]
    elif kind == "clear":
        keys += ["layer_clear"]
    elif kind == "decal":
        keys += ["decal_across", "decal_up", "decal_width",
                 "decal_height", "decal_rotation", "roughness",
                 "layer_clear"]
    seen = []
    for key in keys:
        if key not in seen:
            seen.append(key)
    return seen


def spec_for(layer, key):
    if key in PARAMETERS:
        return PARAMETERS[key]
    if layer is not None and layer["type"] == "photo" \
            and key in photo_module.PARAMETERS:
        return photo_module.PARAMETERS[key]
    return core.PARAMETERS[key]


def layer_colour(layer):
    values = layer["values"]
    if "colour_red" in values:
        return (values["colour_red"], values["colour_green"],
                values["colour_blue"])
    if layer["type"] == "library":
        recipe = core.get_material(layer.get("material_id"))
        if recipe:
            return tuple(recipe.get("color", [0.6] * 3))[:3]
    if layer["type"] == "photo" and layer.get("photo"):
        return tuple(photo_module.mean_colour(layer["photo"]))
    return ROLES.get(layer["role"], ROLES["custom"])["color"]


def needs_shape(stack):
    return any(layer.get("visible") and layer.get("mask") in
               ("edges", "creases") for layer in stack or [])


# ----------------------------------------------------------------------
# UV maps for painting and decals
# ----------------------------------------------------------------------

def uv_choices(obj):
    """The model's own UV maps, for the user to choose from.  The
    wear atlas is not offered: one chart per triangle is right for
    measured masks and would seam badly under a brush."""
    return [layer.name for layer in obj.data.uv_layers
            if layer.name != wear_module.UV_LAYER]


def uv_fingerprint(obj, uv_name):
    import numpy as np
    mesh = obj.data
    layer = mesh.uv_layers.get(uv_name)
    if layer is None:
        return None
    uvs = np.empty(len(mesh.loops) * 2, np.float32)
    if len(mesh.loops):
        layer.data.foreach_get("uv", uvs)
    digest = hashlib.sha1()
    digest.update(("%d/%d/%d/" % (len(mesh.vertices), len(mesh.polygons),
                                  len(mesh.loops))).encode())
    digest.update(np.round(uvs, 5).tobytes())
    return digest.hexdigest()


def create_paint_uv(context, obj):
    """A named paint UV map by Blender's own Smart UV Project,
    without destroying geometry or any existing UV map, and with the
    user's active UV map put back.  Returns (name, plain message)."""
    mesh = obj.data
    if not mesh.polygons:
        return None, ("That model has no surface faces, so there is "
                      "nothing to make a UV map for.")
    existing = mesh.uv_layers.get(PAINT_UV)
    if existing is not None:
        return PAINT_UV, "Using the %s UV map already on %s." % (
            PAINT_UV, obj.name)
    active = mesh.uv_layers.active
    active_name = active.name if active else None
    layer = mesh.uv_layers.new(name=PAINT_UV)
    if layer is None:
        return None, ("Blender would not add another UV map to that "
                      "model. Choose one of its own UV maps instead.")
    mesh.uv_layers.active = layer
    previous_active = context.view_layer.objects.active
    previous_mode = obj.mode
    context.view_layer.objects.active = obj
    try:
        if obj.mode != "EDIT":
            bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.003)
        bpy.ops.object.mode_set(mode="OBJECT")
    except RuntimeError:
        if obj.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        mesh.uv_layers.remove(layer)
        if active_name and mesh.uv_layers.get(active_name):
            mesh.uv_layers.active = mesh.uv_layers[active_name]
        return None, ("Blender could not unwrap that model. Choose "
                      "one of its own UV maps instead.")
    finally:
        if previous_active is not None:
            context.view_layer.objects.active = previous_active
    if active_name and mesh.uv_layers.get(active_name):
        mesh.uv_layers.active = mesh.uv_layers[active_name]
    return PAINT_UV, ("Made a %s UV map on %s with Smart UV Project. "
                      "Your own UV maps and the model itself are "
                      "untouched." % (PAINT_UV, obj.name))


def new_painted_mask(obj, uv_name, quality, plain):
    size = PAINT_RESOLUTIONS[quality]
    img = bpy.data.images.new("TEXTERIAL Painted %s (%s)"
                              % (plain, obj.name), size, size,
                              alpha=True, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    img.generated_color = (0.0, 0.0, 0.0, 1.0)
    # Generated images start black here; say it in pixels too, so
    # the canvas Blender paints on is the mask we mean.
    import numpy as np
    pixels = np.zeros((size, size, 4), np.float32)
    pixels[:, :, 3] = 1.0
    img.pixels.foreach_set(np.ascontiguousarray(pixels).ravel())
    img.update()
    return {"image": img.name, "uv": uv_name,
            "fingerprint": uv_fingerprint(obj, uv_name),
            "model": obj.name, "size": size, "file": None}


def painted_fits(record, obj):
    if not record or obj.data.uv_layers.get(record.get("uv") or "") is None:
        return False
    return uv_fingerprint(obj, record["uv"]) == record.get("fingerprint")


def mask_image(record):
    if not record:
        return None
    img = bpy.data.images.get(record.get("image") or "")
    if img is None and record.get("file"):
        path = presets_module.photo_path(record["file"])
        if path and os.path.isfile(path):
            try:
                img = bpy.data.images.load(path, check_existing=False)
                img.colorspace_settings.name = "Non-Color"
                record["image"] = img.name
            except (RuntimeError, OSError, ValueError):
                img = None
    return img


def clear_painted(record):
    img = mask_image(record)
    if img is None:
        return False
    import numpy as np
    width, height = int(img.size[0]), int(img.size[1])
    pixels = np.zeros((height, width, 4), np.float32)
    pixels[:, :, 3] = 1.0
    img.pixels.foreach_set(np.ascontiguousarray(pixels).ravel())
    img.update()
    return True


# ----------------------------------------------------------------------
# The shader: sources, masks, and one layer at a time
# ----------------------------------------------------------------------

_SOURCE_CACHE = {}   # uid -> (signature, built source)
_IMAGE_CACHE = {}    # (uid, map key) -> (signature, image name)


def _source_signature(layer, size):
    kind = layer["type"]
    if kind == "library":
        recipe = core.get_material(layer.get("material_id"))
        keys = list(core.parameters_for(recipe) or []) if recipe else []
        head = (kind, layer.get("material_id"), layer.get("layout"), size)
    else:
        keys = photo_module.parameters_for(layer.get("photo_kind"))
        head = (kind, id(layer.get("photo")), layer.get("photo_kind"),
                layer.get("tiling"), size)
    return head + tuple((k, float(layer["values"].get(k, 0.0)))
                        for k in sorted(keys))


def _built_source(layer, size):
    """The layer's maps, kept while its own material choices stand:
    dragging opacity or a mask dial never regenerates a material."""
    signature = _source_signature(layer, size)
    kept = _SOURCE_CACHE.get(layer["uid"])
    if kept and kept[0] == signature:
        return kept[1], signature
    if layer["type"] == "library":
        recipe = core.get_material(layer["material_id"])
        built = source_module.library_source(
            recipe, layer["values"], layer.get("layout") or "Solid", size)
    else:
        built = source_module.photo_source(
            layer["photo"], layer["photo_kind"], layer["values"],
            layer["tiling"], size, name=layer["name"])
    _SOURCE_CACHE[layer["uid"]] = (signature, built)
    return built, signature


def _map_image(layer, key, array, signature, colour_space):
    kept = _IMAGE_CACHE.get((layer["uid"], key))
    if kept and kept[0] == signature:
        img = bpy.data.images.get(kept[1])
        if img is not None:
            return img
    import numpy as np
    data = np.asarray(array, dtype=np.float32)
    height, width = int(data.shape[0]), int(data.shape[1])
    if data.ndim == 2:
        data = np.repeat(data[:, :, None], 3, axis=2)
    data = np.clip(data[:, :, :3], 0.0, 1.0)[::-1]
    rgba = np.ones((height, width, 4), dtype=np.float32)
    rgba[:, :, :3] = data
    img = None
    if kept:
        img = bpy.data.images.get(kept[1])
        if img is not None and tuple(img.size) != (width, height):
            if img.users == 0:
                bpy.data.images.remove(img)
            img = None
    if img is None:
        img = bpy.data.images.new("TEXTERIAL Layer %s %s"
                                  % (layer["name"], key), width, height,
                                  alpha=True, float_buffer=False)
    img.colorspace_settings.name = colour_space
    img.pixels.foreach_set(np.ascontiguousarray(rgba).ravel())
    img.update()
    _IMAGE_CACHE[(layer["uid"], key)] = (signature, img.name)
    return img


def remove_layer_nodes(tree):
    if tree is None:
        return
    for node in list(tree.nodes):
        if node.name.startswith(NODE_PREFIX):
            tree.nodes.remove(node)


def _mapping_scale(obj, built, mapping):
    width_cm = max(0.1, float(built["width_cm"]))
    height_cm = max(0.1, float(built["height_cm"]))
    if mapping == "shape":
        repeats = (100.0 / width_cm, 100.0 / height_cm, 100.0 / height_cm)
        axes = []
        for repeat, axis in zip(repeats, obj.matrix_world.to_scale()):
            axis = float(axis)
            axes.append(repeat * axis if abs(axis) > 1e-6 else repeat)
        return tuple(axes)
    return (float(built["uv_width_cm"]) / width_cm,
            float(built["uv_height_cm"]) / height_cm, 1.0)


def _source_sockets(n, obj, layer, size, mapping, coords, images):
    built, signature = _built_source(layer, size)
    mapping_node = n.new("ShaderNodeMapping")
    n.link(coords.outputs["Object" if mapping == "shape" else "UV"],
           mapping_node.inputs["Vector"])
    mapping_node.inputs["Scale"].default_value = _mapping_scale(
        obj, built, mapping)
    sockets = {}
    for key, space in (("albedo", "sRGB"), ("roughness", "Non-Color"),
                       ("metalness", "Non-Color"),
                       ("height", "Non-Color")):
        node = n.new("ShaderNodeTexImage")
        node.hide = False
        node.image = _map_image(layer, key, built["maps"][key], signature,
                                space)
        images.append(node.image)
        node.projection = "BOX" if mapping == "shape" else "FLAT"
        node.projection_blend = 0.2 if mapping == "shape" else 0.0
        node.extension = built.get("extension", "REPEAT")
        node.interpolation = "Linear"
        n.link(mapping_node.outputs["Vector"], node.inputs["Vector"])
        sockets[key] = node.outputs["Color"]
    return {"colour": sockets["albedo"], "roughness": sockets["roughness"],
            "metalness": sockets["metalness"],
            "height": sockets["height"],
            "clear": float(built.get("clear_layer", 0.0)),
            "transmission": float(built.get("transmission", 0.0))}


def _decal_image(layer):
    img = bpy.data.images.get(layer.get("image") or "")
    if img is not None:
        return img
    path = layer.get("path")
    if layer.get("file"):
        path = presets_module.photo_path(layer["file"]) or path
    if not path or not os.path.isfile(path):
        return None
    try:
        img = bpy.data.images.load(path, check_existing=False)
    except (RuntimeError, OSError, ValueError):
        return None
    img.colorspace_settings.name = "sRGB"
    layer["image"] = img.name
    return img


def _decal_sockets(n, layer, images):
    """The decal placed honestly in its chosen UV map: centre, size
    and rotation worked in UV space, clipped at its edges, with the
    image's own transparency as part of the mask.  No projection
    trick and no fake: where the UV map puts it is where it is."""
    img = _decal_image(layer)
    if img is None:
        return None
    images.append(img)
    values = layer["values"]
    uv = n.new("ShaderNodeUVMap")
    uv.uv_map = layer["uv"]
    x, y, _z = n.separate(uv.outputs[0])
    dx = n.sub(x, float(values.get("decal_across", 0.5)))
    dy = n.sub(y, float(values.get("decal_up", 0.5)))
    angle = math.radians(float(values.get("decal_rotation", 0.0)))
    cos, sin = math.cos(angle), math.sin(angle)
    turned_x = n.add(n.mul(dx, cos), n.mul(dy, sin))
    turned_y = n.sub(n.mul(dy, cos), n.mul(dx, sin))
    placed = n.combine(
        n.add(n.math("DIVIDE", turned_x,
                     max(0.02, float(values.get("decal_width", 0.4)))),
              0.5),
        n.add(n.math("DIVIDE", turned_y,
                     max(0.02, float(values.get("decal_height", 0.4)))),
              0.5),
        0.0)
    node = n.new("ShaderNodeTexImage")
    node.hide = False
    node.image = img
    node.extension = "CLIP"
    node.interpolation = "Linear"
    n.link(placed, node.inputs["Vector"])
    return {"colour": node.outputs["Color"],
            "roughness": float(values.get("roughness", 0.42)),
            "metalness": 0.0, "height": 0.52,
            "clear": float(values.get("layer_clear", 0.0)),
            "transmission": 0.0, "alpha": node.outputs["Alpha"]}


def painted_socket(n, record, images):
    img = mask_image(record)
    if img is None:
        return None
    images.append(img)
    uv = n.new("ShaderNodeUVMap")
    uv.uv_map = record["uv"]
    node = n.new("ShaderNodeTexImage")
    node.hide = False
    node.image = img
    node.extension = "CLIP"
    node.interpolation = "Linear"
    n.link(uv.outputs[0], node.inputs["Vector"])
    red, _g, _b = n.separate_colour(node.outputs["Color"])
    return red


def _field(n, coords, shape, values):
    """One chip/patch field per seed and size, in the model's own
    space.  Monotonic on purpose: asking for more chips only ever
    grows the same chips, which is what lets primer ring a chip."""
    seed = float(values.get("mask_seed", 7.0))
    size = float(values.get("mask_size", 0.45))
    cycles = 30.0 - 24.0 * size
    moved = n.offset(coords.outputs["Object"],
                     (seed * 1.73, seed * 2.41, seed * 3.17))
    big = n.noise(moved, scale=cycles / shape.local_diag, detail=3.2,
                  roughness=0.72)
    fine = n.noise(moved, scale=cycles * 4.5 / shape.local_diag,
                   detail=2.4, roughness=0.65)
    return n.add(n.mul(big, 0.78), n.mul(fine, 0.22))


def _mask_socket(n, obj, mat, layer, quality, coords, shape, shared,
                 images):
    mask = layer.get("mask")
    values = layer["values"]
    amount = float(values.get("mask_amount", 0.4))
    if mask == "full":
        out = 1.0
    elif mask in ("chipped", "patchy"):
        field = _field(n, coords, shape, values)
        soft = 0.008 + 0.16 * float(values.get("mask_softness", 0.18))
        edge = 0.78 - 0.50 * amount
        shown = n.smooth(field, edge, edge + soft)
        out = n.sub(1.0, shown) if mask == "chipped" else shown
    elif mask == "scratches":
        out = wear_module.scratch_mask(n, coords, shape, {
            "direction": float(values.get("mask_direction", 20.0)),
            "width": float(values.get("mask_size", 0.3)),
            "amount": amount,
            "length": float(values.get("mask_length", 0.45)),
            "seed": float(values.get("mask_seed", 7.0))})
        out = n.clamp(n.mul(out, 1.6))
    elif mask in ("edges", "creases"):
        if "masks" not in shared:
            masks, pictures, _shape = wear_module.shape_sockets(
                obj, mat, quality, n, NODE_PREFIX + " Shape")
            shared["masks"] = masks
            images.extend(pictures)
        home = shared["masks"]["edge" if mask == "edges" else "cavity"]
        if mask == "creases":
            home = n.math("MAXIMUM", home,
                          n.mul(shared["masks"]["occlusion"], 0.55))
        spread = float(values.get("mask_size", 0.42))
        shaped = n.math("POWER", n.clamp(home), 2.0 - 1.65 * spread)
        breakup = float(values.get("mask_breakup", 0.5))
        seed = float(values.get("mask_seed", 7.0))
        moved = n.offset(coords.outputs["Object"],
                         (seed * 1.31, seed * 2.97, seed * 3.71))
        noise = n.smooth(n.noise(moved, scale=14.0 / shape.local_diag,
                                 detail=2.6), 0.22, 0.78)
        keep = 1.0 - breakup * 0.78
        out = n.clamp(n.mul(shaped, n.add(keep, n.mul(noise,
                                                       breakup * 0.78)),
                            min(1.6, 0.25 + 1.35 * amount)))
    elif mask == "hand":
        out = painted_socket(n, layer.get("painted"), images)
        if out is None:
            return None
        breakup = float(values.get("mask_breakup", 0.0))
        if breakup > 0.001:
            # Painted dirt and rust break up inside the stroke, the
            # way the real thing does; a layer mask starts exact.
            seed = float(values.get("mask_seed", 7.0))
            moved = n.offset(coords.outputs["Object"],
                             (seed * 1.31, seed * 2.97, seed * 3.71))
            grain = n.smooth(n.noise(moved, scale=46.0 / shape.local_diag,
                                     detail=3.0), 0.18, 0.82)
            out = n.mul(out, n.add(1.0 - breakup * 0.82,
                                   n.mul(grain, breakup * 0.82)))
    else:
        return None
    if layer.get("inverted"):
        out = (1.0 - out) if isinstance(out, (int, float)) \
            else n.sub(1.0, n.clamp(out))
    return out


def apply_stack(obj, mat, stack, quality, mapping, sockets, clear_layer,
                transmission, size, weld_paint=None):
    """Composite the user's stack over the base sockets.

    Returns (sockets, clear, transmission, pictures, notes,
    weld socket or None).  Hidden layers and layers whose painted
    mask or decal UV does not belong to this model are left out, the
    second kind with a plain note -- never a silent wrong result.
    """
    tree = mat.node_tree
    remove_layer_nodes(tree)
    notes = []
    images = []
    visible = [layer for layer in stack or []
               if layer.get("visible") and layer.get("mask")]
    weld_socket = None
    if not visible and not weld_paint:
        return sockets, clear_layer, transmission, images, notes, None
    n = wear_module.NodeBuilder(tree, prefix=NODE_PREFIX)
    coords = n.new("ShaderNodeTexCoord", NODE_PREFIX + " Coordinates")
    shape = wear_module.local_diagonal(obj)
    shared = {}
    colour = sockets["colour"]
    rough = sockets["roughness"]
    metal = sockets["metalness"]
    height = sockets["height"]
    clear = clear_layer
    trans = transmission

    for layer in visible:
        n.tag = layer["name"]
        if layer.get("mask") == "hand" and not painted_fits(
                layer.get("painted"), obj):
            notes.append("The painted mask on %s belongs to another "
                         "model's UV map, so that layer was left off "
                         "%s." % (layer["name"], obj.name))
            continue
        if layer["type"] == "decal" and obj.data.uv_layers.get(
                layer.get("uv") or "") is None:
            notes.append("%s needs the %s UV map, which %s does not "
                         "have, so the decal was left off."
                         % (layer["name"], layer.get("uv"), obj.name))
            continue
        mask = _mask_socket(n, obj, mat, layer, quality, coords, shape,
                            shared, images)
        if mask is None:
            continue
        if layer["type"] in ("library", "photo"):
            top = _source_sockets(n, obj, layer, size, mapping, coords,
                                  images)
        elif layer["type"] == "decal":
            top = _decal_sockets(n, layer, images)
            if top is None:
                notes.append("The image for %s is missing, so that "
                             "layer was left off." % layer["name"])
                continue
            mask = top["alpha"] if mask == 1.0 else n.mul(
                mask, top["alpha"]) if not isinstance(mask, (int, float)) \
                else n.mul(top["alpha"], float(mask))
        elif layer["type"] == "clear":
            top = None
        else:
            values = layer["values"]
            top = {"colour": n.colour((values.get("colour_red", 0.5),
                                       values.get("colour_green", 0.5),
                                       values.get("colour_blue", 0.5))),
                   "roughness": float(values.get("roughness", 0.55)),
                   "metalness": float(values.get("metalness", 0.0)),
                   "height": 0.52,
                   "clear": float(values.get("layer_clear", 0.0)),
                   "transmission": 0.0}
        opacity = max(0.0, min(1.0, float(
            layer["values"].get("layer_opacity", 1.0))))
        if isinstance(mask, (int, float)):
            factor = float(mask) * opacity
            if factor <= 0.0:
                continue
        else:
            factor = n.clamp(n.mul(mask, opacity)) if opacity < 1.0 \
                else n.clamp(mask)
        thickness = float(layer["values"].get("layer_thickness", 0.03))
        if top is None:
            # Clear gloss only: the shine changes, the colour,
            # roughness and metal under it do not.
            clear = n.mix_float(factor, clear, float(
                layer["values"].get("layer_clear", 0.85)))
            if thickness:
                height = n.add(height, n.mul(factor, thickness)) \
                    if not isinstance(factor, (int, float)) \
                    else n.add(height, factor * thickness)
            continue
        colour = n.mix_colour(factor, colour, top["colour"])
        rough = n.mix_float(factor, rough, top["roughness"])
        metal = n.mix_float(factor, metal, top["metalness"])
        top_height = top["height"]
        if thickness:
            top_height = n.add(top_height, thickness) \
                if not isinstance(top_height, (int, float)) \
                else top_height + thickness
        height = n.mix_float(factor, height, top_height)
        clear = n.mix_float(factor, clear, top["clear"])
        trans = n.mix_float(factor, trans, top["transmission"])

    if weld_paint:
        if painted_fits(weld_paint, obj):
            n.tag = "Painted Weld Path"
            weld_socket = painted_socket(n, weld_paint, images)
        else:
            notes.append("The painted weld path belongs to another "
                         "model's UV map, so it was left off %s."
                         % obj.name)
    return ({"colour": colour, "roughness": rough, "metalness": metal,
             "height": height}, clear, trans, images, notes, weld_socket)


# ----------------------------------------------------------------------
# Saving a stack, and getting it back
# ----------------------------------------------------------------------

def _store_image_png(img, stored):
    import numpy as np
    width, height = int(img.size[0]), int(img.size[1])
    pixels = np.empty(width * height * 4, np.float32)
    img.pixels.foreach_get(pixels)
    copy = bpy.data.images.new(".material wheel stored", width, height,
                               alpha=True)
    try:
        copy.colorspace_settings.name = "Non-Color"
        copy.pixels.foreach_set(pixels)
        copy.filepath_raw = presets_module.photo_path(stored)
        copy.file_format = "PNG"
        copy.save()
    finally:
        bpy.data.images.remove(copy)
    return stored


def _serialise_painted(record):
    if not record:
        return None
    out = {k: record.get(k) for k in ("uv", "fingerprint", "model",
                                      "size")}
    img = mask_image(record)
    if img is not None:
        out["file"] = _store_image_png(
            img, "painted-%s.png" % uuid.uuid4().hex)
    else:
        out["file"] = record.get("file")
    return out


def serialise(stack, weld_paint=None):
    """The stack as plain saved data.  Photo, decal and painted-mask
    pictures are stored in the user's Blender settings beside the
    presets, so a saved layered material never depends on the
    original files still being where they were."""
    if not stack and not weld_paint:
        return None
    out = []
    for layer in stack or []:
        entry = {k: layer.get(k) for k in
                 ("uid", "role", "type", "name", "visible", "mask",
                  "inverted", "material_id", "layout", "photo_kind",
                  "tiling", "uv", "filename", "paint_effect")
                 if layer.get(k) is not None}
        entry["values"] = {str(k): float(v)
                           for k, v in layer["values"].items()}
        entry["painted"] = _serialise_painted(layer.get("painted"))
        if layer["type"] == "photo" and layer.get("photo"):
            stored = "layer-photo-%s.png" % uuid.uuid4().hex
            photo_module.save_photo_png(
                layer["photo"], presets_module.photo_path(stored))
            entry["photo_file"] = stored
            entry["photo_filename"] = layer["photo"]["filename"]
        if layer["type"] == "decal":
            img = _decal_image(layer)
            if img is not None:
                entry["file"] = _store_image_png(
                    img, "decal-%s.png" % uuid.uuid4().hex)
        out.append(entry)
    return {"layers": out, "weld_paint": _serialise_painted(weld_paint)}


def restore(data):
    """A saved stack back as live layers.  Damaged or foreign entries
    are dropped and nothing is invented: a layer with no mask the
    user chose does not come back wearing one."""
    if not isinstance(data, dict):
        return [], None
    stack = []
    for entry in data.get("layers") or []:
        if not isinstance(entry, dict):
            continue
        role = entry.get("role") if entry.get("role") in ROLES else "custom"
        kind = entry.get("type")
        mask = entry.get("mask") if entry.get("mask") in MASKS else None
        if kind not in ("library", "photo", "colour", "clear", "decal") \
                or mask is None:
            continue
        layer = make_layer(role, kind, entry.get("name") or "Layer")
        layer["uid"] = entry.get("uid") or layer["uid"]
        layer["visible"] = bool(entry.get("visible", True))
        layer["mask"] = mask
        layer["inverted"] = bool(entry.get("inverted", False))
        layer["values"].update({
            k: float(v) for k, v in (entry.get("values") or {}).items()
            if isinstance(v, (int, float))})
        for key in ("material_id", "layout", "photo_kind", "tiling",
                    "uv", "filename", "paint_effect", "file"):
            if entry.get(key) is not None:
                layer[key] = entry[key]
        painted = entry.get("painted")
        layer["painted"] = (dict(painted, image=None)
                            if isinstance(painted, dict) else None)
        if kind == "library" and not core.get_material(
                layer.get("material_id")):
            continue
        if kind == "photo":
            loaded, _problem = photo_module.load_photo(
                presets_module.photo_path(entry.get("photo_file")) or "")
            if loaded is None or layer.get("photo_kind") not in \
                    photo_module.KINDS or layer.get("tiling") not in \
                    photo_module.TILINGS:
                continue
            loaded["filename"] = entry.get("photo_filename",
                                           loaded["filename"])
            layer["photo"] = loaded
        if kind == "decal" and not layer.get("uv"):
            continue
        stack.append(layer)
    weld = data.get("weld_paint")
    return stack, (dict(weld, image=None)
                   if isinstance(weld, dict) else None)


# ----------------------------------------------------------------------
# Blender's own texture paint, set up honestly
# ----------------------------------------------------------------------

def brush_for(values, mode):
    """The one TEXTERIAL brush, set from the wheel's dials.
    Paint lays white into the mask, Erase lays black; the user picked
    which, and Blender's brush does the actual painting."""
    brush = bpy.data.brushes.get("TEXTERIAL Brush")
    if brush is None:
        brush = bpy.data.brushes.new("TEXTERIAL Brush",
                                     mode="TEXTURE_PAINT")
    brush.image_brush_type = "DRAW"
    brush.blend = "MIX"
    brush.use_unified_size = False
    brush.use_unified_strength = False
    brush.use_unified_color = False
    brush.size = int(max(4, min(500, values.get("brush_size", 70.0))))
    brush.strength = max(0.01, min(1.0,
                                   values.get("brush_strength", 0.8)))
    softness = max(0.0, min(1.0, values.get("brush_softness", 0.6)))
    brush.hardness = 1.0 - softness
    # The falloff curve is what the stroke really feels: hard keeps
    # full strength nearly to the edge, soft fades from the middle.
    curve = brush.curve_distance_falloff.curves[0]
    for point in curve.points:
        x = float(point.location[0])
        hard = 1.0 if x < 0.82 else max(0.0, (1.0 - x) / 0.18)
        soft = max(0.0, 1.0 - x) ** 1.8
        point.location = (x, hard * (1.0 - softness) + soft * softness)
    brush.curve_distance_falloff.update()
    value = 1.0 if mode == "paint" else 0.0
    brush.color = (value, value, value)
    brush.use_accumulate = True
    if brush.asset_data is None:
        brush.asset_mark()
    return brush


def start_painting(context, obj, record, values, mode):
    """Into Blender's Texture Paint mode with the right canvas, UV
    map and brush.  Returns (session, plain message); the session
    remembers what to put back."""
    img = mask_image(record)
    if img is None:
        return None, "That painted mask picture is missing."
    if obj.data.uv_layers.get(record["uv"]) is None:
        return None, ("The %s UV map is not on %s any more."
                      % (record["uv"], obj.name))
    active = obj.data.uv_layers.active
    session = {"object": obj.name, "uv": record["uv"],
               "image": img.name,
               "active_uv": active.name if active else None,
               "mode": mode}
    for other in context.selected_objects:
        other.select_set(other == obj)
    obj.select_set(True)
    context.view_layer.objects.active = obj
    obj.data.uv_layers.active = obj.data.uv_layers[record["uv"]]
    if obj.mode != "TEXTURE_PAINT":
        bpy.ops.object.mode_set(mode="TEXTURE_PAINT")
    paint = context.scene.tool_settings.image_paint
    paint.mode = "IMAGE"
    paint.canvas = img
    brush = brush_for(values, mode)
    # Blender 5.3 brushes are assets and the active brush is
    # read-only: activate ours by its local asset path (probed in
    # Blender 5.3.0; assigning paint.brush raises).
    bpy.ops.brush.asset_activate(
        asset_library_type="LOCAL",
        relative_asset_identifier="Brush/" + brush.name)
    paint.use_occlude = True
    paint.use_backface_culling = True
    area = getattr(context, "area", None)
    if area is not None and area.type == "VIEW_3D":
        area.spaces.active.shading.type = "MATERIAL"
    return session, ("Painting on %s in Blender's Texture Paint. "
                     "Back to TEXTERIAL is in TEXTERIAL "
                     "sidebar when you are done." % obj.name)


def finish_painting(context, session):
    obj = bpy.data.objects.get((session or {}).get("object") or "")
    if obj is None:
        return None
    context.view_layer.objects.active = obj
    if obj.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    active = (session or {}).get("active_uv")
    if active and obj.data.uv_layers.get(active):
        obj.data.uv_layers.active = obj.data.uv_layers[active]
    img = bpy.data.images.get((session or {}).get("image") or "")
    if img is not None:
        try:
            img.pack()
        except (RuntimeError, AttributeError):
            pass
    return obj


def duplicate_painted(record):
    if not record:
        return None
    img = mask_image(record)
    out = dict(record)
    out["file"] = None
    if img is not None:
        copy = img.copy()
        copy.colorspace_settings.name = "Non-Color"
        out["image"] = copy.name
    return out
