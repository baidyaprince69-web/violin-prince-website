# Violin 3D Prototype

An isolated Three.js prototype for the Violin Prince Instrument section.

## Open locally

Serve the repository root with any static HTTP server, then visit:

instrument-3d-prototype/

For example, from the repository root:

    python -m http.server 8000

Then open:

    http://localhost:8000/instrument-3d-prototype/

The prototype uses browser ES modules, an import map, Three.js 0.170.0, the corresponding Three.js addons, and fflate from jsDelivr. It does not require a build step.

## Model source and attribution

Selected replacement candidate: **Rigged Violin** by AGUNG.IHACKSTUFF.

Model page: https://sketchfab.com/3d-models/rigged-violin-5861a7409a354c5abb3def9e94101385  
Platform: Sketchfab  
Published: December 20, 2023  
Reported mesh size: 117,300 triangles and 59,000 vertices  
Licence: Creative Commons Attribution (CC BY)  
Sketchfab licence and download guidance: https://sketchfab.com/developers/download-api/guidelines

The creator describes it as a fully rigged violin and says it includes a disassembled presentation. The downloaded GLB was subsequently inspected locally on December 6, 2026. The file parses successfully and visibly contains a conventional acoustic violin, but its delivered glTF data does **not** contain a usable skin or animation clips. See the measured audit below; the listing description must not be treated as proof of the downloaded file's rigging.

Open the Sketchfab page and download the original GLB or glTF ZIP, then load it locally with the file button or drag it into the viewer. Sketchfab's official Download API requires an authenticated user; use the model page's official Download 3D Model action. Do not use third-party extraction tools or bypass access restrictions.

The page footer credits the model creator and links to the source. The viewer parses the selected file locally in the browser and does not upload it to this repository or another server.

Model replacement is also handled locally: when a new asset replaces the previous scene, the viewer disposes shared geometries, materials, and textures without double-disposing shared resources. ImageBitmap-backed texture buffers are explicitly closed after their GPU textures are released. Every new file selection supersedes an older in-progress parse, including a selection that is subsequently rejected for file type or size. Any stale parsed scene is disposed rather than being left allocated in memory.

## What the prototype does

- Loads the original GLB with GLTFLoader.
- Reads the loaded scene's mesh nodes at runtime and displays their actual names in the inspector.
- Creates numbered CSS2D markers attached to the corresponding mesh objects.
- Selecting a row or marker highlights that mesh and expands its label.
- Provides animated Assemble and Explode controls. The current explode offsets are calculated from each mesh's position relative to the model bounds; this is a general-purpose prototype treatment, not a hand-authored mechanical separation rig.
- Provides a labels toggle and camera reset.
- Uses OrbitControls for rotation and zoom.
- Uses a scroll-driven entrance, assembled hold, and exit treatment.
- Caps device pixel ratio at 1.5 and disables real-time shadow maps to keep the viewer light on lower-powered devices.

## Uploaded-file audit — December 6, 2026

The user-supplied `rigged_violin.glb` was parsed locally. The model file is not committed to this repository.

| Measured property | Result |
|---|---:|
| File size | 9.90 MB |
| glTF scene nodes | 15 |
| Mesh objects | 2 |
| Main mesh geometry | 65,532 vertices / 116,821 triangles |
| Secondary mesh geometry | 300 vertices / 473 triangles |
| Total triangles | 117,294 |
| Materials | 1 |
| Embedded textures | 3 × 1024 × 1024 |
| glTF skin definitions | 0 |
| Embedded animation clips | 0 |
| `JOINTS_0` / `WEIGHTS_0` attributes | Absent |
| Vertex-connected geometry islands in the main indexed mesh | 581 |

The scene has an armature-named node chain (`Armature_63`, `root_62`, `hips_61`, `spine_52`, `chest_51`, `shoulder.L_31`, `upper_arm.L_30`, `lower_arm.L_29`, `hand.L_28`). However, the GLB contains no `skins` array, no joint/weight vertex attributes, and no animation clips. These nodes are therefore not a working skin-driven rig in this downloaded file.

The two mesh nodes are generic rather than named physical parts. The primary mesh holds nearly all geometry. Its 581 vertex-connected islands are useful topology clues, not 581 verified violin components: duplicated vertices, UV seams, and disconnected surfaces can split one physical part into multiple islands. No separately named bow mesh is present in the scene graph.

**Conclusion:** this upload is a usable visual/texture reference for the violin, but it is not a validated rigged asset and cannot provide the advertised embedded animation preview. The current mesh-level Assemble / Explode interaction does not yet create a true component-aware exploded view. The prototype now reports geometry-island counts and explicitly avoids assigning invented component names.

## Fine-grained candidate component separation

The topology atlas shows distinct string-like islands and spatially paired peg geometry inside the earlier neck and scroll groups. The prototype now exposes **17 independently movable geometry groups**. Names remain provisional where connected islands do not uniquely prove a mechanical identity.

