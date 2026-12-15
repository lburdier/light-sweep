# SPDX-License-Identifier: GPL-3.0-or-later
"""Light Sweep: a dark cyclorama, a softbox and sweeping light bars around any object, the car studio look, and a whole
camera sequence to film it: cuts, close-ups, whips, with the light timed to every shot. Studio Noir adds a mirror
floor, a white halo and lamps that stand where the camera needs them: outline, edge lines, rims, a veil of light.
One click, Geometry Nodes."""
import math

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty

from . import core, noir, shots

bl_info = {
    "name": "Light Sweep",
    "author": "Lucas Burdier",
    "version": (1, 1, 0),
    "blender": (4, 3, 0),
    "location": "View3D > Sidebar > Light Sweep, Object > Light Sweep, right-click menu",
    "description": "A car studio around any object in one click: black, red or white cyclo, Studio Noir presets (silhouette, edge lines, rims, veil), sweeping light bars, and a camera sequence. Geometry Nodes",
    "category": "Lighting",
}

SKIP = {'CAMERA', 'LIGHT', 'SPEAKER', 'LIGHT_PROBE'}
LOOK_ITEMS = (('BLACK', "Black Studio", "A black studio where one wall glows red and nothing moves: from the other sides the "
                                         "object stands in the dark"),
              ('RED', "Red Studio", "A red glow that stays behind the object whatever the camera does, drifting and breathing"),
              ('WHITE', "White Cyclo", "A white backdrop lit by the softbox, with the real shadow of the object"),
              ('NOIR', "Studio Noir", "Almost no colour: a mirror floor, a white halo behind the object, and lamps that stand "
                                      "where the camera needs them. Pick a preset under it"))
SEQUENCE_ITEMS = (('SHOWREEL', "Showreel", "Fourteen shots in fourteen seconds: profiles, quick close-ups, a slow push on the nose "
                                           "that whips into a travelling along the side, macros, a pull back"),
                  ('SHORT', "Short", "Six shots in eight seconds: profile, wheel, push on the nose, side, rear, profile"),
                  ('NOIR', "Noir", "Nine slow shots in twelve seconds, each with its own Studio Noir light: the outline in front of "
                                   "the halo, edge lines, a veil over the bonnet, rims, a bar along the profile"))


def target_in(context):
    obj = context.active_object
    if obj is None:
        return None
    target = core.target_of(obj)
    if target is None or target.type in SKIP:
        return None
    return target


class LIGHTSWEEP_OT_add(bpy.types.Operator):
    bl_idname = "light_sweep.add"
    bl_label = "Light Sweep"
    bl_description = "Put the active object in a dark cyclorama, under a softbox, with sweeping light bars"
    bl_options = {'REGISTER', 'UNDO'}

    look: EnumProperty(name="Look", items=LOOK_ITEMS, default='BLACK')
    light_only_target: BoolProperty(name="Light Only the Object", default=True,
                                    description="The softbox and the bars light the object and nothing else (Cycles light linking): the backdrop "
                                                "keeps its own red, and in the white look only the softbox lights it")
    world: BoolProperty(name="Black World", default=True, description="Use a black world: all the light comes from the studio")
    camera: BoolProperty(name="Camera if Missing", default=True, description="Add a low three-quarter camera when the scene has none")
    lens: FloatProperty(name="Camera Lens", default=100.0, min=10.0, max=600.0, subtype='DISTANCE_CAMERA', unit='CAMERA',
                        description="Focal length of the camera it adds: a long lens flattens the object and fills the frame with the backdrop")
    bloom: BoolProperty(name="Bloom", default=True, description="Add a soft bloom in the compositor, if the compositor is not used yet")
    cycles: BoolProperty(name="Use Cycles", default=True,
                         description="Switch the render engine to Cycles: the look relies on emissive lights and their reflections")
    mute: BoolProperty(name="Turn Off Other Lights", default=True,
                       description="Hide the other lights from the render (Remove turns them back on): they would wash the look out")
    standard: BoolProperty(name="Standard View Transform", default=True,
                           description="Switch colour management to Standard: AgX washes the red out to pink")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and target_in(context) is not None

    def execute(self, context):
        target = target_in(context)
        try:
            bars, _stage, size, bloom = core.create(context, target, self.light_only_target, self.world, self.camera, self.bloom, self.cycles,
                                                      self.standard, self.mute, self.lens)
        except ValueError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        noir.set_look(context, target, self.look)
        note = "" if bloom or not self.bloom else " (compositor already in use: no bloom added)"
        self.report({'INFO'}, f"Light Sweep on {target.name}, {size.y:.2f} long{note}")
        return {'FINISHED'}


