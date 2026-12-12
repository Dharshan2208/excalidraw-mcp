# Diagram Delivery Checklist

Verify every item below before marking a diagram complete:

## Geometry & Layout
- [ ] `auto_fix_layout(dry_run=True, repair_scope="all", min_gap=30.0)` returns `no_changes_needed` (or all reported defects intentionally reviewed).
- [ ] If defects appeared, `auto_fix_layout(dry_run=False, repair_scope="all", aggressiveness="balanced", min_gap=30.0)` (or `"connectors"`, `"frames"`, `"overlaps"`, `"text"`) resolved them without breaking intentional layout.

## Visual Inspection
- [ ] `preview(scale=1.0, padding=40, background=True)` inspected directly for text clipping, readability, and contrast.
- [ ] Primary nodes per frame/view respect `<= 7` clarity target (`<= 15` total before splitting).
- [ ] Connector labels sit clearly away from corners and shape borders.

## Human Editability
- [ ] `inspect_scene(mode="elements", limit=200)` confirms functional `arrow` elements carry `startBinding.elementId` and `endBinding.elementId`.
- [ ] Shape labels have `containerId` pointing to their host element rather than floating loose.
- [ ] No elements are unexpectedly locked (`locked: false`).

## Saved / Exported Artifacts
- [ ] **With `EXCALIDRAW_TOOLSET=full`**: native editable `.excalidraw` saved via `scene_storage(action="save", name="...", overwrite=True)` and/or PNG/SVG exported via `export_png` / `export_svg` as requested.
- [ ] **In default `core` mode**: active JSON retrieved cleanly via `inspect_scene(mode="resource", resource_uri="excalidraw://active/scene.json")` (and PNG preview inspected via `preview()`).