| Candidate component | Main-mesh island ranks | Auxiliary-mesh ranks | Triangles |
|---|---|---|---:|
| Top plate + f-hole edges | 1, 23, 24 | — | 26,172 |
| Back plate | 2 | — | 20,096 |
| Ribs / side walls | 25, 26 | — | 1,360 |
| Neck / fingerboard | 3, 9, 31, 35, 59 | — | 11,201 |
| String candidate 1 | 4 | — | 7,608 |
| String candidate 2 | 5 | — | 7,290 |
| String candidate 3 | 6 | — | 4,656 |
| String candidate 4 | 7 | — | 4,272 |
| Scroll / pegbox housing | 11, 18 | 1–9 | 3,932 |
| Tuning peg assembly A | 13, 28, 36 | — | 2,536 |
| Tuning peg assembly B | 16, 37 | — | 1,860 |
| Tuning peg assembly C | 15, 30, 33 | — | 2,536 |
| Tuning peg assembly D | 14, 29, 34 | — | 2,536 |
| Bridge | 8, 10, 27, 32 | — | 6,919 |
| Tailpiece fittings | 38–45, 47–48 | — | 3,208 |
| Tailpiece | 12, 17, 19–22 | — | 7,128 |
| Other / unclassified details | All remaining islands | — | 3,984 |
| **Total** | **All source geometry** | **Both meshes** | **117,294** |

The four string candidates are separate long-axis indexed islands. The four peg assemblies are spatial pairings of peg-like islands on opposite sides of the pegbox. Their A–D labels are neutral identifiers, not left/right or pitch-string assignments. The small tailpiece-fittings group is kept separate from the bridge and tailpiece body because those islands sit below the bridge near the string-anchor end; exact fine-tuner identities still need visual confirmation.

The **Explode parts** control lazily builds separate non-indexed BufferGeometries from the original indexed triangles while copying every source per-vertex attribute by its original vertex index. The **Part entrance** and **Part exit** controls run separate, per-component choreography: each of the 17 groups has its own configured delay, duration, travel multiplier, curved-path arc, and entry/exit rotation profile. Each separated component is wrapped in a pivot at its local bounding-box center while its child mesh transforms are offset by the inverse pivot translation, preserving the assembled geometry before any animation. Each component has its own curved travel arc and entry/exit rotation vectors. These rotations are stylized presentation moves around the bounding-box center, not mechanically accurate hinge or tuning-axis simulations; artist-approved pivots would require a further model-specific review. Entrance stages parts inward in a curated order; exit sends them outward in reverse order. After selecting an individual candidate region, the selected-component footer exposes **Part in** and **Part out** controls; these animate only that one group without moving the other 16. The collapsible **Motion settings** section stores independent per-component overrides for travel distance (0.50×–2.75×), rotation amount (0×–2.50×), and animation speed (0.50×–2.00×). Five named presets are available: **Studio** (balanced default), **Glide** (soft smoothstep), **Orbit** (symmetric ease with stronger rotation and a wider arc), **Pulse** (compact, quick quartic motion), and **Drift** (slow quintic motion with a wider arc). Each preset tunes distance, rotation, speed, arc strength, and easing. The preset is remembered per candidate component and can be changed independently. Manual slider adjustment changes that component to **Custom**; Reset returns it to Studio. These values affect both the global Assemble / Explode transitions and the sequenced/targeted part movements. Each component's settings reset independently and are cleared when a different model is loaded.

### Independent entrance and exit motion paths

The selected-part Motion settings now include two independent path selectors: **Entrance** and **Exit**. Each can use the original component-specific arc or one of five authored movement styles: **Glide**, **Lift**, **Sweep**, **Orbit**, or **Twist**. The selectors are stored independently per candidate component. Path styles adjust the curved travel path and rotation profile while retaining each component's own base direction, travel distance multiplier, speed, timeline timings, and easing preset. They apply to targeted Part in / Part out actions and to the corresponding global Assemble / Explode and Part entrance / Part exit transitions. Reset restores the component's original path profiles. Changing the distance/speed motion preset preserves the separately selected entrance and exit styles.

### Per-component label animation

Every named candidate-part label is anchored to its 3D component and now has independent **Label in** and **Label out** animation styles. Choose **Rise**, **Fade**, **Slide**, **Scale**, or **Focus** for either direction. The styles animate label offset, scale, blur, and opacity in sync with the component choreography. The selections are stored by component ID and are independent of the component's movement path and named motion preset. Reset restores the default Rise-in / Focus-out label treatment. Reduced-motion preferences continue to collapse scripted motion.

### Adaptive component callouts

The 16 named component labels use compact callout pills with a small anchor dot and a fine leader line back to the 3D part. The layout projects each visible part into screen space and chooses a callout position using a collision-aware search with a 4 px spacing margin. The selected component receives placement priority. Callout positions are recalculated as the camera rotates, the viewport resizes, and the parts move through the entrance / exit choreography. This layout controls only screen-space callout placement; each component's own label entrance and exit animation styles remain independent.

### Per-component animation timeline

