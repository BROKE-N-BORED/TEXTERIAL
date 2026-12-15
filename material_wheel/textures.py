"""Procedural texture engine for the Blender material wheel.

Everything here is original work, generated from maths at run time: no
photographs, no commercial assets, no third party code.  Only numpy is
used (Blender ships it), so the add-on needs nothing installed.

Public interface
----------------
generate_maps(recipe, values, layout="Solid", size=512) -> {
    "albedo":    float32 HxWx3, 0..1 sRGB,
    "roughness": float32 HxW,   0..1,
    "height":    float32 HxW,   0..1 (0.5 is neutral),
    "metalness": float32 HxW,   0..1,
}

How it works
------------
* Periodic value-noise fbm, periodic voronoi cells and wrap-around stamps
  (scratches, chips, pores, stones) mean the maps tile without obvious
  seams.  Pattern layouts (herringbone, chevron, brick bonds, parquet...)
  are real tilings, worked out per unit, so every board, brick or tile gets
  its own tone, grain offset and joints.
* The same seed always gives the same maps.
* Real-world scale is *not* baked in here: the Blender mapping uses
  ``scale_cm`` to size the texture on the model, so changing scale never
  needs a texture rebuild.

Controls
--------
Common values: colour_red/green/blue, variation, structure, roughness,
metalness, depth, seed, wear, dirt, grime, aging, finish, contrast,
direction.  Contextual values (brushing, grain_lines, veins, mortar,
weave, frosting, stones, ...) are read from ``values`` first and then from
``recipe["params"]``, so a recipe can carry its own character and the
wheel can override any of it.  Most amount sliders are centred so that
0.5 is the natural look, 0 is much less and 1 is much more; wear, dirt,
grime and aging start at nothing and build up.
"""

import math
import zlib

import numpy as np

__all__ = ["generate_maps"]

_TAU = 2.0 * math.pi


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def _clip(a, lo=0.0, hi=1.0):
    return np.clip(a, lo, hi)


def _smooth(a, b, x):
    """Smoothstep; also works backwards (a > b)."""
    t = _clip((x - a) / (b - a))
    return t * t * (3.0 - 2.0 * t)


def _mix(a, b, t):
    return a + (b - a) * t


def _mixc(albedo, colour, t):
    """Blend an HxWx3 image towards a colour (or another image) by HxW t."""
    c = np.asarray(colour, dtype=np.float32)
    return albedo + (c - albedo) * np.clip(t, 0.0, 1.0)[..., None]


def _shade(albedo, factor):
    return albedo * np.asarray(factor, dtype=np.float32)[..., None]


def _flat(colour, shape):
    out = np.empty(shape + (3,), dtype=np.float32)
    out[:] = np.asarray(colour, dtype=np.float32)
    return out


def _hash(ix, iy, salt=0, seed=0):
    """Deterministic 0..1 hash of integer ids (arrays or scalars)."""
    h = (np.asarray(ix).astype(np.uint32) * np.uint32(374761393)
         + np.asarray(iy).astype(np.uint32) * np.uint32(668265263)
         + np.asarray(salt).astype(np.uint32) * np.uint32(2246822519)
         + np.uint32((int(seed) * 3266489917) & 0xFFFFFFFF)
         + np.uint32(3266489917))
    h ^= h >> np.uint32(13)
    h *= np.uint32(1274126177)
    h ^= h >> np.uint32(16)
    return h.astype(np.float32) * np.float32(1.0 / 4294967295.0)


def _amount(value, lo=0.35, hi=1.65):
    """Map a 0..1 slider to a strength where 0.5 is about 1.0."""
    return lo + (hi - lo) * float(np.clip(value, 0.0, 1.0))


def _blur_axis(a, axis, radius):
    if radius < 1:
        return a
    total = a.astype(np.float32, copy=True)
    for r in range(1, radius + 1):
        total += np.roll(a, r, axis=axis)
        total += np.roll(a, -r, axis=axis)
    return total / float(2 * radius + 1)


def _blur(a, radius):
    return _blur_axis(_blur_axis(a, 1, radius), 0, radius)


def _dilate(a, radius):
    out = a
    for r in range(1, radius + 1):
        out = np.maximum(out, np.roll(a, r, axis=0))
        out = np.maximum(out, np.roll(a, -r, axis=0))
        out = np.maximum(out, np.roll(a, r, axis=1))
        out = np.maximum(out, np.roll(a, -r, axis=1))
    return out


# --------------------------------------------------------------------------
# engine: coordinates, noise, stamps, layouts
# --------------------------------------------------------------------------

