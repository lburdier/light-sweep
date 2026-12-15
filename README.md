# Light Sweep

A Blender add-on that puts any object in a dark car studio with moving light, in one click, and films it with a whole
camera sequence.

![Three frames of the demo film: the profile in front of the red glow, the push on the nose, the orbit round the tail](docs/img/film.jpg)

The film, a reel with the breakdown, and this guide in French are on the [page of the add-on](https://lburdier.fr/light-sweep/).

The object stands on a floor that curves up into a wall. In the black studio, one wall glows red behind the object
and the rest is black: seen from the side the object stands in front of a red halo, seen from the front or the back it
comes out of the dark. A red rim light above the object draws a red line along its top edges. A large softbox above
the object gives broad white highlights, and soft white light bars sweep over it and along its sides, so the
highlights keep running across the surface.

**Camera Sequence** then films it like a car commercial: fourteen shots in fourteen seconds on one camera, with wide
profiles, quick close-ups, macros, a slow push on the nose that whips into a travelling along the side, and a pull
back. The light is timed to every shot, so a line of light crosses what each shot shows.

Three other looks are one button away: a red studio whose glow follows the camera, a white cyclo on which the
object casts its real soft shadow, and **Studio Noir**: a mirror floor, a white halo, and presets of lamps that
stand where the camera needs them, for a black object in the dark (outline, lines of light along the edges, rims, a
veil of light).

The studio is Geometry Nodes and everything that moves in it reads the scene frame: no simulation, nothing to bake,
and every setting lives in a modifier.

## Install

Blender 4.3 or later. The test suite passes on Blender 4.3, 5.0, 5.2 and 5.3.

1. Download `light_sweep-1.1.0.zip` from the [latest release](https://github.com/lburdier/light-sweep/releases/latest). Do not
   unzip it.
2. In Blender, go to Edit > Preferences > Get Extensions, open the arrow menu at the top right, choose Install from
   Disk, and pick the zip. Dropping the zip onto the Blender window works too.
3. The panel is in the sidebar of the 3D view (press N), in the Light Sweep tab.

## Use

Select an object, then click **Light Sweep**. You will find the button in the sidebar of the 3D view (N, tab Light
Sweep), in the Object menu, and in the right-click menu.

The object can be a single mesh or the parent of a whole hierarchy, such as an imported car. The add-on measures
everything under it.

One click adds:

- **Sweep Stage**: the backdrop. Its red is worked out in the material for each pixel, with a soft contact shadow
  under the object. It shows in reflections, but it does not light the object: a red car stays red, a black car
  stays black. In the black studio the wall stands still, behind the object as the camera saw it when you clicked.
  In the red studio and the white cyclo it turns with the scene camera, so the glow stays behind the object.
- **Sweep Lights**: the softbox above the object. The camera never sees it and it casts no shadow. By default it
  lights only your object, so the backdrop keeps its own red.
- **Sweep Bars**: the light bars and the rim light. A bar runs over the top of the object from front to back, and a
  standing bar runs along each side. They fade at their edges, so their reflections are soft bands and not hard
  lines. The rim light is a red card above and behind the object. The camera never sees any of them, they cast no
  shadow, and they light only your object: nothing of them falls on the backdrop.
- **Sweep Noir**: the lamps of Studio Noir. Empty in the other looks.
- A low three-quarter camera on a 100 mm lens if the scene has none, a black world, a soft bloom in the compositor if
  it is free, Cycles as the render engine and the Standard view transform (AgX washes the red out to pink). The other
  lights of the scene are hidden from the render, because they would wash the look out. Remove turns them back on.
  Each of these can be turned off in the redo panel, where you also pick the look and the lens of the camera.

The four objects are parented to your object, so they follow it. They stand level on the floor under it, turned to
its footprint, with Y along its long side. Its own axes and scale do not matter, so an imported model lying on its
side in its file is fine. All sizes are a share of the object's size, so the defaults work on a ring as well as on a
truck.

![The panel after the click, in the sidebar of the 3D view](docs/img/panel.jpg)

![The same frame, one light at a time: the backdrop, the red rim, the softbox, then the bars](docs/img/layers.jpg)

![The studio seen from outside: the light cards around the object, then the camera of the sequence](docs/img/studio.jpg)

## Looks

Four buttons at the top of the panel switch the look.

![Black Studio, Red Studio and White Cyclo, on the same frame](docs/img/looks.jpg)

- **Black Studio**, the default, is a studio that stands still. One wall glows red and nothing drifts. Film the
  object from the side and it has a red halo behind it; film it from the front, the back or above and the background
  is black. **Glow Behind** puts the glowing wall behind the object again, for the camera as it stands now.
- **Red Studio** keeps the red glow behind the object whatever the camera does, drifting from side to side and
  breathing.
- **White Cyclo** paints the backdrop white and lets the softbox light it, so the object casts its real shadow on the
  floor. The bars still light the object alone.
- **Studio Noir** has almost no colour: a mirror floor, a rough black wall and a white halo that is always behind the
  object. Its light comes from the presets below.

## Studio Noir

A black object in the dark, shown by its outline and by lines of light. Six buttons under the looks pick a preset;
each one also switches the studio to the noir look (and makes the studio, if the object has none).

![Five frames of the Noir sequence: the silhouette, the edges, the veil, a front quarter in front of the halo, the sweep along the profile](docs/img/noir.jpg)

- **Silhouette**: the object is a black outline in front of the halo, which grows behind it as it comes up. Only what
  shines by itself can be read: headlights, a screen, a logo. The mirror floor doubles the picture.
- **Edges**: long, very thin lamps, out of the picture, on each side of the camera and above the object. On a glossy
  or satin surface each one reflects as a sharp line of light along the edges that face it: a wing, a shoulder, a roof.
- **Contour**: two tall narrow lamps behind the object, one on each side of the picture, and a thin one above. They
  rim its outline with light.
- **Veil**: a large soft lamp above the object. It comes on as it slides from behind the object towards the camera,
  and wipes over the surface the camera looks at: a bonnet or a wing comes out of the dark.
- **Studio**: all of it at once, lower.
- **Sweep**: the outline in front of the halo, and a standing bar of light that runs along the side: wheels and doors
  come out one after the other.

The lamps are placed for the camera, not for the world. They stand round the point the scene camera looks at: in
front of it, to its left and right, behind its subject. Move the camera round the object and the light follows, so
every angle gets its own light. The camera never sees a lamp, and neither does the mirror floor: they light only your
object, so only their reflections on it exist.

In the redo panel of a preset you set its **Strength**, the **Halo**, the **Side** (both, or only the lamps on the
left or on the right of the camera; the veil then comes from that side), the **Height** of the lamps, and the
**Glide**: the lamps slide and come up over a number of frames (lower is faster), once or in a loop.

The **Noir** camera sequence films nine slow shots in about twelve seconds, each with a light of its own: the
silhouette from the front while the halo grows, a three-quarter view drawn in lines, the veil over the nose, the rear
in rims, the bonnet, the other side, a front quarter in front of the halo, a macro of one line on the flank, and the
profile with a bar of light running along it.

## Camera Sequence

Click **Camera Sequence**. The add-on adds a camera of its own, makes it the scene camera, and writes a whole edit on
it, from the start frame:

- **Noir**: nine slow shots lit by Studio Noir (see above).
- **Showreel**: fourteen shots in about fourteen seconds. A profile, three quick close-ups (rear wheel, rear, a
  macro on the nose), front wheel, tail, top, then a slow push on the nose that ends in a whip, a low travelling
  along the side, a macro on a wheel, an orbit round the tail, a macro on the glass, a pull back from the nose, and
  the profile again.
- **Short**: six of those shots in about eight seconds.

Every shot is framed from the size of the object, so the same sequence films a watch or a truck. The macros stick to
the surface they aim at and focus on it. A whip is a burst of speed and a roll into the cut; with **Motion Blur** on,
the add-on turns motion blur on with the shutter opening on the frame, so a whip streaks into its cut and nothing of
the next shot shows before it.

With **Time the Lights**, the studio is keyed at every cut: the bar that suits the shot (the top bar for a shot from
the front, a side bar for a shot from the side) crosses the point the shot aims at, and the softbox comes up from
black during the push on the nose. The keys are held, on the inputs of the modifiers, so you can read and change them
in the timeline.

In the redo panel you also set the **Speed** of the edit, **Flip Front** if the shots film the tail of your object
instead of its nose, **Flip Side** to film its other side, the **Hand-held** shake, and whether the frame range of the
scene is set to the sequence. A marker names every shot in the timeline. The button with a cross takes the sequence
away: its camera, its markers and its keys, and the camera of before comes back.

## Camera Move

For a single shot of your own: frame it, then click **Camera Move**. The camera now turns round what it looks at, and the framing you chose is
the middle of the move. In a close shot it turns round the spot it aims at on the object; in a wide shot, round the
object itself.

In the redo panel you set:

- **Orbit**: the angle the camera turns round that point.
- **Slide**: a travelling sideways, in lengths of the object. Use it for close shots along a side.
- **Push In**: under 1 the camera moves in, over 1 it backs off.
- **Rise**: the angle the camera climbs.
- **Start Frame** and **Duration**, and **Constant Speed** for a shot that will be cut (no soft start and stop).
- **Hand-held**: a slow drift of the aim.
- **Depth of Field** and **F-Stop**: the focus follows the point the camera turns round.

The move is two keyframes on an empty that carries the camera, so you can retime or edit it like any animation. The
button with a cross next to Camera Move takes the move away and puts the camera back where it stood.

## Settings

The sidebar shows the settings of the selected object's studio. They are the inputs of the four modifiers.

- **Backdrop**: on or off, the colour, how much it is painted in that colour, how bright and how wide the glow on the
  wall is, how high it sits and how far to one side, how bright and how wide the pool on the floor is, how dark the
  floor gets under the object, the roughness of the floor and that of the wall, how fast the glow dies away from its
  core, how much the wall mirrors, the distance to the wall, its height, the
  curve between floor and wall, the width of the backdrop, how far the floor reaches towards the camera, and whether
  the wall follows the camera or stands still at an angle.
- **Glow Motion**: the drift on or off, how far it goes to each side, the frames for one swing, how much the glow dims
  as it breathes, a fade in, and how much the glow grows while it fades in.
- In Studio Noir, five more boxes: **Noir Lamps** (overall strength, colour, whether the lamps follow the camera, and
  the point they stand round: found from the camera, or set by hand), **Contour**, **Edges** and **Veil** (each lamp on
  or off, its strength, its size, where it stands and how far it slides; **Turn** swings the side edge lamps from
  beside the object to the side of the camera, for the lines of a profile) and **Glide** (on or off, the start frame,
  the frames for one glide, loop, and the share of the glide over which the lamps come up).
- **Softbox**: on or off, strength, width, length, the gap above the object, the colour, and a fade in.
- **Bars**: left, right and top bar on or off, strength, colour, where they stand, width, softness of their edges,
  length, the height of the top bar and the distance of the side bars.
- **Sweep**: on by default, the bars travel over the object in a loop. You set how many bars per sweep, the frames per
  sweep, the start frame, reverse, smooth start and stop, and how far the bars travel past each end. Turn it off and
  the bars stand still at their position.
- **Rim Light**: on or off, its colour, its strength, and whether it follows the camera or stands still.

**Fade In** makes a reveal. Give the softbox and the glow a number of frames and they come up from black, each from
its own start frame, while the bars keep sweeping in the dark: the object first shows as lines of light.

**Refit** measures the object again after you scale or edit it. **Remove** takes the studio away. Clicking Light Sweep
again rebuilds it.

## Notes

- The look is made for Cycles. EEVEE does not reflect objects that are hidden from the camera, so the softbox and the
  bars do not show in the reflections there.
- Dark, glossy surfaces show it best: black car paint, chrome, coated plastic. On a light matte object, lower the
  softbox strength.
- The backdrop and the lights are ordinary geometry with ordinary materials (`Light Sweep Backdrop`, `Light Sweep
  Light`). Edit them like any other.
- The three node groups (`Light Sweep Lights`, `Light Sweep Stage`, `Light Sweep Noir`) are laid out to be read: one frame for each part
  (Softbox, Top Bar, Left Bar, Right Bar, Rim Light, Floor, curve and wall, the glow), the numbers worked out in grey
  frames on the left, the geometry in red frames on the right.

  ![The node group of the lights](docs/img/nodes-lights.jpg)

  ![The node group of the backdrop](docs/img/nodes-stage.jpg)

- Camera Move needs a camera without a parent. It keeps the camera's own animation, if it has one.
- Camera Sequence writes one key per frame on its camera. To change a shot, change the sequence in the redo panel
  and let it write again; the shots themselves are a plain list in `shots.py`.
- Studio Noir is written for dark, satin or glossy surfaces. An edge lamp is a hair of light a few metres long: it
  only shows as a line where the surface can mirror it. On a rough or light object, raise the veil and the contours
  instead.
- A studio made with version 1.0 has no Sweep Noir object: click Rebuild once to get the presets.
- Clicking Light Sweep again rebuilds the studio and forgets the keys a sequence put on the lights: run Camera
  Sequence again after it.

## Tests

`blender -b --factory-startup --python tests/test_addon.py` checks the add-on end to end on a monkey and a box, and on a
car of your own with `-- --car path.glb`. Add `--render` for a few Cycles stills in `tests/out`.

## Credits

The car in the pictures is a Ferrari F50 modelled by Ddiaz Design (Sketchfab, CC BY 4.0), with materials I rebuilt. It
is not part of this repository.

## Licence

GPL-3.0-or-later.
