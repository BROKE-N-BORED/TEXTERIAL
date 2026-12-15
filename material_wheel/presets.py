"""Custom saved materials for TEXTERIAL.

Presets are plain JSON in the user's Blender configuration folder, so
they survive restarts, can be copied between machines by hand, and a
damaged file never stops the wheel from opening.
"""

import json
import os
import shutil
import time
import uuid

import bpy


def presets_dir():
    """Folder holding the user's saved materials (created on demand)."""
    base = bpy.utils.user_resource("CONFIG", create=True)
    folder = os.path.join(base, "material_wheel")
    os.makedirs(folder, exist_ok=True)
    return folder


def presets_path():
    return os.path.join(presets_dir(), "presets.json")


def photos_dir():
    """Folder holding the source photos of saved photo materials, in
    the user's Blender configuration beside the presets themselves,
    so a saved photo material never depends on the original file
    still being where it was."""
    folder = os.path.join(presets_dir(), "photos")
    os.makedirs(folder, exist_ok=True)
    return folder


def photo_path(stored_file):
    if not stored_file:
        return None
    return os.path.join(photos_dir(), os.path.basename(stored_file))


def load_presets():
    """Every saved material, oldest first. Tolerant of a bad file."""
    path = presets_path()
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        data = data.get("presets", [])
    if not isinstance(data, list):
        return []
    good = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if not item.get("name"):
            continue
        if item.get("source") == "photo":
            if not item.get("photo_file"):
                continue
        elif not item.get("material_id"):
            continue
        item.setdefault("id", uuid.uuid4().hex)
        item.setdefault("layout", "Solid")
        item.setdefault("values", {})
        # Quality and mapping are never invented for an entry that
        # lacks them; the wheel asks the user instead.
        item.setdefault("color", [0.6, 0.6, 0.6])
        good.append(item)
    return good


def _write(presets):
    path = presets_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"presets": presets}, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, path)


def save_preset(name, material_id, layout, values, quality, mapping,
                color, preset_id=None, wear=None, layers=None):
    """Create a saved material, or update one in place when preset_id
    names an existing entry. Returns the stored preset."""
    presets = load_presets()
    entry = {
        "id": preset_id or uuid.uuid4().hex,
        "name": (name or "").strip() or "My Material",
        "material_id": material_id,
        "layout": layout,
        "values": {str(k): float(v) for k, v in dict(values).items()},
        "quality": quality,
        "mapping": mapping,
        "color": [float(c) for c in list(color)[:3]],
        "saved": int(time.time()),
    }
    if wear:
        # Effects and dials only, never a model's baked masks: the
        # wear is re-measured on whatever model this lands on.
        entry["wear"] = wear
    if layers:
        entry["layers"] = layers
    for index, old in enumerate(presets):
        if old.get("id") == entry["id"]:
            presets[index] = entry
            _write(presets)
            return entry
    presets.append(entry)
    _write(presets)
    return entry


def _stack_files(data):
    """Every stored picture a saved stack owns."""
    files = []
    if isinstance(data, dict):
        for layer in data.get("layers") or []:
            if isinstance(layer, dict):
                for key in ("photo_file", "file"):
                    if layer.get(key):
                        files.append(layer[key])
                painted = layer.get("painted")
                if isinstance(painted, dict) and painted.get("file"):
                    files.append(painted["file"])
        weld = data.get("weld_paint")
        if isinstance(weld, dict) and weld.get("file"):
            files.append(weld["file"])
    return files


def _copy_stack(data):
    """A duplicated stack owns its own pictures, so deleting one
    saved material can never take another's layers with it."""
    data = json.loads(json.dumps(data))
    renamed = {}
    for stored in _stack_files(data):
        fresh = "layer-%s.png" % uuid.uuid4().hex
        try:
            shutil.copyfile(photo_path(stored), photo_path(fresh))
            renamed[stored] = fresh
        except OSError:
            pass
    text = json.dumps(data)
    for old, fresh in renamed.items():
        text = text.replace(old, fresh)
    return json.loads(text)


def duplicate_preset(preset_id):
    """Copy a saved material under a ' copy' name. Returns the copy,
    or None when the original is gone."""
    presets = load_presets()
    for old in presets:
        if old.get("id") == preset_id:
            names = {p.get("name") for p in presets}
            name = old["name"] + " copy"
            count = 2
            while name in names:
                name = "%s copy %d" % (old["name"], count)
                count += 1
            entry = dict(old)
            entry["id"] = uuid.uuid4().hex
            if old.get("source") == "photo" and old.get("photo_file"):
                original = photo_path(old["photo_file"])
                stored = entry["id"] + ".png"
                try:
                    shutil.copyfile(original, photo_path(stored))
                    entry["photo_file"] = stored
                except OSError:
                    return None
            entry["name"] = name
            entry["values"] = dict(old.get("values", {}))
            if old.get("wear"):
                entry["wear"] = json.loads(json.dumps(old["wear"]))
            if old.get("layers"):
                entry["layers"] = _copy_stack(old["layers"])
            entry["saved"] = int(time.time())
            presets.append(entry)
            _write(presets)
            return entry
    return None


def delete_preset(preset_id):
    presets = load_presets()
    kept = [p for p in presets if p.get("id") != preset_id]
    if len(kept) == len(presets):
        return False
    _write(kept)
    for old in presets:
        if old.get("id") == preset_id:
            owned = ([old["photo_file"]] if old.get("photo_file")
                     else []) + _stack_files(old.get("layers"))
            for stored in owned:
                try:
                    os.remove(photo_path(stored))
                except OSError:
                    pass
    return True


def save_photo_preset(name, photo, kind_id, tiling, values, quality,
                      mapping, color, preset_id=None, wear=None, layers=None):
    """Create or update a saved photo material.  The source photo
    itself is stored in the user configuration (see photos_dir), and
    the entry keeps the original filename, the user's kind and tiling
    choices, every control value, and the quality and fit chosen."""
    from . import photo as photo_module

    presets = load_presets()
    entry_id = preset_id or uuid.uuid4().hex
    stored = entry_id + ".png"
    photo_module.save_photo_png(photo, photo_path(stored))
    entry = {
        "id": entry_id,
        "name": (name or "").strip() or "My Photo Material",
        "source": "photo",
        "photo_file": stored,
        "photo_filename": photo["filename"],
        "photo_kind": kind_id,
        "tiling": tiling,
        "values": {str(k): float(v) for k, v in dict(values).items()},
        "quality": quality,
        "mapping": mapping,
        "color": [float(c) for c in list(color)[:3]],
        "saved": int(time.time()),
    }
    if wear:
        entry["wear"] = wear
    if layers:
        entry["layers"] = layers
    for index, old in enumerate(presets):
        if old.get("id") == entry_id:
            presets[index] = entry
            _write(presets)
            return entry
    presets.append(entry)
    _write(presets)
    return entry


def get_preset(preset_id):
    for preset in load_presets():
        if preset.get("id") == preset_id:
            return preset
    return None
