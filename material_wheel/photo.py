"""Real photo materials for TEXTERIAL.

The user adds their own photo of a surface, says what kind of material
it is, and this module turns that one photo into colour, roughness,
height (used as bump) and metalness maps at the quality the user
chose.  Crop, straighten, uneven-light removal, seamless tiling and
real-world size are all plain controls on the wheel.

Honesty note, also shown in the wheel: a single photo cannot measure
true roughness, metalness or depth.  The colour is the user's photo;
the other maps are made from that photo with authored estimates for
the kind of material the user picked.  Nothing here is a measured
specification, and the source filename travels with the material.

Nothing is selected here either: no kind, no tiling, no quality.  The
functions below only run with choices the user has actually made.
Control *values* start from the picked kind's authored estimates and
neutral photo settings (no crop, no straighten), exactly as a library
recipe carries its authored values once the user picks it.

This is also the seam later upgrades build on: a photo material, like
a library recipe, becomes maps plus settings through ``source.py``,
so wear and layers can work on either without caring where the maps
came from.
"""

import math
import os

# Longest edge kept for a stored photo.  A phone photo can be 4000
# pixels across; Final quality is 1024, so 2048 keeps real room to
# crop and straighten while fitting an 8 GB computer comfortably.
# This is stated in the README, not done quietly.
MAX_SOURCE_EDGE = 2048

PROVENANCE = ("Made from your photo. Roughness, depth and metalness are "
              "authored estimates, not measured.")

# Tiling is the photo's Layout page.  None of these is ever preselected.
TILINGS = {
    "seamless": "Seamless Repeat",
    "mirror": "Mirror Repeat",
    "asis": "Photo As Is",
}
TILING_HELP = {
    "seamless": ("Blends the edges into each other so the photo repeats "
                 "with no visible seam. Seam Blend sets how wide the "
                 "blend is."),
    "mirror": ("Repeats the photo mirrored, edge to edge. No seam and "
               "no blending, but the pattern visibly mirrors."),
    "asis": ("The photo exactly as cropped, seams and all. Good when "
             "the surface is seen once, not repeated."),
}


def _kind(name, help_text, roughness, shine_variation, depth, detail,
          relief, width_cm, metalness=None, clear_layer=None):
    return {
        "name": name, "help": help_text, "roughness": roughness,
        "shine_variation": shine_variation, "depth": depth,
        "detail": detail, "relief": relief, "width_cm": width_cm,
        "metalness": metalness, "clear_layer": clear_layer,
    }


# What the photographed surface is.  The numbers are authored typical
# estimates that start the controls; the user adjusts every one.
KINDS = {
    "wood": _kind("Wood", "Boards, grain, bark, plywood, a table top.",
                  0.62, 0.35, 0.35, 0.65, 0.55, 60.0),
    "stone": _kind("Stone", "Rock, slate, granite, flagstone, a boulder.",
                   0.78, 0.30, 0.55, 0.70, 0.70, 60.0),
    "concrete": _kind("Concrete", "Poured concrete, sidewalk, block, stucco.",
                      0.88, 0.22, 0.40, 0.65, 0.55, 100.0),
    "brick": _kind("Brick", "A brick wall or paving, mortar and all.",
                   0.85, 0.25, 0.60, 0.60, 0.75, 100.0),
    "tile": _kind("Tile", "Floor or wall tile, glazed or matte.",
                  0.32, 0.35, 0.35, 0.50, 0.60, 60.0, clear_layer=0.35),
    "fabric": _kind("Fabric", "Cloth, canvas, denim, upholstery, carpet.",
                    0.92, 0.18, 0.30, 0.80, 0.45, 40.0),
    "leather": _kind("Leather", "Hide, a seat, a jacket, a belt.",
                     0.58, 0.40, 0.30, 0.70, 0.45, 40.0),
    "rubber": _kind("Rubber", "Tyre, mat, seal, grip, hose.",
                    0.90, 0.20, 0.35, 0.65, 0.50, 40.0),
    "plastic": _kind("Plastic", "Moulded plastic, dashboard, case, bin.",
                     0.45, 0.30, 0.20, 0.55, 0.35, 40.0, clear_layer=0.15),
    "metal": _kind("Metal", "Bare metal: steel, aluminium, rust, sheet.",
                   0.42, 0.50, 0.30, 0.65, 0.50, 60.0, metalness=0.9),
    "paint": _kind("Paint", "Painted surface: car paint, a door, a wall.",
                   0.38, 0.35, 0.20, 0.55, 0.35, 60.0, clear_layer=0.45),
    "ground": _kind("Ground", "Dirt, gravel, grass, leaves, sand, asphalt.",
                    0.95, 0.20, 0.65, 0.80, 0.80, 150.0),
}


