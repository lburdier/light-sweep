# SPDX-License-Identifier: GPL-3.0-or-later
"""Light Sweep: the red-cyclorama car studio look around any object, in one click, with moving light. A floor that
curves up into a wall, lit red behind the object and fading to black around it. The red glow drifts from side to side
and breathes, and a red rim light above and behind the object follows it. In the black studio nothing of that moves:
one wall glows, and from the other sides the object stands in the dark. A big softbox above the object gives broad
white highlights, and soft white light bars sweep over it and along its sides, in a loop. The lights can come up from
black (a reveal), and Camera Move animates the camera round what it looks at.

Everything is Geometry Nodes. The add-on adds three mesh objects next to the target:
  <target> Sweep Lights  the softbox above the target. Invisible to the camera, it casts no shadow: only its light and
                         its reflections are seen. By default it is light-linked to the target, so the backdrop keeps
                         its own red; in the white look it also lights the backdrop, for the real shadow of the target.
  <target> Sweep Bars    the light bars, from the same node group, and the rim light: a coloured card above and
                         behind the target, as seen from the camera. The bars sweep with the scene frame. They are
                         light-linked to the target alone, in every look: on a backdrop they would leave patches.
  <target> Sweep Stage   the backdrop. It always turns its wall to the far side of the target, seen from the scene
                         camera, so the camera can move around: the red glow stays behind the target. Its red is
                         emission, worked out per pixel from the distance to the glow, with a soft contact shadow
                         under the target. It is invisible to diffuse light: it shows in reflections, it does not
                         flood the target red.
All three are parented to the target (they follow it) and work in a frame fitted to it: standing on the world floor under
it, Z up, turned to the smallest rectangle around its footprint, Y along its long side, with no scale. Every distance
is a share of the target's size, so one set of defaults works on a ring or a truck. Everything that moves reads the
scene frame: no keyframes."""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

LIGHTS_GROUP, STAGE_GROUP, GROUP_VERSION = "Light Sweep Lights", "Light Sweep Stage", 6
LIGHT_MATERIAL, BACKDROP_MATERIAL = "Light Sweep Light", "Light Sweep Backdrop"
COLLECTION, WORLD, COMPOSITING = "Light Sweep", "Light Sweep World", "Light Sweep Bloom"
RED = (1.0, 0.02, 0.025, 1.0)
TAG = "light_sweep_for"           # custom property on the objects the add-on makes: the name of their target
MUTED = "light_sweep_muted"       # on lights the add-on turned off for the render: the name of the target
PART = "light_sweep_part"         # on the three objects of a studio: "softbox", "bars" or "stage"
PIVOT = "light_sweep_pivot"       # on the empty a camera move hangs the camera on: the name of the target
REST = "light_sweep_rest"         # on that camera: what it was before the move (world matrix, depth of field)
SHOTS = "light_sweep_shots"       # on the camera of a camera sequence: the name of the target
BEFORE = "light_sweep_before"     # on a studio object: the inputs a camera sequence keyed, as they were before it


# ------------------------------------------------------------------ small compatibility helpers
def mod_inputs(mod):
    """Blender 5.3 exposes Geometry Nodes modifier inputs in mod.properties.inputs, older ones as custom properties."""
    return getattr(getattr(mod, "properties", None), "inputs", None)


def set_input(mod, identifier, value):
    inputs = mod_inputs(mod)
    if inputs is not None and hasattr(inputs, identifier):
        getattr(inputs, identifier).value = value
    else:
        mod[identifier] = value


def get_input(mod, identifier):
    inputs = mod_inputs(mod)
    if inputs is not None and hasattr(inputs, identifier):
        return getattr(inputs, identifier).value
    return mod[identifier]


def draw_input(layout, mod, identifier, text=None):
    inputs = mod_inputs(mod)
    if inputs is not None and hasattr(inputs, identifier):
        layout.prop(getattr(inputs, identifier), "value", text=text)
    else:
        layout.prop(mod, f'["{identifier}"]', text=text)


def input_id(group, name):
    return next(s.identifier for s in group.interface.items_tree if getattr(s, "in_out", None) == 'INPUT' and s.name == name)


def key_input(obj, mod, name, value, frame):
    """Sets the input `name` of the modifier and keys it at `frame`."""
    ident = input_id(mod.node_group, name)
    set_input(mod, ident, value)
    inputs = mod_inputs(mod)
    if inputs is not None and hasattr(inputs, ident):
        getattr(inputs, ident).keyframe_insert("value", frame=frame)
    else:
        obj.keyframe_insert(f'modifiers["{mod.name}"]["{ident}"]', frame=frame)


