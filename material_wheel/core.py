"""Host-neutral material core for the Blender material wheel.

One shared library of authored material recipes and the controls that
belong to each one. No host program is imported here, so the same core
can later feed other tools without forcing one program's interface on
another.

Honesty note: every recipe below is an authored recipe with typical
appearance values. None of them is a measured specification, and each
recipe says so in its provenance. Colours are sRGB values in 0..1.
Nothing in this module selects a material; values are only handed out
when a caller asks for a recipe the user has picked.
"""

PROVENANCE = "Authored recipe. Typical appearance, not a measured specification."

PAGES = ("Structure", "Surface", "Colour", "Age")

GENERATORS = (
    "brushed_metal", "cast_metal", "machined_metal", "galvanized",
    "coated", "car_paint", "wood", "stone", "marble", "concrete",
    "brick", "tile", "fabric", "leather", "rubber", "plastic",
    "glass", "ground",
)

LAYOUTS = (
    "Solid", "Boards", "Strip", "Herringbone", "Chevron", "Parquet",
    "Basket Weave", "Stretcher Bond", "Stack Bond", "Flemish Bond",
    "English Bond", "Grid", "Offset", "Stack", "Slabs", "Blocks",
)

COMMON_KEYS = (
    "scale_cm", "colour_red", "colour_green", "colour_blue",
    "variation", "structure", "roughness", "metalness", "depth",
    "seed", "wear", "dirt", "grime", "aging", "finish", "contrast",
    "direction",
)

# The contextual controls that belong to each generator, in the order
# the recipe tables below give their values.
CONTEXTUAL_BY_GENERATOR = {
    "brushed_metal": ("brushing", "scratches", "oxidation", "pores"),
    "cast_metal": ("pores", "pitting", "oxidation", "scratches"),
    "machined_metal": ("brushing", "scratches", "oxidation", "pitting"),
    "galvanized": ("flakes", "oxidation", "scratches", "pores"),
    "coated": ("orange_peel", "chips", "scratches", "stains"),
    "car_paint": ("orange_peel", "flakes", "chips", "scratches"),
    "wood": ("grain_lines", "knots", "figure", "pores"),
    "stone": ("veins", "pores", "crystals", "stains"),
    "marble": ("veins", "crystals", "stains", "pores"),
    "concrete": ("aggregate", "pores", "stains", "chips"),
    "brick": ("mortar", "face_variation", "chips", "stains"),
    "tile": ("grout", "glaze", "crazing", "stains"),
    "fabric": ("weave", "fibres", "pilling", "stains"),
    "leather": ("pores", "creases", "scuffs", "stains"),
    "rubber": ("pores", "scuffs", "stains", "mould_grain"),
    "plastic": ("mould_grain", "scuffs", "scratches", "stains"),
    "glass": ("clarity", "tint", "frosting", "scratches"),
    "ground": ("stones", "clumps", "moisture", "stains"),
}

# Bare metal generators. Coated steel and car paint are deliberately not
# here: paint, e-coat and phosphate over steel do not behave like bare
# metal, so they carry metalness 0 and no metalness control.
_METALLIC_GENERATORS = frozenset(
    ("brushed_metal", "cast_metal", "machined_metal", "galvanized")
)


def _p(name, page, help_text, minimum=0.0, maximum=1.0, unit="%",
       decimals=0, **extra):
    entry = {
        "name": name, "page": page, "min": minimum, "max": maximum,
        "unit": unit, "decimals": decimals, "help": help_text,
    }
    entry.update(extra)
    return entry


PARAMETERS = {
    # Common controls -------------------------------------------------
    "scale_cm": _p(
        "Real-World Size", "Structure",
        "How much real surface one repeat of the texture covers, "
        "across, in centimetres.",
        minimum=1.0, maximum=1000.0, unit="cm", decimals=1, log=True),
    "structure": _p(
        "Structure", "Structure",
        "How strong the material's own pattern is, such as grain, "
        "weave or casting texture."),
    "seed": _p(
        "Pattern Seed", "Structure",
        "Changes the arrangement of the pattern without changing the "
        "material. The same seed always gives the same arrangement.",
        minimum=0.0, maximum=999.0, unit="", decimals=0),
    "direction": _p(
        "Direction", "Structure",
        "Turns the grain or pattern, in degrees.",
        minimum=-180.0, maximum=180.0, unit="degrees", decimals=0),
    "roughness": _p(
        "Roughness", "Surface",
        "How dull the surface is. Low is shiny and sharp, high is "
        "matte and soft."),
    "metalness": _p(
        "Metalness", "Surface",
        "How much the surface behaves like bare metal. Only shown "
        "for bare metals."),
    "depth": _p(
        "Surface Depth", "Surface",
        "How deep the surface relief feels in the light, such as "
        "grain, pores or mortar joints."),
    "finish": _p(
        "Finish", "Surface",
        "The clear layer over the material, from none to a full "
        "gloss clear coat."),
    "colour_red": _p("Colour Red", "Colour",
                     "Red part of the material colour."),
    "colour_green": _p("Colour Green", "Colour",
                       "Green part of the material colour."),
    "colour_blue": _p("Colour Blue", "Colour",
                      "Blue part of the material colour."),
    "variation": _p(
        "Colour Variation", "Colour",
        "How much the colour shifts across the surface instead of "
        "staying one flat colour."),
    "contrast": _p(
        "Contrast", "Colour",
        "How strongly the light and dark parts of the pattern "
        "stand apart."),
    "wear": _p(
        "Wear", "Age",
        "Rubbed, polished and knocked places from use."),
    "dirt": _p(
        "Dirt", "Age",
        "Loose dust and soil sitting on the surface."),
    "grime": _p(
        "Grime", "Age",
        "Dark build-up settled into the low places and corners."),
    "aging": _p(
        "Aging", "Age",
        "Overall age: fading, dulling and slow change over time."),
    # Contextual controls ---------------------------------------------
    "brushing": _p(
        "Brushing", "Structure",
        "Fine straight lines left by brushing or machining the metal."),
    "pores": _p(
        "Pores", "Structure",
        "Small holes and pits in the surface."),
    "pitting": _p(
        "Pitting", "Structure",
        "Deeper eaten spots in metal."),
    "flakes": _p(
        "Flakes", "Structure",
        "Crystal flakes in galvanized coating, or metallic flake "
        "in car paint."),
    "grain_lines": _p(
        "Grain Lines", "Structure",
        "How clear the wood grain lines are."),
    "knots": _p(
        "Knots", "Structure",
        "How many knots appear in the wood."),
    "figure": _p(
        "Figure", "Structure",
        "Wavy, shimmering figure in the wood grain."),
    "veins": _p(
        "Veins", "Structure",
        "Mineral veins running through the stone."),
    "crystals": _p(
        "Crystals", "Structure",
        "Visible crystal grains in the stone."),
    "aggregate": _p(
        "Aggregate", "Structure",
        "Stones and grit showing in the concrete."),
    "mortar": _p(
        "Mortar", "Structure",
        "How wide and clear the mortar joints are."),
    "face_variation": _p(
        "Face Variation", "Structure",
        "How much each brick face differs from its neighbours."),
    "grout": _p(
        "Grout", "Structure",
        "How wide and clear the grout lines are."),
    "weave": _p(
        "Weave", "Structure",
        "How clear the woven threads are."),
    "fibres": _p(
        "Fibres", "Structure",
        "Loose fibres and fuzz on the cloth."),
    "creases": _p(
        "Creases", "Structure",
        "Fold lines and wrinkles in the leather."),
    "mould_grain": _p(
        "Mould Grain", "Structure",
        "Fine pebbled grain left by the mould."),
    "stones": _p(
        "Stones", "Structure",
        "Loose stones scattered in the ground."),
    "clumps": _p(
        "Clumps", "Structure",
        "Clumps and lumps in the ground surface."),
    "orange_peel": _p(
        "Orange Peel", "Surface",
        "Fine dimpled texture in sprayed paint and coatings."),
    "glaze": _p(
        "Glaze", "Surface",
        "How glassy and pooled the tile glaze is."),
    "clarity": _p(
        "Clarity", "Surface",
        "How clearly light passes through the glass."),
    "frosting": _p(
        "Frosting", "Surface",
        "Frosted, sand-blasted clouding of the glass."),
    "moisture": _p(
        "Moisture", "Surface",
        "How damp the ground is. Damp ground reads darker."),
    "tint": _p(
        "Tint", "Colour",
        "How strong the colour tint in the glass is."),
    "scratches": _p(
        "Scratches", "Age",
        "Scratch marks across the surface."),
    "oxidation": _p(
        "Oxidation", "Age",
        "Tarnish, rust bloom or patina on the metal."),
    "chips": _p(
        "Chips", "Age",
        "Chipped places where the surface has broken away."),
    "stains": _p(
        "Stains", "Age",
        "Stain marks and discolouration."),
    "crazing": _p(
        "Crazing", "Age",
        "Fine crackle lines in tile glaze."),
    "pilling": _p(
        "Pilling", "Age",
        "Small rolled balls of fibre on worn cloth."),
    "scuffs": _p(
        "Scuffs", "Age",
        "Scuffed and rubbed marks."),
}


def _rgb(text):
    """'#8a6a4a' style hex to an sRGB [r, g, b] list in 0..1."""
    text = text.lstrip("#")
    return [round(int(text[i:i + 2], 16) / 255.0, 4) for i in (0, 2, 4)]


