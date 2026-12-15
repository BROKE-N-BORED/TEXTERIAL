"""The radial TEXTERIAL, drawn over the 3D viewport.

UI authority is Joshua's wheel video: a large dark translucent disc,
categories on the inner ring, visual swatches and controls on the
outer ring, the current value in the centre dial with an orange arc,
a breadcrumb bar on top, and Surprise / Save / Close below. The model
stays visible and changes live while the user picks and drags.

Nothing is selected when the wheel opens: no category, family,
material, layout, parameter, preset, quality, or mapping, and the
model is not touched. There is no hidden quality or mapping either:
a material picked first stays clearly picked while the wheel asks
for the missing choices, and it goes on the model as soon as the
last one is made.

The state and every action live in :class:`WheelState`, apart from the
modal operator, so the same logic the mouse drives can be driven and
checked from a script (see ``STATE`` at the bottom).
"""

import math
import random
import time

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from . import adapter, core, presets
from . import layers as layers_module
from . import photo as photo_module
from . import source as source_module
from . import wear as wear_module

# Thirteen segments: Layers and Paint sit between Age and Wear, the
# order the work happens in, and the ring labels are a step smaller
# so every name stays readable (checked in the screenshots).
INNER_PAGES = ("Family", "Photo", "Material", "Layout", "Structure",
               "Surface", "Colour", "Age", "Layers", "Paint", "Wear",
               "Quality", "Saved")
PARAM_PAGES = ("Structure", "Surface", "Colour", "Age", "Layers",
               "Paint", "Wear")
PER_PAGE = 16

DISC = (0.045, 0.050, 0.060, 0.86)
DISC_EDGE = (0.22, 0.24, 0.27, 0.9)
SEGMENT = (0.115, 0.125, 0.145, 0.97)
SEGMENT_HOVER = (0.18, 0.19, 0.22, 0.97)
CENTRE = (0.07, 0.075, 0.09, 0.98)
PILL = (0.105, 0.11, 0.13, 0.95)
PILL_HOVER = (0.19, 0.20, 0.24, 0.97)
ORANGE = (1.0, 0.48, 0.12, 1.0)
ORANGE_DARK = (0.16, 0.07, 0.02, 1.0)
TEXT = (0.93, 0.94, 0.96, 1.0)
MUTED = (0.66, 0.69, 0.74, 1.0)
FAINT = (0.45, 0.48, 0.53, 1.0)