def _p(name, page, help_text, minimum=0.0, maximum=1.0, unit="%",
       decimals=0, **extra):
    entry = {"name": name, "page": page, "min": minimum, "max": maximum,
             "unit": unit, "decimals": decimals, "help": help_text}
    entry.update(extra)
    return entry


PARAMETERS = {
    "photo_width_cm": _p(
        "Real Width", "Structure",
        "How wide the real surface in your photo is, across, in "
        "centimetres. Measure the real thing if you can; this is what "
        "keeps a brick brick-sized on the model.",
        minimum=1.0, maximum=2000.0, unit="cm", decimals=1, log=True),
    "photo_height_cm": _p(
        "Real Height", "Structure",
        "How tall the real surface in your photo is, in centimetres.",
        minimum=1.0, maximum=2000.0, unit="cm", decimals=1, log=True),
    "crop": _p(
        "Crop", "Structure",
        "Trims the photo in from every edge. Crop out sky, floor, "
        "hands, and anything that is not the surface itself.",
        maximum=0.85),
    "crop_across": _p(
        "Crop Across", "Structure",
        "Slides the cropped area left or right inside the photo. "
        "Does something once Crop is above zero.",
        minimum=-1.0, maximum=1.0),
    "crop_up": _p(
        "Crop Up and Down", "Structure",
        "Slides the cropped area up or down inside the photo. "
        "Does something once Crop is above zero.",
        minimum=-1.0, maximum=1.0),
    "straighten": _p(
        "Straighten", "Structure",
        "Turns the photo to level it, in degrees. The edges trim in "
        "by themselves so no empty corners show.",
        minimum=-45.0, maximum=45.0, unit="degrees", decimals=1),
    "seam_blend": _p(
        "Seam Blend", "Structure",
        "How wide the edge blend is on Seamless Repeat. Wider hides "
        "the seam more and softens more of the photo near the edges.",
        minimum=0.02, maximum=0.5),
    "roughness": _p(
        "Roughness", "Surface",
        "How dull the surface is. Low is shiny and sharp, high is "
        "matte. A photo cannot measure this; it starts from a typical "
        "value for the kind you picked."),
    "shine_variation": _p(
        "Shine Variation", "Surface",
        "How much the shine changes across the photo, with worn and "
        "bright places a little shinier than the dull places."),
    "depth": _p(
        "Surface Depth", "Surface",
        "How deep the relief feels in the light. The relief is read "
        "from your photo's light and dark; it is an estimate, not a "
        "measurement."),
    "detail": _p(
        "Fine Detail", "Surface",
        "How much of the photo's fine grain goes into the relief, "
        "against only the big shapes."),
    "relief": _p(
        "Relief Contrast", "Surface",
        "How strongly light and dark in the photo become high and low "
        "in the relief."),
    "metalness": _p(
        "Metalness", "Surface",
        "How much the surface behaves like bare metal. Dark, rusty "
        "places read as less metal. A photo cannot measure this."),
    "clear_layer": _p(
        "Clear Layer", "Surface",
        "The clear gloss layer over the surface, like glaze or car "
        "clear coat, from none to full."),
    "light_removal": _p(
        "Uneven Light Removal", "Colour",
        "Takes out vignette and lopsided lighting from the photo, so "
        "repeats do not show bright and dark patches. The surface's "
        "own light and dark stays."),
    "brightness": _p(
        "Brightness", "Colour", "Overall brightness of the photo.",
        minimum=0.4, maximum=1.8, unit="x", decimals=2),
    "contrast": _p(
        "Contrast", "Colour",
        "How strongly the light and dark parts of the photo stand apart.",
        minimum=0.4, maximum=1.8, unit="x", decimals=2),
    "colour_strength": _p(
        "Colour Strength", "Colour",
        "How strong the photo's colours are, from grey to vivid.",
        minimum=0.0, maximum=2.0, unit="x", decimals=2),
    "warmth": _p(
        "Warmth", "Colour",
        "Shifts the photo cooler or warmer, for shade or indoor light "
        "that came out blue or orange.",
        minimum=-1.0, maximum=1.0),
}