FAMILIES = [
    {"id": "metals", "name": "Metals", "color": _rgb("#9aa0a4"),
     "description": "Bare, cast, machined and treated metals, from "
                    "stamped steel to blued and phosphate steel."},
    {"id": "automotive_coatings", "name": "Automotive Coatings",
     "color": _rgb("#31506e"),
     "description": "Car body finishes and the e-coat primer under them."},
    {"id": "paint_and_coatings", "name": "Paint and Coatings",
     "color": _rgb("#c8bfa8"),
     "description": "House paint, enamel, primer and powder coating."},
    {"id": "wood", "name": "Wood", "color": _rgb("#8a6238"),
     "description": "Real wood species and sheet goods, with board, "
                    "strip and patterned floor layouts."},
    {"id": "stone", "name": "Stone", "color": _rgb("#8d8578"),
     "description": "Marble, granite and cut building stone."},
    {"id": "concrete", "name": "Concrete", "color": _rgb("#a3a19c"),
     "description": "Cast and polished concrete, block, stucco and plaster."},
    {"id": "brick", "name": "Brick", "color": _rgb("#8e4a38"),
     "description": "Clay brick in the common bonds and patterns."},
    {"id": "tile", "name": "Tile", "color": _rgb("#5f7d7a"),
     "description": "Ceramic, porcelain and stone tile with grout."},
    {"id": "fabric", "name": "Fabric", "color": _rgb("#6a6f7d"),
     "description": "Woven cloth, upholstery, carpet and vehicle trim cloth."},
    {"id": "leather", "name": "Leather", "color": _rgb("#6e4a2f"),
     "description": "Grain leather, suede, nubuck and automotive leather."},
    {"id": "rubber", "name": "Rubber", "color": _rgb("#333333"),
     "description": "Tyre, seal, mat and moulded rubber."},
    {"id": "plastic", "name": "Plastic and Composite",
     "color": _rgb("#4a4d52"),
     "description": "Moulded plastic, dashboard trim, fibreglass and "
                    "carbon fibre."},
    {"id": "glass", "name": "Glass", "color": _rgb("#b9cdc9"),
     "description": "Clear, tinted, frosted and automotive glass."},
    {"id": "ground", "name": "Ground and Natural", "color": _rgb("#5c5a3c"),
     "description": "Soil, gravel, sand, grass, snow and asphalt."},
]

# Layouts by family or generator. Recipe-level exceptions live in
# _LAYOUT_OVERRIDES.
_WOOD_LAYOUTS = ["Solid", "Boards", "Strip", "Herringbone", "Chevron",
                 "Parquet", "Basket Weave"]
_BRICK_LAYOUTS = ["Stretcher Bond", "Stack Bond", "Flemish Bond",
                  "English Bond", "Herringbone", "Basket Weave"]
_TILE_LAYOUTS = ["Grid", "Offset", "Herringbone", "Chevron",
                 "Basket Weave", "Stack"]

_LAYOUT_OVERRIDES = {
    "plywood": ["Solid", "Boards"],
    "cork": ["Solid"],
    "bamboo": ["Solid", "Boards", "Strip"],
    "charred_wood": ["Solid", "Boards"],
    "reclaimed_barn_wood": ["Solid", "Boards", "Strip"],
    "concrete_block": ["Blocks", "Stretcher Bond", "Stack Bond"],
    "cinder_block": ["Blocks", "Stretcher Bond", "Stack Bond"],
    "stucco": ["Solid"],
    "plaster": ["Solid"],
    "cement_render": ["Solid"],
    "river_rock": ["Solid", "Blocks"],
    "fieldstone": ["Solid", "Blocks"],
}

# Behaviour that differs from the generator default, per recipe.
# Keys: metalness, clearcoat, transmission, ior.
_BEHAVIOUR_OVERRIDES = {
    "chrome_plated_steel": {"metalness": 1.0},
    "polished_stainless_steel": {"metalness": 1.0},
    "polished_steel": {"metalness": 1.0},
    "gold_plated_metal": {"metalness": 1.0},
    "silver_metal": {"metalness": 1.0},
    "lead": {"metalness": 0.85},
    "wrought_iron": {"metalness": 0.85},
    "matte_black_car_paint": {"clearcoat": 0.08},
    "satin_grey_car_paint": {"clearcoat": 0.3},
    "black_e_coat": {"clearcoat": 0.0},
    "grey_e_coat": {"clearcoat": 0.0},
    # Bluing and black oxide are thin oxide over polished steel, not
    # paint: with metalness 0 they rendered in Blender as glossy
    # grey plastic.  Their colours are lifted a little to match,
    # because a metal's colour is its reflection, not its diffuse.
    "blued_steel": {"clearcoat": 0.15, "metalness": 0.88},
    "phosphate_steel": {"clearcoat": 0.0},
    "black_oxide_steel": {"clearcoat": 0.05, "metalness": 0.75},
    "white_matte_paint": {"clearcoat": 0.0},
    "limewash": {"clearcoat": 0.0},
    "chalk_paint": {"clearcoat": 0.0},
    "grey_primer": {"clearcoat": 0.0},
    "red_oxide_primer": {"clearcoat": 0.0},
    "gloss_enamel": {"clearcoat": 0.55},
    "satin_enamel": {"clearcoat": 0.3},
    "eggshell_paint": {"clearcoat": 0.12},
    "heat_resistant_black_coating": {"clearcoat": 0.0},
    "white_glazed_ceramic_tile": {"clearcoat": 0.6},
    "blue_glazed_tile": {"clearcoat": 0.6},
    "green_glazed_tile": {"clearcoat": 0.6},
    "handmade_glazed_tile": {"clearcoat": 0.5},
    "glass_tile": {"clearcoat": 0.7},
    "matte_porcelain_tile": {"clearcoat": 0.0},
    "black_matte_tile": {"clearcoat": 0.0},
    "terracotta_tile": {"clearcoat": 0.0},
    "quarry_tile": {"clearcoat": 0.0},
    "cement_tile": {"clearcoat": 0.0},
    "patent_leather": {"clearcoat": 0.9},
    "polished_concrete": {"clearcoat": 0.35},
    "sealed_garage_floor_concrete": {"clearcoat": 0.5},
    "gloss_hard_plastic": {"clearcoat": 0.4},
    "acrylic_sheet": {"clearcoat": 0.5, "ior": 1.49},
    "carbon_fibre": {"clearcoat": 0.8},
    "clear_glass": {"transmission": 1.0},
    "low_iron_glass": {"transmission": 1.0},
    "frosted_glass": {"transmission": 0.92},
    "reeded_glass": {"transmission": 0.94},
    "amber_glass": {"transmission": 0.92},
}

_GENERATOR_BEHAVIOUR = {
    # generator: (metalness, clearcoat, transmission, ior)
    "brushed_metal": (0.95, 0.0, 0.0, 1.5),
    "cast_metal": (0.88, 0.0, 0.0, 1.5),
    "machined_metal": (0.96, 0.0, 0.0, 1.5),
    "galvanized": (0.9, 0.0, 0.0, 1.5),
    "coated": (0.0, 0.1, 0.0, 1.48),
    "car_paint": (0.0, 0.9, 0.0, 1.48),
    "wood": (0.0, 0.08, 0.0, 1.45),
    "stone": (0.0, 0.05, 0.0, 1.5),
    "marble": (0.0, 0.25, 0.0, 1.5),
    "concrete": (0.0, 0.0, 0.0, 1.45),
    "brick": (0.0, 0.0, 0.0, 1.45),
    "tile": (0.0, 0.2, 0.0, 1.5),
    "fabric": (0.0, 0.0, 0.0, 1.4),
    "leather": (0.0, 0.05, 0.0, 1.45),
    "rubber": (0.0, 0.0, 0.0, 1.45),
    "plastic": (0.0, 0.08, 0.0, 1.48),
    "glass": (0.0, 0.0, 0.96, 1.5),
    "ground": (0.0, 0.0, 0.0, 1.4),
}


def _layouts_for(material_id, family, generator):
    if material_id in _LAYOUT_OVERRIDES:
        return list(_LAYOUT_OVERRIDES[material_id])
    if generator == "wood":
        return list(_WOOD_LAYOUTS)
    if generator == "brick":
        return list(_BRICK_LAYOUTS)
    if generator == "tile":
        return list(_TILE_LAYOUTS)
    if generator == "marble":
        return ["Solid", "Slabs"]
    if generator == "stone":
        return ["Solid", "Slabs", "Blocks"]
    if generator == "concrete":
        return ["Solid", "Slabs", "Blocks"]
    return ["Solid"]