class LIGHTSWEEP_OT_look(bpy.types.Operator):
    bl_idname = "light_sweep.look"
    bl_label = "Look"
    bl_description = "Switch the look of this object's studio: black studio, red studio, white cyclo or Studio Noir"
    bl_options = {'REGISTER', 'UNDO'}

    look: EnumProperty(name="Look", items=LOOK_ITEMS, default='BLACK')

    @classmethod
    def poll(cls, context):
        t = target_in(context)
        return t is not None and core.rigs_of(t)

    def execute(self, context):
        noir.set_look(context, target_in(context), self.look)
        return {'FINISHED'}


class LIGHTSWEEP_OT_noir(bpy.types.Operator):
    bl_idname = "light_sweep.noir"
    bl_label = "Studio Noir"
    bl_description = ("Light the object with a Studio Noir preset: a black outline in front of a halo, lines of light along its "
                      "edges, rims round it, a veil that wipes over it. The lamps stand round what the camera looks at and "
                      "follow it; neither the camera nor the mirror floor sees them")
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(name="Preset", items=noir.ITEMS, default='STUDIO')
    strength: FloatProperty(name="Strength", default=1.0, min=0.0, soft_max=4.0, description="Scales the lamps")
    halo: FloatProperty(name="Halo", default=1.0, min=0.0, soft_max=4.0, description="Scales the halo behind the object")
    side: EnumProperty(name="Side", items=noir.SIDES, default='BOTH')
    height: FloatProperty(name="Height", default=1.0, min=0.0, soft_max=3.0, description="Scales how high the lamps stand")
    frames: IntProperty(name="Glide Frames", default=36, min=2, soft_max=240,
                        description="Frames the lamps take to slide and come up, and the halo of Silhouette to grow: lower is faster")
    start: IntProperty(name="Start Frame", default=1, description="Frame where the glide starts")
    loop: BoolProperty(name="Loop", default=True, description="The glide starts again when it is over")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and target_in(context) is not None

    def invoke(self, context, _event):
        self.start = context.scene.frame_start
        return self.execute(context)

    def execute(self, context):
        try:
            noir.apply(context, target_in(context), self.preset, strength=self.strength, halo=self.halo, side=self.side,
                       height=self.height, frames=self.frames, start=self.start, loop=self.loop)
        except ValueError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        context.scene.frame_set(context.scene.frame_current)
        return {'FINISHED'}


class LIGHTSWEEP_OT_aim(bpy.types.Operator):
    bl_idname = "light_sweep.aim"
    bl_label = "Glow Behind"
    bl_description = "In a studio that stands still, put the glowing wall and the rim light behind the object, as the camera sees it now"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        t = target_in(context)
        return t is not None and context.scene.camera is not None and core.rigs_of(t)

    def execute(self, context):
        target = target_in(context)
        angle = core.far_angle(target, context.scene.camera)
        if angle is None:
            return {'CANCELLED'}
        core.set_angle(target, angle)
        return {'FINISHED'}