_PAGES = ("Structure", "Surface", "Colour")


def parameters_for(kind_id, page=None):
    """The controls that belong to a picked kind, in wheel order."""
    kind = KINDS.get(kind_id)
    if kind is None:
        return []
    keys = ["photo_width_cm", "photo_height_cm", "crop", "crop_across",
            "crop_up", "straighten", "seam_blend",
            "roughness", "shine_variation", "depth", "detail", "relief"]
    if kind["metalness"] is not None:
        keys.append("metalness")
    if kind["clear_layer"] is not None:
        keys.append("clear_layer")
    keys += ["light_removal", "brightness", "contrast",
             "colour_strength", "warmth"]
    if page is None:
        return keys
    return [k for k in keys if PARAMETERS[k]["page"] == page]


def starting_values(kind_id, photo):
    """Control values when the user picks a kind: the kind's authored
    estimates, neutral photo settings, and a real height that matches
    the photo's own shape.  Every one is the user's to change."""
    kind = KINDS[kind_id]
    width = float(kind["width_cm"])
    aspect = photo["height"] / max(1, photo["width"])
    values = {
        "photo_width_cm": width,
        "photo_height_cm": max(1.0, min(2000.0, width * aspect)),
        "crop": 0.0, "crop_across": 0.0, "crop_up": 0.0,
        "straighten": 0.0, "seam_blend": 0.22,
        "roughness": kind["roughness"],
        "shine_variation": kind["shine_variation"],
        "depth": kind["depth"], "detail": kind["detail"],
        "relief": kind["relief"],
        "light_removal": 0.6, "brightness": 1.0, "contrast": 1.0,
        "colour_strength": 1.0, "warmth": 0.0,
    }
    if kind["metalness"] is not None:
        values["metalness"] = kind["metalness"]
    if kind["clear_layer"] is not None:
        values["clear_layer"] = kind["clear_layer"]
    return values


# ----------------------------------------------------------------------
# Loading and storing the user's photo
# ----------------------------------------------------------------------

def load_photo(path):
    """Load a photo through Blender itself, so every format Blender
    reads works (JPG, PNG, and the rest).  Returns (photo, "") or
    (None, plain-English problem).  The photo dict holds the pixels
    (sRGB, top row first), its size, and where it came from."""
    import bpy
    import numpy as np

    path = os.path.abspath(os.path.expanduser(path or ""))
    if not os.path.isfile(path):
        return None, "That photo file is not there any more."
    try:
        img = bpy.data.images.load(path, check_existing=False)
    except (RuntimeError, OSError, ValueError):
        return None, ("Blender could not read that file as a photo. "
                      "Try a JPG or PNG.")
    try:
        width, height = int(img.size[0]), int(img.size[1])
        if width < 8 or height < 8:
            return None, ("That file did not read as a usable photo. "
                          "Try a JPG or PNG of the surface.")
        original = (width, height)
        if max(width, height) > MAX_SOURCE_EDGE:
            scale = MAX_SOURCE_EDGE / float(max(width, height))
            img.scale(max(8, round(width * scale)),
                      max(8, round(height * scale)))
            width, height = int(img.size[0]), int(img.size[1])
        pixels = np.empty(width * height * 4, dtype=np.float32)
        img.pixels.foreach_get(pixels)
    finally:
        bpy.data.images.remove(img)
    # Blender rows run bottom to top; everything here is top first.
    # Alpha is set aside on purpose: a surface photo is the surface,
    # and a grey photo simply has equal colour channels.
    array = pixels.reshape(height, width, 4)[::-1, :, :3]
    array = np.ascontiguousarray(np.clip(array, 0.0, 1.0))
    if not np.all(np.isfinite(array)):
        array = np.nan_to_num(array)
    return {
        "pixels": array,
        "width": width, "height": height,
        "original_width": original[0], "original_height": original[1],
        "filename": os.path.basename(path),
        "stored_file": None,       # set when saved in the user config
        "_pyramid": {},
    }, ""