Each candidate component has an independent **In / Hold / Out** timeline inside its Motion settings. The editor exposes entry delay, entry movement duration, time held at the assembled position, exit delay, and exit movement duration (milliseconds). Values are stored only for the selected component and remain independent across the 17 candidate groups. The **Preview full cycle** control runs that component's entrance, holds it at rest, then plays its exit using the configured timings. Custom In/Out timings also replace that component's default timing values in the global Part entrance / Part exit sequences; untouched components retain their curated staggered profile. Reset restores both the selected part's motion preset and its default timeline. Timeline overrides are cleared when a different model is loaded.

The preset selector uses a minimal text-first strip with a restrained active state. It retains the existing DM Sans / DM Mono typography pairing, avoids oversized display text and decorative cards, and uses the inspector's compact responsive layout. These are transform animations on independently separated static geometry, not embedded skeletal animation or physically simulated violin mechanics. The delivered GLB has 11 attributes per mesh: POSITION, NORMAL, TANGENT, and TEXCOORD_0 through TEXCOORD_7. The original source meshes are hidden, not deleted; the new separated meshes retain source material, texture coordinates, normals, tangents, and relative transforms. **Assemble** returns all 17 groups to their exact source transforms. Labels appear as the parts separate, with staggered offsets for string and peg labels.

The split is guarded by the inspected GLB signature (two meshes, 116,821 and 473 triangles, 581 and 9 islands) and by a per-group triangle-count check. An independent partition check confirms that every original face is assigned exactly once, that the 17 totals sum to 117,294, and that all 11 original per-vertex attributes are available in the source meshes. If any group count differs from the audited totals, the split aborts and the original model remains visible. These are topology-backed candidate groups, not final artist-approved mechanical segmentation.

## Important validation boundary

The browser viewer accepts the original downloaded GLB or a Sketchfab glTF ZIP. It parses the file locally; the source model is not uploaded to the repository. Mesh names, node hierarchy, triangle counts, skin data, animation clips, and indexed geometry-island counts are read from the loaded asset.

The topology explorer shows up to the 80 largest connected islands per mesh, including every island used in the 17-group candidate split. Selecting an entry highlights its exact indexed triangles and reports its triangle count and local bounding-box span. The selection is an inspection aid; it does not by itself prove the mechanical identity of a physical violin part.

The 17-group mapping is documented above. Four long-axis islands are presented as separate string candidates, and four spatially paired peg assemblies are presented with neutral A–D identifiers. Tailpiece fittings remain a spatial candidate cluster rather than a confirmed fine-tuner identification. Only the mapped islands are assigned to named candidate groups; 533 of the main mesh's 581 connected islands remain in the explicit unclassified group. The original model has no working skin or animation clips, and no separately named bow mesh.

A real headless Chromium browser review has now been completed for GLB loading, component separation, label rendering, motion controls, timeline playback, and responsive inspector access. The measured results are recorded in **Browser verification** below. The topology-backed component names, individual physical-part assignments, crowded label placement, and behavior on a real low-powered device still need human visual review before this prototype is considered finished.

## Browser verification — December 6, 2026

The current branch was opened in headless Chromium with Playwright using the supplied original `rigged_violin.glb` and software WebGL (SwiftShader). The browser loaded the Three.js ES modules from the configured CDN and parsed the original local GLB.

- **Desktop:** 1440×1000 viewport. The assembled violin is framed in a front three-quarter view with the complete body, neck, and scroll visible. The candidate split builds all 17 groups and renders all 16 named component labels.
- **Mobile:** 390×844 viewport. The inspector and Motion settings remain scrollable; the document has no horizontal overflow. Timeline controls can be reached and used within the constrained panel.
- **Motion controls:** entrance/exit path choices were independently set to Sweep and Lift; label entrance/exit choices to Slide and Scale. Switching the numeric motion preset to Glide retained those independent choices.
- **Timeline:** the five values were edited one at a time to 0 ms entrance delay, 250 ms entrance duration, 200 ms hold, 100 ms exit delay, and 250 ms exit duration. The UI reported **0.80 s**, and the preview reached its Hold stage and then completed the exit. The global Part entrance and Part exit sequences also completed.
- **Labels:** the CSS2D anchor follows the 3D component while the inner label receives the chosen transform, scale, blur, and opacity treatment. A captured exit state showed the configured Focus treatment (scale 0.93, 6 px offset, 3 px blur, opacity 0).
- **Adaptive callouts:** all 16 named parts render a connected callout with an anchor dot and leader line. Screen-space collision checks returned zero overlapping labels and zero viewport clipping at 1440×1000 desktop, after a camera rotation, and at 390×844 mobile. All 16 leader lines remained visible in each tested view.
- **Runtime:** no page errors, browser console errors, or failed network requests were recorded in the final desktop/mobile test runs.

This is a software-rendered Chromium test, not a physical-device GPU performance test. The automatic callout layout measured zero label overlaps and zero viewport clipping in the tested desktop, rotated, and mobile views; final creator review is still needed for the visual placement and the physical identity of each topology-backed candidate. The downloaded model itself still contains no working skin rig or animation clips.

## Verification record — component split