def _rgb(value, fallback=(0.6, 0.6, 0.6)):
    if isinstance(value, str):
        text = value.lstrip("#")
        try:
            return tuple(int(text[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
        except ValueError:
            return fallback
    if value:
        parts = [float(v) for v in list(value)[:3]]
        if parts and max(parts) > 1.0:
            parts = [v / 255.0 for v in parts]
        while len(parts) < 3:
            parts.append(0.6)
        return tuple(parts)
    return fallback


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, float(value)))


def _recipe_of(item):
    """Core lists may hand back recipes or ids; accept both."""
    if isinstance(item, str):
        return core.get_material(item)
    return item


# ----------------------------------------------------------------------
# State and actions (no drawing, no events: scriptable and testable)
# ----------------------------------------------------------------------

class WheelState:
    def __init__(self):
        self.reset()

    def reset(self):
        self.page = None            # inner-ring page, or "Search"
        self.family_id = None
        self.material_id = None
        self.layout = None
        self.values = {}
        self.param_key = None
        self.preset_id = None
        self.editing_preset_id = None
        self.photo = None           # the user's photo, once added
        self.photo_kind = None      # never chosen for the user
        self.tiling = None          # never chosen for the user
        self.photo_name = None
        self.quality = None         # never chosen for the user
        self.mapping = None         # never chosen for the user
        self.wear_enabled = []      # no wear effect is on, ever, until clicked
        self.wear_values = {}       # dials exist only for effects that are on
        self.wear_effect = None     # effect whose dials are showing
        self.layers = []            # no stack until the user builds one
        self.layer_uid = None
        self.layer_view = None
        self.layer_draft = None
        self.layer_family = None
        self.weld_paint = None
        self.paint_target = None    # nothing to paint is preselected
        self.paint_pending = None
        self.paint_mode = None      # Paint or Erase is the user's pick
        self.paint_values = {}
        self.paint_view = None
        self.paint_session = None
        self._uv_purpose = None
        self.page_index = 0
        self.search_text = ""
        self.search_results = []
        self.search_photo_results = []
        self.mode = None            # None, "search", "naming"
        self.name_text = ""
        self.confirm_delete = False
        self._status = ""
        self.status_time = 0.0
        self.hover = None
        self.applied_once = False
        self.pending_apply = False
        self.last_apply = 0.0
        self._presets = None
        self._source_cache = (None, None)

    @property
    def status(self):
        return self._status

    @status.setter
    def status(self, message):
        self._status = message
        self.status_time = time.monotonic()

    def set_status(self, message):
        self.status = message

    # -- lookups -------------------------------------------------------
    @property
    def recipe(self):
        if self.material_id:
            return core.get_material(self.material_id)
        return None

    @property
    def is_photo(self):
        return self.photo is not None and not self.material_id

    def photo_display_name(self):
        if self.photo_name:
            return self.photo_name
        if self.photo_kind in photo_module.KINDS:
            return "Photo %s" % photo_module.KINDS[self.photo_kind]["name"]
        return self.photo["filename"] if self.photo else ""

    def spec(self, key):
        """The control's own description: photo controls carry photo
        meanings (Contrast is a multiplier, not a percent)."""
        if key in layers_module.PARAMETERS:
            return layers_module.PARAMETERS[key]
        if self.page == "Layers" and self.current_layer() is not None:
            return layers_module.spec_for(self.current_layer(), key)
        if key in wear_module.PARAMETERS:
            return wear_module.PARAMETERS[key]
        if self.is_photo and key in photo_module.PARAMETERS:
            return photo_module.PARAMETERS[key]
        return core.PARAMETERS[key]

    def wear_context(self):
        """What kind of surface is picked, for the wear that belongs
        to it.  Nothing picked, or a photo with no kind yet, is None."""
        if self.is_photo:
            if self.photo_kind in photo_module.KINDS:
                return wear_module.context_for_photo_kind(self.photo_kind)
            return None
        recipe = self.recipe
        return wear_module.context_for_recipe(recipe) if recipe else None

    def base_colour(self):
        if self.is_photo:
            return photo_module.mean_colour(self.photo)
        recipe = self.recipe
        if not recipe:
            return None
        if "colour_red" in self.values:
            return [self.values["colour_red"], self.values["colour_green"],
                    self.values["colour_blue"]]
        return list(recipe.get("color", [0.6, 0.6, 0.6]))[:3]

    def _clear_wear(self):
        self.wear_enabled = []
        self.wear_values = {}
        self.wear_effect = None

    def family(self):
        for fam in core.FAMILIES:
            if fam["id"] == self.family_id:
                return fam
        return None

    def saved_presets(self, refresh=False):
        if self._presets is None or refresh:
            self._presets = presets.load_presets()
        return self._presets

    def breadcrumb(self):
        parts = []
        if self.is_photo:
            parts = ["Photo", self.photo_display_name()]
            if self.tiling in photo_module.TILINGS:
                parts.append(photo_module.TILINGS[self.tiling])
            if self.page == "Search" and self.search_text:
                parts = ["Search", self.search_text]
            return "  -  ".join(parts)
        if self.family_id:
            parts.append(core.family_name(self.family_id))
        recipe = self.recipe
        if recipe:
            parts.append(recipe["name"])
            if self.layout:
                parts.append(self.layout)
        if self.page == "Search" and self.search_text:
            parts = ["Search", self.search_text]
        return "  -  ".join(parts) if parts else "TEXTERIAL"

    def parameters(self, page):
        if page == "Layers":
            layer = self.current_layer()
            if layer and self.layer_view == "controls":
                return layers_module.control_keys(layer)
            return []
        if page == "Paint":
            if self.paint_view == "brush" and self.paint_values:
                return ["brush_size", "brush_softness", "brush_strength"]
            return []
        if page == "Wear":
            if self.wear_effect in self.wear_enabled:
                return wear_module.control_keys(self.wear_effect)
            return []
        if self.is_photo:
            return photo_module.parameters_for(self.photo_kind, page)
        recipe = self.recipe
        if not recipe:
            return []
        keys = core.parameters_for(recipe, page) or []
        if not keys:
            keys = [k for k in (core.parameters_for(recipe) or [])
                    if core.PARAMETERS.get(k, {}).get("page") == page]
        return [k for k in keys if k in core.PARAMETERS]

    # -- applying ------------------------------------------------------
    def missing_choices(self):
        missing = []
        if self.is_photo:
            if self.photo_kind not in photo_module.KINDS:
                missing.append("kind")
            if self.tiling not in photo_module.TILINGS:
                missing.append("tiling")
        if self.quality not in adapter.QUALITIES:
            missing.append("quality")
        if self.mapping not in adapter.MAPPINGS:
            missing.append("mapping")
        return missing

    def choice_guidance(self):
        missing = self.missing_choices()
        if self.is_photo and missing:
            wanted = []
            if "kind" in missing:
                wanted.append("what kind of material it is on Photo")
            if "tiling" in missing:
                wanted.append("how it repeats on Layout")
            if "quality" in missing and "mapping" in missing:
                wanted.append("a quality and how it fits on Quality")
            elif "quality" in missing:
                wanted.append("a quality on Quality")
            elif "mapping" in missing:
                wanted.append("how it fits on Quality")
            return "Choose " + ", then ".join(wanted) + "."
        if missing == ["quality", "mapping"]:
            return "Choose a quality and how it fits on Quality."
        if missing == ["quality"]:
            return "Choose a quality on Quality."
        if missing == ["mapping"]:
            return "Choose how it fits on Quality."
        return ""

    def pending_message(self):
        """Plain next step while a picked material waits for the
        user's own quality and mapping choices; empty otherwise."""
        guidance = self.choice_guidance()
        if not guidance:
            return ""
        if self.is_photo:
            return ("Your photo is not on the model yet. %s" % guidance)
        recipe = self.recipe
        if not recipe:
            return ""
        return ("%s picked, not on the model yet. %s"
                % (recipe["name"], guidance))

    def apply_current(self, context=None, pack=True):
        recipe = self.recipe
        if not recipe and not self.is_photo:
            return False, ""
        if self.missing_choices():
            message = self.pending_message()
            self.set_status(message)
            self.pending_apply = False
            return False, message
        context = context or bpy.context
        wear = wear_module.snapshot(self.wear_enabled,
                                    self.wear_values) or None
        # A wear dial does not change the material's own maps, so
        # the built source is kept while its own choices stand.
        cache_key = (
            self.material_id, id(self.photo), self.photo_kind,
            self.layout, self.tiling, self.quality,
            self.photo_display_name() if self.is_photo else "",
            tuple(sorted((k, float(v)) for k, v in self.values.items())))
        if self._source_cache[0] == cache_key:
            built = self._source_cache[1]
        elif self.is_photo:
            built = source_module.photo_source(
                self.photo, self.photo_kind, self.values, self.tiling,
                adapter.QUALITIES[self.quality],
                name=self.photo_display_name())
            self._source_cache = (cache_key, built)
        else:
            built = source_module.library_source(
                recipe, self.values, self.layout or "Solid",
                adapter.QUALITIES[self.quality])
            self._source_cache = (cache_key, built)
        ok, message, _objects = adapter.apply_source(
            context, built, quality=self.quality,
            mapping=self.mapping, pack=pack,
            switch_shading=not self.applied_once, wear=wear,
            stack=self.layers or None, weld_paint=self.weld_paint)
        self.set_status(message)
        self.last_apply = time.monotonic()
        self.pending_apply = False
        if ok:
            self.applied_once = True
        return ok, message

    def _apply_throttled(self, context):
        now = time.monotonic()
        if now - self.last_apply >= 0.09:
            self.apply_current(context, pack=False)
        else:
            self.pending_apply = True

    def flush_pending(self, context=None, pack=False):
        if self.pending_apply:
            self.apply_current(context, pack=pack)

    # -- picking -------------------------------------------------------
    def pick_page(self, page):
        self.page = page
        self.page_index = 0
        self.confirm_delete = False
        if page in ("Saved", "Photo"):
            self.saved_presets(refresh=True)
        if page == "Layers":
            if self.layer_draft is None:
                self.layer_view = "stack"
            self.param_key = None
        elif page == "Paint":
            if self.paint_target is None and self.paint_pending is None:
                self.paint_view = "targets"
            self.param_key = None
        elif page == "Wear":
            # The inner ring always lands on the effects themselves;
            # an effect's dials are one click in.
            self.wear_effect = None
            self.param_key = None
        elif page in PARAM_PAGES:
            if self.param_key not in self.parameters(page):
                self.param_key = None
        elif page != "Search":
            self.param_key = None

    def pick_family(self, family_id, advance=True):
        if family_id != self.family_id and not self.is_photo:
            recipe = self.recipe
            if recipe is None or recipe.get("family") != family_id:
                self.material_id = None
                self.layout = None
                self.values = {}
                self.param_key = None
                self.preset_id = None
                self.editing_preset_id = None
                self._clear_wear()
                self._clear_stack()
        self.family_id = family_id
        self.page_index = 0
        if advance:
            self.page = "Material"

    def pick_material(self, material_id, context=None, apply=True):
        recipe = core.get_material(material_id)
        if not recipe:
            return False
        self.family_id = recipe["family"]
        self.material_id = recipe["id"]
        self.photo = None
        self.photo_kind = None
        self.tiling = None
        self.photo_name = None
        layouts = list(recipe.get("layouts") or ["Solid"])
        self.layout = layouts[0]
        self.values = dict(core.default_values(recipe))
        self.param_key = None
        self.preset_id = None
        self.editing_preset_id = None
        self.confirm_delete = False
        self._clear_wear()
        self._clear_stack()
        if apply:
            self.apply_current(context, pack=True)
        return True

    def pick_layout(self, layout, context=None):
        self.layout = layout
        if self.recipe:
            self.apply_current(context, pack=True)

    def pick_quality(self, quality, context=None):
        if quality in adapter.QUALITIES:
            self.quality = quality
            if self.recipe or self.is_photo:
                self.apply_current(context, pack=True)
            elif self.mapping:
                self.status = "Quality and fit chosen. Pick a material."
            else:
                self.status = ("%s quality chosen. Choose how it fits "
                               "here, or pick a material." % quality)

    def pick_mapping(self, mapping, context=None):
        if mapping in adapter.MAPPINGS:
            self.mapping = mapping
            if self.recipe or self.is_photo:
                self.apply_current(context, pack=True)
            elif self.quality:
                self.status = "Quality and fit chosen. Pick a material."
            else:
                self.status = ("%s chosen. Choose a quality here, or "
                               "pick a material."
                               % adapter.MAPPINGS[mapping])

    def add_photo(self, path):
        """The user's own photo becomes the current material, with
        nothing about it chosen yet: no kind, no repeat, and quality
        and fit stay whatever the user has or has not chosen."""
        loaded, problem = photo_module.load_photo(path)
        if loaded is None:
            self.status = problem
            return False
        self.photo = loaded
        self.photo_kind = None
        self.tiling = None
        self.photo_name = None
        self.material_id = None
        self.family_id = None
        self.layout = None
        self.values = {}
        self.param_key = None
        self.preset_id = None
        self.editing_preset_id = None
        self.confirm_delete = False
        self._clear_wear()
        self._clear_stack()
        self.page = "Photo"
        self.page_index = 0
        self.status = ("Photo added: %s. Choose what kind of material "
                       "it is." % loaded["filename"])
        return True

    def pick_photo_kind(self, kind_id, context=None):
        if not self.is_photo or kind_id not in photo_module.KINDS:
            return False
        kept = {k: v for k, v in self.values.items()
                if k in ("photo_width_cm", "photo_height_cm", "crop",
                         "crop_across", "crop_up", "straighten",
                         "seam_blend", "light_removal", "brightness",
                         "contrast", "colour_strength", "warmth")}
        self.photo_kind = kind_id
        self.values = photo_module.starting_values(kind_id, self.photo)
        if kept:
            # Changing your mind about the kind keeps your crop and
            # colour work; only the surface estimates start again.
            self.values.update(kept)
        self.param_key = None
        allowed = wear_module.effects_for(self.wear_context())
        self.wear_enabled = [e for e in self.wear_enabled if e in allowed]
        self.wear_values = {k: v for k, v in self.wear_values.items()
                            if any(k.startswith("wear_%s_" % e)
                                   for e in self.wear_enabled)}
        if self.wear_effect not in self.wear_enabled:
            self.wear_effect = None
        self.apply_current(context, pack=True)
        return True

    def pick_tiling(self, tiling, context=None):
        if self.is_photo and tiling in photo_module.TILINGS:
            self.tiling = tiling
            self.apply_current(context, pack=True)

    def pick_param(self, key):
        if key in core.PARAMETERS or key in wear_module.PARAMETERS \
                or key in layers_module.PARAMETERS \
                or key in photo_module.PARAMETERS:
            self.param_key = key

    # -- model-aware wear ----------------------------------------------
    def pick_wear_effect(self, effect_id, context=None):
        """Clicking an effect is the one thing that turns it on.  Its
        dials start at authored values at this moment, exactly as a
        picked material carries its recipe; clicking an effect that
        is already on just opens its dials again."""
        wear_context = self.wear_context()
        if effect_id not in wear_module.effects_for(wear_context):
            return False
        if effect_id not in self.wear_enabled:
            self.wear_enabled.append(effect_id)
            self.wear_values.update(wear_module.starting_values(
                effect_id, wear_context, self.base_colour()))
            self.wear_effect = effect_id
            self.param_key = None
            ok, _message = self.apply_current(context, pack=True)
            if ok:
                self.status = ("%s on, placed by the model's own shape. "
                               "Drag a dial to change it."
                               % wear_module.EFFECTS[effect_id]["name"])
        else:
            self.wear_effect = effect_id
            self.param_key = None
        self.page = "Wear"
        self.page_index = 0
        return True

    def turn_off_wear(self, effect_id, context=None):
        if effect_id not in self.wear_enabled:
            return False
        self.wear_enabled.remove(effect_id)
        self.wear_values = {k: v for k, v in self.wear_values.items()
                            if not k.startswith("wear_%s_" % effect_id)}
        self.wear_effect = None
        self.param_key = None
        ok, _message = self.apply_current(context, pack=True)
        if ok:
            self.status = ("%s off."
                           % wear_module.EFFECTS[effect_id]["name"])
        return True

    def remove_all_wear(self, context=None):
        self._clear_wear()
        self.param_key = None
        ok, _message = self.apply_current(context, pack=True)
        if ok:
            self.status = "All wear removed. The material itself stays."
        return True

    # -- layers --------------------------------------------------------
    def _clear_stack(self):
        self.layers = []
        self.layer_uid = None
        self.layer_view = None
        self.layer_draft = None
        self.layer_family = None
        self.weld_paint = None
        self.paint_target = None
        self.paint_pending = None
        self.paint_mode = None
        self.paint_values = {}
        self.paint_view = None

    def current_layer(self):
        for layer in self.layers:
            if layer["uid"] == self.layer_uid:
                return layer
        return None

    def _base_name(self):
        if self.is_photo:
            return self.photo_display_name()
        recipe = self.recipe
        return recipe["name"] if recipe else ""

    def _selected_model(self, context=None):
        context = context or bpy.context
        meshes = adapter.selected_meshes(context)
        active = getattr(context, "active_object", None)
        if active in meshes:
            return active
        return meshes[0] if meshes else None

    def start_add_layer(self):
        if not self.recipe and not self.is_photo:
            self.status = "Pick a base material, or add a photo, first."
            return False
        self.layer_draft = {}
        self.layer_view = "role"
        self.param_key = None
        self.page_index = 0
        self.status = "What job is this layer doing?"
        return True

    def pick_layer_role(self, role):
        if self.layer_draft is None or role not in layers_module.ROLES:
            return False
        self.layer_draft = {"role": role}
        self.layer_view = "source"
        self.page_index = 0
        return True

    def _draft_to_mask(self, layer):
        self.layer_draft["layer"] = layer
        self.layer_view = "mask"
        self.page_index = 0
        self.status = ("Where does %s show? Choose its mask; nothing "
                       "is chosen for you." % layer["name"])
        return True

    def pick_layer_source(self, kind):
        if not self.layer_draft or "role" not in self.layer_draft:
            return False
        role = self.layer_draft["role"]
        self.page_index = 0
        if kind == "library":
            self.layer_view = "family"
        elif kind == "photo":
            self.saved_presets(refresh=True)
            self.layer_view = "photo"
        elif kind == "colour":
            return self._draft_to_mask(layers_module.colour_layer(role))
        elif kind == "clear":
            return self._draft_to_mask(layers_module.clear_layer())
        else:
            return False
        return True

    def pick_layer_family(self, family_id):
        self.layer_family = family_id
        self.layer_view = "material"
        self.page_index = 0
        return True

    def _library_layer(self, recipe, layout):
        role = self.layer_draft["role"]
        layer = layers_module.make_layer(
            role, "library",
            "%s: %s" % (layers_module.ROLES[role]["name"], recipe["name"]),
            dict(core.default_values(recipe)),
            material_id=recipe["id"], layout=layout)
        return self._draft_to_mask(layer)

    def pick_layer_material(self, material_id):
        recipe = core.get_material(material_id)
        if not recipe or not self.layer_draft:
            return False
        layouts = list(recipe.get("layouts") or ["Solid"])
        if len(layouts) > 1:
            self.layer_draft["material_id"] = material_id
            self.layer_view = "layout"
            self.page_index = 0
            self.status = "How is the %s laid out?" % recipe["name"]
            return True
        return self._library_layer(recipe, layouts[0])

    def pick_layer_layout(self, layout):
        recipe = core.get_material((self.layer_draft or {}).get(
            "material_id"))
        if not recipe:
            return False
        return self._library_layer(recipe, layout)

    def add_layer_photo(self, path):
        loaded, problem = photo_module.load_photo(path)
        if loaded is None or not self.layer_draft:
            self.status = problem or "Start the layer again on Layers."
            return False
        self.layer_draft["photo"] = loaded
        self.layer_view = "photo_kind"
        self.page = "Layers"
        self.page_index = 0
        self.status = ("Photo added: %s. Choose what kind of material "
                       "it is." % loaded["filename"])
        return True

    def pick_layer_photo_kind(self, kind_id):
        if not self.layer_draft or kind_id not in photo_module.KINDS:
            return False
        self.layer_draft["photo_kind"] = kind_id
        self.layer_view = "photo_tiling"
        self.page_index = 0
        return True

    def pick_layer_tiling(self, tiling):
        draft = self.layer_draft or {}
        if tiling not in photo_module.TILINGS or "photo" not in draft:
            return False
        role = draft["role"]
        layer = layers_module.make_layer(
            role, "photo",
            "%s: Photo %s" % (layers_module.ROLES[role]["name"],
                               photo_module.KINDS[draft["photo_kind"]]["name"]),
            photo_module.starting_values(draft["photo_kind"],
                                         draft["photo"]),
            photo=draft["photo"], photo_kind=draft["photo_kind"],
            tiling=tiling)
        return self._draft_to_mask(layer)

    def pick_saved_photo_layer(self, preset):
        if not self.layer_draft:
            return False
        path = presets.photo_path(preset.get("photo_file"))
        loaded, _problem = photo_module.load_photo(path or "")
        if loaded is None or preset.get("photo_kind") not in \
                photo_module.KINDS or preset.get("tiling") not in \
                photo_module.TILINGS:
            self.status = ("That saved photo material is missing its "
                           "photo or its choices.")
            return False
        loaded["filename"] = preset.get("photo_filename",
                                        loaded["filename"])
        values = photo_module.starting_values(preset["photo_kind"], loaded)
        values.update({k: float(v) for k, v in
                       (preset.get("values") or {}).items()
                       if k in photo_module.PARAMETERS})
        role = self.layer_draft["role"]
        layer = layers_module.make_layer(
            role, "photo", "%s: %s" % (layers_module.ROLES[role]["name"],
                                       preset["name"]),
            values, photo=loaded, photo_kind=preset["photo_kind"],
            tiling=preset["tiling"])
        return self._draft_to_mask(layer)

    def add_decal(self, path):
        if not self.layer_draft:
            self.status = "Start the layer again on Layers."
            return False
        import os
        path = os.path.abspath(os.path.expanduser(path or ""))
        try:
            img = bpy.data.images.load(path, check_existing=False)
        except (RuntimeError, OSError, ValueError):
            self.status = ("Blender could not read that image. Try a "
                           "PNG with transparency, or a JPG.")
            return False
        if int(img.size[0]) < 4 or int(img.size[1]) < 4:
            bpy.data.images.remove(img)
            self.status = "That file did not read as a usable image."
            return False
        img.colorspace_settings.name = "sRGB"
        aspect = int(img.size[1]) / max(1, int(img.size[0]))
        layer = layers_module.make_layer(
            "decal", "decal", "Decal: %s" % os.path.basename(path),
            {"decal_across": 0.5, "decal_up": 0.5, "decal_width": 0.42,
             "decal_height": max(0.02, min(2.0, 0.42 * aspect)),
             "decal_rotation": 0.0, "roughness": 0.42,
             "layer_clear": 0.0},
            path=path, image=img.name, filename=os.path.basename(path))
        self.layer_draft["layer"] = layer
        self._uv_purpose = "decal"
        self.layer_view = "uv"
        self.page = "Layers"
        self.page_index = 0
        self.status = ("Which UV map does the decal sit in? That is "
                       "honestly where it will be placed.")
        return True

    def _finish_layer(self, layer, context=None):
        if layer not in self.layers:
            self.layers.append(layer)
        self.layer_uid = layer["uid"]
        self.layer_draft = None
        self.layer_view = "layer"
        self.page = "Layers"
        self.page_index = 0
        self.param_key = None
        ok, _message = self.apply_current(context, pack=True)
        if ok and layer.get("mask") == "hand":
            self.status = ("%s is in the stack, showing nowhere yet. "
                           "Paint it on Paint." % layer["name"])
        return True

    def pick_layer_mask(self, mask, context=None):
        if mask not in layers_module.MASKS:
            return False
        layer = (self.layer_draft or {}).get("layer") \
            or self.current_layer()
        if layer is None:
            return False
        if mask == "hand" and not layer.get("painted"):
            if self.quality not in adapter.QUALITIES:
                self.status = ("Choose a quality on Quality first: it "
                               "sets the painted mask's detail.")
                return False
            self._uv_purpose = "hand"
            self.layer_view = "uv"
            self.page_index = 0
            self.status = ("Which UV map will you paint in? Your own "
                           "maps stay untouched either way.")
            return True
        layer["mask"] = mask
        layer["values"].update(layers_module.mask_starting_values(
            layer["role"], mask))
        return self._finish_layer(layer, context=context)

    def pick_uv(self, choice, context=None):
        """An explicit UV choice: one of the model's own maps, or a
        named paint map made now.  Nothing is unwrapped quietly."""
        context = context or bpy.context
        obj = self._selected_model(context)
        if obj is None:
            self.status = "Select a model first."
            return False
        if choice == "__create__":
            name, message = layers_module.create_paint_uv(context, obj)
            if name is None:
                self.status = message
                return False
        else:
            name, message = choice, ""
            if obj.data.uv_layers.get(name) is None:
                self.status = "That UV map is not on %s." % obj.name
                return False
        purpose = self._uv_purpose
        self._uv_purpose = None
        if purpose == "decal":
            layer = (self.layer_draft or {}).get("layer")
            if layer is None:
                return False
            layer["uv"] = name
            self._draft_to_mask(layer)
            if message:
                self.status = message + " Now choose the decal's mask."
            return True
        if purpose == "hand":
            layer = (self.layer_draft or {}).get("layer") \
                or self.current_layer()
            if layer is None:
                return False
            layer["mask"] = "hand"
            layer["painted"] = layers_module.new_painted_mask(
                obj, name, self.quality, layer["name"])
            self._finish_layer(layer, context=context)
            if message:
                self.status = message + " Paint the layer on Paint."
            return True
        if purpose == "paint":
            return self._finish_paint_target(obj, name, message,
                                             context=context)
        return False

    def layer_action(self, action, context=None):
        layer = self.current_layer()
        self.page_index = 0
        if action == "add":
            return self.start_add_layer()
        if action == "back":
            self.layer_draft = None
            self.layer_view = "stack"
            self.param_key = None
            return True
        if action == "layer_back" and layer:
            self.layer_view = "layer"
            self.param_key = None
            return True
        if layer is None:
            return False
        index = self.layers.index(layer)
        if action == "controls":
            self.layer_view = "controls"
            self.param_key = None
            return True
        if action == "mask":
            self.layer_view = "mask"
            self.param_key = None
            return True
        if action == "invert":
            layer["inverted"] = not layer.get("inverted")
        elif action == "hide":
            layer["visible"] = not layer.get("visible", True)
        elif action == "up" and index < len(self.layers) - 1:
            self.layers[index], self.layers[index + 1] = \
                self.layers[index + 1], layer
        elif action == "down" and index > 0:
            self.layers[index], self.layers[index - 1] = \
                self.layers[index - 1], layer
        elif action == "duplicate":
            copy = dict(layer)
            copy["uid"] = layers_module.new_uid()
            copy["name"] = layer["name"] + " copy"
            copy["values"] = dict(layer["values"])
            copy["painted"] = layers_module.duplicate_painted(
                layer.get("painted"))
            self.layers.insert(index + 1, copy)
            self.layer_uid = copy["uid"]
        elif action == "remove":
            self.layers.pop(index)
            self.layer_uid = None
            self.layer_view = "stack"
            self.apply_current(context, pack=True)
            self.status = "%s removed. The rest of the stack stays." \
                % layer["name"]
            return True
        else:
            return False
        self.apply_current(context, pack=True)
        return True

    # -- hand painting ---------------------------------------------------
    def _paint_ready(self):
        if not self.recipe and not self.is_photo:
            self.status = "Pick a material, or add a photo, first."
            return False
        if self.missing_choices():
            self.status = self.pending_message()
            return False
        return True

    def pick_paint_effect(self, effect_id, context=None):
        if effect_id not in layers_module.PAINT_EFFECTS \
                or not self._paint_ready():
            return False
        self.paint_pending = {"kind": "effect", "effect": effect_id,
                              "layer": layers_module.paint_effect_layer(
                                  effect_id)}
        self._uv_purpose = "paint"
        self.paint_view = "uv"
        self.page_index = 0
        self.status = ("Which UV map will you paint in? Your own maps "
                       "stay untouched either way.")
        return True

    def pick_paint_layer(self, uid, context=None):
        if not self._paint_ready():
            return False
        layer = next((l for l in self.layers if l["uid"] == uid), None)
        if layer is None:
            return False
        self.layer_uid = uid
        if layer.get("painted"):
            return self._open_brush({"kind": "layer", "uid": uid},
                                    (70.0, 0.60, 0.85))
        self.paint_pending = {"kind": "layer", "uid": uid}
        self._uv_purpose = "paint"
        self.paint_view = "uv"
        self.page_index = 0
        return True

    def pick_paint_weld(self, context=None):
        if not self._paint_ready():
            return False
        if "weld" not in self.wear_enabled:
            self.status = ("Turn on Weld Heat Colour on Wear first; "
                           "the path you paint feeds that effect.")
            return False
        if self.weld_paint:
            return self._open_brush({"kind": "weld"}, (36.0, 0.50, 1.0))
        self.paint_pending = {"kind": "weld"}
        self._uv_purpose = "paint"
        self.paint_view = "uv"
        self.page_index = 0
        return True

    def _finish_paint_target(self, obj, uv_name, message, context=None):
        pending = self.paint_pending or {}
        self.paint_pending = None
        if pending.get("kind") == "effect":
            layer = pending["layer"]
            layer["painted"] = layers_module.new_painted_mask(
                obj, uv_name, self.quality, layer["name"])
            self.layers.append(layer)
            self.layer_uid = layer["uid"]
            brush = layers_module.PAINT_EFFECTS[pending["effect"]]["brush"]
            target = {"kind": "layer", "uid": layer["uid"]}
        elif pending.get("kind") == "layer":
            layer = next((l for l in self.layers
                          if l["uid"] == pending["uid"]), None)
            if layer is None:
                return False
            layer["mask"] = "hand"
            layer["painted"] = layers_module.new_painted_mask(
                obj, uv_name, self.quality, layer["name"])
            brush, target = (70.0, 0.60, 0.85), \
                {"kind": "layer", "uid": layer["uid"]}
        elif pending.get("kind") == "weld":
            self.weld_paint = layers_module.new_painted_mask(
                obj, uv_name, self.quality, "Weld Path")
            brush, target = (36.0, 0.50, 1.0), {"kind": "weld"}
        else:
            return False
        self.apply_current(context, pack=True)
        self._open_brush(target, brush)
        if message:
            self.status = message
        return True

    def _open_brush(self, target, brush):
        self.paint_target = target
        self.paint_mode = None       # Paint or Erase is the user's pick
        self.paint_values = {"brush_size": float(brush[0]),
                             "brush_softness": float(brush[1]),
                             "brush_strength": float(brush[2])}
        self.paint_view = "brush"
        self.page = "Paint"
        self.page_index = 0
        self.param_key = None
        self.status = ("Choose Paint or Erase, set the brush, then "
                       "Start Painting. The dials start authored for "
                       "this job; every one is yours.")
        return True

    def paint_record(self):
        target = self.paint_target or {}
        if target.get("kind") == "weld":
            return self.weld_paint
        layer = next((l for l in self.layers
                      if l["uid"] == target.get("uid")), None)
        return layer.get("painted") if layer else None

    def paint_target_name(self):
        target = self.paint_target or {}
        if target.get("kind") == "weld":
            return "Weld Path"
        layer = next((l for l in self.layers
                      if l["uid"] == target.get("uid")), None)
        return layer["name"] if layer else ""

    def start_painting(self, context=None):
        context = context or bpy.context
        if self.paint_mode not in ("paint", "erase"):
            self.status = "Choose Paint or Erase first."
            return False
        record = self.paint_record()
        if not record:
            self.status = "Pick what to paint first."
            return False
        obj = next((o for o in adapter.selected_meshes(context)
                    if layers_module.painted_fits(record, o)), None)
        if obj is None:
            self.status = ("That painted mask belongs to another "
                           "model's UV map. Select that model, or "
                           "start fresh paint on this one.")
            return False
        self.apply_current(context, pack=True)
        session, message = layers_module.start_painting(
            context, obj, record, self.paint_values, self.paint_mode)
        self.status = message
        if session is None:
            return False
        self.paint_session = session
        return True

    def clear_paint(self, context=None):
        if layers_module.clear_painted(self.paint_record()):
            self.apply_current(context, pack=True)
            self.status = ("This paint is cleared. The layer and its "
                           "settings stay.")
            return True
        return False

    # -- parameters ----------------------------------------------------
    def _param_store(self, key):
        if self.page == "Paint" and key in self.paint_values:
            return self.paint_values
        if self.page == "Layers" and self.layer_view == "controls" \
                and self.current_layer() is not None:
            return self.current_layer()["values"]
        if key in wear_module.PARAMETERS:
            return self.wear_values
        return self.values

    def param_value(self, key):
        spec = self.spec(key)
        return float(self._param_store(key).get(key, spec["min"]))

    def param_fraction(self, key):
        spec = self.spec(key)
        low, high = float(spec["min"]), float(spec["max"])
        value = _clamp(self.param_value(key), low, high)
        if spec.get("log") and low > 0:
            return ((math.log(value) - math.log(low))
                    / (math.log(high) - math.log(low)))
        return (value - low) / (high - low) if high > low else 0.0

    def value_from_fraction(self, key, fraction):
        spec = self.spec(key)
        low, high = float(spec["min"]), float(spec["max"])
        fraction = _clamp(fraction)
        if spec.get("log") and low > 0:
            value = math.exp(math.log(low)
                             + fraction * (math.log(high) - math.log(low)))
        else:
            value = low + fraction * (high - low)
        if spec.get("decimals", 0) == 0 and spec.get("unit") != "%":
            value = round(value)
        return _clamp(value, low, high)

    def set_param_value(self, key, value, context=None, force=False,
                        pack=False):
        spec = self.spec(key)
        if spec.get("decimals", 0) == 0 and spec.get("unit") != "%":
            value = round(value)
        store = self._param_store(key)
        store[key] = _clamp(value, float(spec["min"]),
                            float(spec["max"]))
        if not self.recipe and not self.is_photo:
            return
        if self.page == "Paint" and key in self.paint_values:
            return          # a brush dial changes the brush, not the model
        if force:
            self.apply_current(context, pack=pack)
        else:
            self._apply_throttled(context or bpy.context)

    def set_param_fraction(self, key, fraction, context=None, force=False,
                           pack=False):
        self.set_param_value(key, self.value_from_fraction(key, fraction),
                             context=context, force=force, pack=pack)

    def nudge_param(self, key, steps, context=None):
        """One mouse-wheel notch or +/- press, sized to the control."""
        spec = self.spec(key)
        value = self.param_value(key)
        if spec.get("log"):
            value = value * (1.10 ** steps)
        elif key.endswith("seed"):
            value = value + steps
        elif spec.get("unit") == "degrees":
            value = value + 2.0 * steps
        elif spec.get("unit") == "%":
            value = value + 0.02 * steps
        elif spec.get("unit") == "x":
            value = value + 0.05 * steps
        else:
            span = float(spec["max"]) - float(spec["min"])
            value = value + span * 0.02 * steps
        self.set_param_value(key, value, context=context)

    # -- search, surprise, saved --------------------------------------
    def run_search(self, text):
        self.search_text = (text or "").strip()
        self.search_results = []
        self.search_photo_results = []
        if self.search_text:
            for item in core.search_materials(self.search_text) or []:
                recipe = _recipe_of(item)
                if recipe:
                    self.search_results.append(recipe)
            wanted = self.search_text.lower()
            for preset in self.saved_presets(refresh=True):
                kind = photo_module.KINDS.get(preset.get("photo_kind"),
                                              {})
                stack = (preset.get("layers") or {}).get("layers") or []
                hay = " ".join(
                    (preset["name"],
                     "photo" if preset.get("source") == "photo" else "",
                     kind.get("name", ""),
                     preset.get("photo_filename", ""),
                     "layers layered" if stack else "")
                    + tuple(l.get("name", "") for l in stack
                            if isinstance(l, dict))).lower()
                if all(word in hay for word in wanted.split()):
                    self.search_photo_results.append(preset)
        self.page = "Search"
        self.page_index = 0
        found = len(self.search_results) + len(self.search_photo_results)
        self.status = ("%d material%s found." % (
            found, "" if found == 1 else "s") if self.search_text else "")
        return self.search_results

    def surprise(self, context=None, rng=None):
        rng = rng or random
        recipe = rng.choice(list(core.MATERIALS))
        self.pick_material(recipe["id"], context=context, apply=False)
        layouts = list(recipe.get("layouts") or ["Solid"])
        self.layout = rng.choice(layouts)
        if "seed" in self.values:
            spec = core.PARAMETERS["seed"]
            self.values["seed"] = float(rng.randint(int(spec["min"]),
                                                    int(spec["max"])))
        for key, low, high in (("variation", 0.2, 0.8),
                               ("wear", 0.0, 0.35), ("dirt", 0.0, 0.25),
                               ("grime", 0.0, 0.25), ("aging", 0.0, 0.35),
                               ("contrast", 0.35, 0.75)):
            if key in self.values:
                self.values[key] = rng.uniform(low, high)
        if self.page is None:
            self.page = "Material"
        self.apply_current(context, pack=True)
        return recipe

    def load_preset(self, preset, context=None, editing=False):
        if preset.get("source") == "photo":
            return self._load_photo_preset(preset, context=context,
                                           editing=editing)
        recipe = core.get_material(preset.get("material_id"))
        if not recipe:
            self.status = "That saved material's recipe is missing."
            return False
        self.family_id = recipe["family"]
        self.material_id = recipe["id"]
        self.photo = None
        self.photo_kind = None
        self.tiling = None
        self.photo_name = None
        self.layout = preset.get("layout") or "Solid"
        values = dict(core.default_values(recipe))
        values.update({k: float(v) for k, v in
                       (preset.get("values") or {}).items()
                       if k in core.PARAMETERS})
        self.values = values
        # A saved material carries the quality and fit the user
        # chose when saving it. A damaged or incomplete entry gets
        # no invented choice: the wheel asks, exactly as it would
        # for a freshly picked material.
        quality = preset.get("quality")
        mapping = preset.get("mapping")
        self.quality = quality if quality in adapter.QUALITIES else None
        self.mapping = mapping if mapping in adapter.MAPPINGS else None
        self.preset_id = preset["id"]
        self.editing_preset_id = preset["id"] if editing else None
        self.param_key = None
        self.confirm_delete = False
        # Saved wear is effects and dials; it is re-measured on the
        # model it lands on, never carried over from the old shape.
        self.wear_enabled, self.wear_values = wear_module.restore(
            preset.get("wear"), self.wear_context())
        self.wear_effect = None
        self._clear_stack()
        self.layers, self.weld_paint = layers_module.restore(
            preset.get("layers"))
        self.apply_current(context, pack=True)
        return True

    def _load_photo_preset(self, preset, context=None, editing=False):
        path = presets.photo_path(preset.get("photo_file"))
        loaded, problem = photo_module.load_photo(path or "")
        if loaded is None:
            self.status = ("That saved photo material's photo is "
                           "missing from your Blender settings.")
            return False
        # Provenance: the original filename, not the stored copy's.
        loaded["filename"] = preset.get("photo_filename",
                                        loaded["filename"])
        loaded["stored_file"] = preset.get("photo_file")
        self.photo = loaded
        self.material_id = None
        self.family_id = None
        self.layout = None
        kind_id = preset.get("photo_kind")
        self.photo_kind = kind_id if kind_id in photo_module.KINDS else None
        tiling = preset.get("tiling")
        self.tiling = tiling if tiling in photo_module.TILINGS else None
        values = {}
        if self.photo_kind:
            values = photo_module.starting_values(self.photo_kind, loaded)
        values.update({k: float(v) for k, v in
                       (preset.get("values") or {}).items()
                       if k in photo_module.PARAMETERS})
        self.values = values
        # Saved choices only; a damaged entry gets nothing invented.
        quality = preset.get("quality")
        mapping = preset.get("mapping")
        self.quality = quality if quality in adapter.QUALITIES else None
        self.mapping = mapping if mapping in adapter.MAPPINGS else None
        self.photo_name = preset["name"]
        self.preset_id = preset["id"]
        self.editing_preset_id = preset["id"] if editing else None
        self.param_key = None
        self.confirm_delete = False
        self.wear_enabled, self.wear_values = wear_module.restore(
            preset.get("wear"), self.wear_context())
        self.wear_effect = None
        self._clear_stack()
        self.layers, self.weld_paint = layers_module.restore(
            preset.get("layers"))
        self.apply_current(context, pack=True)
        return True

    def chosen_preset(self):
        for preset in self.saved_presets():
            if preset["id"] == self.preset_id:
                return preset
        return None

    def save_current(self, name=None):
        if self.is_photo:
            if self.missing_choices():
                self.status = self.pending_message()
                return None
            entry = presets.save_photo_preset(
                name or self.photo_display_name(), self.photo,
                self.photo_kind, self.tiling, self.values, self.quality,
                self.mapping, photo_module.mean_colour(self.photo),
                preset_id=self.editing_preset_id,
                wear=wear_module.snapshot(self.wear_enabled,
                                          self.wear_values) or None,
                layers=layers_module.serialise(self.layers,
                                               self.weld_paint))
            self.photo["stored_file"] = entry["photo_file"]
            self.photo_name = entry["name"]
            self.preset_id = entry["id"]
            self.editing_preset_id = entry["id"]
            self.saved_presets(refresh=True)
            self.status = "Saved \"%s\"." % entry["name"]
            return entry
        recipe = self.recipe
        if not recipe:
            self.status = "Pick a material first, then save it."
            return None
        if self.missing_choices():
            self.status = self.pending_message()
            return None
        colour = _rgb(recipe.get("color"))
        if "colour_red" in self.values:
            colour = (self.values.get("colour_red", colour[0]),
                      self.values.get("colour_green", colour[1]),
                      self.values.get("colour_blue", colour[2]))
        entry = presets.save_preset(
            name or recipe["name"], recipe["id"], self.layout or "Solid",
            self.values, self.quality, self.mapping, colour,
            preset_id=self.editing_preset_id,
            wear=wear_module.snapshot(self.wear_enabled,
                                      self.wear_values) or None,
            layers=layers_module.serialise(self.layers,
                                           self.weld_paint))
        self.preset_id = entry["id"]
        self.editing_preset_id = entry["id"]
        self.saved_presets(refresh=True)
        self.status = "Saved \"%s\"." % entry["name"]
        return entry

    # -- outer-ring items ----------------------------------------------
    def _material_item(self, recipe, kind="material"):
        return {
            "kind": kind, "id": recipe["id"], "name": recipe["name"],
            "sub": "", "color": _rgb(recipe.get("color")),
            "color2": _rgb(recipe.get("color2"), _rgb(recipe.get("color"))),
            "help": recipe.get("description", ""),
            "selected": recipe["id"] == self.material_id,
            "recipe": recipe,
            "swatch_key": "material:" + recipe["id"],
            "swatch_layout": (list(recipe.get("layouts") or ["Solid"]))[0],
            "swatch_values": None,
        }

    def _preset_item(self, preset):
        stack = (preset.get("layers") or {}).get("layers") or []
        layer_sub = (" - %d layer%s" % (len(stack),
                                        "" if len(stack) == 1 else "s")
                     if stack else "")
        if preset.get("source") == "photo":
            kind = photo_module.KINDS.get(preset.get("photo_kind"), {})
            return {
                "kind": "preset", "id": preset["id"],
                "name": preset["name"],
                "sub": "Photo %s%s" % (kind.get("name", ""), layer_sub),
                "color": _rgb(preset.get("color")),
                "color2": _rgb(preset.get("color")),
                "help": ("Your photo material, from %s. %s Click to put "
                         "it on the model."
                         % (preset.get("photo_filename", "your photo"),
                            photo_module.PROVENANCE)),
                "selected": preset["id"] == self.preset_id,
                "recipe": None, "preset": preset,
                "swatch_key": "photo-preset:%s:%s" % (
                    preset["id"], _values_sig(preset.get("values"))),
                "swatch_layout": "Solid", "swatch_values": None,
                "photo_preset": preset,
            }
        recipe = core.get_material(preset.get("material_id"))
        return {
            "kind": "preset", "id": preset["id"],
            "name": preset["name"],
            "sub": ((recipe["name"] if recipe else "") + layer_sub),
            "color": _rgb(preset.get("color")),
            "color2": _rgb(preset.get("color")),
            "help": "Your saved material. Click to put it on the model.",
            "selected": preset["id"] == self.preset_id,
            "recipe": recipe, "preset": preset,
            "swatch_key": "preset:%s:%s" % (preset["id"],
                                            preset.get("saved", 0)),
            "swatch_layout": preset.get("layout", "Solid"),
            "swatch_values": dict(preset.get("values") or {}),
        }

    def _plain_item(self, kind, item_id, name, sub="", help_text="",
                    color=(0.32, 0.34, 0.38), selected=False, **extra):
        item = {"kind": kind, "id": item_id, "name": name, "sub": sub,
                "color": tuple(color), "color2": tuple(
                    c * 0.6 for c in color),
                "help": help_text, "selected": bool(selected),
                "recipe": None, "swatch_key": None,
                "swatch_layout": "Solid", "swatch_values": None}
        item.update(extra)
        return item

    def _uv_items(self):
        obj = self._selected_model()
        if obj is None:
            return []
        out = [self._plain_item(
            "uv_choice", name, name, "Your UV map",
            "Use %s, the UV map already on %s. It is not changed."
            % (name, obj.name)) for name in layers_module.uv_choices(obj)]
        if layers_module.PAINT_UV not in layers_module.uv_choices(obj):
            out.append(self._plain_item(
                "uv_choice", "__create__", "Make a Paint UV Map", "",
                "Blender's Smart UV Project makes a named %s map. "
                "Your own UV maps and the model stay untouched, and "
                "the wheel tells you it happened."
                % layers_module.PAINT_UV, color=(0.85, 0.45, 0.15)))
        return out

    def _layer_items(self):
        if not self.recipe and not self.is_photo:
            return []
        view = self.layer_view or "stack"
        back = self._plain_item("layer_action", "back", "Layer Stack",
                                "", "Back to the whole stack.")
        if view == "uv":
            return self._uv_items()
        if view == "role":
            return [back] + [self._plain_item(
                "layer_role", role, info["name"], "", info["help"],
                color=info["color"])
                for role, info in layers_module.ROLES.items()]
        if view == "source":
            role = (self.layer_draft or {}).get("role")
            if role == "clearcoat":
                return [back, self._plain_item(
                    "layer_source", "clear", "Clear Finish", "",
                    "Clear gloss only, over whatever is under it.",
                    color=(0.80, 0.85, 0.90))]
            if role == "decal":
                return [back, self._plain_item(
                    "decal_file", "decal", "Choose an Image", "",
                    "Your label, stencil or badge image, transparency "
                    "and all. PNG keeps see-through parts. Typed text "
                    "is not built; make the words in an image.",
                    color=(0.85, 0.80, 0.65))]
            return [back,
                    self._plain_item("layer_source", "library",
                                     "Library Material", "220 materials",
                                     "Any material in the library, with "
                                     "its full controls."),
                    self._plain_item("layer_source", "photo",
                                     "Photo Material", "",
                                     "A saved photo material, or a new "
                                     "photo of a real surface."),
                    self._plain_item("layer_source", "colour",
                                     "Plain Colour and Finish", "",
                                     "One colour with roughness, metal "
                                     "and clear layer dials.")]
        if view == "family":
            out = [back]
            for fam in core.FAMILIES:
                members = [r for r in (_recipe_of(m) for m in
                           core.materials_in_family(fam["id"]) or []) if r]
                item = self._plain_item(
                    "layer_family", fam["id"], fam["name"],
                    "%d materials" % len(members),
                    fam.get("description", ""), color=_rgb(fam.get("color")))
                if members:
                    item["recipe"] = members[0]
                    item["swatch_key"] = "material:" + members[0]["id"]
                    item["swatch_layout"] = (list(
                        members[0].get("layouts") or ["Solid"]))[0]
                out.append(item)
            return out
        if view == "material":
            out = [back]
            for recipe in [r for r in (_recipe_of(m) for m in
                           core.materials_in_family(self.layer_family)
                           or []) if r]:
                item = self._material_item(recipe, kind="layer_material")
                item["selected"] = False
                out.append(item)
            return out
        if view == "layout":
            recipe = core.get_material((self.layer_draft or {}).get(
                "material_id"))
            if not recipe:
                return [back]
            return [back] + [self._plain_item(
                "layer_layout", name, name, "",
                "How the %s layer is laid out." % recipe["name"],
                color=_rgb(recipe.get("color")), recipe=recipe,
                swatch_key="layout:%s:%s" % (recipe["id"], name),
                swatch_layout=name,
                swatch_values=dict(core.default_values(recipe)))
                for name in (recipe.get("layouts") or ["Solid"])]
        if view == "photo":
            out = [back, self._plain_item(
                "layer_photo_file", "add", "Add a Photo", "",
                "Choose a photo of a real surface from your files.",
                color=(0.85, 0.45, 0.15))]
            for preset in self.saved_presets():
                if preset.get("source") == "photo":
                    item = self._preset_item(preset)
                    item["kind"] = "layer_photo_preset"
                    item["selected"] = False
                    out.append(item)
            return out
        if view == "photo_kind":
            return [back] + [self._plain_item(
                "layer_photo_kind", kind_id, kind["name"], "",
                kind["help"]) for kind_id, kind in
                photo_module.KINDS.items()]
        if view == "photo_tiling":
            return [back] + [self._plain_item(
                "layer_tiling", key, name, "",
                photo_module.TILING_HELP[key])
                for key, name in photo_module.TILINGS.items()]
        if view == "mask":
            layer = (self.layer_draft or {}).get("layer") \
                or self.current_layer()
            return [back] + [self._plain_item(
                "layer_mask", mask, info["name"], "", info["help"],
                color=(0.55, 0.50, 0.44),
                selected=bool(layer and layer.get("mask") == mask
                              and not (self.layer_draft or {}).get("layer")))
                for mask, info in layers_module.MASKS.items()]
        layer = self.current_layer()
        if view == "controls" and layer:
            out = [self._plain_item("layer_action", "layer_back",
                                    "This Layer", "", "Back to the layer.")]
            for key in layers_module.control_keys(layer):
                spec = self.spec(key)
                out.append(self._plain_item(
                    "param", key, spec["name"],
                    format_value(key, self.param_value(key), spec),
                    spec.get("help", ""), color=(0.5, 0.5, 0.5),
                    selected=key == self.param_key))
            return out
        if view == "layer" and layer:
            index = self.layers.index(layer)
            actions = [
                ("back", "Layer Stack", "Back to the whole stack."),
                ("controls", "Layer Controls",
                 "Opacity, thickness, the mask dials, and this "
                 "material's own full controls."),
                ("mask", "Change Mask",
                 "Where this layer shows: %s now."
                 % layers_module.MASKS[layer["mask"]]["name"]),
                ("invert", "Invert Mask",
                 "Show this layer exactly where its mask hid it, and "
                 "the other way round."),
                ("up", "Move Up", "One layer nearer the top."
                 if index < len(self.layers) - 1 else "Already on top."),
                ("down", "Move Down", "One layer nearer the base."
                 if index > 0 else "Already just over the base."),
                ("hide", "Show Layer" if not layer.get("visible", True)
                 else "Hide Layer",
                 "Hidden layers stay in the stack and in saves; they "
                 "just do not show."),
                ("duplicate", "Duplicate Layer",
                 "A full copy just above this one, painted mask and all."),
                ("remove", "Remove Layer",
                 "This layer out of the stack. The rest stays."),
            ]
            return [self._plain_item(
                "layer_action", action, name,
                "Inverted" if action == "invert"
                and layer.get("inverted") else "", help_text,
                selected=action == "invert" and layer.get("inverted"))
                for action, name, help_text in actions]
        # The stack itself, top first, base last.
        out = [self._plain_item(
            "layer_action", "add", "Add a Layer", "",
            "Primer, paint, clear layer, rust, dirt, a decal, or any "
            "material over this one. Nothing is added until you build "
            "it.", color=(0.85, 0.45, 0.15))]
        for layer in reversed(self.layers):
            sub = layers_module.MASKS[layer["mask"]]["name"] \
                if layer.get("mask") else ""
            if not layer.get("visible", True):
                sub = "Hidden"
            item = self._plain_item(
                "layer_item", layer["uid"], layer["name"], sub,
                "%s, %s. Click for its controls, mask, order and "
                "visibility." % (layers_module.ROLES[layer["role"]]["name"],
                                 sub.lower()),
                color=layers_module.layer_colour(layer),
                selected=layer["uid"] == self.layer_uid)
            if layer["type"] == "library":
                recipe = core.get_material(layer.get("material_id"))
                if recipe:
                    item["recipe"] = recipe
                    item["swatch_key"] = "layer:%s:%s" % (
                        layer["uid"], _values_sig(layer["values"]))
                    item["swatch_layout"] = layer.get("layout") or "Solid"
                    item["swatch_values"] = dict(layer["values"])
            out.append(item)
        out.append(self._plain_item(
            "layer_base", "base", self._base_name(), "Base",
            "The material underneath everything. Family, Photo and "
            "the control pages still change it; picking a new base "
            "starts a fresh stack.",
            color=tuple(self.base_colour() or (0.5, 0.5, 0.5))))
        return out

    def _paint_items(self):
        if not self.recipe and not self.is_photo:
            return []
        view = self.paint_view or "targets"
        if view == "uv":
            return self._uv_items()
        if view == "layers":
            out = [self._plain_item("paint_action", "back",
                                    "All Paint Choices", "", "Back.")]
            for layer in reversed(self.layers):
                out.append(self._plain_item(
                    "paint_layer", layer["uid"], layer["name"],
                    "Painted" if layer.get("painted") else "",
                    "Paint where this layer shows. Its mask becomes "
                    "the one you paint.",
                    color=layers_module.layer_colour(layer)))
            return out
        if view == "brush" and self.paint_target:
            out = [
                self._plain_item("paint_action", "back",
                                 "All Paint Choices", "", "Back."),
                self._plain_item("paint_mode", "paint", "Paint", "",
                                 "The brush lays this down where you "
                                 "stroke the model.",
                                 color=(0.85, 0.45, 0.15),
                                 selected=self.paint_mode == "paint"),
                self._plain_item("paint_mode", "erase", "Erase", "",
                                 "The brush takes this back off where "
                                 "you stroke.",
                                 selected=self.paint_mode == "erase"),
            ]
            for key in ("brush_size", "brush_softness", "brush_strength"):
                spec = self.spec(key)
                out.append(self._plain_item(
                    "param", key, spec["name"],
                    format_value(key, self.param_value(key), spec),
                    spec.get("help", ""), color=(0.5, 0.5, 0.5),
                    selected=key == self.param_key))
            out.append(self._plain_item(
                "paint_action", "start", "Start Painting", "",
                "Into Blender's own Texture Paint on the actual model, "
                "with this brush. Back to TEXTERIAL waits in the "
                "TEXTERIAL sidebar.", color=(0.85, 0.45, 0.15)))
            out.append(self._plain_item(
                "paint_action", "clear", "Clear This Paint", "",
                "Every stroke of this mask off. The layer and its "
                "settings stay."))
            return out
        out = [self._plain_item(
            "paint_effect", effect_id, effect["name"], "",
            effect["help"], color=effect["color"])
            for effect_id, effect in layers_module.PAINT_EFFECTS.items()]
        if self.layers:
            out.append(self._plain_item(
                "paint_action", "layers", "Paint a Layer Mask", "",
                "Paint where one of your layers shows, on the model "
                "itself."))
        out.append(self._plain_item(
            "paint_action", "weld", "Paint a Weld Path", "",
            "Mark a weld by hand; it feeds Weld Heat Colour on Wear, "
            "beside the seams the shape found."
            if "weld" in self.wear_enabled else
            "Turn on Weld Heat Colour on Wear first; the path you "
            "paint feeds that effect.", color=(0.55, 0.42, 0.35)))
        return out

    def items(self):
        page = self.page
        if page == "Layers":
            return self._layer_items()
        if page == "Paint":
            return self._paint_items()
        if page == "Family":
            out = []
            for fam in core.FAMILIES:
                members = [_recipe_of(m) for m in
                           core.materials_in_family(fam["id"]) or []]
                members = [m for m in members if m]
                item = {
                    "kind": "family", "id": fam["id"], "name": fam["name"],
                    "sub": "%d materials" % len(members),
                    "color": _rgb(fam.get("color")),
                    "color2": _rgb(fam.get("color")),
                    "help": fam.get("description", ""),
                    "selected": fam["id"] == self.family_id,
                    "recipe": members[0] if members else None,
                    "swatch_key": None, "swatch_layout": "Solid",
                    "swatch_values": None,
                }
                if members:
                    item["swatch_key"] = "material:" + members[0]["id"]
                    item["swatch_layout"] = (
                        list(members[0].get("layouts") or ["Solid"]))[0]
                out.append(item)
            return out
        if page == "Material":
            if not self.family_id:
                return []
            return [self._material_item(r) for r in
                    (_recipe_of(m) for m in
                     core.materials_in_family(self.family_id) or []) if r]
        if page == "Photo":
            out = [{
                "kind": "add_photo", "id": "add_photo",
                "name": "Replace Photo" if self.is_photo else "Add a Photo",
                "sub": "", "color": (0.32, 0.34, 0.38),
                "color2": (0.2, 0.21, 0.24),
                "help": ("Choose a photo of a real surface from your "
                         "files. JPG, PNG, and the other photos Blender "
                         "reads."),
                "selected": False, "recipe": None, "swatch_key": None,
                "swatch_layout": "Solid", "swatch_values": None,
            }]
            if self.is_photo:
                for kind_id, kind in photo_module.KINDS.items():
                    out.append({
                        "kind": "photo_kind", "id": kind_id,
                        "name": kind["name"], "sub": "",
                        "color": (0.32, 0.34, 0.38),
                        "color2": (0.2, 0.21, 0.24),
                        "help": kind["help"] + (" The shine and depth "
                                                "start from typical "
                                                "values you can change."),
                        "selected": kind_id == self.photo_kind,
                        "recipe": None, "swatch_key": None,
                        "swatch_layout": "Solid", "swatch_values": None,
                    })
            else:
                out += [self._preset_item(preset)
                        for preset in self.saved_presets()
                        if preset.get("source") == "photo"]
            return out
        if page == "Search":
            return ([self._preset_item(p) for p in self.search_photo_results]
                    + [self._material_item(r) for r in self.search_results])
        if page == "Layout" and self.is_photo:
            return [{
                "kind": "tiling", "id": key, "name": name,
                "sub": "2 x 2 shown",
                "color": _rgb(photo_module.mean_colour(self.photo)),
                "color2": _rgb(photo_module.mean_colour(self.photo)),
                "help": photo_module.TILING_HELP[key],
                "selected": key == self.tiling, "recipe": None,
                "swatch_key": "tiling:%s:%s:%s" % (
                    id(self.photo), key, _values_sig(self.values)),
                "swatch_layout": "Solid", "swatch_values": None,
                "photo_tiling": (self.photo, dict(self.values), key),
            } for key, name in photo_module.TILINGS.items()]
        if page == "Layout":
            recipe = self.recipe
            if not recipe:
                return []
            return [{
                "kind": "layout", "id": name, "name": name, "sub": "",
                "color": _rgb(recipe.get("color")),
                "color2": _rgb(recipe.get("color2")),
                "help": "How the %s is laid out." % recipe["name"],
                "selected": name == self.layout, "recipe": recipe,
                "swatch_key": "layout:%s:%s" % (recipe["id"], name),
                "swatch_layout": name, "swatch_values": dict(self.values),
            } for name in (recipe.get("layouts") or ["Solid"])]
        if page == "Wear":
            wear_context = self.wear_context()
            if wear_context is None:
                return []
            if self.wear_effect in self.wear_enabled:
                effect = wear_module.EFFECTS[self.wear_effect]
                out = [{
                    "kind": "wear_action", "id": "back",
                    "name": "All Wear Effects", "sub": "",
                    "color": (0.32, 0.34, 0.38),
                    "color2": (0.2, 0.21, 0.24),
                    "help": "Back to every wear effect for this material.",
                    "selected": False, "recipe": None, "swatch_key": None,
                    "swatch_layout": "Solid", "swatch_values": None,
                }, {
                    "kind": "wear_action", "id": "off",
                    "name": "Turn It Off", "sub": effect["name"],
                    "color": (0.32, 0.34, 0.38),
                    "color2": (0.2, 0.21, 0.24),
                    "help": ("Turn %s off. The rest of the material "
                             "stays exactly as it is." % effect["name"]),
                    "selected": False, "recipe": None, "swatch_key": None,
                    "swatch_layout": "Solid", "swatch_values": None,
                }]
                for key in self.parameters("Wear"):
                    spec = self.spec(key)
                    out.append({
                        "kind": "param", "id": key, "name": spec["name"],
                        "sub": format_value(key, self.param_value(key), spec),
                        "color": (0.5, 0.5, 0.5), "color2": (0.5, 0.5, 0.5),
                        "help": spec.get("help", ""),
                        "selected": key == self.param_key,
                        "recipe": None, "swatch_key": None,
                        "swatch_layout": "Solid", "swatch_values": None,
                    })
                return out
            out = []
            for effect_id in wear_module.effects_for(wear_context):
                effect = wear_module.EFFECTS[effect_id]
                on = effect_id in self.wear_enabled
                out.append({
                    "kind": "wear_effect", "id": effect_id,
                    "name": effect["name"], "sub": "On" if on else "",
                    "color": effect["color"],
                    "color2": tuple(c * 0.55 for c in effect["color"]),
                    "help": effect["help"] if not on else (
                        "%s is on. Click for its dials." % effect["name"]),
                    "selected": on, "recipe": None, "swatch_key": None,
                    "swatch_layout": "Solid", "swatch_values": None,
                })
            if self.wear_enabled:
                out.append({
                    "kind": "wear_action", "id": "remove_all",
                    "name": "Remove All Wear", "sub": "",
                    "color": (0.32, 0.34, 0.38),
                    "color2": (0.2, 0.21, 0.24),
                    "help": ("Every wear effect off, and the wear data "
                             "off the model. The material stays."),
                    "selected": False, "recipe": None, "swatch_key": None,
                    "swatch_layout": "Solid", "swatch_values": None,
                })
            return out
        if page in PARAM_PAGES:
            out = []
            for key in self.parameters(page):
                spec = self.spec(key)
                out.append({
                    "kind": "param", "id": key, "name": spec["name"],
                    "sub": format_value(key, self.param_value(key), spec),
                    "color": (0.5, 0.5, 0.5), "color2": (0.5, 0.5, 0.5),
                    "help": spec.get("help", ""),
                    "selected": key == self.param_key,
                    "recipe": None, "swatch_key": None,
                    "swatch_layout": "Solid", "swatch_values": None,
                })
            return out
        if page == "Quality":
            out = []
            for name, size in adapter.QUALITIES.items():
                out.append({
                    "kind": "quality", "id": name, "name": name,
                    "sub": "%d pixel" % size,
                    "color": (0.32, 0.34, 0.38), "color2": (0.2, 0.21, 0.24),
                    "help": adapter.QUALITY_HELP[name],
                    "selected": name == self.quality, "recipe": None,
                    "swatch_key": None, "swatch_layout": "Solid",
                    "swatch_values": None,
                })
            for key, name in adapter.MAPPINGS.items():
                out.append({
                    "kind": "mapping", "id": key, "name": name, "sub": "",
                    "color": (0.32, 0.34, 0.38), "color2": (0.2, 0.21, 0.24),
                    "help": adapter.MAPPING_HELP[key],
                    "selected": key == self.mapping, "recipe": None,
                    "swatch_key": None, "swatch_layout": "Solid",
                    "swatch_values": None,
                })
            return out
        if page == "Saved":
            return [self._preset_item(preset)
                    for preset in self.saved_presets()]
        return []

    def page_count(self):
        return max(1, math.ceil(len(self.items()) / PER_PAGE))

    def page_items(self):
        items = self.items()
        count = max(1, math.ceil(len(items) / PER_PAGE))
        self.page_index = max(0, min(self.page_index, count - 1))
        start = self.page_index * PER_PAGE
        return items[start:start + PER_PAGE]

    def hint(self):
        if self.page is None:
            return "Pick a category on the inner ring."
        if self.page == "Material" and not self.family_id:
            return "Pick a family first."
        if self.page in ("Layers", "Paint") and not self.recipe \
                and not self.is_photo:
            return ("Pick a base material, or add a photo, first. "
                    "Layers and paint go over it.")
        if self.page == "Wear" and self.wear_context() is None:
            if self.is_photo:
                return ("Choose what kind of material your photo is, "
                        "on Photo, first. Wear follows the model.")
            return "Pick a material, or add a photo, first."
        if self.is_photo and self.page in PARAM_PAGES and self.page != "Wear":
            if not self.photo_kind:
                return ("Choose what kind of material your photo is, "
                        "on Photo, first.")
            if self.page == "Age":
                return ("Your photo already shows its real age, so "
                        "there is nothing to fake here.")
        if self.page in ("Layout",) + PARAM_PAGES and not self.recipe \
                and not self.is_photo:
            return "Pick a material, or add a photo, first."
        if self.page == "Saved" and not self.saved_presets():
            return ("Nothing saved yet. Make a material you like, "
                    "then press Save.")
        if self.page == "Search" and not self.search_results \
                and not self.search_photo_results:
            return "Nothing found for \"%s\"." % self.search_text
        return ""


def _values_sig(values):
    return ",".join("%s=%.4f" % (k, float(v))
                    for k, v in sorted((values or {}).items()))


def format_value(key, value, spec=None):
    spec = spec or core.PARAMETERS[key]
    unit = spec.get("unit", "")
    decimals = int(spec.get("decimals", 0))
    if unit == "%":
        shown = value * 100.0 if float(spec["max"]) <= 1.01 else value
        return "%.*f%%" % (decimals, shown)
    if unit == "cm":
        if value >= 100:
            return "%.2f m" % (value / 100.0)
        return "%.*f cm" % (0 if value >= 20 else decimals, value)
    if unit == "degrees":
        return "%.*f°" % (decimals, value)
    if unit:
        return "%.*f %s" % (decimals, value, unit)
    return "%.*f" % (decimals, value)


# ----------------------------------------------------------------------
# Swatch textures: the real generated material, small, cached
# ----------------------------------------------------------------------

_SWATCHES = {}       # key -> GPU texture or None (failed)
_SWATCH_IMAGES = {}
_PHOTO_FILES = {}    # stored photo file -> loaded photo (for swatches)
_PHOTO_PREVIEW = {"key": None, "texture": None, "image": None,
                  "aspect": 1.0, "tiling": None}


def _texture_from_array(array, image=None):
    """A numpy colour array (top row first) as a GPU texture for the
    wheel.  Non-Color on purpose: the wheel is drawn in pixel space
    after colour management, so an sRGB texture is sampled down to
    linear and never converted back.  Measured on a screenshot: white
    oak's swatch came out at the linear values (66, 42, 19) instead
    of its colour (139, 113, 77), so every swatch looked far darker
    than the model."""
    import numpy as np
    data = np.clip(np.asarray(array, dtype=np.float32), 0.0, 1.0)[::-1]
    height, width = data.shape[0], data.shape[1]
    rgba = np.ones((height, width, 4), dtype=np.float32)
    rgba[:, :, :3] = data[:, :, :3]
    if image is None or tuple(image.size) != (width, height):
        if image is not None:
            bpy.data.images.remove(image)
        image = bpy.data.images.new(".material wheel swatch", width,
                                    height, alpha=True)
    image.colorspace_settings.name = "Non-Color"
    image.pixels.foreach_set(np.ascontiguousarray(rgba).ravel())
    image.update()
    return gpu.texture.from_image(image), image


def _photo_swatch_data(item):
    """The real photo for a swatch: a tiling choice shows its own 2 x 2
    repeat, a saved photo material shows its processed photo."""
    if item.get("photo_tiling"):
        photo, values, tiling = item["photo_tiling"]
        return photo_module.repeat_preview(photo, values, tiling, size=160)
    preset = item.get("photo_preset")
    if preset:
        stored = preset.get("photo_file")
        if stored not in _PHOTO_FILES:
            loaded, _problem = photo_module.load_photo(
                presets.photo_path(stored) or "")
            _PHOTO_FILES[stored] = loaded
        photo = _PHOTO_FILES[stored]
        if photo is None:
            return None
        values = {k: float(v) for k, v in (preset.get("values") or {}).items()
                  if k in photo_module.PARAMETERS}
        data = photo_module.process_colour(photo, values,
                                           preset.get("tiling"), 128)
        side = min(data.shape[:2])       # centre square, undistorted
        y = (data.shape[0] - side) // 2
        x = (data.shape[1] - side) // 2
        return data[y:y + side, x:x + side]
    return None


def ensure_photo_preview(state):
    """The centre-dial 2 x 2 repeat preview, remade whenever the photo,
    its controls, or the chosen repeat changes.  Called from the modal
    timer, never from a draw handler."""
    if not state.is_photo:
        _PHOTO_PREVIEW["key"] = None
        _PHOTO_PREVIEW["texture"] = None
        return
    # Hovering a repeat on Layout previews that repeat in the centre,
    # so before and after are one mouse move apart.
    tiling = state.tiling
    hover = state.hover
    if hover and hover[0] == "item" and hover[1].get("kind") == "tiling":
        tiling = hover[1]["id"]
    key = (id(state.photo), tiling, _values_sig(state.values))
    if key == _PHOTO_PREVIEW["key"]:
        return
    try:
        data = photo_module.repeat_preview(state.photo, state.values,
                                           tiling, size=320)
        texture, image = _texture_from_array(data, _PHOTO_PREVIEW["image"])
        _PHOTO_PREVIEW.update(key=key, texture=texture, image=image,
                              tiling=tiling,
                              aspect=data.shape[1] / max(1, data.shape[0]))
    except Exception:
        _PHOTO_PREVIEW.update(key=key, texture=None)


def ensure_swatches(items, budget=0.15):
    """Generate missing swatches for the visible ring, a little at a
    time so opening a page never stalls. Called from the modal timer,
    never from a draw handler."""
    from . import textures
    start = time.monotonic()
    for item in items:
        key = item.get("swatch_key")
        recipe = item.get("recipe")
        if not key or key in _SWATCHES:
            continue
        if not recipe and not item.get("photo_tiling") \
                and not item.get("photo_preset"):
            continue
        if time.monotonic() - start > budget:
            return True     # more to do next tick
        try:
            if recipe:
                values = item.get("swatch_values")
                merged = dict(core.default_values(recipe))
                if values:
                    merged.update({k: float(v) for k, v in values.items()
                                   if k in core.PARAMETERS})
                maps = textures.generate_maps(
                    recipe, merged,
                    layout=item.get("swatch_layout") or "Solid", size=96)
                data = maps["albedo"]
            else:
                data = _photo_swatch_data(item)
            if data is None:
                _SWATCHES[key] = None
                continue
            _SWATCHES[key], _SWATCH_IMAGES[key] = _texture_from_array(data)
        except Exception:
            _SWATCHES[key] = None
    return False


# ----------------------------------------------------------------------
# Geometry (shared by drawing and hit testing)
# ----------------------------------------------------------------------

def layout_geometry(width, height):
    # The video's proportions: a large disc low in the view, with the
    # model still visible above and around it for the live preview.
    radius = min(height * 0.335, (height - 168) / 2.0, width / 2.0 - 20)
    radius = max(150.0, radius)
    cx = width / 2.0
    cy = 86 + radius
    geom = {
        "w": width, "h": height, "cx": cx, "cy": cy, "r": radius,
        "scale": _clamp(radius / 300.0, 0.84, 1.10),
        "centre_r": radius * 0.34,
        "ring_in": radius * 0.37, "ring_out": radius * 0.60,
        "item_r": radius * 0.79, "swatch_r": max(20.0, radius * 0.082),
        "search": (cx - min(190.0, radius), cy + radius + 44,
                   cx + min(190.0, radius), cy + radius + 76),
        "breadcrumb_y": cy + radius + 18,
        "help_y": 66,
        "buttons": {},
    }
    widths = (("surprise", "Surprise", 116), ("save", "Save", 92),
              ("close", "Close", 92))
    total = sum(w for _k, _n, w in widths) + 12 * (len(widths) - 1)
    x = cx - total / 2.0
    for key, label, w in widths:
        geom["buttons"][key] = (x, 16, x + w, 50, label)
        x += w + 12
    geom["prev"] = (cx - radius + 4, cy, 19)
    geom["next"] = (cx + radius - 4, cy, 19)
    return geom


def item_positions(geom, count):
    positions = []
    for i in range(count):
        # Many items sit between the compass points (clear of the
        # paging arrows); a few start at the top.
        offset = 0.5 if count >= 8 else 0.0
        angle = math.radians(90.0 - (i + offset) * (360.0 / max(1, count)))
        positions.append((
            geom["cx"] + geom["item_r"] * math.cos(angle),
            geom["cy"] + geom["item_r"] * math.sin(angle), angle))
    return positions


def segment_angles(index):
    step = 360.0 / len(INNER_PAGES)
    centre = 90.0 - index * step
    return centre - step / 2.0 + 1.2, centre + step / 2.0 - 1.2, centre


def saved_action_rects(geom, state):
    """Edit / Duplicate / Delete pills inside the centre dial."""
    if state.page != "Saved" or not state.chosen_preset():
        return {}
    cx, cy = geom["cx"], geom["cy"]
    w = min(150.0, geom["centre_r"] * 1.5)
    if state.confirm_delete:
        labels = (("confirm_delete", "Confirm delete"),
                  ("cancel_delete", "Keep it"))
        top = cy + 10
    else:
        labels = (("edit", "Edit"), ("duplicate", "Duplicate"),
                  ("delete", "Delete"))
        top = cy + 18
    rects = {}
    y = top
    for key, label in labels:
        rects[key] = (cx - w / 2, y - 28, cx + w / 2, y, label)
        y -= 34
    return rects


def step_rects(geom, state):
    if not state.param_key or state.page not in PARAM_PAGES:
        return {}
    cx, cy, r = geom["cx"], geom["cy"], geom["centre_r"]
    y = cy - r + 26
    return {
        "minus": (cx - 58, y - 15, cx - 8, y + 15, "-"),
        "plus": (cx + 8, y - 15, cx + 58, y + 15, "+"),
    }


def _in_rect(rect, x, y):
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]