def save_photo_png(photo, path):
    """Store the (sensibly downscaled) source photo itself, so a saved
    material never depends on the original file still being there."""
    import bpy
    import numpy as np

    array = photo["pixels"]
    height, width = array.shape[0], array.shape[1]
    rgba = np.ones((height, width, 4), dtype=np.float32)
    rgba[:, :, :3] = array[::-1]
    img = bpy.data.images.new(".material wheel photo", width, height,
                              alpha=True)
    try:
        img.colorspace_settings.name = "Non-Color"
        img.pixels.foreach_set(np.ascontiguousarray(rgba).ravel())
        img.filepath_raw = path
        img.file_format = "PNG"
        img.save()
    finally:
        bpy.data.images.remove(img)
    return path


def mean_colour(photo):
    import numpy as np
    small = _down_to(photo, 64)
    return [float(c) for c in np.asarray(small).reshape(-1, 3).mean(axis=0)]


# ----------------------------------------------------------------------
# Image work (numpy only, no Blender, so it stays reusable)
# ----------------------------------------------------------------------

def _halve(array):
    import numpy as np
    h, w = array.shape[0] // 2 * 2, array.shape[1] // 2 * 2
    cut = array[:h, :w]
    return (cut[0::2, 0::2] + cut[1::2, 0::2]
            + cut[0::2, 1::2] + cut[1::2, 1::2]) * 0.25


def _down_to(photo, edge):
    """The source at a working size, averaged down properly (never
    point-sampled, which would shimmer) and cached per photo."""
    cache = photo.setdefault("_pyramid", {})
    level, array = 0, photo["pixels"]
    while max(array.shape[:2]) > edge * 2 and min(array.shape[:2]) >= 16:
        level += 1
        if level not in cache:
            cache[level] = _halve(cache.get(level - 1, photo["pixels"]))
        array = cache[level]
    return array


def _resize(array, width, height):
    """Bilinear resize of an HxW or HxWx3 array."""
    import numpy as np
    src_h, src_w = array.shape[:2]
    xs = (np.arange(width) + 0.5) * src_w / width - 0.5
    ys = (np.arange(height) + 0.5) * src_h / height - 0.5
    return _sample(array, xs[None, :] * np.ones((height, 1)),
                   ys[:, None] * np.ones((1, width)))


def _sample(array, xs, ys):
    import numpy as np
    src_h, src_w = array.shape[:2]
    xs = np.clip(xs, 0.0, src_w - 1.0)
    ys = np.clip(ys, 0.0, src_h - 1.0)
    x0 = np.floor(xs).astype(np.int32)
    y0 = np.floor(ys).astype(np.int32)
    x1 = np.minimum(x0 + 1, src_w - 1)
    y1 = np.minimum(y0 + 1, src_h - 1)
    fx = (xs - x0).astype(np.float32)
    fy = (ys - y0).astype(np.float32)
    if array.ndim == 3:
        fx, fy = fx[:, :, None], fy[:, :, None]
    return (array[y0, x0] * (1 - fx) * (1 - fy)
            + array[y0, x1] * fx * (1 - fy)
            + array[y1, x0] * (1 - fx) * fy
            + array[y1, x1] * fx * fy)


def _blur(array, radius):
    """Wide soft blur by shrinking and regrowing; edges hold their own
    colour instead of darkening."""
    h, w = array.shape[:2]
    small_w = max(2, int(round(w / max(1.0, radius))))
    small_h = max(2, int(round(h / max(1.0, radius))))
    work = array
    while max(work.shape[:2]) > max(small_w, small_h) * 2 \
            and min(work.shape[:2]) >= 8:
        work = _halve(work)
    return _resize(_resize(work, small_w, small_h), w, h)