class _Engine:
    def __init__(self, recipe, values, layout, size):
        self.recipe = dict(recipe or {})
        self.values = dict(values or {})
        self.params = dict(self.recipe.get("params") or {})
        self.size = int(np.clip(int(size or 512), 16, 4096))
        self.layout = str(layout or self.values.get("layout") or "Solid")
        self.generator = str(self.recipe.get("generator") or "coated").lower()
        self.name = str(self.recipe.get("name") or "").lower()
        self.shape = (self.size, self.size)
        self._grids = {}
        self._cache = {}

        raw_seed = self.values.get("seed", self.params.get("seed", 1))
        try:
            seed_f = float(raw_seed)
        except (TypeError, ValueError):
            seed_f = 1.0
        # A seed may arrive as a plain integer or as a 0..1 slider.
        if 0.0 < seed_f < 1.0:
            seed_f *= 100000.0
        self.seed = int(abs(seed_f)) % 2000000000

        axis = (np.arange(self.size, dtype=np.float32) + 0.5) / self.size
        self.axis = axis
        self.x, self.y = np.meshgrid(axis, axis)
        self.x = np.ascontiguousarray(self.x, dtype=np.float32)
        self.y = np.ascontiguousarray(self.y, dtype=np.float32)

        # ---- colour -----------------------------------------------------
        recipe_base = self._colour(self.recipe.get("color"), (0.6, 0.6, 0.6))
        recipe_second = self._colour(self.recipe.get("color2"), recipe_base * 0.7)
        base = None
        if all(k in self.values for k in
               ("colour_red", "colour_green", "colour_blue")):
            base = self._colour([self.values["colour_red"],
                                 self.values["colour_green"],
                                 self.values["colour_blue"]], recipe_base)
        elif all(k in self.values for k in
                 ("color_red", "color_green", "color_blue")):
            base = self._colour([self.values["color_red"],
                                 self.values["color_green"],
                                 self.values["color_blue"]], recipe_base)
        else:
            for key in ("colour", "color", "base_colour", "base_color"):
                if key in self.values:
                    base = self._colour(self.values[key], recipe_base)
                    break
        self.base = recipe_base if base is None else base
        # Keep the recipe's base -> secondary relationship when the user
        # recolours: same per-channel ratio, held to sensible limits so a
        # near-black recipe colour cannot blow the secondary up.
        ratio = np.clip(recipe_second / np.maximum(recipe_base, 0.12), 0.18, 2.4)
        self.second = np.clip(self.base * ratio, 0.0, 1.0).astype(np.float32)
        if np.allclose(self.base, recipe_base):
            self.second = recipe_second

        # ---- common controls -------------------------------------------
        self.rough0 = float(_clip(self._num("roughness",
                                            self.recipe.get("roughness", 0.6))))
        self.metal0 = float(_clip(self._num("metalness",
                                            self.recipe.get("metalness", 0.0))))
        self.variation = self.val("variation", 0.5)
        self.structure = self.val("structure", 0.5)
        # Unit counts come from the recipe's own authored size, so a brick
        # course or a floor board starts out a believable size on the
        # model.  The user's Real-World Size value is deliberately not
        # read here: that is mapping, and turning it must scale the
        # material rather than quietly rebuild it with more bricks.
        try:
            self.recipe_cm = float(self.recipe.get("scale_cm") or 150.0)
        except (TypeError, ValueError):
            self.recipe_cm = 150.0
        self.recipe_cm = float(np.clip(self.recipe_cm, 10.0, 600.0))
        self.var_f = _amount(self.variation, 0.25, 1.75)
        self.struct_f = _amount(self.structure, 0.3, 1.7)

    # -- inputs -----------------------------------------------------------

    @staticmethod
    def _colour(value, fallback):
        try:
            c = np.asarray(list(value)[:3], dtype=np.float32)
            if c.shape != (3,) or not np.all(np.isfinite(c)):
                raise ValueError
        except (TypeError, ValueError):
            c = np.asarray(fallback, dtype=np.float32)
        return np.clip(c, 0.0, 1.0).astype(np.float32)

    def _num(self, key, default):
        for source in (self.values, self.params):
            if key in source and source[key] is not None:
                try:
                    v = float(source[key])
                except (TypeError, ValueError):
                    continue
                if math.isfinite(v):
                    return v
        try:
            return float(default)
        except (TypeError, ValueError):
            return 0.0

    def val(self, key, default=0.5):
        """A 0..1 control: wheel value first, then recipe param."""
        return float(_clip(self._num(key, default)))

    def has(self, key):
        return key in self.values or key in self.params

    def rng(self, key):
        return np.random.default_rng(
            np.random.SeedSequence([self.seed, zlib.crc32(key.encode())]))

    # -- noise ------------------------------------------------------------

    def noise(self, X, Y, fx, fy, key):
        """Periodic smooth value noise, fx by fy cells over the texture."""
        fx = max(1, int(round(fx)))
        fy = max(1, int(round(fy)))
        gkey = (key, fx, fy)
        grid = self._grids.get(gkey)
        if grid is None:
            grid = self.rng("%s|%d|%d" % gkey).random((fy, fx), dtype=np.float32)
            self._grids[gkey] = grid
        if X is self.x and Y is self.y:
            # Plain texture coordinates separate into two 1-D problems.
            # This is the common case and it is roughly ten times faster,
            # which is what keeps the wheel responsive on an 8 GB PC.
            i0, i1, tx = self._axis_cells(fx)
            j0, j1, ty = self._axis_cells(fy)
            rows = grid[:, i0] + (grid[:, i1] - grid[:, i0]) * tx[None, :]
            return rows[j0] + (rows[j1] - rows[j0]) * ty[:, None]
        gx = X * fx
        gy = Y * fy
        x0 = np.floor(gx)
        y0 = np.floor(gy)
        tx = gx - x0
        ty = gy - y0
        tx = tx * tx * (3.0 - 2.0 * tx)
        ty = ty * ty * (3.0 - 2.0 * ty)
        i0 = x0.astype(np.int32) % fx
        j0 = y0.astype(np.int32) % fy
        i1 = (i0 + 1) % fx
        j1 = (j0 + 1) % fy
        flat = grid.ravel()
        a = flat[j0 * fx + i0]; b = flat[j0 * fx + i1]
        c = flat[j1 * fx + i0]; d = flat[j1 * fx + i1]
        top = a + (b - a) * tx
        return top + (c + (d - c) * tx - top) * ty

    def _axis_cells(self, freq):
        cached = self._cache.get(("axis", freq))
        if cached is None:
            g = self.axis * freq
            base = np.floor(g)
            t = g - base
            t = t * t * (3.0 - 2.0 * t)
            i0 = base.astype(np.int32) % freq
            cached = (i0, (i0 + 1) % freq, t)
            self._cache[("axis", freq)] = cached
        return cached

    def fbm(self, X, Y, fx, fy=None, octaves=4, key="fbm", gain=0.5):
        fy = fx if fy is None else fy
        total = None
        amp = 1.0
        norm = 0.0
        for o in range(int(octaves)):
            n = self.noise(X, Y, fx * (2 ** o), fy * (2 ** o), "%s%d" % (key, o))
            total = n * amp if total is None else total + n * amp
            norm += amp
            amp *= gain
        return total / norm

    def clouds(self, key="clouds", freq=4, octaves=4):
        return self.fbm(self.x, self.y, freq, freq, octaves, key)

    def warp(self, key="warp", freq=3, amount=0.06, X=None, Y=None):
        """Domain-warped coordinates, for veins and mineral clouds."""
        X = self.x if X is None else X
        Y = self.y if Y is None else Y
        wx = X + (self.fbm(X, Y, freq, freq, 3, key + "x") - 0.5) * 2 * amount
        wy = Y + (self.fbm(X, Y, freq, freq, 3, key + "y") - 0.5) * 2 * amount
        return wx.astype(np.float32), wy.astype(np.float32)

    def white(self, key):
        return self.rng(key).random(self.shape, dtype=np.float32)

    def fine(self, key="fine", freq=150):
        freq = min(freq, max(24, self.size // 2))
        return self.fbm(self.x, self.y, freq, freq, 2, key)

    def streaks(self, key="streak", length=0.05, vertical=False):
        """Long thin grain: white noise smeared along one axis.

        This is what brushed metal, hairline finishes and fibres actually
        look like, which stretched value noise never quite manages.
        """
        r = max(2, int(length * self.size * 0.5))
        a = _blur_axis(self.white(key), 0 if vertical else 1, r)
        return 0.5 + (a - 0.5) * math.sqrt(2 * r + 1) * 0.85

    def voronoi(self, X, Y, nx, ny=None, key="cells", jitter=0.9):
        """Periodic voronoi. Returns (f1, f2, cell_hash, dx, dy).

        Distances are in texture units; f2-f1 is small on the cell borders.
        Only the 3x3 neighbouring cells are ever checked.
        """
        ny = nx if ny is None else ny
        nx = max(1, int(nx)); ny = max(1, int(ny))
        gkey = ("vor", key, nx, ny)
        pts = self._grids.get(gkey)
        if pts is None:
            pts = self.rng("%s|%d|%d" % (key, nx, ny)).random((ny, nx, 2),
                                                               dtype=np.float32)
            self._grids[gkey] = pts
        off_x = 0.5 + (pts[..., 0] - 0.5) * jitter
        off_y = 0.5 + (pts[..., 1] - 0.5) * jitter
        f1 = np.full(self.shape, 9.0, dtype=np.float32)
        f2 = np.full(self.shape, 9.0, dtype=np.float32)
        best_ix = np.zeros(self.shape, dtype=np.int32)
        best_iy = np.zeros(self.shape, dtype=np.int32)
        best_dx = np.zeros(self.shape, dtype=np.float32)
        best_dy = np.zeros(self.shape, dtype=np.float32)
        plain = X is self.x and Y is self.y
        if plain:
            px, py = self.axis * nx, self.axis * ny
            bx = np.floor(px).astype(np.int32)
            by = np.floor(py).astype(np.int32)
        else:
            px, py = X * nx, Y * ny
            bx = np.floor(px).astype(np.int32)
            by = np.floor(py).astype(np.int32)
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                cx = bx + di
                cy = by + dj
                if plain:
                    sel = np.ix_(cy % ny, cx % nx)
                    dx = (px[None, :] - (cx[None, :] + off_x[sel])) / nx
                    dy = (py[:, None] - (cy[:, None] + off_y[sel])) / ny
                    id_x, id_y = (cx % nx)[None, :], (cy % ny)[:, None]
                else:
                    dx = (px - (cx + off_x[cy % ny, cx % nx])) / nx
                    dy = (py - (cy + off_y[cy % ny, cx % nx])) / ny
                    id_x, id_y = cx % nx, cy % ny
                d = dx * dx + dy * dy
                nearer = d < f1
                f2 = np.where(nearer, f1, np.minimum(f2, d))
                f1 = np.where(nearer, d, f1)
                best_ix = np.where(nearer, id_x, best_ix)
                best_iy = np.where(nearer, id_y, best_iy)
                best_dx = np.where(nearer, dx, best_dx)
                best_dy = np.where(nearer, dy, best_dy)
        cell = _hash(best_ix, best_iy, zlib.crc32(key.encode()) % 100000, self.seed)
        return np.sqrt(f1), np.sqrt(f2), cell, best_dx, best_dy

    # -- stamps: scratches, chips, pores, stones ---------------------------

    def lines(self, key, count, angle=0.0, spread=0.1, length=(0.05, 0.3),
              width=0.0, curve=0.0, fade=0.7, strength=(0.35, 1.0)):
        """Wrap-around line segments (scratches, fibres, blades, creases).

        Angles in radians, 0 = along +x.  Fully vectorised: thousands of
        grass blades cost the same as a handful of scratches.
        """
        count = int(round(count))
        mask = np.zeros(self.shape, dtype=np.float32)
        if count <= 0:
            return mask
        rng = self.rng(key)
        cx = rng.random(count, dtype=np.float32)
        cy = rng.random(count, dtype=np.float32)
        ang = angle + (rng.random(count, dtype=np.float32) - 0.5) * 2.0 * spread
        ln = _mix(length[0], length[1], rng.random(count, dtype=np.float32) ** 1.4)
        amp = _mix(strength[0], strength[1], rng.random(count, dtype=np.float32))
        bend = (rng.random(count, dtype=np.float32) - 0.5) * 2.0 * curve
        steps = int(np.clip(length[1] * self.size * 1.6, 4, 420))
        t = (np.arange(steps, dtype=np.float32) / max(steps - 1, 1) - 0.5)[None, :]
        along = t * ln[:, None]
        across = bend[:, None] * (0.25 - t * t) * ln[:, None]
        ca = np.cos(ang)[:, None]
        sa = np.sin(ang)[:, None]
        px = cx[:, None] + along * ca - across * sa
        py = cy[:, None] + along * sa + across * ca
        vals = amp[:, None] * (1.0 - fade * (2.0 * t) ** 2)
        offsets = [0.0]
        w = int(round(width * self.size))
        for r in range(1, w + 1):
            offsets += [r / self.size, -r / self.size]
        for off in offsets:
            ix = np.floor((px - off * sa) * self.size).astype(np.int32) % self.size
            iy = np.floor((py + off * ca) * self.size).astype(np.int32) % self.size
            np.maximum.at(mask, (iy.ravel(), ix.ravel()),
                          (vals * (1.0 if off == 0 else 0.75)).ravel())
        return _clip(mask)

    def blobs(self, key, count, radius=(0.004, 0.016), irregular=0.55,
              elong=(1.0, 1.8), soft=0.35, angle=None):
        """Irregular wrap-around blobs. Returns (mask, per-blob tone)."""
        count = int(round(count))
        mask = np.zeros(self.shape, dtype=np.float32)
        tone = np.zeros(self.shape, dtype=np.float32)
        if count <= 0:
            return mask, tone
        rng = self.rng(key)
        for _ in range(count):
            cx, cy = rng.random(2)
            r = _mix(radius[0], radius[1], rng.random() ** 1.6)
            el = _mix(elong[0], elong[1], rng.random())
            ang = rng.random() * _TAU if angle is None else angle + (rng.random() - 0.5) * 0.7
            h1, h2, h3 = rng.random(3) * _TAU
            this_tone = np.float32(rng.random())
            reach = r * el * (1.0 + irregular * 0.6) + 2.0 / self.size
            half = int(math.ceil(reach * self.size))
            if half < 1 or half * 2 + 1 >= self.size:
                continue
            offs = np.arange(-half, half + 1, dtype=np.float32) / self.size
            gx, gy = np.meshgrid(offs, offs)
            ca, sa = math.cos(ang), math.sin(ang)
            lx = (gx * ca + gy * sa) / el
            ly = -gx * sa + gy * ca
            d = np.sqrt(lx * lx + ly * ly)
            theta = np.arctan2(ly, lx)
            edge = r * (1.0 + irregular * (0.34 * np.sin(3 * theta + h1)
                                           + 0.22 * np.sin(5 * theta + h2)
                                           + 0.13 * np.sin(9 * theta + h3)))
            patch = _smooth(edge, edge * (1.0 - max(soft, 0.02)), d).astype(np.float32)
            if not np.any(patch > 0.003):
                continue
            ix = (int(cx * self.size) + np.arange(-half, half + 1)) % self.size
            iy = (int(cy * self.size) + np.arange(-half, half + 1)) % self.size
            sel = np.ix_(iy, ix)
            better = patch > mask[sel]
            tone[sel] = np.where(better, this_tone, tone[sel])
            mask[sel] = np.maximum(mask[sel], patch)
        return mask, tone

    def dots(self, key, count, radius=0.0016, spread=2.2):
        """Many small round holes / grains, in a few size groups."""
        count = int(round(count))
        mask = np.zeros(self.shape, dtype=np.float32)
        if count <= 0:
            return mask
        rng = self.rng(key)
        for group, share in enumerate((0.55, 0.3, 0.15)):
            n = max(1, int(count * share))
            ix = (rng.random(n) * self.size).astype(np.int32) % self.size
            iy = (rng.random(n) * self.size).astype(np.int32) % self.size
            layer = np.zeros(self.shape, dtype=np.float32)
            layer[iy, ix] = _mix(0.55, 1.0, rng.random(n, dtype=np.float32))
            r = int(round(radius * self.size * (spread ** (group - 1))))
            if r >= 1:
                layer = _blur(_dilate(layer, r), 1) * 1.6
            mask = np.maximum(mask, layer)
        return _clip(mask)

    def speckle(self, key, freq=190, lo=0.62, hi=0.8):
        n = self.noise(self.x, self.y, min(freq, max(32, self.size)),
                       min(freq, max(32, self.size)), key)
        return _smooth(lo, hi, n)

    # -- layouts: real tilings, one unit at a time -------------------------
    #
    # Every layout returns the same fields: which unit a pixel belongs to
    # (ix, iy, kind), where it sits in that unit (u along the length, v
    # across, both 0..1), the unit's length and width in texture units,
    # and the distance to the nearest edge.  Grain, face tone, joints and
    # bevels are all built from those, so a herringbone board really is a
    # board running the other way, not a label on a flat pattern.

    def _fields(self, ix, iy, kind, u, v, length, width, edge=None):
        u = _clip(np.asarray(u, dtype=np.float32))
        v = _clip(np.asarray(v, dtype=np.float32))
        length = np.asarray(length, dtype=np.float32)
        width = np.asarray(width, dtype=np.float32)
        if edge is None:
            edge = np.minimum(np.minimum(u * length, (1 - u) * length),
                              np.minimum(v * width, (1 - v) * width))
        return {"ix": np.asarray(ix), "iy": np.asarray(iy),
                "kind": np.asarray(kind), "u": u, "v": v,
                "L": length, "W": width,
                "edge": np.asarray(edge, dtype=np.float32)}

    def uhash(self, f, salt=0):
        return _hash(f["ix"], f["iy"], f["kind"] * 131 + salt, self.seed)

    def _rows(self, rows, per_row, offsets):
        row = np.minimum(np.floor(self.y * rows).astype(np.int32), rows - 1)
        v = self.y * rows - row
        off = np.asarray(offsets, dtype=np.float32)[row % len(offsets)]
        t = (self.x + off) * per_row
        ix = np.floor(t).astype(np.int32) % per_row
        return self._fields(ix, row, np.zeros_like(row), t - np.floor(t), v,
                            1.0 / per_row, 1.0 / rows)

    def _staggered(self, rows, per_row, key="stagger"):
        rng = self.rng(key)
        return self._rows(rows, per_row, rng.random(rows) / per_row)

    def _alternating(self, rows, per_row, shift=0.5):
        return self._rows(rows, per_row, [0.0, shift / per_row])

    def _grid(self, nx, ny, upright=False):
        ix = np.minimum(np.floor(self.x * nx).astype(np.int32), nx - 1)
        iy = np.minimum(np.floor(self.y * ny).astype(np.int32), ny - 1)
        u = self.x * nx - ix
        v = self.y * ny - iy
        if upright:      # length runs up the wall, as stacked tiles do
            return self._fields(ix, iy, np.zeros_like(ix), v, u,
                                1.0 / ny, 1.0 / nx)
        return self._fields(ix, iy, np.zeros_like(ix), u, v, 1.0 / nx, 1.0 / ny)

    def _woven_squares(self, modules, strips):
        """Basket weave / fingerblock parquet: squares that turn 90 degrees."""
        mx = np.minimum(np.floor(self.x * modules).astype(np.int32), modules - 1)
        my = np.minimum(np.floor(self.y * modules).astype(np.int32), modules - 1)
        lx = self.x * modules - mx
        ly = self.y * modules - my
        turn = (mx + my) % 2
        strip_h = np.minimum(np.floor(ly * strips).astype(np.int32), strips - 1)
        strip_v = np.minimum(np.floor(lx * strips).astype(np.int32), strips - 1)
        horiz = turn == 0
        strip = np.where(horiz, strip_h, strip_v)
        u = np.where(horiz, lx, ly)
        v = np.where(horiz, ly * strips - strip_h, lx * strips - strip_v)
        return self._fields(mx * 16 + strip, my, turn, u, v,
                            1.0 / modules, 1.0 / (modules * strips))

    def _herringbone(self, unit):
        """True 90-degree herringbone, laid diagonally.

        Planks are 3 units long and 1 wide in the rotated frame a=x+y,
        b=x-y.  In that frame one row holds a lengthwise plank followed by
        the ends of three crosswise ones, stepping one unit per row, which
        is exactly how the pattern is laid.  The module divides the
        texture, so it tiles; unit ids are folded through the same
        rotation so a plank crossing an edge keeps its own tone.
        """
        p = (self.x + self.y) / unit
        q = (self.x - self.y + 1.0) / unit
        row = np.floor(q).astype(np.int32)
        t = p + row
        chain = np.floor(t / 6.0).astype(np.int32)
        s = t - chain * 6.0
        horiz = s < 3.0
        col = np.minimum(np.floor(s).astype(np.int32), 5)
        start = row - (col - 3)
        u = np.where(horiz, s / 3.0, (q - start) / 3.0)
        v = np.where(horiz, q - row, s - col)
        anchor_p = np.where(horiz, chain * 6 - row, np.floor(p).astype(np.int32))
        anchor_q = np.where(horiz, row, start)
        span = int(round(2.0 / unit))
        ix = (anchor_p + anchor_q) % span
        iy = (anchor_p - anchor_q) % span
        root2 = math.sqrt(2.0)
        return self._fields(ix, iy, np.where(horiz, 0, 1), u, v,
                            3.0 * unit / root2, unit / root2)

    def _chevron(self, columns, band):
        """Chevron: diagonal pieces cut to a point where the columns meet."""
        module = 1.0 / columns
        half = module / 2.0
        col = np.minimum(np.floor(self.x / module).astype(np.int32), columns - 1)
        dx = self.x - col * module - half
        s = self.y + np.abs(dx)
        band_i = np.floor(s / band).astype(np.int32)
        v = (s - band_i * band) / band
        side = (dx > 0).astype(np.int32)
        width = band / math.sqrt(2.0)
        edge = np.minimum(np.minimum(v * width, (1 - v) * width),
                          np.minimum(np.abs(dx), half - np.abs(dx)))
        return self._fields(col * 2 + side, band_i % int(round(1.0 / band)),
                            side, np.abs(dx) / half, v,
                            half * math.sqrt(2.0), width, edge)

    def _flemish(self, courses=12, modules=3):
        row = np.minimum(np.floor(self.y * courses).astype(np.int32), courses - 1)
        v = self.y * courses - row
        t = (self.x + (row % 2) * (0.5 / modules)) * modules
        module = np.floor(t).astype(np.int32) % modules
        local = t - np.floor(t)
        stretcher = local < 2.0 / 3.0
        u = np.where(stretcher, local * 1.5, (local - 2.0 / 3.0) * 3.0)
        length = np.where(stretcher, 2.0 / (3 * modules),
                          1.0 / (3 * modules)).astype(np.float32)
        return self._fields(module, row, np.where(stretcher, 0, 1), u, v,
                            length, 1.0 / courses)

    def _english(self, courses=12, per_row=4):
        row = np.minimum(np.floor(self.y * courses).astype(np.int32), courses - 1)
        v = self.y * courses - row
        headers = (row % 2) == 1
        per = np.where(headers, 2.0 * per_row, float(per_row)).astype(np.float32)
        t = (self.x + np.where(headers, 0.25 / per_row, 0.0)) * per
        ix = np.floor(t).astype(np.int32) % per.astype(np.int32)
        return self._fields(ix, row, np.where(headers, 1, 0), t - np.floor(t),
                            v, 1.0 / per, 1.0 / courses)

    def _count(self, cm_each, lo, hi, even=False):
        n = int(np.clip(round(self.recipe_cm / cm_each), lo, hi))
        return n + (n % 2) if even and n < hi else n - (n % 2 if even else 0)

    def layout_fields(self, layout=None, kind=None):
        name = " ".join(str(layout or self.layout).lower()
                        .replace("_", " ").replace("-", " ").split())
        kind = kind or {"wood": "wood", "brick": "brick", "tile": "tile",
                        "concrete": "concrete", "stone": "stone",
                        "marble": "stone"}.get(self.generator, "generic")
        if name in ("", "solid", "none", "plain"):
            # A brick wall or a tiled wall with no layout picked is still a
            # wall; everything else is honestly one continuous surface.
            if kind == "brick":
                name = "stretcher bond"
            elif kind == "tile":
                name = "grid"
            else:
                return None
        # Brick courses and lengths, from the recipe size (a course is
        # roughly 9 cm of wall here, a brick roughly 27 cm along it).
        courses = self._count(9.0, 8, 34, even=True)
        per_row = self._count(27.0, 3, 12)
        if name == "herringbone":
            # 1/unit must be a multiple of 6 for the rotated tiling to
            # meet itself at the texture edges.
            wanted = {"brick": 18, "tile": 12}.get(kind, 12)
            if kind == "brick" and self.recipe_cm < 170:
                wanted = 12
            return self._herringbone(1.0 / wanted)
        if name == "chevron":
            return self._chevron(2 if kind == "wood" else 4, 1.0 / 12)
        if name == "basket weave":
            if kind == "brick":
                return self._woven_squares(self._count(32.0, 4, 8, even=True), 3)
            return self._woven_squares(4, 2 if kind == "wood" else 3)
        if name == "parquet":
            return self._woven_squares(4, 5)
        if name == "flemish bond":
            return self._flemish(courses, self._count(41.0, 2, 8))
        if name == "english bond":
            return self._english(courses, per_row)
        if name in ("stretcher bond", "running bond"):
            if kind == "concrete":
                return self._alternating(self._count(22.0, 4, 14, even=True),
                                         self._count(45.0, 2, 8))
            return self._alternating(courses, per_row)
        if name == "stack bond":
            if kind == "concrete":
                return self._rows(self._count(22.0, 4, 14, even=True),
                                  self._count(45.0, 2, 8), [0.0])
            return self._rows(courses, per_row, [0.0])
        if name == "boards":
            return self._staggered(self._count(19.0, 3, 14),
                                   self._count(190.0, 1, 2), "boards")
        if name in ("strip", "strips"):
            if kind == "wood":
                return self._staggered(self._count(11.0, 6, 22),
                                       self._count(95.0, 1, 4), "strips")
            return self._alternating(8, 2)
        if name == "grid":
            if "mosaic" in self.name:
                n = self._count(6.0, 6, 16)
            elif kind == "stone":
                n = 3
            else:
                n = self._count(29.0, 2, 8)
            return self._grid(n, n)
        if name in ("offset", "brick offset"):
            return self._alternating(self._count(12.5, 4, 16, even=True),
                                     self._count(25.0, 2, 8))
        if name == "stack":
            return self._grid(self._count(12.5, 4, 16, even=True),
                              self._count(25.0, 2, 8), upright=True)
        if name == "slabs":
            return self._grid(2, 2)
        if name == "blocks":
            if kind == "concrete":
                return self._alternating(self._count(22.0, 4, 14, even=True),
                                         self._count(45.0, 2, 8))
            return self._staggered(self._count(36.0, 3, 8), 3, "blocks")
        return None

    def joints(self, albedo, rough, height, f, width, colour, rough_j=0.92,
               height_j=0.27, grain=0.14, bevel=0.007, ao=0.16):
        """Recessed mortar / grout / gaps, with a bevel and edge shading."""
        aa = 0.8 / self.size
        mask = _smooth(width / 2 + aa, width / 2 - aa, f["edge"])
        sandy = (self.fine("jointfine", 200) - 0.5) * 2.0
        cloudy = (self.clouds("jointcloud", 6, 3) - 0.5) * 2.0
        joint_img = _shade(_flat(colour, self.shape),
                           1.0 + sandy * grain + cloudy * grain * 0.8)
        near = 1.0 - _clip((f["edge"] - width / 2) / max(bevel * 1.8, 1e-5))
        albedo = _shade(albedo, 1.0 - ao * near * near)
        albedo = _mixc(albedo, joint_img, mask)
        ramp = _smooth(0.0, 1.0, _clip((f["edge"] - width / 2) / max(bevel, 1e-5)))
        height = _mix(height_j + sandy * 0.03, height, ramp)
        rough = _mix(rough, rough_j, mask)
        return albedo, rough, height, mask

    # -- shared surface character -----------------------------------------

    def start(self):
        return (_flat(self.base, self.shape),
                np.full(self.shape, self.rough0, dtype=np.float32),
                np.full(self.shape, 0.5, dtype=np.float32),
                np.full(self.shape, self.metal0, dtype=np.float32))

    def mottle(self, albedo, key="mottle", freq=5, amount=0.1, warm=0.35,
               X=None, Y=None):
        """Cloudy tone and a slight warm/cool drift, never a flat fill."""
        X = self.x if X is None else X
        Y = self.y if Y is None else Y
        n = (self.fbm(X, Y, freq, freq, 4, key) - 0.5) * 2.0
        n2 = (self.fbm(X, Y, freq * 3, freq * 3, 3, key + "b") - 0.5) * 2.0
        tone = 1.0 + (n * 0.75 + n2 * 0.35) * amount * self.var_f
        albedo = _shade(albedo, tone)
        drift = n * amount * warm * self.var_f
        albedo[..., 0] *= 1.0 + drift
        albedo[..., 2] *= 1.0 - drift * 0.8
        return albedo, n

    def scratch_set(self, key, amount, angle=0.0, spread=0.08, count=170,
                    random_share=0.3, length=(0.04, 0.42)):
        """Mostly-with-the-grain scratches plus a few careless cross ones."""
        if amount <= 0.003:
            return np.zeros(self.shape, dtype=np.float32)
        main = self.lines(key, count * (0.25 + amount), angle=angle,
                          spread=spread, length=length, fade=0.55)
        cross = self.lines(key + "x", count * random_share * amount,
                           angle=angle, spread=1.5, length=(0.02, 0.2),
                           fade=0.7)
        return _clip(np.maximum(main * (0.35 + 0.65 * amount), cross * amount))

    def oxidation(self, key, amount, freq=5):
        n = self.fbm(self.x, self.y, freq, freq, 5, key)
        detail = (self.fbm(self.x, self.y, 40, 40, 2, key + "d") - 0.5) * 0.15
        return _smooth(0.8 - amount * 0.42, 1.02 - amount * 0.42,
                       n + detail) * _clip(amount * 1.7)

    def chip_set(self, key, amount, count=90, radius=(0.0025, 0.013)):
        if amount <= 0.003:
            z = np.zeros(self.shape, dtype=np.float32)
            return z, z
        # Recipes start with only a few chips; the slider has to be able
        # to take a panel from nearly new to properly knocked about.
        return self.blobs(key, 2 + count * amount * 1.5, radius=radius,
                          irregular=0.85, elong=(1.0, 2.4), soft=0.22)


    def stain_mask(self, key, amount, drips=True):
        """Blotches plus, where it belongs, slow vertical drip stains."""
        if amount <= 0.003:
            return np.zeros(self.shape, dtype=np.float32)
        n = self.fbm(self.x, self.y, 4, 4, 4, key)
        edge = (self.fbm(self.x, self.y, 26, 26, 2, key + "e") - 0.5) * 0.16
        mask = _smooth(0.74 - amount * 0.38, 0.9 - amount * 0.38, n + edge)
        if drips:
            d = self.fbm(self.x, self.y, 30, 2, 2, key + "d")
            gate = _smooth(0.42, 0.72, self.fbm(self.x, self.y, 3, 3, 2, key + "g"))
            mask = np.maximum(mask, _smooth(0.66 - amount * 0.2,
                                            0.82 - amount * 0.2, d) * gate * 0.8)
        return _clip(mask * _clip(amount * 2.4))

    def scuff_set(self, key, amount, count=120):
        """Short rubbed marks and pale rubbed patches."""
        if amount <= 0.003:
            return np.zeros(self.shape, dtype=np.float32)
        marks = self.lines(key, count * (0.2 + amount), angle=0.0, spread=1.55,
                           length=(0.015, 0.14), width=0.0016, fade=0.85)
        patches, _ = self.blobs(key + "p", 26 * amount + 3,
                                radius=(0.009, 0.028), irregular=0.8,
                                elong=(1.4, 2.4), soft=0.85)
        return _clip(marks * (0.3 + 0.7 * amount) + patches * amount * 0.55)

    def pore_set(self, key, amount, count=2600, radius=0.0015):
        if amount <= 0.003:
            return np.zeros(self.shape, dtype=np.float32)
        return self.dots(key, count * (0.04 + amount), radius=radius) \
            * (0.3 + 0.7 * amount)

    def orange_peel(self, key, freq=62):
        """Dimpled spray texture: two scales of soft cells."""
        a = self.fbm(self.x, self.y, freq, freq, 2, key)
        b = self.noise(self.x, self.y, freq * 2 + 7, freq * 2 + 7, key + "b")
        return (a - 0.5) * 1.5 + (b - 0.5) * 0.55

    def rust(self, albedo, rough, metal, mask, colour=(0.36, 0.2, 0.11)):
        crust = (self.fine("rustfine", 180) - 0.5) * 0.7
        img = _shade(_flat(colour, self.shape), 1.0 + crust)
        img[..., 0] *= 1.0 + _clip(crust) * 0.35
        albedo = _mixc(albedo, img, mask * 0.92)
        rough = _mix(rough, 0.96, mask)
        metal = metal * (1.0 - mask * 0.85)
        return albedo, rough, metal

    # ----------------------------------------------------------------------
    # generators.  Each returns albedo, roughness, height, metalness.
    # ----------------------------------------------------------------------

    def gen_brushed_metal(self, machined=False):
        albedo, rough, height, metal = self.start()
        brushing = self.val("brushing", 0.7)
        strength = brushing * self.struct_f
        # Hairlines, a coarser set of brush tracks, and broad sheen bands.
        fine_lines = self.streaks("brushfine", 0.09) - 0.5
        tracks = self.noise(self.x, self.y, 3, 150, "brushtrack") - 0.5
        bands = self.fbm(self.x, self.y, 2, 26, 3, "brushband") - 0.5
        albedo, cloudy = self.mottle(albedo, "metalcloud", 4, 0.07, warm=0.2)
        if machined:
            # Tool passes: each pass a slightly different sheen, with the
            # fine feed lines of the cutter inside it.
            passes = 9
            row = np.minimum(np.floor(self.y * passes).astype(np.int32), passes - 1)
            pass_tone = _hash(np.zeros_like(row), row, 41, self.seed) - 0.5
            wobble = (self.fbm(self.x, self.y, 4, 4, 2, "toolwob") - 0.5) * 0.004
            feed = np.sin((self.y + wobble) * 240.0 * _TAU / 2.2)
            feed = np.sign(feed) * np.abs(feed) ** 0.6
            edge = _smooth(0.02, 0.0, np.minimum(self.y * passes - row,
                                                 row + 1 - self.y * passes))
            # Kept gentle on purpose: in Blender a metal reflection
            # and the bump node amplify pass bands and hairlines far
            # beyond a flat texture sheet, and strong values here
            # rendered as a striped tin can (checked in Cycles).
            tone = (fine_lines * 0.07 + tracks * 0.05 + bands * 0.07
                    + pass_tone * 0.045 + feed * 0.01) * (0.25 + strength)
            height = 0.5 + (feed * 0.008 + fine_lines * 0.012
                            + pass_tone * 0.015) * (0.2 + strength) - edge * 0.025 * strength
            rough = rough + (pass_tone * 0.055 + fine_lines * 0.07
                             + feed * 0.02 + cloudy * 0.05) * (0.3 + strength)
        else:
            tone = (fine_lines * 0.11 + tracks * 0.08 + bands * 0.11) * strength \
                + cloudy * 0.04
            height = 0.5 + (fine_lines * 0.025 + tracks * 0.02) * strength
            rough = rough + (fine_lines * 0.14 + bands * 0.09) * strength \
                + cloudy * 0.05
        albedo = _shade(albedo, 1.0 + tone)
        # Rolled / handled sheen: pale handled patches that polish up.
        handled = _smooth(0.58, 0.78, self.fbm(self.x, self.y, 3, 3, 4, "handled"))
        rough = rough - handled * 0.07 * self.var_f
        albedo = _shade(albedo, 1.0 + handled * 0.05 * self.var_f)

        scratches = self.scratch_set("metalscratch", self.val("scratches", 0.2),
                                     angle=0.0, spread=0.05, count=200)
        dark = self.lines("metalscratchd", 70 * self.val("scratches", 0.2) + 4,
                          spread=0.5, length=(0.02, 0.22), fade=0.7)
        albedo = _shade(albedo, 1.0 + scratches * 0.35 - dark * 0.22)
        rough = rough + scratches * 0.12 + dark * 0.1
        height = height - scratches * 0.13 - dark * 0.08

        pores = self.pore_set("metalpores", self.val("pores", 0.0), 1500, 0.0012)
        pits = self.pore_set("metalpits", self.val("pitting", 0.0), 500, 0.0026) \
            if machined else 0.0
        albedo = _shade(albedo, 1.0 - pores * 0.35 - np.asarray(pits) * 0.5)
        height = height - pores * 0.1 - np.asarray(pits) * 0.2
        rough = rough + pores * 0.1

        amount = self.val("oxidation", 0.1)
        if amount > 0.01:
            mask = self.oxidation("metalox", amount)
            # Tarnish takes the recipe's own second colour (green on aged
            # copper, dark brown on brass); only heavy oxidation on a grey
            # metal blooms towards rust.
            grey = float(self.base.max() - self.base.min()) < 0.04
            colour = (0.4, 0.24, 0.14) if grey and amount > 0.4 \
                else tuple(self.second * 0.85)
            albedo, rough, metal = self.rust(albedo, rough, metal,
                                             mask * 0.85, colour)
            height = height + mask * 0.06 * (self.fine("oxcrust", 160) - 0.3)
        return albedo, rough, height, metal

    def gen_machined_metal(self):
        return self.gen_brushed_metal(machined=True)

    def gen_cast_metal(self):
        albedo, rough, height, metal = self.start()
        albedo, cloudy = self.mottle(albedo, "castcloud", 5, 0.13)
        # Sand-cast grain: pebbled cells under a sandy fbm.
        f1, f2, cell, _, _ = self.voronoi(self.x, self.y, 108, key="castgrain")
        dome = _clip(1.0 - f1 * 108 * 1.15)
        border = _smooth(0.006, 0.0, f2 - f1)
        sand = self.fbm(self.x, self.y, 90, 90, 3, "castsand") - 0.5
        lumps = self.fbm(self.x, self.y, 14, 14, 4, "castlump") - 0.5
        grain = (dome - 0.45) * 0.34 + sand * 0.85 + lumps * 0.5
        albedo = _shade(albedo, 1.0 + grain * 0.3 * self.struct_f
                        + (cell - 0.5) * 0.14 * self.var_f - border * 0.1)
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 - grain) * 0.38 * self.var_f)
        height = 0.5 + grain * 0.2 * self.struct_f - border * 0.03
        rough = rough + (0.5 - dome) * 0.12 + sand * 0.1 + cloudy * 0.06
        # Bright rubbed high spots where a casting gets handled.
        rubbed = _smooth(0.62, 0.85, dome + lumps) * _smooth(
            0.5, 0.75, self.fbm(self.x, self.y, 3, 3, 3, "castrub"))
        albedo = _shade(albedo, 1.0 + rubbed * 0.22)
        rough = rough - rubbed * 0.16

        pores = self.pore_set("castpores", self.val("pores", 0.5), 5200, 0.0016)
        pitting = self.val("pitting", 0.35)
        pits, _ = self.blobs("castpits", 240 * pitting + 4,
                             radius=(0.002, 0.011), irregular=0.8,
                             elong=(1.0, 1.7), soft=0.55)
        pits = pits * (0.3 + 0.7 * pitting)
        albedo = _shade(albedo, 1.0 - pores * 0.42 - pits * 0.55)
        height = height - pores * 0.16 - pits * 0.3
        rough = rough + pores * 0.08 + pits * 0.1

        amount = self.val("oxidation", 0.2)
        if amount > 0.01:
            mask = _clip(self.oxidation("castox", amount, 4)
                         + pits * amount * 0.7 + pores * amount * 0.35)
            grey = float(self.base.max() - self.base.min()) < 0.045
            colour = (0.38, 0.22, 0.12) if grey else tuple(
                np.clip(self.base * np.array([1.05, 0.72, 0.5], dtype=np.float32),
                        0, 1))
            albedo, rough, metal = self.rust(albedo, rough, metal, mask, colour)
            height = height + mask * (self.fine("castoxcrust", 170) - 0.35) * 0.12
        scratches = self.scratch_set("castscratch", self.val("scratches", 0.12),
                                     spread=1.4, count=90, length=(0.02, 0.18))
        albedo = _shade(albedo, 1.0 + scratches * 0.3)
        rough = rough - scratches * 0.08
        height = height - scratches * 0.05
        return albedo, rough, height, metal

    def gen_galvanized(self):
        albedo, rough, height, metal = self.start()
        flakes = self.val("flakes", 0.7)
        albedo, cloudy = self.mottle(albedo, "galvcloud", 4, 0.07, warm=0.1)
        # Zinc spangle: crystals about a centimetre or so across at
        # the recipe's real size, each with its own sheen and fern-like
        # growth lines.  A fixed 19 cells made 3-6 cm crystals with
        # grout-wide borders, which rendered in Blender as mosaic.
        cells = int(np.clip(round(self.recipe_cm / 1.4), 16, 60))
        f1, f2, cell, dx, dy = self.voronoi(self.x, self.y, cells,
                                            key="spangle", jitter=1.0)
        angle = np.arctan2(dy, dx)
        sub = self.fbm(self.x, self.y, 34, 34, 3, "galvsub") - 0.5
        # Faint growth streaks out of each crystal, broken up by the
        # smaller crystals so they never read as a printed pattern.
        fern = np.sin(angle * 17.0 + cell * 40.0 + sub * 14.0) \
            * _clip(f1 * cells * 1.4) * (0.4 + sub)
        border = _smooth(0.0022, 0.0, f2 - f1)
        sheen = (cell - 0.5) * 0.16 + fern * 0.04 + sub * 0.18
        albedo = _shade(albedo, 1.0 + sheen * flakes * self.struct_f
                        - border * 0.07 * flakes)
        # Slight blue / straw drift between crystals.
        albedo[..., 2] *= 1.0 + (cell - 0.5) * 0.1 * flakes
        albedo[..., 0] *= 1.0 - (cell - 0.5) * 0.05 * flakes
        rough = rough + ((0.5 - cell) * 0.22 + sub * 0.12) * flakes \
            + border * 0.1 + cloudy * 0.05
        height = 0.5 + (fern * 0.02 + sub * 0.07 + (cell - 0.5) * 0.04) \
            * flakes * self.struct_f - border * 0.012
        # Roll marks over the top.
        roll = self.streaks("galvroll", 0.12) - 0.5
        albedo = _shade(albedo, 1.0 + roll * 0.08)
        rough = rough + roll * 0.07

        pores = self.pore_set("galvpores", self.val("pores", 0.12), 1800, 0.0013)
        albedo = _shade(albedo, 1.0 - pores * 0.3)
        height = height - pores * 0.08
        amount = self.val("oxidation", 0.15)
        if amount > 0.01:
            # White rust first, brown bloom only where it has gone further.
            white = self.oxidation("galvwhite", amount, 5)
            albedo = _mixc(albedo, (0.78, 0.79, 0.77), white * 0.75)
            rough = _mix(rough, 0.92, white)
            metal = metal * (1.0 - white * 0.7)
            brown = self.oxidation("galvbrown", max(amount - 0.25, 0.0), 6)
            albedo, rough, metal = self.rust(albedo, rough, metal, brown * 0.8)
            height = height + white * (self.fine("galvcrust", 160) - 0.4) * 0.08
        scratches = self.scratch_set("galvscratch", self.val("scratches", 0.15),
                                     spread=0.35, count=130)
        albedo = _shade(albedo, 1.0 + scratches * 0.28)
        rough = rough + scratches * 0.1
        height = height - scratches * 0.09
        return albedo, rough, height, metal


    def _paint_damage(self, albedo, rough, height, metal, chips, scratches,
                      key, substrate=(0.55, 0.57, 0.59), rusty=0.5):
        """Chips through to primer and bare metal, plus scratches.

        The middle of a chip is metal in the metalness map and the rim is
        primer, because that is what a stone chip actually is.
        """
        mask, tone = self.chip_set(key + "chips", chips, count=90,
                                   radius=(0.0015, 0.0068))
        if np.any(mask > 0):
            inner = _smooth(0.55, 0.92, mask)
            halo = _clip(_blur(mask, max(1, self.size // 170)) * 1.7 - mask)
            if rusty > 0:
                albedo, rough, metal = self.rust(
                    albedo, rough, metal, halo * rusty * _clip(chips * 2.2))
            primer = np.clip(self.second * 0.45 + np.array(
                [0.3, 0.29, 0.27], dtype=np.float32), 0, 1)
            albedo = _mixc(albedo, primer, mask * 0.95)
            bright = _shade(_flat(substrate, self.shape),
                            0.75 + tone * 0.5
                            + (self.streaks(key + "bare", 0.03) - 0.5) * 0.25)
            albedo = _mixc(albedo, bright, inner)
            metal = np.maximum(metal, inner * 0.92)
            rough = _mix(_mix(rough, 0.82, mask), 0.38, inner)
            height = height - mask * 0.16 - inner * 0.1
        light = self.scratch_set(key + "scratch", scratches, spread=0.9,
                                 count=140, length=(0.02, 0.26))
        deep = self.lines(key + "deep", 26 * scratches + 1, spread=1.5,
                          length=(0.03, 0.2), fade=0.6) * _clip(scratches * 2.0)
        albedo = _shade(albedo, 1.0 + light * 0.2)
        albedo = _mixc(albedo, substrate, deep * 0.85)
        metal = np.maximum(metal, deep * 0.85)
        rough = rough + light * 0.14 + deep * 0.05
        height = height - light * 0.06 - deep * 0.12
        return albedo, rough, height, metal

    def gen_coated(self):
        albedo, rough, height, metal = self.start()
        peel_amount = self.val("orange_peel", 0.3)
        # Hammered and stone-chip coatings are the same idea at a much
        # coarser scale than e-coat or enamel.
        coarse = any(w in self.name for w in ("hammered", "stone chip"))
        wall = any(w in self.name for w in
                   ("matte paint", "eggshell", "limewash", "chalk", "enamel"))
        peel = self.orange_peel("peel", 26 if coarse else 66)
        albedo, cloudy = self.mottle(albedo, "coatcloud", 4,
                                     0.1 if wall else 0.06)
        # Spray overlap bands and a little pigment settling.
        bands = self.fbm(self.x, self.y, 2, 7, 3, "sprayband") - 0.5
        albedo = _shade(albedo, 1.0 + peel * 0.1 * peel_amount * self.struct_f
                        + bands * 0.07 * self.var_f)
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 - cloudy) * 0.16 * self.var_f)
        if wall:
            # Roller stipple and the faint direction of the roller.
            stipple = self.fbm(self.x, self.y, 110, 110, 2, "roller") - 0.5
            tracks = self.fbm(self.x, self.y, 9, 2, 3, "rollertrack") - 0.5
            albedo = _shade(albedo, 1.0 + stipple * 0.07 + tracks * 0.05)
            height = height + stipple * 0.055 * self.struct_f + tracks * 0.035
            rough = rough + stipple * 0.08
        height = height + peel * (0.26 if coarse else 0.12) \
            * peel_amount * self.struct_f
        rough = rough + peel * 0.1 * peel_amount + cloudy * 0.05
        # Dust nibs and pinholes in the coat.
        nibs = self.dots("coatnibs", 700, radius=0.0011)
        height = height + nibs * 0.07 * (0.3 + peel_amount)
        albedo = _shade(albedo, 1.0 - nibs * 0.1)

        stains = self.stain_mask("coatstain", self.val("stains", 0.1),
                                 drips=wall)
        albedo = _mixc(albedo, (0.42, 0.38, 0.3) if wall else (0.16, 0.15, 0.13),
                       stains * (0.4 if wall else 0.55))
        rough = _mix(rough, 0.9, stains * 0.6)
        return self._paint_damage(albedo, rough, height, metal,
                                  self.val("chips", 0.1),
                                  self.val("scratches", 0.12), "coat",
                                  rusty=0.15 if wall else 0.55)

    def gen_car_paint(self):
        albedo, rough, height, metal = self.start()
        peel_amount = self.val("orange_peel", 0.22)
        flakes = self.val("flakes", 0.4)
        peel = self.orange_peel("carpeel", 84)
        albedo, cloudy = self.mottle(albedo, "carcloud", 3, 0.045, warm=0.5)
        # Colour flop: metallic basecoat never sits at one even tone.
        flop = self.fbm(self.x, self.y, 6, 6, 4, "carflop") - 0.5
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 + flop * 1.4) * 0.22 * self.var_f)
        albedo = _shade(albedo, 1.0 + peel * 0.07 * peel_amount * self.struct_f)
        height = height + peel * 0.075 * peel_amount * self.struct_f
        rough = rough + peel * 0.09 * peel_amount * self.struct_f + cloudy * 0.03

        if flakes > 0.005:
            # Aluminium flake: thousands of tiny facets, a few of them
            # catching the light hard, most just lifting the colour.
            sparkle = self.white("flake")
            size = self.noise(self.x, self.y, min(300, self.size),
                              min(300, self.size), "flakesize")
            lit = _smooth(0.93 - flakes * 0.07, 0.995, sparkle * 0.65 + size * 0.35)
            dim = _smooth(0.55, 0.9, size) * 0.5
            silver = np.clip(self.base * 0.35 + np.array(
                [0.62, 0.64, 0.67], dtype=np.float32), 0, 1)
            # Mostly a roughness sparkle: at full strength in the
            # colour this rendered as glitter, not metallic paint.
            albedo = _mixc(albedo, silver,
                           _clip(dim * 0.1 + lit * 0.55) * flakes)
            # Flake lives under the clear, so the base stays non-metal;
            # it shows up as sparkle in roughness instead.
            rough = rough - lit * 0.16 * flakes + dim * 0.05 * flakes
            height = height + lit * 0.02 * flakes
        # Swirl marks from washing, very fine and mostly in roughness.
        swirls = self.lines("carswirl", 240, spread=1.55, length=(0.03, 0.16),
                            curve=1.4, fade=0.9, strength=(0.15, 0.6))
        amount = self.val("scratches", 0.08)
        rough = rough + swirls * (0.1 + amount * 0.5)
        albedo = _shade(albedo, 1.0 + swirls * 0.06 * (0.4 + amount))
        return self._paint_damage(albedo, rough, height, metal,
                                  self.val("chips", 0.05), amount, "car",
                                  rusty=0.3)


    def gen_wood(self):
        albedo, rough, height, metal = self.start()
        f = self.layout_fields()
        laid = f is not None
        if f is None:
            zero = np.zeros(self.shape, dtype=np.int32)
            f = self._fields(zero, zero, zero, self.x, self.y, 1.0, 1.0)

        if "cork" in self.name or "fibreboard" in self.name or \
                "fiberboard" in self.name:
            albedo, cloudy = self.mottle(albedo, "corkcloud", 5, 0.12)
            if "cork" in self.name:
                f1, f2, cell, _, _ = self.voronoi(self.x, self.y, 34, key="cork")
                border = _smooth(0.008, 0.0, f2 - f1)
                albedo = _shade(albedo, 1.0 + (cell - 0.5) * 0.45
                                * self.var_f * self.struct_f)
                albedo = _mixc(albedo, self.second,
                               _clip((border * 0.9
                                      + _smooth(0.72, 0.95, cell) * 0.5)
                                     * self.struct_f))
                height = 0.5 + ((cell - 0.5) * 0.16 - border * 0.14) \
                    * self.struct_f
            else:
                grain = self.fbm(self.x, self.y, 80, 80, 3, "fibre") - 0.5
                strands = self.lines("fibres", 1500, spread=1.55,
                                     length=(0.01, 0.05), fade=0.5,
                                     strength=(0.2, 0.8))
                albedo = _shade(albedo, 1.0 + (grain * 0.3
                                               - strands * 0.16)
                                * self.struct_f)
                albedo = _mixc(albedo, self.second,
                               _clip(strands * 0.5 * self.struct_f))
                height = 0.5 + grain * 0.14 * self.struct_f
            pores = self.pore_set("corkpores", self.val("pores", 0.5), 5000, 0.0018)
            albedo = _shade(albedo, 1.0 - pores * 0.4)
            height = height - pores * 0.14
            rough = rough + cloudy * 0.05 + pores * 0.06
            if laid:
                albedo, rough, height, _ = self.joints(
                    albedo, rough, height, f, 0.004, (0.2, 0.16, 0.12))
            return albedo, rough, height, metal

        grain_lines = self.val("grain_lines", 0.65)
        figure = self.val("figure", 0.3)
        knots_amount = self.val("knots", 0.18)
        a = f["u"] * f["L"]          # along the board, texture units
        b = f["v"] * f["W"]          # across the board
        off_a = self.uhash(f, 11)
        off_b = self.uhash(f, 23)
        A = (a + off_a).astype(np.float32)
        B = (b + off_b).astype(np.float32)

        # Each board its own tone, hue drift and, now and then, a pale
        # sapwood edge or a notably darker board.
        tone = self.uhash(f, 3) - 0.5
        hue = self.uhash(f, 5) - 0.5
        albedo = _shade(albedo, 1.04 + tone * 0.24 * self.var_f)
        albedo[..., 0] *= 1.0 + hue * 0.12 * self.var_f
        albedo[..., 2] *= 1.0 - hue * 0.14 * self.var_f
        dark_board = _smooth(0.8, 0.97, self.uhash(f, 7)) * self.var_f
        albedo = _mixc(albedo, self.second, dark_board * 0.38)
        sap_side = np.where(self.uhash(f, 9) > 0.5, f["v"], 1.0 - f["v"])
        sap = _smooth(0.7, 0.98, sap_side) \
            * _clip((self.uhash(f, 13) - 0.62) * 3.0) * self.var_f
        if not laid:
            # A sapwood edge on a solid repeat is a pale band that
            # stops dead at the texture seam, mid-model.
            sap = sap * 0.0
        albedo = _shade(albedo, 1.0 + sap * 0.18)

        # Knots first, because the grain has to flow around them.
        knot_body = np.zeros(self.shape, dtype=np.float32)
        knot_centre = np.zeros(self.shape, dtype=np.float32)
        knot_rings = np.zeros(self.shape, dtype=np.float32)
        push = np.zeros(self.shape, dtype=np.float32)
        for index, share in enumerate((1.25, 0.72)):
            present = _clip((knots_amount * share
                             - self.uhash(f, 31 + index * 17) * 0.95) * 3.0)
            if not np.any(present > 0.01):
                continue
            a0 = (0.1 + 0.8 * self.uhash(f, 37 + index * 17)) * f["L"]
            b0 = (0.18 + 0.64 * self.uhash(f, 41 + index * 17)) * f["W"]
            radius = (0.009 + 0.011 * self.uhash(f, 43 + index * 17)) \
                * (0.75 + 0.55 * knots_amount)
            d = np.sqrt(((a - a0) / 2.3) ** 2 + (b - b0) ** 2)
            influence = np.exp(-((d / (radius * 2.6)) ** 2)) * present
            push = push + (b - b0) / np.sqrt((b - b0) ** 2 + 0.00012) \
                * influence * 0.02
            knot_body = np.maximum(
                knot_body, _smooth(radius * 1.25, radius * 0.6, d) * present)
            knot_centre = np.maximum(
                knot_centre, _smooth(radius * 0.6, radius * 0.12, d) * present)
            knot_rings = np.maximum(
                knot_rings,
                (0.5 + 0.5 * np.sin(d / np.maximum(radius, 1e-5) * 11.0))
                * _smooth(radius * 1.6, radius * 0.4, d) * present)

        # Grain phase: straight grain, cathedral figure where the board was
        # cut through the middle of the tree, and the wobble real grain has.
        pith_b = (self.uhash(f, 53) - 0.5) * 1.1 * f["W"]
        pith_a = (self.uhash(f, 59) - 0.5) * f["L"]
        cathedral = np.sqrt((b - f["W"] / 2 - pith_b) ** 2
                            + ((a - f["L"] / 2 - pith_a) * 0.15) ** 2)
        fig_board = _clip(figure * (0.08 + 0.85 * self.uhash(f, 61)), 0.0, 0.72)
        if not laid:
            # Cathedral figure cannot tile: the pith is in one place,
            # so a solid repeat showed a hard seam through the middle
            # of the model in Blender (seam measured 4x the interior
            # change).  Solid wood is straight grain with ray figure;
            # boards and herringbone keep their cathedral boards.
            fig_board = fig_board * 0.0
        phase = _mix(b, cathedral, fig_board)
        warp = self.fbm(A, B, 2, 3, 3, "grainwarp") - 0.5
        fine_warp = self.noise(A, B, 7, 18, "grainfine") - 0.5
        phase = phase + warp * 0.02 + fine_warp * 0.0035 + push

        # Whole rings, so the pattern meets itself at the repeat, and
        # wide enough to survive a 512 texture: 114 rings over 2 m put
        # the latewood line under one pixel, and solid oak rendered
        # as faint chipboard in Blender.
        rings = float(round(np.clip(self.recipe_cm / 2.4, 40.0, 110.0)))
        t = (phase * rings + off_b * 17.0) % 1.0
        line_d = np.minimum(np.abs(t - 0.92), 1.0 - np.abs(t - 0.92))
        late = np.exp(-((line_d / 0.09) ** 2))
        grain = _clip(t ** 2.0 * 0.34 + late * 0.8)
        # Ring strength comes and goes along a board; a printed-looking
        # even stripe is the giveaway of fake wood.
        ring_gate = 0.72 + 0.55 * self.fbm(A, B, 2, 4, 2, "ringgate")
        strength = (0.18 + 0.82 * grain_lines) * self.struct_f
        albedo = _mixc(albedo, self.second,
                       _clip(grain * ring_gate * strength * 0.72))
        cloudy = self.fbm(A, B, 3, 5, 3, "woodcloud") - 0.5
        fibres = self.noise(A, (phase + off_b).astype(np.float32), 5, 230,
                            "woodfibre") - 0.5
        albedo = _shade(albedo, 1.0 + cloudy * 0.22 * self.var_f
                        + fibres * 0.15 * self.struct_f)
        # Medullary rays / shimmering figure across the grain.
        rays = _smooth(0.6, 0.88, self.noise(A, B, 30, 4, "woodrays")) \
            * figure
        albedo = _shade(albedo, 1.0 + rays * 0.14)
        # Open pores: short dark dashes sitting in the early wood.
        pore_noise = self.noise(A, (phase + off_b).astype(np.float32), 64, 270,
                                "woodpores")
        pores = _smooth(0.78, 0.94, pore_noise) * (1.0 - late * 0.6) \
            * self.val("pores", 0.35)
        albedo = _shade(albedo, 1.0 - pores * 0.18)

        knot_colour = np.clip(self.second * 0.62, 0, 1)
        albedo = _mixc(albedo, knot_colour,
                       _clip(knot_body * 0.75 + knot_rings * 0.35))
        albedo = _mixc(albedo, np.clip(self.second * 0.3, 0, 1), knot_centre)

        if "bamboo" in self.name:
            node_t = (a * 1.7 + off_a * 0.7) % 1.0
            node = np.exp(-((np.minimum(node_t, 1 - node_t) / 0.018) ** 2))
            albedo = _shade(albedo, 1.0 - node * 0.24)
            height = height + node * 0.12
        if "charred" in self.name:
            # Alligator cracking in the burnt surface.
            c1, c2, cell, _, _ = self.voronoi(self.x, self.y, 20, key="char")
            crack = _smooth(0.006, 0.0, c2 - c1)
            albedo = _shade(albedo, 1.0 + (cell - 0.5) * 0.3 - crack * 0.55)
            height = height + (cell - 0.5) * 0.08 - crack * 0.16

        height = 0.5 + (grain - 0.3) * 0.06 * self.struct_f \
            + fibres * 0.035 - pores * 0.1 + knot_body * 0.04 \
            - knot_centre * 0.12 + cloudy * 0.05 + height - 0.5
        rough = rough + pores * 0.14 + (0.5 - grain) * 0.06 - rays * 0.1 \
            + cloudy * 0.07 + knot_body * 0.08
        if laid:
            albedo, rough, height, _ = self.joints(
                albedo, rough, height, f, 0.0034, (0.2, 0.16, 0.12),
                rough_j=0.95, height_j=0.34, grain=0.2, bevel=0.004, ao=0.16)
        return albedo, rough, height, metal


    def _unit_coords(self, f):
        """Texture coordinates shuffled per unit, so veins and clouds do
        not run straight through a joint into the next slab."""
        if f is None:
            return self.x, self.y
        return ((self.x + self.uhash(f, 71)).astype(np.float32),
                (self.y + self.uhash(f, 73)).astype(np.float32))

    def _veins(self, X, Y, key="vein", freq=3, width=0.011):
        """Mineral veins: thin warped contours, strong and fine sets."""
        wx, wy = self.warp(key + "w", 3, 0.09, X, Y)
        # Stretched noise, so veins run somewhere rather than closing
        # into contour-map loops, and a gate so they come and go.
        main_n = self.fbm(wx, wy, freq, freq * 2 + 1, 4, key)
        gate = _clip((self.fbm(X, Y, 2, 2, 2, key + "g") - 0.26) * 2.4)
        main = np.exp(-(((main_n - 0.5) / width) ** 2)) * gate
        halo = np.exp(-(((main_n - 0.5) / (width * 4.5)) ** 2)) * gate
        fine_n = self.fbm(wx, wy, freq * 3, freq * 5, 3, key + "f")
        fine = np.exp(-(((fine_n - 0.5) / (width * 0.7)) ** 2)) \
            * (0.3 + 0.7 * self.fbm(X, Y, 4, 4, 2, key + "fg"))
        return _clip(main), _clip(halo), _clip(fine)

    def gen_stone(self, marble=False):
        albedo, rough, height, metal = self.start()
        f = self.layout_fields()
        X, Y = self._unit_coords(f)
        veins_amount = self.val("veins", 0.6 if marble else 0.25)
        crystals = self.val("crystals", 0.4)
        name = self.name
        albedo, cloudy = self.mottle(albedo, "stonecloud", 4,
                                     0.035 if marble else 0.12, X=X, Y=Y)
        # Mineral clouds at two more scales.
        mid = self.fbm(X, Y, 11, 11, 4, "stonemid") - 0.5
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 + cloudy * 0.8 + mid * 0.7)
                       * (0.09 if marble else 0.32) * self.var_f)
        albedo = _shade(albedo, 1.0 + mid * (0.05 if marble else 0.15)
                        * self.var_f)
        height = height + mid * (0.05 if marble else 0.14) * self.struct_f

        if any(w in name for w in ("sandstone", "travertine", "slate", "onyx")):
            # Sedimentary banding, wavy rather than ruled.
            wobble = (self.fbm(X, Y, 3, 3, 3, "bandwob") - 0.5) * 0.09
            freq = 26.0 if "slate" in name else 13.0 if "onyx" in name else 17.0
            band = np.sin((Y + wobble) * freq * _TAU)
            band = np.sign(band) * np.abs(band) ** 0.55
            share = 0.46 if "onyx" in name else 0.15
            albedo = _mixc(albedo, self.second,
                           _clip(0.5 + band * 0.5) * share * self.var_f)
            albedo = _shade(albedo, 1.0 + band * 0.06)
            height = height + band * (0.045 if "slate" in name else 0.03) \
                * self.struct_f
            if "slate" in name:
                cleft = self.streaks("slatecleft", 0.16) - 0.5
                albedo = _shade(albedo, 1.0 + cleft * 0.13 * self.struct_f)
                height = height + cleft * 0.07 * self.struct_f
                rough = rough + cleft * 0.1

        if "terrazzo" in name:
            # Stone chips set in cement.
            f1, f2, cell, _, _ = self.voronoi(X, Y, 30, key="terrazzo")
            chip = _smooth(0.003, 0.009, f2 - f1) * _smooth(0.12, 0.2, cell)
            tones = _flat(self.second, self.shape)
            tones = _shade(tones, 0.55 + cell * 1.1)
            tones[..., 0] *= 1.0 + _smooth(0.7, 0.9, cell) * 0.13
            tones[..., 2] *= 1.0 + _smooth(0.35, 0.15, cell) * 0.25
            albedo = _mixc(albedo, tones, chip * (0.35 + 0.65 * crystals))
            height = height + chip * 0.03
            rough = rough - chip * 0.08
        elif any(w in name for w in ("fieldstone", "river rock")) and f is None:
            # Rounded stones bedded together.
            f1, f2, cell, _, _ = self.voronoi(X, Y, 7, key="fieldstone",
                                              jitter=1.0)
            dome = _smooth(0.0, 0.05, f2 - f1)
            albedo = _shade(albedo, (0.78 + cell * 0.5) * (0.55 + dome * 0.45))
            albedo[..., 0] *= 1.0 + (cell - 0.5) * 0.14
            albedo = _mixc(albedo, (0.32, 0.29, 0.24), (1.0 - dome) * 0.85)
            height = 0.32 + dome * 0.34 + mid * 0.08
            rough = rough + (1.0 - dome) * 0.08
            # Crystal grain and the odd glint inside each stone, so
            # the Crystals control is real here too.
            crystal_grain = self.fbm(X, Y, 120, 120, 2, "rockcrystals") - 0.5
            glint = _smooth(0.93, 0.995, self.white("rockglint")) * dome
            albedo = _shade(albedo, 1.0 + crystal_grain * 0.24 * crystals
                            * dome + glint * 0.45 * crystals)
            height = height + crystal_grain * 0.05 * crystals * dome
            rough = rough - glint * 0.18 * crystals
        elif crystals > 0.02:
            cells = 70 if marble else 96
            f1, f2, cell, _, _ = self.voronoi(X, Y, cells, key="crystals")
            border = _smooth(0.004, 0.0, f2 - f1)
            dark = _smooth(0.38, 0.24, cell)
            light = _smooth(0.7, 0.84, cell)
            share = crystals * (0.16 if marble else 0.62) * self.struct_f
            albedo = _mixc(albedo, np.clip(self.second * 0.68, 0, 1),
                           dark * share)
            albedo = _mixc(albedo, np.clip(self.base * 1.22 + 0.1, 0, 1),
                           light * share * 0.8)
            albedo = _shade(albedo, 1.0 + (cell - 0.5) * 0.16 * share
                            - border * 0.12 * share)
            height = height + (cell - 0.5) * 0.05 * share - border * 0.03 * share
            rough = rough + (cell - 0.5) * 0.1 * share
            # A few crystals catch the light.
            glint = _smooth(0.93, 0.995, self.white("stoneglint")) * crystals
            albedo = _shade(albedo, 1.0 + glint * 0.5)
            rough = rough - glint * 0.2

        if veins_amount > 0.02:
            main, halo, fine = self._veins(
                X, Y, "marblevein" if marble else "stonevein",
                freq=3 if marble else 4,
                width=0.01 if marble else 0.014)
            if float(np.dot(self.base, [0.299, 0.587, 0.114])) < 0.34:
                vein_colour = np.clip(self.base * 0.4 + 0.52, 0, 1)
            else:
                vein_colour = np.clip(self.second * (0.5 if marble else 0.8), 0, 1)
            albedo = _mixc(albedo, vein_colour,
                           halo * veins_amount * (0.3 if marble else 0.18))
            albedo = _mixc(albedo, vein_colour,
                           _clip(main * 1.05 + fine * 0.55) * veins_amount
                           * (0.95 if marble else 0.7))
            height = height - main * 0.035 * veins_amount
            rough = rough + main * 0.05 * veins_amount

        # Grain, pores and the odd pit.
        grain = self.fbm(X, Y, 130, 130, 2, "stonegrain") - 0.5
        albedo = _shade(albedo, 1.0 + grain * (0.045 if marble else 0.2)
                        * self.struct_f)
        height = height + grain * (0.015 if marble else 0.07) * self.struct_f
        pores_amount = self.val("pores", 0.3)
        if "travertine" in name:
            holes, _ = self.blobs("travpores", 420 * pores_amount + 10,
                                  radius=(0.0015, 0.006), irregular=0.7,
                                  elong=(2.0, 5.0), soft=0.4, angle=0.0)
            pores = holes * (0.4 + 0.6 * pores_amount)
        else:
            pores = self.pore_set("stonepores", pores_amount * (0.4 if marble else 1.0),
                                  1600 if marble else 4600, 0.0016)
        albedo = _shade(albedo, 1.0 - pores * 0.45)
        height = height - pores * 0.18
        rough = rough + pores * 0.1 + cloudy * 0.05

        stains = self.stain_mask("stonestain", self.val("stains", 0.12))
        albedo = _mixc(albedo, (0.4, 0.36, 0.28), stains * 0.42)
        rough = _mix(rough, 0.92, stains * 0.5)
        if f is not None:
            albedo = _shade(albedo, 1.0 + (self.uhash(f, 79) - 0.5)
                            * 0.12 * self.var_f)
            albedo, rough, height, _ = self.joints(
                albedo, rough, height, f, 0.006 if marble else 0.009,
                (0.55, 0.53, 0.49) if marble else (0.48, 0.45, 0.4),
                rough_j=0.9, height_j=0.3, bevel=0.006, ao=0.18)
        return albedo, rough, height, metal

    def gen_marble(self):
        return self.gen_stone(marble=True)


    def gen_concrete(self):
        albedo, rough, height, metal = self.start()
        f = self.layout_fields()
        name = self.name
        aggregate = self.val("aggregate", 0.35)
        albedo, cloudy = self.mottle(albedo, "cementcloud", 4, 0.11, warm=0.18)
        # Cement paste: pale clouds, darker damp-looking patches, sand.
        mid = self.fbm(self.x, self.y, 13, 13, 4, "cementmid") - 0.5
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 + cloudy * 0.75 + mid * 0.6) * 0.36 * self.var_f)
        sand = self.fbm(self.x, self.y, 150, 150, 2, "cementsand") - 0.5
        albedo = _shade(albedo, 1.0 + sand * 0.16 * self.struct_f
                        + mid * 0.1)
        height = height + mid * 0.07 * self.struct_f + sand * 0.04 * self.struct_f
        # Trowel sweeps.
        trowel = self.fbm(self.x, self.y, 5, 16, 3, "trowel") - 0.5
        albedo = _shade(albedo, 1.0 + trowel * 0.09 * self.var_f)
        rough = rough + trowel * 0.09 + cloudy * 0.06
        height = height + trowel * 0.05
        if "stucco" in name or "render" in name:
            lumps = self.fbm(self.x, self.y, 46, 46, 3, "stucco") - 0.5
            albedo = _shade(albedo, 1.0 + lumps * 0.24 * self.struct_f)
            height = height + lumps * 0.24 * self.struct_f
        if "board formed" in name:
            # The timber formwork printed into the face.
            boards = self._staggered(7, 1, "formboards")
            grain = np.sin((boards["v"] * 9.0
                            + (self.fbm(self.x, self.y, 3, 9, 3, "formwarp")
                               - 0.5) * 1.6
                            + self.uhash(boards, 83) * 6.0) * _TAU)
            albedo = _shade(albedo, 1.0 + grain * 0.028
                            + (self.uhash(boards, 89) - 0.5) * 0.09)
            height = height + grain * 0.025 * self.struct_f
            albedo, rough, height, _ = self.joints(
                albedo, rough, height, boards, 0.0035, (0.36, 0.35, 0.32),
                height_j=0.36, bevel=0.004, ao=0.14)

        if aggregate > 0.02:
            # Grit first, then the stones themselves, each its own grey.
            grit = self.speckle("grit", 230, 0.6, 0.82) * aggregate
            albedo = _shade(albedo, 1.0 - grit * 0.22 + self.speckle(
                "gritl", 210, 0.66, 0.86) * aggregate * 0.18)
            stones, tone = self.blobs(
                "aggregate", 60 + 950 * aggregate,
                radius=(0.0035, 0.016 if aggregate > 0.6 else 0.009),
                irregular=0.55, elong=(1.0, 1.9), soft=0.3)
            stone_img = _flat((0.5, 0.48, 0.45), self.shape)
            stone_img = _shade(stone_img, 0.5 + tone * 1.05 + sand * 0.25)
            stone_img[..., 0] *= 1.0 + _smooth(0.72, 0.92, tone) * 0.12
            stone_img[..., 2] *= 1.0 + _smooth(0.3, 0.08, tone) * 0.18
            exposed = _clip(stones * (0.25 + 0.85 * aggregate))
            albedo = _mixc(albedo, stone_img, exposed)
            height = height + exposed * 0.07 * self.struct_f \
                - _clip(_blur(stones, 1) - stones) * 0.05
            rough = rough - exposed * 0.06

        # Air holes where the mix trapped bubbles, and bigger blowholes.
        pores_amount = self.val("pores", 0.4)
        pores = self.pore_set("concretepores", pores_amount, 4200, 0.0016)
        holes, _ = self.blobs("blowholes", 130 * pores_amount + 4,
                              radius=(0.002, 0.0075), irregular=0.35,
                              elong=(1.0, 1.35), soft=0.5)
        holes = holes * (0.3 + 0.7 * pores_amount)
        albedo = _shade(albedo, 1.0 - pores * 0.36 - holes * 0.52)
        height = height - pores * 0.13 - holes * 0.26
        rough = rough + pores * 0.07

        # White bloom, stains running down, and hairline cracks.
        bloom = _smooth(0.6, 0.8, self.fbm(self.x, self.y, 5, 5, 4, "bloom")) \
            * self.var_f
        albedo = _mixc(albedo, (0.84, 0.83, 0.79), bloom * 0.28)
        stains_amount = self.val("stains", 0.2)
        stains = self.stain_mask("concretestain", stains_amount)
        albedo = _mixc(albedo, (0.3, 0.28, 0.23), stains * 0.55)
        rough = _mix(rough, 0.95, stains * 0.5)
        cracks = self.lines("concretecrack", 3 + 15 * stains_amount,
                            spread=1.55, length=(0.06, 0.3), curve=0.4,
                            fade=0.5, strength=(0.25, 0.6))
        albedo = _shade(albedo, 1.0 - cracks * 0.36)
        height = height - cracks * 0.1

        chips_amount = self.val("chips", 0.12)
        spalls, tone = self.blobs("concretechips", 3 + 90 * chips_amount,
                                  radius=(0.004, 0.02), irregular=0.9,
                                  elong=(1.0, 2.0), soft=0.35)
        if np.any(spalls > 0):
            inner = _shade(_flat(np.clip(self.second * 0.9, 0, 1), self.shape),
                           0.8 + tone * 0.4 + sand * 0.5)
            albedo = _mixc(albedo, inner, spalls * 0.9)
            height = height - spalls * 0.2
            rough = _mix(rough, 0.97, spalls * 0.7)

        if f is not None:
            albedo = _shade(albedo, 1.0 + (self.uhash(f, 97) - 0.5)
                            * 0.13 * self.var_f)
            block = "block" in name or "bond" in self.layout.lower()
            albedo, rough, height, _ = self.joints(
                albedo, rough, height, f, 0.009 if block else 0.005,
                (0.5, 0.48, 0.44) if block else (0.24, 0.23, 0.21),
                rough_j=0.95, height_j=0.28 if block else 0.24,
                bevel=0.006, ao=0.2)
        return albedo, rough, height, metal


    def gen_brick(self):
        albedo, rough, height, metal = self.start()
        f = self.layout_fields()
        face = self.val("face_variation", 0.5)
        mortar = self.val("mortar", 0.55)
        handmade = any(w in self.name for w in ("handmade", "reclaimed"))
        a = (f["u"] * f["L"] + self.uhash(f, 101)).astype(np.float32)
        b = (f["v"] * f["W"] + self.uhash(f, 103)).astype(np.float32)

        # No two bricks fired alike: tone, hue, the odd burnt or pale one.
        spread = (0.15 + face * 0.95) * self.var_f
        tone = self.uhash(f, 107) - 0.5
        albedo = _shade(albedo, 1.06 + tone * 0.62 * spread)
        albedo = _mixc(albedo, self.second,
                       _clip(tone + 0.5) * 0.42 * spread)
        albedo[..., 0] *= 1.0 + (self.uhash(f, 109) - 0.5) * 0.2 * spread
        albedo[..., 2] *= 1.0 - (self.uhash(f, 113) - 0.5) * 0.22 * spread
        burnt = _smooth(0.86, 0.98, self.uhash(f, 127)) * _clip(face * 1.6)
        pale = _smooth(0.1, 0.02, self.uhash(f, 131)) * _clip(face * 1.4)
        albedo = _mixc(albedo, np.clip(self.second * 0.45, 0, 1), burnt * 0.8)
        albedo = _shade(albedo, 1.0 + pale * 0.28)
        # Kiln flash across each face and darker fired ends.
        flash = self.fbm(a, b, 5, 9, 3, "kiln") - 0.5
        ends = _smooth(0.16, 0.0, np.minimum(f["u"], 1.0 - f["u"]))
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 + flash * 1.3) * 0.26 * self.var_f
                       + ends * 0.14)
        # Wire-cut drag lines, sand in the clay, and a lumpy handmade face.
        drag = self.noise(a, b, 6, 210, "drag") - 0.5
        lumps = self.fbm(a, b, 26, 26, 3, "brickface") - 0.5
        sand = self.fine("bricksand", 190) - 0.5
        relief = 1.7 if handmade else 1.0
        albedo = _shade(albedo, 1.0 + drag * 0.13 * self.struct_f
                        + lumps * 0.26 * relief * self.struct_f
                        + sand * 0.22)
        albedo = _shade(albedo, 1.0 + self.speckle("bricklight", 240, 0.68, 0.88)
                        * 0.22 - self.speckle("brickdark", 220, 0.66, 0.86) * 0.2)
        height = 0.56 + lumps * 0.16 * relief * self.struct_f \
            + drag * 0.04 + sand * 0.05 \
            + (self.uhash(f, 137) - 0.5) * (0.1 if handmade else 0.045)
        rough = rough + lumps * 0.08 + flash * 0.06 + burnt * 0.05

        pores = self.pore_set("brickpores", 0.55, 5200, 0.0015)
        albedo = _shade(albedo, 1.0 - pores * 0.34)
        height = height - pores * 0.12
        chips_amount = self.val("chips", 0.15)
        chips, tone_c = self.blobs("brickchips", 4 + 170 * chips_amount,
                                   radius=(0.0025, 0.012), irregular=0.9,
                                   elong=(1.0, 2.2), soft=0.35)
        chips = chips * _smooth(0.0, 0.005, f["edge"])
        if np.any(chips > 0):
            # A chip shows the paler inside of the brick, or red clay under
            # paint.
            inside = (0.52, 0.27, 0.19) if "painted" in self.name else \
                tuple(np.clip(self.base * 1.18 + 0.07, 0, 1))
            albedo = _mixc(albedo, _shade(_flat(inside, self.shape),
                                          0.78 + tone_c * 0.4 + sand * 0.4),
                           chips * 0.92)
            height = height - chips * 0.22
            rough = _mix(rough, 0.97, chips * 0.7)
        # White salt bloom and weather stains.
        stains_amount = self.val("stains", 0.15)
        bloom = _smooth(0.62, 0.82, self.fbm(self.x, self.y, 6, 6, 4, "salt")) \
            * stains_amount
        albedo = _mixc(albedo, (0.82, 0.8, 0.75), bloom * 0.55)
        stains = self.stain_mask("brickstain", stains_amount)
        albedo = _mixc(albedo, (0.26, 0.23, 0.19), stains * 0.5)

        width = 0.0024 + 0.0052 * mortar
        albedo, rough, height, joint = self.joints(
            albedo, rough, height, f, width, (0.68, 0.64, 0.57),
            rough_j=0.96, height_j=0.3, grain=0.18, bevel=0.005, ao=0.22)
        # Stains sit in the mortar too, and harder.
        albedo = _mixc(albedo, (0.34, 0.31, 0.26), stains * joint * 0.55)
        return albedo, rough, height, metal

    def gen_tile(self):
        albedo, rough, height, metal = self.start()
        f = self.layout_fields()
        grout = self.val("grout", 0.45)
        glaze = self.val("glaze", 0.6)
        X, Y = self._unit_coords(f)
        handmade = "handmade" in self.name
        # Each tile a little different, more so when they are handmade.
        spread = (0.5 + (1.3 if handmade else 0.0)) * self.var_f
        albedo = _shade(albedo, 1.0 + (self.uhash(f, 139) - 0.5) * 0.14 * spread)
        albedo = _mixc(albedo, self.second,
                       self.uhash(f, 149) * 0.16 * spread)
        cloudy_n = self.fbm(X, Y, 5, 5, 3, "tilecloud") - 0.5
        mid = self.fbm(X, Y, 17, 17, 2, "tilemid") - 0.5
        # Glaze pools thicker and darker towards the edges and in the
        # low places; unglazed tile is clay and grit instead.
        pool = (1.0 - _clip(f["edge"] / 0.035)) ** 1.5
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 + cloudy_n * 1.1) * 0.3 * self.var_f
                       + pool * glaze * 0.42)
        albedo = _shade(albedo, 1.0 + mid * (0.08 + (1.0 - glaze) * 0.18)
                        * self.var_f)
        peel = self.orange_peel("glazepeel", 78)
        grain = self.fbm(self.x, self.y, 150, 150, 2, "tilegrain") - 0.5
        albedo = _shade(albedo, 1.0 + grain * (1.0 - glaze) * 0.26 * self.struct_f
                        + peel * glaze * 0.08 * self.struct_f)
        wobble = self.fbm(X, Y, 7, 7, 2, "tilewobble") - 0.5
        height = 0.58 + peel * 0.022 * glaze \
            + grain * 0.06 * (1.0 - glaze) * self.struct_f \
            + wobble * (0.13 if handmade else 0.025) * self.struct_f \
            + (self.uhash(f, 151) - 0.5) * (0.07 if handmade else 0.02) \
            - pool * 0.03
        rough = rough + peel * 0.09 * glaze * self.struct_f + cloudy_n * 0.07 \
            + grain * 0.08 * (1.0 - glaze) - pool * glaze * 0.05
        # Pinholes and grit in the body.
        pores = self.pore_set("tilepores", 0.1 + (1.0 - glaze) * 0.55,
                              3400, 0.0013)
        albedo = _shade(albedo, 1.0 - pores * 0.3)
        height = height - pores * 0.09

        if "patterned" in self.name:
            # A simple printed cement-tile motif, worn like the rest.
            du = np.abs(f["u"] - 0.5)
            dv = np.abs(f["v"] - 0.5)
            diamond = _smooth(0.34, 0.315, du + dv) - _smooth(0.2, 0.175, du + dv)
            ring = _smooth(0.13, 0.115, np.sqrt(du ** 2 + dv ** 2))
            corners = _smooth(0.2, 0.17, np.minimum(
                np.sqrt(f["u"] ** 2 + f["v"] ** 2),
                np.minimum(np.sqrt((1 - f["u"]) ** 2 + f["v"] ** 2),
                           np.minimum(np.sqrt(f["u"] ** 2 + (1 - f["v"]) ** 2),
                                      np.sqrt((1 - f["u"]) ** 2
                                              + (1 - f["v"]) ** 2)))))
            motif = _clip(diamond + ring + corners)
            albedo = _mixc(albedo, self.second,
                           motif * (0.88 - pores * 0.3 + cloudy_n * 0.2))

        crazing = self.val("crazing", 0.1)
        if crazing > 0.01:
            f1, f2, _, _, _ = self.voronoi(self.x, self.y, 17, key="crazing", jitter=1.0)
            cracks = _smooth(0.0022, 0.0, f2 - f1) * _clip(crazing * 1.5)
            albedo = _shade(albedo, 1.0 - cracks * 0.27)
            height = height - cracks * 0.07
            rough = rough + cracks * 0.12
        # Knocked edges and chips showing the clay body.
        chips, _ = self.blobs("tilechips", 3 + 60 * self.val("stains", 0.1)
                              + 40 * self.val("chips", 0.0),
                              radius=(0.002, 0.008), irregular=0.85,
                              elong=(1.0, 2.0), soft=0.3)
        chips = chips * (0.35 + pool)
        albedo = _mixc(albedo, (0.72, 0.66, 0.58), _clip(chips) * 0.85)
        height = height - _clip(chips) * 0.14

        stains = self.stain_mask("tilestain", self.val("stains", 0.1),
                                 drips=False)
        albedo = _mixc(albedo, (0.4, 0.37, 0.3), stains * 0.3)
        width = 0.002 + 0.006 * grout
        albedo, rough, height, joint = self.joints(
            albedo, rough, height, f, width, (0.74, 0.72, 0.68),
            rough_j=0.95, height_j=0.34, grain=0.13, bevel=0.005, ao=0.18)
        albedo = _mixc(albedo, (0.42, 0.4, 0.35), stains * joint * 0.7)
        return albedo, rough, height, metal


    def gen_fabric(self):
        albedo, rough, height, metal = self.start()
        weave = self.val("weave", 0.7)
        fibres_amount = self.val("fibres", 0.4)
        name = self.name
        albedo, cloudy = self.mottle(albedo, "clothcloud", 4, 0.1)
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 + cloudy * 0.7) * 0.22 * self.var_f)

        if "corduroy" in name:
            ribs = 34
            rib = 0.5 + 0.5 * np.sin(self.x * ribs * _TAU
                                      + (self.fbm(self.x, self.y, 3, 3, 2,
                                                  "ribwob") - 0.5) * 1.2)
            pile = self.fbm(self.x, self.y, 160, 60, 2, "cordpile") - 0.5
            albedo = _shade(albedo, 0.72 + rib * 0.4 * weave * self.struct_f
                            + pile * 0.22)
            height = 0.4 + rib * 0.3 * weave * self.struct_f + pile * 0.08
            rough = rough + (0.5 - rib) * 0.08
        else:
            if "carbon" in name:
                threads = 30
            elif "burlap" in name or "mesh" in name or "fibreglass" in name \
                    or "boucle" in name:
                threads = 46
            elif "carpet" in name:
                threads = 78
            elif "denim" in name or "silk" in name or "satin" in name:
                threads = 148
            else:
                threads = int(np.clip(self.recipe_cm * 2.3, 70, 138))
            tx = np.minimum(np.floor(self.x * threads).astype(np.int32), threads - 1)
            ty = np.minimum(np.floor(self.y * threads).astype(np.int32), threads - 1)
            fx = self.x * threads - tx
            fy = self.y * threads - ty
            twill = any(w in name for w in ("denim", "carbon", "tweed", "seat"))
            if twill:
                over = ((tx + ty) % 4) < 2
            else:
                over = ((tx + ty) % 2) == 0
            dome_x = np.sin(fx * math.pi)
            dome_y = np.sin(fy * math.pi)
            dome = np.where(over, dome_x, dome_y)
            # The thread underneath still shows in the gaps.
            under = np.where(over, dome_y, dome_x)
            relief = dome * 0.82 + under * 0.18
            warp_tone = _hash(tx, np.zeros_like(tx), 157, self.seed)
            weft_tone = _hash(np.zeros_like(ty), ty, 163, self.seed)
            thread_tone = np.where(over, warp_tone, weft_tone) - 0.5
            # Fibres running along whichever thread is on top.
            along_warp = self.noise(self.x, self.y, min(340, self.size), 18,
                                    "warpfibre") - 0.5
            along_weft = self.noise(self.x, self.y, 18, min(340, self.size),
                                    "weftfibre") - 0.5
            thread_fibre = np.where(over, along_warp, along_weft)
            slub = self.fbm(self.x, self.y, 7, 7, 3, "slub") - 0.5
            strength = weave * self.struct_f
            albedo = _shade(
                albedo,
                1.0 - strength * 0.19 + relief * strength * 0.22
                + thread_tone * 0.2 * self.var_f * (0.3 + weave)
                + thread_fibre * (0.34 if "carbon" in name else 0.2)
                * (0.25 + weave) + slub * 0.14 * self.var_f)
            if "denim" in name:
                # Pale weft showing through indigo warp.
                albedo = _mixc(albedo, (0.62, 0.66, 0.7),
                               np.where(over, 0.0, 0.42) * dome_y * weave)
                fade = _smooth(0.55, 0.8,
                               self.fbm(self.x, self.y, 3, 3, 4, "denimfade"))
                albedo = _mixc(albedo, (0.5, 0.58, 0.68), fade * 0.3 * self.var_f)
            if "tweed" in name or "boucle" in name:
                fleck = self.speckle("fleck", 200, 0.64, 0.86)
                albedo = _mixc(albedo, (0.72, 0.64, 0.5), fleck * 0.5)
                albedo = _mixc(albedo, (0.3, 0.24, 0.18),
                               self.speckle("fleckd", 180, 0.66, 0.88) * 0.5)
            if "mesh" in name:
                hole = _smooth(0.3, 0.16, np.maximum(dome_x, dome_y))
                albedo = _shade(albedo, 1.0 - hole * 0.72)
                height = height - hole * 0.3
            if "burlap" in name:
                gap = _smooth(0.34, 0.1, relief)
                albedo = _shade(albedo, 1.0 - gap * 0.45)
                height = height - gap * 0.16
            height = height + (relief - 0.55) * 0.26 * strength \
                + thread_fibre * 0.05
            rough = rough + (0.5 - relief) * 0.09 * weave + slub * 0.06
            if "carbon" in name:
                # Tow direction catches light differently.
                rough = rough + np.where(over, -0.07, 0.07) + thread_fibre * 0.12

        # Pile and loose fibres over the weave: velvet, felt and carpet
        # are nearly all this.
        pile = self.fbm(self.x, self.y, 120, 120, 3, "pile") - 0.5
        nap = self.fbm(self.x, self.y, 6, 6, 4, "nap") - 0.5
        albedo = _shade(albedo, 1.0 + pile * 0.24 * fibres_amount
                        + nap * 0.3 * fibres_amount * self.var_f)
        height = height + pile * 0.1 * fibres_amount
        rough = rough + pile * 0.07 + cloudy * 0.04
        if fibres_amount > 0.02:
            loose = self.lines("loosefibre", 2200 * fibres_amount, spread=1.55,
                               length=(0.006, 0.032), fade=0.5,
                               strength=(0.15, 0.7))
            dark = self.lines("loosefibred", 1200 * fibres_amount, spread=1.55,
                              length=(0.006, 0.028), fade=0.5,
                              strength=(0.15, 0.6))
            albedo = _shade(albedo, 1.0 + loose * 0.3 * fibres_amount
                            - dark * 0.22 * fibres_amount)
            height = height + loose * 0.05 * fibres_amount
        pilling = self.val("pilling", 0.12)
        if pilling > 0.01:
            balls, _ = self.blobs("pilling", 40 + 520 * pilling,
                                  radius=(0.0016, 0.0045), irregular=0.5,
                                  elong=(1.0, 1.4), soft=0.6)
            balls = balls * _clip(pilling * 2.4)
            albedo = _shade(albedo, 1.0 + balls * 0.34)
            height = height + balls * 0.14
            rough = rough + balls * 0.06
        stains = self.stain_mask("clothstain", self.val("stains", 0.12),
                                 drips=False)
        albedo = _mixc(albedo, (0.34, 0.3, 0.24), stains * 0.42)
        return albedo, rough, height, metal

    def gen_leather(self):
        albedo, rough, height, metal = self.start()
        name = self.name
        albedo, cloudy = self.mottle(albedo, "leathercloud", 4, 0.12)
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 + cloudy * 0.8) * 0.3 * self.var_f)
        if any(w in name for w in ("suede", "nubuck")):
            # Sanded nap, no grain cells, and the tone flips where it is
            # brushed the other way.
            nap = self.fbm(self.x, self.y, 7, 7, 4, "suedesweep") - 0.5
            fine = self.fbm(self.x, self.y, 170, 170, 2, "suede") - 0.5
            albedo = _shade(albedo, 1.0 + nap * 0.42 * self.var_f + fine * 0.2)
            height = 0.5 + fine * 0.06 * self.struct_f
            rough = rough + nap * 0.06
        else:
            cells = 9 if "crocodile" in name else 48 if "pebbled" in name else 92
            f1, f2, cell, _, _ = self.voronoi(self.x, self.y, cells,
                                              key="leathergrain", jitter=1.0)
            border = _smooth(0.012 if cells < 20 else 0.0035, 0.0, f2 - f1)
            dome = _clip(1.0 - f1 * cells * 1.05)
            patent = 0.35 if "patent" in name else 1.0
            # Gentle, for the same reason as brushed metal: full
            # contrast here rendered in Blender as reptile skin
            # rather than full-grain leather.
            albedo = _shade(
                albedo, 1.0 + ((cell - 0.5) * 0.12 + (dome - 0.45) * 0.09)
                * self.struct_f * patent - border * 0.11 * patent)
            albedo = _mixc(albedo, self.second, border * 0.22 * patent)
            height = 0.5 + ((dome - 0.45) * 0.07 + (cell - 0.5) * 0.03) \
                * self.struct_f * patent - border * 0.055 * patent
            rough = rough + border * 0.12 - dome * 0.06 + cloudy * 0.05
            if "crocodile" in name:
                f1b, f2b, _, _, _ = self.voronoi(self.x, self.y, 44,
                                                 key="crocgrain")
                fine_border = _smooth(0.004, 0.0, f2b - f1b)
                albedo = _shade(albedo, 1.0 - fine_border * 0.18)
                height = height - fine_border * 0.06
        # Hair pores.
        pores = self.pore_set("leatherpores", self.val("pores", 0.55),
                              6500, 0.0012)
        albedo = _shade(albedo, 1.0 - pores * 0.38)
        height = height - pores * 0.1
        # Creases: a few long soft folds and the fine wrinkles off them.
        creases = self.val("creases", 0.35)
        if creases > 0.01:
            folds = self.lines("folds", 6 + 30 * creases, spread=1.55,
                               length=(0.18, 0.65), width=0.0035, curve=0.7,
                               fade=0.45, strength=(0.4, 1.0))
            folds = _blur(folds, max(1, self.size // 256))
            wrinkles = self.lines("wrinkles", 60 + 320 * creases, spread=1.55,
                                  length=(0.02, 0.13), curve=0.8, fade=0.8,
                                  strength=(0.2, 0.8))
            mask = _clip(folds * 1.1 + wrinkles * 0.6) * _clip(creases * 1.7)
            albedo = _shade(albedo, 1.0 - mask * 0.26)
            height = height - mask * 0.18
            rough = rough + mask * 0.08
        scuffs = self.scuff_set("leatherscuff", self.val("scuffs", 0.18), 130)
        albedo = _mixc(albedo, np.clip(self.base * 1.35 + 0.1, 0, 1),
                       scuffs * 0.55)
        rough = rough + scuffs * 0.14
        height = height - scuffs * 0.04
        # Polished where hands go.
        shine = _smooth(0.56, 0.78, self.fbm(self.x, self.y, 3, 3, 4, "leathershine"))
        rough = rough - shine * 0.13 * self.var_f
        albedo = _shade(albedo, 1.0 - shine * 0.06)
        stains = self.stain_mask("leatherstain", self.val("stains", 0.12),
                                 drips=False)
        albedo = _mixc(albedo, np.clip(self.second * 0.7, 0, 1), stains * 0.5)
        return albedo, rough, height, metal


    def _mould_grain(self, key, cells):
        f1, f2, cell, _, _ = self.voronoi(self.x, self.y, cells, key=key,
                                          jitter=1.0)
        border = _smooth(0.0045, 0.0, f2 - f1)
        dome = _clip(1.0 - f1 * cells * 1.1)
        return dome, border, cell

    def gen_rubber(self):
        albedo, rough, height, metal = self.start()
        mould = self.val("mould_grain", 0.4)
        name = self.name
        albedo, cloudy = self.mottle(albedo, "rubbercloud", 4, 0.09, warm=0.1)
        fine = self.fbm(self.x, self.y, 180, 180, 2, "rubberfine") - 0.5
        if "foam" in name:
            f1, f2, cell, _, _ = self.voronoi(self.x, self.y, 38, key="foam")
            holes = _smooth(0.02, 0.006, f1) * _smooth(0.15, 0.3, cell)
            albedo = _shade(albedo, 1.0 + ((cell - 0.5) * 0.2
                                           - holes * 0.6 + fine * 0.16)
                            * self.struct_f + fine * 0.22 * mould)
            height = 0.54 + (-holes * 0.34 + fine * 0.05) * self.struct_f \
                + fine * 0.08 * mould
        elif "crumb" in name:
            granules, tone = self.blobs("crumb", 900, radius=(0.004, 0.013),
                                        irregular=0.8, elong=(1.0, 1.8),
                                        soft=0.35)
            img = _shade(_flat(self.second, self.shape), 0.45 + tone * 1.1)
            albedo = _mixc(albedo, img, granules * 0.9)
            albedo = _shade(albedo, 1.0 + fine * (0.18 + 0.25 * mould))
            height = 0.42 + granules * 0.24 * self.struct_f \
                + fine * (0.05 + 0.07 * mould)
        else:
            dome, border, cell = self._mould_grain("rubbergrain", 66)
            grain = (dome - 0.45) * 0.7 + (cell - 0.5) * 0.2
            albedo = _shade(albedo, 1.0 + grain * 0.2 * mould * self.struct_f
                            - border * 0.14 * mould + fine * 0.2 * self.struct_f)
            height = 0.5 + grain * 0.11 * mould * self.struct_f \
                - border * 0.05 * mould + fine * 0.05
            rough = rough + border * 0.05 + cloudy * 0.05
            if "grip" in name or "mat" in name:
                # Moulded stipple dots.
                stipple = self.dots("stipple", 2600, radius=0.0022)
                height = height + stipple * 0.13 * (0.3 + mould)
                albedo = _shade(albedo, 1.0 + stipple * 0.1)
        pores = self.pore_set("rubberpores", self.val("pores", 0.3), 4600, 0.0014)
        albedo = _shade(albedo, 1.0 - pores * 0.34)
        height = height - pores * 0.1
        # Grey bloom that rubber gets as it sits, and pale scuffs.
        bloom = _smooth(0.54, 0.8, self.fbm(self.x, self.y, 5, 5, 4, "rubberbloom"))
        albedo = _mixc(albedo, (0.46, 0.46, 0.45), bloom * 0.2 * self.var_f)
        scuffs = self.scuff_set("rubberscuff", self.val("scuffs", 0.25), 150)
        albedo = _mixc(albedo, (0.5, 0.49, 0.47), scuffs * 0.34)
        rough = rough + scuffs * 0.05 + pores * 0.05
        height = height - scuffs * 0.04
        stains = self.stain_mask("rubberstain", self.val("stains", 0.18),
                                 drips=False)
        albedo = _mixc(albedo, (0.3, 0.27, 0.22), stains * 0.4)
        rough = _mix(rough, 0.98, stains * 0.4)
        return albedo, rough, height, metal

    def gen_plastic(self):
        albedo, rough, height, metal = self.start()
        mould = self.val("mould_grain", 0.5)
        name = self.name
        albedo, cloudy = self.mottle(albedo, "plasticcloud", 4, 0.055, warm=0.12)
        if "foam" in name:
            f1, f2, cell, _, _ = self.voronoi(self.x, self.y, 30, key="beads")
            border = _smooth(0.006, 0.0, f2 - f1)
            dome = _clip(1.0 - f1 * 30)
            albedo = _shade(albedo, 1.0 + (cell - 0.5) * 0.14
                            + (dome - 0.4) * (0.12 + 0.1 * mould)
                            - border * (0.2 + 0.12 * mould))
            height = 0.5 + (dome - 0.4) * 0.2 * self.struct_f \
                - border * (0.12 + 0.08 * mould)
        else:
            # Dashboard grain: pebbled cells, finer and flatter than leather.
            dome, border, cell = self._mould_grain("plasticgrain", 72)
            micro = self.fbm(self.x, self.y, 170, 170, 2, "plasticmicro") - 0.5
            grain = (dome - 0.45) * 0.8 + (cell - 0.5) * 0.18
            albedo = _shade(albedo, 1.0 + grain * 0.17 * mould * self.struct_f
                            - border * 0.16 * mould + micro * 0.1)
            height = 0.5 + grain * 0.12 * mould * self.struct_f \
                - border * 0.06 * mould + micro * 0.035
            rough = rough + border * 0.07 * mould - dome * 0.04 * mould \
                + cloudy * 0.05
            # Flow lines from the mould filling.
            flow = self.fbm(self.x, self.y, 3, 22, 3, "flowlines") - 0.5
            albedo = _shade(albedo, 1.0 + flow * 0.06 * self.var_f)
            rough = rough + flow * 0.07
        scuffs = self.scuff_set("plasticscuff", self.val("scuffs", 0.15), 120)
        albedo = _mixc(albedo, np.clip(self.base * 1.5 + 0.14, 0, 1),
                       scuffs * 0.6)
        rough = rough + scuffs * 0.18
        height = height - scuffs * 0.05
        scratches = self.scratch_set("plasticscratch",
                                     self.val("scratches", 0.14), spread=1.2,
                                     count=150, length=(0.02, 0.24))
        albedo = _shade(albedo, 1.0 + scratches * 0.34)
        rough = rough + scratches * 0.16
        height = height - scratches * 0.08
        # Shiny where hands and knees polish it.
        polish = _smooth(0.56, 0.8, self.fbm(self.x, self.y, 3, 3, 4, "plasticshine"))
        rough = rough - polish * 0.14 * self.var_f
        stains = self.stain_mask("plasticstain", self.val("stains", 0.09),
                                 drips=False)
        albedo = _mixc(albedo, (0.36, 0.33, 0.28), stains * 0.32)
        return albedo, rough, height, metal

    def gen_glass(self):
        albedo, rough, height, metal = self.start()
        clarity = self.val("clarity", 0.85)
        tint = self.val("tint", 0.2)
        frosting = self.val("frosting", 0.0)
        # Tint strength around the colour's own grey, so the slider deepens
        # the glass rather than repainting it.
        grey = float(np.dot(self.base, [0.299, 0.587, 0.114]))
        coloured = np.clip(grey + (self.base - grey) * (0.5 + 0.85 * tint),
                           0, 1).astype(np.float32)
        albedo = _flat(coloured * (1.06 - 0.16 * tint), self.shape)
        cloudy = self.fbm(self.x, self.y, 4, 4, 4, "glasscloud") - 0.5
        albedo = _shade(albedo, 1.0 + cloudy * 0.07 * self.var_f)
        # Float glass is not perfectly even; there are slow waves in it.
        waves = self.fbm(self.x, self.y, 2, 9, 3, "glasswaves") - 0.5
        height = height + waves * 0.05 * self.struct_f
        rough = rough + cloudy * 0.03 + (1.0 - clarity) * 0.13
        albedo = _mixc(albedo, (0.88, 0.9, 0.89),
                       (1.0 - clarity) * 0.22 * (0.6 + cloudy))

        if "reeded" in self.name or "fluted" in self.name:
            flutes = 26
            rib = 0.5 + 0.5 * np.cos(self.x * flutes * _TAU)
            height = 0.36 + rib ** 0.8 * 0.36 * self.struct_f
            albedo = _shade(albedo, 0.92 + rib * 0.12)
            rough = rough + (0.5 - rib) * 0.06
        if frosting > 0.01 or clarity < 0.98:
            etch = self.fbm(self.x, self.y, 190, 190, 2, "etch") - 0.5
            patches = _smooth(0.34, 0.68,
                              self.fbm(self.x, self.y, 5, 5, 4, "frostpatch"))
            mask = _clip(frosting * (0.45 + patches * 0.75)
                         + (1.0 - clarity) * 0.25 * patches)
            albedo = _mixc(albedo, (0.86, 0.88, 0.87), mask * 0.72)
            albedo = _shade(albedo, 1.0 + etch * 0.14 * mask)
            rough = rough + mask * 0.3 + etch * 0.08 * mask
            height = height + etch * 0.07 * mask
        # Fingerprints and wiped smudges live mostly in roughness.
        smudge = _smooth(0.56, 0.8, self.fbm(self.x, self.y, 6, 6, 4, "smudge"))
        rough = rough + smudge * 0.1 * (0.35 + (1.0 - clarity))
        albedo = _shade(albedo, 1.0 - smudge * 0.035)
        scratches = self.scratch_set("glassscratch", self.val("scratches", 0.07),
                                     spread=1.3, count=120,
                                     length=(0.03, 0.3))
        albedo = _shade(albedo, 1.0 + scratches * 0.12)
        rough = rough + scratches * 0.26
        height = height - scratches * 0.05
        # A few seeds (tiny bubbles) in the glass.
        seeds = self.dots("glassseeds", 130, radius=0.0012)
        albedo = _shade(albedo, 1.0 + seeds * 0.18)
        rough = rough + seeds * 0.08
        return albedo, rough, height, metal


    def _pebbles(self, key, count, radius=(0.004, 0.014), pale=0.5):
        mask, tone = self.blobs(key, count, radius=radius, irregular=0.5,
                                elong=(1.0, 1.8), soft=0.38)
        img = _flat((0.52, 0.5, 0.46), self.shape)
        img = _shade(img, (0.45 + tone * 1.1) * (0.7 + pale * 0.6)
                     + (self.fine(key + "grain", 180) - 0.5) * 0.25)
        img[..., 0] *= 1.0 + _smooth(0.74, 0.94, tone) * 0.12
        img[..., 2] *= 1.0 + _smooth(0.28, 0.06, tone) * 0.2
        return mask, img

    def gen_ground(self):
        albedo, rough, height, metal = self.start()
        name = self.name
        stones = self.val("stones", 0.35)
        clumps = self.val("clumps", 0.6)
        moisture = self.val("moisture", 0.25)
        stains_amount = self.val("stains", 0.2)
        albedo, cloudy = self.mottle(albedo, "groundcloud", 4, 0.14)
        mid = self.fbm(self.x, self.y, 12, 12, 4, "groundmid") - 0.5
        fine = self.fbm(self.x, self.y, 160, 160, 2, "groundfine") - 0.5
        albedo = _mixc(albedo, self.second,
                       _clip(0.5 + cloudy * 0.8 + mid * 0.6) * 0.38 * self.var_f)
        height = height + mid * 0.16 * clumps * self.struct_f
        wet_share = 1.0

        if "snow" in name:
            mounds = self.fbm(self.x, self.y, 5, 5, 4, "snowmound") - 0.5
            crust = self.fbm(self.x, self.y, 46, 46, 3, "snowcrust") - 0.5
            albedo = _mixc(albedo, (0.72, 0.79, 0.88),
                           _clip(0.5 - mounds * 1.6) * 0.4 * self.var_f)
            albedo = _shade(albedo, 1.0 + crust * 0.1 + fine * 0.07)
            height = 0.5 + mounds * 0.34 * (0.4 + clumps) * self.struct_f \
                + crust * 0.1 * clumps + fine * 0.04
            glint = _smooth(0.94, 0.998, self.white("snowglint"))
            albedo = _shade(albedo, 1.0 + glint * 0.35)
            rough = rough - glint * 0.35 + crust * 0.08
            # Icy patches where it has melted and refrozen.
            ice = _smooth(0.58, 0.8, self.fbm(self.x, self.y, 4, 4, 4, "ice")) \
                * moisture
            albedo = _mixc(albedo, (0.78, 0.85, 0.92), ice * 0.6)
            rough = _mix(rough, 0.22, ice * 0.8)
            height = height - ice * 0.06
            grit = self.speckle("snowgrit", 200, 0.72, 0.9) * stains_amount
            albedo = _mixc(albedo, (0.36, 0.32, 0.27), grit * 0.7)
            wet_share = 0.25

        elif "grass" in name or "moss" in name:
            dry = "dry" in name
            # Soil and thatch showing between the plants.
            bare = _smooth(0.58, 0.8, self.fbm(self.x, self.y, 5, 5, 4, "bare"))
            albedo = _mixc(albedo, (0.34, 0.26, 0.16) if dry else (0.25, 0.2, 0.13),
                           bare * (0.65 if dry else 0.42) * self.var_f)
            if "moss" in name:
                f1, f2, cell, _, _ = self.voronoi(self.x, self.y, 16, key="moss")
                dome = _smooth(0.0, 0.045, f2 - f1)
                albedo = _shade(albedo, (0.72 + cell * 0.55) * (0.6 + dome * 0.4)
                                + fine * 0.2)
                albedo = _mixc(albedo, (0.42, 0.52, 0.2),
                               _smooth(0.7, 0.95, cell) * dome * 0.5)
                height = 0.36 + dome * 0.32 * (0.35 + clumps) * self.struct_f \
                    + fine * 0.08
            else:
                tufts = self.fbm(self.x, self.y, 22, 22, 3, "tufts") - 0.5
                height = 0.44 + tufts * 0.2 * (0.35 + clumps) * self.struct_f \
                    - bare * 0.1
                layers = (
                    (np.clip(self.second * 0.85, 0, 1), 2600, "blade1"),
                    (np.clip(self.base * 1.12, 0, 1), 2400, "blade2"),
                    (np.clip(self.base * np.array([1.35, 1.3, 0.75],
                                                  dtype=np.float32) + 0.06, 0, 1),
                     1500, "blade3"),
                )
                for colour, count, key in layers:
                    blades = self.lines(key, count * self.struct_f, spread=1.55,
                                        length=(0.012, 0.042), curve=0.55,
                                        fade=0.35, strength=(0.45, 1.0))
                    albedo = _mixc(albedo, colour,
                                   blades * (1.0 - bare * 0.55))
                    height = height + blades * 0.07
                if dry:
                    straw = self.lines("straw", 1400, spread=1.55,
                                       length=(0.02, 0.06), curve=0.4,
                                       fade=0.3, strength=(0.4, 1.0))
                    albedo = _mixc(albedo, (0.78, 0.68, 0.4), straw * 0.8)
                # Broadleaf weeds.
                weeds, tone = self.blobs("weeds", 130, radius=(0.004, 0.011),
                                         irregular=0.8, elong=(1.0, 1.7),
                                         soft=0.4)
                albedo = _mixc(albedo, _shade(
                    _flat((0.2, 0.34, 0.14) if not dry else (0.45, 0.42, 0.2),
                          self.shape), 0.7 + tone * 0.7),
                    weeds * 0.75 * (1.0 - bare * 0.4))
                height = height + weeds * 0.06
            wet_share = 0.45

        elif "sand" in name:
            warp = (self.fbm(self.x, self.y, 3, 3, 3, "ripplewarp") - 0.5) * 0.12
            ripple = np.sin((self.y * 0.92 + self.x * 0.38 + warp) * 15.0 * _TAU)
            ripple = np.sign(ripple) * np.abs(ripple) ** 0.7
            ripple = ripple * (0.3 + 0.7 * _smooth(
                0.38, 0.72, self.fbm(self.x, self.y, 3, 3, 2, "ripplegate")))
            albedo = _shade(albedo, 1.0 + ripple * 0.035 * self.struct_f
                            + fine * 0.2)
            # Individual grains: pale quartz, dark specks, shell bits.
            albedo = _shade(albedo, 1.0
                            + self.speckle("quartz", 260, 0.62, 0.85) * 0.2
                            - self.speckle("darkgrain", 240, 0.7, 0.9) * 0.26)
            shells = self.speckle("shells", 150, 0.78, 0.93)
            albedo = _mixc(albedo, (0.92, 0.87, 0.8), shells * 0.8)
            height = 0.5 + ripple * 0.06 * (0.3 + clumps) * self.struct_f \
                + mid * 0.12 * clumps + fine * 0.05 + shells * 0.04
            rough = rough + fine * 0.06

        elif "asphalt" in name or "tarmac" in name:
            # Binder, then the aggregate worn through it.
            albedo = _shade(albedo, 1.0 + fine * 0.24 * self.struct_f)
            stones_m, stones_img = self._pebbles(
                "asphaltstone", 240 + 900 * stones, radius=(0.0025, 0.0085),
                pale=0.62)
            exposed = _clip(stones_m * (0.3 + 0.85 * stones))
            albedo = _mixc(albedo, stones_img, exposed)
            albedo = _shade(albedo, 1.0
                            + self.speckle("asphaltgrit", 250, 0.64, 0.88) * 0.2)
            height = 0.47 + exposed * 0.13 * self.struct_f + fine * 0.07 \
                + mid * 0.08 * clumps
            pores = self.pore_set("asphaltpores", 0.6, 4200, 0.0015)
            albedo = _shade(albedo, 1.0 - pores * 0.3)
            height = height - pores * 0.1
            cracks = self.lines("asphaltcrack", 4 + 22 * stains_amount,
                                spread=1.55, length=(0.08, 0.36), curve=0.45,
                                fade=0.4, strength=(0.35, 0.8))
            albedo = _shade(albedo, 1.0 - cracks * 0.5)
            height = height - cracks * 0.12
            # Oil and tar patches, darker and shinier.
            oil = _smooth(0.6, 0.82, self.fbm(self.x, self.y, 4, 4, 4, "oil")) \
                * _clip(stains_amount * 2.0)
            albedo = _mixc(albedo, (0.07, 0.07, 0.08), oil * 0.75)
            rough = _mix(rough, 0.38, oil * 0.7)
            # A patched repair with a straight edge.
            patch = _smooth(0.6, 0.612, self.x) * _smooth(0.93, 0.918, self.x) \
                * _smooth(0.07, 0.082, self.y) * _smooth(0.36, 0.348, self.y)
            albedo = _shade(albedo, 1.0 - patch * 0.16 * self.var_f)
            height = height + patch * 0.025
            wet_share = 0.7

        elif "gravel" in name or "crushed" in name:
            crushed = "crushed" in name
            # Stones a few centimetres across at the recipe's real
            # size.  A fixed 40 cells over 2.5 m made 6 cm flat pale
            # polygons that rendered in Blender as mosaic tiling.
            cells = int(np.clip(round(self.recipe_cm / 3.2), 36, 90))
            f1, f2, cell, dx, dy = self.voronoi(self.x, self.y, cells,
                                                key="gravel", jitter=1.0)
            gap = 0.0018 + (1.0 - stones) * 0.008
            stone = _smooth(gap * 0.35, gap, f2 - f1)
            dome = _clip(1.0 - f1 * cells * 0.95)
            img = _flat((0.54, 0.52, 0.48), self.shape)
            img = _shade(img, 0.66 + cell * 0.58 + fine * 0.3
                         + (dx * 22.0 + dy * 14.0) * (0.5 if crushed else 0.18))
            img[..., 0] *= 1.0 + _smooth(0.76, 0.96, cell) * 0.13
            img[..., 2] *= 1.0 + _smooth(0.26, 0.05, cell) * 0.22
            albedo = _mixc(albedo, (0.3, 0.26, 0.2), 0.55)   # grit between
            albedo = _mixc(albedo, img, stone)
            albedo = _shade(albedo, 0.78 + dome * 0.34 * stone)
            height = 0.34 + stone * (0.14 + dome * 0.3) * self.struct_f \
                + (cell - 0.5) * 0.1 * stone + fine * 0.05 \
                + mid * 0.08 * clumps
            rough = rough + (cell - 0.5) * 0.08
            small, small_img = self._pebbles("gravelsmall", 420 * stones + 40,
                                             radius=(0.0025, 0.007))
            albedo = _mixc(albedo, small_img, small * 0.85)
            height = height + small * 0.08

        elif "mulch" in name:
            albedo = _mixc(albedo, np.clip(self.second * 0.8, 0, 1), 0.55)
            for colour, count, key in (
                    (np.clip(self.second, 0, 1), 1500, "chip1"),
                    (np.clip(self.base * 1.1, 0, 1), 1400, "chip2"),
                    (np.clip(self.base * np.array([1.4, 1.2, 0.9],
                                                  dtype=np.float32), 0, 1),
                     800, "chip3")):
                chips = self.lines(key, count * (0.4 + clumps), spread=1.55,
                                   length=(0.024, 0.075), width=0.0058,
                                   fade=0.12, strength=(0.55, 1.0))
                albedo = _mixc(albedo, colour, chips * 0.94)
                height = height + chips * 0.07
            albedo = _shade(albedo, 1.0 + fine * 0.2)
            height = height + mid * 0.12 * clumps

        elif "leaf" in name or "litter" in name:
            albedo = _mixc(albedo, np.clip(self.second * 0.75, 0, 1), 0.6)
            leaves, tone = self.blobs("leaves", 520 + 420 * clumps,
                                      radius=(0.008, 0.021), irregular=0.42,
                                      elong=(1.5, 2.5), soft=0.28)
            img = _flat(self.base, self.shape)
            img = _shade(img, 0.5 + tone * 1.15 + fine * 0.3)
            img[..., 0] *= 1.0 + _smooth(0.68, 0.95, tone) * 0.3
            img[..., 1] *= 1.0 + _smooth(0.3, 0.05, tone) * 0.3
            albedo = _mixc(albedo, img, leaves * 0.96)
            twigs = self.lines("twigs", 260, spread=1.55, length=(0.03, 0.14),
                               curve=0.5, fade=0.3, strength=(0.5, 1.0))
            albedo = _mixc(albedo, (0.28, 0.2, 0.13), twigs * 0.9)
            height = 0.4 + leaves * 0.2 * (0.4 + clumps) * self.struct_f \
                + twigs * 0.08 + mid * 0.08

        else:
            # Soil, clay, mud, dirt road: clods, crumbs and grit.
            f1, f2, cell, _, _ = self.voronoi(self.x, self.y, 19,
                                              key="clods", jitter=1.0)
            clod = _smooth(0.0, 0.04, f2 - f1)
            smooth_mud = 0.45 if "mud" in name else 1.0
            albedo = _shade(albedo, (0.8 + cell * 0.4 * self.var_f)
                            * (1.0 - (1.0 - clod) * 0.18 * clumps * smooth_mud)
                            + fine * 0.22 * smooth_mud)
            height = 0.42 + clod * 0.13 * clumps * smooth_mud * self.struct_f \
                + (cell - 0.5) * 0.07 * clumps + mid * 0.14 * clumps \
                + fine * 0.07 * smooth_mud
            crumbs, tone = self.blobs("crumbs", 220 + 560 * clumps,
                                      radius=(0.003, 0.011), irregular=0.85,
                                      elong=(1.0, 1.7), soft=0.45)
            albedo = _mixc(albedo, _shade(_flat(self.base, self.shape),
                                          0.6 + tone * 0.9 + fine * 0.3),
                           crumbs * 0.8 * smooth_mud)
            height = height + crumbs * 0.11 * clumps * smooth_mud
            albedo = _shade(albedo, 1.0
                            + self.speckle("soilgrit", 250, 0.68, 0.9) * 0.22
                            - self.speckle("soildark", 230, 0.66, 0.88) * 0.2)
            if "clay" in name or moisture < 0.35:
                # Drying cracks between the clods.
                crack = _smooth(0.005, 0.0, f2 - f1) \
                    * _clip((0.62 - moisture) * 2.0)
                albedo = _shade(albedo, 1.0 - crack * 0.45)
                height = height - crack * 0.14
            if "road" in name:
                tracks = self.streaks("roadtracks", 0.2, vertical=True) - 0.5
                albedo = _shade(albedo, 1.0 + tracks * 0.14)
                height = height + tracks * 0.05
            twigs = self.lines("soiltwigs", 130, spread=1.55,
                               length=(0.02, 0.1), curve=0.6, fade=0.4,
                               strength=(0.3, 0.8))
            albedo = _mixc(albedo, (0.36, 0.27, 0.17), twigs * 0.7)
            rough = rough + fine * 0.05

        # Loose stones belong on nearly all ground, in the amount asked for.
        if not any(w in name for w in ("gravel", "crushed", "asphalt")) \
                and stones > 0.015:
            mask, img = self._pebbles("groundstones", 8 + 420 * stones,
                                      radius=(0.0035, 0.015))
            albedo = _mixc(albedo, img, mask * _clip(0.35 + stones))
            height = height + mask * 0.15 * self.struct_f
            rough = _mix(rough, 0.88, mask * 0.5)

        stains = self.stain_mask("groundstain", stains_amount, drips=False)
        albedo = _mixc(albedo, np.clip(self.second * 0.72, 0, 1), stains * 0.45)
        # Damp ground is darker, richer and shinier, in patches first.
        damp = _smooth(0.72 - moisture * 0.45, 0.92 - moisture * 0.45,
                       self.fbm(self.x, self.y, 4, 4, 4, "damp"))
        wet = _clip((moisture - 0.28) * 1.15 + damp * moisture * 0.55)
        albedo = _shade(albedo, 1.0 - wet * 0.38 * wet_share
                        + max(0.28 - moisture, 0.0) * 0.22 * wet_share)
        rough = rough - wet * 0.3 * wet_share + cloudy * 0.04
        height = height - damp * moisture * 0.03
        return albedo, rough, height, metal


    # ----------------------------------------------------------------------
    # shared finishing: contrast, age, dirt, finish, depth, direction
    # ----------------------------------------------------------------------

    def finish_maps(self, albedo, rough, height, metal):
        contrast = self.val("contrast", 0.5)
        albedo = self.base + (albedo - self.base) * (0.55 + 0.9 * contrast)

        gx = np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)
        gy = np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)
        edges = _clip(np.sqrt(gx * gx + gy * gy) * 5.0)
        high = _clip((height - 0.53) * 3.4)
        low = _clip((0.52 - height) * 3.2)

        # Ground already is dirt and age, so the shared pass sits
        # lighter on it (and lightest on snow) instead of painting
        # brown blotches over a lawn.
        outdoor = 0.32 if "snow" in self.name else \
            0.5 if self.generator == "ground" else 1.0
        aging = self.val("aging", 0.08)
        if aging > 0.003:
            # Faded, yellowed and greyed, with slow stains.
            lum = (albedo @ np.array([0.299, 0.587, 0.114], dtype=np.float32))
            aged = lum[..., None] * np.array([1.09, 1.02, 0.86],
                                             dtype=np.float32) + 0.055
            patchy = 0.65 + 0.7 * self.fbm(self.x, self.y, 4, 4, 4, "agepatch")
            albedo = _mixc(albedo, aged, _clip(aging * 0.62 * patchy))
            stains = self.stain_mask("agestain", aging * 0.8)
            albedo = _mixc(albedo, (0.42, 0.35, 0.24), stains * 0.42)
            rough = rough + aging * 0.13 + stains * 0.05
            metal = metal * (1.0 - aging * 0.25)

        dirt = self.val("dirt", 0.08)
        if dirt > 0.003:
            n = self.fbm(self.x, self.y, 5, 5, 4, "dirt")
            detail = (self.fbm(self.x, self.y, 34, 34, 2, "dirtd") - 0.5) * 0.18
            blotch = _smooth(0.76 - dirt * 0.42, 0.92 - dirt * 0.42, n + detail)
            dust = _smooth(0.58, 0.86, self.fbm(self.x, self.y, 62, 62, 2,
                                                "dust")) * dirt * 0.4
            mask = _clip(blotch * _clip(dirt * 2.7) + dust + low * dirt * 0.35)
            soil = _shade(_flat((0.39, 0.31, 0.21), self.shape),
                          1.0 + (self.fine("dirtgrain", 180) - 0.5) * 0.5)
            mask = mask * outdoor
            albedo = _mixc(albedo, soil, mask * 0.82)
            rough = _mix(rough, 0.97, mask * 0.8)
            metal = metal * (1.0 - mask * 0.8)
            height = height + mask * 0.025

        grime = self.val("grime", 0.05)
        if grime > 0.003:
            patches = _smooth(0.56, 0.82,
                              self.fbm(self.x, self.y, 4, 4, 4, "grime"))
            streak = _smooth(0.62, 0.84,
                             self.fbm(self.x, self.y, 26, 2, 3, "grimestreak"))
            mask = _clip(grime * (low * 1.25 + edges * low * 0.7
                                  + patches * 0.55 + streak * 0.35))
            mask = mask * (0.55 + 0.45 * outdoor)
            albedo = _mixc(albedo, (0.09, 0.085, 0.075), mask * 0.88)
            rough = _mix(rough, 0.92, mask * 0.55)
            metal = metal * (1.0 - mask * 0.75)

        wear = self.val("wear", 0.12)
        if wear > 0.003:
            patches = _smooth(0.54, 0.8,
                              self.fbm(self.x, self.y, 3, 3, 4, "wear"))
            rubbed = self.scuff_set("wearmarks", wear * 0.8, 90)
            mask = _clip(wear * (high * 0.85 + edges * 0.75 + patches * 0.7)
                         + rubbed * wear * 0.8)
            pale = np.clip(self.base * 1.32 + 0.13, 0, 1)
            albedo = _mixc(albedo, pale, mask * 0.62)
            # Worn places polish up rather than just going pale.
            rough = _mix(rough, 0.4, mask * 0.55)
            height = _mix(height, 0.52, mask * 0.22)

        finish = self.val("finish", 0.35)
        polish = self.fbm(self.x, self.y, 3, 3, 3, "finishpolish") - 0.5
        rough = rough - (finish - 0.35) * (0.17 + polish * 0.09)
        height = 0.5 + (height - 0.5) * (1.0 - (finish - 0.35) * 0.16)

        depth = self.val("depth", 0.5)
        # The Blender bump strength carries depth too, so the map itself
        # is scaled gently rather than counting the same slider twice.
        height = 0.5 + (height - 0.5) * (0.42 + 0.95 * depth)
        return albedo, rough, height, metal

    def rotate(self, maps, degrees):
        """Turn every map together, bilinear, wrapping at the edges."""
        angle = math.radians(degrees)
        ca, sa = math.cos(angle), math.sin(angle)
        cx = self.x - 0.5
        cy = self.y - 0.5
        sx = ca * cx + sa * cy + 0.5
        sy = -sa * cx + ca * cy + 0.5
        px = sx * self.size - 0.5
        py = sy * self.size - 0.5
        x0 = np.floor(px)
        y0 = np.floor(py)
        tx = (px - x0).astype(np.float32)
        ty = (py - y0).astype(np.float32)
        i0 = x0.astype(np.int32) % self.size
        j0 = y0.astype(np.int32) % self.size
        i1 = (i0 + 1) % self.size
        j1 = (j0 + 1) % self.size
        out = {}
        for key, arr in maps.items():
            w_x = tx[..., None] if arr.ndim == 3 else tx
            w_y = ty[..., None] if arr.ndim == 3 else ty
            top = _mix(arr[j0, i0], arr[j0, i1], w_x)
            bot = _mix(arr[j1, i0], arr[j1, i1], w_x)
            out[key] = _mix(top, bot, w_y)
        return out


