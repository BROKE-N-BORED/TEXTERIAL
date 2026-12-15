"""One material source, whatever it came from.

A library recipe and a user's photo material both become the same
thing here: maps (colour, roughness, height, metalness) plus the
settings the Blender adapter needs (real-world size, depth, clear
layer, repeat behaviour, provenance, and the state to remember).
The adapter applies a source without caring which kind it is, and
later upgrades (model-aware wear, then layers and hand painting) can
take a source, work on its maps, and hand it back, for library and
photo materials alike.

A source is only built from choices the user has made; this module
selects nothing and invents no quality, mapping, kind, or tiling.
"""

from . import photo as photo_module
from . import textures
from . import wear as wear_module


def library_source(recipe, values, layout, size, maps=None):
    if maps is None:
        maps = textures.generate_maps(recipe, dict(values),
                                      layout=layout, size=size)
    scale_cm = max(0.1, float(values.get("scale_cm",
                                         recipe.get("scale_cm", 50.0))))
    transmission = float(recipe.get("transmission", 0.0))
    if transmission > 0.0 and "clarity" in values:
        transmission *= max(0.0, min(1.0, float(values["clarity"])))
    clearcoat = float(recipe.get("clearcoat", 0.0))
    return {
        "kind": "library",
        "id": recipe["id"],
        "name": recipe["name"],
        "maps": maps,
        "width_cm": scale_cm,
        "height_cm": scale_cm,
        # The recipe's own size: one UV repeat before Real-World Size.
        "uv_width_cm": float(recipe.get("scale_cm", scale_cm)),
        "uv_height_cm": float(recipe.get("scale_cm", scale_cm)),
        "depth": float(values.get("depth", 0.35)),
        "ior": float(recipe.get("ior", 1.5)),
        "transmission": transmission,
        # The Finish control is the clear layer itself, but only on
        # materials that carry one; elsewhere finish already shapes
        # the roughness map.
        "clear_layer": (max(0.0, min(1.0, float(values.get("finish", 0.0))))
                        if clearcoat > 0.0 else 0.0),
        "extension": "REPEAT",
        "color": list(recipe.get("color", [0.6, 0.6, 0.6]))[:3],
        "provenance": recipe.get("provenance", ""),
        "wear_context": wear_module.context_for_recipe(recipe),
        "state": {
            "source": "library",
            "material_id": recipe["id"],
            "layout": layout,
            "values": {str(k): float(v) for k, v in dict(values).items()},
        },
    }


def photo_source(photo, kind_id, values, tiling, size, name=None):
    """The user's photo as a source.  ``kind_id`` and ``tiling`` are
    the user's own choices; callers refuse before this when either
    is missing, so there is no fallback kind or tiling here."""
    maps = photo_module.generate_maps(photo, kind_id, dict(values),
                                      tiling, size)
    kind = photo_module.KINDS[kind_id]
    width_cm = max(0.1, float(values["photo_width_cm"]))
    height_cm = max(0.1, float(values["photo_height_cm"]))
    return {
        "kind": "photo",
        "id": "photo:" + photo["filename"],
        "name": name or ("Photo %s" % kind["name"]),
        "maps": maps,
        "width_cm": width_cm,
        "height_cm": height_cm,
        # A UV map has no metres in it, so the photo at the size the
        # user first measured is one repeat; changing Real Width or
        # Real Height afterwards scales from the kind's starting size
        # in the same spirit as a library recipe.
        "uv_width_cm": float(kind["width_cm"]),
        "uv_height_cm": float(kind["width_cm"])
        * photo["height"] / max(1, photo["width"]),
        "depth": float(values.get("depth", kind["depth"])),
        "ior": 1.5,
        "transmission": 0.0,
        "clear_layer": max(0.0, min(1.0,
                                    float(values.get("clear_layer", 0.0)))),
        "extension": "MIRROR" if tiling == "mirror" else "REPEAT",
        "color": photo_module.mean_colour(photo),
        "provenance": photo_module.PROVENANCE,
        "wear_context": wear_module.context_for_photo_kind(kind_id),
        "state": {
            "source": "photo",
            "photo_filename": photo["filename"],
            "photo_kind": kind_id,
            "tiling": tiling,
            "values": {str(k): float(v) for k, v in dict(values).items()},
        },
    }