# ------------------------------------------------------------------ node group builder
class Builder:
    """A few shortcuts to write a Geometry Nodes group in Python."""

    def __init__(self, group):
        self.g, self.N, self.LK = group, group.nodes, group.links.new
        self.ids = {}
        self.gin = self.dims = None
        self.sections = []

    def socket(self, name, kind, value=None, low=None, high=None, subtype=None, tip=""):
        s = self.g.interface.new_socket(name, in_out='INPUT', socket_type=kind)
        if value is not None:
            s.default_value = value
        if low is not None:
            s.min_value, s.max_value = low, high
        if subtype:
            s.subtype = subtype
        s.description = tip
        self.ids[name] = s.identifier
        return s

    def IN(self, name):
        if self.gin is None:
            self.gin = self.N.new("NodeGroupInput")
        return next(s for s in self.gin.outputs if s.identifier == self.ids[name])

    def feed(self, sock, v):
        if v is None:
            return
        if isinstance(v, (int, float, bool, tuple)):
            sock.default_value = v
        else:
            self.LK(v, sock)

    def M(self, op, a, b=None, c=None, clamp=False):
        n = self.N.new("ShaderNodeMath")
        n.operation, n.use_clamp = op, clamp
        for i, v in enumerate((a, b, c)):
            self.feed(n.inputs[i], v)
        return n.outputs[0]

    def V(self, op, a, b=None, scale=None):
        n = self.N.new("ShaderNodeVectorMath")
        n.operation = op
        for i, v in enumerate((a, b)):
            self.feed(n.inputs[i], v)
        if scale is not None:
            self.feed(n.inputs["Scale"], scale)
        return n.outputs["Value"] if op in ('LENGTH', 'DISTANCE', 'DOT_PRODUCT') else n.outputs[0]

    def xyz(self, x=0.0, y=0.0, z=0.0):
        n = self.N.new("ShaderNodeCombineXYZ")
        for k, v in zip("XYZ", (x, y, z)):
            self.feed(n.inputs[k], v)
        return n.outputs[0]

    def split(self, v):
        n = self.N.new("ShaderNodeSeparateXYZ")
        self.LK(v, n.inputs[0])
        return n.outputs["X"], n.outputs["Y"], n.outputs["Z"]

    def ramp(self, v, a, b, y0=0.0, y1=1.0, mode='SMOOTHSTEP'):
        n = self.N.new("ShaderNodeMapRange")
        n.interpolation_type, n.clamp = mode, True
        self.LK(v, n.inputs["Value"])
        for k, x in (("From Min", a), ("From Max", b), ("To Min", y0), ("To Max", y1)):
            self.feed(n.inputs[k], x)
        return n.outputs["Result"]

    def mix(self, a, b, t):
        """a + (b - a) * t, for floats."""
        return self.M('ADD', a, self.M('MULTIPLY', self.M('SUBTRACT', b, a), t))

    def switch(self, kind, flag, off, on):
        n = self.N.new("GeometryNodeSwitch")
        n.input_type = kind
        self.feed(n.inputs["Switch"], flag)
        self.feed(n.inputs["False"], off)
        self.feed(n.inputs["True"], on)
        return n.outputs[0]

    def store(self, geo, name, kind, value, domain='POINT'):
        n = self.N.new("GeometryNodeStoreNamedAttribute")
        n.data_type, n.domain = kind, domain
        self.LK(geo, n.inputs["Geometry"])
        n.inputs["Name"].default_value = name
        self.feed(n.inputs["Value"], value)
        return n.outputs["Geometry"]

    def material(self, geo, mat):
        n = self.N.new("GeometryNodeSetMaterial")
        self.LK(geo, n.inputs["Geometry"])
        n.inputs["Material"].default_value = mat
        return n.outputs["Geometry"]

    def join(self, *geos):
        n = self.N.new("GeometryNodeJoinGeometry")
        for geo in reversed(geos):                                           # the multi-input socket stacks the last link on top
            self.LK(geo, n.inputs[0])
        return n.outputs[0]

    def transform(self, geo, translation=None, rotation=None):
        n = self.N.new("GeometryNodeTransform")
        self.LK(geo, n.inputs["Geometry"])
        self.feed(n.inputs["Translation"], translation)
        self.feed(n.inputs["Rotation"], rotation)
        return n.outputs["Geometry"]

    def set_position(self, geo, position):
        n = self.N.new("GeometryNodeSetPosition")
        self.LK(geo, n.inputs["Geometry"])
        self.LK(position, n.inputs["Position"])
        return n.outputs["Geometry"]

    def position(self):
        return self.N.new("GeometryNodeInputPosition").outputs[0]

    def clamp(self, v, lo, hi):
        return self.M('MINIMUM', self.M('MAXIMUM', v, lo), hi)

    def output(self, geo):
        out = self.N.new("NodeGroupOutput")
        self.LK(geo, out.inputs[0])
        self.layout()

    # ------------------------------------------------------------ the layout, for whoever opens the group
    def section(self, label, row, col, lit=False):
        """The nodes made from here on stand together in a frame with this label, at this cell of the layout. Each frame
        reads the inputs of the group from a node of its own. `lit`: it makes a light or a surface (a red frame)."""
        self.sections.append((label, row, col, lit, len(self.N)))
        self.gin = self.dims = None

    def size(self):
        """Width, length and height of the target, split from the Size input once in each frame."""
        if self.dims is None:
            self.dims = self.split(self.IN("Size"))
        return self.dims

    @staticmethod
    def tall(n):
        """About how tall the node is drawn, in the units of its location (its real size only exists once drawn)."""
        rows = sum(1 for s in n.outputs if s.enabled and not s.hide)
        for s in n.inputs:
            if s.enabled and not s.hide:
                rows += 4 if s.type in {'VECTOR', 'ROTATION'} and not s.is_linked and not s.hide_value else 1
        rows += {"ShaderNodeMath": 2, "ShaderNodeVectorMath": 1, "ShaderNodeMapRange": 3, "GeometryNodeSwitch": 1,
                 "GeometryNodeStoreNamedAttribute": 2, "GeometryNodeObjectInfo": 1,
                 "FunctionNodeAlignRotationToVector": 2}.get(n.bl_idname, 0)
        return 40.0 + 22.0 * rows

    def arrange(self, members, pitch=200.0, gap=24.0):
        """Places the nodes of one frame, its top left corner at (0, 0): in columns, each node just left of the first
        node it feeds and as near the height of those as the others leave room. Returns the width and the height."""
        if not members:
            return 0.0, 0.0
        for n in members:
            if n.bl_idname == "NodeGroupInput":
                for s in n.outputs:
                    s.hide = not s.is_linked                                 # only the inputs that this frame reads
        inside = {n.name for n in members}
        feeds = {n.name: [] for n in members}
        for l in self.g.links:
            if l.from_node.name in inside and l.to_node.name in inside:
                feeds[l.from_node.name].append(l.to_node.name)
        back = {}                                                            # columns, counted from the right

        def column(name):
            if name not in back:
                back[name] = 0
                back[name] = 1 + max((column(m) for m in feeds[name]), default=-1)
            return back[name]

        for n in members:
            column(n.name)
        last = max(back.values())
        columns = {}
        for n in members:
            if n.bl_idname == "NodeGroupInput":
                back[n.name] = last                                          # the inputs, on the left edge
            columns.setdefault(back[n.name], []).append(n)
        top, bottom = {}, {}
        for c in sorted(columns):
            wish = {}
            for n in columns[c]:
                ys = [(top[m] + bottom[m]) * 0.5 for m in feeds[n.name] if m in top]
                wish[n.name] = sum(ys) / len(ys) if ys else None
            y = None
            for n in sorted(columns[c], key=lambda n: -(wish[n.name] or 0.0)):
                h = self.tall(n)
                t = (0.0 if y is None else y) if wish[n.name] is None else wish[n.name] + h * 0.5
                t = t if y is None else min(t, y)
                top[n.name], bottom[n.name] = t, t - h
                y = t - h - gap
        roof = max(top.values())
        for n in members:
            n.location = ((last - back[n.name]) * pitch, top[n.name] - roof)
        return last * pitch + 140.0, roof - min(bottom.values())

    def layout(self):
        """The frames in a grid: what is worked out as numbers on the left, the geometry on the right."""
        nodes = list(self.N)
        marks = self.sections or [("", 0, 0, False, 0)]
        boxes = []
        for k, (label, row, col, lit, first) in enumerate(marks):
            members = nodes[first if k else 0:marks[k + 1][4] if k + 1 < len(marks) else len(nodes)]
            boxes.append((members, self.arrange(members), label, row, col, lit))
        wide, high = {}, {}
        for _members, (w, h), _label, row, col, _lit in boxes:
            wide[col], high[row] = max(wide.get(col, 0.0), w), max(high.get(row, 0.0), h)
        for members, _size, label, row, col, lit in boxes:
            x = sum(wide[c] + 200.0 for c in wide if c < col)
            y = -sum(high[r] + 240.0 for r in high if r < row)
            for n in members:
                n.location = (n.location.x + x, n.location.y + y)
            if label:
                frame = self.N.new("NodeFrame")
                frame.label, frame.label_size, frame.shrink = label, 64, True
                frame.use_custom_color, frame.color = True, ((0.2, 0.03, 0.03) if lit else (0.11, 0.11, 0.11))
                for n in members:
                    n.parent = frame


def new_group(name):
    old = bpy.data.node_groups.get(name)
    if old and old.get("light_sweep_version") == GROUP_VERSION:
        return None, old
    g = bpy.data.node_groups.new(name, "GeometryNodeTree")
    g["light_sweep_version"] = GROUP_VERSION
    g.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    g.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    return Builder(g), g