- JavaScript syntax parse: passed.
- Main mesh: 116,821 triangles / 581 indexed connected islands.
- Auxiliary mesh: 473 triangles / 9 indexed connected islands.
- Sixteen provisional named candidate groups + one unclassified group: 117,294 triangles total.
- Independent partition audit: all source faces assigned once; no dropped or duplicated triangles.
- Vertex attributes copied: `POSITION`, `NORMAL`, `TANGENT`, `TEXCOORD_0`–`TEXCOORD_7`.
- Resource lifecycle unit check: shared mock geometry, material, texture, and ImageBitmap references were each disposed/closed exactly once; stale-parse disposal and selection-cancellation order passed static checks.
- Component choreography: all 17 component IDs have distinct configured curved-path and entry/exit rotation vectors, along with their individual timing profiles; position, rotation, and label opacity are animated independently.
- Pivot preservation: each split group's child mesh matrix is premultiplied by the inverse bounding-center translation under a pivot translated to that center, algebraically preserving its assembled world transform.
- Rotation boundary: bounding-box-center rotations are presentation effects only and do not claim mechanically correct part hinges.
- Selected-component tuning: three independent range controls set travel distance (0.50×–2.75×), rotation amount (0×–2.50×), and speed (0.50×–2.00×) for the currently selected candidate group. The override map is keyed by region ID, survives candidate selection changes, resets one part at a time, and clears when a new model is installed.
- Tuning application: distance and rotation multipliers apply to Part in / Part out and global Assemble / Explode transitions; speed adjusts each component's transition duration and choreography delay. Slider changes are saved for the next movement rather than interrupting an animation already in progress.
- Per-component timeline: independent In delay/duration, Hold duration, and Out delay/duration values are stored by candidate-region ID. Preview runs one selected part through entrance, hold, and exit; custom In/Out timing values are also used by the corresponding global sequence. Reset restores motion and timeline defaults.
- Cycle preview timing: the timeline total is calculated from all five editable stages; the preview waits at the assembled position for the configured hold and exit delay before beginning the exit.
- Browser interaction and visual appearance: verified in headless Chromium at 1440×1000 desktop and 390×844 mobile viewports. The actual 9.90 MB GLB loaded; all 17 candidate groups were built; all 16 named labels were visible in the exploded view; both direction-specific path selectors, both label-style selectors, and motion-preset persistence were exercised; the In / Hold / Out preview completed; and the global entrance and exit sequences completed. No browser JavaScript errors, console errors, or failed network requests were recorded.

## Isolation

This directory is standalone. It is not imported by index.html, does not replace the live Instrument section, and does not modify any of the site's video or playlist data. The 55-video spiral remains untouched.


## Component focus and solo inspection — December 6, 2026

- Selecting a named candidate component enables **Focus**, **Isolate**, and **Restore** actions in the selected-part footer.
- **Focus** computes the selected group’s world-space bounds and smoothly moves the camera target and position to frame that component. It preserves the current viewing direction, disables auto-rotation while focused, and respects reduced-motion preferences.
- **Isolate** stores the current visibility state for all 17 candidate groups, then hides the other 16 groups without deleting geometry or changing their transforms. **Restore** reinstates the saved visibility state exactly.
- Changing the selected candidate while isolated restores the full assembly first. Deselecting, choosing a raw mesh/topology island, replacing the model, and resetting the view also clean up solo state.
- Desktop and mobile Chromium checks loaded the original GLB, selected the Top Plate candidate, completed camera focus, entered solo view, restored all components, and reset the camera. Both Focus and Isolate enabled only for candidate-region selections; Restore enabled only during solo view. The mobile document remained 390 px wide at a 390 px viewport, with no horizontal overflow. No page or console errors were recorded.
- This remains a presentation-level focus and visibility mode on static separated geometry; it does not create a mechanical rig or infer physical hinges.

## Selected-component camera angles — December 6, 2026

- The selected-part footer now has a compact **Angle** selector with **3/4**, **Front**, **Side**, **Back**, and **Top** views. Choosing an angle immediately reframes the current named component with the existing eased camera transition; it does not add another controller or change the component geometry.
- The named directions use the inspected model's local axes: three-quarter = +X/+Z, front = +X, side = +Z, back = −X, and top = +Y. The top view smoothly changes the camera up-vector to −Z so the model does not roll sideways; other views return to +Y.
- The angle selector is available only for a selected candidate component. It is disabled for raw mesh/topology-island inspection and when no model/component is selected. **Reset view** restores the three-quarter default, returns to the assembled overview, and resumes the normal overview camera behavior.
- Browser verification used the supplied original 9.90 MB GLB in Chromium with software WebGL (SwiftShader). All five camera-direction vectors reached their exact intended directions after transition; the top up-vector ended at −Z and all other views at +Y.
- Interaction checks passed for named-component selection, raw mesh selection (selector disabled), returning to a candidate region (selector re-enabled), Isolate / Restore, and Reset view. Desktop 1440×1000 and mobile 390×844 were checked. Mobile document width remained 390 px, the angle selector remained visible, and no page errors, console errors, or failed requests were recorded.
- As with the other prototype checks, software-rendered browser testing does not replace a review on a physical device with a GPU or the required artist review of candidate-part identities and labels.