def _cropped(photo, values, size):
    """Crop, slide and straighten, sampled straight at the working
    size.  Straightening trims the edges in by exactly enough that no
    empty corner can show."""
    import numpy as np

    crop = max(0.0, min(0.85, float(values.get("crop", 0.0))))
    keep = 1.0 - crop
    aspect = photo["height"] / max(1, photo["width"])
    out_w = int(size)
    out_h = max(16, int(round(size * aspect)))
    source = _down_to(photo, max(out_w, out_h))
    src_h, src_w = source.shape[:2]

    angle = math.radians(float(values.get("straighten", 0.0)))
    cos_a, sin_a = abs(math.cos(angle)), abs(math.sin(angle))
    # Largest same-shape rectangle that fits turned inside the photo.
    fit = min(1.0 / (cos_a + aspect * sin_a),
              1.0 / (cos_a + sin_a / max(aspect, 1e-6))) if sin_a else 1.0
    rect_w = src_w * keep * fit
    rect_h = src_h * keep * fit
    foot_w = rect_w * cos_a + rect_h * sin_a
    foot_h = rect_w * sin_a + rect_h * cos_a
    slack_x = max(0.0, (src_w - foot_w) / 2.0)
    slack_y = max(0.0, (src_h - foot_h) / 2.0)
    centre_x = src_w / 2.0 + float(values.get("crop_across", 0.0)) * slack_x
    centre_y = src_h / 2.0 - float(values.get("crop_up", 0.0)) * slack_y

    us = ((np.arange(out_w) + 0.5) / out_w - 0.5) * rect_w
    vs = ((np.arange(out_h) + 0.5) / out_h - 0.5) * rect_h
    u = us[None, :] * np.ones((out_h, 1))
    v = vs[:, None] * np.ones((1, out_w))
    cos_r, sin_r = math.cos(-angle), math.sin(-angle)
    xs = centre_x + u * cos_r - v * sin_r - 0.5
    ys = centre_y + u * sin_r + v * cos_r - 0.5
    return _sample(source, xs, ys).astype(np.float32)


def _remove_uneven_light(array, strength):
    """Divide out the photo's broad lighting (vignette, one side
    brighter) while keeping the surface's own light and dark.  The
    broad light is read from brightness alone, so colours do not
    shift."""
    import numpy as np
    if strength <= 0.0:
        return array
    luminance = array @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    broad = _blur(luminance, max(8.0, max(array.shape[:2]) / 6.0))
    mean = float(broad.mean()) or 0.5
    gain = (mean / np.maximum(broad, 0.02)) ** float(strength)
    gain = np.clip(gain, 0.35, 3.0)
    return np.clip(array * gain[:, :, None], 0.0, 1.0)