def _build(family, rows):
    """Rows: (id, name, generator, colour, colour2, roughness,
    scale_cm, contextual values in generator order, description)."""
    made = []
    for (material_id, name, generator, colour, colour2, roughness,
         scale_cm, values, description) in rows:
        keys = CONTEXTUAL_BY_GENERATOR[generator]
        if len(values) != len(keys):
            raise ValueError(
                "%s: %d contextual values for %s, expected %d"
                % (material_id, len(values), generator, len(keys)))
        metalness, clearcoat, transmission, ior = \
            _GENERATOR_BEHAVIOUR[generator]
        behaviour = {"metalness": metalness, "clearcoat": clearcoat,
                     "transmission": transmission, "ior": ior}
        behaviour.update(_BEHAVIOUR_OVERRIDES.get(material_id, {}))
        made.append({
            "id": material_id,
            "name": name,
            "family": family,
            "generator": generator,
            "color": _rgb(colour),
            "color2": _rgb(colour2),
            "roughness": float(roughness),
            "metalness": float(behaviour["metalness"]),
            "scale_cm": float(scale_cm),
            "layouts": _layouts_for(material_id, family, generator),
            "params": {k: float(v) for k, v in zip(keys, values)},
            "clearcoat": float(behaviour["clearcoat"]),
            "transmission": float(behaviour["transmission"]),
            "ior": float(behaviour["ior"]),
            "provenance": PROVENANCE,
            "description": description,
        })
    return made


MATERIALS = []

MATERIALS += _build("metals", [
    ("brushed_stainless_steel", "Brushed Stainless Steel", "brushed_metal",
     "#b8bcc0", "#8f959b", 0.34, 30, (0.8, 0.18, 0.05, 0.05),
     "Straight brushed lines on pale grey stainless, for trim, "
     "appliances and exhaust parts."),
    ("polished_stainless_steel", "Polished Stainless Steel", "machined_metal",
     "#d4d8dc", "#a9aeb4", 0.08, 30, (0.12, 0.1, 0.03, 0.02),
     "Near-mirror stainless with only faint polishing marks."),
    ("brushed_aluminium", "Brushed Aluminium", "brushed_metal",
     "#c3c7ca", "#9aa0a4", 0.4, 30, (0.75, 0.22, 0.1, 0.06),
     "Light brushed aluminium sheet, softer and paler than steel."),
    ("machined_aluminium", "Machined Aluminium", "machined_metal",
     "#ccd0d3", "#a4a9ad", 0.24, 20, (0.55, 0.12, 0.06, 0.04),
     "Fresh cut aluminium with fine tool lines, for brackets, "
     "wheels and machined housings."),
    ("cast_aluminium", "Cast Aluminium", "cast_metal",
     "#a9adb0", "#7e8387", 0.62, 25, (0.55, 0.3, 0.14, 0.1),
     "Sandy cast surface on engine cases, intake parts and housings."),
    ("anodised_aluminium", "Black Anodised Aluminium", "coated",
     "#26282b", "#17181a", 0.42, 20, (0.08, 0.08, 0.16, 0.05),
     "Matte black anodised finish over aluminium parts."),
    ("stamped_steel", "Stamped Steel", "brushed_metal",
     "#969ba0", "#6f747a", 0.46, 40, (0.45, 0.2, 0.12, 0.08),
     "Plain pressed body and chassis steel before coating, with "
     "rolling marks and light oil tone."),
    ("galvanized_steel", "Galvanized Steel", "galvanized",
     "#aeb6ba", "#7f8a90", 0.5, 50, (0.75, 0.1, 0.12, 0.08),
     "Zinc crystal flakes over steel sheet, the usual body-panel "
     "and ducting finish."),
    ("weathered_galvanized_steel", "Weathered Galvanized Steel", "galvanized",
     "#8d9597", "#5f686b", 0.72, 60, (0.6, 0.45, 0.2, 0.18),
     "Dulled galvanized steel with white oxidation and rust bloom "
     "at the breaks."),
    ("cast_iron", "Cast Iron", "cast_metal",
     "#55575a", "#333537", 0.78, 25, (0.7, 0.45, 0.25, 0.08),
     "Rough dark cast iron for engine blocks, manifolds and stove parts."),
    ("ductile_iron", "Ductile Iron", "cast_metal",
     "#64676b", "#404347", 0.68, 25, (0.55, 0.32, 0.16, 0.08),
     "Finer cast iron used for suspension arms and brackets."),
    ("wrought_iron", "Wrought Iron", "cast_metal",
     "#3d3b39", "#242220", 0.82, 40, (0.6, 0.55, 0.4, 0.12),
     "Hammered, dark iron with scale and rust in the low places."),
    ("machined_steel", "Machined Steel", "machined_metal",
     "#aeb3b8", "#7c8289", 0.28, 20, (0.6, 0.14, 0.08, 0.05),
     "Turned and milled steel with clear tool lines, for shafts, "
     "bolts and brake faces."),
    ("polished_steel", "Polished Steel", "machined_metal",
     "#c9ced3", "#969da5", 0.1, 20, (0.15, 0.12, 0.05, 0.03),
     "Bright polished plain steel, warmer than stainless."),
    ("chrome_plated_steel", "Chrome Plated Steel", "machined_metal",
     "#e2e6ea", "#b4bcc4", 0.05, 30, (0.06, 0.08, 0.02, 0.04),
     "Mirror chrome for bumpers, trim and handlebars."),
    ("blued_steel", "Blued Steel", "coated",
     "#36414e", "#1a2129", 0.32, 15, (0.05, 0.06, 0.12, 0.05),
     "Deep blue-black oxide finish on polished steel, the classic "
     "firearm and tool finish."),
    ("phosphate_steel", "Phosphate Steel", "coated",
     "#4a4d4a", "#303331", 0.85, 15, (0.35, 0.08, 0.14, 0.1),
     "Matte grey-green phosphate coating that holds oil, used on "
     "military steel parts."),
    ("black_oxide_steel", "Black Oxide Steel", "coated",
     "#3a3b3d", "#202122", 0.55, 15, (0.1, 0.1, 0.18, 0.08),
     "Thin black oxide over steel fasteners and small parts."),
    ("polished_brass", "Polished Brass", "machined_metal",
     "#c9a45c", "#96742f", 0.16, 15, (0.2, 0.14, 0.08, 0.03),
     "Bright yellow brass for cartridges, fittings and trim."),
    ("aged_brass", "Aged Brass", "brushed_metal",
     "#8f7440", "#5d4a26", 0.52, 20, (0.4, 0.2, 0.55, 0.1),
     "Tarnished brass with dark oxidation in the recesses."),
    ("polished_copper", "Polished Copper", "machined_metal",
     "#b8734f", "#8a4f30", 0.18, 20, (0.25, 0.16, 0.1, 0.03),
     "Bright copper for pipe, wire and sheet work."),
    ("aged_copper", "Aged Copper", "brushed_metal",
     "#6f7d6d", "#4d6b5f", 0.7, 50, (0.3, 0.12, 0.8, 0.14),
     "Copper gone green with patina, as on old roofs and fittings."),
    ("cast_bronze", "Cast Bronze", "cast_metal",
     "#7d5f3a", "#4f3b22", 0.6, 25, (0.45, 0.3, 0.35, 0.08),
     "Cast bronze with dark patina, for bushings, bells and hardware."),
    ("brushed_bronze", "Brushed Bronze", "brushed_metal",
     "#a07a4a", "#70522e", 0.38, 25, (0.7, 0.16, 0.15, 0.05),
     "Warm brushed bronze sheet and trim."),
    ("brushed_titanium", "Brushed Titanium", "brushed_metal",
     "#9a9a98", "#6e6e6c", 0.44, 20, (0.65, 0.18, 0.08, 0.05),
     "Dull warm-grey titanium with straight brushing."),
    ("heat_tinted_titanium", "Heat Tinted Titanium", "machined_metal",
     "#5a6a8a", "#7a5a7d", 0.3, 20, (0.4, 0.1, 0.6, 0.04),
     "Blue and purple heat colours on titanium exhaust parts."),
    ("nickel_plated_steel", "Nickel Plated Steel", "machined_metal",
     "#c6c2b4", "#98937f", 0.2, 15, (0.18, 0.14, 0.1, 0.06),
     "Warm bright nickel plate, as on older firearm and trim parts."),
    ("die_cast_zinc", "Die-Cast Zinc", "cast_metal",
     "#8e9296", "#62676c", 0.58, 15, (0.4, 0.28, 0.2, 0.1),
     "Fine grey die casting for carburettor bodies and small housings."),
    ("magnesium_alloy", "Magnesium Alloy", "cast_metal",
     "#7c7a72", "#54524b", 0.66, 25, (0.5, 0.35, 0.3, 0.1),
     "Dull warm-grey cast magnesium for cases and old wheels."),
    ("lead", "Lead", "cast_metal",
     "#6a6d72", "#474a4f", 0.8, 15, (0.3, 0.25, 0.45, 0.2),
     "Soft dull lead with pale oxidation, for weights and flashing."),
    ("gold_plated_metal", "Gold Plated Metal", "machined_metal",
     "#d4af5a", "#a07d2e", 0.12, 10, (0.1, 0.1, 0.02, 0.02),
     "Bright gold plate for trim and contacts."),
    ("silver_metal", "Silver", "machined_metal",
     "#d9dbdc", "#a8abad", 0.14, 10, (0.14, 0.16, 0.18, 0.03),
     "Bright silver that tarnishes in the recesses."),
    ("rusted_steel", "Rusted Steel", "cast_metal",
     "#6e4a33", "#453023", 0.95, 50, (0.75, 0.7, 0.95, 0.15),
     "Steel taken over by rust, pitted and flaking."),
])