## Exploded layout and viewport-aware framing — December 6, 2026

- Reworked all 17 presentation offsets so the top and back plates separate laterally, the neck and scroll rise, the four string candidates fan into distinct screen lanes, and the four peg candidates spread around the pegbox. Per-part spacing multipliers give larger plates and hardware clearer separation while preserving each group's original assembled transform.
- Increased the global exploded travel range and retained the existing individual entrance/exit rotation profiles and staggered order. The global Explode action now eases the camera out after all groups finish moving, fitting the visible 3D bounds rather than relying on the assembled-model camera distance.
- Camera fitting uses the actual bounds projected onto the current view's horizontal and vertical axes and the camera field of view. It keeps the composition in frame in landscape and portrait layouts without using an unnecessarily large bounding-sphere estimate.
- Assemble and the global In / Out choreography return or frame the camera at the end of their transitions. The assembled overview restores auto-rotation after the eased camera return. Replacing the GLB and Reset view clear the exploded framing state.
- A window-resize handler updates the camera projection and re-fits the exploded composition when the viewer changes aspect ratio. This complements the existing ResizeObserver and keeps portrait mobile views framed.
- Adaptive labels now search a wider set of positions and clamp candidate placements to the visible viewer edges before evaluating collisions. Leader lines remain attached to the component anchors.
- Final Playwright check used the supplied original 9.90 MB GLB and Chromium with software WebGL (SwiftShader). Desktop 1440×1000 and mobile 390×844 each showed all 17 component groups inside the camera frustum and all 16 named labels visible, unclipped, and without pairwise overlap.
- The same browser run completed Explode → Assemble → global Out → global In. All groups returned to their original assembled transforms; overview auto-rotation resumed; no page errors, console errors, or failed network requests were recorded.
- Software-rendered browser testing does not replace physical-device GPU testing, and the topology-backed candidate identities still need artist review.

## Exploded layout controls and independent part separation — December 6, 2026

- Added three named global exploded-layout presets in the Motion settings panel: **Compact** (0.76×), **Studio** (1.00×), and **Wide** (1.34×). They apply to all 17 groups and animate into place immediately when the composition is already exploded; otherwise the choice is retained for the next Explode action.
- Added a separate per-component **Part separation** control (0.45×–1.90×). On an exploded component it smoothly moves only that component to the new spacing target. The control is independent of **Travel distance**, which now scales the motion arc while the final exploded offset remains governed by Part separation and the overall layout preset.
- Reset restores the selected part's spacing to 1.00× and its Studio/timeline defaults without resetting the user's global layout choice.
- Opening Motion settings now collapses the tall Scene & rig audit, scrolls the panel to the editor, and switches the selected-part footer from sticky to normal document flow. The Motion settings flex item no longer shrinks below its contents, so the new controls remain clickable on narrow screens.
- Extended the adaptive label solver's search radius through 384 px. The extra portrait space gives labels more vertical placement options when 16 labels cluster around the instrument's neck/body.
- Actual-GLB Playwright verification: Compact/Studio/Wide produce 0.76×/1.00×/1.34× displacement ratios; setting a selected component to 1.70× changes its final offset by exactly 1.70×; changing Travel distance to 2.00× does not change that final offset; Reset restores separation to 1.00×.
- At 390×844, the three global layout controls were clickable with the selected-part footer below the editor. All 17 component groups remained inside the camera frame, all 16 labels were visible and unclipped, and there were no label overlaps or horizontal page overflow.
- The same run completed **Explode → Assemble → global Out → global In**, restoring all component transforms and overview auto-rotation. No page errors, console errors, or failed requests were recorded.
- Tests used Chromium with software WebGL (SwiftShader), not physical-device GPU rendering. Physical GPU checks and artist review remain outstanding.


## Selected-part exploded position controls — December 6, 2026

- Added independent per-component **X / Y / Z exploded-position offsets** alongside Part separation. Each axis ranges from −1.25 to +1.25 normalized model-space units; zero preserves the authored exploded direction.
- Offsets are stored per candidate component, remain independent of Travel distance and named animation presets, and update the selected part live while exploded. The global Compact / Studio / Wide scale is applied consistently.
- Reset restores all three offsets to zero with the other selected-part defaults.
- Candidate labels and triangle counts remain explicitly provisional where the source topology cannot prove a physical-part identity.


## Bounds-fitted component focus and independent close-up zoom — December 6, 2026

- Replaced the fixed bounding-sphere camera distance with a field-of-view fit calculated from all eight corners of the selected component's actual world-space bounds. The fit accounts for camera direction, viewport aspect ratio, perspective FOV, and depth toward the camera.
- This makes Focus more consistent for both broad plates and narrow/elongated candidate geometry, without changing component transforms or exploded offsets.
- Added a separate per-component **Focus zoom** slider from 0.75× to 1.65×. At 1.00× the selected component is fitted with a small margin; higher values create a closer crop and lower values show more surrounding space.
- Zoom values are stored independently by candidate component. Changing the slider while that component is focused smoothly updates the camera; otherwise the value is saved for the next Focus action.
- Focus zoom is independent of Part separation, X/Y/Z exploded offsets, Travel distance, and animation presets. Model replacement clears per-component focus preferences.
- The new slider remains inside the scrollable Motion editor, preserving the compact inspector and existing mobile footer layout.

