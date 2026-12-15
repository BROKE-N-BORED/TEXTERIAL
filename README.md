# TEXTERIAL for Blender

A wheel of realistic materials that opens right over your model in Blender.
Pick a kind of material on the inner ring, pick the material itself on the
outer ring, and adjust it with the settings around the wheel. The material
changes on your actual model while you work, so you can see what you are
getting before you settle on it.

Nothing is picked for you. The wheel opens with nothing selected at all —
no category, material, quality, or fit. Your model changes once you have
chosen a material, a quality, and how it fits, in whichever order suits
you. If you pick the material first, it stays clearly picked and the wheel
tells you what still needs choosing on **Quality**; it goes on the model
the moment you make the last choice.

## What is in it

220 materials in 14 kinds:

- Metals (33)
- Automotive Coatings (18)
- Paint and Coatings (14)
- Wood (24)
- Stone (20)
- Concrete (13)
- Brick (12)
- Tile (14)
- Fabric (17)
- Leather (9)
- Rubber (10)
- Plastic and Composite (11)
- Glass (9)
- Ground and Natural (16)

Every material carries the controls that actually belong to it, grouped as
Structure, Surface, Colour, and Age. There are 49 kinds of control in all,
and each material shows the ones that belong to it — 20 or 21 for nearly
all of them, and 17 for cork and fibreboard, which have no wood grain,
knots or figure to adjust. Depending on the
material that includes Real-World Size, colour, Colour Variation, grain or
structure, Roughness, Metalness where the surface is metal, Surface Depth,
Finish, Pattern Seed, Direction, Wear, Dirt, Grime, and Aging, plus the
material's own controls — brushing and oxidation on metal, knots and
figure on wood,
mortar on brick, grout on tile, weave on fabric, and so on. There are 16
layouts in all, and 79 of the materials can be laid out more than one way,
such as boards, herringbone, brick bonds, or slabs, so the layout is a
choice too.

One honest note: these are authored recipes with typical appearance values,
made to look and behave like the real material. They are not measured
laboratory specifications, and they do not claim to be.

## Installing it

You never need a terminal for this.

1. Unzip the download, and keep everything in that one folder together.
2. Double-click **Install TEXTERIAL** in that folder.
   - If your file manager asks first, or the double-click opens it as text,
     right-click **Install TEXTERIAL** and choose **Allow Launching**
     if you see it, then double-click it again.
3. A window opens and looks for Blender on its own. It tells you which
   Blender it found and where. Give it a few seconds — it is asking Blender
   itself where its add-ons belong.
   - If it found the wrong Blender, or did not find one, click
     **Choose Blender myself**, open your Blender folder, and pick the file
     named **blender** inside it (no ending on the name).
4. Click **Install TEXTERIAL**.
5. Wait for the window to say it is done. It puts TEXTERIAL into
   Blender, turns it on, and then checks in a fresh Blender that it really
   stayed turned on. Nothing else on your computer is changed.

Installing a newer copy later works the same way: double-click the installer
in the new folder, and it replaces the old TEXTERIAL only after the new
copy is complete. Your saved custom materials are not touched.

## Opening the wheel

1. Open Blender. If Blender was already open while you installed, close it
   and open it again.
2. Click the model you want to put a material on. It gets an orange outline.
3. Look at the right-hand edge of the 3D view. If there is no side panel
   there, put the mouse over the 3D view and press the **N** key once.
4. Along the right edge of that side panel are upright tabs. Click the tab
   that says **TEXTERIAL**.
5. Click the button that says **Open TEXTERIAL** in that panel.

The wheel opens over the 3D view, with your model behind it. That is how you
know it worked.

If the model stays plain grey after you pick a material, Blender is probably
showing its plain work view. At the top right of the 3D view is a row of four
small circles. Click the third one, **Material Preview**, and the material
shows on the model.

## Using it

- **Inner ring:** the kinds of material.
- **Outer ring:** the materials in that kind, shown as swatches.
- **Center:** what you are looking at now.
- **Around the wheel:** the settings for the material you picked.

Once your material, quality, and fit are chosen, changes show on the
selected model as you make them. Real-World Size is how
much real surface one repeat of the texture covers, across, in centimetres,
so a brick stays brick-sized and wood grain stays the size wood grain really
is. Pattern Seed rearranges the pattern without changing the material; the
same seed always gives the same arrangement.

On **Quality** you also choose how the material sits on the model. Neither
one is picked for you:

- **Fits the model shape** projects the material around the model at
  real-world size. It works on any model, with no UV map needed.
- **Uses the model's UV map** follows the UV map already made for the model.
  Real-World Size still scales the pattern.

Quality is yours to choose too, which matters on a smaller computer:

