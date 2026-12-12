---
name: verify-and-editable-handoff
description: Run the final geometry, visual inspection, human-editability audit, and export/save gate before completing any diagram task. Use right before finishing a diagram, when asked to export PNG/SVG/Obsidian/.excalidraw, or when checking/fixing overlaps, clipped text, unbound arrows, or broken layout.
---

# Verification & Editable Handoff

Never hand back a diagram based on coordinate math alone — render, inspect geometry, confirm human editability, and deliver clean exports.

## Step 1: Geometry & Containment Check (`auto_fix_layout`)

Run a dry-run audit first to spot overlaps, spacing gaps `< min_gap`, overflowing labels, or elements escaping frame bounds:
```json
auto_fix_layout(dry_run=True, repair_scope="all", min_gap=30.0)
```
Valid arguments:
- `repair_scope`: `"all"` | `"overlaps"` | `"frames"` | `"connectors"` | `"text"`
- `aggressiveness`: `"gentle"` | `"balanced"` | `"thorough"`

If defects are reported (`status != "no_changes_needed"`), run repair:
```json
auto_fix_layout(dry_run=False, repair_scope="all", aggressiveness="balanced", min_gap=30.0)
```
If auto-repair distorts deliberate spacing, call `undo()` immediately and resolve the specific node with targeted `update_element(..., x=..., y=...)` or `move(...)` + `batch_mutate`.

## Step 2: Visual Preview Inspection (`preview`)

Always inspect the actual rendered image to catch label truncation, contrast problems, or awkward connector corners that JSON checks miss:
```json
preview(scale=1.0, padding=40, background=True, format="png")
```
Verify visually:
- Canvas title is cleanly separated above top elements.
- Every box label has comfortable internal margins (`>= 10px`) with zero border touch.
- Connector arrowheads land squarely on box boundaries (`15px+` away from unrelated boxes).
- Arrows do not overwrite text labels.

## Step 3: Human-Editability Audit (`inspect_scene`)

Call `inspect_scene(mode="elements", limit=200)` (or `mode="describe"`) and confirm the scene remains pleasant for humans to edit in Excalidraw:
1. **Bound Connectors**: Every functional `arrow` has populated `startBinding.elementId` and `endBinding.elementId` (dragging a node moves its arrows cleanly).
2. **Bound Text**: Shape and arrow labels carry `containerId` pointing to their host element rather than floating loose.
3. **Unlocked Elements**: Elements have `locked: false` unless explicitly requested otherwise.

## Step 4: Save & Export

**Note on `EXCALIDRAW_TOOLSET`**:
- With **`EXCALIDRAW_TOOLSET=full`**:
  1. Native editable file: `scene_storage(action="save", name="<diagram-name>", overwrite=True)` (and optionally `format="obsidian"` or `action="share_url"` only when user requests upload/sharing).
  2. High-res image: `export_png(name="<diagram-name>", directory="docs", scale=2.0, overwrite=True)` and/or `export_svg(...)`.
- In default **`core` mode** (`scene_storage` / `export_png` / `export_svg` are full-only):
  1. Use `inspect_scene(mode="resource", resource_uri="excalidraw://active/scene.json")` to obtain the validated `.excalidraw` JSON and inform the user if they want PNG/SVG/file saving enabled (`EXCALIDRAW_TOOLSET=full`), or write/deliver only if appropriate to the workspace request.

Complete every item in [references/delivery-checklist.md](references/delivery-checklist.md) before reporting completion.