# ------------------------------------------------------------------ the lights: softbox and bars
def lights_group():
    b, g = new_group(LIGHTS_GROUP)
    if b is None:
        return g
    S = b.socket
    S("Size", 'NodeSocketVector', (2.0, 4.5, 1.3), tip="Width, length and height of the target, filled in by the add-on (Refit)")
    S("Softbox", 'NodeSocketBool', True, tip="A large soft light above the target: the broad highlights on its top")
    S("Softbox Strength", 'NodeSocketFloat', 3.0, 0.0, 100000.0, tip="Emission strength of the softbox, at its centre")
    S("Softbox Width", 'NodeSocketFloat', 2.0, 0.01, 100.0, tip="Width of the softbox, in target widths")
    S("Softbox Length", 'NodeSocketFloat', 1.0, 0.01, 100.0, tip="Length of the softbox, in target lengths")
    S("Softbox Height", 'NodeSocketFloat', 0.4, 0.0, 100.0, tip="Gap between the top of the target and the softbox, in target lengths")
    S("Top Bar", 'NodeSocketBool', True, tip="A thin bar across the target, above it: a line of light that runs over its top")
    S("Left Bar", 'NodeSocketBool', True, tip="A standing bar on the left: a line of light that runs along that side")
    S("Right Bar", 'NodeSocketBool', True, tip="A standing bar on the right: a line of light that runs along that side")
    S("Strength", 'NodeSocketFloat', 12.0, 0.0, 100000.0, tip="Emission strength of the bars, at their centre line")
    S("Color", 'NodeSocketColor', (1.0, 1.0, 1.0, 1.0), tip="Colour of the softbox and the bars")
    S("Thickness", 'NodeSocketFloat', 0.1, 0.001, 1.0, 'FACTOR', "Width of the bars, as a share of the target length")
    S("Softness", 'NodeSocketFloat', 0.85, 0.0, 1.0, 'FACTOR',
      "How much of the width of each bar is a soft edge. 0: a hard-edged bar. 1: it fades from its centre line")
    S("Bar Length", 'NodeSocketFloat', 1.0, 0.05, 10.0, tip="Length of the bars. 1: the top bar spans 1.8 widths, the side bars 1.25 heights")
    S("Height", 'NodeSocketFloat', 0.22, 0.0, 10.0, tip="Gap between the top of the target and the top bar, as a share of its length")
    S("Side Distance", 'NodeSocketFloat', 0.2, 0.0, 10.0, tip="Gap between the sides of the target and the side bars, as a share of its length")
    S("Position", 'NodeSocketFloat', 0.5, 0.0, 1.0, 'FACTOR', "Where the bars stand when they do not sweep: 0 at the front, 1 at the back")
    S("Sweep", 'NodeSocketBool', True, tip="The bars travel from one end of the target to the other, in a loop. Off: they stand at Position")
    S("Bars", 'NodeSocketInt', 1, 1, 16, tip="Bars in each sweep, evenly spaced in time")
    S("Start Frame", 'NodeSocketInt', 1, -100000, 100000, tip="Frame where the first sweep starts")
    S("Duration", 'NodeSocketInt', 40, 2, 100000, tip="Frames for one sweep, from one end to the other")
    S("Reverse", 'NodeSocketBool', False, tip="Sweep the other way")
    S("Smooth", 'NodeSocketFloat', 1.0, 0.0, 1.0, 'FACTOR', "0: constant speed. 1: the bars start and stop softly")
    S("Overshoot", 'NodeSocketFloat', 0.35, 0.0, 10.0, tip="How far past each end the bars start and stop, as a share of the length")
    S("Fade In", 'NodeSocketInt', 0, 0, 100000,
      tip="Frames for the softbox to come up from black, from the start frame. 0: always on. The bars keep sweeping in the dark: a reveal")
    S("Rim", 'NodeSocketBool', True,
      tip="A coloured light above and behind the target, as seen from the camera: a line of colour along its top edges")
    S("Rim Color", 'NodeSocketColor', RED)
    S("Rim Strength", 'NodeSocketFloat', 2.0, 0.0, 100000.0)
    S("Camera", 'NodeSocketObject', tip="The rim light stands on the far side of the target, as seen from this camera")
    S("Follow Camera", 'NodeSocketBool', True,
      tip="The rim light turns round the target to stay behind it as the camera moves. Off: it stands still, at Angle")
    S("Angle", 'NodeSocketFloat', 0.0, -1000.0, 1000.0, 'ANGLE', "Where the rim light stands round the target when it does not follow the camera")

    b.section("Time", 0, 0)
    clock = b.N.new("GeometryNodeInputSceneTime").outputs["Frame"]
    since = b.M('SUBTRACT', clock, b.IN("Start Frame"))
    rise = b.mix(1.0, b.ramp(b.M('DIVIDE', since, b.M('MAXIMUM', b.IN("Fade In"), 1.0)), 0.0, 1.0),
                 b.M('GREATER_THAN', b.IN("Fade In"), 0.5))

    # the softbox: a plane above the target, its edges fading in the material (attribute ls_uv, -1 to 1 across it)
    b.section("Softbox", 0, 1, lit=True)
    W, L, H = b.size()
    sx, sy = b.M('MULTIPLY', W, b.IN("Softbox Width")), b.M('MULTIPLY', L, b.IN("Softbox Length"))
    panel = b.N.new("GeometryNodeMeshGrid")
    b.LK(sx, panel.inputs["Size X"])
    b.LK(sy, panel.inputs["Size Y"])
    panel.inputs["Vertices X"].default_value = panel.inputs["Vertices Y"].default_value = 2
    soft = b.store(panel.outputs["Mesh"], "ls_uv", 'FLOAT_VECTOR',
                   b.V('DIVIDE', b.position(), b.xyz(b.M('MULTIPLY', sx, 0.5), b.M('MULTIPLY', sy, 0.5), 1.0)))
    soft = b.store(soft, "ls_edge", 'FLOAT_VECTOR', (0.45, 0.45, 0.0))
    soft = b.store(soft, "ls_strength", 'FLOAT', b.M('MULTIPLY', b.IN("Softbox Strength"), rise))
    soft = b.transform(soft, b.xyz(0.0, 0.0, b.M('ADD', H, b.M('MULTIPLY', b.IN("Softbox Height"), L))))
    soft = b.switch('GEOMETRY', b.IN("Softbox"), None, soft)

    # the bars: still at Position, or sweeping with the scene frame
    b.section("Bar setup", 1, 0)
    W, L, H = b.size()
    t = b.M('MULTIPLY', b.IN("Thickness"), L)
    top_z = b.M('ADD', H, b.M('MULTIPLY', b.IN("Height"), L))
    passes = b.M('DIVIDE', since, b.M('MAXIMUM', b.IN("Duration"), 1.0))
    edges = b.xyz(0.6, b.M('SUBTRACT', 1.0, b.IN("Softness")), 0.0)             # where the fade starts: along the bar, across it
    reach = b.M('ADD', b.M('MULTIPLY', L, 0.5), b.M('MULTIPLY', b.IN("Overshoot"), L))
    start = b.M('MULTIPLY', reach, -1.0)
    top_len = b.M('MULTIPLY', b.M('MULTIPLY', W, 1.8), b.IN("Bar Length"))
    side_x = b.M('ADD', b.M('MULTIPLY', W, 0.5), b.M('MULTIPLY', b.IN("Side Distance"), L))
    left_x = b.M('MULTIPLY', side_x, -1.0)
    side_h = b.M('MULTIPLY', b.M('MULTIPLY', H, 1.25), b.IN("Bar Length"))
    side_z = b.M('ADD', b.M('MULTIPLY', H, 0.08), b.M('MULTIPLY', side_h, 0.5))   # its foot just off the floor

    def bar(name, row, offset, position_of, length, rotation):
        """Points that each carry one bar: where they are on their run, how bright, then a card on each, turned to the target.
        The card fades at its edges in the material (ls_uv: -1 to 1 along it and across it, ls_edge: where the fade starts)."""
        b.section(name, row, 1, lit=True)
        sweeping, still = b.IN("Sweep"), b.IN("Position")
        index = b.N.new("GeometryNodeInputIndex").outputs[0]
        phase = b.M('FRACT', b.M('ADD', b.M('ADD', passes, b.M('DIVIDE', index, b.IN("Bars"))), offset))
        eased = b.mix(phase, b.ramp(phase, 0.0, 1.0, mode='SMOOTHERSTEP'), b.IN("Smooth"))
        u = b.switch('FLOAT', sweeping, still, b.mix(eased, b.M('SUBTRACT', 1.0, eased), b.IN("Reverse")))
        fade = b.switch('FLOAT', sweeping, 1.0, b.M('MULTIPLY', b.ramp(phase, 0.0, 0.14), b.ramp(phase, 1.0, 0.86)))   # no jump when a bar wraps round
        pts = b.N.new("GeometryNodePoints")
        b.LK(b.switch('INT', sweeping, 1, b.IN("Bars")), pts.inputs["Count"])
        b.LK(position_of(u), pts.inputs["Position"])
        geo = b.store(pts.outputs[0], "ls_strength", 'FLOAT', b.M('MULTIPLY', b.IN("Strength"), fade))
        card = b.N.new("GeometryNodeMeshGrid")
        b.LK(length, card.inputs["Size X"])
        b.LK(t, card.inputs["Size Y"])
        card.inputs["Vertices X"].default_value = card.inputs["Vertices Y"].default_value = 2
        mesh = b.store(card.outputs["Mesh"], "ls_uv", 'FLOAT_VECTOR',
                       b.V('DIVIDE', b.position(), b.xyz(b.M('MULTIPLY', length, 0.5), b.M('MULTIPLY', t, 0.5), 1.0)))
        mesh = b.store(mesh, "ls_edge", 'FLOAT_VECTOR', edges)
        inst = b.N.new("GeometryNodeInstanceOnPoints")
        b.LK(geo, inst.inputs["Points"])
        b.LK(b.IN(name), inst.inputs["Selection"])                           # the input that switches it has its name
        b.LK(mesh, inst.inputs["Instance"])
        inst.inputs["Rotation"].default_value = rotation
        return inst.outputs[0]

    along = lambda u: b.mix(start, reach, u)
    upright = (0.0, -math.pi / 2, 0.0)                                       # standing up, its face to the target
    top = bar("Top Bar", 1, 0.0, lambda u: b.xyz(0.0, along(u), top_z), top_len, (0.0, 0.0, 0.0))
    left = bar("Left Bar", 2, 0.5, lambda u: b.xyz(left_x, along(u), side_z), side_h, upright)
    right = bar("Right Bar", 3, 0.5, lambda u: b.xyz(side_x, along(u), side_z), side_h, upright)

    # the far side of the target, as seen from the camera
    b.section("Camera side", 4, 0)
    W, L, H = b.size()
    cam = b.N.new("GeometryNodeObjectInfo")
    cam.transform_space = 'RELATIVE'
    b.LK(b.IN("Camera"), cam.inputs["Object"])
    ax, ay, _ = b.split(b.V('SUBTRACT', b.xyz(0.0, 0.0, b.M('MULTIPLY', H, 0.5)), cam.outputs["Location"]))
    facing = b.N.new("FunctionNodeAlignRotationToVector")
    facing.axis, facing.pivot_axis = 'Y', 'Z'
    b.LK(b.switch('VECTOR', b.IN("Follow Camera"), b.xyz(b.M('SINE', b.IN("Angle")), b.M('COSINE', b.IN("Angle")), 0.0),
                  b.V('NORMALIZE', b.xyz(ax, b.M('ADD', ay, 1e-5), 0.0))), facing.inputs["Vector"])

    # the rim light: a card above and behind the target, turned to it, on the far side from the camera
    b.section("Rim Light", 4, 1, lit=True)
    W, L, H = b.size()
    card = b.N.new("GeometryNodeMeshGrid")
    rx, ry = b.M('MULTIPLY', W, 1.6), b.M('MULTIPLY', L, 0.35)
    b.LK(rx, card.inputs["Size X"])
    b.LK(ry, card.inputs["Size Y"])
    card.inputs["Vertices X"].default_value = card.inputs["Vertices Y"].default_value = 2
    rim = b.store(card.outputs["Mesh"], "ls_uv", 'FLOAT_VECTOR',
                  b.V('DIVIDE', b.position(), b.xyz(b.M('MULTIPLY', rx, 0.5), b.M('MULTIPLY', ry, 0.5), 1.0)))
    rim = b.store(rim, "ls_edge", 'FLOAT_VECTOR', (0.5, 0.3, 0.0))
    rim = b.store(rim, "ls_strength", 'FLOAT', b.IN("Rim Strength"))
    rim = b.store(rim, "ls_color", 'FLOAT_COLOR', b.IN("Rim Color"))
    rim_at = b.xyz(0.0, b.M('MULTIPLY', L, 0.75), b.M('ADD', H, b.M('MULTIPLY', L, 0.45)))
    aim = b.N.new("FunctionNodeAlignRotationToVector")
    aim.axis = 'Z'
    b.LK(b.V('SUBTRACT', b.xyz(0.0, 0.0, b.M('MULTIPLY', H, 0.6)), rim_at), aim.inputs["Vector"])
    rim = b.transform(rim, rim_at, aim.outputs[0])
    rim = b.switch('GEOMETRY', b.IN("Rim"), None, b.transform(rim, rotation=facing.outputs[0]))

    b.section("Join, colour, material", 2, 2)
    real = b.N.new("GeometryNodeRealizeInstances")
    b.LK(b.join(top, left, right), real.inputs[0])
    geo = b.store(b.join(soft, real.outputs[0]), "ls_color", 'FLOAT_COLOR', b.IN("Color"))
    b.output(b.material(b.join(geo, rim), light_material()))
    return g


