"""TEXTERIAL: an extensive radial material library for Blender.

One big button opens the wheel over the 3D view. Categories on the
inner ring, visual swatches and controls on the outer ring, the
current value in the centre, and the model changes live. Nothing is
selected by default, ever.

Works installed either way: as a Blender extension (see
blender_manifest.toml) or as a classic add-on folder in
scripts/addons, which is why bl_info is still here.
"""

import bpy

from . import wheel

bl_info = {
    "name": "TEXTERIAL",
    "author": "Broke n' Bored Studio",
    "version": (1, 3, 0),
    "blender": (5, 3, 0),
    "location": "3D View > Sidebar > TEXTERIAL",
    "description": ("Radial wheel of realistic materials with live "
                    "preview on the model"),
    "category": "Material",
}


class MATERIAL_WHEEL_PT_panel(bpy.types.Panel):
    bl_label = "TEXTERIAL"
    bl_idname = "MATERIAL_WHEEL_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "TEXTERIAL"

    def draw(self, context):
        layout = self.layout
        if wheel.STATE.paint_session:
            # The clear way back from Blender's Texture Paint.
            layout.label(text="Painting: %s"
                         % wheel.STATE.paint_target_name(), icon="BRUSH_DATA")
            row = layout.row()
            row.scale_y = 2.2
            row.operator("material_wheel.back_from_painting",
                         text="Back to TEXTERIAL", icon="MATERIAL")
            layout.operator("material_wheel.undo_paint",
                            text="Undo Last Stroke", icon="LOOP_BACK")
            column = layout.column(align=True)
            column.label(text="Paint on the model itself.")
            column.label(text="Ctrl+Z undoes a stroke too.")
            column.label(text="Your wheel settings are kept.")
            return
        row = layout.row()
        row.scale_y = 2.2
        row.operator("material_wheel.open", text="Open TEXTERIAL",
                     icon="MATERIAL")
        layout.separator()
        selected = [obj for obj in context.selected_objects
                    if obj.type == "MESH"]
        if selected:
            layout.label(text="Model: %s" % ", ".join(
                obj.name for obj in selected[:3])
                + ("..." if len(selected) > 3 else ""), icon="OBJECT_DATA")
        else:
            layout.label(text="Select a model, then open the wheel.",
                         icon="INFO")
        column = layout.column(align=True)
        column.label(text="Pick a material, and your quality")
        column.label(text="and fit on Quality. Nothing is")
        column.label(text="picked for you; the model then")
        column.label(text="changes as you go. Photo, on the")
        column.label(text="wheel, makes a material from")
        column.label(text="your own photo of a surface.")
        column.label(text="Wear, on the wheel, puts wear")
        column.label(text="where the model's own shape")
        column.label(text="says it belongs.")
        column.label(text="Layers stacks primer, paint,")
        column.label(text="clear layer, rust, dirt and")
        column.label(text="decals. Paint brushes dirt,")
        column.label(text="rust, wear and scratches on")
        column.label(text="the model by hand.")


def _view_menu(self, context):
    self.layout.separator()
    self.layout.operator("material_wheel.open",
                         text="TEXTERIAL", icon="MATERIAL")


CLASSES = (wheel.MATERIAL_WHEEL_OT_open,
           wheel.MATERIAL_WHEEL_OT_add_photo,
           wheel.MATERIAL_WHEEL_OT_back_from_painting,
           wheel.MATERIAL_WHEEL_OT_undo_paint, MATERIAL_WHEEL_PT_panel)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.VIEW3D_MT_view.append(_view_menu)


def unregister():
    bpy.types.VIEW3D_MT_view.remove(_view_menu)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
