# SPDX-License-Identifier: GPL-3.0-or-later
"""Studio Noir: the presets. A black object in the dark, on a mirror floor, almost without colour, and light that is
set again for every camera angle. Four kinds of light make it:
  the halo     a white glow on the wall, always behind the object: in front of it the object is a black outline, and
               the halo grows as it comes up
  contours     tall narrow lamps behind the object, on each side of the picture: a rim of light round its outline
  edges        long, very thin lamps beside the object and above it: a sharp line of light along every edge
  the veil     a large soft lamp above, that comes on as it slides towards the camera: it wipes over a surface and shows it
The lamps stand round what the camera looks at (in front of it, to its left, behind its subject), so every angle gets
its light; the camera never sees them, and neither does the mirror floor: only their reflections on the object exist.

A preset says which of them are on, for each of the four objects of the studio. `apply` sets it on a target, with a
few knobs (strength, side, height, frames of the glide); a camera sequence keys one preset on every shot."""
from . import core

# everything a preset decides, as it is when the preset does not mention it
BASE = {
    "stage": {"Wall Glow": 0.0, "Fade In": 0, "Grow": 0.0},
    "softbox": {"Softbox": False},
    "bars": {"Top Bar": False, "Left Bar": False, "Right Bar": False, "Rim": False},
    "noir": {"Contour Left": False, "Contour Right": False, "Edge Left": False, "Edge Right": False, "Edge Top": False, "Veil": False,
             "Strength": 1.0, "Contour Strength": 45.0, "Contour Height": 0.5, "Edge Strength": 120.0, "Edge Height": 0.45, "Edge Turn": 0.0,
             "Veil Strength": 12.0, "Veil Side": 1.0, "Veil Height": 0.5},
}
HALO = core.LOOKS['NOIR']["Wall Glow"]
PRESETS = {
    # the object is a black outline in front of the halo, which grows: only what shines by itself can be read
    'SILHOUETTE': {"stage": {"Wall Glow": HALO, "Grow": 0.75, "Fade In": 1}},
    # a line of light on every edge: both sides and the top
    'EDGES': {"noir": {"Edge Left": True, "Edge Right": True, "Edge Top": True}},
    # a rim of light round the outline, the halo very low behind it
    'CONTOUR': {"stage": {"Wall Glow": HALO * 0.06}, "noir": {"Contour Left": True, "Contour Right": True, "Edge Top": True, "Edge Strength": 70.0}},
    # the veil wipes over the surface the camera looks at, a line on the far side
    'VEIL': {"noir": {"Veil": True, "Edge Right": True, "Edge Strength": 70.0}},
    # everything at once, lower: the halo, the rims, the lines and the veil
    'STUDIO': {"stage": {"Wall Glow": HALO * 0.6},
               "noir": {"Contour Left": True, "Contour Right": True, "Edge Left": True, "Edge Right": True, "Edge Top": True, "Veil": True,
                        "Contour Strength": 30.0, "Edge Strength": 80.0, "Veil Strength": 8.0}},
    # the outline in front of the halo, and a standing bar that runs along the side: wheels and doors come out one after the other
    'SWEEP': {"stage": {"Wall Glow": HALO}, "bars": {"Left Bar": True, "Right Bar": True}},
}
ITEMS = (('SILHOUETTE', "Silhouette", "A black outline in front of a white halo that grows: only what shines by itself can be read"),
         ('EDGES', "Edges", "Long thin lamps out of the picture: a sharp line of light along every edge"),
         ('CONTOUR', "Contour", "Tall narrow lamps behind the object, on each side: a rim of light round its outline"),
         ('VEIL', "Veil", "A large soft lamp that comes on as it slides: it wipes over the surface the camera looks at"),
         ('STUDIO', "Studio", "Everything at once: the halo, the rims, the lines and the veil"),
         ('SWEEP', "Sweep", "The outline in front of the halo, and a standing bar of light that runs along the side"))
SIDES = (('BOTH', "Both", "Lamps on both sides of the picture"), ('LEFT', "Left", "Only the lamps on the left of the camera"),
         ('RIGHT', "Right", "Only the lamps on the right of the camera"))
HEIGHTS = ("Contour Height", "Edge Height", "Veil Height")


def merge(*layers):
    out = {part: dict(values) for part, values in BASE.items()}
    for layer in layers:
        for part, values in (layer or {}).items():
            out.setdefault(part, {}).update(values)
    return out


def resolve(preset, strength=1.0, halo=1.0, side='BOTH', height=1.0, frames=36, start=1, loop=True, extra=None):
    """What a preset sets, for each object of the studio: {part: {input: value}}. `extra` is laid over the preset.
      strength  scales the lamps        halo   scales the halo         height  scales how high the lamps stand
      side      'BOTH', or 'LEFT' / 'RIGHT': the lamps of one side of the camera only, the veil coming from that side
      frames    how long the glide lasts (the halo of Silhouette takes that long to grow), from `start`; `loop`: again and again"""
    out = merge(PRESETS[preset], extra)
    lamps, stage = out["noir"], out["stage"]
    if side != 'BOTH':
        for name in ("Contour ", "Edge "):
            left, right = lamps[name + "Left"], lamps[name + "Right"]
            if left and right:                                               # lamps on both sides: one of them stays
                lamps[name + "Left"], lamps[name + "Right"] = side == 'LEFT', side == 'RIGHT'
            elif side == 'RIGHT':                                            # a one-sided preset is written for the left
                lamps[name + "Left"], lamps[name + "Right"] = right, left
        if side == 'RIGHT':
            lamps["Veil Side"] = -lamps["Veil Side"]
    lamps["Strength"] = lamps["Strength"] * strength
    for name in HEIGHTS:
        lamps[name] = lamps[name] * height
    lamps.update({"Glide": True, "Start Frame": int(start), "Duration": max(2, int(frames)), "Loop": bool(loop)})
    stage["Wall Glow"] = stage["Wall Glow"] * halo
    if stage["Fade In"]:                                                     # the halo comes up over the glide
        stage["Fade In"] = max(1, int(frames))
    stage["Start Frame"] = int(start)
    return out


def mirror(values):
    """Swaps left and right in what `resolve` gave: for a shot filmed from the other side."""
    lamps = values["noir"]
    for name in ("Contour ", "Edge "):
        lamps[name + "Left"], lamps[name + "Right"] = lamps[name + "Right"], lamps[name + "Left"]
    lamps["Veil Side"] = -lamps["Veil Side"]
    return values


def apply(context, target, preset='STUDIO', **knobs):
    """Lights `target` with a preset of Studio Noir. It makes the studio if the target has none, and switches it to
    the noir look if it wears another one."""
    if not core.rigs_of(target):
        core.create(context, target)
    if core.part_of(target, "noir") is None:                                 # a studio of an older version of the add-on
        raise ValueError("This studio was made by an older version: click Rebuild first")
    if core.look_of(target) != 'NOIR':
        core.apply_look(target, 'NOIR')
    values = resolve(preset, **knobs)
    for part, inputs in values.items():
        core.set_part(target, part, inputs)
    return values


def set_look(context, target, look):
    """One of the looks of core.LOOKS; Studio Noir comes with its Studio preset."""
    core.apply_look(target, look)
    if look == 'NOIR' and core.part_of(target, "noir") is not None:
        apply(context, target, 'STUDIO', start=context.scene.frame_start)