# ------------------------------------------------------------------ the stage: a red-lit cyclorama
def stage_group():
    b, g = new_group(STAGE_GROUP)
    if b is None:
        return g
    S = b.socket
    S("Size", 'NodeSocketVector', (2.0, 4.5, 1.3), tip="Width, length and height of the target, filled in by the add-on (Refit)")
    S("Camera", 'NodeSocketObject', tip="The wall turns to the far side of the target, as seen from this camera")
    S("Follow Camera", 'NodeSocketBool', True,
      tip="The wall turns round the target to stay behind it as the camera moves. Off: it stands still, at Angle")
    S("Angle", 'NodeSocketFloat', 0.0, -1000.0, 1000.0, 'ANGLE', "Where the wall stands round the target when it does not follow the camera")
    S("Backdrop", 'NodeSocketBool', True, tip="A floor that curves up into a wall behind the target")
    S("Color", 'NodeSocketColor', RED, tip="Colour of the glow on the wall and on the floor")
    S("Paint", 'NodeSocketFloat', 0.0, 0.0, 1.0, 'FACTOR',
      "How much the backdrop is painted in its colour. 0: a dark backdrop that only glows. 1: a white cyclo. "
      "The White Cyclo button also lets the softbox light it, for the real shadow of the target")
    S("Wall Glow", 'NodeSocketFloat', 1.0, 0.0, 10000.0, tip="Brightness of the glow on the wall, at its centre")
    S("Glow Size", 'NodeSocketFloat', 0.13, 0.01, 100.0, tip="Radius of the bright core of the wall glow, in target lengths. It fades out slowly past it")
    S("Glow Height", 'NodeSocketFloat', 0.75, -100.0, 100.0, tip="Height of the centre of the wall glow, in target heights")
    S("Glow Offset", 'NodeSocketFloat', 0.0, -100.0, 100.0,
      tip="Moves the glow to one side of the target, in target lengths: the red on one side of the picture, black on the other")
    S("Floor Glow", 'NodeSocketFloat', 0.9, 0.0, 10000.0, tip="Brightness of the red pool on the floor, around and behind the target")
    S("Floor Glow Size", 'NodeSocketFloat', 1.0, 0.01, 100.0, tip="Radius of the red pool on the floor, in target lengths")
    S("Contact Shadow", 'NodeSocketFloat', 0.85, 0.0, 1.0, 'FACTOR', "How dark the floor gets under the target")
    S("Roughness", 'NodeSocketFloat', 0.45, 0.0, 1.0, 'FACTOR', "Roughness of the floor and the wall. 0: a mirror")
    S("Distance", 'NodeSocketFloat', 1.3, 0.05, 100.0, tip="From the centre of the target to the wall, in target lengths")
    S("Wall Height", 'NodeSocketFloat', 3.0, 0.05, 100.0, tip="Height of the wall, in target lengths")
    S("Curve", 'NodeSocketFloat', 0.5, 0.0, 100.0, tip="Radius of the curve between the floor and the wall, in target lengths")
    S("Width", 'NodeSocketFloat', 12.0, 0.1, 1000.0, tip="Width of the backdrop, in target lengths")
    S("Front", 'NodeSocketFloat', 8.0, 0.0, 1000.0, tip="How far the floor reaches towards the camera, in target lengths")
    S("Glow Motion", 'NodeSocketBool', True, tip="The red glow drifts from side to side and breathes")
    S("Swing", 'NodeSocketFloat', 0.6, 0.0, 100.0, tip="How far the glow drifts to each side, in target lengths")
    S("Swing Frames", 'NodeSocketInt', 120, 2, 100000, tip="Frames for the glow to drift there and back")
    S("Pulse", 'NodeSocketFloat', 0.35, 0.0, 1.0, 'FACTOR', "How much the glow dims as it breathes, twice in each swing")
    S("Fade In", 'NodeSocketInt', 0, 0, 100000, tip="Frames for the glow to come up from black, from the start frame. 0: always on")
    S("Start Frame", 'NodeSocketInt', 1, -100000, 100000, tip="Frame where the fade in starts")

    b.section("Sizes", 0, 0)
    W, L, H = b.size()
    lens = lambda name: b.M('MULTIPLY', b.IN(name), b.size()[1])             # in target lengths
    D, F, Hw = lens("Distance"), lens("Front"), lens("Wall Height")
    Rc = b.M('MAXIMUM', lens("Curve"), b.M('MULTIPLY', L, 1e-3))
    arc = b.M('MULTIPLY', Rc, math.pi / 2)
    a = b.M('MAXIMUM', b.M('SUBTRACT', b.M('ADD', F, D), Rc), 0.0)          # flat floor, from the front edge to the curve
    total = b.M('ADD', b.M('ADD', a, arc), b.M('MAXIMUM', b.M('SUBTRACT', Hw, Rc), 0.0))

    # a grid bent into the profile: along it, s runs from the front edge of the floor to the top of the wall
    b.section("Floor, curve and wall", 0, 1, lit=True)
    sheet = b.N.new("GeometryNodeMeshGrid")
    sheet.inputs["Size X"].default_value = sheet.inputs["Size Y"].default_value = 1.0
    sheet.inputs["Vertices X"].default_value, sheet.inputs["Vertices Y"].default_value = 121, 201
    gx, gy, _ = b.split(b.position())
    s = b.M('MULTIPLY', b.M('ADD', gy, 0.5), total)
    phi = b.clamp(b.M('DIVIDE', b.M('SUBTRACT', s, a), Rc), 0.0, math.pi / 2)
    y = b.M('ADD', b.M('SUBTRACT', b.M('MINIMUM', s, a), F), b.M('MULTIPLY', Rc, b.M('SINE', phi)))
    z = b.M('ADD', b.M('MULTIPLY', Rc, b.M('SUBTRACT', 1.0, b.M('COSINE', phi))), b.M('MAXIMUM', b.M('SUBTRACT', s, b.M('ADD', a, arc)), 0.0))
    geo = b.set_position(sheet.outputs["Mesh"], b.xyz(b.M('MULTIPLY', gx, lens("Width")), y, z))

    # the glow drifts along the wall and breathes, with the scene frame
    b.section("Glow motion", 1, 0)
    clock = b.N.new("GeometryNodeInputSceneTime").outputs["Frame"]
    turn = b.M('MULTIPLY', b.M('DIVIDE', b.M('SUBTRACT', clock, 1.0), b.M('MAXIMUM', b.IN("Swing Frames"), 1.0)), 2 * math.pi)
    moving = b.switch('FLOAT', b.IN("Glow Motion"), 0.0, 1.0)
    drift = b.M('ADD', b.M('MULTIPLY', b.M('MULTIPLY', lens("Swing"), b.M('SINE', turn)), moving), lens("Glow Offset"))
    breath = b.M('SUBTRACT', 1.0, b.M('MULTIPLY', b.M('MULTIPLY', b.IN("Pulse"), moving),
                                      b.M('MULTIPLY', 0.5, b.M('SUBTRACT', 1.0, b.M('COSINE', b.M('MULTIPLY', turn, 2.0))))))

    rise = b.mix(1.0, b.ramp(b.M('DIVIDE', b.M('SUBTRACT', clock, b.IN("Start Frame")), b.M('MAXIMUM', b.IN("Fade In"), 1.0)), 0.0, 1.0),
                 b.M('GREATER_THAN', b.IN("Fade In"), 0.5))
    breath = b.M('MULTIPLY', breath, rise)

    # what the material needs, in the backdrop's own frame (wall along +Y): offsets to the glow centres
    b.section("Glow, for the material", 1, 1, lit=True)
    W, L, H = b.size()
    px, py, pz = b.split(b.position())
    r0, rp = lens("Glow Size"), lens("Floor Glow Size")
    gh = b.M('MULTIPLY', b.IN("Glow Height"), H)
    px_wall, px_pool = b.M('SUBTRACT', px, drift), b.M('SUBTRACT', px, b.M('MULTIPLY', drift, 0.6))
    geo = b.store(geo, "ls_rel", 'FLOAT_VECTOR', b.xyz(b.M('DIVIDE', px_wall, b.M('MULTIPLY', r0, 1.45)),   # wider than tall
                                                       b.M('DIVIDE', b.M('SUBTRACT', py, D), r0),
                                                       b.M('DIVIDE', b.M('SUBTRACT', pz, gh), r0)))
    geo = b.store(geo, "ls_pool", 'FLOAT_VECTOR', b.xyz(b.M('DIVIDE', px_pool, b.M('MULTIPLY', rp, 0.42)),   # a pool that runs towards the camera
                                                        b.M('DIVIDE', b.M('SUBTRACT', py, b.M('MULTIPLY', L, 0.15)), rp),
                                                        b.M('DIVIDE', pz, b.M('MULTIPLY', rp, 0.25))))   # it stays on the floor
    for name, kind, value in (("ls_wall", 'FLOAT', b.M('MULTIPLY', b.IN("Wall Glow"), breath)),
                              ("ls_floor", 'FLOAT', b.M('MULTIPLY', b.M('MULTIPLY', b.IN("Floor Glow"), b.mix(1.0, breath, 0.5)), rise)),
                              ("ls_contact", 'FLOAT', b.IN("Contact Shadow")), ("ls_rough", 'FLOAT', b.IN("Roughness")),
                              ("ls_paint", 'FLOAT', b.IN("Paint")),
                              ("ls_color", 'FLOAT_COLOR', b.IN("Color"))):
        geo = b.store(geo, name, kind, value)
    geo = b.material(geo, backdrop_material())

    # turned so that its wall is on the far side of the target from the camera (no camera: behind along +Y)
    b.section("Camera side", 2, 0)
    W, L, H = b.size()
    cam = b.N.new("GeometryNodeObjectInfo")
    cam.transform_space = 'RELATIVE'
    b.LK(b.IN("Camera"), cam.inputs["Object"])
    ax, ay, _ = b.split(b.V('SUBTRACT', b.xyz(0.0, 0.0, b.M('MULTIPLY', H, 0.5)), cam.outputs["Location"]))
    facing = b.N.new("FunctionNodeAlignRotationToVector")
    facing.axis, facing.pivot_axis = 'Y', 'Z'
    b.LK(b.switch('VECTOR', b.IN("Follow Camera"), b.xyz(b.M('SINE', b.IN("Angle")), b.M('COSINE', b.IN("Angle")), 0.0),
                  b.V('NORMALIZE', b.xyz(ax, b.M('ADD', ay, 1e-5), 0.0))), facing.inputs["Vector"])

    # where the target stands, for the contact shadow: -1 to 1 across its footprint, 0 to 1 up its height
    b.section("Turn, contact shadow", 2, 1, lit=True)
    W, L, H = b.size()
    geo = b.transform(geo, rotation=facing.outputs[0])
    eps = b.M('MULTIPLY', L, 1e-3)
    geo = b.store(geo, "ls_foot", 'FLOAT_VECTOR', b.V('DIVIDE', b.position(), b.xyz(b.M('MAXIMUM', b.M('MULTIPLY', W, 0.5), eps),
                                                                                    b.M('MAXIMUM', b.M('MULTIPLY', L, 0.5), eps),
                                                                                    b.M('MAXIMUM', H, eps))))
    smooth = b.N.new("GeometryNodeSetShadeSmooth")
    b.LK(geo, smooth.inputs["Geometry"])
    b.output(b.switch('GEOMETRY', b.IN("Backdrop"), None, smooth.outputs[0]))
    return g