class LIGHTSWEEP_OT_shots(bpy.types.Operator):
    bl_idname = "light_sweep.shots"
    bl_label = "Camera Sequence"
    bl_description = ("Film the object with a whole edit, on a camera of its own: wide shots, close-ups and macros cut one after "
                      "the other, with whips into the cuts, and the light bars timed to cross what every shot shows")
    bl_options = {'REGISTER', 'UNDO'}

    sequence: EnumProperty(name="Sequence", items=SEQUENCE_ITEMS, default='SHOWREEL')
    start: IntProperty(name="Start Frame", default=1)
    speed: FloatProperty(name="Speed", default=1.0, min=0.1, soft_max=4.0, description="Over 1, every shot is shorter: a faster edit")
    flip_front: BoolProperty(name="Flip Front", default=False,
                             description="The shots are written for a nose on one end of the object: turn this on if they film its tail")
    flip_side: BoolProperty(name="Flip Side", default=False, description="Film the other side of the object")
    handheld: FloatProperty(name="Hand-held", default=0.5, min=0.0, soft_max=2.0, subtype='FACTOR', description="A slow shake of the aim")
    dof: BoolProperty(name="Depth of Field", default=True, description="Focus on what every shot aims at: the macros blur their background")
    motion_blur: BoolProperty(name="Motion Blur", default=True,
                              description="Turn motion blur on, the shutter opening on the frame: the whips streak into the cuts")
    lights: BoolProperty(name="Time the Lights", default=True,
                         description="Key the studio at every cut: a bar crosses what the shot shows, the softbox comes up on the push")
    set_range: BoolProperty(name="Set Frame Range", default=True, description="Set the frame range of the scene to the sequence")

    @classmethod
    def poll(cls, context):
        t = target_in(context)
        return context.mode == 'OBJECT' and t is not None and core.rigs_of(t)

    def invoke(self, context, _event):
        self.start = context.scene.frame_start
        return self.execute(context)

    def execute(self, context):
        try:
            if self.sequence == 'NOIR' and core.look_of(target_in(context)) != 'NOIR':
                noir.apply(context, target_in(context), 'STUDIO', start=self.start)   # its shots are lit by Studio Noir
            _cam, cuts = shots.build(context, target_in(context), self.sequence, self.start, self.speed, self.flip_front, self.flip_side,
                                     self.handheld, self.dof, self.motion_blur, self.lights, self.set_range)
        except ValueError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{len(cuts)} shots, frames {cuts[0][1]} to {cuts[-1][2]}")
        return {'FINISHED'}


class LIGHTSWEEP_OT_shots_clear(bpy.types.Operator):
    bl_idname = "light_sweep.shots_clear"
    bl_label = "Clear Sequence"
    bl_description = "Take the camera sequence away: its camera, its markers and the keys on the lights. The camera of before comes back"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        t = target_in(context)
        return context.mode == 'OBJECT' and t is not None and shots.camera_of(t) is not None

    def execute(self, context):
        shots.clear(context, target_in(context))
        context.scene.frame_set(context.scene.frame_current)
        return {'FINISHED'}


class LIGHTSWEEP_OT_camera_move(bpy.types.Operator):
    bl_idname = "light_sweep.camera_move"
    bl_label = "Camera Move"
    bl_description = ("Animate the scene camera round what it looks at: orbit, slide, push in, rise, with a hand-held drift "
                      "and depth of field. The framing it has now is the middle of the move")
    bl_options = {'REGISTER', 'UNDO'}

    orbit: FloatProperty(name="Orbit", default=math.radians(40.0), soft_min=-math.pi, soft_max=math.pi, subtype='ANGLE',
                         description="Angle the camera turns round what it looks at")
    slide: FloatProperty(name="Slide", default=0.0, soft_min=-3.0, soft_max=3.0,
                         description="Travelling sideways, in lengths of the object. Use it for close shots along a side")
    push: FloatProperty(name="Push In", default=0.8, min=0.05, max=20.0,
                        description="Distance at the end over distance at the start. Under 1 the camera moves in, over 1 it backs off")
    rise: FloatProperty(name="Rise", default=0.0, soft_min=-math.pi / 2, soft_max=math.pi / 2, subtype='ANGLE',
                        description="Angle the camera climbs over the move")
    start: IntProperty(name="Start Frame", default=1)
    duration: IntProperty(name="Duration", default=96, min=1, description="Frames from the start of the move to its end")
    linear: BoolProperty(name="Constant Speed", default=False, description="No soft start and stop: better for a shot that is cut")
    handheld: FloatProperty(name="Hand-held", default=0.3, min=0.0, soft_max=1.0, subtype='FACTOR', description="A slow drift of the aim")
    dof: BoolProperty(name="Depth of Field", default=True, description="Focus on what the camera looks at")
    fstop: FloatProperty(name="F-Stop", default=2.8, min=0.1, soft_max=22.0, description="Aperture: lower blurs the background more")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.scene.camera is not None and target_in(context) is not None

    def invoke(self, context, _event):
        self.start = context.scene.frame_start
        return self.execute(context)

    def execute(self, context):
        try:
            core.camera_move(context, target_in(context), self.orbit, self.slide, self.push, self.rise, self.start, self.duration,
                             self.handheld, self.linear, self.dof, self.fstop)
        except ValueError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        return {'FINISHED'}


