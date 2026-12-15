"""Model-aware wear for TEXTERIAL (upgrade 2 of 3).

Wear is placed by the actual shape of the model, not by texture
noise alone: rubbed edges on the model's exposed convex edges, dirt
and rust in its concave creases, recesses and contact lines, dust on
its upward faces, drips running down its vertical faces from the
edges and creases above them, oil and fingerprint sheen, directional
scratches, and weld heat colour along sharp concave seams (or seams
the user marked in Blender).  Hand-marked weld paths come with hand
painting, the next upgrade; nothing here is a dead control meanwhile.

How the shape is read, and why it works in Material Preview and
Cycles alike: Blender's Geometry pointiness is Cycles-only, so this
module does not use it.  It measures the mesh itself -- the angle and
sign (convex or concave) of every edge, contact lines where parts
meet, a ray-cast occlusion reading per vertex, and which edges sit
above which vertical faces -- and bakes that into named, non-
destructive mask data on the model:

- Ordinary models get a mask picture on their own named UV layer,
  "TEXTERIAL Wear", with one small chart per triangle.  Because
  the masks are measured per pixel from real distances to real edges,
  a plain low-poly cube gets wear on its edges only, not smeared over
  whole faces the way vertex colours would smear it.  The user's own
  UV maps are untouched and stay active, so this works with shape
  mapping and UV mapping alike.
- Dense models (over ATLAS_TRIANGLE_LIMIT triangles) get named colour
  attributes instead: at that density the vertices themselves carry
  the shape, and a chart per triangle would waste memory.  The method
  used is recorded on the material and stated in the README; it is
  not a silent feature removal, every effect still works.

The shader then combines those masks with the model's true normal
(dust only settles facing up, drips only run on vertical faces) and
procedural breakup, and layers each effect with correct behaviour:
exposed metal is metallic and shiny, dirt, dust and rust are rough
and non-metal, oil lowers roughness, and relief goes through the
same bump as the material.  No lights or world are touched.

Nothing is selected here either.  An effect exists only because the
user clicked it on the Wear page; its dials start at authored values
at that moment, exactly as a picked material carries its recipe
values, and turning it off removes it.  With no effect on, no wear
nodes, pictures, UV layer or attributes are made at all.

This is also the seam for layers and hand painting: a wear pass takes
the sockets of whatever came before it (a library source, a photo
source, later a stack of layers) plus the model, and hands back
colour, roughness, metalness, height, clear layer and transmission
sockets.  Painting can add its own masks beside the shape masks here
and feed the same layering.
"""

import hashlib
import json
import math
import time

import bpy

UV_LAYER = "TEXTERIAL Wear"
SHAPE_ATTRIBUTE = "TEXTERIAL Wear Shape"
FLOW_ATTRIBUTE = "TEXTERIAL Wear Flow"
NODE_PREFIX = "TEXTERIAL Wear"

# Mask picture size across, by the quality the user chose.  Stated in
# the README; the material texture itself keeps its own sizes.
MASK_RESOLUTIONS = {"Draft": 512, "Balanced": 1024, "Final": 2048}
# Above this many triangles the vertices carry the shape themselves.
ATLAS_TRIANGLE_LIMIT = 5000


# ----------------------------------------------------------------------
# What kind of surface this is, and which effects belong to it
# ----------------------------------------------------------------------

_METALLIC_GENERATORS = frozenset(
    ("brushed_metal", "cast_metal", "machined_metal", "galvanized"))


def context_for_recipe(recipe):
    family = recipe.get("family", "")
    generator = recipe.get("generator", "")
    bare = generator in _METALLIC_GENERATORS or recipe.get("metalness", 0) > 0.5
    coated_metal = (family in ("metals", "automotive_coatings")
                    and not bare)
    return _context(
        group=family, bare_metal=bare, coated_metal=coated_metal,
        paint=family == "paint_and_coatings",
        smooth=bare or coated_metal or family in (
            "paint_and_coatings", "tile", "leather", "plastic",
            "glass", "rubber"),
        fabric=family == "fabric", ground=family == "ground",
        glass=family == "glass")


def context_for_photo_kind(kind_id):
    return _context(
        group=kind_id or "", bare_metal=kind_id == "metal",
        coated_metal=False, paint=kind_id == "paint",
        smooth=kind_id in ("metal", "paint", "tile", "leather",
                           "plastic", "rubber"),
        fabric=kind_id == "fabric", ground=kind_id == "ground",
        glass=False)


def _context(group, bare_metal, coated_metal, paint, smooth, fabric,
             ground, glass):
    return {
        "group": group, "bare_metal": bool(bare_metal),
        "coated_metal": bool(coated_metal), "paint": bool(paint),
        "smooth": bool(smooth), "fabric": bool(fabric),
        "ground": bool(ground), "glass": bool(glass),
        # Rust belongs to metal and to paint that may be over metal.
        "rust": bool(bare_metal or coated_metal or paint),
        # Weld heat belongs to metal work, bare or coated.
        "weld": bool(bare_metal or coated_metal),
    }


def effects_for(context):
    """The wear effects that belong to this surface, in wheel order.
    Nothing here is on; this is only what the Wear page offers."""
    if not context:
        return []
    out = []
    if not context["ground"]:
        out.append("edges")
    out.append("creases")
    if context["rust"]:
        out.append("rust")
    if not context["ground"]:
        out.append("dust")
    if not context["ground"] and not context["fabric"]:
        out.append("drips")
    if context["smooth"]:
        out.append("oil")
    if not context["fabric"] and not context["ground"]:
        out.append("scratches")
    if context["weld"]:
        out.append("weld")
    return out


# ----------------------------------------------------------------------
# Effects and their controls
# ----------------------------------------------------------------------

def _c(suffix, name, help_text, start, minimum=0.0, maximum=1.0,
       unit="%", decimals=0):
    return {"suffix": suffix, "name": name, "help": help_text,
            "start": start, "min": minimum, "max": maximum,
            "unit": unit, "decimals": decimals, "page": "Wear"}


def _colour_controls(what):
    return [
        _c("red", "Colour Red", "Red part of the %s colour." % what, 0.5),
        _c("green", "Colour Green", "Green part of the %s colour." % what, 0.5),
        _c("blue", "Colour Blue", "Blue part of the %s colour." % what, 0.5),
    ]


def _seed():
    return _c("seed", "Pattern Seed",
              "Rearranges this effect's breakup without changing "
              "where the model's shape puts it. The same seed always "
              "gives the same arrangement.",
              7.0, minimum=0.0, maximum=999.0, unit="")


