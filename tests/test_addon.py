"""Checks Light Sweep end to end in a background Blender.
Usage: blender -b --factory-startup --python tests/test_addon.py -- [--out folder] [--render] [--samples 32] [--pct 40]
                                                                    [--only car,monkey,box] [--frames 1,13,25,37] [--car path.glb]
For each target: one click, then the softbox and the bars must exist around the target, the bars must sweep by default
and stand still with Sweep off, the backdrop must lie on the floor under the target with its glow on the far side from
the camera. In the red studio the glow must drift with the frame and follow the camera when it moves; in the black
studio it must stand still. The rim light must sit above the target. Camera Move and Camera Sequence must film the
target and leave nothing behind when they are taken away. The presets of Studio Noir must put their lamps where the
camera needs them (rims behind the target, one on each side; edge lamps on the side asked for), bring them up over
the glide, follow the camera, and give the other looks their lights back. Refit and Remove must work. With --render,
a few Cycles stills per target."""
import math
import os
import sys

import bpy
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import light_sweep as ls                                                     # noqa: E402
from light_sweep import core, noir, shots                                    # noqa: E402

A = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = lambda k, d: type(d)(A[A.index(k) + 1]) if k in A else d
OUT = opt("--out", os.path.join(ROOT, "tests", "out"))
RENDER = "--render" in A
ONLY = opt("--only", "car,monkey,box").split(",")
FRAMES = [int(x) for x in opt("--frames", "1,13,25,37").split(",")]
CAR = opt("--car", "")                                                       # a glTF car of your own: without one, the car is skipped
if not os.path.isfile(CAR):
    ONLY = [k for k in ONLY if k != "car"]
os.makedirs(OUT, exist_ok=True)
ls.register()
FAILS = []


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        FAILS.append(what)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        ls.register()
    except ValueError:                                                       # still registered: the factory reset keeps add-on classes
        pass
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y = 1080, 1350
    return sc


def glossy(name, colour, rough=0.08):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = colour
    p.inputs["Roughness"].default_value = rough
    if "Coat Weight" in p.inputs:
        p.inputs["Coat Weight"].default_value = 1.0
    return m


def car(sc):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=CAR)
    new = [o for o in bpy.data.objects if o not in before]
    roots = [o for o in new if o.parent is None]
    root = roots[0]
    if len(roots) > 1:                                                       # gather loose roots under one empty
        root = bpy.data.objects.new("Car", None)
        sc.collection.objects.link(root)
        for o in roots:
            o.parent = root
    root.rotation_euler.z += math.radians(25)                                # not aligned with the world: the rig must follow
    bpy.context.view_layer.update()
    lo, hi = core.measure(root, bpy.context.evaluated_depsgraph_get())
    root.scale *= 4.5 / max(hi - lo)                                         # the glb comes in tiny: a real car is 4.5 m long
    return root


def monkey(sc):
    bpy.ops.mesh.primitive_monkey_add(size=2.0, location=(4.0, -2.0, 1.0))
    ob = bpy.context.active_object
    ob.modifiers.new("Smooth", 'SUBSURF').levels = 2
    bpy.ops.object.shade_smooth()
    ob.data.materials.append(glossy("Black Gloss", (0.02, 0.02, 0.02, 1)))
    return ob


def box(sc):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-3.0, 5.0, 0.5))
    ob = bpy.context.active_object
    ob.scale = (3.0, 0.8, 0.6)                                               # longest along X: the rig must turn
    ob.rotation_euler.z = math.radians(-30)
    bpy.ops.object.modifier_add(type='BEVEL')
    ob.modifiers[-1].width, ob.modifiers[-1].segments = 0.08, 4
    bpy.ops.object.shade_smooth()
    ob.data.materials.append(glossy("Silver", (0.6, 0.6, 0.62, 1), 0.12))
    return ob