class LIGHTSWEEP_OT_camera_stop(bpy.types.Operator):
    bl_idname = "light_sweep.camera_stop"
    bl_label = "Stop Camera"
    bl_description = "Take the camera move away: the camera goes back to where it stood"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return core.camera_pivot(context.scene.camera) is not None

    def execute(self, context):
        core.stop_camera(context.scene.camera)
        context.scene.frame_set(context.scene.frame_current)
        return {'FINISHED'}


class LIGHTSWEEP_OT_refit(bpy.types.Operator):
    bl_idname = "light_sweep.refit"
    bl_label = "Refit"
    bl_description = "Measure the object again (after scaling or editing it) and resize the studio to it"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        t = target_in(context)
        return context.mode == 'OBJECT' and t is not None and core.rigs_of(t)

    def execute(self, context):
        try:
            core.refit(context, target_in(context))
        except ValueError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        return {'FINISHED'}


class LIGHTSWEEP_OT_remove(bpy.types.Operator):
    bl_idname = "light_sweep.remove"
    bl_label = "Remove"
    bl_description = "Remove the studio of this object and turn back on the lights it turned off (a camera it made stays)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        t = target_in(context)
        return context.mode == 'OBJECT' and t is not None and core.rigs_of(t)

    def execute(self, context):
        target = target_in(context)
        shots.clear(context, target)
        core.remove(target)
        if context.view_layer.objects.get(target.name):
            context.view_layer.objects.active = target
        return {'FINISHED'}


STAGE_UI = (("Backdrop", None), ("Color", None), ("Paint", None), ("Wall Glow", None), ("Glow Size", None), ("Glow Falloff", None), ("Glow Height", None),
            ("Glow Offset", None), ("Floor Glow", None),
            ("Floor Glow Size", None), ("Contact Shadow", None), ("Roughness", "Floor Roughness"), ("Wall Roughness", None), ("Wall Sheen", None),
            ("Distance", None), ("Wall Height", None),
            ("Curve", None), ("Width", None), ("Front", None), ("Follow Camera", None), ("Angle", None), ("Camera", None))
MOTION_UI = (("Glow Motion", None), ("Swing", None), ("Swing Frames", None), ("Pulse", None), ("Fade In", None), ("Start Frame", "Fade In Start"),
             ("Grow", None))
NOIR_UI = (("Strength", None), ("Color", None), ("Follow Camera", None), ("Angle", None), ("Auto Focus", None), ("Focus", None))
CONTOUR_UI = (("Contour Left", "Left"), ("Contour Right", "Right"), ("Contour Strength", "Strength"), ("Contour Width", "Width"),
              ("Contour Size", "Size"), ("Contour Height", "Height"), ("Contour Spread", "Spread"), ("Contour Back", "Back"),
              ("Contour Glide", "Glide"))
EDGE_UI = (("Edge Left", "Left"), ("Edge Right", "Right"), ("Edge Top", "Top"), ("Edge Strength", "Strength"), ("Edge Thickness", "Thickness"),
           ("Edge Length", "Length"), ("Edge Height", "Height"), ("Edge Distance", "Distance"), ("Edge Turn", "Turn"), ("Edge Glide", "Glide"),
           ("Top Height", None), ("Top Glide", None))
VEIL_UI = (("Veil", None), ("Veil Strength", "Strength"), ("Veil Side", "Side"), ("Veil Size", "Size"), ("Veil Height", "Height"),
           ("Veil Back", "Back"), ("Veil Glide", "Glide"))
GLIDE_UI = (("Glide", None), ("Position", None), ("Start Frame", None), ("Duration", "Frames per Glide"), ("Loop", None), ("Rise", None))
RIM_UI = (("Rim", None), ("Rim Color", "Color"), ("Rim Strength", "Strength"), ("Follow Camera", None), ("Angle", None))
SOFTBOX_UI = (("Softbox", None), ("Softbox Strength", "Strength"), ("Softbox Width", "Width"), ("Softbox Length", "Length"),
              ("Softbox Height", "Height"), ("Color", None), ("Fade In", None), ("Start Frame", "Fade In Start"))
BARS_UI = (("Left Bar", None), ("Right Bar", None), ("Top Bar", None), ("Strength", None), ("Color", None), ("Position", None), ("Thickness", "Width"),
           ("Softness", None), ("Bar Length", None), ("Height", None), ("Side Distance", None))