EFFECTS = {
    "edges": {
        "name": "Rubbed Edges",
        "help": ("Shiny, rubbed places on the model's own exposed "
                 "edges and corners, where handling and knocks land "
                 "first. Paint and coatings rub through to bare "
                 "metal. Click to turn it on."),
        "color": (0.63, 0.65, 0.67),
        "controls": [
            _c("amount", "Amount", "How much of the edge is rubbed bare.", 0.65),
            _c("spread", "Spread",
               "How far the rubbing reaches in from the edge.", 0.35),
            _c("breakup", "Breakup",
               "How patchy and knocked the rubbing is, against one "
               "smooth line.", 0.45),
            _c("shine", "Edge Shine",
               "How polished the rubbed place is. High is bright "
               "and sharp in the light.", 0.70),
        ] + _colour_controls("rubbed edge") + [_seed()],
    },
    "creases": {
        "name": "Dirt in Creases",
        "help": ("Dark dirt and grime settled into the model's "
                 "creases, recesses, corners and the lines where "
                 "parts meet. Click to turn it on."),
        "color": (0.16, 0.13, 0.10),
        "controls": [
            _c("amount", "Amount", "How much dirt has built up.", 0.60),
            _c("spread", "Spread",
               "How far the dirt reaches out of the crease.", 0.45),
            _c("breakup", "Breakup",
               "How uneven the build-up is.", 0.50),
            _c("depth", "Build-Up Depth",
               "How much the dirt stands up in the light.", 0.40),
        ] + _colour_controls("dirt") + [_seed()],
    },
    "rust": {
        "name": "Rust in Creases",
        "help": ("Rough orange-brown rust blooming in the creases, "
                 "recesses and contact lines, where water sits. "
                 "Click to turn it on."),
        "color": (0.45, 0.22, 0.11),
        "controls": [
            _c("amount", "Amount", "How far the rust has taken hold.", 0.55),
            _c("spread", "Spread",
               "How far the rust creeps out of the crease.", 0.50),
            _c("breakup", "Breakup",
               "How blotchy the rust is, against an even coat.", 0.65),
            _c("depth", "Crust Depth",
               "How crusty and raised the rust feels in the light.", 0.60),
        ] + _colour_controls("rust") + [_seed()],
    },
    "dust": {
        "name": "Dust on Top",
        "help": ("Pale settled dust on the faces that point up, and "
                 "only there. Turn the model and the dust stays "
                 "honest to up. Click to turn it on."),
        "color": (0.72, 0.68, 0.60),
        "controls": [
            _c("amount", "Amount", "How thick the settled dust is.", 0.55),
            _c("spread", "Slope Reach",
               "How far down sloping faces the dust still settles. "
               "Walls stay clean either way.", 0.35),
            _c("breakup", "Breakup",
               "How unevenly the dust lies, with wiped places.", 0.50),
        ] + _colour_controls("dust") + [_seed()],
    },
    "drips": {
        "name": "Drips and Streaks",
        "help": ("Streaks running down the model's vertical faces, "
                 "starting at the edges and creases above them. "
                 "Click to turn it on."),
        "color": (0.28, 0.20, 0.14),
        "controls": [
            _c("amount", "Amount", "How strong the streaks are.", 0.55),
            _c("length", "Length",
               "How far down the streaks run before they fade.", 0.50),
            _c("width", "Streak Width",
               "Narrow drips against wide washed streaks.", 0.40),
            _c("lean", "Lean",
               "Tilts the streaks off straight down, in degrees, "
               "the way wind or a lean would.", 0.0,
               minimum=-30.0, maximum=30.0, unit="degrees"),
            _c("breakup", "Breakup",
               "How broken and uneven the streaks are.", 0.45),
        ] + _colour_controls("streak") + [_seed()],
    },
    "oil": {
        "name": "Oil and Fingerprints",
        "help": ("Oily sheen and fingerprint smudges on a smooth "
                 "surface: darker, and sharper in the light than "
                 "the clean surface around them. Click to turn it on."),
        "color": (0.12, 0.10, 0.08),
        "controls": [
            _c("amount", "Amount", "How much oil is on the surface.", 0.50),
            _c("patch", "Patch Size",
               "Small smears against broad oily patches.", 0.45),
            _c("fingerprints", "Fingerprints",
               "How many fingerprint smudges show in the sheen.", 0.45),
            _c("shine", "Sheen",
               "How sharp and wet the oily places are in the light.", 0.75),
        ] + _colour_controls("oil") + [_seed()],
    },
    "scratches": {
        "name": "Scratches",
        "help": ("Real scratch lines across the surface, all running "
                 "the way you set, gathering on the exposed places. "
                 "Click to turn it on."),
        "color": (0.78, 0.79, 0.80),
        "controls": [
            _c("amount", "Amount", "How many scratches there are.", 0.50),
            _c("width", "Scratch Width",
               "Hairlines against deep scored lines.", 0.35),
            _c("length", "Length",
               "Short scuffs against long drawn scratches.", 0.55),
            _c("direction", "Direction",
               "Which way the scratches run, in degrees.", 0.0,
               minimum=-180.0, maximum=180.0, unit="degrees"),
            _c("focus", "Edge Focus",
               "How much the scratches gather on the model's "
               "exposed edges and raised places, against lying "
               "evenly everywhere.", 0.55),
        ] + _colour_controls("scratch") + [_seed()],
    },
    "weld": {
        "name": "Weld Heat Colour",
        "help": ("Straw, purple and blue heat colour along the "
                 "model's sharp inside seams, and along any seams "
                 "you marked in Blender. You can also paint a "
                 "weld path by hand on Paint. Click to turn it on."),
        "color": (0.35, 0.30, 0.55),
        "controls": [
            _c("amount", "Amount", "How strong the heat colour is.", 0.65),
            _c("spread", "Spread",
               "How far the heat colour reaches from the seam.", 0.45),
            _c("strength", "Colour Strength",
               "Faint straw against full blue and purple heat "
               "colour.", 0.80),
            _c("depth", "Bead Depth",
               "How much the weld bead stands up in the light.", 0.45),
            _c("breakup", "Breakup",
               "How uneven the heat is along the seam.", 0.35),
            _seed(),
        ],
    },
}

# Flat control specs for the wheel's dials: wear_<effect>_<suffix>.
PARAMETERS = {}
for _effect_id, _effect in EFFECTS.items():
    for _control in _effect["controls"]:
        PARAMETERS["wear_%s_%s" % (_effect_id, _control["suffix"])] = dict(_control)


def control_keys(effect_id):
    return ["wear_%s_%s" % (effect_id, c["suffix"])
            for c in EFFECTS[effect_id]["controls"]]


def _lighten(colour, amount=0.38):
    return tuple(min(1.0, c + (0.88 - c) * amount) for c in list(colour)[:3])


def starting_values(effect_id, context, base_colour):
    """Dial values for an effect the user has just turned on.  This is
    the first moment any wear value exists; nothing calls this for an
    effect that is off."""
    effect = EFFECTS[effect_id]
    values = {}
    for control in effect["controls"]:
        values["wear_%s_%s" % (effect_id, control["suffix"])] = float(control["start"])
    colour = effect["color"]
    metal = context and (context["bare_metal"] or context["coated_metal"]
                         or context["paint"])
    if effect_id in ("edges", "scratches") and not metal and base_colour:
        # Wood, stone, leather and the rest rub to a paler version of
        # themselves, not to steel.
        colour = _lighten(base_colour, 0.42 if effect_id == "edges" else 0.55)
    if effect_id == "drips" and not (context and context["rust"]):
        colour = (0.25, 0.23, 0.20)
    for suffix, part in zip(("red", "green", "blue"), colour):
        key = "wear_%s_%s" % (effect_id, suffix)
        if key in values:
            values[key] = float(part)
    return values


def snapshot(enabled, values):
    """The user's wear choices as plain data for presets and the
    .blend: effects and dials only, never a model's baked masks, so
    a saved material is re-measured on whatever model it lands on."""
    out = {}
    for effect_id in enabled:
        if effect_id not in EFFECTS:
            continue
        out[effect_id] = {
            c["suffix"]: float(values["wear_%s_%s" % (effect_id, c["suffix"])])
            for c in EFFECTS[effect_id]["controls"]
            if "wear_%s_%s" % (effect_id, c["suffix"]) in values}
    return out


def restore(data, context):
    """Wear choices from a saved entry, checked against what belongs
    to this surface.  A damaged or foreign entry invents nothing:
    unknown effects and dials are dropped, missing dials of an effect
    the user did turn on start from that effect's authored values."""
    enabled, values = [], {}
    if not isinstance(data, dict):
        return enabled, values
    allowed = effects_for(context) if context else list(EFFECTS)
    for effect_id, dials in data.items():
        if effect_id not in EFFECTS or effect_id not in allowed:
            continue
        if not isinstance(dials, dict):
            continue
        started = starting_values(effect_id, context, None)
        for control in EFFECTS[effect_id]["controls"]:
            key = "wear_%s_%s" % (effect_id, control["suffix"])
            raw = dials.get(control["suffix"], started[key])
            try:
                raw = float(raw)
            except (TypeError, ValueError):
                raw = started[key]
            values[key] = max(control["min"], min(control["max"], raw))
        enabled.append(effect_id)
    return enabled, values


def effect_values(data, effect_id):
    return dict((data or {}).get(effect_id) or {})


# ----------------------------------------------------------------------
# Reading the model's shape
# ----------------------------------------------------------------------