MATERIALS += _build("automotive_coatings", [
    ("black_e_coat", "Black E-Coat", "coated",
     "#1d1e20", "#101112", 0.58, 40, (0.22, 0.05, 0.1, 0.06),
     "Smooth black electrocoat primer on body shells and chassis parts."),
    ("grey_e_coat", "Grey E-Coat", "coated",
     "#6d7073", "#4c4f52", 0.6, 40, (0.22, 0.05, 0.1, 0.06),
     "Grey electrocoat primer, the layer under body colour."),
    ("gloss_black_car_paint", "Gloss Black Car Paint", "car_paint",
     "#0e0f11", "#1c1e22", 0.16, 60, (0.28, 0.0, 0.04, 0.1),
     "Solid black under clear coat, showing every swirl and dust mark."),
    ("pearl_white_car_paint", "Pearl White Car Paint", "car_paint",
     "#ece9e2", "#cfc9ba", 0.18, 60, (0.26, 0.45, 0.04, 0.06),
     "White with a soft pearl flake under clear coat."),
    ("silver_metallic_car_paint", "Silver Metallic Car Paint", "car_paint",
     "#b9bdc2", "#878d94", 0.2, 60, (0.26, 0.8, 0.05, 0.07),
     "Fine silver metallic flake, the common body silver."),
    ("charcoal_metallic_car_paint", "Charcoal Metallic Car Paint", "car_paint",
     "#3a3e44", "#22262c", 0.2, 60, (0.26, 0.7, 0.05, 0.08),
     "Dark grey metallic with a blue cast."),
    ("deep_blue_metallic_car_paint", "Deep Blue Metallic Car Paint", "car_paint",
     "#17365e", "#0d2140", 0.18, 60, (0.25, 0.65, 0.04, 0.07),
     "Dark blue metallic under clear coat."),
    ("bright_red_car_paint", "Bright Red Car Paint", "car_paint",
     "#a31616", "#6d0d0d", 0.16, 60, (0.25, 0.08, 0.05, 0.08),
     "Solid bright red body colour."),
    ("burgundy_metallic_car_paint", "Burgundy Metallic Car Paint", "car_paint",
     "#4d1420", "#2e0b13", 0.18, 60, (0.25, 0.55, 0.04, 0.07),
     "Wine-dark red metallic."),
    ("forest_green_metallic_car_paint", "Forest Green Metallic Car Paint",
     "car_paint", "#173d2c", "#0d261b", 0.18, 60, (0.25, 0.6, 0.04, 0.07),
     "Dark green metallic body colour."),
    ("champagne_gold_car_paint", "Champagne Gold Car Paint", "car_paint",
     "#b8a27c", "#8a7757", 0.2, 60, (0.26, 0.75, 0.04, 0.06),
     "Pale gold metallic with fine flake."),
    ("copper_metallic_car_paint", "Copper Metallic Car Paint", "car_paint",
     "#8a4f30", "#5f351e", 0.18, 60, (0.25, 0.7, 0.04, 0.07),
     "Copper-brown metallic body colour."),
    ("teal_metallic_car_paint", "Teal Metallic Car Paint", "car_paint",
     "#15555c", "#0c363c", 0.18, 60, (0.25, 0.65, 0.04, 0.07),
     "Blue-green metallic under clear coat."),
    ("orange_car_paint", "Orange Car Paint", "car_paint",
     "#c65a14", "#8f3e0b", 0.17, 60, (0.25, 0.2, 0.05, 0.07),
     "Strong solid orange with a little flake."),
    ("yellow_car_paint", "Yellow Car Paint", "car_paint",
     "#e0b81c", "#b08d10", 0.17, 60, (0.25, 0.05, 0.05, 0.07),
     "Bright solid yellow body colour."),
    ("matte_black_car_paint", "Matte Black Car Paint", "car_paint",
     "#1a1b1d", "#101112", 0.62, 60, (0.18, 0.0, 0.06, 0.1),
     "Flat black body finish with almost no clear gloss."),
    ("satin_grey_car_paint", "Satin Grey Car Paint", "car_paint",
     "#5c6064", "#3e4145", 0.42, 60, (0.2, 0.3, 0.05, 0.08),
     "Low-sheen grey body finish between matte and gloss."),
    ("stone_chip_coating", "Stone Chip Coating", "coated",
     "#2e2e2c", "#1b1b19", 0.9, 40, (0.9, 0.1, 0.1, 0.14),
     "Thick pebbled underbody and sill coating."),
])

MATERIALS += _build("paint_and_coatings", [
    ("white_matte_paint", "White Matte Paint", "coated",
     "#eceae4", "#d4d0c6", 0.92, 200, (0.35, 0.04, 0.05, 0.08),
     "Flat interior wall paint with roller texture."),
    ("eggshell_paint", "Eggshell Paint", "coated",
     "#e2ddd0", "#c6bfa9", 0.62, 200, (0.3, 0.04, 0.06, 0.07),
     "Soft low-sheen wall paint."),
    ("satin_enamel", "Satin Enamel", "coated",
     "#d8d5cc", "#b3aea0", 0.38, 100, (0.2, 0.06, 0.08, 0.06),
     "Trim enamel with a gentle sheen and brush marks."),
    ("gloss_enamel", "Gloss Enamel", "coated",
     "#274a63", "#17303f", 0.18, 100, (0.22, 0.08, 0.1, 0.06),
     "Hard glossy enamel on doors, machines and painted metal."),
    ("painted_metal", "Painted Metal", "coated",
     "#4c5a52", "#333f38", 0.48, 60, (0.3, 0.18, 0.16, 0.12),
     "Sprayed colour over steel, chipped at the edges. The paint "
     "itself is not metallic."),
    ("grey_primer", "Grey Primer", "coated",
     "#7a7d7f", "#5a5d5f", 0.85, 60, (0.25, 0.06, 0.12, 0.1),
     "Flat grey primer ready for sanding."),
    ("red_oxide_primer", "Red Oxide Primer", "coated",
     "#7a3b2a", "#552818", 0.86, 60, (0.25, 0.08, 0.12, 0.12),
     "Red-brown metal primer."),
    ("black_powder_coating", "Black Powder Coating", "coated",
     "#222324", "#141516", 0.52, 40, (0.55, 0.06, 0.1, 0.06),
     "Fine textured powder coat on frames, wheels and brackets."),
    ("white_powder_coating", "White Powder Coating", "coated",
     "#e4e4e0", "#c2c2bc", 0.45, 40, (0.5, 0.06, 0.08, 0.08),
     "White powder coat on appliances and outdoor furniture."),
    ("hammered_finish_paint", "Hammered Finish Paint", "coated",
     "#3d454c", "#262d33", 0.42, 40, (0.95, 0.08, 0.1, 0.08),
     "Dimpled hammered enamel on machinery and tool boxes."),
    ("safety_yellow_coating", "Safety Yellow Coating", "coated",
     "#d9a914", "#a67d0c", 0.5, 60, (0.3, 0.2, 0.18, 0.16),
     "Worn industrial yellow on guards, rails and equipment."),
    ("heat_resistant_black_coating", "Heat Resistant Black Coating", "coated",
     "#262422", "#161514", 0.88, 30, (0.3, 0.12, 0.1, 0.14),
     "Flat black stove and exhaust coating."),
    ("limewash", "Limewash", "coated",
     "#e6e0d2", "#c9bfa6", 0.95, 250, (0.45, 0.15, 0.05, 0.22),
     "Chalky mineral wash over masonry, thin in places."),
    ("chalk_paint", "Chalk Paint", "coated",
     "#7d8a84", "#5b6760", 0.94, 100, (0.4, 0.14, 0.1, 0.12),
     "Dead-flat furniture paint, rubbed through at the edges."),
])