# ------------------------------------------------------------------ materials
def _material(name):
    mat = bpy.data.materials.get(name)
    if mat and mat.get("light_sweep_version") == GROUP_VERSION:
        return mat, None
    mat = bpy.data.materials.new(name)
    mat["light_sweep_version"] = GROUP_VERSION
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    return mat, nodes


def _attribute(nodes, name):
    a = nodes.new("ShaderNodeAttribute")
    a.attribute_type, a.attribute_name = 'GEOMETRY', name
    return a


class Shader:
    """The same shortcuts as Builder, for a material."""

    def __init__(self, mat):
        self.N, self.LK = mat.node_tree.nodes, mat.node_tree.links.new

    def feed(self, sock, v):
        if isinstance(v, (int, float, tuple)):
            sock.default_value = v
        else:
            self.LK(v, sock)

    def M(self, op, a, b=None):
        n = self.N.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate((a, b)):
            if v is not None:
                self.feed(n.inputs[i], v)
        return n.outputs[0]

    def V(self, op, a, b=None):
        n = self.N.new("ShaderNodeVectorMath")
        n.operation = op
        for i, v in enumerate((a, b)):
            if v is not None:
                self.feed(n.inputs[i], v)
        return n.outputs["Value"] if op in ('LENGTH', 'DOT_PRODUCT') else n.outputs[0]

    def split(self, v):
        n = self.N.new("ShaderNodeSeparateXYZ")
        self.LK(v, n.inputs[0])
        return n.outputs["X"], n.outputs["Y"], n.outputs["Z"]

    def ramp(self, v, a, b, y0=0.0, y1=1.0):
        n = self.N.new("ShaderNodeMapRange")
        n.interpolation_type, n.clamp = 'SMOOTHSTEP', True
        self.LK(v, n.inputs["Value"])
        for k, x in (("From Min", a), ("From Max", b), ("To Min", y0), ("To Max", y1)):
            n.inputs[k].default_value = x
        return n.outputs["Result"]

    def attr(self, name, out):
        return _attribute(self.N, name).outputs[out]

    def falloff(self, offset, power):
        """A bright core and a long tail: 1 / (1 + d^2)^power, d being the distance in glow radii."""
        return self.M('POWER', self.M('ADD', 1.0, self.V('DOT_PRODUCT', offset, offset)), -power)

    def emit(self, color, strength, under):
        emit, add, out = (self.N.new(t) for t in ("ShaderNodeEmission", "ShaderNodeAddShader", "ShaderNodeOutputMaterial"))
        self.LK(color, emit.inputs["Color"])
        self.LK(strength, emit.inputs["Strength"])
        self.LK(under, add.inputs[0])
        self.LK(emit.outputs[0], add.inputs[1])
        self.LK(add.outputs[0], out.inputs["Surface"])


def light_material():
    """Light only, the softbox fading at its edges: it never hides anything, even dimmed."""
    mat, nodes = _material(LIGHT_MATERIAL)
    if nodes is None:
        return mat
    sh = Shader(mat)
    u, v, _ = sh.split(sh.attr("ls_uv", "Vector"))
    eu, ev, _ = sh.split(sh.attr("ls_edge", "Vector"))

    def fade(x, e):                                                          # 1 up to |x| = e, then down to 0 at the edge
        left = sh.M('SUBTRACT', 1.0, sh.M('ABSOLUTE', x))
        return sh.ramp(sh.M('DIVIDE', left, sh.M('MAXIMUM', sh.M('SUBTRACT', 1.0, e), 1e-3)), 0.0, 1.0)

    edge = sh.M('MULTIPLY', fade(u, eu), fade(v, ev))
    sh.emit(sh.attr("ls_color", "Color"), sh.M('MULTIPLY', sh.attr("ls_strength", "Fac"), edge),
            nodes.new("ShaderNodeBsdfTransparent").outputs[0])
    return mat