- **Draft** — 256 pixel texture, fastest while you explore.
- **Balanced** — 512 pixel texture, a good working balance.
- **Final** — 1024 pixel texture, finest detail, slower changes.

Materials you make your own can be saved, edited, duplicated, and reused on
other models.

The bar at the top of the wheel searches material names, kinds and
descriptions: click it, type what you are after, such as oak or
galvanized, and press Enter. The **Surprise**
button below the wheel picks a material at random, for when you want ideas
instead of a plan. It never picks your quality or fit for you: if those are
not chosen yet, the wheel asks, then puts the surprise on the model.
Materials you save keep the quality and fit you chose when you saved them.

## Making a material from your own photo

Photograph a real surface straight on — a brick wall, a table top, a
piece of leather — filling the frame with the surface itself, in even
light if you can. Then, with your model selected and the wheel open:

1. Click **Photo** on the inner ring, then **Add a Photo** on the outer
   ring (the circle with the orange **+**). Blender's own file window
   opens. Find your photo, click it, and confirm. JPG, PNG, and the
   other photos Blender reads all work, including big phone photos.
   The wheel comes back with your photo in the centre, shown repeated
   2 by 2 so you can see the joins. Nothing is chosen for you yet.
2. Click what kind of material it is on the outer ring: Wood, Stone,
   Concrete, Brick, Tile, Fabric, Leather, Rubber, Plastic, Metal,
   Paint, or Ground. This starts the shine and depth at typical values
   for that kind, which you can change.
3. Click **Layout** on the inner ring and choose how it repeats.
   **Seamless Repeat** blends the edges into each other so there is no
   visible seam; **Mirror Repeat** mirrors it edge to edge; **Photo As
   Is** leaves it exactly as cropped. Put the mouse over each one and
   the centre preview shows that repeat 2 by 2, so you can compare
   before you click.
4. Click **Quality** and choose your quality and how it fits, the same
   as any other material. The photo goes on the model the moment the
   last choice is made, in whichever order you make them. Until then
   the wheel tells you plainly what still needs choosing.

That is how you know it worked: your surface is on the model, and the
centre says which repeat is shown.

The controls are where the other materials keep theirs, and the model
changes as you drag:

- **Structure** — Real Width and Real Height (how big the real surface
  in the photo is, in centimetres; measure the real thing if you can,
  because this is what keeps a brick brick-sized), Crop, Crop Across,
  Crop Up and Down, Straighten (turns a tilted photo level, trimming
  the edges in by itself so no empty corners show), and Seam Blend.
- **Surface** — Roughness, Shine Variation, Surface Depth, Fine Detail,
  and Relief Contrast, plus Metalness for bare metal and a Clear Layer
  for paint, tile, and plastic.
- **Colour** — Uneven Light Removal (takes out vignette and lopsided
  lighting so repeats do not show bright and dark patches), Brightness,
  Contrast, Colour Strength, and Warmth.
- **Age** is empty for a photo on purpose: your photo already shows
  its real age. **Wear** still works on a photo material, because
  that wear comes from the model, not the photo.

One honest note, which the wheel also says: a single photo cannot
measure true roughness, depth, or metalness. The colour is your photo;
the shine, relief, and metal are made from your photo with authored
estimates for the kind you picked. The relief is a height map used as
bump. A photo taken at an angle, or with hard shadows baked in, will
still look like that — straight on and even light give the best result,
and strongly patterned surfaces can show a soft ghost in the seamless
blend, which Seam Blend adjusts.

**Save** keeps a photo material like any other: it appears on **Saved**
and on **Photo**, turns up in search, and can be edited, duplicated,
deleted, and reused on other models. The photo itself is stored with
your saved materials in Blender's settings (big phone photos are kept
at 2048 pixels on the long edge, which is still more than Final quality
needs), so it survives the original file moving, and the maps are packed
into your .blend file when applied.

## Wear that follows the model

**Age** is aging inside the material itself. **Wear**, on the inner
ring, is different: it reads the actual shape of your model and puts
the wear where the shape says it belongs. Nothing on Wear is on until
you click it — no effect, no dial, nothing.

With a material on the model (a library material or your own photo
material, fitted either way), click **Wear**. The effects that belong
to that surface are on the outer ring. Click one to turn it on; it
lands on the model straight away and its dials open around the wheel.
Drag a dial and the model changes as you go. **All Wear Effects** goes
back to the list, **Turn It Off** removes just that effect, and
**Remove All Wear** takes every effect and all the wear data off the
model, leaving the material itself exactly as it was.

- **Rubbed Edges** — shiny rubbed places on the model's exposed edges
  and corners. Paint and coatings rub through to bare metal, and it
  behaves like metal in the light. Wood and stone rub paler instead.