MATERIALS += _build("wood", [
    ("white_oak", "White Oak", "wood", "#b08d5f", "#7d5f3a", 0.62, 200,
     (0.75, 0.18, 0.35, 0.55),
     "Pale brown oak with open pores and ray fleck."),
    ("red_oak", "Red Oak", "wood", "#a9774f", "#754e2e", 0.64, 200,
     (0.8, 0.2, 0.3, 0.65),
     "Pink-brown oak with coarse open grain, the common floor oak."),
    ("walnut", "Walnut", "wood", "#5d4330", "#38271a", 0.55, 200,
     (0.65, 0.12, 0.45, 0.4),
     "Dark chocolate-brown walnut, as on furniture and gun stocks."),
    ("hard_maple", "Hard Maple", "wood", "#d9bd93", "#b08d5f", 0.52, 200,
     (0.45, 0.08, 0.5, 0.15),
     "Pale cream maple with fine grain and light figure."),
    ("cherry", "Cherry", "wood", "#8a5636", "#5f3820", 0.5, 200,
     (0.55, 0.15, 0.4, 0.2),
     "Warm red-brown cherry that darkens with age."),
    ("ash", "Ash", "wood", "#c8ab7d", "#96754c", 0.6, 200,
     (0.85, 0.14, 0.25, 0.5),
     "Pale ash with bold straight grain."),
    ("beech", "Beech", "wood", "#c49a72", "#966f4a", 0.58, 200,
     (0.4, 0.08, 0.3, 0.35),
     "Fine flecked beech, even and warm."),
    ("birch", "Birch", "wood", "#dcc39c", "#b39468", 0.56, 200,
     (0.38, 0.12, 0.42, 0.15),
     "Pale birch with soft grain and occasional figure."),
    ("pine", "Pine", "wood", "#d3ac72", "#a67c44", 0.7, 200,
     (0.8, 0.55, 0.15, 0.2),
     "Yellow pine with clear growth rings and knots."),
    ("cedar", "Cedar", "wood", "#9a6440", "#6b4024", 0.74, 200,
     (0.7, 0.4, 0.15, 0.18),
     "Red-brown cedar boards, soft and straight grained."),
    ("mahogany", "Mahogany", "wood", "#6e3d28", "#472414", 0.48, 200,
     (0.6, 0.06, 0.65, 0.35),
     "Deep red-brown mahogany with ribbon figure."),
    ("teak", "Teak", "wood", "#8f6b3d", "#5f4522", 0.6, 200,
     (0.7, 0.1, 0.3, 0.45),
     "Golden-brown oily teak for decks and outdoor furniture."),
    ("ebony", "Ebony", "wood", "#2a211c", "#161110", 0.42, 100,
     (0.35, 0.03, 0.3, 0.15),
     "Near-black dense ebony with faint brown streaks."),
    ("rosewood", "Rosewood", "wood", "#4d2c22", "#2b1710", 0.45, 120,
     (0.75, 0.05, 0.55, 0.35),
     "Dark rosewood with black grain lines."),
    ("hickory", "Hickory", "wood", "#b98f5f", "#7d5a34", 0.62, 200,
     (0.8, 0.25, 0.25, 0.4),
     "Hard hickory with strong light and dark contrast."),
    ("poplar", "Poplar", "wood", "#c2b183", "#8f7f57", 0.68, 200,
     (0.45, 0.15, 0.15, 0.18),
     "Pale poplar with green-grey streaks, usually painted."),
    ("douglas_fir", "Douglas Fir", "wood", "#c08a54", "#8a5a2e", 0.7, 220,
     (0.9, 0.3, 0.12, 0.18),
     "Orange-brown fir framing timber with hard grain lines."),
    ("spruce", "Spruce", "wood", "#dcc49c", "#b39468", 0.72, 220,
     (0.6, 0.35, 0.1, 0.12),
     "Pale soft spruce with small tight knots."),
    ("bamboo", "Bamboo", "wood", "#c9a86a", "#9a7a42", 0.5, 180,
     (0.85, 0.2, 0.1, 0.25),
     "Strand bamboo with nodes and straight fibres."),
    ("plywood", "Plywood", "wood", "#cdb088", "#a07c4e", 0.75, 244,
     (0.65, 0.3, 0.35, 0.2),
     "Sheet plywood face with patches and wide veneer grain."),
    ("cork", "Cork", "wood", "#b98d5a", "#7d5a34", 0.9, 60,
     (0.15, 0.0, 0.1, 0.9),
     "Granulated cork with deep pores."),
    ("reclaimed_barn_wood", "Reclaimed Barn Wood", "wood",
     "#7a6a58", "#4d4034", 0.92, 220, (0.85, 0.5, 0.1, 0.4),
     "Grey weathered boards with nail holes and saw marks."),
    ("charred_wood", "Charred Wood", "wood", "#2b2724", "#171413", 0.9, 200,
     (0.7, 0.2, 0.05, 0.5),
     "Blackened boards with cracked char along the grain."),
    ("mdf_board", "Fibreboard", "wood", "#b08a5f", "#8a6a42", 0.82, 244,
     (0.08, 0.0, 0.05, 0.3),
     "Even brown fibreboard sheet with no grain."),
])

MATERIALS += _build("stone", [
    ("white_marble", "White Marble", "marble", "#e8e6e1", "#9aa0a6",
     0.22, 200, (0.55, 0.3, 0.06, 0.08),
     "White marble with soft grey veins."),
    ("black_marble", "Black Marble", "marble", "#222326", "#c8b98a",
     0.2, 200, (0.5, 0.3, 0.06, 0.08),
     "Black marble with pale and gold veining."),
    ("green_marble", "Green Marble", "marble", "#2e4d42", "#16281f",
     0.22, 200, (0.65, 0.35, 0.08, 0.1),
     "Deep green marble with broken white veins."),
    ("cream_marble", "Cream Marble", "marble", "#ddd0b4", "#a8916a",
     0.26, 200, (0.45, 0.3, 0.1, 0.12),
     "Warm cream marble with honey veins."),
    ("blue_grey_marble", "Blue Grey Marble", "marble", "#6d7a84", "#3e4a54",
     0.24, 200, (0.6, 0.32, 0.08, 0.1),
     "Blue-grey marble with white lightning veins."),
    ("travertine", "Travertine", "stone", "#d3c0a0", "#a68d64",
     0.55, 180, (0.4, 0.7, 0.2, 0.14),
     "Banded cream stone full of small holes."),
    ("grey_granite", "Grey Granite", "stone", "#8a8d90", "#4d5054",
     0.28, 180, (0.12, 0.15, 0.9, 0.06),
     "Salt-and-pepper grey granite crystals."),
    ("black_granite", "Black Granite", "stone", "#2c2d30", "#5a5d62",
     0.18, 180, (0.1, 0.1, 0.75, 0.05),
     "Near-black granite with bright crystal flecks."),
    ("pink_granite", "Pink Granite", "stone", "#a98376", "#5f4a44",
     0.3, 180, (0.12, 0.15, 0.9, 0.07),
     "Pink feldspar granite with dark crystals."),
    ("slate", "Slate", "stone", "#454b52", "#2a2f35",
     0.6, 150, (0.35, 0.2, 0.25, 0.12),
     "Split blue-grey slate with cleft layers."),
    ("limestone", "Limestone", "stone", "#cfc2a6", "#a08d6c",
     0.72, 200, (0.2, 0.45, 0.2, 0.18),
     "Pale fossil-flecked building limestone."),
    ("sandstone", "Sandstone", "stone", "#c0a075", "#8f6f47",
     0.85, 200, (0.3, 0.55, 0.35, 0.2),
     "Gritty buff sandstone with bedding bands."),
    ("red_sandstone", "Red Sandstone", "stone", "#96543e", "#653624",
     0.86, 200, (0.3, 0.55, 0.35, 0.18),
     "Iron-red sandstone blocks and slabs."),
    ("basalt", "Basalt", "stone", "#3c3e40", "#232526",
     0.65, 150, (0.1, 0.4, 0.3, 0.1),
     "Dark volcanic stone with fine pores."),
    ("quartzite", "Quartzite", "stone", "#c9c2b2", "#8a7f68",
     0.35, 180, (0.45, 0.12, 0.7, 0.06),
     "Hard pale quartzite with flowing bands."),
    ("soapstone", "Soapstone", "stone", "#5a5e5c", "#383c3a",
     0.5, 150, (0.4, 0.1, 0.2, 0.1),
     "Soft matte grey-green soapstone with pale veins."),
    ("onyx", "Onyx", "marble", "#b98a52", "#6e4a24",
     0.18, 150, (0.85, 0.4, 0.08, 0.06),
     "Banded honey onyx with glowing layers."),
    ("terrazzo", "Terrazzo", "stone", "#c6beb0", "#6e6252",
     0.3, 150, (0.08, 0.1, 0.95, 0.07),
     "Stone chips set in a pale ground and polished flat."),
    ("fieldstone", "Fieldstone", "stone", "#7d766a", "#4d473e",
     0.9, 250, (0.2, 0.4, 0.3, 0.3),
     "Rough gathered stone for walls and foundations."),
    ("river_rock", "River Rock", "stone", "#7a7d7a", "#4a4d4a",
     0.7, 200, (0.15, 0.2, 0.3, 0.2),
     "Water-worn rounded stones."),
])

MATERIALS += _build("concrete", [
    ("smooth_cast_concrete", "Smooth Cast Concrete", "concrete",
     "#a8a6a0", "#7d7b74", 0.82, 300, (0.2, 0.4, 0.15, 0.06),
     "Formed concrete with blow holes and pour tone."),
    ("board_formed_concrete", "Board Formed Concrete", "concrete",
     "#9d9a92", "#6e6b62", 0.88, 300, (0.2, 0.45, 0.18, 0.08),
     "Concrete cast against boards, keeping the wood print."),
    ("exposed_aggregate_concrete", "Exposed Aggregate Concrete", "concrete",
     "#8f867a", "#5c554a", 0.92, 250, (0.95, 0.4, 0.15, 0.1),
     "Washed surface with the stones standing proud."),
    ("polished_concrete", "Polished Concrete", "concrete",
     "#a3a09a", "#716e66", 0.3, 300, (0.45, 0.15, 0.1, 0.04),
     "Ground and polished floor concrete with faint aggregate."),
    ("weathered_concrete", "Weathered Concrete", "concrete",
     "#8d8a80", "#5b584e", 0.95, 350, (0.35, 0.6, 0.55, 0.3),
     "Stained, streaked and chipped old concrete."),
    ("stained_concrete", "Stained Concrete", "concrete",
     "#8a6a52", "#5c4230", 0.55, 300, (0.25, 0.25, 0.35, 0.06),
     "Acid-stained brown concrete with cloudy colour."),
    ("sealed_garage_floor_concrete", "Sealed Garage Floor", "concrete",
     "#7e8082", "#55575a", 0.38, 300, (0.2, 0.2, 0.25, 0.1),
     "Grey sealed slab with tyre and oil marks."),
    ("concrete_block", "Concrete Block", "concrete",
     "#a09d94", "#716e63", 0.92, 240, (0.4, 0.6, 0.15, 0.12),
     "Standard grey masonry blocks with mortar joints."),
    ("cinder_block", "Cinder Block", "concrete",
     "#7c7a74", "#52504a", 0.96, 240, (0.6, 0.8, 0.2, 0.18),
     "Coarse dark cinder blocks."),
    ("stucco", "Stucco", "concrete", "#ddd2ba", "#b3a17e",
     0.94, 250, (0.3, 0.5, 0.15, 0.08),
     "Troweled stucco render with a sandy tooth."),
    ("plaster", "Plaster", "concrete", "#e6e1d4", "#c4bba4",
     0.9, 250, (0.08, 0.2, 0.1, 0.1),
     "Smooth interior plaster with trowel sweeps."),
    ("cement_render", "Cement Render", "concrete", "#a5a198", "#767268",
     0.93, 300, (0.25, 0.45, 0.25, 0.12),
     "Plain grey cement render over blockwork."),
    ("precast_concrete_panel", "Precast Concrete Panel", "concrete",
     "#b0aea6", "#83817a", 0.78, 400, (0.18, 0.3, 0.12, 0.06),
     "Clean factory-cast panels with crisp joints."),
])