def backdrop_material():
    """A dark, slightly glossy surface lit red: the wall glow and the floor pool are emission, worked out per pixel.
    With Paint, the surface takes the colour and the softbox lights it, so the target casts its real shadow on it."""
    mat, nodes = _material(BACKDROP_MATERIAL)
    if nodes is None:
        return mat
    sh = Shader(mat)
    fx, fy, fz = sh.split(sh.attr("ls_foot", "Vector"))
    out_x = sh.M('MAXIMUM', sh.M('SUBTRACT', sh.M('ABSOLUTE', fx), 0.9), 0.0)
    out_y = sh.M('MAXIMUM', sh.M('SUBTRACT', sh.M('ABSOLUTE', fy), 0.9), 0.0)
    outside = sh.M('SQRT', sh.M('ADD', sh.M('MULTIPLY', out_x, out_x), sh.M('MULTIPLY', out_y, out_y)))
    clear = sh.M('MAXIMUM', sh.ramp(outside, 0.0, 0.7), sh.ramp(fz, 0.0, 0.15))      # 0 under the target, 1 away from it
    shade = sh.M('SUBTRACT', 1.0, sh.M('MULTIPLY', sh.attr("ls_contact", "Fac"), sh.M('SUBTRACT', 1.0, clear)))
    wall = sh.M('MULTIPLY', sh.attr("ls_wall", "Fac"), sh.falloff(sh.attr("ls_rel", "Vector"), 1.5))
    pool = sh.M('MULTIPLY', sh.M('MULTIPLY', sh.attr("ls_floor", "Fac"), sh.falloff(sh.attr("ls_pool", "Vector"), 2.0)), shade)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    paint = nodes.new("ShaderNodeMix")
    paint.data_type = 'RGBA'
    sock = lambda socks, ident: next(s for s in socks if s.identifier == ident)
    sh.LK(sh.attr("ls_paint", "Fac"), sock(paint.inputs, "Factor_Float"))
    sock(paint.inputs, "A_Color").default_value = (0.015, 0.015, 0.016, 1.0)
    sh.LK(sh.attr("ls_color", "Color"), sock(paint.inputs, "B_Color"))
    sh.LK(sock(paint.outputs, "Result_Color"), bsdf.inputs["Base Color"])
    sh.LK(sh.attr("ls_rough", "Fac"), bsdf.inputs["Roughness"])
    sh.emit(sh.attr("ls_color", "Color"), sh.M('ADD', wall, pool), bsdf.outputs[0])
    return mat


# ------------------------------------------------------------------ fitting to the target
def family(target):
    """The target and everything parented under it."""
    out, todo = [], [target]
    while todo:
        o = todo.pop()
        out.append(o)
        todo += list(o.children)
    return out


def world_points(target, depsgraph, limit=200000):
    """World positions of the target and its children: mesh vertices (after modifiers), box corners for the rest."""
    chunks = []
    for o in family(target):
        if o.type in {'EMPTY', 'LIGHT', 'CAMERA', 'SPEAKER', 'LIGHT_PROBE'} or o.get(TAG):
            continue
        ev = o.evaluated_get(depsgraph)
        m = np.array(ev.matrix_world)
        if o.type == 'MESH' and len(ev.data.vertices):
            co = np.empty(len(ev.data.vertices) * 3, np.float32)
            ev.data.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
        else:
            co = np.array([tuple(c) for c in ev.bound_box], np.float32)
        chunks.append(co @ m[:3, :3].T + m[:3, 3])
    if not chunks:
        return None
    pts = np.concatenate(chunks)
    if len(pts) > limit:
        pts = pts[:: len(pts) // limit + 1]
    return pts


def measure(target, depsgraph):
    """World bounding box of the target and its children: (min, max) or None."""
    pts = world_points(target, depsgraph)
    if pts is None:
        return None
    return Vector(pts.min(0)), Vector(pts.max(0))


def fit(target, depsgraph):
    """(world matrix of the rig, size in the rig frame). The rig stands on the world floor (Z up) under the target, turned
    to the smallest rectangle around its footprint, with Y along the long side; it has no scale, whatever the target's."""
    pts = world_points(target, depsgraph)
    if pts is None:
        raise ValueError(f"{target.name} has no geometry to light")
    xy = pts[:, :2].astype(np.float64)
    z0, z1 = float(pts[:, 2].min()), float(pts[:, 2].max())

    def box(yaw):
        c, s_ = math.cos(yaw), math.sin(yaw)
        u, v = xy @ np.array([c, s_]), xy @ np.array([-s_, c])
        return (u.min(), u.max(), v.min(), v.max())

    def area(b):
        return (b[1] - b[0]) * (b[3] - b[2])

    yaws = np.radians(np.arange(0.0, 90.0, 0.5))
    best = min(yaws, key=lambda a: area(box(a)))
    ax = target.matrix_world.to_3x3() @ Vector((1.0, 0.0, 0.0))             # the target's own heading, if it is close enough
    ay = target.matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))
    own = ax if math.hypot(ax.x, ax.y) >= math.hypot(ay.x, ay.y) else ay
    if math.hypot(own.x, own.y) > 1e-6:
        mine = math.atan2(own.y, own.x) % (math.pi / 2)
        if area(box(mine)) <= area(box(best)) * 1.02 + 1e-12:
            best = mine
    u0, u1, v0, v1 = box(best)
    du, dv, dz = u1 - u0, v1 - v0, z1 - z0
    if max(du, dv, dz) <= 0:
        raise ValueError(f"{target.name} is flat or empty")
    c, s_ = math.cos(best), math.sin(best)
    centre = Vector(((u0 + u1) / 2 * c - (v0 + v1) / 2 * s_, (u0 + u1) / 2 * s_ + (v0 + v1) / 2 * c, z0))
    yaw = best + math.pi / 2 if du > dv else best                           # the longest side becomes the Y of the rig
    size = Vector((min(du, dv), max(du, dv), dz))
    size = Vector([max(v, 1e-3 * max(size)) for v in size])                 # a flat object still gets bars of some size
    return Matrix.Translation(centre) @ Matrix.Rotation(yaw, 4, 'Z'), size


# ------------------------------------------------------------------ scene helpers
def dark_world():
    world = bpy.data.worlds.get(WORLD)
    if world:
        return world
    world = bpy.data.worlds.new(WORLD)
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
        bg.inputs["Strength"].default_value = 0.0
    world.color = (0.0, 0.0, 0.0)
    return world


def add_bloom(scene):
    """A soft bloom in the compositor, only when the scene does not use the compositor yet. Returns True if added."""
    if hasattr(scene, "compositing_node_group"):                             # Blender 5.0 and later
        if scene.compositing_node_group is not None:
            return False
        tree = bpy.data.node_groups.new(COMPOSITING, "CompositorNodeTree")
        tree.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
        rl, glare, out = (tree.nodes.new(t) for t in ("CompositorNodeRLayers", "CompositorNodeGlare", "NodeGroupOutput"))
        glare.inputs["Type"].default_value = 'Bloom'
        glare.inputs["Threshold"].default_value = 1.0
        glare.inputs["Strength"].default_value = 0.3
        glare.inputs["Size"].default_value = 0.5
        tree.links.new(rl.outputs["Image"], glare.inputs["Image"])
        tree.links.new(glare.outputs["Image"], out.inputs[0])
        rl.location, glare.location, out.location = (-300, 0), (0, 0), (300, 0)
        scene.compositing_node_group = tree
        return True
    if scene.use_nodes and scene.node_tree and len(scene.node_tree.nodes) > 2:
        return False
    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    rl, glare, comp = (tree.nodes.new(t) for t in ("CompositorNodeRLayers", "CompositorNodeGlare", "CompositorNodeComposite"))
    glare.glare_type, glare.quality = 'BLOOM', 'HIGH'
    for k, v in (("threshold", 1.0), ("size", 7), ("mix", -0.7)):
        if hasattr(glare, k):
            setattr(glare, k, v)
    tree.links.new(rl.outputs["Image"], glare.inputs["Image"])
    tree.links.new(glare.outputs["Image"], comp.inputs["Image"])
    rl.location, glare.location, comp.location = (-300, 0), (0, 0), (300, 0)
    return True


def add_camera(scene, rig_matrix, size, coll, tag, lens=100.0):
    """A low three-quarter camera, almost at the height of the target, on a long lens: the car studio framing."""
    cd = bpy.data.cameras.new(tag + " Sweep Camera")
    cd.lens, cd.sensor_width = lens, 36.0
    cam = bpy.data.objects.new(cd.name, cd)
    cam[TAG] = tag
    coll.objects.link(cam)
    aspect = scene.render.resolution_x / max(1, scene.render.resolution_y)
    fov = 2 * math.atan(18.0 / lens) * min(1.0, aspect)                     # the narrow side of the picture
    radius = 0.5 * size.length
    dist = 0.85 * radius / math.sin(fov / 2)
    look = Vector((0.0, 0.0, 0.45 * size.z))
    way = Vector((0.5, 0.85, 0.12)).normalized()
    cd.clip_start, cd.clip_end = dist * 0.01, dist * 60
    local = Matrix.Translation(look + way * dist) @ (-way).to_track_quat('-Z', 'Y').to_matrix().to_4x4()
    cam.matrix_world = rig_matrix @ local
    scene.camera = cam
    return cam