def _smoothstep(edge0, edge1, value):
    import numpy as np
    span = edge1 - edge0
    t = np.clip((value - edge0) / (span if abs(span) > 1e-12 else 1e-12),
                0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


class _Shape:
    """Everything measured from one mesh, in world space."""

    def __init__(self, obj):
        import numpy as np
        from mathutils import Matrix

        mesh = obj.data
        mesh.calc_loop_triangles()
        self.obj = obj
        self.mesh = mesh
        count = len(mesh.vertices)
        local = np.empty(count * 3, np.float32)
        mesh.vertices.foreach_get("co", local)
        self.local = local.reshape(-1, 3).astype(np.float64)
        matrix = np.array(obj.matrix_world, dtype=np.float64)  # columns
        self.world = (self.local @ matrix[:3, :3].T) + matrix[:3, 3]
        normals = np.empty(count * 3, np.float32)
        mesh.vertices.foreach_get("normal", normals)
        normal_matrix = np.array(
            obj.matrix_world.to_3x3().inverted_safe().transposed(),
            dtype=np.float64)
        self.vertex_normals = _normalised(
            normals.reshape(-1, 3).astype(np.float64) @ normal_matrix.T)
        self._normal_matrix = normal_matrix
        self.polygons = [list(p.vertices) for p in mesh.polygons]
        self.poly_normals = _normalised(np.array(
            [tuple(p.normal) for p in mesh.polygons], dtype=np.float64)
            @ normal_matrix.T) if self.polygons else np.zeros((0, 3))
        self.poly_centers = np.array(
            [self.world[verts].mean(axis=0) for verts in self.polygons],
            dtype=np.float64) if self.polygons else np.zeros((0, 3))
        self.triangles = [(list(t.vertices), list(t.loops),
                           int(t.polygon_index))
                          for t in mesh.loop_triangles]
        low = self.world.min(axis=0) if count else np.zeros(3)
        high = self.world.max(axis=0) if count else np.zeros(3)
        self.low, self.high = low, high
        self.diag = max(1e-6, float(np.linalg.norm(high - low)))
        local_low = self.local.min(axis=0) if count else np.zeros(3)
        local_high = self.local.max(axis=0) if count else np.zeros(3)
        self.local_diag = max(1e-6, float(np.linalg.norm(local_high - local_low)))
        self._read_edges()
        self.occlusion = self._read_occlusion()

    def _read_edges(self):
        import numpy as np

        mesh = self.mesh
        by_key = {}
        for index, edge in enumerate(mesh.edges):
            by_key[edge.key] = index
        adjacent = [[] for _ in mesh.edges]
        self.poly_edges = []
        self._edge_dirs = {}
        for poly_index, polygon in enumerate(mesh.polygons):
            edges = []
            verts = list(polygon.vertices)
            for slot, key in enumerate(polygon.edge_keys):
                if key in by_key:
                    edges.append(by_key[key])
                    adjacent[by_key[key]].append(poly_index)
                    a = self.world[verts[slot]]
                    b = self.world[verts[(slot + 1) % len(verts)]]
                    gap = b - a
                    self._edge_dirs[(poly_index, by_key[key])] = gap / max(
                        1e-12, float(np.linalg.norm(gap)))
            self.poly_edges.append(edges)
        self.edge_verts = np.array(
            [tuple(e.vertices) for e in mesh.edges], dtype=np.int64) \
            if len(mesh.edges) else np.zeros((0, 2), np.int64)
        total = len(mesh.edges)
        self.edge_convex = np.zeros(total)
        self.edge_concave = np.zeros(total)
        self.edge_weld = np.zeros(total)
        for index, edge in enumerate(mesh.edges):
            polys = adjacent[index]
            if edge.use_seam:
                # A seam the user marked is a weld line on purpose.
                self.edge_weld[index] = 1.0
            if len(polys) == 1:
                self.edge_convex[index] = 0.85   # an open, exposed edge
                continue
            if len(polys) < 2:
                continue
            best_convex = best_concave = 0.0
            for a in range(len(polys)):
                for b in range(a + 1, len(polys)):
                    p, q = polys[a], polys[b]
                    dot = float(np.clip(self.poly_normals[p]
                                        @ self.poly_normals[q], -1, 1))
                    angle = math.degrees(math.acos(dot))
                    strength = float(_smoothstep(6.0, 50.0, angle))
                    smooth = (mesh.polygons[p].use_smooth
                              and mesh.polygons[q].use_smooth
                              and not edge.use_edge_sharp)
                    if smooth:
                        # A smooth curve is not a row of edges: a wide
                        # cylinder stays clean, a tight bevel (small
                        # radius for its angle) still reads as an edge.
                        gap = float(np.linalg.norm(
                            self.poly_centers[p] - self.poly_centers[q]))
                        radius = gap / max(0.02, math.radians(angle))
                        strength *= 0.25 + 0.75 * float(_smoothstep(
                            self.diag * 0.16, self.diag * 0.02, radius))
                    if edge.use_edge_sharp:
                        strength = max(strength, 0.8)
                    # Which way the neighbour leaves this edge, read
                    # from its own winding at the edge itself.  Face
                    # centres lie here: the centre of an L-shaped end
                    # cap sits above the floor, and every outer edge
                    # of a welded angle read as a crease.  In front of
                    # this face's plane means the corner folds inward.
                    interior_q = np.cross(
                        self.poly_normals[q],
                        self._edge_dirs.get((q, index), np.zeros(3)))
                    inward = float(self.poly_normals[p] @ interior_q)
                    if inward > 1e-10:
                        best_concave = max(best_concave, strength)
                        if angle > 18.0:
                            self.edge_weld[index] = max(
                                self.edge_weld[index],
                                float(_smoothstep(18.0, 70.0, angle)))
                    elif inward < -1e-10:
                        best_convex = max(best_convex, strength)
            self.edge_convex[index] = best_convex
            self.edge_concave[index] = best_concave
        feature = np.maximum(np.maximum(self.edge_convex,
                                        self.edge_concave),
                             self.edge_weld)
        self.feature_edges = [i for i in range(total) if feature[i] > 0.12]
        self.edge_feature = feature
        self._feature_index = np.array(self.feature_edges, dtype=np.int64)
        self._feature_mids = (
            self.world[self.edge_verts[self._feature_index, 0]]
            + self.world[self.edge_verts[self._feature_index, 1]]) / 2.0 \
            if self.feature_edges else np.zeros((0, 3))
        self._neighbour_cache = {}

    def _read_occlusion(self):
        """Per-vertex occlusion by ray casting the model against
        itself: recesses and the insides of corners read high, open
        faces read nothing.  This is our own reading, so it needs no
        render engine and changes no scene setting."""
        import numpy as np
        from mathutils import Vector
        from mathutils.bvhtree import BVHTree

        count = len(self.world)
        if not count or not self.polygons:
            return np.zeros(count)
        tree = BVHTree.FromPolygons(
            [tuple(v) for v in self.world], self.polygons)
        reach = self.diag * 0.38
        lift = self.diag * 0.003 + 1e-6
        spread = ((0.0, 0.0), (0.75, 0.0), (-0.75, 0.0), (0.0, 0.75),
                  (0.0, -0.75), (0.55, 0.55), (-0.55, 0.55),
                  (0.55, -0.55), (-0.55, -0.55))
        if count > 20000:
            spread = spread[:5]
        out = np.zeros(count)
        for index in range(count):
            normal = Vector(self.vertex_normals[index])
            if normal.length < 0.5:
                continue
            helper = Vector((0, 0, 1)) if abs(normal.z) < 0.9 \
                else Vector((1, 0, 0))
            tangent = normal.cross(helper).normalized()
            bitangent = normal.cross(tangent)
            origin = Vector(self.world[index]) + normal * lift
            total = 0.0
            for u, v in spread:
                direction = (normal + tangent * u + bitangent * v)
                direction.normalize()
                _where, _n, _face, distance = tree.ray_cast(
                    origin, direction, reach)
                if distance is not None:
                    total += 1.0 - 0.65 * (distance / reach)
            out[index] = total / len(spread)
        return np.clip(out * 1.7, 0.0, 1.0)

    # -- mask maths shared by the picture and the vertices ------------
    def refs(self):
        d = self.diag
        return {"edge": d * 0.008, "cavity": d * 0.024,
                "weld": d * 0.018, "contact": d * 0.016,
                "drip_across": d * 0.011, "drip_down": d * 0.22}

    def masks_at(self, points, own_edges, occlusion, normal_z,
                 centre, own_verts, cache_key=None):
        """(edge, cavity, weld, drip) at world points on one face, or
        at vertices.  Distances are real distances to real edges."""
        import numpy as np

        refs = self.refs()
        edge = np.zeros(len(points))
        cavity = np.zeros(len(points))
        weld = np.zeros(len(points))
        if own_edges:
            dist = _segment_distances(
                points, self.world[self.edge_verts[own_edges, 0]],
                self.world[self.edge_verts[own_edges, 1]])
            edge = _best(dist, self.edge_convex[own_edges], refs["edge"])
            cavity = _best(dist, self.edge_concave[own_edges],
                           refs["cavity"])
            weld = _best(dist, self.edge_weld[own_edges], refs["weld"])
        # Contact lines: a strong edge of another part lying against
        # this surface (a bolt base, a bracket foot) is a crease here
        # even though the mesh shares no edge there.
        if cache_key is not None and cache_key in self._neighbour_cache:
            contact, drip_edges = self._neighbour_cache[cache_key]
        else:
            contact, drip_edges = self._neighbours(centre, own_edges,
                                                   own_verts)
            if cache_key is not None:
                self._neighbour_cache[cache_key] = (contact, drip_edges)
        if contact:
            dist = _segment_distances(
                points, self.world[self.edge_verts[contact, 0]],
                self.world[self.edge_verts[contact, 1]])
            cavity = np.maximum(cavity, _best(
                dist, self.edge_feature[contact] * 0.9, refs["contact"]))
            weld = np.maximum(weld, _best(
                dist, self.edge_feature[contact] * 0.45, refs["weld"]))
        # Occlusion is read at the vertices, so on a big flat face it
        # is only a hint: squared and held back, it deepens real
        # recesses without washing whole plates brown.
        cavity = np.maximum(cavity, np.asarray(occlusion) ** 2 * 0.60)
        drip = self._drips(points, drip_edges, normal_z, refs)
        return (np.clip(edge, 0, 1), np.clip(cavity, 0, 1),
                np.clip(weld, 0, 1), drip)

    def _neighbours(self, centre, own_edges, own_verts):
        import numpy as np

        if not self.feature_edges:
            return [], list(own_edges)
        index = self._feature_index
        own = set(own_edges)
        verts = set(own_verts)
        gap = np.sqrt(((self._feature_mids - np.asarray(centre)) ** 2)
                      .sum(axis=1))
        near = min(len(gap), 96)
        slots = np.argpartition(gap, near - 1)[:near]
        slots = slots[np.argsort(gap[slots])]
        contact, drip = [], list(own_edges)
        for slot in slots:
            edge = int(index[slot])
            if gap[slot] > self.diag * 0.55 and len(drip) > len(own_edges):
                break
            if edge in own:
                continue
            shared = bool(verts & set(int(v) for v in self.edge_verts[edge]))
            if not shared and gap[slot] < self.diag * 0.40 \
                    and len(contact) < 10:
                contact.append(edge)
            if len(drip) < 18:
                drip.append(edge)
            if len(contact) >= 10 and len(drip) >= 18:
                break
        return contact, drip

    def _drips(self, points, edges, normal_z, refs):
        """How much streak can run here: a vertical face, with a real
        edge or crease above it and close to its own line of fall."""
        import numpy as np

        vertical = float(_smoothstep(0.75, 0.25, abs(normal_z))) \
            if np.isscalar(normal_z) else _smoothstep(
                0.75, 0.25, np.abs(np.asarray(normal_z)))
        edges = [e for e in edges if self.edge_feature[e] > 0.12]
        if not edges or (np.isscalar(vertical) and vertical <= 0.01):
            return np.zeros(len(points))
        starts = self.world[self.edge_verts[edges, 0]]
        ends = self.world[self.edge_verts[edges, 1]]
        across, along = _segment_distances(
            points[:, :2], starts[:, :2], ends[:, :2], want_along=True)
        edge_z = starts[None, :, 2] + along * (
            ends[None, :, 2] - starts[None, :, 2])
        below = edge_z - points[:, 2:3]
        live = below > self.diag * 0.004
        value = (self.edge_feature[edges][None, :]
                 * np.exp(-across / refs["drip_across"])
                 * np.exp(-np.maximum(below, 0.0) / refs["drip_down"])
                 * live)
        return np.clip(value.max(axis=1) * vertical, 0.0, 1.0)


def _normalised(rows):
    import numpy as np
    rows = np.asarray(rows, dtype=np.float64)
    if not len(rows):
        return rows.reshape(0, 3)
    length = np.linalg.norm(rows, axis=1, keepdims=True)
    return rows / np.where(length > 1e-12, length, 1.0)


def _segment_distances(points, starts, ends, want_along=False):
    """Distance from every point to every segment (2D or 3D)."""
    import numpy as np
    points = np.asarray(points, dtype=np.float64)
    starts = np.asarray(starts, dtype=np.float64)
    ends = np.asarray(ends, dtype=np.float64)
    direction = ends - starts
    length2 = np.maximum((direction ** 2).sum(axis=1), 1e-18)
    along = np.clip(((points[:, None, :] - starts[None]) * direction[None]
                     ).sum(axis=2) / length2[None], 0.0, 1.0)
    closest = starts[None] + along[:, :, None] * direction[None]
    gap = points[:, None, :] - closest
    dist = np.sqrt((gap * gap).sum(axis=2))
    return (dist, along) if want_along else dist


def _best(distances, strengths, ref):
    import numpy as np
    if not len(strengths):
        return np.zeros(len(distances))
    return (np.asarray(strengths)[None, :]
            * np.exp(-distances / max(1e-9, ref))).max(axis=1)


def _signature(obj, quality):
    import numpy as np
    mesh = obj.data
    coords = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", coords)
    loops = np.empty(len(mesh.loops), np.int32)
    if len(mesh.loops):
        mesh.loops.foreach_get("vertex_index", loops)
    digest = hashlib.sha1()
    digest.update(coords.tobytes())
    digest.update(loops.tobytes())
    digest.update(("%d/%d/%d/" % (len(mesh.vertices), len(mesh.polygons),
                                  len(mesh.edges))).encode())
    digest.update(np.array(obj.matrix_world, dtype=np.float64)
                  .round(6).tobytes())
    digest.update(quality.encode())
    # Seams and sharp marks are part of the reading too.
    digest.update(bytes(1 if e.use_seam else 0 for e in mesh.edges))
    digest.update(bytes(1 if e.use_edge_sharp else 0 for e in mesh.edges))
    return digest.hexdigest()


# ----------------------------------------------------------------------
# Baking the reading onto the model, non-destructively
# ----------------------------------------------------------------------

def _bake_pictures(shape, resolution):
    """One chart per triangle on our own UV layer.  Returns the shape
    picture (edges, creases, weld seams), the flow picture (drips,
    occlusion, height up the model), and the UVs to write."""
    import numpy as np

    triangles = shape.triangles
    grid = max(1, math.ceil(math.sqrt(len(triangles))))
    cell = max(6, resolution // grid)
    resolution = cell * grid
    margin = max(1.5, cell * 0.07)
    shape_img = np.zeros((resolution, resolution, 4), np.float32)
    flow_img = np.zeros((resolution, resolution, 4), np.float32)
    shape_img[:, :, 3] = 1.0
    flow_img[:, :, 3] = 1.0
    uvs = {}
    # Pixel centres of one cell, as weights over the triangle.  The
    # whole cell is filled with the nearest point of the triangle, so
    # filtering at a chart edge never pulls in a neighbour's masks.
    axis = (np.arange(cell) + 0.5 - margin) / max(1.0, cell - 2 * margin)
    u, v = np.meshgrid(axis, axis)
    weights = np.stack([1.0 - u - v, u, v], axis=2).reshape(-1, 3)
    # The chart plus a dilation rim; the far half of the cell is
    # never sampled, so it is never measured either.
    live = (weights > -0.22).all(axis=1)
    weights = np.clip(weights, 0.0, None)
    weights /= weights.sum(axis=1, keepdims=True)
    weights = weights[live]
    height_span = max(1e-9, float(shape.high[2] - shape.low[2]))
    for number, (verts, loops, poly) in enumerate(triangles):
        column, row = number % grid, number // grid
        corners = ((margin, margin), (cell - margin, margin),
                   (margin, cell - margin))
        for loop, (x, y) in zip(loops, corners):
            uvs[loop] = ((column * cell + x) / resolution,
                         (row * cell + y) / resolution)
        points = weights @ shape.world[verts]
        occlusion = weights @ shape.occlusion[verts]
        edge, cavity, weld, drip = shape.masks_at(
            points, shape.poly_edges[poly], occlusion,
            float(shape.poly_normals[poly][2]),
            shape.poly_centers[poly], shape.polygons[poly],
            cache_key=poly)
        y0, x0 = row * cell, column * cell
        block = (slice(y0, y0 + cell), slice(x0, x0 + cell))
        for img, channel, values in (
                (shape_img, 0, edge), (shape_img, 1, cavity),
                (shape_img, 2, weld), (flow_img, 0, drip),
                (flow_img, 1, occlusion),
                (flow_img, 2, (points[:, 2] - shape.low[2]) / height_span)):
            flat = img[block[0], block[1], channel].reshape(-1)
            flat[live] = values
            img[block[0], block[1], channel] = flat.reshape(cell, cell)
    return shape_img, flow_img, uvs


def _write_uv_layer(mesh, uvs):
    layer = mesh.uv_layers.get(UV_LAYER)
    active = mesh.uv_layers.active
    active_name = active.name if active else None
    if layer is None:
        layer = mesh.uv_layers.new(name=UV_LAYER)
    if layer is None:
        return False
    data = layer.data
    for loop, uv in uvs.items():
        if loop < len(data):
            data[loop].uv = uv
    # The user's own UV map stays the active one, always.
    if active_name and mesh.uv_layers.get(active_name):
        mesh.uv_layers.active = mesh.uv_layers[active_name]
    return True


def _write_picture(existing, array, plain, model_name):
    import numpy as np
    size = int(array.shape[0])
    img = existing
    if img is None or tuple(img.size) != (size, size):
        old = img
        img = bpy.data.images.new(
            "TEXTERIAL Wear %s (%s)" % (plain, model_name),
            size, size, alpha=True, float_buffer=False)
        if old is not None and old.users == 0:
            bpy.data.images.remove(old)
    img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(
        np.ascontiguousarray(np.clip(array, 0, 1), dtype=np.float32).ravel())
    img.update()
    return img


def _write_attributes(shape):
    """Dense models: the vertices carry the same reading."""
    import numpy as np

    mesh = shape.mesh
    count = len(shape.world)
    edge = np.zeros(count)
    cavity = np.zeros(count)
    weld = np.zeros(count)
    drip = np.zeros(count)
    incident = [[] for _ in range(count)]
    for index, (a, b) in enumerate(shape.edge_verts):
        incident[int(a)].append(index)
        incident[int(b)].append(index)
    # Vertices in neighbourhood chunks, so contact and drip edges are
    # found once per chunk instead of once per vertex.
    order = np.lexsort((shape.world[:, 2], shape.world[:, 1],
                        shape.world[:, 0]))
    for start in range(0, count, 256):
        chunk = order[start:start + 256]
        own = sorted({e for v in chunk for e in incident[int(v)]})
        got = shape.masks_at(
            shape.world[chunk], own, shape.occlusion[chunk],
            shape.vertex_normals[chunk, 2],
            shape.world[chunk].mean(axis=0), [int(v) for v in chunk])
        edge[chunk], cavity[chunk], weld[chunk], drip[chunk] = got
    height = (shape.world[:, 2] - shape.low[2]) / max(
        1e-9, float(shape.high[2] - shape.low[2]))
    active = mesh.color_attributes.active_color
    active_name = active.name if active else None
    for name, channels in ((SHAPE_ATTRIBUTE, (edge, cavity, weld)),
                           (FLOW_ATTRIBUTE, (drip, shape.occlusion, height))):
        layer = mesh.color_attributes.get(name)
        if layer is None or layer.domain != "POINT":
            if layer is not None:
                mesh.color_attributes.remove(layer)
            layer = mesh.color_attributes.new(
                name=name, type="FLOAT_COLOR", domain="POINT")
        rgba = np.ones((count, 4), np.float32)
        for slot, channel in enumerate(channels):
            rgba[:, slot] = np.clip(channel, 0, 1)
        layer.data.foreach_set("color", np.ascontiguousarray(rgba).ravel())
    if active_name and mesh.color_attributes.get(active_name):
        mesh.color_attributes.active_color = \
            mesh.color_attributes[active_name]
    mesh.update()


def remove_wear_data(obj, mat, keep_shape=False):
    """Every trace of wear off this model and material: nodes,
    pictures, our UV layer and attributes.  The user's geometry, UV
    maps and attributes were never touched and stay.  ``keep_shape``
    is for a layer stack whose edge or crease mask is still reading
    the shared shape measurement: the wear pass goes, the reading
    it and the layers share stays."""
    tree = mat.node_tree if mat else None
    if tree is not None:
        for node in list(tree.nodes):
            if node.name.startswith(NODE_PREFIX):
                image = getattr(node, "image", None)
                tree.nodes.remove(node)
                if image is not None and image.users == 0:
                    bpy.data.images.remove(image)
    if keep_shape:
        for key in ("material_wheel_wear", "material_wheel_wear_structure",
                    "material_wheel_wear_nodes"):
            if mat is not None and key in mat:
                del mat[key]
        return
    mesh = obj.data
    layer = mesh.uv_layers.get(UV_LAYER)
    if layer is not None:
        mesh.uv_layers.remove(layer)
    for name in (SHAPE_ATTRIBUTE, FLOW_ATTRIBUTE):
        layer = mesh.color_attributes.get(name)
        if layer is not None:
            mesh.color_attributes.remove(layer)
    for key in ("material_wheel_wear_signature",
                "material_wheel_wear_method",
                "material_wheel_wear_seconds",
                "material_wheel_wear",
                "material_wheel_wear_structure",
                "material_wheel_wear_nodes",
                "material_wheel_shape_picture",
                "material_wheel_flow_picture"):
        if mat is not None and key in mat:
            del mat[key]


def _prepare_masks(obj, mat, quality, kept_pictures):
    """The model's shape reading, from cache when the mesh, its place
    in the world and the quality are all unchanged -- so dragging a
    dial never re-measures the model."""
    signature = _signature(obj, quality)
    mesh = obj.data
    # The layers pass and the wear pass share one measurement, so the
    # pictures are also found by the names recorded on the material,
    # whichever pass measured the model first.
    kept_pictures = dict(kept_pictures or {})
    for key, prop in (("shape", "material_wheel_shape_picture"),
                      ("flow", "material_wheel_flow_picture")):
        if not kept_pictures.get(key) and mat.get(prop):
            kept_pictures[key] = bpy.data.images.get(mat[prop])
    method = mat.get("material_wheel_wear_method")
    if mat.get("material_wheel_wear_signature") == signature:
        if method == "picture" and mesh.uv_layers.get(UV_LAYER) \
                and kept_pictures.get("shape") and kept_pictures.get("flow"):
            return method, kept_pictures, _Shape_Light(obj)
        if method == "vertices" \
                and mesh.color_attributes.get(SHAPE_ATTRIBUTE):
            return method, {}, _Shape_Light(obj)
    started = time.monotonic()
    shape = _Shape(obj)
    if len(shape.triangles) > ATLAS_TRIANGLE_LIMIT:
        method = "vertices"
        _write_attributes(shape)
        layer = mesh.uv_layers.get(UV_LAYER)
        if layer is not None:
            mesh.uv_layers.remove(layer)
        pictures = {}
        for image in kept_pictures.values():
            if image is not None and image.users == 0:
                bpy.data.images.remove(image)
    else:
        method = "picture"
        shape_img, flow_img, uvs = _bake_pictures(
            shape, MASK_RESOLUTIONS[quality])
        if not _write_uv_layer(mesh, uvs):
            # Blender caps UV layers; a model already full of them
            # falls back to vertices rather than losing the wear.
            method = "vertices"
            _write_attributes(shape)
            pictures = {}
        else:
            pictures = {
                "shape": _write_picture(kept_pictures.get("shape"),
                                        shape_img, "shape", obj.name),
                "flow": _write_picture(kept_pictures.get("flow"),
                                       flow_img, "flow", obj.name),
            }
            for name in (SHAPE_ATTRIBUTE, FLOW_ATTRIBUTE):
                layer = mesh.color_attributes.get(name)
                if layer is not None:
                    mesh.color_attributes.remove(layer)
    mat["material_wheel_wear_signature"] = signature
    mat["material_wheel_wear_method"] = method
    for key, prop in (("shape", "material_wheel_shape_picture"),
                      ("flow", "material_wheel_flow_picture")):
        if pictures.get(key) is not None:
            mat[prop] = pictures[key].name
        elif prop in mat:
            del mat[prop]
    mat["material_wheel_wear_seconds"] = round(time.monotonic() - started, 3)
    return method, pictures, shape


class _Shape_Light:
    """Just the sizes the shader needs, when the masks were cached."""

    def __init__(self, obj):
        import numpy as np
        mesh = obj.data
        coords = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", coords)
        local = coords.reshape(-1, 3).astype(np.float64)
        matrix = np.array(obj.matrix_world, dtype=np.float64)
        world = (local @ matrix[:3, :3].T) + matrix[:3, 3]
        self.diag = max(1e-6, float(np.linalg.norm(
            world.max(axis=0) - world.min(axis=0)))) if len(world) else 1.0
        self.local_diag = max(1e-6, float(np.linalg.norm(
            local.max(axis=0) - local.min(axis=0)))) if len(local) else 1.0


# ----------------------------------------------------------------------
# The shader: shape masks plus breakup, layered with real behaviour
# ----------------------------------------------------------------------

def _linear(part):
    part = max(0.0, min(1.0, float(part)))
    return part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4


class _Nodes:
    """Small node builder.  Every node it makes carries the wear
    prefix, so the whole pass can be removed cleanly, and the label
    of the effect it belongs to."""

    def __init__(self, tree, reuse=None, prefix=NODE_PREFIX):
        self.tree = tree
        self.prefix = prefix
        self.count = 0
        self.tag = "Shape"
        self.names = []
        # Dragging a dial replays the same building steps over the
        # nodes already there, updating their numbers in place:
        # making hundreds of nodes again on every drag was the one
        # slow thing in the whole pass.
        self.reuse = list(reuse or [])
        self.reusing = bool(reuse)

    def new(self, node_type, name=None):
        self.count += 1
        if self.reuse:
            node = self.tree.nodes.get(self.reuse.pop(0))
            if node is not None and node.bl_idname == node_type:
                self.names.append(node.name)
                return node
            self.reuse = []
        node = self.tree.nodes.new(node_type)
        node.name = name or "%s %03d" % (self.prefix, self.count)
        node.label = "%s: %s" % (self.prefix, self.tag)
        node.location = (180 + (self.count % 9) * 190,
                         -700 - (self.count // 9) * 170)
        node.hide = True
        self.names.append(node.name)
        return node

    def link(self, source, target):
        if self.reusing and target.is_linked:
            return target
        for link in target.links:
            if link.from_socket == source:
                return target
        for link in list(target.links):
            self.tree.links.remove(link)
        self.tree.links.new(source, target)
        return target

    def _feed(self, socket, value):
        if isinstance(value, (int, float)):
            socket.default_value = float(value)
        elif isinstance(value, (tuple, list)):
            socket.default_value = tuple(value)
        else:
            self.link(value, socket)

    def math(self, operation, a, b=None, clamp=False):
        node = self.new("ShaderNodeMath")
        if node.operation != operation:
            node.operation = operation
        if node.use_clamp != clamp:
            node.use_clamp = clamp
        self._feed(node.inputs[0], a)
        if b is not None:
            self._feed(node.inputs[1], b)
        return node.outputs[0]

    def add(self, a, b):
        return self.math("ADD", a, b)

    def sub(self, a, b):
        return self.math("SUBTRACT", a, b)

    def mul(self, *parts):
        out = parts[0]
        for part in parts[1:]:
            out = self.math("MULTIPLY", out, part)
        return out

    def clamp(self, a, low=0.0, high=1.0):
        node = self.new("ShaderNodeClamp")
        self._feed(node.inputs[0], a)
        node.inputs[1].default_value = low
        node.inputs[2].default_value = high
        return node.outputs[0]

    def smooth(self, a, edge0, edge1):
        """Smooth 0 to 1 as ``a`` crosses the two edges, either way."""
        node = self.new("ShaderNodeMapRange")
        if node.interpolation_type != "SMOOTHSTEP":
            node.interpolation_type = "SMOOTHSTEP"
        if not node.clamp:
            node.clamp = True
        self._feed(node.inputs[0], a)
        node.inputs[1].default_value = float(edge0)
        node.inputs[2].default_value = float(edge1)
        node.inputs[3].default_value = 0.0
        node.inputs[4].default_value = 1.0
        return node.outputs[0]

    def mix_float(self, factor, a, b):
        node = self.new("ShaderNodeMix")
        if node.data_type != "FLOAT":
            node.data_type = "FLOAT"
        self._feed(node.inputs[0], factor)
        self._feed(node.inputs[2], a)
        self._feed(node.inputs[3], b)
        return node.outputs[0]

    def mix_colour(self, factor, a, b):
        node = self.new("ShaderNodeMixRGB")
        if node.blend_type != "MIX":
            node.blend_type = "MIX"
        self._feed(node.inputs[0], factor)
        self._feed(node.inputs[1], a)
        self._feed(node.inputs[2], b)
        return node.outputs[0]

    def colour(self, rgb):
        return tuple(_linear(c) for c in rgb) + (1.0,)

    def separate(self, vector):
        node = self.new("ShaderNodeSeparateXYZ")
        self.link(vector, node.inputs[0])
        return node.outputs[0], node.outputs[1], node.outputs[2]

    def separate_colour(self, colour):
        node = self.new("ShaderNodeSeparateColor")
        self.link(colour, node.inputs[0])
        return node.outputs[0], node.outputs[1], node.outputs[2]

    def combine(self, x, y, z):
        node = self.new("ShaderNodeCombineXYZ")
        for socket, value in zip(node.inputs, (x, y, z)):
            self._feed(socket, value)
        return node.outputs[0]

    def offset(self, vector, amount):
        node = self.new("ShaderNodeVectorMath")
        if node.operation != "ADD":
            node.operation = "ADD"
        self.link(vector, node.inputs[0])
        node.inputs[1].default_value = tuple(amount)
        return node.outputs[0]

    def noise(self, vector, scale=1.0, detail=3.0, roughness=0.65):
        node = self.new("ShaderNodeTexNoise")
        self.link(vector, node.inputs[0])
        node.inputs[2].default_value = float(scale)
        node.inputs[3].default_value = float(detail)
        node.inputs[4].default_value = float(roughness)
        return node.outputs[0]


NodeBuilder = _Nodes


def _mask_sockets(nodes, method, pictures, prefix=NODE_PREFIX):
    if method == "picture":
        uv = nodes.new("ShaderNodeUVMap", prefix + " Shape UV")
        uv.uv_map = UV_LAYER
        sockets = []
        for key, plain in (("shape", "Shape"), ("flow", "Flow")):
            node = nodes.new("ShaderNodeTexImage",
                             "%s %s" % (prefix, plain))
            node.hide = False
            node.image = pictures[key]
            node.interpolation = "Linear"
            node.extension = "EXTEND"
            nodes.link(uv.outputs[0], node.inputs[0])
            sockets.append(node.outputs[0])
    else:
        sockets = []
        for name, plain in ((SHAPE_ATTRIBUTE, "Shape"),
                            (FLOW_ATTRIBUTE, "Flow")):
            node = nodes.new("ShaderNodeAttribute",
                             "%s %s" % (prefix, plain))
            node.hide = False
            node.attribute_type = "GEOMETRY"
            node.attribute_name = name
            sockets.append(node.outputs[0])
    edge, cavity, weld = nodes.separate_colour(sockets[0])
    drip, occlusion, height = nodes.separate_colour(sockets[1])
    return {"edge": edge, "cavity": cavity, "weld": weld,
            "drip": drip, "occlusion": occlusion, "height": height}


def shape_sockets(obj, mat, quality, nodes, prefix):
    """The shared shape reading as sockets, for the layer stack's
    edge and crease masks.  Same measurement, same cache, and the
    same Material Preview and Cycles behaviour as wear itself.
    Returns (masks, pictures to pack, shape sizes)."""
    method, pictures, shape = _prepare_masks(obj, mat, quality, {})
    return (_mask_sockets(nodes, method, pictures, prefix=prefix),
            list(pictures.values()), shape)


def local_diagonal(obj):
    return _Shape_Light(obj)


def scratch_mask(nodes, coords, shape, values):
    """The wear scratch lines, shared with layer masks."""
    return _scratch_mask(nodes, coords, shape, values)


def apply_wear(obj, mat, data, context, quality, sockets, clear_layer,
               transmission, weld_paint=None):
    """Layer the user's wear effects over whatever came before.

    ``sockets`` carries colour, roughness, metalness and height from
    the material source (later, from a layer stack); the same keys
    come back, plus clear layer and transmission where they apply,
    the pictures to pack, and the method used.  ``data`` is the plain
    snapshot from :func:`snapshot`; an effect not in it is not built.
    """
    tree = mat.node_tree
    kept = {}
    existing = [node for node in tree.nodes
                if node.name.startswith(NODE_PREFIX)]
    for node in existing:
        image = getattr(node, "image", None)
        if image is not None and node.name.endswith(("Shape", "Flow")):
            kept[node.name.rsplit(" ", 1)[1].lower()] = image
    method, pictures, shape = _prepare_masks(obj, mat, quality, kept)
    # A layer stack hands over clear layer and transmission as
    # sockets (they change across the surface); a single material
    # hands over plain numbers.  Both are honest inputs here.
    clear_on = not isinstance(clear_layer, (int, float)) or clear_layer > 0.0
    trans_on = (not isinstance(transmission, (int, float))
                or transmission > 0.0)
    structure = json.dumps([
        sorted(data), method, clear_on, trans_on,
        weld_paint is not None,
        bool(context and (context["bare_metal"] or context["coated_metal"]
                          or context["paint"])),
        float(effect_values(data, "oil").get("fingerprints", 0.0)) > 0.001,
    ])
    reuse = []
    if mat.get("material_wheel_wear_structure") == structure and existing:
        try:
            reuse = json.loads(mat.get("material_wheel_wear_nodes", "[]"))
        except ValueError:
            reuse = []
        if not reuse or any(tree.nodes.get(name) is None for name in reuse):
            reuse = []
    if not reuse:
        for node in existing:
            tree.nodes.remove(node)
    n = _Nodes(tree, reuse=reuse)
    masks = _mask_sockets(n, method, pictures)
    if weld_paint is not None:
        # A weld path the user painted by hand joins the seams the
        # shape itself found, in the same weld channel.
        masks["weld"] = n.math("MAXIMUM", masks["weld"],
                               n.clamp(weld_paint))
    coords = n.new("ShaderNodeTexCoord", NODE_PREFIX + " Coordinates")
    geometry = n.new("ShaderNodeNewGeometry", NODE_PREFIX + " Geometry")
    object_co = coords.outputs["Object"]
    _nx, _ny, true_z = n.separate(geometry.outputs["True Normal"])
    colour = sockets["colour"]
    rough = sockets["roughness"]
    metal = sockets["metalness"]
    height = sockets["height"]
    stripped = None        # where coating and glass are covered/bare

    def strip(mask):
        nonlocal stripped
        stripped = mask if stripped is None else n.math(
            "MAXIMUM", stripped, mask)

    def breakup(seed, cycles, detail=2.6):
        moved = n.offset(object_co, (seed * 1.73, seed * 2.41,
                                     seed * 3.17))
        return n.noise(moved, scale=cycles / shape.local_diag,
                       detail=detail)

    def patchy(mask, noise, amount):
        """Break a shape mask up without ever moving it off the shape."""
        detail = n.smooth(noise, 0.22, 0.78)
        keep = 1.0 - amount * 0.78
        return n.mul(mask, n.add(keep, n.mul(detail, amount * 0.78)))

    def spread(mask, dial, narrow=1.7, broad=0.32):
        return n.math("POWER", n.clamp(mask),
                      narrow + (broad - narrow) * dial)

    def dials(effect_id):
        return effect_values(data, effect_id)

    def rgb(v):
        return (v.get("red", 0.5), v.get("green", 0.5), v.get("blue", 0.5))

    def layer(mask, paint, roughness=None, metalness=None, lift=0.0,
              paint_amount=1.0):
        nonlocal colour, rough, metal, height
        mask = n.clamp(mask)
        factor = mask if paint_amount == 1.0 else n.clamp(
            n.mul(mask, paint_amount))
        colour = n.mix_colour(
            factor, colour,
            paint if not isinstance(paint, tuple) else n.colour(paint))
        if roughness is not None:
            rough = n.mix_float(mask, rough, roughness)
        if metalness is not None:
            metal = n.mix_float(mask, metal, metalness)
        if lift:
            height = n.add(height, n.mul(mask, lift))
        return mask

    # Weld heat first: it is in the metal, under everything since.
    if "weld" in data:
        n.tag = EFFECTS["weld"]["name"]
        v = dials("weld")
        shaped = spread(masks["weld"], v["spread"], 1.9, 0.35)
        mask = patchy(shaped, breakup(v["seed"], 9.0), v["breakup"])
        ramp = n.new("ShaderNodeValToRGB")
        # Bands follow the spread the user set, not the raw reading.
        n.link(n.clamp(shaped), ramp.inputs[0])
        stops = ((0.0, (0.25, 0.32, 0.72)), (0.30, (0.48, 0.24, 0.66)),
                 (0.52, (0.76, 0.42, 0.16)), (0.74, (0.86, 0.68, 0.32)),
                 (0.90, (0.50, 0.40, 0.32)), (1.0, (0.36, 0.35, 0.36)))
        elements = ramp.color_ramp.elements
        while len(elements) < len(stops):
            elements.new(0.5)
        for element, (place, paint) in zip(elements, stops):
            element.position = place
            element.color = n.colour(paint)
        bead = n.mul(n.clamp(masks["weld"]),
                     breakup(v["seed"] + 31, 55.0, detail=2.0))
        got = layer(n.mul(mask, v["amount"] * (0.35 + 0.65 * v["strength"])),
                    ramp.outputs[0], roughness=0.42, metalness=0.65)
        height = n.add(height, n.mul(bead, 0.22 * v["depth"] * v["amount"]))
        strip(got)

    if "rust" in data:
        n.tag = EFFECTS["rust"]["name"]
        v = dials("rust")
        home = n.math("MAXIMUM", masks["cavity"],
                      n.mul(masks["edge"], 0.18))
        mask = spread(home, v["spread"], 1.8, 0.30)
        blotch = n.smooth(breakup(v["seed"], 7.0), 0.38, 0.76)
        fine = n.smooth(breakup(v["seed"] + 57, 38.0), 0.25, 0.80)
        mask = n.mul(mask, n.add(1.0 - v["breakup"] * 0.85,
                                 n.mul(n.mul(blotch, 0.75),
                                       v["breakup"] * 0.85)),
                     n.add(0.55, n.mul(fine, 0.45)))
        got = layer(n.mul(mask, min(1.0, v["amount"] * 1.25)), rgb(v),
                    roughness=0.94, metalness=0.0,
                    lift=0.20 * v["depth"])
        strip(got)

    if "creases" in data:
        n.tag = EFFECTS["creases"]["name"]
        v = dials("creases")
        mask = spread(masks["cavity"], v["spread"], 1.7, 0.30)
        mask = patchy(mask, breakup(v["seed"], 11.0), v["breakup"])
        got = layer(n.mul(mask, min(1.0, v["amount"] * 1.15)), rgb(v),
                    roughness=0.96, metalness=0.0,
                    lift=0.10 * v["depth"])
        strip(got)

    if "drips" in data:
        n.tag = EFFECTS["drips"]["name"]
        v = dials("drips")
        x, y, z = n.separate(geometry.outputs["Position"])
        lean = math.tan(math.radians(v["lean"]))
        freq = (42.0 - 24.0 * v["width"]) / shape.diag
        streak_co = n.combine(
            n.mul(n.add(x, n.mul(z, lean)), freq),
            n.mul(n.add(y, n.mul(z, lean * 0.35)), freq),
            n.add(n.mul(z, freq * 0.055), v["seed"] * 2.9))
        edge = 0.84 - 0.24 * v["amount"]
        streak = n.smooth(n.noise(streak_co, scale=1.0, detail=1.6),
                          edge, edge + 0.14)
        run = n.math("POWER", n.clamp(masks["drip"]),
                     1.9 - 1.5 * v["length"])
        vertical = n.smooth(n.math("ABSOLUTE", true_z), 0.78, 0.28)
        mask = n.mul(run, n.add(0.05, n.mul(streak, 0.95)), vertical)
        mask = patchy(mask, breakup(v["seed"] + 13, 5.0), v["breakup"] * 0.7)
        got = layer(n.mul(mask, min(1.0, v["amount"] * 1.2)), rgb(v),
                    roughness=0.88, metalness=0.0)
        strip(n.mul(got, 0.7))

    if "dust" in data:
        n.tag = EFFECTS["dust"]["name"]
        v = dials("dust")
        threshold = 0.88 - 0.92 * v["spread"]
        up = n.smooth(true_z, threshold, min(1.0, threshold + 0.35))
        settled = n.mul(up, n.add(0.72, n.mul(masks["cavity"], 0.28)),
                        n.sub(1.0, n.mul(masks["edge"], 0.35)))
        mask = patchy(settled, breakup(v["seed"], 8.0), v["breakup"])
        fine = n.add(0.82, n.mul(breakup(v["seed"] + 71, 60.0, detail=2.0),
                                 0.18))
        got = layer(n.mul(mask, fine, v["amount"]), rgb(v),
                    roughness=0.97, metalness=0.0, lift=0.03)
        strip(got)

    if "edges" in data:
        n.tag = EFFECTS["edges"]["name"]
        v = dials("edges")
        mask = spread(masks["edge"], v["spread"], 2.2, 0.42)
        mask = patchy(mask, breakup(v["seed"], 16.0), v["breakup"])
        bare_metal = context and (context["bare_metal"]
                                  or context["coated_metal"]
                                  or context["paint"])
        got = layer(n.mul(mask, min(1.0, v["amount"] * 1.2)), rgb(v),
                    roughness=max(0.06, 0.62 - 0.52 * v["shine"]),
                    metalness=1.0 if bare_metal else None, lift=-0.04)
        strip(got)

    if "scratches" in data:
        n.tag = EFFECTS["scratches"]["name"]
        v = dials("scratches")
        mask = _scratch_mask(n, coords, shape, v)
        raised = n.math("POWER", n.clamp(masks["edge"]), 0.35)
        focus = v["focus"]
        mask = n.mul(mask, n.add(1.0 - focus * 0.78,
                                 n.mul(raised, focus * 0.78)))
        bare_metal = context and (context["bare_metal"]
                                  or context["coated_metal"]
                                  or context["paint"])
        got = layer(n.mul(mask, min(1.0, 0.45 + v["amount"] * 0.75)), rgb(v),
                    roughness=0.28 if bare_metal else 0.55,
                    metalness=1.0 if bare_metal else None, lift=-0.08)
        strip(got)

    if "oil" in data:
        n.tag = EFFECTS["oil"]["name"]
        v = dials("oil")
        patches = n.smooth(
            breakup(v["seed"], 8.0 - 5.0 * v["patch"]),
            0.84 - 0.30 * v["amount"], 0.96 - 0.26 * v["amount"])
        prints = _fingerprint_mask(n, object_co, shape, v)
        mask = n.math("MAXIMUM", n.mul(patches, 0.85), prints)
        mask = n.mul(mask, n.sub(1.0, n.mul(masks["cavity"], 0.45)))
        # Oil mostly changes the light, not the colour.
        layer(n.clamp(mask), rgb(v),
              roughness=max(0.05, 0.48 - 0.42 * v["shine"]),
              paint_amount=0.26)

    out = {"colour": colour, "roughness": n.clamp(rough),
           "metalness": n.clamp(metal), "height": height,
           "pictures": list(pictures.values()), "method": method}
    if stripped is not None and clear_on:
        # Rubbed, rusted and dusted places have no clear coat left.
        out["clear_layer"] = n.mul(clear_layer,
                                   n.sub(1.0, n.clamp(stripped)))
    if stripped is not None and trans_on:
        out["transmission"] = n.mul(transmission,
                                    n.sub(1.0, n.clamp(stripped)))
    if "clear_layer" not in out and not isinstance(clear_layer, (int, float)):
        out["clear_layer"] = clear_layer
    if ("transmission" not in out
            and not isinstance(transmission, (int, float))):
        out["transmission"] = transmission
    mat["material_wheel_wear"] = json.dumps(data, sort_keys=True)
    mat["material_wheel_wear_structure"] = structure
    mat["material_wheel_wear_nodes"] = json.dumps(n.names)
    return out


def _scratch_mask(n, coords, shape, v):
    """Scratch lines in the model's own space, read from the three
    directions and blended by which way the face points, so the
    lines run the chosen way on tops and walls alike."""
    x, y, z = n.separate(coords.outputs["Object"])
    nx, ny, nz = n.separate(coords.outputs["Normal"])
    angle = math.radians(v["direction"])
    cos, sin = math.cos(angle), math.sin(angle)
    spacing = shape.local_diag * 0.020
    width = 0.035 + 0.16 * v["width"]
    threshold = 0.88 - 0.42 * v["amount"]
    parts = []
    weights = []
    for a, b, normal, turn in ((x, y, nz, 0.0), (x, z, ny, 17.0),
                               (y, z, nx, 41.0)):
        along = n.add(n.mul(a, cos), n.mul(b, sin))
        across = n.sub(n.mul(b, cos), n.mul(a, sin))
        line = n.math("DIVIDE", across, spacing)
        offset = n.math("ABSOLUTE",
                        n.sub(n.math("FRACT", line), 0.5))
        body = n.sub(1.0, n.smooth(n.mul(offset, 2.0), width, width * 2.4))
        segment_co = n.combine(
            n.mul(n.math("FLOOR", line), 0.731),
            n.math("DIVIDE", along,
                   shape.local_diag * (0.07 + 0.38 * v["length"])),
            v["seed"] * 1.7 + turn)
        segment = n.smooth(n.noise(segment_co, scale=1.0, detail=2.0),
                           threshold, threshold + 0.07)
        parts.append(n.mul(body, segment))
        weights.append(n.math("POWER", n.math("ABSOLUTE", normal), 4.0))
    total = n.add(n.add(weights[0], weights[1]), n.add(weights[2], 1e-5))
    blended = n.add(n.add(n.mul(parts[0], weights[0]),
                          n.mul(parts[1], weights[1])),
                    n.mul(parts[2], weights[2]))
    return n.math("DIVIDE", blended, total)


def _fingerprint_mask(n, object_co, shape, v):
    """Fingerprint pads: small cells, some of them chosen, with fine
    ridges inside.  It lives in the sheen, the way fingerprints do."""
    if v["fingerprints"] <= 0.001:
        return 0.0
    node = n.new("ShaderNodeTexVoronoi")
    moved = n.offset(object_co, (v["seed"] * 0.91, v["seed"] * 1.37,
                                 v["seed"] * 2.11))
    n.link(moved, node.inputs[0])
    node.inputs[2].default_value = 30.0 / shape.local_diag
    node.inputs[8].default_value = 0.85
    distance = node.outputs[0]
    pad = n.sub(1.0, n.smooth(distance, 0.05, 0.17))
    ridges = n.add(0.84, n.mul(n.math("SINE", n.mul(distance, 130.0)), 0.16))
    red, _g, _b = n.separate_colour(node.outputs[1])
    chosen = n.smooth(red, 1.0 - v["fingerprints"] * 0.85,
                      1.05 - v["fingerprints"] * 0.85)
    return n.mul(pad, ridges, chosen)