MATERIALS += _build("brick", [
    ("red_clay_brick", "Red Clay Brick", "brick", "#8e4632", "#5f2c1e",
     0.9, 240, (0.55, 0.5, 0.12, 0.15),
     "Standard red clay brick with pale mortar."),
    ("dark_red_brick", "Dark Red Brick", "brick", "#63302a", "#3d1c18",
     0.9, 240, (0.55, 0.45, 0.12, 0.15),
     "Deep red-brown brick, hard fired."),
    ("buff_brick", "Buff Brick", "brick", "#c2a173", "#8f6f47",
     0.92, 240, (0.55, 0.4, 0.1, 0.14),
     "Pale yellow-buff brickwork."),
    ("brown_brick", "Brown Brick", "brick", "#6b4a38", "#42301f",
     0.92, 240, (0.55, 0.5, 0.12, 0.16),
     "Earthy brown brick with dark flashes."),
    ("grey_brick", "Grey Brick", "brick", "#7d7f7e", "#525453",
     0.88, 240, (0.5, 0.35, 0.08, 0.12),
     "Modern grey clay brick."),
    ("blue_engineering_brick", "Blue Engineering Brick", "brick",
     "#3c4048", "#23262c", 0.7, 240, (0.45, 0.3, 0.08, 0.1),
     "Dense blue-black engineering brick, near vitrified."),
    ("handmade_brick", "Handmade Brick", "brick", "#9a5a40", "#653a28",
     0.95, 240, (0.7, 0.8, 0.2, 0.18),
     "Soft-edged handmade bricks, no two faces alike."),
    ("reclaimed_brick", "Reclaimed Brick", "brick", "#7d4a3a", "#4a2c20",
     0.96, 240, (0.65, 0.85, 0.4, 0.35),
     "Old cleaned bricks with mortar ghosts and chips."),
    ("painted_brick", "Painted Brick", "brick", "#ddd8cc", "#a89f8c",
     0.85, 240, (0.55, 0.3, 0.2, 0.2),
     "Brickwork under white paint, wearing through in places."),
    ("roman_brick", "Thin Roman Brick", "brick", "#96503a", "#653322",
     0.9, 260, (0.45, 0.5, 0.1, 0.13),
     "Long thin bricks with tight joints."),
    ("firebrick", "Firebrick", "brick", "#c9b18a", "#96794f",
     0.95, 180, (0.35, 0.3, 0.18, 0.25),
     "Pale refractory brick for fireplaces and kilns."),
    ("glazed_brick", "Glazed Brick", "brick", "#2e5a54", "#17332f",
     0.32, 240, (0.5, 0.35, 0.12, 0.1),
     "Green glazed facing brick with a glassy skin."),
])

MATERIALS += _build("tile", [
    ("white_glazed_ceramic_tile", "White Glazed Ceramic Tile", "tile",
     "#ececea", "#c6c6c0", 0.16, 120, (0.4, 0.85, 0.08, 0.06),
     "Gloss white wall tile with light grout."),
    ("matte_porcelain_tile", "Matte Porcelain Tile", "tile",
     "#a9a49a", "#7a756a", 0.6, 180, (0.3, 0.05, 0.0, 0.08),
     "Large matte porcelain floor tile with stone tone."),
    ("black_matte_tile", "Black Matte Tile", "tile",
     "#2c2d2f", "#17181a", 0.62, 150, (0.35, 0.05, 0.0, 0.1),
     "Flat black tile with dark grout."),
    ("blue_glazed_tile", "Blue Glazed Tile", "tile",
     "#2c5a7d", "#17374f", 0.18, 100, (0.45, 0.9, 0.2, 0.07),
     "Deep blue glaze pooling at the edges."),
    ("green_glazed_tile", "Green Glazed Tile", "tile",
     "#2f6350", "#173a2e", 0.18, 100, (0.45, 0.9, 0.2, 0.07),
     "Bottle-green glazed tile."),
    ("handmade_glazed_tile", "Handmade Glazed Tile", "tile",
     "#7fa3a0", "#4d6e6a", 0.25, 90, (0.55, 0.85, 0.45, 0.1),
     "Uneven handmade tiles, each one a slightly different tone."),
    ("terracotta_tile", "Terracotta Tile", "tile",
     "#a05f3d", "#6e3e24", 0.88, 150, (0.6, 0.0, 0.0, 0.2),
     "Unglazed clay floor tile with wide joints."),
    ("quarry_tile", "Quarry Tile", "tile",
     "#7a4434", "#4d2a1e", 0.8, 150, (0.5, 0.05, 0.0, 0.18),
     "Hard red quarry tile for floors and steps."),
    ("cement_tile", "Cement Tile", "tile",
     "#9a9486", "#6b6557", 0.85, 120, (0.4, 0.0, 0.05, 0.16),
     "Matte cement tile with cloudy colour."),
    ("patterned_cement_tile", "Patterned Cement Tile", "tile",
     "#4d6470", "#c9bfa4", 0.8, 120, (0.4, 0.0, 0.05, 0.14),
     "Two-tone patterned cement floor tile."),
    ("stoneware_tile", "Stoneware Tile", "tile",
     "#6e6257", "#453d33", 0.55, 150, (0.4, 0.3, 0.05, 0.1),
     "Speckled brown-grey stoneware."),
    ("glass_tile", "Glass Tile", "tile",
     "#5f8a8a", "#335454", 0.1, 90, (0.4, 1.0, 0.0, 0.05),
     "Glossy glass tile with depth in the colour."),
    ("mosaic_tile", "Mosaic Tile", "tile",
     "#7d9aa3", "#3e5a63", 0.3, 60, (0.8, 0.7, 0.1, 0.08),
     "Small mosaic pieces in mixed blue tones."),
    ("subway_tile", "Subway Tile", "tile",
     "#e4e6e2", "#b8bcb4", 0.2, 120, (0.45, 0.8, 0.1, 0.07),
     "Classic brick-format wall tile, best in offset layout."),
])

MATERIALS += _build("fabric", [
    ("cotton_canvas", "Cotton Canvas", "fabric", "#a99a7d", "#77694f",
     0.94, 40, (0.85, 0.4, 0.1, 0.15),
     "Heavy plain-weave canvas for covers and bags."),
    ("denim", "Denim", "fabric", "#33465e", "#1d2b3d",
     0.92, 40, (0.9, 0.35, 0.12, 0.12),
     "Blue twill denim with pale weft showing."),
    ("linen", "Linen", "fabric", "#d3c4a4", "#a8916c",
     0.93, 50, (0.75, 0.55, 0.08, 0.1),
     "Slubbed natural linen."),
    ("wool_tweed", "Wool Tweed", "fabric", "#6b5f4c", "#423829",
     0.97, 40, (0.8, 0.8, 0.25, 0.1),
     "Flecked woven wool tweed."),
    ("velvet", "Velvet", "fabric", "#3d2c44", "#211726",
     0.85, 60, (0.2, 0.9, 0.05, 0.08),
     "Deep pile velvet that shifts with the light."),
    ("corduroy", "Corduroy", "fabric", "#7a5a3a", "#4d3720",
     0.94, 40, (0.95, 0.6, 0.1, 0.1),
     "Ribbed corduroy with clear wales."),
    ("burlap", "Burlap", "fabric", "#a08154", "#6e5633",
     0.98, 40, (1.0, 0.85, 0.15, 0.2),
     "Coarse open jute weave."),
    ("silk", "Silk", "fabric", "#b8a3b8", "#7d6a82",
     0.45, 60, (0.3, 0.2, 0.02, 0.05),
     "Smooth silk with a soft sheen."),
    ("satin", "Satin", "fabric", "#8a2f3a", "#571b23",
     0.35, 60, (0.25, 0.15, 0.02, 0.05),
     "Glossy satin with long floats."),
    ("felt", "Felt", "fabric", "#5a5d63", "#383a3f",
     0.98, 50, (0.05, 0.9, 0.3, 0.12),
     "Pressed felt with no weave, all fibre."),
    ("technical_mesh", "Technical Mesh", "fabric", "#2e3134", "#17191b",
     0.9, 30, (1.0, 0.15, 0.05, 0.08),
     "Open synthetic mesh for seats and gear."),
    ("microfibre_cloth", "Microfibre Cloth", "fabric", "#6a7078", "#454a51",
     0.96, 40, (0.25, 0.85, 0.15, 0.08),
     "Soft suede-like microfibre upholstery."),
    ("boucle_upholstery", "Boucle Upholstery", "fabric", "#d8cdb6", "#a99a7a",
     0.98, 50, (0.7, 1.0, 0.2, 0.1),
     "Looped cream boucle for chairs and sofas."),
    ("automotive_seat_fabric", "Automotive Seat Fabric", "fabric",
     "#3f4247", "#26282c", 0.95, 40, (0.85, 0.4, 0.2, 0.14),
     "Hard-wearing woven seat cloth in charcoal."),
    ("automotive_headliner", "Automotive Headliner", "fabric",
     "#b3aea2", "#837d6e", 0.97, 60, (0.35, 0.8, 0.15, 0.12),
     "Pale foam-backed roof lining cloth."),
    ("carpet", "Carpet", "fabric", "#6e6252", "#453d30",
     0.99, 100, (0.4, 1.0, 0.25, 0.18),
     "Cut-pile carpet with mixed fleck."),
    ("vehicle_carpet", "Vehicle Carpet", "fabric", "#2a2b2e", "#151618",
     0.99, 80, (0.3, 0.95, 0.3, 0.22),
     "Dark moulded floor carpet for cars."),
])