# ------------------------------------------------------------------ camera move
def _collection(scene):
    coll = bpy.data.collections.get(COLLECTION)
    if not coll:
        coll = bpy.data.collections.new(COLLECTION)
    if coll.name not in scene.collection.children:
        scene.collection.children.link(coll)
    return coll


def _channels(obj):
    """The F-curve lists of the object's action: one list before Blender 4.4, one per layer and strip after (slotted actions)."""
    ad = obj.animation_data
    act = ad.action if ad else None
    if act is None:
        return []
    out = []
    slot = getattr(ad, "action_slot", None)
    if slot is not None and hasattr(act, "layers"):
        for layer in act.layers:
            for strip in layer.strips:
                bag = strip.channelbag(slot)
                if bag is not None:
                    out.append(bag.fcurves)
    if not out and hasattr(act, "fcurves"):
        out.append(act.fcurves)
    return out


def fcurves_of(obj):
    return [fc for curves in _channels(obj) for fc in curves]


def focus_point(target, cam, depsgraph, field=0.3):
    """What the camera looks at. In a close shot: where its axis first meets the target. In a wide shot, where the
    picture takes in the whole target: the point of its axis nearest to the target's centre, so that a move turns round
    the target and not round a spot on its skin. In between, in between. `field` is the camera's narrow field of view."""
    origin = cam.matrix_world.translation.copy()
    axis = -(cam.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    best = None
    for o in family(target):
        if o.type != 'MESH' or o.get(TAG):
            continue
        ev = o.evaluated_get(depsgraph)
        inv = ev.matrix_world.inverted_safe()
        direction = inv.to_3x3() @ axis
        if direction.length < 1e-12:
            continue
        try:
            hit, where, _normal, _face = ev.ray_cast(inv @ origin, direction.normalized())
        except RuntimeError:
            continue
        if hit:
            p = ev.matrix_world @ where
            d = (p - origin).dot(axis)
            if d > 0 and (best is None or d < best[0]):
                best = (d, p)
    box = measure(target, depsgraph)
    centre = (box[0] + box[1]) / 2 if box else origin + axis
    middle = origin + axis * max((centre - origin).dot(axis), 1e-3)
    if not best:
        return middle
    radius = max(0.5 * (box[1] - box[0]).length, 1e-9) if box else 1.0
    seen = best[0] * math.tan(field / 2) / radius                           # half the picture, in target radii
    wide = min(1.0, max(0.0, (seen - 0.35) / 0.35))
    return best[1].lerp(middle, wide * wide * (3 - 2 * wide))


def camera_pivot(cam):
    return cam.parent if cam is not None and cam.parent is not None and cam.parent.get(PIVOT) else None


def stop_camera(cam):
    """Takes a camera move away: the camera goes back to where it stood before it. True if there was one."""
    pivot = camera_pivot(cam)
    if pivot is None:
        return False
    rest = cam.get(REST)
    for curves in _channels(cam):                                            # the hand-held shake goes first: it is part of the pose
        for fc in [fc for fc in curves if fc.data_path == "delta_rotation_euler"]:
            curves.remove(fc)
    cam.delta_rotation_euler = (0.0, 0.0, 0.0)
    cam.parent = None
    cam.matrix_parent_inverse = Matrix.Identity(4)
    if rest:
        cam.matrix_basis = Matrix([list(rest[i * 4:i * 4 + 4]) for i in range(4)])
        dof = cam.data.dof
        dof.use_dof, dof.aperture_fstop = bool(rest[16]), rest[17]
        if dof.focus_object == pivot:
            dof.focus_object = None
        del cam[REST]
    action = pivot.animation_data.action if pivot.animation_data else None
    bpy.data.objects.remove(pivot)
    if action is not None and action.users == 0:
        bpy.data.actions.remove(action)
    return True


def camera_move(context, target, orbit=math.radians(40.0), slide=0.0, push=0.8, rise=0.0, start=1, duration=96, handheld=0.3,
                linear=False, dof=True, fstop=2.8):
    """Animates the scene camera round what it looks at. The camera hangs on an empty at that point; two keyframes on
    the empty make the whole move, and the framing the camera had is the middle of it.
      orbit   angle it turns round the point (radians)        slide   travelling sideways, in target lengths
      push    distance at the end over distance at the start  rise    angle it climbs (radians)
      handheld  a slow shake, 0 to 1                          linear  constant speed instead of a soft start and stop
      dof     focus on that point, at `fstop`
    Running it again replaces the move. Returns the empty."""
    scene = context.scene
    cam = scene.camera
    if cam is None:
        raise ValueError("The scene has no camera")
    stop_camera(cam)
    if cam.parent is not None:
        raise ValueError(f"{cam.name} already has a parent: Camera Move needs a free camera")
    context.view_layer.update()
    depsgraph = context.evaluated_depsgraph_get()
    _matrix, size = fit(target, depsgraph)
    rest = cam.matrix_world.copy()
    aspect = scene.render.resolution_x / max(1, scene.render.resolution_y)
    field = 2 * math.atan(cam.data.sensor_width / 2 / max(cam.data.lens, 1.0)) * min(1.0, aspect)   # the narrow side of the picture
    at = focus_point(target, cam, depsgraph, field)
    away = rest.translation - at
    heading = math.atan2(away.y, away.x) - math.pi / 2 if math.hypot(away.x, away.y) > 1e-6 else 0.0   # its Y points to the camera

    pivot = bpy.data.objects.new(target.name + " Sweep Camera Pivot", None)
    pivot.empty_display_type, pivot.empty_display_size = 'SPHERE', 0.03 * size.y
    pivot[TAG] = pivot[PIVOT] = target.name
    _collection(scene).objects.link(pivot)
    pivot.rotation_mode = 'XYZ'
    home = Matrix.Translation(at) @ Matrix.Rotation(heading, 4, 'Z')
    cam[REST] = [v for row in rest for v in row] + [float(cam.data.dof.use_dof), cam.data.dof.aperture_fstop]
    cam.parent = pivot
    cam.matrix_parent_inverse = home.inverted()

    right = rest.to_3x3() @ Vector((1.0, 0.0, 0.0))
    right.z = 0.0
    right = right.normalized() if right.length > 1e-6 else Vector((1.0, 0.0, 0.0))
    half = right * (slide * size.y * 0.5)
    k = math.sqrt(max(push, 1e-3))
    end = start + max(1, duration)
    for frame, side, scale in ((start, -1.0, 1.0 / k), (end, 1.0, k)):
        pivot.location = at + half * side
        pivot.rotation_euler = (rise * 0.5 * side, 0.0, heading + orbit * 0.5 * side)
        pivot.scale = (scale, scale, scale)
        for path in ("location", "rotation_euler", "scale"):
            pivot.keyframe_insert(path, frame=frame)
    for fc in fcurves_of(pivot):
        for key in fc.keyframe_points:
            key.interpolation = 'LINEAR' if linear else 'BEZIER'
        fc.update()

    if handheld > 0:                                                         # a slow drift of the aim, as a share of the field of view
        cam.delta_rotation_euler = (0.0, 0.0, 0.0)
        cam.keyframe_insert("delta_rotation_euler", frame=start)
        for fc in fcurves_of(cam):
            if fc.data_path == "delta_rotation_euler":
                noise = fc.modifiers.new('NOISE')
                noise.strength = handheld * field * (0.05, 0.05, 0.02)[fc.array_index]
                noise.scale = (34.0, 27.0, 41.0)[fc.array_index]
                noise.phase = 17.0 * (fc.array_index + 1)
                noise.depth = 1
    if dof:
        cam.data.dof.use_dof = True
        cam.data.dof.focus_object = pivot
        cam.data.dof.aperture_fstop = fstop
    scene.frame_set(scene.frame_current)
    return pivot


# ------------------------------------------------------------------ looks
LOOKS = {
    # a studio that stands still: one wall glows red, and it does not move; from the other sides the target is in the dark
    'BLACK': {"Color": RED, "Paint": 0.0, "Wall Glow": 1.0, "Glow Size": 0.17, "Glow Height": 0.75, "Floor Glow": 0.3,
              "Floor Glow Size": 0.7, "Contact Shadow": 0.85, "Roughness": 0.3, "Pulse": 0.0, "Glow Motion": False,
              "Follow Camera": False},
    # the glow is always behind the target, whatever the camera does, and it drifts and breathes
    'RED': {"Color": RED, "Paint": 0.0, "Wall Glow": 1.0, "Glow Size": 0.13, "Glow Height": 0.75, "Floor Glow": 0.9,
            "Floor Glow Size": 1.0, "Contact Shadow": 0.85, "Roughness": 0.45, "Pulse": 0.35, "Glow Motion": True,
            "Follow Camera": True},
    'WHITE': {"Color": (0.9, 0.9, 0.9, 1.0), "Paint": 1.0, "Wall Glow": 0.75, "Glow Size": 1.2, "Glow Height": 1.0,
              "Floor Glow": 0.45, "Floor Glow Size": 2.5, "Contact Shadow": 0.85, "Roughness": 0.9, "Pulse": 0.15, "Glow Motion": True,
              "Follow Camera": True},
}
LOOK_LIGHTS = {                                                              # the bars stand further out on a white floor, or they burn it
    'BLACK': {"Strength": 12.0, "Side Distance": 0.2, "Rim Color": RED, "Rim Strength": 2.0, "Softbox Strength": 1.2, "Follow Camera": False},
    'RED': {"Strength": 12.0, "Side Distance": 0.2, "Rim Color": RED, "Rim Strength": 2.0, "Softbox Strength": 3.0, "Follow Camera": True},
    'WHITE': {"Strength": 8.0, "Side Distance": 0.6, "Rim Color": (0.9, 0.9, 0.9, 1.0), "Rim Strength": 1.0, "Softbox Strength": 3.0,
              "Follow Camera": True},
}
LIT = {'WHITE'}                                                              # looks where the softbox lights the backdrop: a real shadow


def apply_look(target, look):
    """Sets the backdrop of `target` to one of LOOKS: the black studio, the red studio or the white cyclo. In the white
    look the backdrop also joins the light-linking list of the softbox, so the softbox lights it and the target casts
    its real shadow on it. The bars and the rim light never light the backdrop: they would leave patches on it."""
    soft = part_of(target, "softbox")
    receivers = soft.light_linking.receiver_collection if soft else None
    painted = look in LIT
    for o in rigs_of(target):
        m = sweep_modifier(o, LIGHTS_GROUP) if o.type == 'MESH' else None
        if m:
            for name, value in LOOK_LIGHTS[look].items():
                set_input(m, input_id(m.node_group, name), value)
            o.update_tag()
        m = sweep_modifier(o, STAGE_GROUP) if o.type == 'MESH' else None
        if m:
            for name, value in LOOKS[look].items():
                set_input(m, input_id(m.node_group, name), value)
            if receivers is not None:
                if painted and o.name not in receivers.objects:
                    receivers.objects.link(o)
                elif not painted and o.name in receivers.objects:
                    receivers.objects.unlink(o)
            o.update_tag()


# ------------------------------------------------------------------ the one click
def far_angle(target, cam):
    """The Angle at which the wall is on the far side of `target`, seen from `cam`. None without a studio."""
    stage = part_of(target, "stage") or part_of(target, "bars")
    if stage is None or cam is None:
        return None
    p = stage.matrix_world.inverted_safe() @ cam.matrix_world.translation
    return math.atan2(-p.x, -p.y) if math.hypot(p.x, p.y) > 1e-9 else 0.0


def set_angle(target, angle):
    """Where the wall and the rim light stand when they do not follow the camera."""
    for part in ("stage", "bars"):
        mod = part_modifier(target, part)
        if mod:
            set_input(mod, input_id(mod.node_group, "Angle"), angle)
            part_of(target, part).update_tag()


def rigs_of(target):
    return [o for o in bpy.data.objects if o.get(TAG) == target.name]


def target_of(obj):
    if obj is None:
        return None
    name = obj.get(TAG)
    return bpy.data.objects.get(name) if name else obj


def sweep_modifier(obj, group_name):
    return next((m for m in obj.modifiers if m.type == 'NODES' and m.node_group and m.node_group.name.startswith(group_name)), None)


def part_of(target, part):
    """The object of the studio of `target` that plays `part`: "softbox", "bars" or "stage"."""
    return next((o for o in rigs_of(target) if o.get(PART) == part), None)


def part_modifier(target, part):
    obj = part_of(target, part)
    return sweep_modifier(obj, STAGE_GROUP if part == "stage" else LIGHTS_GROUP) if obj else None


def _rig(name, group, target, matrix, coll, tag, part):
    me = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, me)
    obj[TAG], obj[PART] = tag, part
    coll.objects.link(obj)
    obj.parent = target
    obj.matrix_parent_inverse = target.matrix_world.inverted_safe()        # it follows the target from where it stands now
    obj.matrix_basis = matrix
    mod = obj.modifiers.new("Light Sweep", 'NODES')
    mod.node_group = group
    return obj, mod