- Camera transitions briefly suspend OrbitControls damping so scripted framing reaches the exact destination instead of inheriting leftover orbit deltas, then restore normal interactive damping when the transition completes. Reset and model replacement also restore damping if they interrupt a transition.
- A focused component is re-fitted when the viewer changes size, so portrait/landscape resizing does not silently return to the full-model overview or leave the selected part clipped.
- Regression checks on the supplied GLB: all five camera directions fitted the top plate at desktop size; the 1.40× zoom produced the expected 0.714× camera-distance ratio; four representative components (top plate, string candidate, peg assembly, tailpiece) fitted at 390×844; the zoom value persisted independently for separate components; and the Mobile Motion editor allowed the Focus zoom slider to be reached by scrolling without horizontal page overflow.


## Direct viewport component selection — December 6, 2026

- After the candidate component groups are available, clicking or tapping a visible 3D surface selects the nearest hit candidate directly in the viewport. The corresponding inspector row/callout state, selected-part detail, and component highlight are synchronized with the same selection workflow used by the list and labels.
- On the first valid click on the original loaded mesh, the viewer creates the audited candidate split locally, then repeats the raycast against the new component groups at the same pointer location. Empty-space clicks do not build the split.
- Pointer movement greater than 7 px is treated as a camera drag, not a component click, so OrbitControls rotation is preserved. Pointer cancellation clears the pending pick.
- The canvas title and inspector introduction now explain direct part picking, while the desktop cursor changes to a restrained crosshair once component picking is ready.
- Picking respects visibility, including Isolate mode: hidden components cannot be selected through the viewport. Labels and the component list remain available as alternative selection methods.

- Actual-GLB verification: the first exposed source-mesh click built the candidate split and selected the hit region. Subsequent direct viewport picks selected the top plate, back plate, neck, string candidate 1, peg assembly A, bridge, and tailpiece in the exploded view.
- A 55 px drag changed camera orientation but did not change the selected component. In solo mode, a click aimed at a previously exposed hidden component did not replace the isolated selection.
- Mobile verification at 390 × 844: a tap on an unobscured canvas surface selected the top plate; the same hidden-component / Isolate guard passed; document width remained 390 px. No page errors or failed network requests were recorded.


## On-canvas world-axis movement handles — December 6, 2026

- Added an optional, compact **Show handles / Hide handles** control beside the selected part's **Exploded position · World axes** editor. It becomes available only when a named candidate component is selected in the exploded view; the assembled instrument remains unchanged.
- The 3D gizmo exposes labeled **X**, **Y**, and **Z** endpoint handles. Dragging one moves only the selected component along that world axis. The existing per-part X/Y/Z values and sliders update from the same stored offset map, so viewport movement and numeric editing never create separate position state.
- The drag solver maps the pointer ray to the selected world-axis line, clamps each offset to the existing −1.25…+1.25 range in 0.05 steps, and preserves the component's separation, travel, rotation, speed, and named motion settings.
- OrbitControls are suspended only while a handle is dragged, then restored. Dragging elsewhere on the canvas still rotates the camera; hiding the gizmo restores the normal canvas/touch interaction. The gizmo scales with camera distance so it stays compact during component close-ups.
- Handles are hidden while an assemble/explode or component transition is running, and are unavailable in the assembled state. The existing numeric sliders remain available for precise adjustment.
- Actual-GLB Chromium/SwiftShader desktop tests passed for X, Y, and Z drags. Each drag changed only its own axis value, did not move the camera, and retained the selected component. Switching to another component showed independent zero offsets; returning restored the original part's three values. Hiding handles restored camera orbit, and Assemble hid/disabled the gizmo.
- Mobile checks passed at 390×844 with a real touchscreen pointer sequence: the X handle moved the selected component without page scrolling or horizontal overflow. Browser tests reported no page errors or failed requests.
- These checks used software-rendered Chromium (SwiftShader), not a physical GPU. Low-powered-device GPU performance and final creator/artist approval of the topology-backed candidate labels remain outstanding.


## Multi-component comparison — December 6, 2026