MATERIALS += _build("leather", [
    ("full_grain_brown_leather", "Full Grain Brown Leather", "leather",
     "#6e4a2f", "#452b17", 0.62, 60, (0.6, 0.35, 0.15, 0.1),
     "Natural grain brown hide with pores and creases."),
    ("black_automotive_leather", "Black Automotive Leather", "leather",
     "#262627", "#141415", 0.58, 60, (0.7, 0.25, 0.12, 0.08),
     "Pebbled black seat leather."),
    ("tan_saddle_leather", "Tan Saddle Leather", "leather",
     "#a06a38", "#6b421c", 0.6, 60, (0.45, 0.3, 0.2, 0.14),
     "Firm vegetable-tanned saddle leather."),
    ("pebbled_leather", "Pebbled Leather", "leather",
     "#4d3a2c", "#2e2117", 0.66, 50, (0.9, 0.3, 0.12, 0.1),
     "Shrunken pebbled grain for bags and upholstery."),
    ("suede", "Suede", "leather", "#8a6a4f", "#5c4230",
     0.95, 50, (0.25, 0.2, 0.25, 0.16),
     "Napped suede that marks where it is touched."),
    ("nubuck", "Nubuck", "leather", "#7d6a55", "#504233",
     0.88, 50, (0.3, 0.22, 0.2, 0.14),
     "Buffed nubuck with a fine nap."),
    ("distressed_leather", "Distressed Leather", "leather",
     "#5c4030", "#332216", 0.72, 70, (0.65, 0.6, 0.6, 0.35),
     "Worn, cracked and faded old leather."),
    ("patent_leather", "Patent Leather", "leather",
     "#1c1c1e", "#0e0e10", 0.16, 50, (0.15, 0.3, 0.1, 0.05),
     "Mirror-gloss coated leather."),
    ("crocodile_embossed_leather", "Crocodile Embossed Leather", "leather",
     "#3d2c20", "#211710", 0.45, 60, (0.85, 0.5, 0.1, 0.08),
     "Large embossed scale pattern with gloss on the plates."),
])

MATERIALS += _build("rubber", [
    ("tyre_rubber", "Tyre Rubber", "rubber", "#232324", "#131314",
     0.94, 40, (0.35, 0.3, 0.25, 0.4),
     "Carbon-black tyre compound, dull with road dust."),
    ("weather_seal_rubber", "Weather Seal Rubber", "rubber",
     "#2b2b2c", "#171718", 0.85, 20, (0.2, 0.15, 0.12, 0.25),
     "Soft door and window seal rubber."),
    ("rubber_floor_mat", "Rubber Floor Mat", "rubber",
     "#2e2e2e", "#1a1a1a", 0.92, 60, (0.3, 0.4, 0.3, 0.7),
     "Moulded mat rubber with raised grain."),
    ("grip_rubber", "Grip Rubber", "rubber", "#242525", "#121313",
     0.9, 15, (0.25, 0.2, 0.1, 0.8),
     "Checkered grip rubber for handles and firearm grips."),
    ("hose_rubber", "Hose Rubber", "rubber", "#2f2f30", "#1b1b1c",
     0.88, 25, (0.2, 0.18, 0.18, 0.3),
     "Engine hose rubber with a fabric wrap print."),
    ("silicone_rubber", "Silicone Rubber", "rubber",
     "#7a2e28", "#4d1a16", 0.6, 20, (0.1, 0.1, 0.08, 0.15),
     "Smooth red silicone, as on performance hoses and seals."),
    ("foam_rubber", "Foam Rubber", "rubber", "#3a3a3c", "#222224",
     0.98, 30, (0.95, 0.15, 0.12, 0.1),
     "Open-cell foam with deep pores."),
    ("hard_rubber", "Hard Rubber", "rubber", "#211d1c", "#121010",
     0.4, 15, (0.12, 0.25, 0.1, 0.2),
     "Polished hard rubber, as on older grips and pens."),
    ("recycled_crumb_rubber", "Recycled Crumb Rubber", "rubber",
     "#333130", "#5a4a3a", 0.97, 80, (0.7, 0.3, 0.2, 0.5),
     "Bound rubber crumb for gym and playground floors."),
    ("whitewall_rubber", "Whitewall Rubber", "rubber",
     "#ddd6c4", "#a99c80", 0.85, 30, (0.25, 0.2, 0.3, 0.2),
     "Aged white tyre sidewall rubber."),
])

MATERIALS += _build("plastic", [
    ("textured_dashboard_plastic", "Textured Dashboard Plastic", "plastic",
     "#333538", "#1e2023", 0.82, 30, (0.9, 0.15, 0.1, 0.1),
     "Fine leather-grain moulded dashboard and door trim."),
    ("matte_moulded_plastic", "Matte Moulded Plastic", "plastic",
     "#4a4d52", "#2e3034", 0.75, 30, (0.6, 0.15, 0.12, 0.08),
     "General matte injection-moulded plastic."),
    ("gloss_hard_plastic", "Gloss Hard Plastic", "plastic",
     "#23262b", "#121418", 0.2, 30, (0.08, 0.12, 0.18, 0.06),
     "Shiny hard plastic for housings and trim."),
    ("polypropylene", "Polypropylene", "plastic",
     "#6a6e73", "#45484d", 0.7, 40, (0.4, 0.2, 0.15, 0.1),
     "Waxy grey polypropylene, as on bumpers and bins."),
    ("vinyl", "Vinyl", "plastic", "#3d3a38", "#242220",
     0.6, 50, (0.8, 0.18, 0.1, 0.12),
     "Grained vinyl upholstery and roof material."),
    ("acrylic_sheet", "Acrylic Sheet", "plastic",
     "#c9d4d6", "#93a5a8", 0.12, 60, (0.03, 0.08, 0.2, 0.05),
     "Gloss acrylic with fine scratches."),
    ("fibreglass", "Fibreglass", "fabric",
     "#c9c2ae", "#948a6e", 0.65, 50, (0.9, 0.5, 0.05, 0.12),
     "Woven glass cloth under resin, unfinished side."),
    ("carbon_fibre", "Carbon Fibre", "fabric",
     "#242628", "#0f1011", 0.3, 25, (1.0, 0.05, 0.0, 0.04),
     "Woven carbon cloth under gloss clear coat."),
    ("polymer_firearm_frame", "Polymer Frame", "plastic",
     "#2c2d2c", "#171817", 0.8, 15, (0.85, 0.18, 0.12, 0.08),
     "Glass-filled polymer with stippled mould grain, as on "
     "modern frames and grips."),
    ("foam_board", "Foam Board", "plastic",
     "#d9d9d4", "#a8a8a0", 0.92, 80, (0.5, 0.2, 0.1, 0.1),
     "Pale expanded foam insulation board."),
    ("clear_lens_plastic", "Clear Lens Plastic", "plastic",
     "#cfd8da", "#9aabad", 0.1, 25, (0.05, 0.1, 0.25, 0.08),
     "Headlamp lens plastic, yellowing with age."),
])