def hit_test(state, geom, x, y):
    """What is under the mouse: (kind, payload) or None."""
    for key, rect in geom["buttons"].items():
        if _in_rect(rect, x, y):
            return ("button", key)
    if _in_rect(geom["search"], x, y):
        return ("search", None)
    if state.page_count() > 1:
        for key in ("prev", "next"):
            px, py, pr = geom[key]
            if math.hypot(x - px, y - py) <= pr + 4:
                return (key, None)
    for key, rect in saved_action_rects(geom, state).items():
        if _in_rect(rect, x, y):
            return ("saved_action", key)
    for key, rect in step_rects(geom, state).items():
        if _in_rect(rect, x, y):
            return ("step", key)
    cx, cy = geom["cx"], geom["cy"]
    dist = math.hypot(x - cx, y - cy)
    if dist <= geom["centre_r"]:
        return ("centre", None)
    if geom["ring_in"] - 6 <= dist <= geom["ring_out"] + 6:
        angle = math.degrees(math.atan2(y - cy, x - cx))
        step = 360.0 / len(INNER_PAGES)
        index = int(round((90.0 - angle) / step)) % len(INNER_PAGES)
        return ("page", INNER_PAGES[index])
    items = state.page_items()
    reach = max(geom["swatch_r"] + 16, geom["r"] * 0.115)
    for item, (ix, iy, _a) in zip(items, item_positions(geom, len(items))):
        if math.hypot(x - ix, y - iy) <= reach:
            return ("item", item)
    if dist <= geom["r"] + 8:
        return ("disc", None)
    return None