- Added a dedicated **Compare parts / Exit comparison** mode without changing the normal single-component inspection flow.
- The comparison selector exposes all 17 topology-backed candidate regions. A user can choose between two and four candidate components, or click/tap their visible geometry in the 3D viewport to add/remove them. The current single-component selection is carried into comparison as the first item when present.
- Each compared region receives a distinct, stable highlight colour; the matching selection row and comparison card use the same colour. The comparison is a true multi-highlight rather than repeatedly replacing the previous selected part.
- Comparison cards show the provisional confidence label, candidate description, mapped triangle count, assigned topology-island count, and current axis-aligned geometry span in source-model coordinate units. The source file does not define a confirmed physical measurement unit, so the UI does not label these spans as millimetres or centimetres.
- The four-component limit prevents the inspector from becoming overloaded. Individual choices can be toggled off, the Clear action removes every comparison highlight, and Exit comparison restores the previous single-component inspector and highlight.
- Entering comparison restores a prior Isolate view, disables single-part focus/isolate/motion actions and hides the move gizmo until comparison ends. Switching to a raw source mesh or topology island exits comparison cleanly.
- Actual supplied-GLB Chromium/SwiftShader checks passed: existing top-plate selection was carried into comparison; adding the back plate rendered two cards with 26,172 and 20,096 mapped triangles and distinct highlights; clicking the exposed bridge surface in the 3D viewport added it to the comparison; four simultaneous highlights were shown; a fifth component was correctly rejected via both selector and viewport; removing one component allowed a replacement; Clear removed all comparison highlights; and Exit restored the prior single-part selection.
- Mobile check at 390 × 844: comparison choices remain scrollable, three comparison cards render in the regression case, the document width stays 390 px, and no page errors or failed network requests were recorded.
- These checks used Chromium with SwiftShader software rendering, not a physical low-powered-device GPU. Physical-device performance and final creator/artist approval of provisional component identities remain outstanding.


## Creator identity review workflow — December 6, 2026

- Added a dedicated, collapsible Creator review workspace that appears only after the original inspected GLB passes the fixed-signature component split.
- Each of the 17 candidate regions can be inspected directly; the Inspect action selects and focuses that 3D component for visual review.
- Every region can be marked Not reviewed, Identity confirmed, Rename component, or Needs regrouping. Rename decisions capture the creator-approved name; regrouping decisions capture notes describing the geometry that needs correction. A review status is a creator decision, not an automatic inference from topology.
- Review decisions persist in browser storage on the device and can be exported to a JSON file. The file can be imported later to resume or revise a review. Import checks the review schema, version, and inspected model identifier before accepting entries.
- Export data includes candidate IDs, provisional labels/confidence, expected triangle counts, decision status, approved names, and correction notes. It does not silently rewrite the 3D labels or geometry; the reviewed decisions are an explicit handoff for the next implementation step.
- Review progress distinguishes confirmed, renamed, regrouping-needed, and pending items. A rename without a different approved name is called out as incomplete.
- The review workflow is part of the isolated prototype only. The homepage remains unchanged. The model's component map remains a topology-backed candidate split; creator confirmation is still required.


## Automatic low-power rendering profile — December 6, 2026

- Devices reporting four or fewer logical CPU threads, or four or fewer gigabytes of device memory, use a conservative rendering profile: antialiasing disabled, device-pixel-ratio capped at 1.0, and adaptive label-layout refresh at 140 ms instead of 80 ms. Other devices retain the existing 1.5 pixel-ratio cap, antialiasing, and 80 ms callout refresh.
- The full 24-angle / 13-ring callout placement search is preserved even in low-power mode; an initial reduced-search experiment caused minor overlap/clipping and was reverted.
- Actual-GLB Chromium/SwiftShader verification on a browser reporting two logical CPUs selected the low-power profile (pixel ratio 1.0, antialiasing off, 140 ms label refresh). All 16 callouts remained visible with zero measured overlap or clipping on settled desktop, after camera rotation, and at 390 × 844 mobile; label selection continued to work.
- Chromium/SwiftShader is a software renderer and its frame rate is not a valid proxy for the target computer's Intel integrated GPU. No physical-device frame-rate claim is made; the user's actual PC GPU test remains required.

## Local device performance report — December 6, 2026

- Added a five-second, browser-local performance test beside the collapsible Scene, rig & component explorer. It measures average FPS, average / p95 / maximum frame interval, long-task count and duration while the current model/view remains active.
- The exported JSON records coarse device hints (logical CPU count and device memory when available), viewport and device-pixel ratio, actual renderer pixel ratio / antialias setting / WebGL version, source model mesh and triangle counts, candidate component count, exploded state, and measured frame statistics.
- The report is created entirely in the user's browser. No hardware report or model data is sent to a server. Export is an explicit button action and produces violin-prince-device-diagnostic.json.
- The report includes an interpretation caveat: frame pacing depends on background load, power mode, thermals, and drivers. It is intended to capture a test on the target physical PC, not to certify a device from browser-declared memory/CPU hints.


## Applying creator-approved component labels — December 6, 2026

- Added explicit **Apply approved names** and **Restore provisional** actions to the Creator review panel.
- Identity-confirmed candidates retain their approved source name. Renamed candidates use the different creator-entered name in the 3D callout, geometry candidate list, selected-component inspector, and multi-component comparison cards.
- Candidates marked Needs regrouping or Not reviewed retain their provisional names and are not presented as approved. Their topology and mesh grouping remain unchanged.
- The original candidate label is retained separately from the current displayed label. Exported review JSON therefore keeps stable IDs and original candidate labels even after names are applied.
- The applied-name state persists locally and is included in the portable review JSON. Importing a matching model review restores both the decisions and whether approved names were applied. Restore provisional changes the display only; it does not erase creator decisions.
- The explicit apply / restore cycle does not change mesh geometry, topology assignments, or source asset data.