def create(context, target, light_only_target=True, world=True, camera=True, bloom=True, cycles=True, standard=True, mute=True,
           lens=100.0):
    """Lights `target`. Running it again replaces what it made before for that target."""
    scene = context.scene
    remove(target)
    depsgraph = context.evaluated_depsgraph_get()
    matrix, size = fit(target, depsgraph)
    coll = _collection(scene)
    tag = target.name
    soft, om = _rig(tag + " Sweep Lights", lights_group(), target, matrix, coll, tag, "softbox")
    bars, bm = _rig(tag + " Sweep Bars", lights_group(), target, matrix, coll, tag, "bars")
    for name in ("Top Bar", "Left Bar", "Right Bar", "Rim"):                 # one group, two objects: each keeps its half
        set_input(om, input_id(om.node_group, name), False)
    set_input(bm, input_id(bm.node_group, "Softbox"), False)
    for o in (soft, bars):
        o.visible_camera = o.visible_shadow = False                          # only their light and their reflections
        o.display_type = 'WIRE'
    stage, sm = _rig(tag + " Sweep Stage", stage_group(), target, matrix, coll, tag, "stage")
    stage.visible_shadow = False
    stage.visible_diffuse = False                                            # the red shows in reflections, it does not flood the object
    for o in (soft, bars, stage):                                            # with motion blur on, only the camera and the target blur:
        if hasattr(o, "cycles") and hasattr(o.cycles, "use_motion_blur"):    # a wall that turns with the camera would smear
            o.cycles.use_motion_blur = False
    for m in (om, bm, sm):
        set_input(m, input_id(m.node_group, "Size"), size)
        set_input(m, input_id(m.node_group, "Start Frame"), scene.frame_start)
    if light_only_target:
        for light in (soft, bars):                                           # one list each: the white look adds the backdrop to the softbox's
            receivers = bpy.data.collections.new(light.name + " Receivers")  # not linked to the scene: it only lists who gets the light
            for o in family(target):
                if not o.get(TAG) and o.type not in {'EMPTY', 'LIGHT', 'CAMERA'}:
                    receivers.objects.link(o)
            receivers[TAG] = tag
            light.light_linking.receiver_collection = receivers
    rig_world = matrix
    if camera and scene.camera is None:
        add_camera(scene, rig_world, size, coll, tag, lens)
    cam = scene.camera
    if cam is not None:
        for m in (sm, bm):
            set_input(m, input_id(m.node_group, "Camera"), cam)
        context.view_layer.update()
        set_angle(target, far_angle(target, cam))                            # a studio that stands still starts behind the target
    if world:
        scene.world = dark_world()
    if mute:                                                                 # the other lights would light the floor and wash the look out
        for o in scene.objects:
            if o.type == 'LIGHT' and not o.hide_render and not o.get(TAG):
                o.hide_render = True
                o[MUTED] = tag
    added_bloom = add_bloom(scene) if bloom else False
    if cycles:
        scene.render.engine = 'CYCLES'
    if standard:
        scene.view_settings.view_transform = 'Standard'                      # AgX would wash the red glow out to pink
        scene.view_settings.look = 'None'
    for o in (soft, bars, stage):
        o.update_tag()
    return bars, stage, size, added_bloom


def refit(context, target):
    depsgraph = context.evaluated_depsgraph_get()
    matrix, size = fit(target, depsgraph)
    for o in rigs_of(target):
        if o.type != 'MESH':
            continue
        o.matrix_parent_inverse = target.matrix_world.inverted_safe()
        o.matrix_basis = matrix
        for m in o.modifiers:
            if m.type == 'NODES' and m.node_group and "Size" in [s.name for s in m.node_group.interface.items_tree]:
                set_input(m, input_id(m.node_group, "Size"), size)
        o.update_tag()
    return size


def remove(target):
    """Takes away the lights, the stage and the light-linking list of `target`, and turns back on the lights it turned off.
    A camera the add-on made stays."""
    for o in [o for o in rigs_of(target) if o.type == 'MESH']:
        me = o.data
        bpy.data.objects.remove(o)
        if me.users == 0:
            bpy.data.meshes.remove(me)
    for c in [c for c in bpy.data.collections if c.get(TAG) == target.name]:
        bpy.data.collections.remove(c)
    for o in bpy.data.objects:                                               # the lights it turned off come back
        if o.get(MUTED) == target.name:
            o.hide_render = False
            del o[MUTED]