# ----------------------------------------------------------------------
# Drawing
# ----------------------------------------------------------------------

def _batch(shader, points, colour):
    if not points:
        return
    batch = batch_for_shader(shader, "TRIS", {"pos": points})
    shader.bind()
    shader.uniform_float("color", colour)
    batch.draw(shader)


def _fan(cx, cy, radius, start=0.0, end=360.0, steps=None):
    steps = steps or max(12, int(abs(end - start) / 4))
    points = []
    for i in range(steps):
        a1 = math.radians(start + (end - start) * i / steps)
        a2 = math.radians(start + (end - start) * (i + 1) / steps)
        points += [(cx, cy),
                   (cx + radius * math.cos(a1), cy + radius * math.sin(a1)),
                   (cx + radius * math.cos(a2), cy + radius * math.sin(a2))]
    return points


def _ring(cx, cy, inner, outer, start=0.0, end=360.0, steps=None):
    steps = steps or max(8, int(abs(end - start) / 3))
    points = []
    for i in range(steps):
        a1 = math.radians(start + (end - start) * i / steps)
        a2 = math.radians(start + (end - start) * (i + 1) / steps)
        p = [(cx + inner * math.cos(a1), cy + inner * math.sin(a1)),
             (cx + outer * math.cos(a1), cy + outer * math.sin(a1)),
             (cx + outer * math.cos(a2), cy + outer * math.sin(a2)),
             (cx + inner * math.cos(a2), cy + inner * math.sin(a2))]
        points += [p[0], p[1], p[2], p[0], p[2], p[3]]
    return points