- **Dirt in Creases** — dark build-up in creases, recesses, corners,
  and the lines where parts meet, like a bolt base.
- **Rust in Creases** — rough rust where water sits. Only offered on
  metal and paint.
- **Dust on Top** — pale dust on the faces that point up, and only
  there. Slope Reach says how far down a slope it still settles.
- **Drips and Streaks** — streaks running down vertical faces,
  starting at the edges and creases above them. Length, Streak Width,
  and Lean (tilting them off straight down) are yours.
- **Oil and Fingerprints** — oily sheen and fingerprint smudges on
  smooth surfaces, sharper in the light than the clean surface.
- **Scratches** — real scratch lines, all running the Direction you
  set, gathering on the exposed places if you raise Edge Focus.
- **Weld Heat Colour** — straw, purple, and blue heat colour along
  sharp inside seams, and along any seams you marked in Blender.
  Only offered on metal work. You can also mark a weld path by hand
  on Paint.

Every effect has its own Amount, size or spread, colour where colour
belongs, Breakup, and Pattern Seed. The seed rearranges the breakup;
the shape still decides where the wear sits.

Honest notes. The first effect you turn on measures the model, which
takes a few seconds on a detailed model and longer at Final; after
that, dials are quick, and the measurement is redone only if the
model, its place, or the quality changes. Wear detail is 512 on
Draft, 1024 on Balanced, and 2048 on Final, on the wheel's own named
UV layer — your UV maps are untouched and stay active, and a plain
low-poly cube gets wear on its edges only, not smeared over its faces.
Very dense models (over 5,000 triangles) carry the same reading on
their vertices instead, because at that density the vertices hold the
shape themselves. Wear works in Material Preview and in Cycles; it
does not use Blender's pointiness, which only works in Cycles. If you
reshape or move the model afterwards, make one more wheel change and
the wear is measured again. Modifiers are read as the mesh underneath
them, so a heavy subdivision modifier can soften where the wear sits.
Saved materials keep their wear effects and dials, never one model's
masks: on another model the wear is measured fresh on that shape.

## Layers: materials over materials

The material you picked is the base, and it stays exactly the single
material it always was until you build something over it. **Layers**,
on the inner ring, is where that happens. Nothing is added for you.

1. Click **Layers**, then **Add a Layer** (the circle with the orange
   **+**).
2. Click the job the layer is doing: **Primer**, **Paint**, **Clear
   Layer**, **Rust**, **Dirt**, **Decal or Label**, or **Custom Layer**
   for anything else.
3. Click what it is made of: a **Library Material** (all 220, with
   their full controls), a **Photo Material** (one you saved, or a new
   photo, with the same kind and repeat choices as a photo base), or
   **Plain Colour and Finish**. A clear layer is clear gloss only, and
   a decal asks for your image file.
4. Click where it shows -- its mask. Nothing is chosen for you here
   either:
   - **Full Cover** -- the whole model.
   - **Chipped Cover** -- covers the model with chips broken out of
     it, showing the layer under.
   - **Scratch Lines** -- only in real scratch lines, running the
     direction you set.
   - **Model Edges** and **Model Creases** -- measured from the
     model's own shape, the same reading Wear uses.
   - **Patchy Breakup** -- uneven patches, like blooming rust.
   - **Hand Painted** -- only where you paint it yourself, below. It
     starts showing nowhere.