def _seamless(array, blend):
    """Blend each edge into the opposite side of the photo.

    The photo is mixed with a copy of itself rolled by half in both
    directions, fully rolled at the very edges and fully original in
    the middle.  At the join, neighbouring pixels were neighbours in
    the original photo, so the repeat is genuinely continuous; the
    blend width is the user's Seam Blend control."""
    import numpy as np
    h, w = array.shape[:2]
    rolled = np.roll(array, (h // 2, w // 2), axis=(0, 1))

    def weight(count):
        edge = np.minimum(np.arange(count), np.arange(count)[::-1]) + 0.5
        t = np.clip(edge / max(1.0, blend * count), 0.0, 1.0)
        return (1.0 - t * t * (3.0 - 2.0 * t)).astype(np.float32)

    wgt = np.maximum(weight(w)[None, :], weight(h)[:, None])
    if array.ndim == 3:
        wgt = wgt[:, :, None]
    return array * (1.0 - wgt) + rolled * wgt


def _colour_adjust(array, values):
    import numpy as np
    warmth = float(values.get("warmth", 0.0))
    if warmth:
        array = array * np.array(
            [1.0 + 0.18 * warmth, 1.0 + 0.04 * warmth,
             1.0 - 0.18 * warmth], np.float32)
    strength = float(values.get("colour_strength", 1.0))
    if strength != 1.0:
        grey = (array @ np.array([0.2126, 0.7152, 0.0722],
                                 np.float32))[:, :, None]
        array = grey + (array - grey) * strength
    contrast = float(values.get("contrast", 1.0))
    if contrast != 1.0:
        mean = float(array.mean())
        array = mean + (array - mean) * contrast
    array = array * float(values.get("brightness", 1.0))
    return np.clip(array, 0.0, 1.0)


def _normalised(field):
    """A field stretched to its own real range, gently (the darkest
    and brightest few percent do not get to rule the whole map)."""
    import numpy as np
    low, high = np.percentile(field, (2.0, 98.0))
    if high - low < 1e-5:
        return np.full(field.shape, 0.5, np.float32)
    return np.clip((field - low) / (high - low), 0.0, 1.0).astype(np.float32)


def process_colour(photo, values, tiling, size):
    """The photo cropped, straightened, light-corrected, adjusted and
    tiled: the colour map, and what the wheel preview shows."""
    array = _cropped(photo, values, size)
    array = _remove_uneven_light(
        array, float(values.get("light_removal", 0.0)))
    array = _colour_adjust(array, values)
    if tiling == "seamless":
        array = _seamless(array, float(values.get("seam_blend", 0.22)))
    # Mirror Repeat is Blender's own mirrored repeat at apply time, so
    # the map itself stays the true photo; Photo As Is is left alone.
    import numpy as np
    return np.clip(array, 0.0, 1.0).astype(np.float32)


def generate_maps(photo, kind_id, values, tiling, size):
    """Colour, roughness, height and metalness from the user's photo.

    Height is a height map driving bump, not a normal map.  Relief is
    read from the photo's light and dark (dark places such as mortar,
    grain and pores sit low), roughness starts at the kind's typical
    value and moves with the photo, and metalness exists only where
    the kind is bare metal.  Estimates, stated as estimates.
    """
    import numpy as np

    kind = KINDS[kind_id]
    colour = process_colour(photo, values, tiling, size)
    luminance = colour @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    shapes = _normalised(_blur(luminance, max(4.0, size / 64.0)))
    fine = _normalised(luminance)
    detail = float(values.get("detail", kind["detail"]))
    relief = float(values.get("relief", kind["relief"]))
    height = shapes * (1.0 - 0.65 * detail) + fine * (0.65 * detail)
    height = np.clip(0.5 + (height - 0.5) * (0.25 + 1.5 * relief),
                     0.0, 1.0)

    base = float(values.get("roughness", kind["roughness"]))
    variation = float(values.get("shine_variation",
                                 kind["shine_variation"]))
    # Bright, worn places a little shinier; low, dark places duller.
    roughness = np.clip(base + (0.5 - fine) * 0.45 * variation
                        + (0.5 - height) * 0.18 * variation, 0.02, 1.0)

    if kind["metalness"] is not None:
        metal = float(values.get("metalness", kind["metalness"]))
        # Rust and grime read warm and dark; bare metal reads neutral.
        warmth = np.clip((colour[:, :, 0] - colour[:, :, 2]) * 2.2,
                         0.0, 1.0)
        metalness = np.clip(metal * (1.0 - 0.75 * warmth)
                            * (0.72 + 0.28 * fine), 0.0, 1.0)
    else:
        metalness = np.zeros(luminance.shape, np.float32)

    return {
        "albedo": colour,
        "roughness": roughness.astype(np.float32),
        "height": height.astype(np.float32),
        "metalness": metalness.astype(np.float32),
    }


def repeat_preview(photo, values, tiling, size=256):
    """The photo repeated 2 by 2 exactly as the chosen tiling repeats
    it, so seams (or their absence) are visible before applying.
    With no tiling chosen yet it shows the plain repeat, seams and
    all, and the wheel says so."""
    import numpy as np
    one = process_colour(photo, values, tiling, max(32, size // 2))
    if tiling == "mirror":
        top = np.concatenate([one, one[:, ::-1]], axis=1)
        bottom = np.concatenate([one[::-1], one[::-1, ::-1]], axis=1)
        return np.concatenate([top, bottom], axis=0)
    return np.tile(one, (2, 2, 1))