def _rounded_rect(x1, y1, x2, y2, radius=None):
    radius = min(radius or (y2 - y1) / 2.0, (y2 - y1) / 2.0,
                 (x2 - x1) / 2.0)
    points = [(x1 + radius, y1), (x2 - radius, y1), (x2 - radius, y2),
              (x1 + radius, y1), (x2 - radius, y2), (x1 + radius, y2),
              (x1, y1 + radius), (x1 + radius, y1 + radius),
              (x1 + radius, y2 - radius),
              (x1, y1 + radius), (x1 + radius, y2 - radius),
              (x1, y2 - radius),
              (x2 - radius, y1 + radius), (x2, y1 + radius),
              (x2, y2 - radius),
              (x2 - radius, y1 + radius), (x2, y2 - radius),
              (x2 - radius, y2 - radius)]
    for cx, cy, start in ((x1 + radius, y1 + radius, 180),
                          (x2 - radius, y1 + radius, 270),
                          (x2 - radius, y2 - radius, 0),
                          (x1 + radius, y2 - radius, 90)):
        points += _fan(cx, cy, radius, start, start + 90, steps=8)
    return points


def _text(text, x, y, size, colour=TEXT, align="CENTER"):
    if not text:
        return 0
    blf.size(0, size)
    width, height = blf.dimensions(0, text)
    if align == "CENTER":
        x -= width / 2.0
    elif align == "RIGHT":
        x -= width
    blf.color(0, 0.0, 0.0, 0.0, 0.65)
    blf.position(0, x + 1, y - height / 2.0 - 1, 0)
    blf.draw(0, text)
    blf.color(0, *colour)
    blf.position(0, x, y - height / 2.0, 0)
    blf.draw(0, text)
    return width


