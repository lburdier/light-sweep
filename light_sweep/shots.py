# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera Sequence: a whole edit round the target, in one click. A list of shots cut one after the other on one camera:
wide profiles, a slow push on the nose, low wide-angle close-ups, macros, a travelling along a side, with whips (a burst
of speed and a roll into the cut) and the light of the studio timed to every shot, so a line of light always crosses
what the shot shows.

A shot is a move between two framings, `a` and `b`. A framing says what the camera aims at and from where:
  aim   the point it looks at: x in half widths (towards the camera side), y in half lengths (towards the nose),
        z in heights
  az    where the camera stands round that point, in degrees: 0 in front of the nose, 90 on the camera side, 180 behind
  el    how high it stands, in degrees        roll  its tilt round its own axis, in degrees
  span  the width of what the picture shows at that point: a letter (W width, L length, H height) and a factor
A shot also has: seconds, lens, fstop, ease (linear, smooth, out, in), snap (the aim sticks to the surface of the
target: macros), whip_in and whip_out (what a whip adds at the first and last frames: az, el, roll, zoom, aim),
sweep (which bar crosses the aim: 'top' or 'side', seconds for its whole run, when in the shot, reverse), soft (the
softbox: strength factor, then a fade in: seconds before it starts, seconds it takes), noir (the light of Studio
Noir for that shot: a preset of noir.py, with side, strength, halo, height; glide and delay, the shares of the shot
its glide takes and waits (it starts a little before the cut unless delay says otherwise); set, inputs laid over the preset).