That is how you know it worked: the layer is on the model, and the
centre of **Layers** lists the stack from the top down to the base.
Click any layer for **Layer Controls** (opacity, thickness, the mask
dials, and that material's own full controls), **Change Mask**,
**Invert Mask**, **Move Up** and **Move Down**, **Hide Layer**,
**Duplicate Layer**, and **Remove Layer**. Hidden layers stay in the
stack and in saves; they just do not show. There is no limit on how
many layers you build. Your quality sets every layer's texture size,
unchanged layers are not remade while you drag a dial, and the wheel
tells you plainly if many Final layers will be heavy on a smaller
computer -- it never takes one away quietly.

The stack is real material over real material: colour, roughness,
metalness, surface depth, clear layer and glass transmission all
break through together. Chipped paint over chipped primer over steel
shows primer as a ring around each chip and bare metal -- metallic in
the light -- in the deepest chips, because primer starts with fewer
chips than paint at the same **Mask Seed** and **Mask Size**. Give two
layers the same seed and size yourself and they chip in the same
places; change the seed and they go their own way. **Wear** runs over
the finished stack, so a photo base, layers, hand paint and shape
wear can all be on one model.

Decals and labels are your own image, placed honestly in a UV map you
choose: one of the model's own, or a named **TEXTERIAL Paint**
map the wheel makes only when you click **Make a Paint UV Map**, and
tells you about. Transparency in a PNG is respected, and **Decal
Across**, **Decal Up and Down**, **Decal Width**, **Decal Height** and
**Decal Rotation** place it; a chipped or patchy mask weathers it.
Where the UV map puts it is where it is -- if a model has no such UV
map, the wheel says so instead of guessing. Typed text stencils are
not built: make the words in an image and use it as the decal.

## Painting by hand

**Paint**, on the inner ring, brushes things onto the actual model
with Blender's own texture paint. Nothing is picked until you pick it.

1. With a material on the model, click **Paint**, then **Paint Dirt**,
   **Paint Rust**, **Paint Rubbed Wear**, **Paint Scratches**, **Paint
   a Layer Mask** (where one of your layers shows), or **Paint a Weld
   Path** (turn on Weld Heat Colour on Wear first; your path feeds
   that effect beside the seams the shape found).
2. Choose which UV map you will paint in: one of the model's own, or
   **Make a Paint UV Map**. A made one is named TEXTERIAL Paint,
   made with Blender's Smart UV Project, and your own UV maps and the
   model itself are untouched. The wear atlas is not offered, because
   one chart per triangle would seam badly under a brush.
3. Click **Paint** or **Erase**, and set **Brush Size**, **Brush
   Softness** and **Brush Strength**. The dials start authored for the
   job -- scratches want a small hard brush -- and every one is yours.
4. Click **Start Painting**. The wheel steps aside and you are in
   Blender's Texture Paint, on the model itself, with the right mask,
   UV map and brush already set. Paint with the mouse; Ctrl+Z undoes a
   stroke, and Blender's own brush keys work.
5. When you are done, look at the right-hand **TEXTERIAL** sidebar
   tab and click the big **Back to TEXTERIAL** button. The wheel
   comes back with everything as you left it, and the painted mask is
   packed into your .blend. **Undo Last Stroke** is in that sidebar
   too, and **Clear This Paint** on the wheel takes every stroke of a
   mask off while keeping the layer.

Dirt, rust, rubbed wear and scratches you paint become real layers in
the stack, so they can be reordered, hidden, adjusted, duplicated and
saved like everything else. Painted detail is 512 on Draft, 1024 on
Balanced and 2048 on Final, by the quality you chose.

One honest note: a painted mask belongs to one model's UV map. Saved
layered materials keep the layers, settings, photos, decals and
painted pictures, and on that same model the paint comes back exactly.
On a different model the layers and settings still land, but paint
that belongs to another UV map is left off and the wheel tells you --
it is never smeared onto the wrong shape. Paint it fresh there.

**Save** keeps a whole stack: base, layers in order, masks, dials,
photo and decal pictures, painted masks, weld path and wear. It
appears on **Saved** with its layer count, turns up in search, and can
be edited, duplicated, deleted and reused.


## Taking it out

1. Double-click **Uninstall TEXTERIAL** in the folder you downloaded.
2. Check the window found the Blender you mean. If not, use
   **Choose Blender myself**.
3. Leave **Also delete my saved custom materials** unticked to keep your
   saved materials. Tick it only if you want them gone too.
4. Tick **Yes, remove TEXTERIAL**, then click
   **Uninstall TEXTERIAL**.

Models you already made keep the materials on them.

## If something goes wrong

- **The installer says Blender was not found.** Click
  **Choose Blender myself** and pick the file named **blender** inside your
  Blender folder.
- **The installer says Blender took too long, or did not answer.** Close
  Blender if it is open, then run the installer again.
- **The files are in place but Blender would not turn it on.** Open Blender,
  open **Edit**, then **Preferences**, then **Add-ons**, search for
  TEXTERIAL, and tick its box.
- **There is no TEXTERIAL tab.** Close Blender and open it again, click
  a model, put the mouse over the 3D view, and press **N** once so the side
  panel shows. The tabs are upright along its right edge.
- **The material looks flat or grey.** Click the third of the four small
  circles at the top right of the 3D view, **Material Preview**.
- **Changes feel slow.** Choose **Draft** or **Balanced** quality while you
  explore, then **Final** when you have settled.

The installer explains problems in plain words in its own window. It also
keeps a log of what Blender said, in case you ever need to show someone.

## Cost and requirements

Free, with nothing to buy and no account. It needs Blender 5.3 or newer and
a Linux desktop; the installer uses only what already comes with the
computer, and it tells you plainly if the Blender it found is older than
5.3 instead of installing something that will not turn on. It is made to
fit an 8 GB computer, with quality as a visible choice rather than
something taken away quietly.