SWEEP_UI = (("Sweep", None), ("Bars", None), ("Duration", "Frames per Sweep"), ("Start Frame", None), ("Reverse", None),
            ("Smooth", None), ("Overshoot", None))


def draw_inputs(layout, mod, names):
    group = mod.node_group
    for name, text in names:
        try:
            core.draw_input(layout, mod, core.input_id(group, name), text)
        except StopIteration:
            pass


class LIGHTSWEEP_PT_panel(bpy.types.Panel):
    bl_idname = "LIGHTSWEEP_PT_panel"
    bl_label = "Light Sweep"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Light Sweep"

    def draw(self, context):
        layout = self.layout
        target = target_in(context)
        row = layout.row()
        row.scale_y = 1.5
        row.operator("light_sweep.add", icon='LIGHT_AREA', text="Light Sweep" if not (target and core.rigs_of(target)) else "Rebuild")
        if target is None:
            layout.label(text="Select an object to light", icon='INFO')
            return
        rigs = core.rigs_of(target)
        if not rigs:
            layout.label(text=target.name, icon='OBJECT_DATA')
            return
        row = layout.row(align=True)
        row.operator("light_sweep.refit", icon='FULLSCREEN_ENTER')
        row.operator("light_sweep.remove", icon='X')
        look = core.look_of(target)
        grid = layout.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
        for key, text, _tip in LOOK_ITEMS:
            grid.operator("light_sweep.look", text=text, depress=look == key).look = key
        layout.operator("light_sweep.aim", icon='ORIENTATION_VIEW')
        box = layout.box()                                                   # the presets of Studio Noir
        box.label(text="Studio Noir", icon='LIGHT_SPOT')
        grid = box.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
        for key, text, _tip in noir.ITEMS:
            grid.operator("light_sweep.noir", text=text).preset = key
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("light_sweep.shots", icon='SEQUENCE')
        row.operator("light_sweep.shots_clear", icon='X', text="")
        row = layout.row(align=True)
        row.operator("light_sweep.camera_move", icon='VIEW_CAMERA')
        row.operator("light_sweep.camera_stop", icon='X', text="")
        layout.use_property_split = True
        layout.use_property_decorate = False
        stage, soft, bars = (core.part_modifier(target, part) for part in ("stage", "softbox", "bars"))
        lamps = core.part_modifier(target, "noir") if look == 'NOIR' else None  # the lamps of Studio Noir, when it is the look
        for mod, title, icon, names in ((lamps, "Noir Lamps", 'LIGHT_SPOT', NOIR_UI), (lamps, "Contour", 'MOD_OUTLINE', CONTOUR_UI),
                                        (lamps, "Edges", 'IPO_LINEAR', EDGE_UI), (lamps, "Veil", 'LIGHT_AREA', VEIL_UI),
                                        (lamps, "Glide", 'MOD_TIME', GLIDE_UI),
                                        (stage, "Backdrop", 'WORLD', STAGE_UI), (stage, "Glow Motion", 'MOD_WAVE', MOTION_UI),
                                        (soft, "Softbox", 'LIGHT_AREA', SOFTBOX_UI),
                                        (bars, "Bars", 'ALIGN_JUSTIFY', BARS_UI), (bars, "Sweep", 'MOD_TIME', SWEEP_UI),
                                        (bars, "Rim Light", 'LIGHT_SPOT', RIM_UI)):
            if mod:
                box = layout.box()
                box.label(text=title, icon=icon)
                draw_inputs(box.column(), mod, names)


def menu(self, _context):
    self.layout.separator()
    self.layout.operator("light_sweep.add", icon='LIGHT_AREA')


CLASSES = (LIGHTSWEEP_OT_add, LIGHTSWEEP_OT_look, LIGHTSWEEP_OT_noir, LIGHTSWEEP_OT_aim, LIGHTSWEEP_OT_shots, LIGHTSWEEP_OT_shots_clear, LIGHTSWEEP_OT_camera_move,
           LIGHTSWEEP_OT_camera_stop, LIGHTSWEEP_OT_refit,
           LIGHTSWEEP_OT_remove, LIGHTSWEEP_PT_panel)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_MT_object.append(menu)
    bpy.types.VIEW3D_MT_object_context_menu.append(menu)


def unregister():
    bpy.types.VIEW3D_MT_object_context_menu.remove(menu)
    bpy.types.VIEW3D_MT_object.remove(menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