## Automated rig-readiness audit — December 6, 2026

The **Scene, rig & component explorer** now runs a structural articulation check on every loaded model. It distinguishes a real skin-bound mesh from scene nodes that are merely named like an armature.

- Checks for Three.js skinned meshes and matching runtime `skinIndex` / `skinWeight` attributes (the loader equivalents of glTF `JOINTS_0` / `WEIGHTS_0`).
- Counts non-zero weighted vertices, verifies weighted joint indices against the mesh skeleton, and reports the number of bones actually referenced by skinned-mesh skeletons.
- Lists embedded animation clips and their track counts, including explicit bone-target tracks.
- Checks morph targets and separately named mesh nodes containing “bow”.
- Labels a model as structurally skin-ready only when a skinned mesh has matching attributes, non-zero weights, a referenced skeleton, and no out-of-range weighted joint references. This is a data-presence check, not an animator certification.
- Exports `violin-prince-rig-readiness.json` locally on explicit request. The report does not upload the model or diagnostic data.

**Result for the supplied GLB:** 0 skinned meshes, 0 usable skin bindings, 0 bones referenced by a skinned-mesh skeleton, 0 embedded animation clips, 0 morph targets, and no separately named bow mesh. It is therefore reported as **STATIC / NON-SKINNED MODEL**. The existing component entrance, exit, explode, and focus interactions remain presentation transforms, not skeletal articulation.

**Validation:** actual-GLB Playwright checks passed for the negative/static-model result, JSON download, 17-group component split, and 390×844 mobile layout with no horizontal overflow or browser errors. A separate temporary synthetic-rig test exercised the positive path (weighted skinned mesh, bone-target animation track, morph target, and named bow); its local QA hook was removed and is not part of the committed viewer. Browser tests used Chromium with SwiftShader, not a physical-device GPU. Artist review and a replacement genuinely rigged asset remain required.

## Replacement-asset research — December 6, 2026

Two publicly listed models were downloaded and inspected locally as candidate references. Neither meets the full instrument-rig requirement, and neither has replaced the supplied model in the prototype.

### Violin and Bow — vinish.dev

- Listing: https://vinish.dev/free-3d-models/musical-instruments
- Downloaded GLB: 1.2 MB; measured 1 glTF node, 1 mesh, 13 mesh primitives, 0 skins, and 0 animation clips.
- The file contains violin and bow geometry, but both live under one generic node/mesh in the exported GLB. The primitives are not separately named physical components in the scene graph.
- CC BY 4.0 according to the source page; attribution is required.
- **Assessment:** potentially useful as a lightweight visual/reference source, but it is static and does not provide hand, finger, bow, or instrument skeletal controls.

### Seated String Player — Polyfork / Symphony Stagecraft

- Listing and technical notes: https://polyfork.dev/asset/seated-string-player-0bb3c9
- Downloaded GLB: 2.1 MB; measured 36 nodes, 8 meshes, 4 skin entries, and 3 animation clips.
- Each of the four skin entries references the same 22-joint humanoid skeleton: Hips, Spine, Spine1, Spine2, Neck, Head, shoulders, arms, forearms, hands, legs, feet and toe bases. There are no finger bones.
- The three clips are **Idle**, **Walk**, and **Run**, each with 44 channels. They are not violin-playing or bowing performances.
- The violin and bow are present as separate attached hierarchies under `attach-held-violin` and `attach-held-bow`. The violin body/metal and bow body/mount geometry are rigidly attached; they are not skinned instrument meshes.
- The listed character is a stylized seated performer, not the creator-approved Violin Prince identity.
- The source offers a free GLB and describes its mesh licence as CC BY 4.0; preserve the stated credit if redistributing the mesh.
- **Assessment:** technically useful as a reference for a character skeleton with hand attachment points and separate instrument/bow objects. It is not a ready-made final character, does not expose finger controls, and does not provide a violin-playing animation or an instrument component rig.

### Acceptance requirements for a final replacement

Do not accept an asset merely because its marketplace title says “rigged”. The replacement must pass the prototype's structural audit and a visual animator review:

1. A conventional, creator-approved acoustic violin with separately named and independently inspectable instrument parts.
2. A separate bow object with its own pivot and a clean attachment point for the bow hand.
3. A usable character skeleton with left/right hand and individual finger controls if human performance animation is part of the delivery.
4. Non-zero, valid skin weights and correctly referenced joints for every mesh that is intended to deform.
5. Playing-specific animation/control evidence: left-hand finger placement, bow-arm travel, wrist articulation, and a stable instrument hold. Idle/walk/run clips alone do not satisfy this requirement.
6. A licence that explicitly permits the intended website use and any required attribution.

**Current decision:** keep the inspected user-supplied violin as the visual reference inside the isolated prototype. Keep both researched downloads as non-final technical references only. No candidate is approved or installed as the replacement; the user identity and violin appearance must not be silently substituted.