Everything is written for an object whose long side is its length, the camera side being +X of the studio frame and
the nose +Y; Flip Front and Flip Side turn that round. Distances are shares of the target's size: the same sequence
frames a watch or a truck."""
import json
import math

import bpy
from mathutils import Euler, Quaternion, Vector

from . import core, noir

MARK = "LS "                                                                 # prefix of the timeline markers of a sequence
PREVIOUS, BLUR = "light_sweep_previous", "light_sweep_blur"


def F(aim, az, el, span, roll=0.0):
    return dict(aim=aim, az=az, el=el, span=span, roll=roll)


SHOTS = {
    "profile": dict(label="Profile", seconds=0.5, lens=100, fstop=8.0,
                    a=F((0, 0, 0.42), 90, 1.5, ('L', 1.26)), b=F((0, 0, 0.42), 90, 1.5, ('L', 1.22)),
                    sweep=('side', 0.9, 0.5, False)),
    "wheel_flash": dict(label="Rear Wheel", seconds=0.2, lens=28, fstop=4.0,
                        a=F((0.95, -0.60, 0.28), 136, 4, ('L', 0.44)), b=F((0.95, -0.60, 0.28), 132, 4, ('L', 0.42)),
                        sweep=('side', 0.8, 0.5, True)),
    "rear": dict(label="Rear", seconds=0.33, lens=85, fstop=8.0,
                 a=F((0, 0, 0.45), 180, 3, ('W', 1.5)), b=F((0, 0, 0.45), 180, 3, ('W', 1.4)),
                 sweep=('top', 0.9, 0.5, True)),
    "badge": dict(label="Nose Macro", seconds=0.57, lens=100, fstop=2.0, snap=True,
                  a=F((0, 1.0, 0.45), 14, 30, ('W', 0.30), -8), b=F((0, 1.0, 0.45), 5, 28, ('W', 0.27), -5),
                  sweep=('top', 0.7, 0.45, False)),
    "wheel_low": dict(label="Front Wheel", seconds=0.33, lens=28, fstop=4.0,
                      a=F((0.95, 0.60, 0.28), 52, 3, ('L', 0.52)), b=F((0.95, 0.60, 0.28), 48, 3, ('L', 0.47)),
                      sweep=('side', 0.8, 0.5, False)),
    "tail_high": dict(label="Tail", seconds=0.2, lens=50, fstop=4.0,
                      a=F((0.2, -0.85, 0.75), 152, 30, ('W', 1.35), 14), b=F((0.2, -0.85, 0.75), 148, 30, ('W', 1.3), 12),
                      sweep=('top', 0.7, 0.5, True)),
    "top": dict(label="Top", seconds=0.3, lens=50, fstop=5.6,
                a=F((0, 0.5, 1.0), 0, 72, ('W', 1.05), 0), b=F((0, 0.5, 1.0), 0, 72, ('W', 0.97), 6),
                sweep=('top', 0.6, 0.5, False)),
    "front_push": dict(label="Front Push", seconds=3.1, lens=60, fstop=5.6,
                       a=F((0, 0, 0.42), 0, 4, ('W', 2.6)), b=F((0, 0, 0.42), 0, 5, ('W', 1.55)),
                       whip_out=dict(zoom=0.5, roll=14, el=-3, aim=(0, 0, -0.1)),
                       sweep=('top', 1.5, 0.42, False), soft=(1.0, 0.75, 0.8)),
    "side_slide": dict(label="Side Slide", seconds=1.75, lens=22, fstop=4.0,
                       a=F((1.0, 0.55, 0.28), 60, 1.5, ('L', 0.36), -6), b=F((1.0, -0.35, 0.32), 114, 2.5, ('L', 0.4), 4),
                       whip_in=dict(az=-28, zoom=0.7, roll=-16, aim=(0, 0.5, 0)),
                       whip_out=dict(az=22, zoom=0.75, roll=14, aim=(0, -0.4, 0)),
                       sweep=('side', 1.3, 0.5, True)),
    "wheel_macro": dict(label="Wheel Macro", seconds=1.05, lens=85, fstop=2.8, snap=True,
                        a=F((1.0, -0.60, 0.27), 92, 0, ('H', 0.72)), b=F((1.0, -0.60, 0.33), 86, 0, ('H', 0.95)),
                        whip_in=dict(zoom=0.8, roll=-20), sweep=('side', 0.9, 0.4, False)),
    "rear_orbit": dict(label="Rear Orbit", seconds=1.75, lens=50, fstop=4.0, ease='out',
                       a=F((0.35, -1.0, 0.6), 168, 8, ('W', 0.8), 10), b=F((0.1, -0.6, 0.5), 140, 6, ('W', 1.3), 0),
                       whip_in=dict(az=30, roll=22, zoom=0.8), sweep=('top', 1.2, 0.45, True)),
    "glass": dict(label="Glass Macro", seconds=1.05, lens=85, fstop=2.8, snap=True,
                  a=F((0, 0.18, 0.92), 20, 24, ('W', 0.75), -8), b=F((0, 0.18, 0.92), 10, 24, ('W', 0.7), -5),
                  sweep=('top', 1.0, 0.45, False)),
    "front_pull": dict(label="Front Pull", seconds=1.75, lens=50, fstop=5.6, ease=('out', 4),
                       a=F((0, 0.9, 0.3), 0, 2, ('W', 0.9)), b=F((0, 0, 0.42), 0, 5, ('W', 2.2)),
                       sweep=('top', 1.2, 0.55, True)),
    "profile_end": dict(label="Profile", seconds=1.0, lens=100, fstop=8.0,
                        a=F((0, 0, 0.42), 90, 1.5, ('L', 1.22)), b=F((0, 0, 0.42), 90, 1.5, ('L', 1.28)),
                        sweep=('side', 1.1, 0.5, False)),
}
# Studio Noir: slow pushes, no whips, and a light of its own on every shot
SHOTS.update({
    "noir_front": dict(label="Silhouette", seconds=2.7, lens=85, fstop=8.0,
                       a=F((0, 0, 0.5), 0, 1.5, ('W', 1.5)), b=F((0, 0, 0.5), 0, 1.5, ('W', 1.32)),
                       noir=dict(preset='SILHOUETTE', glide=0.75, delay=0.0, set={"softbox": {"Softbox": True}}), soft=(0.8, 1.9, 0.7)),
    "noir_three_quarter": dict(label="Three Quarter", seconds=0.95, lens=50, fstop=5.6,
                               a=F((0, 0.1, 0.4), 42, 4, ('L', 1.12)), b=F((0, 0.1, 0.4), 38, 4, ('L', 1.06)),
                               noir=dict(preset='EDGES', set={"noir": {"Contour Left": True, "Contour Right": True, "Contour Strength": 25.0}})),
    "noir_nose": dict(label="Nose", seconds=1.45, lens=70, fstop=4.0,
                      a=F((0.2, 0.8, 0.6), 62, 13, ('L', 0.5)), b=F((0.2, 0.8, 0.6), 56, 13, ('L', 0.47)),
                      noir=dict(preset='VEIL', side='LEFT', strength=1.6)),
    "noir_rear": dict(label="Rear", seconds=0.95, lens=70, fstop=4.0,
                      a=F((0.1, -0.95, 0.7), 168, 8, ('W', 1.0)), b=F((0.1, -0.95, 0.7), 162, 8, ('W', 0.95)),
                      noir=dict(preset='CONTOUR', set={"noir": {"Edge Strength": 120.0}})),
    "noir_hood": dict(label="Bonnet", seconds=0.75, lens=60, fstop=4.0,
                      a=F((0.2, 0.7, 0.75), 36, 28, ('W', 0.9)), b=F((0.2, 0.7, 0.75), 31, 28, ('W', 0.86)),
                      noir=dict(preset='VEIL', side='RIGHT')),
    "noir_wide": dict(label="Other Side", seconds=0.85, lens=50, fstop=5.6,
                      a=F((0, 0.1, 0.4), -44, 5, ('L', 1.2)), b=F((0, 0.1, 0.4), -40, 5, ('L', 1.14)),
                      noir=dict(preset='STUDIO', halo=0.0)),
    "noir_quarter": dict(label="Front Quarter", seconds=1.65, lens=85, fstop=4.0,
                         a=F((0.75, 0.85, 0.62), 22, 3, ('W', 0.62)), b=F((0.75, 0.85, 0.62), 18, 3, ('W', 0.58)),
                         noir=dict(preset='VEIL', set={"stage": {"Wall Glow": noir.HALO}, "noir": {"Contour Right": True}})),
    "noir_flank": dict(label="Flank Macro", seconds=0.85, lens=100, fstop=2.8, snap=True,
                       a=F((1.0, 0.1, 0.55), 72, 12, ('L', 0.2), -18), b=F((1.0, 0.1, 0.55), 68, 12, ('L', 0.19), -18),
                       noir=dict(preset='EDGES', side='LEFT', set={"noir": {"Edge Top": False, "Edge Turn": math.radians(80.0)}})),
    "noir_profile": dict(label="Profile", seconds=1.45, lens=100, fstop=8.0,
                         a=F((0, 0, 0.5), 90, 1.5, ('L', 1.3)), b=F((0, 0, 0.5), 90, 1.5, ('L', 1.22)),
                         noir=dict(preset='SWEEP'), sweep=('side', 1.3, 0.5, False)),
})
SEQUENCES = {
    'NOIR': ("noir_front", "noir_three_quarter", "noir_nose", "noir_rear", "noir_hood", "noir_wide", "noir_quarter", "noir_flank",
             "noir_profile"),
    'SHOWREEL': ("profile", "wheel_flash", "rear", "badge", "wheel_low", "tail_high", "top", "front_push", "side_slide",
                 "wheel_macro", "rear_orbit", "glass", "front_pull", "profile_end"),
    'SHORT': ("profile", "wheel_low", "front_push", "side_slide", "rear_orbit", "profile_end"),
}
# what a sequence changes on the studio, saved to be put back: the wall stands still on the far side of the profile shots
KEYED = {"bars": ("Start Frame", "Duration", "Reverse", "Smooth", "Bars", "Angle", "Top Bar", "Left Bar", "Right Bar", "Rim"),
         "softbox": ("Softbox Strength", "Fade In", "Start Frame", "Softbox"),
         "stage": ("Angle", "Wall Glow", "Fade In", "Start Frame", "Grow"),
         "noir": tuple(noir.BASE["noir"]) + ("Glide", "Start Frame", "Duration", "Loop", "Auto Focus", "Focus", "Follow Camera", "Angle")}


# ------------------------------------------------------------------ the move of one shot
def _ease(kind, t):
    power = 3
    if isinstance(kind, tuple):
        kind, power = kind
    if kind == 'linear':
        return t                                                             # past the last frame it keeps going: the half frame of a cut
    c = min(max(t, 0.0), 1.0)
    if kind == 'smooth':
        return c * c * (3 - 2 * c)
    if kind == 'out':
        return 1 - (1 - c) ** power
    return c ** power


def _resolve(shot, dims):
    """The two framings of a shot in the studio frame, in scene units."""
    scale = Vector((dims.x * 0.5, dims.y * 0.5, dims.z))
    unit = {'W': dims.x, 'L': dims.y, 'H': dims.z}
    out = dict(shot)
    for k in ("a", "b"):
        f = dict(shot[k])
        f["aim"] = Vector([f["aim"][i] * scale[i] for i in range(3)])
        f["span"] = unit[f["span"][0]] * f["span"][1]
        out[k] = f
    for k in ("whip_in", "whip_out"):
        if shot.get(k):
            w = dict(shot[k])
            w["aim"] = Vector([w.get("aim", (0, 0, 0))[i] * scale[i] for i in range(3)])
            out[k] = w
    return out


def _framing(shot, t, power=6):
    """What the camera aims at and from where, at the share `t` of the shot (0 at its first frame, 1 at its last)."""
    a, b = shot["a"], shot["b"]
    u = _ease(shot.get("ease", 'linear'), t)
    aim = a["aim"].lerp(b["aim"], u)
    az, el, roll = (a[k] + (b[k] - a[k]) * u for k in ("az", "el", "roll"))
    span = math.exp(math.log(a["span"]) + (math.log(b["span"]) - math.log(a["span"])) * u)
    for whip, w in ((shot.get("whip_in"), max(0.0, 1.0 - t) ** power), (shot.get("whip_out"), max(0.0, t) ** power)):
        if whip:
            az += whip.get("az", 0.0) * w
            el += whip.get("el", 0.0) * w
            roll += whip.get("roll", 0.0) * w
            span *= whip.get("zoom", 1.0) ** w
            aim = aim + whip["aim"] * w
    return aim, az, el, roll, span


def _place(aim, az, el, roll, span, lens, aspect, front, side, floor):
    """Position, rotation and distance to the aim of a camera, in the studio frame."""
    half = math.atan(18.0 * min(1.0, aspect) / lens)                         # half the horizontal field of view
    dist = span / (2 * math.tan(half))
    az, el = math.radians(az), math.radians(el)
    mirror = Vector((side, front, 1.0))
    aim = Vector([aim[i] * mirror[i] for i in range(3)])
    way = Vector((math.sin(az) * math.cos(el) * side, math.cos(az) * math.cos(el) * front, math.sin(el)))
    pos = aim + way * dist
    pos.z = max(pos.z, floor)
    rot = (aim - pos).to_track_quat('-Z', 'Y') @ Quaternion((0.0, 0.0, 1.0), math.radians(roll) * side * front)
    return pos, rot, (aim - pos).length, half


def _hit(target, depsgraph, origin, direction):
    """Where a ray from `origin` first meets the target (world space), or None."""
    best = None
    direction = direction.normalized()
    for o in core.family(target):
        if o.type != 'MESH' or o.get(core.TAG):
            continue
        ev = o.evaluated_get(depsgraph)
        inv = ev.matrix_world.inverted_safe()
        local = inv.to_3x3() @ direction
        if local.length < 1e-12:
            continue
        try:
            ok, where, _normal, _face = ev.ray_cast(inv @ origin, local.normalized())
        except RuntimeError:
            continue
        if ok:
            p = ev.matrix_world @ where
            d = (p - origin).dot(direction)
            if d > 0 and (best is None or d < best[0]):
                best = (d, p)
    return best[1] if best else None


def _shake(frame, seed):
    def wave(k, f1, f2):
        return 0.6 * math.sin(frame * f1 + seed * 1.7 + k) + 0.4 * math.sin(frame * f2 + seed * 0.9 + 2.3 * k)
    return wave(0.0, 0.19, 0.43), wave(1.3, 0.23, 0.37), wave(2.9, 0.13, 0.31)


# ------------------------------------------------------------------ building and clearing
def camera_of(target):
    return next((o for o in bpy.data.objects if o.type == 'CAMERA' and o.get(core.SHOTS) == target.name), None)


def _blur_holders(scene):
    """Where the position of the shutter is set: the render settings since Blender 4.2, the Cycles settings before."""
    return [h for h in (scene.render, getattr(scene, "cycles", None)) if h is not None and hasattr(h, "motion_blur_position")]


def _aim_studio(target, cam):
    """The backdrop and the rim light turn to the far side of the target, as seen from `cam`."""
    for part in ("stage", "bars", "noir"):
        mod = core.part_modifier(target, part)
        if mod:
            core.set_input(mod, core.input_id(mod.node_group, "Camera"), cam)
            core.part_of(target, part).update_tag()


def _modifier_curves(obj):
    return [(curves, fc) for curves in core._channels(obj) for fc in curves if fc.data_path.startswith("modifiers[")]


def clear(context, target):
    """Takes the camera sequence of `target` away: its camera, its markers and the keys on the studio. True if there was one."""
    scene = context.scene
    cam = camera_of(target)
    for part, names in KEYED.items():
        obj = core.part_of(target, part)
        if obj is None:
            continue
        for curves, fc in _modifier_curves(obj):
            curves.remove(fc)
        mod = core.sweep_modifier(obj, core.group_of(part))
        before = obj.get(core.BEFORE)
        if mod and before:
            for name, value in json.loads(before).items():
                core.set_input(mod, core.input_id(mod.node_group, name), value)
            del obj[core.BEFORE]
        obj.update_tag()
    for m in [m for m in scene.timeline_markers if m.name.startswith(MARK)]:
        scene.timeline_markers.remove(m)
    blur = scene.get(BLUR)
    if blur:
        scene.render.use_motion_blur, scene.render.motion_blur_shutter = bool(blur[0]), blur[1]
        for h in _blur_holders(scene):
            h.motion_blur_position = ('START', 'CENTER', 'END')[int(blur[2])]
        del scene[BLUR]
    if cam is None:
        return False
    previous = bpy.data.objects.get(cam.get(PREVIOUS, ""))
    _aim_studio(target, previous)
    if scene.camera == cam:
        scene.camera = previous
    data = cam.data
    actions = {x.animation_data.action.name for x in (cam, data) if x.animation_data and x.animation_data.action}
    bpy.data.objects.remove(cam)                                             # since Blender 4.4 the camera and its lens share one action
    if data.users == 0:
        bpy.data.cameras.remove(data)
    for name in actions:
        act = bpy.data.actions.get(name)
        if act is not None and act.users == 0:
            bpy.data.actions.remove(act)
    return True


def build(context, target, sequence='SHOWREEL', start=None, speed=1.0, flip_front=False, flip_side=False, handheld=0.5,
          dof=True, motion_blur=True, lights=True, set_range=True):
    """Films `target` with the shots of `sequence` (a key of SEQUENCES or a list of shot names or shot dicts), cut one
    after the other from `start`. `speed` over 1 shortens every shot. Returns (camera, [(label, first frame, last frame)]).
    Running it again replaces the sequence."""
    scene = context.scene
    names = SEQUENCES[sequence] if isinstance(sequence, str) else sequence
    clear(context, target)
    context.view_layer.update()
    depsgraph = context.evaluated_depsgraph_get()
    rig, dims = core.fit(target, depsgraph)
    front, side = (-1.0 if flip_front else 1.0), (-1.0 if flip_side else 1.0)
    start = scene.frame_start if start is None else start
    fps = scene.render.fps / scene.render.fps_base
    aspect = scene.render.resolution_x / max(1, scene.render.resolution_y)
    floor = 0.012 * dims.y

    tag = target.name
    data = bpy.data.cameras.new(tag + " Sweep Shots")
    data.sensor_width, data.sensor_fit = 36.0, 'AUTO'
    cam = bpy.data.objects.new(data.name, data)
    cam[core.TAG] = cam[core.SHOTS] = tag
    cam[PREVIOUS] = scene.camera.name if scene.camera else ""
    core._collection(scene).objects.link(cam)
    cam.parent = target
    cam.matrix_parent_inverse = target.matrix_world.inverted_safe() @ rig     # its keys are written in the studio frame
    cam.rotation_mode = 'QUATERNION'
    data.dof.use_dof = dof
    data.clip_end = 200.0 * dims.y

    cuts, frame, nearest = [], start, None
    plans = []
    for index, item in enumerate(names):
        shot = _resolve(SHOTS[item] if isinstance(item, str) else item, dims)
        count = max(2, round(shot["seconds"] * fps / max(speed, 1e-3)))
        if shot.get("snap"):                                                 # macros: the aim sticks to the skin of the target
            for k in ("a", "b"):
                f = shot[k]
                pos, _rot, _dist, _half = _place(f["aim"], f["az"], f["el"], f["roll"], f["span"], shot["lens"], aspect, front, side, floor)
                mirror = Vector((side, front, 1.0))
                aim = Vector([f["aim"][i] * mirror[i] for i in range(3)])
                hit = _hit(target, depsgraph, rig @ pos, rig.to_3x3() @ (aim - pos))
                if hit is not None:
                    local = rig.inverted() @ hit
                    f["aim"] = Vector([local[i] * mirror[i] for i in range(3)])
        plans.append((index, shot, frame, count))
        cuts.append((shot.get("label", str(index + 1)), frame, frame + count - 1))
        frame += count
    end = frame - 1

    previous = None
    for index, shot, first, count in plans:
        steps = [first + i for i in range(count)] + [first + count - 0.5]     # the half frame after the last: motion blur into the cut
        for f in steps:
            t = (f - first) / max(1, count - 1)
            aim, az, el, roll, span = _framing(shot, t)
            pos, rot, dist, half = _place(aim, az, el, roll, span, shot["lens"], aspect, front, side, floor)
            if handheld > 0:
                amp = handheld * half * 0.024
                p, y, r = _shake(f, index)
                rot = rot @ Euler((p * amp, y * amp, r * amp * 0.6), 'XYZ').to_quaternion()
            if previous is not None and rot.dot(previous) < 0:
                rot.negate()
            previous = rot.copy()
            nearest = dist if nearest is None else min(nearest, dist)
            cam.location, cam.rotation_quaternion = pos, rot
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_quaternion", frame=f)
            data.lens, data.dof.focus_distance, data.dof.aperture_fstop = shot["lens"], dist, shot.get("fstop", 4.0)
            for path in ("lens", "dof.focus_distance", "dof.aperture_fstop"):
                data.keyframe_insert(path, frame=f)
    for owner in (cam, data):
        for fc in core.fcurves_of(owner):
            for key in fc.keyframe_points:
                key.interpolation = 'LINEAR' if abs(key.co.x - round(key.co.x)) < 1e-3 else 'CONSTANT'
            fc.update()
    data.clip_start = max(1e-4, 0.02 * (nearest or dims.y))

    parts = {}
    for part, names in KEYED.items():
        obj = core.part_of(target, part)
        mod = core.sweep_modifier(obj, core.group_of(part)) if obj else None
        if mod is not None:
            obj[core.BEFORE] = json.dumps({n: _plain(core.get_input(mod, core.input_id(mod.node_group, n))) for n in names})
            parts[part] = (obj, mod)
    if lights:
        _light_keys(parts, plans, dims, fps, speed, front)
        _noir_keys(parts, plans, dims, front, side)
        _hold(parts)
    _aim_studio(target, cam)
    core.set_angle(target, math.atan2(-side, 0.0))                           # a wall that stands still: behind the profile shots
    for i, (label, first, _last) in enumerate(cuts):
        scene.timeline_markers.new(f"{MARK}{i + 1:02d} {label}", frame=first)
    scene.camera = cam
    if set_range:
        scene.frame_start, scene.frame_end = start, end
    if motion_blur:
        holders = _blur_holders(scene)
        position = ('START', 'CENTER', 'END').index(holders[0].motion_blur_position) if holders else 1
        scene[BLUR] = [float(scene.render.use_motion_blur), scene.render.motion_blur_shutter, float(position)]
        scene.render.use_motion_blur, scene.render.motion_blur_shutter = True, 0.5
        for h in holders:
            h.motion_blur_position = 'START'                                 # the shutter opens on the frame: nothing of the next shot in a cut
    scene.frame_set(start)
    return cam, cuts


def _plain(value):
    """A value of a modifier input as JSON can keep it: vectors as lists."""
    return list(value) if hasattr(value, "__len__") and not isinstance(value, str) else value


def _light_keys(parts, plans, dims, fps, speed, front):
    """Keys the studio at the first frame of every shot: the bar the shot asks for crosses its aim when it says, the
    softbox comes up when it says."""
    bars, soft = parts.get("bars"), parts.get("softbox")
    if bars:
        overshoot = core.get_input(bars[1], core.input_id(bars[1].node_group, "Overshoot"))
        reach = dims.y * (0.5 + overshoot)
    base = json.loads(soft[0][core.BEFORE])["Softbox Strength"] if soft else 0.0
    for _index, shot, first, count in plans:
        if bars and shot.get("sweep"):
            which, seconds, at, reverse = shot["sweep"]
            duration = max(2, round(seconds * fps / max(speed, 1e-3)))
            y = _framing(shot, at)[0].y * front                              # where the shot looks when the bar must be there
            u = min(max((y + reach) / (2 * reach), 0.0), 1.0)
            u = 1.0 - u if reverse else u
            offset = 0.0 if which == 'top' else 0.5                          # the side bars run half a sweep after the top bar
            begin = first + at * (count - 1) - ((u - offset) % 1.0) * duration
            for name, value in (("Start Frame", int(round(begin))), ("Duration", duration), ("Reverse", bool(reverse)),
                                ("Smooth", 0.0), ("Bars", 1)):
                core.key_input(bars[0], bars[1], name, value, first)
        if soft:
            factor, delay, fade = shot.get("soft", (1.0, 0.0, 0.0))
            for name, value in (("Softbox Strength", base * factor), ("Fade In", int(round(fade * fps / max(speed, 1e-3)))),
                                ("Start Frame", int(round(first + delay * fps / max(speed, 1e-3))))):
                core.key_input(soft[0], soft[1], name, value, first)


def _noir_keys(parts, plans, dims, front, side):
    """Studio Noir, shot by shot: the preset the shot asks for is keyed at its first frame, on the four objects of the
    studio. Its glide starts with the shot and lasts as long, and its lamps stand round what the shot aims at."""
    if "noir" not in parts:
        return
    for _index, shot, first, count in plans:
        spec = dict(shot.get("noir") or {})
        if not spec:
            continue
        preset, extra = spec.pop("preset"), spec.pop("set", None)
        begin = first + round(spec.pop("delay", -0.1) * count)                # by default the lamps are already coming up at the cut
        frames = max(2, first + round(spec.pop("glide", 1.0) * count) - begin)
        values = noir.resolve(preset, frames=frames, start=begin, loop=False, extra=extra, **spec)
        if side * front < 0:                                                 # filmed in a mirror: left and right swap
            noir.mirror(values)
        aim = _framing(shot, 0.5)[0]
        values["noir"].update({"Follow Camera": True, "Auto Focus": False,
                               "Focus": (aim.x * side / (dims.x * 0.5), aim.y * front / (dims.y * 0.5), aim.z / dims.z)})
        for part, inputs in values.items():
            if part in parts:
                for name, value in inputs.items():
                    core.key_input(parts[part][0], parts[part][1], name, value, first)


def _hold(parts):
    """Held keys: nothing drifts between two shots."""
    for obj, _mod in parts.values():
        for _curves, fc in _modifier_curves(obj):
            for key in fc.keyframe_points:
                key.interpolation = 'CONSTANT'
            fc.update()
        obj.update_tag()