MATERIALS += _build("glass", [
    ("clear_glass", "Clear Glass", "glass", "#d5e2de", "#9db3ac",
     0.05, 100, (1.0, 0.08, 0.0, 0.06),
     "Plain clear sheet glass with a faint green edge tone."),
    ("low_iron_glass", "Low Iron Glass", "glass", "#e6efec", "#b9cbc4",
     0.04, 100, (1.0, 0.02, 0.0, 0.05),
     "Water-clear glass with almost no green cast."),
    ("tinted_grey_glass", "Tinted Grey Glass", "glass",
     "#5c6468", "#333a3e", 0.06, 100, (0.8, 0.6, 0.0, 0.06),
     "Grey solar-tinted sheet glass."),
    ("automotive_green_glass", "Automotive Green Glass", "glass",
     "#7d9a90", "#4d6a60", 0.05, 80, (0.9, 0.45, 0.0, 0.08),
     "Green-tinted vehicle window glass."),
    ("smoked_glass", "Smoked Glass", "glass", "#3d3a38", "#1e1c1b",
     0.07, 80, (0.65, 0.8, 0.05, 0.07),
     "Dark bronze-grey smoked glass."),
    ("frosted_glass", "Frosted Glass", "glass", "#cfd8d4", "#9daca6",
     0.45, 100, (0.35, 0.08, 0.95, 0.05),
     "Sand-blasted privacy glass that scatters the light."),
    ("reeded_glass", "Reeded Glass", "glass", "#c4d2cc", "#8fa49c",
     0.18, 60, (0.6, 0.12, 0.4, 0.05),
     "Fluted reeded glass with strong direction."),
    ("amber_glass", "Amber Glass", "glass", "#8a5a20", "#54360e",
     0.08, 40, (0.7, 0.9, 0.0, 0.08),
     "Brown-amber bottle glass."),
    ("green_bottle_glass", "Green Bottle Glass", "glass",
     "#2e5a3c", "#173322", 0.08, 40, (0.7, 0.9, 0.0, 0.08),
     "Deep green bottle glass."),
])

MATERIALS += _build("ground", [
    ("topsoil", "Topsoil", "ground", "#4a3826", "#2b1e12",
     0.98, 300, (0.35, 0.8, 0.35, 0.3),
     "Dark garden soil with clumps and small stones."),
    ("clay_soil", "Clay Soil", "ground", "#7a5a40", "#4d3623",
     0.95, 300, (0.2, 0.9, 0.4, 0.25),
     "Heavy orange-brown clay, cracked when dry."),
    ("mud", "Mud", "ground", "#3d2e20", "#211810",
     0.55, 300, (0.25, 0.7, 0.95, 0.4),
     "Wet mud with a damp sheen in the low places."),
    ("sand", "Sand", "ground", "#c9ab7a", "#96794c",
     0.96, 250, (0.12, 0.3, 0.08, 0.12),
     "Dry building and desert sand with ripples."),
    ("beach_sand", "Beach Sand", "ground", "#d9c29a", "#ab8f62",
     0.9, 300, (0.2, 0.25, 0.3, 0.15),
     "Pale beach sand with shell fleck."),
    ("gravel", "Gravel", "ground", "#8a8478", "#575146",
     0.95, 250, (1.0, 0.4, 0.1, 0.18),
     "Rounded driveway gravel."),
    ("crushed_stone", "Crushed Stone", "ground", "#7d7d7a", "#4a4a47",
     0.96, 250, (1.0, 0.35, 0.08, 0.15),
     "Angular grey crushed rock for bases and tracks."),
    ("mulch", "Wood Mulch", "ground", "#5c4230", "#332216",
     0.98, 200, (0.15, 0.9, 0.3, 0.3),
     "Shredded bark mulch."),
    ("grass", "Grass", "ground", "#4d6b33", "#2c421c",
     0.97, 300, (0.08, 0.6, 0.3, 0.2),
     "Living lawn grass with worn patches."),
    ("dry_grass", "Dry Grass", "ground", "#a08a4f", "#6b5a2e",
     0.98, 350, (0.15, 0.65, 0.05, 0.25),
     "Sun-bleached summer grass and thatch."),
    ("moss", "Moss", "ground", "#3d5a2e", "#1f3317",
     0.95, 150, (0.1, 0.85, 0.6, 0.2),
     "Damp cushion moss."),
    ("leaf_litter", "Leaf Litter", "ground", "#6b4a2c", "#3d2814",
     0.98, 250, (0.12, 0.9, 0.35, 0.35),
     "Fallen autumn leaves over woodland soil."),
    ("snow", "Snow", "ground", "#eef1f4", "#c2ccd6",
     0.75, 350, (0.03, 0.45, 0.25, 0.06),
     "Settled snow with sparkle and soft drifts."),
    ("asphalt", "Asphalt", "ground", "#38383a", "#202021",
     0.94, 350, (0.7, 0.3, 0.08, 0.3),
     "Road asphalt with exposed stone and tar tone."),
    ("worn_asphalt", "Worn Asphalt", "ground", "#5c5a56", "#383633",
     0.97, 400, (0.85, 0.4, 0.06, 0.5),
     "Grey oxidised asphalt, cracked and patched."),
    ("dirt_road", "Dirt Road", "ground", "#8a6f4f", "#5a4630",
     0.97, 400, (0.55, 0.6, 0.12, 0.3),
     "Packed dirt track with stones and wheel polish."),
])


# ---------------------------------------------------------------------
# Lookup and controls
# ---------------------------------------------------------------------

def get_material(material_id):
    """The recipe with this id, or None."""
    for recipe in MATERIALS:
        if recipe["id"] == material_id:
            return recipe
    return None


def materials_in_family(family_id):
    """Every recipe in one family, in library order."""
    return [r for r in MATERIALS if r["family"] == family_id]


def family_name(family_id):
    """Plain-English name of a family, or the id if it is unknown."""
    for family in FAMILIES:
        if family["id"] == family_id:
            return family["name"]
    return family_id


def search_materials(text):
    """Recipes whose name, family or description contains the text.

    Case-insensitive. Empty text returns an empty list: nothing is
    selected or suggested by default.
    """
    needle = (text or "").strip().lower()
    if not needle:
        return []
    found = []
    for recipe in MATERIALS:
        haystack = " ".join((
            recipe["name"], recipe["family"],
            family_name(recipe["family"]), recipe["description"],
        )).lower()
        if needle in haystack:
            found.append(recipe)
    return found


def parameters_for(recipe, page=None):
    """Control keys that belong to this recipe, optionally one page.

    Metalness is only offered where the surface is metal: bare
    metals, plus thin oxide over steel such as bluing. Painted and
    e-coated steel, car paint, wood, stone and the rest do not get
    a metalness control, because their surface is not metal.
    """
    keys = []
    for key in COMMON_KEYS:
        if key == "metalness" and \
                recipe["generator"] not in _METALLIC_GENERATORS and \
                not recipe.get("metalness"):
            continue
        keys.append(key)
    for key in recipe["params"]:
        # Cork and fibreboard have no wood grain, knots or figure,
        # so they are not offered controls that would do nothing.
        if recipe["id"] in ("cork", "mdf_board") and \
                key in ("grain_lines", "knots", "figure"):
            continue
        if key not in keys:
            keys.append(key)
    if page is None:
        return keys
    return [k for k in keys if PARAMETERS[k]["page"] == page]


# Authored starting points that differ by generator. These are only
# loaded after the user picks a material; nothing is picked for them.
_GENERATOR_DEFAULTS = {
    "glass": {"wear": 0.04, "dirt": 0.02, "grime": 0.01,
              "aging": 0.02, "depth": 0.15, "variation": 0.25},
    "car_paint": {"wear": 0.06, "dirt": 0.05, "grime": 0.03,
                  "aging": 0.04, "depth": 0.2, "variation": 0.3},
    "brushed_metal": {"depth": 0.35},
    "machined_metal": {"depth": 0.3},
    "cast_metal": {"depth": 0.65, "aging": 0.15},
    "galvanized": {"depth": 0.4},
    "coated": {"depth": 0.35},
    "wood": {"depth": 0.45, "variation": 0.65},
    "stone": {"depth": 0.5, "variation": 0.6},
    "marble": {"depth": 0.25, "variation": 0.6, "dirt": 0.04},
    "concrete": {"depth": 0.65, "dirt": 0.15, "aging": 0.15},
    "brick": {"depth": 0.75, "dirt": 0.15, "aging": 0.15},
    "tile": {"depth": 0.55, "dirt": 0.06},
    "fabric": {"depth": 0.45, "variation": 0.45},
    "leather": {"depth": 0.5},
    "rubber": {"depth": 0.45, "dirt": 0.15},
    "plastic": {"depth": 0.35},
    "ground": {"depth": 0.85, "wear": 0.2, "dirt": 0.3,
               "grime": 0.15, "aging": 0.2, "variation": 0.75},
}


def default_values(recipe):
    """All common and contextual values for a picked recipe.

    Colour, real-world size, roughness and metalness come from the
    recipe itself; the rest are sensible authored starting points
    the user then adjusts.
    """
    colour = recipe["color"]
    values = {
        "scale_cm": float(recipe["scale_cm"]),
        "colour_red": float(colour[0]),
        "colour_green": float(colour[1]),
        "colour_blue": float(colour[2]),
        "variation": 0.55,
        "structure": 0.65,
        "roughness": float(recipe["roughness"]),
        "metalness": float(recipe["metalness"]),
        "depth": 0.5,
        "seed": 7.0,
        "wear": 0.12,
        "dirt": 0.08,
        "grime": 0.05,
        "aging": 0.08,
        "finish": float(recipe["clearcoat"]) or 0.35,
        "contrast": 0.5,
        "direction": 0.0,
    }
    values.update(_GENERATOR_DEFAULTS.get(recipe["generator"], {}))
    # Recipe facts win over generator starting points.
    values["scale_cm"] = float(recipe["scale_cm"])
    values["roughness"] = float(recipe["roughness"])
    values["metalness"] = float(recipe["metalness"])
    values["finish"] = float(recipe["clearcoat"]) or 0.35
    for key, value in recipe["params"].items():
        values[key] = float(value)
    return values