_GENERATORS = (
    "brushed_metal", "cast_metal", "machined_metal", "galvanized",
    "coated", "car_paint", "wood", "stone", "marble", "concrete",
    "brick", "tile", "fabric", "leather", "rubber", "plastic", "glass",
    "ground",
)

# Generators that lay their own units out.  Anything else given a layout
# gets honest panels, panes, mats or paving joints over its surface.
_OWN_LAYOUT = frozenset(("wood", "stone", "marble", "concrete", "brick",
                         "tile"))


def generate_maps(recipe, values, layout="Solid", size=512):
    """Generate albedo, roughness, height and metalness maps.

    ``recipe`` is a material recipe dict, ``values`` the wheel's current
    control values, ``layout`` a layout name such as "Herringbone", and
    ``size`` the square texture size in pixels.  Deterministic by seed,
    tileable as far as the pattern allows, numpy only.
    """
    if isinstance(size, (list, tuple)):
        size = size[0] if size else 512
    engine = _Engine(recipe, values, layout, size)
    name = engine.generator if engine.generator in _GENERATORS else "coated"
    albedo, rough, height, metal = getattr(engine, "gen_" + name)()

    if name not in _OWN_LAYOUT:
        f = engine.layout_fields()
        if f is not None:
            glass = name == "glass"
            albedo, rough, height, _ = engine.joints(
                albedo, rough, height, f, 0.009 if glass else 0.0055,
                (0.16, 0.17, 0.18) if glass else (0.2, 0.19, 0.18),
                rough_j=0.7 if glass else 0.92,
                height_j=0.62 if glass else 0.3, bevel=0.005, ao=0.18)

    albedo, rough, height, metal = engine.finish_maps(albedo, rough,
                                                       height, metal)
    maps = {
        "albedo": _clip(albedo).astype(np.float32),
        "roughness": _clip(rough, 0.02, 1.0).astype(np.float32),
        "height": _clip(height).astype(np.float32),
        "metalness": _clip(metal).astype(np.float32),
    }
    direction = engine._num("direction", 0.0)
    if 0.0 < abs(direction) < 1.0:
        direction *= 360.0          # a 0..1 slider rather than degrees
    if abs(direction % 360.0) > 0.01 and abs(direction % 360.0) < 359.99:
        maps = engine.rotate(maps, direction)
    return {key: np.ascontiguousarray(_clip(value), dtype=np.float32)
            for key, value in maps.items()}