def world_box(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    pts = [ev.matrix_world @ v.co for v in ev.data.vertices]
    if not pts:
        return None
    lo = Vector(map(min, *[(p.x, p.y, p.z) for p in pts])) if len(pts) > 1 else pts[0]
    hi = Vector(map(max, *[(p.x, p.y, p.z) for p in pts])) if len(pts) > 1 else pts[0]
    return lo, hi, len(pts), ev


def target_box(target):
    dg = bpy.context.evaluated_depsgraph_get()
    return core.measure(target, dg)                                          # world box


def run(kind):
    print(f"== {kind}")
    sc = reset()
    lamp = bpy.data.objects.new("Old Lamp", bpy.data.lights.new("Old Lamp", 'POINT'))
    sc.collection.objects.link(lamp)
    target = {"car": car, "monkey": monkey, "box": box}[kind](sc)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = target
    target.select_set(True)
    r = bpy.ops.light_sweep.add()
    check(r == {'FINISHED'}, "one click finishes")
    sm0 = core.part_modifier(target, "stage")
    check(not core.get_input(sm0, core.input_id(sm0.node_group, "Follow Camera")), "the default look is the black studio, which stands still")
    check(bpy.ops.light_sweep.look(look='RED') == {'FINISHED'}, "the Red Studio button works")
    rigs = core.rigs_of(target)
    soft, bars, stage = (core.part_of(target, part) for part in ("softbox", "bars", "stage"))
    check(None not in (soft, bars, stage) and soft.name.endswith("Sweep Lights") and bars.name.endswith("Sweep Bars"),
          "the studio is a softbox, bars and a stage")
    check(sc.camera is not None and abs(sc.camera.data.lens - 100.0) < 1e-3, "a camera was added, on a 100 mm lens")
    check(sc.render.engine == 'CYCLES', "Cycles is on")
    check(soft.light_linking.receiver_collection is not None and bars.light_linking.receiver_collection is not None
          and soft.light_linking.receiver_collection != bars.light_linking.receiver_collection, "the lights light only the target")
    got = world_box(soft)
    check(got is not None and got[2] == 4 and got[0].z > target_box(target)[1].z, "the softbox is one card above the target")
    tree = getattr(sc, "compositing_node_group", None) or (sc.node_tree if getattr(sc, "use_nodes", False) else None)
    check(tree is not None and any(n.bl_idname == "CompositorNodeGlare" for n in tree.nodes), "a bloom was added")
    check(sc.view_settings.view_transform == 'Standard', "Standard view transform")
    check(lamp.hide_render, "the other lights are off for the render")
    tlo, thi = target_box(target)
    tsize = (thi - tlo).length
    centre = (tlo + thi) / 2
    lm = core.sweep_modifier(bars, core.LIGHTS_GROUP)

    def centres():
        out = []
        for f in FRAMES:
            sc.frame_set(f)
            got = world_box(bars)
            check(got is not None and got[2] == 16, f"frame {f}: three bars and the rim light ({got[2] if got else 0} points)")
            if got:
                lo, hi, n, ev = got
                out.append(((lo + hi) / 2).copy())
                check((((lo + hi) / 2) - centre).length < 1.5 * tsize, f"frame {f}: the lights stay around the target")
                check("ls_strength" in ev.data.attributes and "ls_uv" in ev.data.attributes, f"frame {f}: the lights carry their attributes")
        return max((a - b).length for a in out for b in out) if len(out) > 1 else 0

    moved = centres()
    check(moved > 0.05 * tsize, f"the bars sweep with the frame by default ({moved:.2f} for a target of {tsize:.2f})")
    core.set_input(lm, core.input_id(lm.node_group, "Sweep"), False)
    bars.update_tag()
    check(centres() < 1e-4 * tsize, "with Sweep off, the lights stand still")
    core.set_input(lm, core.input_id(lm.node_group, "Sweep"), True)
    bars.update_tag()
    sc.frame_set(FRAMES[0])

    def hotspot():
        """World position of the stage vertex nearest the centre of the wall glow."""
        got = world_box(stage)
        ev = got[3]
        rel, wall = ev.data.attributes["ls_rel"].data, ev.data.attributes["ls_wall"].data
        i = min((k for k in range(len(rel)) if wall[k].value > 0), key=lambda k: Vector(rel[k].vector).length)
        return ev.matrix_world @ ev.data.vertices[i].co, got

    hot, got = hotspot()
    check(got is not None and got[2] > 10000, f"the stage has a backdrop ({got[2]} points)")
    cam = sc.camera.matrix_world.translation
    check((hot - cam).length > (centre - cam).length + 0.2 * tsize, "the wall glow is behind the target, seen from the camera")
    check(abs(got[0].z - tlo.z) < 0.02 * tsize + 1e-3, f"the floor is at the bottom of the target ({got[0].z:.3f} vs {tlo.z:.3f})")
    check(got[1].z > thi.z, "the wall rises above the target")
    for k in ("ls_pool", "ls_foot", "ls_wall", "ls_floor", "ls_rough", "ls_color", "ls_contact"):
        check(k in got[3].data.attributes, f"the backdrop carries {k}")
    check("ls_strength" not in got[3].data.attributes, "the backdrop carries no light of its own")
    evb = bars.evaluated_get(bpy.context.evaluated_depsgraph_get())
    rim = [evb.matrix_world @ v.co for v, c in zip(evb.data.vertices, evb.data.attributes["ls_color"].data) if c.color[1] < 0.5]
    check(len(rim) == 4 and min(p.z for p in rim) > thi.z, "the rim light is a red card above the target, with the bars")
    rim_at = sum(rim, Vector()) / max(1, len(rim))
    check((rim_at - cam).length > (centre - cam).length, "the rim light is behind the target, seen from the camera")
    sc.frame_set(FRAMES[0] + 30)
    hot_later, _ = hotspot()
    check((hot_later - hot).length > 0.2 * tsize, f"the glow drifts with the frame ({(hot_later - hot).length:.2f})")
    sc.frame_set(FRAMES[0])
    old = sc.camera.matrix_world.copy()                                    # the glow follows the camera round the target
    flip = Matrix.Translation(centre) @ Matrix.Rotation(math.pi, 4, 'Z') @ Matrix.Translation(-centre)
    sc.camera.matrix_world = flip @ old
    bpy.context.view_layer.update()
    hot2, _ = hotspot()
    cam2 = sc.camera.matrix_world.translation
    check((hot2 - cam2).length > (centre - cam2).length + 0.2 * tsize and (hot2 - hot).length > 0.5 * tsize,
          "when the camera goes round, the glow moves to stay behind the target")
    sc.camera.matrix_world = old
    bpy.context.view_layer.update()
    if RENDER:
        sc.render.resolution_percentage = opt("--pct", 40)
        sc.cycles.samples = opt("--samples", 32)
        sc.cycles.device = 'CPU'
        sc.cycles.use_denoising = True
        for f in FRAMES:
            sc.frame_set(f)
            sc.render.filepath = os.path.join(OUT, f"{kind}_{f:03d}.png")
            bpy.ops.render.render(write_still=True)
    recv = soft.light_linking.receiver_collection
    om = core.sweep_modifier(soft, core.LIGHTS_GROUP)
    sm = core.sweep_modifier(stage, core.STAGE_GROUP)
    check(stage.name not in recv.objects, "red studio: the softbox does not light the backdrop")
    check(bpy.ops.light_sweep.look(look='WHITE') == {'FINISHED'}, "the White Cyclo button works")
    check(stage.name in recv.objects and core.get_input(sm, core.input_id(sm.node_group, "Paint")) == 1.0,
          "white cyclo: a painted backdrop that the softbox lights")
    check(stage.name not in bars.light_linking.receiver_collection.objects, "white cyclo: the bars still do not light the backdrop")
    sc.frame_set(FRAMES[0])
    ev = stage.evaluated_get(bpy.context.evaluated_depsgraph_get())
    check(all(d.value == 1.0 for d in ev.data.attributes["ls_paint"].data[:50]), "the backdrop carries ls_paint")
    bpy.ops.light_sweep.look(look='RED')
    check(stage.name not in recv.objects and core.get_input(sm, core.input_id(sm.node_group, "Paint")) == 0.0,
          "back to the red studio")
    # soft bars, fade in
    sc.frame_set(FRAMES[0])
    dg = bpy.context.evaluated_depsgraph_get()
    evb = bars.evaluated_get(dg)
    check("ls_edge" in evb.data.attributes and "ls_uv" in evb.data.attributes, "the bars carry their soft edges")
    for mod, obj in ((om, soft), (sm, stage)):
        core.set_input(mod, core.input_id(mod.node_group, "Fade In"), 10)
        core.set_input(mod, core.input_id(mod.node_group, "Start Frame"), FRAMES[0])
        obj.update_tag()
    sc.frame_set(FRAMES[0])
    dg = bpy.context.evaluated_depsgraph_get()
    dark = max(d.value for d in stage.evaluated_get(dg).data.attributes["ls_wall"].data)
    box_dark = max(d.value for d in soft.evaluated_get(dg).data.attributes["ls_strength"].data)
    sc.frame_set(FRAMES[0] + 10)
    dg = bpy.context.evaluated_depsgraph_get()
    lit = max(d.value for d in stage.evaluated_get(dg).data.attributes["ls_wall"].data)
    box_lit = max(d.value for d in soft.evaluated_get(dg).data.attributes["ls_strength"].data)
    check(dark < 1e-6 and lit > 0.3, f"the glow fades in ({dark:.3f} then {lit:.3f})")
    check(box_dark < 1e-6 and box_lit > 1.0, f"the softbox fades in ({box_dark:.3f} then {box_lit:.3f})")
    for mod, obj in ((om, soft), (sm, stage)):
        core.set_input(mod, core.input_id(mod.node_group, "Fade In"), 0)
        obj.update_tag()

    # camera move
    cam = sc.camera
    sc.frame_set(FRAMES[0])
    bpy.context.view_layer.update()
    rest = cam.matrix_world.copy()
    r = bpy.ops.light_sweep.camera_move(orbit=math.radians(60), push=0.5, slide=0.2, start=FRAMES[0], duration=24, handheld=0.5)
    check(r == {'FINISHED'} and core.camera_pivot(cam) is not None, "Camera Move hangs the camera on a pivot")
    pivot = core.camera_pivot(cam)

    def shot(frame):
        sc.frame_set(frame)
        bpy.context.view_layer.update()
        m = cam.matrix_world.copy()
        at = pivot.matrix_world.translation.copy()
        axis = -(m.to_3x3() @ Vector((0, 0, 1))).normalized()
        off = (at - m.translation)
        miss = (off - axis * off.dot(axis)).length / max(off.length, 1e-9)
        return m.translation.copy(), off.length, miss

    p0, d0, miss0 = shot(FRAMES[0])
    p1, d1, miss1 = shot(FRAMES[0] + 24)
    check(abs(d1 / d0 - 0.5) < 0.02, f"the camera pushes in (distance x{d1 / d0:.2f})")
    check((p1 - p0).length > 0.3 * d1, "the camera travels")
    check(miss0 < 0.08 and miss1 < 0.08, f"it keeps aiming at the pivot ({miss0:.3f}, {miss1:.3f})")
    check(tlo.x - tsize < pivot.matrix_world.translation.x < thi.x + tsize, "the pivot is at the target")
    check(cam.data.dof.use_dof and cam.data.dof.focus_object == pivot, "depth of field follows the pivot")
    hot2, _ = hotspot()
    v_cam = Vector((centre.x - p1.x, centre.y - p1.y)).normalized()
    v_hot = Vector((hot2.x - centre.x, hot2.y - centre.y)).normalized()
    check(v_cam.dot(v_hot) > 0.5, "the glow stays behind the target during the move")
    check(bpy.ops.light_sweep.camera_stop() == {'FINISHED'}, "Stop Camera works")
    bpy.context.view_layer.update()
    diff = max(abs(a - b) for ra, rb in zip(cam.matrix_world, rest) for a, b in zip(ra, rb))
    check(cam.parent is None and diff < 1e-4 and not cam.data.dof.use_dof, f"the camera is back where it stood ({diff:.5f})")
    check(not [o for o in bpy.data.objects if o.get(core.PIVOT)], "the pivot is gone")
    sc.frame_set(FRAMES[0])

    # the black studio stands still
    check(bpy.ops.light_sweep.look(look='BLACK') == {'FINISHED'}, "the Black Studio button works")
    sc.frame_set(FRAMES[0])
    bpy.context.view_layer.update()
    still, _ = hotspot()
    sc.frame_set(FRAMES[0] + 30)
    later, _ = hotspot()
    check((later - still).length < 1e-3 * tsize, "black studio: the glow does not drift")
    sc.frame_set(FRAMES[0])
    sc.camera.matrix_world = flip @ old
    bpy.context.view_layer.update()
    turned, _ = hotspot()
    check((turned - still).length < 1e-3 * tsize, "black studio: the glow does not follow the camera")
    check(bpy.ops.light_sweep.aim() == {'FINISHED'}, "Glow Behind works")
    bpy.context.view_layer.update()
    aimed, _ = hotspot()
    cam2 = sc.camera.matrix_world.translation
    check((aimed - cam2).length > (centre - cam2).length + 0.2 * tsize and (aimed - still).length > 0.5 * tsize,
          "Glow Behind puts the glow behind the target for the camera of now")
    sc.camera.matrix_world = old
    bpy.context.view_layer.update()

    # camera sequence
    first_cam, bm = sc.camera, core.sweep_modifier(bars, core.LIGHTS_GROUP)
    duration_before = core.get_input(bm, core.input_id(bm.node_group, "Duration"))
    blur_before = sc.render.use_motion_blur
    r = bpy.ops.light_sweep.shots(sequence='SHOWREEL', start=FRAMES[0])
    seq = shots.camera_of(target)
    check(r == {'FINISHED'} and seq is not None and sc.camera == seq and seq != first_cam, "Camera Sequence films with a camera of its own")
    marks = sorted((m.frame, m.name) for m in sc.timeline_markers if m.name.startswith(shots.MARK))
    check(len(marks) == len(shots.SEQUENCES['SHOWREEL']) and marks[0][0] == FRAMES[0], f"one marker per shot ({len(marks)})")
    check(sc.frame_start == FRAMES[0] and sc.frame_end > marks[-1][0], f"the frame range is the sequence ({sc.frame_start} to {sc.frame_end})")
    radius = 0.5 * tsize

    def view(frame):
        sc.frame_set(frame)
        bpy.context.view_layer.update()
        m = seq.matrix_world
        axis = -(m.to_3x3() @ Vector((0, 0, 1))).normalized()
        off = centre - m.translation
        return m.translation.copy(), (off - axis * off.dot(axis)).length, off.dot(axis)

    worst, low, behind = 0.0, 1e9, False
    for f in range(sc.frame_start, sc.frame_end + 1, 3):
        p, miss, ahead = view(f)
        worst, low, behind = max(worst, miss), min(low, p.z - tlo.z), behind or ahead <= 0
    check(worst < 1.1 * radius and not behind, f"every shot aims at the target (furthest miss {worst / radius:.2f} radius)")
    check(low > 0, f"the camera stays above the floor ({low:.3f})")
    jumps = [(view(f)[0] - view(f - 1)[0]).length for f, _name in marks[1:]]
    check(min(jumps) > 0.05 * tsize, f"every marker is a cut (smallest jump {min(jumps) / tsize:.2f} of the target)")
    keyed = [fc for _c, fc in shots._modifier_curves(bars)]
    check(len(keyed) >= 3 and all(k.interpolation == 'CONSTANT' for fc in keyed for k in fc.keyframe_points),
          f"the bars are keyed at the cuts, held ({len(keyed)} curves)")
    check(sc.render.use_motion_blur and all(h.motion_blur_position == 'START' for h in shots._blur_holders(sc)),
          "motion blur is on, the shutter opening on the frame")
    check(not core.get_input(sm, core.input_id(sm.node_group, "Follow Camera")), "the wall stands still during the sequence")
    sc.frame_set(marks[0][0] + 3)
    bpy.context.view_layer.update()
    hot3, _ = hotspot()
    cam3 = seq.matrix_world.translation
    check((hot3 - cam3).length > (centre - cam3).length + 0.2 * tsize, "the glow is behind the target in the profile shot")
    check(bpy.ops.light_sweep.shots(sequence='SHORT', start=FRAMES[0], flip_front=True, flip_side=True) == {'FINISHED'}
          and len([m for m in sc.timeline_markers if m.name.startswith(shots.MARK)]) == len(shots.SEQUENCES['SHORT'])
          and len([o for o in bpy.data.objects if o.get(core.SHOTS)]) == 1, "running it again replaces the sequence")
    check(bpy.ops.light_sweep.shots_clear() == {'FINISHED'}, "Clear Sequence works")
    check(shots.camera_of(target) is None and sc.camera == first_cam, "the camera of before is back")
    check(not [m for m in sc.timeline_markers if m.name.startswith(shots.MARK)] and not shots._modifier_curves(bars),
          "its markers and its keys are gone")
    check(core.get_input(bm, core.input_id(bm.node_group, "Duration")) == duration_before and sc.render.use_motion_blur == blur_before,
          "the studio and the motion blur are as they were")
    sc.frame_set(FRAMES[0])

    # studio noir
    lamps = core.part_of(target, "noir")
    check(lamps is not None and lamps.name.endswith("Sweep Noir") and not lamps.visible_camera,
          "the studio has a fourth object for the lamps of Studio Noir, hidden from the camera")
    check(lamps.light_linking.receiver_collection is not None and stage.name not in lamps.light_linking.receiver_collection.objects,
          "they light the target and not the floor: the mirror does not show them")
    check(world_box(lamps) is None, "outside Studio Noir they are off")
    nm = core.part_modifier(target, "noir")
    flat = lambda v: Vector((v.x, v.y, 0.0))

    def cards(obj):
        """(centre, height, greatest strength) of every card of a light object, in world space."""
        got = world_box(obj)
        if got is None:
            return []
        ev = got[3]
        pts = [ev.matrix_world @ v.co for v in ev.data.vertices]
        power = [d.value for d in ev.data.attributes["ls_strength"].data]
        return [(sum(pts[i:i + 4], Vector()) / 4, max(p.z for p in pts[i:i + 4]) - min(p.z for p in pts[i:i + 4]), max(power[i:i + 4]))
                for i in range(0, len(pts), 4)]

    def sides(camera):
        away = flat(centre - camera.matrix_world.translation).normalized()
        return away, Vector((-away.y, away.x, 0.0))

    r = bpy.ops.light_sweep.noir(preset='CONTOUR', start=FRAMES[0], frames=20, loop=False)
    check(r == {'FINISHED'} and core.look_of(target) == 'NOIR', "a preset of Studio Noir switches the studio to the noir look")
    check(core.get_input(sm, core.input_id(sm.node_group, "Follow Camera")) and core.get_input(sm, core.input_id(sm.node_group, "Roughness")) < 0.1
          and core.get_input(sm, core.input_id(sm.node_group, "Wall Roughness")) > 0.5, "noir look: a mirror floor, a rough wall, a halo that follows the camera")
    sc.frame_set(FRAMES[0])
    dark = cards(lamps)
    sc.frame_set(FRAMES[0] + 20)
    lit = cards(lamps)
    check(len(lit) == 3, f"Contour: two rims and a top line ({len(lit)} lamps)")
    check(max(c[2] for c in dark) < 1e-6 and min(c[2] for c in lit) > 1.0, "the lamps come up over the glide")
    away, left = sides(sc.camera)
    tall = [c for c in lit if c[1] > 0.3 * tsize]
    check(len(tall) == 2 and all((c[0] - centre).dot(away) > 0 for c in tall)
          and (tall[0][0] - centre).dot(left) * (tall[1][0] - centre).dot(left) < 0, "the rims stand behind the target, one on each side of the picture")
    check(any(c[0].z > thi.z and c[1] < 0.3 * tsize for c in lit), "the top line is a lamp above the target")
    check(world_box(bars) is None and world_box(soft) is None, "the bars, the red rim and the softbox are off in Contour")
    sc.camera.matrix_world = flip @ old
    bpy.context.view_layer.update()
    away2, _left2 = sides(sc.camera)
    tall = [c for c in cards(lamps) if c[1] > 0.3 * tsize]
    check(len(tall) == 2 and all((c[0] - centre).dot(away2) > 0 for c in tall), "when the camera goes round, the rims move to stay behind the target")
    sc.camera.matrix_world = old
    bpy.context.view_layer.update()
    bpy.ops.light_sweep.noir(preset='EDGES', side='LEFT', start=FRAMES[0], frames=20, loop=False)
    sc.frame_set(FRAMES[0] + 20)
    got = cards(lamps)
    low = [c for c in got if c[0].z < thi.z]
    check(len(got) == 2 and len(low) == 1 and (low[0][0] - centre).dot(left) > 0, "Edges on the left: one thin lamp on the left of the camera, one above")
    bpy.ops.light_sweep.noir(preset='SILHOUETTE', start=FRAMES[0], frames=20)
    sc.frame_set(FRAMES[0])
    dg = bpy.context.evaluated_depsgraph_get()
    halo0 = max(d.value for d in stage.evaluated_get(dg).data.attributes["ls_wall"].data)
    sc.frame_set(FRAMES[0] + 20)
    dg = bpy.context.evaluated_depsgraph_get()
    halo1 = max(d.value for d in stage.evaluated_get(dg).data.attributes["ls_wall"].data)
    check(world_box(lamps) is None and halo0 < 1e-6 and halo1 > 0.5, f"Silhouette: no lamp, a halo that comes up ({halo0:.2f} then {halo1:.2f})")
    hot4, _ = hotspot()
    cam4 = sc.camera.matrix_world.translation
    check((hot4 - cam4).length > (centre - cam4).length + 0.2 * tsize, "the halo is behind the target")
    r = bpy.ops.light_sweep.shots(sequence='NOIR', start=FRAMES[0])
    marks = sorted(m.frame for m in sc.timeline_markers if m.name.startswith(shots.MARK))
    check(r == {'FINISHED'} and len(marks) == len(shots.SEQUENCES['NOIR']), f"the Noir sequence has a marker per shot ({len(marks)})")
    keyed = [fc for _c, fc in shots._modifier_curves(lamps)]
    check(len(keyed) > 10 and all(k.interpolation == 'CONSTANT' for fc in keyed for k in fc.keyframe_points),
          f"the lamps are keyed at the cuts, held ({len(keyed)} curves)")
    sc.frame_set(marks[2] - 1)                                               # the end of the three-quarter shot: lines and rims
    check(len(cards(lamps)) == 5 and min(c[2] for c in cards(lamps)) > 1.0, "second shot: three edge lamps and two rims, fully on")
    sc.frame_set(marks[2] + 2)
    check(not core.get_input(nm, core.input_id(nm.node_group, "Auto Focus")), "in a sequence the lamps stand round what each shot aims at")
    bpy.ops.light_sweep.shots_clear()
    check(not shots._modifier_curves(lamps) and core.get_input(nm, core.input_id(nm.node_group, "Auto Focus")),
          "Clear Sequence takes the keys of the lamps away")
    bpy.ops.light_sweep.look(look='BLACK')
    sc.frame_set(FRAMES[0])
    got = world_box(bars)
    check(world_box(lamps) is None and got is not None and got[2] == 16 and world_box(soft) is not None,
          "back in the black studio: the lamps of Studio Noir are off, the softbox, the bars and the rim light are back")
    check(set(noir.PRESETS) == {k for k, _n, _t in noir.ITEMS}, "every preset has its button")

    target.scale *= 2.0
    bpy.ops.light_sweep.refit()
    lo2, hi2 = target_box(target)
    sc.frame_set(FRAMES[0])
    got = world_box(stage)
    check(got[0].z <= lo2.z + 0.02 * (hi2 - lo2).length, "refit follows a scaled target")
    bpy.ops.light_sweep.remove()
    check(not [o for o in core.rigs_of(target) if o.type == 'MESH'], "remove takes the rig away")
    check(not lamp.hide_render, "remove turns the other lights back on")


for k in ONLY:
    try:
        run(k)
    except Exception as err:
        import traceback
        traceback.print_exc()
        FAILS.append(f"{k}: {err}")
print("RESULT", "OK" if not FAILS else f"{len(FAILS)} FAIL: " + "; ".join(FAILS))