def _text_width(text, size):
    blf.size(0, size)
    return blf.dimensions(0, text)[0]


def _wrap(text, size, max_width, max_lines=4):
    words = (text or "").split()
    lines, line = [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if line and _text_width(trial, size) > max_width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,") + "..."
    return lines


def _draw_swatch(shader, item, x, y, radius, selected, hovered):
    texture = _SWATCHES.get(item.get("swatch_key"))
    if texture is not None:
        try:
            image_shader = gpu.shader.from_builtin("IMAGE")
            steps = 40
            pos, uv = [], []
            for i in range(steps):
                a1 = 2 * math.pi * i / steps
                a2 = 2 * math.pi * (i + 1) / steps
                pos += [(x, y),
                        (x + radius * math.cos(a1),
                         y + radius * math.sin(a1)),
                        (x + radius * math.cos(a2),
                         y + radius * math.sin(a2))]
                uv += [(0.5, 0.5),
                       (0.5 + 0.5 * math.cos(a1), 0.5 + 0.5 * math.sin(a1)),
                       (0.5 + 0.5 * math.cos(a2), 0.5 + 0.5 * math.sin(a2))]
            batch = batch_for_shader(image_shader, "TRIS",
                                     {"pos": pos, "texCoord": uv})
            image_shader.bind()
            image_shader.uniform_sampler("image", texture)
            batch.draw(image_shader)
        except Exception:
            texture = None
    if texture is None:
        colour = tuple(item["color"]) + (1.0,)
        _batch(shader, _fan(x, y, radius), colour)
        colour2 = tuple(item["color2"]) + (0.85,)
        _batch(shader, _fan(x, y, radius, 200, 340), colour2)
    if selected:
        _batch(shader, _ring(x, y, radius + 2.5, radius + 5.5), ORANGE)
    elif hovered:
        _batch(shader, _ring(x, y, radius + 2.0, radius + 4.0),
               (0.85, 0.87, 0.9, 0.9))
    else:
        _batch(shader, _ring(x, y, radius, radius + 1.2),
               (0.0, 0.0, 0.0, 0.55))


def _draw_photo_preview(shader, cx, cy, box_w, box_h):
    """The 2 x 2 repeat preview, framed, at the photo's own shape."""
    texture = _PHOTO_PREVIEW["texture"]
    if texture is None:
        return False
    aspect = _PHOTO_PREVIEW["aspect"] or 1.0
    w = min(box_w, box_h * aspect)
    h = w / aspect
    x1, y1, x2, y2 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    _batch(shader, _rounded_rect(x1 - 2, y1 - 2, x2 + 2, y2 + 2, radius=4),
           DISC_EDGE)
    try:
        image_shader = gpu.shader.from_builtin("IMAGE")
        batch = batch_for_shader(
            image_shader, "TRIS",
            {"pos": [(x1, y1), (x2, y1), (x2, y2),
                     (x1, y1), (x2, y2), (x1, y2)],
             "texCoord": [(0, 0), (1, 0), (1, 1),
                          (0, 0), (1, 1), (0, 1)]})
        image_shader.bind()
        image_shader.uniform_sampler("image", texture)
        batch.draw(image_shader)
    except Exception:
        return False
    return True


def _draw_arc(shader, x, y, radius, fraction, width=4.0, colour=ORANGE):
    """Dial arc: starts at seven o'clock, sweeps clockwise over the top."""
    _batch(shader, _ring(x, y, radius - width / 2, radius + width / 2,
                         -135, 225), (0.24, 0.26, 0.30, 1.0))
    if fraction > 0.003:
        _batch(shader, _ring(x, y, radius - width / 2, radius + width / 2,
                             225 - 270 * _clamp(fraction), 225), colour)


def _draw_pill(shader, rect, label, size, hovered=False, accent=False):
    colour = ORANGE if accent else (PILL_HOVER if hovered else PILL)
    _batch(shader, _rounded_rect(rect[0] - 1.2, rect[1] - 1.2,
                                 rect[2] + 1.2, rect[3] + 1.2), DISC_EDGE)
    _batch(shader, _rounded_rect(rect[0], rect[1], rect[2], rect[3]), colour)
    _text(label, (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2, size,
          ORANGE_DARK if accent else TEXT)


def draw_wheel(state, width, height):
    """Draw the whole wheel into the current GPU context. Used by the
    viewport handler and, for checks, by an offscreen render."""
    geom = layout_geometry(width, height)
    cx, cy, radius, scale = geom["cx"], geom["cy"], geom["r"], geom["scale"]
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    hover = state.hover

    def is_hover(kind, payload=None):
        if not hover or hover[0] != kind:
            return False
        if payload is None:
            return True
        other = hover[1]
        if isinstance(other, dict) and isinstance(payload, dict):
            return (other.get("kind") == payload.get("kind")
                    and other.get("id") == payload.get("id"))
        return other == payload

    # Disc
    _batch(shader, _fan(cx, cy, radius + 10), (0.0, 0.0, 0.0, 0.35))
    _batch(shader, _fan(cx, cy, radius), DISC)
    _batch(shader, _ring(cx, cy, radius - 1.2, radius), DISC_EDGE)

    # Inner ring categories
    for index, page in enumerate(INNER_PAGES):
        start, end, centre = segment_angles(index)
        selected = state.page == page
        colour = (ORANGE if selected
                  else SEGMENT_HOVER if is_hover("page", page) else SEGMENT)
        _batch(shader, _ring(cx, cy, geom["ring_in"], geom["ring_out"],
                             start, end), colour)
        angle = math.radians(centre)
        mid = (geom["ring_in"] + geom["ring_out"]) / 2.0
        _text(page, cx + mid * math.cos(angle), cy + mid * math.sin(angle),
              12.0 * scale, ORANGE_DARK if selected else TEXT)

    # Outer ring
    items = state.page_items()
    positions = item_positions(geom, len(items))
    for item, (x, y, angle) in zip(items, positions):
        hovered = is_hover("item", item)
        if item["kind"] == "param":
            r = geom["swatch_r"] * 1.08
            _batch(shader, _fan(x, y, r),
                   (0.16, 0.17, 0.20, 0.98) if item["selected"]
                   else (0.10, 0.11, 0.13, 0.98))
            _draw_arc(shader, x, y, r - 4,
                      state.param_fraction(item["id"]), width=3.5)
            _text(item["sub"], x, y, 11.5 * scale,
                  ORANGE if item["selected"] else TEXT)
            if item["selected"]:
                _batch(shader, _ring(x, y, r + 2.5, r + 5.0), ORANGE)
        elif item["kind"] in ("quality", "mapping", "add_photo",
                              "photo_kind", "wear_action",
                              "layer_action", "paint_action",
                              "layer_source", "uv_choice",
                              "paint_mode", "layer_tiling",
                              "layer_photo_kind"):
            r = geom["swatch_r"] * (1.18 if item["kind"] == "photo_kind"
                                    else 1.05)
            _batch(shader, _fan(x, y, r),
                   (0.20, 0.22, 0.26, 0.98) if item["selected"]
                   else (0.11, 0.12, 0.145, 0.98))
            mark = {"Draft": "Fast", "Balanced": "Mid", "Final": "Fine",
                    "shape": "Shape", "uv": "UV", "back": "<",
                    "off": "Off", "remove_all": "None",
                    "add": "+", "layer_back": "<", "start": "Paint",
                    "paint": "Paint", "erase": "Erase",
                    "controls": "Dials", "mask": "Mask",
                    "invert": "Flip", "up": "Up", "down": "Down",
                    "hide": "Hide", "duplicate": "Copy",
                    "remove": "Out", "clear": "Clear",
                    "layers": "Layers", "weld": "Weld",
                    "__create__": "New",
                    "add_photo": "+"}.get(item["id"], "")
            if item["kind"] == "photo_kind":
                mark = item["name"]
            mark_size = (20 * scale if mark == "+" else 12 * scale)
            while mark and _text_width(mark, mark_size) > r * 1.82 \
                    and mark_size > 7:
                mark_size -= 0.5
            _text(mark, x, y, mark_size,
                  ORANGE if item["selected"] or mark == "+" else MUTED)
            if item["selected"]:
                _batch(shader, _ring(x, y, r + 2.5, r + 5.5), ORANGE)
            elif hovered:
                _batch(shader, _ring(x, y, r + 2, r + 4),
                       (0.85, 0.87, 0.9, 0.9))
        else:
            _draw_swatch(shader, item, x, y, geom["swatch_r"],
                         item["selected"], hovered)
        if item["kind"] == "photo_kind":
            continue
        # Label just outside the swatch, pushed out by however much
        # of its own width and height lies along the radius, so long
        # names at the sides never sit on the swatch.
        size = 12 * scale
        rough_r = geom["item_r"] + geom["swatch_r"] + 20 * scale
        lines = _wrap(item["name"], size,
                      min(100 * scale,
                          6.28 * rough_r / max(1, len(items)) * 0.98),
                      max_lines=2)
        sub = item["sub"] if item["kind"] != "param" else ""
        block = len(lines) * 15 * scale + (14 * scale if sub else 0)
        text_w = max([_text_width(line, size) for line in lines] + [0])
        label_r = (geom["item_r"] + geom["swatch_r"] + 6 * scale
                   + abs(math.cos(angle)) * text_w * 0.42
                   + abs(math.sin(angle)) * block * 0.5)
        lx = cx + label_r * math.cos(angle)
        ly = cy + label_r * math.sin(angle)
        top = ly + block / 2.0 - 7.5 * scale
        for i, line in enumerate(lines):
            _text(line, lx, top - i * 15 * scale, size,
                  ORANGE if item["selected"] else TEXT)
        if sub:
            _text(sub, lx, top - len(lines) * 15 * scale, 10.5 * scale,
                  MUTED)

    hint = state.hint()
    if not items and hint:
        for i, line in enumerate(_wrap(hint, 13 * scale, radius * 0.9, 3)):
            _text(line, cx, cy + radius * 0.70 - i * 18 * scale,
                  13 * scale, MUTED)

    # Paging
    if state.page_count() > 1:
        for key, glyph in (("prev", "<"), ("next", ">")):
            px, py, pr = geom[key]
            _batch(shader, _fan(px, py, pr),
                   PILL_HOVER if is_hover(key) else PILL)
            _batch(shader, _ring(px, py, pr - 1.2, pr), DISC_EDGE)
            _text(glyph, px, py + 1, 17 * scale, TEXT)
        label = "Page %d of %d" % (state.page_index + 1, state.page_count())
        w = _text_width(label, 12 * scale) + 28
        rect = (cx - w / 2, cy - radius - 2, cx + w / 2, cy - radius + 24)
        _batch(shader, _rounded_rect(*rect), PILL)
        _text(label, cx, cy - radius + 11, 12 * scale, MUTED)

    # Centre dial
    centre_r = geom["centre_r"]
    _batch(shader, _fan(cx, cy, centre_r), CENTRE)
    _batch(shader, _ring(cx, cy, centre_r - 1.2, centre_r), DISC_EDGE)
    recipe = state.recipe
    if state.mode == "naming":
        _text("Name your material", cx, cy + centre_r * 0.52, 14 * scale,
              MUTED)
        rect = (cx - centre_r * 0.86, cy - 19, cx + centre_r * 0.86, cy + 19)
        _batch(shader, _rounded_rect(*rect, radius=10),
               (0.16, 0.17, 0.20, 1.0))
        shown = state.name_text + "|"
        _text(shown, cx, cy, 15 * scale, TEXT)
        _text("Enter saves it", cx, cy - centre_r * 0.42, 12 * scale, MUTED)
        _text("Esc cancels", cx, cy - centre_r * 0.42 - 18 * scale,
              12 * scale, FAINT)
    elif state.param_key and state.page in PARAM_PAGES \
            and (recipe or state.is_photo):
        key = state.param_key
        spec = state.spec(key)
        _draw_arc(shader, cx, cy, centre_r - 9, state.param_fraction(key),
                  width=5.0)
        if key.startswith("colour_"):
            dot = (state.values.get("colour_red", 0.6),
                   state.values.get("colour_green", 0.6),
                   state.values.get("colour_blue", 0.6), 1.0)
            _batch(shader, _fan(cx, cy + centre_r * 0.66, 15 * scale), dot)
            _batch(shader, _ring(cx, cy + centre_r * 0.66, 15 * scale,
                                 16.5 * scale), DISC_EDGE)
        if state.is_photo and state.page not in ("Layers", "Paint"):
            # The repeat preview rides along, so crop, straighten and
            # blend are visible while dragging, model or no model.
            _draw_photo_preview(shader, cx, cy + centre_r * 0.60,
                                centre_r * 1.05, centre_r * 0.62)
            _text(spec["name"], cx, cy + centre_r * 0.16, 14.5 * scale,
                  MUTED)
            _text(format_value(key, state.param_value(key), spec), cx,
                  cy - centre_r * 0.14, 27 * scale, ORANGE)
            _text("Drag up or down", cx, cy - centre_r * 0.44,
                  11.5 * scale, FAINT)
        else:
            _text(spec["name"], cx, cy + centre_r * 0.34, 14.5 * scale,
                  MUTED)
            _text(format_value(key, state.param_value(key), spec), cx,
                  cy + centre_r * 0.02, 30 * scale, ORANGE)
            _text("Drag up or down", cx, cy - centre_r * 0.34,
                  11.5 * scale, FAINT)
        for key_name, rect in step_rects(geom, state).items():
            _draw_pill(shader, rect, rect[4], 17 * scale,
                       hovered=is_hover("step", key_name))
    elif state.page == "Layers" and (recipe or state.is_photo):
        layer = state.current_layer()
        draft = (state.layer_draft or {}).get("layer")
        if state.layer_view in ("layer", "controls", "mask") and layer \
                and not draft:
            y = cy + centre_r * 0.66
            for line in _wrap(layer["name"], 15 * scale,
                              centre_r * 1.55, 3):
                _text(line, cx, y, 15 * scale, TEXT)
                y -= 19 * scale
            _text(layers_module.MASKS[layer["mask"]]["name"]
                  + (" - inverted" if layer.get("inverted") else "")
                  + ("" if layer.get("visible", True) else " - hidden"),
                  cx, y - 2, 11.5 * scale, ORANGE)
            y -= 30 * scale
            for line in _wrap("Controls, mask, order and visibility "
                              "are around the wheel. The model "
                              "changes as you go.",
                              11.5 * scale, centre_r * 1.5, 5):
                _text(line, cx, y, 11.5 * scale, MUTED)
                y -= 16 * scale
        elif state.layer_draft is not None:
            _text("New Layer", cx, cy + centre_r * 0.62, 17 * scale, TEXT)
            y = cy + centre_r * 0.30
            steps = {"role": "What job is this layer doing?",
                     "source": "What is it made of?",
                     "family": "Which kind of material?",
                     "material": "Pick the material.",
                     "layout": "How is it laid out?",
                     "photo": "A saved photo, or a new one.",
                     "photo_kind": "What kind of material is the photo?",
                     "photo_tiling": "How does the photo repeat?",
                     "uv": "Which UV map does it sit in?",
                     "mask": "Where does it show? Choose its mask."}
            for line in _wrap(steps.get(state.layer_view, ""),
                              12.5 * scale, centre_r * 1.5, 4):
                _text(line, cx, y, 12.5 * scale, ORANGE)
                y -= 17 * scale
            y -= 8 * scale
            for line in _wrap("Nothing is added until you have chosen "
                              "it all yourself.",
                              11 * scale, centre_r * 1.5, 4):
                _text(line, cx, y, 11 * scale, MUTED)
                y -= 15 * scale
        else:
            _text("Layers", cx, cy + centre_r * 0.78, 17 * scale, TEXT)
            y = cy + centre_r * 0.52
            if state.layers:
                names = [l["name"] + ("" if l.get("visible", True)
                                      else " (hidden)")
                         for l in reversed(state.layers)]
                for name in names[:5]:
                    shown = name
                    while _text_width(shown, 11 * scale) > \
                            centre_r * 1.62 and len(shown) > 10:
                        shown = shown[:-1].rstrip()
                    _text(shown, cx, y, 11 * scale, TEXT)
                    y -= 16 * scale
                if len(names) > 5:
                    _text("+ %d more" % (len(names) - 5), cx, y,
                          10.5 * scale, MUTED)
                    y -= 16 * scale
                _text("over " + state._base_name(), cx, y - 2,
                      11 * scale, ORANGE)
            else:
                for line in _wrap("No layers. The base material alone, "
                                  "exactly as before. Add a Layer "
                                  "builds primer, paint, clear layer, "
                                  "rust, dirt or a decal over it.",
                                  11.5 * scale, centre_r * 1.5, 7):
                    _text(line, cx, y, 11.5 * scale, MUTED)
                    y -= 16 * scale
    elif state.page == "Paint" and (recipe or state.is_photo):
        _text("Paint", cx, cy + centre_r * 0.66, 17 * scale, TEXT)
        y = cy + centre_r * 0.36
        if state.paint_view == "brush" and state.paint_target:
            for line in _wrap(state.paint_target_name(), 13 * scale,
                              centre_r * 1.55, 3):
                _text(line, cx, y, 13 * scale, ORANGE)
                y -= 18 * scale
            y -= 6 * scale
            words = ("Choose Paint or Erase, set the brush, then Start "
                     "Painting. Blender's own Texture Paint does the "
                     "painting; Back to TEXTERIAL is in the "
                     "sidebar.")
        elif state.paint_view == "uv":
            words = ("Which UV map will you paint in? Your own maps "
                     "stay untouched; a made one is named and told "
                     "to you.")
        elif state.paint_view == "layers":
            words = "Which layer's mask are you painting?"
        else:
            words = ("Nothing is picked. Choose dirt, rust, rubbed "
                     "wear, scratches, a layer mask or a weld path, "
                     "then paint it on the actual model.")
        for line in _wrap(words, 11.5 * scale, centre_r * 1.5, 8):
            _text(line, cx, y, 11.5 * scale, MUTED)
            y -= 16 * scale
    elif state.page == "Wear" and state.wear_context() is not None:
        if state.wear_effect in state.wear_enabled:
            effect = wear_module.EFFECTS[state.wear_effect]
            y = cy + centre_r * 0.60
            for line in _wrap(effect["name"], 16.5 * scale,
                              centre_r * 1.55, 2):
                _text(line, cx, y, 16.5 * scale, TEXT)
                y -= 21 * scale
            _text("On", cx, y - 2, 12.5 * scale, ORANGE)
            y -= 30 * scale
            for line in _wrap("Drag a dial around the wheel. It "
                              "changes on the model as you go.",
                              11.5 * scale, centre_r * 1.5, 4):
                _text(line, cx, y, 11.5 * scale, MUTED)
                y -= 16 * scale
        else:
            _text("Wear", cx, cy + centre_r * 0.62, 17 * scale, TEXT)
            _text("Placed by the model's own shape", cx,
                  cy + centre_r * 0.36, 11.5 * scale, ORANGE)
            y = cy + centre_r * 0.08
            if state.wear_enabled:
                names = ", ".join(wear_module.EFFECTS[e]["name"]
                                  for e in state.wear_enabled)
                lines = _wrap("On: " + names, 10.5 * scale,
                              centre_r * 1.55, 7)
            else:
                lines = _wrap("Nothing is on. Click an effect to "
                              "turn it on; edges, creases and top "
                              "faces come from the model itself.",
                              11.5 * scale, centre_r * 1.5, 5)
            for line in lines:
                _text(line, cx, y, 11.5 * scale, MUTED)
                y -= 16 * scale
            if state.missing_choices():
                _text("Not on the model yet", cx, cy - centre_r * 0.82,
                      11.5 * scale, ORANGE)
    elif state.page == "Saved" and state.chosen_preset():
        preset = state.chosen_preset()
        _text(preset["name"], cx, cy + centre_r * 0.72, 15 * scale, TEXT)
        if state.confirm_delete:
            _text("Delete this saved material?", cx, cy + centre_r * 0.42,
                  12.5 * scale, MUTED)
        elif state.editing_preset_id == preset["id"]:
            _text("Editing: Save updates it", cx, cy + centre_r * 0.42,
                  12 * scale, ORANGE)
        for key_name, rect in saved_action_rects(geom, state).items():
            _draw_pill(shader, rect, rect[4], 13 * scale,
                       hovered=is_hover("saved_action", key_name),
                       accent=(key_name == "confirm_delete"))
    elif state.is_photo:
        title = state.photo_display_name()
        if _text_width(title, 14.5 * scale) > centre_r * 1.6:
            while len(title) > 8 and _text_width(
                    title + "...", 14.5 * scale) > centre_r * 1.6:
                title = title[:-1].rstrip()
            title = title + "..."
        _text(title, cx, cy + centre_r * 0.82, 14.5 * scale, TEXT)
        _draw_photo_preview(shader, cx, cy + centre_r * 0.20,
                            centre_r * 1.62, centre_r * 1.02)
        shown = _PHOTO_PREVIEW.get("tiling")
        if shown in photo_module.TILINGS:
            caption = ("%s, shown 2 x 2" % photo_module.TILINGS[shown])
        else:
            caption = "Plain repeat 2 x 2: seams still show"
        _text(caption, cx, cy - centre_r * 0.42, 11.5 * scale,
              ORANGE if not shown else MUTED)
        if not state.photo_kind:
            _text("Choose what kind of material it is", cx,
                  cy - centre_r * 0.66, 12 * scale, ORANGE)
        elif state.missing_choices():
            _text("Not on the model yet", cx, cy - centre_r * 0.64,
                  12 * scale, ORANGE)
            _text({"tiling": "Next: how it repeats, on Layout",
                   "quality": "Next: quality, on Quality",
                   "mapping": "Next: how it fits, on Quality"}.get(
                       state.missing_choices()[0], ""),
                  cx, cy - centre_r * 0.84, 11.5 * scale, MUTED)
        else:
            source_line = "%s, from %s" % (
                photo_module.KINDS[state.photo_kind]["name"],
                state.photo["filename"])
            if _text_width(source_line, 11.5 * scale) > centre_r * 1.7:
                while len(source_line) > 10 and _text_width(
                        source_line + "...", 11.5 * scale) > centre_r * 1.7:
                    source_line = source_line[:-1].rstrip()
                source_line += "..."
            _text(source_line, cx, cy - centre_r * 0.64, 11.5 * scale,
                  MUTED)
            _text("Estimates, not measured", cx, cy - centre_r * 0.84,
                  11 * scale, FAINT)
    elif recipe:
        y = cy + centre_r * 0.62
        for line in _wrap(recipe["name"], 16.5 * scale, centre_r * 1.55, 2):
            _text(line, cx, y, 16.5 * scale, TEXT)
            y -= 21 * scale
        _text(state.layout or "", cx, y - 2, 12.5 * scale, ORANGE)
        y -= 26 * scale
        if state.missing_choices():
            waiting = ("Not on the model yet. "
                       + state.choice_guidance())
            for line in _wrap(waiting, 12 * scale, centre_r * 1.5, 5):
                _text(line, cx, y, 12 * scale, ORANGE)
                y -= 16 * scale
        else:
            for line in _wrap(recipe.get("description", ""), 11 * scale,
                              centre_r * 1.5, 5):
                _text(line, cx, y, 11 * scale, MUTED)
                y -= 15 * scale
    elif state.family_id:
        fam = state.family()
        _text(fam["name"] if fam else "", cx, cy + 16 * scale, 17 * scale,
              TEXT)
        _text("Pick a material", cx, cy - 16 * scale, 13 * scale, MUTED)
    else:
        _text("TEXTERIAL", cx, cy + 16 * scale, 17 * scale, TEXT)
        _text({"Family": "Pick a family",
               "Material": "Pick a family first",
               "Saved": "Your saved materials",
               "Photo": "Add a photo of a real surface",
               "Quality": "Detail and fit",
               "Wear": "Wear placed by the model's shape",
               "Layers": "Materials over materials",
               "Paint": "Paint on the model by hand",
               "Search": "Search results"}.get(state.page,
                                                "Pick a category"),
              cx, cy - 16 * scale, 13 * scale, MUTED)

    # Breadcrumb bar
    crumb = state.breadcrumb()
    size = 13.5 * scale
    w = min(_text_width(crumb, size) + 44, radius * 2)
    y = geom["breadcrumb_y"]
    _batch(shader, _rounded_rect(cx - w / 2, y - 16, cx + w / 2, y + 16),
           PILL)
    _text(crumb, cx, y, size, TEXT)

    # Search bar
    rect = geom["search"]
    active = state.mode == "search"
    _batch(shader, _rounded_rect(*rect),
           (0.16, 0.17, 0.20, 0.97) if active else PILL)
    if active:
        shown = (state.search_text + "|") if state.search_text else "|"
        _text(shown, rect[0] + 18, (rect[1] + rect[3]) / 2, 13.5 * scale,
              TEXT, align="LEFT")
        _text("Enter", rect[2] - 16, (rect[1] + rect[3]) / 2, 11 * scale,
              FAINT, align="RIGHT")
    else:
        shown = state.search_text or "Search materials..."
        _text(shown, rect[0] + 18, (rect[1] + rect[3]) / 2, 13.5 * scale,
              TEXT if state.search_text else MUTED, align="LEFT")

    # Help / status line: hovered thing first, then status, then where
    # the material's numbers come from.
    line = ""
    if hover and hover[0] == "item":
        line = hover[1].get("help") or hover[1]["name"]
    elif hover and hover[0] == "page":
        line = {
            "Family": "The kind of material.",
            "Photo": ("Your own photo of a real surface, made into a "
                      "material."),
            "Material": ("Pick one. It goes on the model once your "
                         "quality and fit are chosen."),
            "Layout": "How it is laid out: boards, bonds, slabs.",
            "Structure": "Size, pattern and grain.",
            "Surface": "Shine, depth and finish.",
            "Colour": "Colour, variation and contrast.",
            "Age": "Wear, dirt, grime and aging in the material itself.",
            "Wear": ("Wear placed by the model's own shape: edges, "
                     "creases, top dust, drips, scratches."),
            "Layers": ("Primer, paint, clear layer, rust, dirt and "
                       "decals over the base, each with its own mask."),
            "Paint": ("Brush dirt, rust, wear, scratches, a layer "
                      "mask or a weld path onto the model itself."),
            "Quality": "Texture detail and how it fits the model.",
            "Saved": "Your own saved materials.",
        }.get(hover[1], "")
    if not line:
        line = state.pending_message()
    if not line and time.monotonic() - state.status_time < 4.0:
        line = state.status
    if not line and state.is_photo:
        line = photo_module.PROVENANCE
    if not line and recipe:
        line = recipe.get("provenance", "")
    if line:
        size = 12.5 * scale
        while _text_width(line, size) > width - 40 and len(line) > 20:
            line = line[:-4].rstrip() + "..."
            if len(line) < 30:
                break
        _text(line, cx, geom["help_y"], size, MUTED)

    # Surprise / Save / Close
    for key, rect in geom["buttons"].items():
        _draw_pill(shader, rect, rect[4], 14 * scale,
                   hovered=is_hover("button", key))
    gpu.state.blend_set("NONE")
    return geom


# ----------------------------------------------------------------------
# Modal operator
# ----------------------------------------------------------------------

STATE = WheelState()
_ACTIVE = {"operator": None, "resume": False, "picker_from_wheel": False,
           "picker_purpose": "base_photo"}


def _reopen_wheel():
    """Bring the wheel back after Blender's file dialog, with the
    state exactly as it was left (plus any photo just added)."""
    if bpy.context.window is None or _ACTIVE["operator"] is not None:
        return None
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            region = next((r for r in area.regions if r.type == "WINDOW"),
                          None)
            if region is not None:
                _ACTIVE["resume"] = True
                with bpy.context.temp_override(window=bpy.context.window,
                                               area=area, region=region):
                    bpy.ops.material_wheel.open("INVOKE_DEFAULT")
            break
    return None


class MATERIAL_WHEEL_OT_add_photo(bpy.types.Operator):
    bl_idname = "material_wheel.add_photo"
    bl_label = "Add a Photo"
    bl_description = "Choose a photo of a real surface from your files"
    bl_options = {"REGISTER"}

    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    filter_glob: bpy.props.StringProperty(
        default=("*.jpg;*.jpeg;*.png;*.tif;*.tiff;*.bmp;*.webp;"
                 "*.exr;*.hdr;*.JPG;*.JPEG;*.PNG"),
        options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        purpose = _ACTIVE.get("picker_purpose")
        if purpose == "layer_photo":
            STATE.add_layer_photo(self.filepath)
        elif purpose == "decal":
            STATE.add_decal(self.filepath)
        else:
            STATE.add_photo(self.filepath)
        _ACTIVE["picker_purpose"] = "base_photo"
        if _ACTIVE["picker_from_wheel"]:
            _ACTIVE["picker_from_wheel"] = False
            bpy.app.timers.register(_reopen_wheel, first_interval=0.05)
        return {"FINISHED"}

    def cancel(self, context):
        if _ACTIVE["picker_from_wheel"]:
            _ACTIVE["picker_from_wheel"] = False
            bpy.app.timers.register(_reopen_wheel, first_interval=0.05)


class MATERIAL_WHEEL_OT_open(bpy.types.Operator):
    bl_idname = "material_wheel.open"
    bl_label = "Open TEXTERIAL"
    bl_description = ("Open the radial material wheel over the 3D view. "
                      "Nothing is selected until you pick it")
    bl_options = {"REGISTER"}

    _handle = None
    _timer = None
    _drag = None
    _region = None
    _area = None

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D"

    def invoke(self, context, event):
        if _ACTIVE["operator"] is not None:
            return {"CANCELLED"}
        if _ACTIVE["resume"]:
            _ACTIVE["resume"] = False   # back from the photo dialog
        else:
            STATE.reset()
        self._drag = None
        self._region = context.region
        self._area = context.area
        self._handle = bpy.types.SpaceView3D.draw_handler_add(
            self._draw, (context,), "WINDOW", "POST_PIXEL")
        self._timer = context.window_manager.event_timer_add(
            0.06, window=context.window)
        context.window_manager.modal_handler_add(self)
        _ACTIVE["operator"] = self
        context.area.tag_redraw()
        return {"RUNNING_MODAL"}

    def _draw(self, context):
        region = bpy.context.region
        if region is None or self._region is None:
            return
        if region.as_pointer() != self._region.as_pointer():
            return      # only the viewport the wheel was opened in
        draw_wheel(STATE, region.width, region.height)

    def _finish(self, context):
        STATE.flush_pending(context, pack=True)
        adapter.pack_wheel_images()
        if self._handle is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self._handle, "WINDOW")
            self._handle = None
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        _ACTIVE["operator"] = None
        if context.area:
            context.area.tag_redraw()
        return {"FINISHED"}

    def cancel(self, context):
        self._finish(context)

    # -- actions -------------------------------------------------------
    def _activate_item(self, context, item):
        kind = item["kind"]
        if kind == "family":
            STATE.pick_family(item["id"])
        elif kind == "material":
            STATE.pick_material(item["id"], context=context)
        elif kind == "layout":
            STATE.pick_layout(item["id"], context=context)
        elif kind == "quality":
            STATE.pick_quality(item["id"], context=context)
        elif kind == "mapping":
            STATE.pick_mapping(item["id"], context=context)
        elif kind == "preset":
            STATE.load_preset(item["preset"], context=context)
        elif kind == "param":
            STATE.pick_param(item["id"])
        elif kind == "photo_kind":
            STATE.pick_photo_kind(item["id"], context=context)
        elif kind == "tiling":
            STATE.pick_tiling(item["id"], context=context)
        elif kind == "wear_effect":
            STATE.pick_wear_effect(item["id"], context=context)
        elif kind == "wear_action":
            if item["id"] == "back":
                STATE.wear_effect = None
                STATE.param_key = None
            elif item["id"] == "off" and STATE.wear_effect:
                STATE.turn_off_wear(STATE.wear_effect, context=context)
            elif item["id"] == "remove_all":
                STATE.remove_all_wear(context=context)
        elif kind == "layer_role":
            STATE.pick_layer_role(item["id"])
        elif kind == "layer_source":
            STATE.pick_layer_source(item["id"])
        elif kind == "layer_family":
            STATE.pick_layer_family(item["id"])
        elif kind == "layer_material":
            STATE.pick_layer_material(item["id"])
        elif kind == "layer_layout":
            STATE.pick_layer_layout(item["id"])
        elif kind == "layer_photo_preset":
            STATE.pick_saved_photo_layer(item["preset"])
        elif kind == "layer_photo_kind":
            STATE.pick_layer_photo_kind(item["id"])
        elif kind == "layer_tiling":
            STATE.pick_layer_tiling(item["id"])
        elif kind == "layer_mask":
            STATE.pick_layer_mask(item["id"], context=context)
        elif kind == "layer_item":
            STATE.layer_uid = item["id"]
            STATE.layer_view = "layer"
            STATE.param_key = None
            STATE.page_index = 0
        elif kind == "layer_base":
            STATE.status = ("The base is %s. The control pages change "
                            "it; picking a new base starts a fresh "
                            "stack." % STATE._base_name())
        elif kind == "layer_action":
            STATE.layer_action(item["id"], context=context)
        elif kind == "uv_choice":
            STATE.pick_uv(item["id"], context=context)
        elif kind == "paint_effect":
            STATE.pick_paint_effect(item["id"], context=context)
        elif kind == "paint_layer":
            STATE.pick_paint_layer(item["id"], context=context)
        elif kind == "paint_mode":
            STATE.paint_mode = item["id"]
        elif kind == "paint_action":
            if item["id"] == "back":
                STATE.paint_view = "targets"
                STATE.paint_target = None
                STATE.paint_mode = None
                STATE.paint_values = {}
                STATE.param_key = None
                STATE.page_index = 0
            elif item["id"] == "layers":
                STATE.paint_view = "layers"
                STATE.page_index = 0
            elif item["id"] == "weld":
                STATE.pick_paint_weld(context=context)
            elif item["id"] == "clear":
                STATE.clear_paint(context=context)

    def _open_photo_picker(self, context):
        """Blender's own file dialog.  The wheel steps aside for it and
        comes back with everything as it was, photo added or not."""
        self._finish(context)
        _ACTIVE["picker_from_wheel"] = True

        def show():
            if bpy.context.window is not None:
                bpy.ops.material_wheel.add_photo("INVOKE_DEFAULT")
            return None

        bpy.app.timers.register(show, first_interval=0.05)
        return {"FINISHED"}

    def _saved_action(self, context, key):
        preset = STATE.chosen_preset()
        if not preset:
            return
        if key == "edit":
            STATE.load_preset(preset, context=context, editing=True)
            STATE.status = ("Editing \"%s\". Change anything, then "
                            "Save updates it." % preset["name"])
        elif key == "duplicate":
            copy = presets.duplicate_preset(preset["id"])
            STATE.saved_presets(refresh=True)
            if copy:
                STATE.status = "Copied as \"%s\"." % copy["name"]
        elif key == "delete":
            STATE.confirm_delete = True
        elif key == "cancel_delete":
            STATE.confirm_delete = False
        elif key == "confirm_delete":
            name = preset["name"]
            presets.delete_preset(preset["id"])
            STATE.saved_presets(refresh=True)
            STATE.preset_id = None
            STATE.editing_preset_id = None
            STATE.confirm_delete = False
            STATE.status = "Deleted \"%s\". The model keeps its material." \
                % name

    def _button(self, context, key):
        if key == "close":
            return self._finish(context)
        if key == "surprise":
            STATE.surprise(context=context)
        elif key == "save":
            if not STATE.recipe and not STATE.is_photo:
                STATE.status = ("Pick a material, or add a photo, "
                                "first, then save it.")
            elif STATE.missing_choices():
                STATE.status = STATE.pending_message()
            elif STATE.editing_preset_id:
                preset = STATE.chosen_preset()
                STATE.save_current(preset["name"] if preset else None)
            else:
                STATE.mode = "naming"
                STATE.name_text = (STATE.photo_display_name()
                                   if STATE.is_photo
                                   else STATE.recipe["name"])
        return {"RUNNING_MODAL"}

    def _typing(self, context, event):
        if event.type == "ESC" and event.value == "PRESS":
            STATE.mode = None
            return {"RUNNING_MODAL"}
        if event.value != "PRESS":
            return {"RUNNING_MODAL"}
        field = "search_text" if STATE.mode == "search" else "name_text"
        if event.type in ("RET", "NUMPAD_ENTER"):
            if STATE.mode == "search":
                STATE.mode = None
                STATE.run_search(STATE.search_text)
            else:
                name = STATE.name_text.strip()
                STATE.mode = None
                if name:
                    STATE.save_current(name)
        elif event.type == "BACK_SPACE":
            setattr(STATE, field, getattr(STATE, field)[:-1])
        elif event.unicode and event.unicode.isprintable():
            setattr(STATE, field, getattr(STATE, field) + event.unicode)
        return {"RUNNING_MODAL"}

    # -- modal ---------------------------------------------------------
    def modal(self, context, event):
        if context.area is None or context.area.type != "VIEW_3D":
            return self._finish(context)
        region = self._region or context.region
        geom = layout_geometry(region.width, region.height)
        x, y = event.mouse_x - region.x, event.mouse_y - region.y

        if event.type == "TIMER":
            STATE.flush_pending(context, pack=False)
            ensure_photo_preview(STATE)
            ensure_swatches(STATE.page_items())
            context.area.tag_redraw()
            return {"RUNNING_MODAL"}

        if STATE.mode in ("search", "naming"):
            if event.type == "LEFTMOUSE" and event.value == "PRESS":
                if STATE.mode == "search" and not _in_rect(geom["search"],
                                                           x, y):
                    STATE.mode = None
                else:
                    return {"RUNNING_MODAL"}
            elif event.type not in ("MOUSEMOVE", "INBETWEEN_MOUSEMOVE"):
                result = self._typing(context, event)
                context.area.tag_redraw()
                return result

        # Viewport navigation stays alive: orbit anywhere, zoom
        # anywhere except over the centre dial.
        if event.type == "MIDDLEMOUSE":
            return {"PASS_THROUGH"}
        hit = hit_test(STATE, geom, x, y)
        if event.type in ("WHEELUPMOUSE", "WHEELDOWNMOUSE"):
            steps = 1 if event.type == "WHEELUPMOUSE" else -1
            if event.shift:
                steps *= 0.2
            if hit and hit[0] == "centre" and STATE.param_key:
                STATE.nudge_param(STATE.param_key, steps, context=context)
                context.area.tag_redraw()
                return {"RUNNING_MODAL"}
            if hit and hit[0] == "item" and hit[1]["kind"] == "param":
                STATE.pick_param(hit[1]["id"])
                STATE.nudge_param(hit[1]["id"], steps, context=context)
                context.area.tag_redraw()
                return {"RUNNING_MODAL"}
            return {"PASS_THROUGH"}

        if event.type in ("MOUSEMOVE", "INBETWEEN_MOUSEMOVE"):
            if self._drag:
                key, start_y, start_fraction = self._drag
                travel = 900.0 if event.shift else 240.0
                STATE.set_param_fraction(
                    key, start_fraction + (y - start_y) / travel,
                    context=context)
            else:
                STATE.hover = hit
            context.area.tag_redraw()
            return {"RUNNING_MODAL"}

        if event.type == "ESC" and event.value == "PRESS":
            if STATE.confirm_delete:
                STATE.confirm_delete = False
                context.area.tag_redraw()
                return {"RUNNING_MODAL"}
            return self._finish(context)

        if event.type == "LEFTMOUSE":
            if event.value == "RELEASE":
                if self._drag:
                    self._drag = None
                    STATE.apply_current(context, pack=True)
                    context.area.tag_redraw()
                    return {"RUNNING_MODAL"}
                return {"PASS_THROUGH"} if hit is None else {"RUNNING_MODAL"}
            if event.value == "PRESS":
                if hit is None:
                    # Outside the wheel the viewport is still Blender:
                    # selecting another model just works.
                    return {"PASS_THROUGH"}
                kind, payload = hit
                if kind == "button":
                    result = self._button(context, payload)
                    context.area.tag_redraw()
                    return result
                if kind == "search":
                    STATE.mode = "search"
                elif kind == "page":
                    STATE.pick_page(payload)
                elif kind == "prev":
                    STATE.page_index = max(0, STATE.page_index - 1)
                elif kind == "next":
                    STATE.page_index = min(STATE.page_count() - 1,
                                           STATE.page_index + 1)
                elif kind == "saved_action":
                    self._saved_action(context, payload)
                elif kind == "step" and STATE.param_key:
                    STATE.nudge_param(STATE.param_key,
                                      1 if payload == "plus" else -1,
                                      context=context)
                elif kind == "centre":
                    if STATE.param_key and STATE.page in PARAM_PAGES:
                        self._drag = (STATE.param_key, y,
                                      STATE.param_fraction(STATE.param_key))
                elif kind == "item" and payload["kind"] in (
                        "add_photo", "layer_photo_file", "decal_file"):
                    _ACTIVE["picker_purpose"] = {
                        "add_photo": "base_photo",
                        "layer_photo_file": "layer_photo",
                        "decal_file": "decal"}[payload["kind"]]
                    return self._open_photo_picker(context)
                elif kind == "item" and payload["kind"] == "paint_action" \
                        and payload["id"] == "start":
                    if STATE.start_painting(context=context):
                        # The wheel steps aside for Blender's Texture
                        # Paint; the sidebar brings it back as it was.
                        return self._finish(context)
                    context.area.tag_redraw()
                    return {"RUNNING_MODAL"}
                elif kind == "item":
                    self._activate_item(context, payload)
                    if payload["kind"] == "param":
                        self._drag = (payload["id"], y,
                                      STATE.param_fraction(payload["id"]))
                context.area.tag_redraw()
                return {"RUNNING_MODAL"}
        return {"RUNNING_MODAL"}


def active_operator():
    return _ACTIVE["operator"]


class MATERIAL_WHEEL_OT_back_from_painting(bpy.types.Operator):
    bl_idname = "material_wheel.back_from_painting"
    bl_label = "Back to TEXTERIAL"
    bl_description = ("Finish painting, pack the painted mask, and "
                      "open the wheel again with everything as it was")
    bl_options = {"REGISTER"}

    def execute(self, context):
        session = STATE.paint_session
        layers_module.finish_painting(context, session)
        STATE.paint_session = None
        STATE.apply_current(context, pack=True)
        STATE.page = "Paint"
        bpy.app.timers.register(_reopen_wheel, first_interval=0.05)
        return {"FINISHED"}


class MATERIAL_WHEEL_OT_undo_paint(bpy.types.Operator):
    bl_idname = "material_wheel.undo_paint"
    bl_label = "Undo Last Stroke"
    bl_description = "Blender's own undo, for the last brush stroke"
    bl_options = {"REGISTER"}

    def execute(self, context):
        try:
            bpy.ops.ed.undo()
        except RuntimeError:
            pass
        return {"FINISHED"}
