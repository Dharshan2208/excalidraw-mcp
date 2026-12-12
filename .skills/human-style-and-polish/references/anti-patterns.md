# Visual Anti-Patterns & Concrete Fixes

| Anti-Pattern | Visual Symptom | Why It Happens | Concrete MCP Fix |
| :--- | :--- | :--- | :--- |
| Spider-web crossings | Connectors zigzag over unrelated shapes | Using `elbowed=False` across dense clusters or missing `source_face`/`target_face` | Rebind via `update_element(element_id=arr_id, routing_mode="orthogonal")` and run `auto_fix_layout(dry_run=False, repair_scope="connectors")` |
| Text overflowing boxes | Long label extends outside rectangle or slanted diamond edges | Passing short widths or forgetting diamonds have tapered corners | Resize box (`update_element(..., width=200, height=115)` for diamonds) or call `auto_fix_layout(dry_run=False, repair_scope="text")` |
| Rainbow clutter | 7+ bright colors without role mapping | Styling boxes arbitrarily | Apply the 60-30-10 palette in [palette-catalog.md](palette-catalog.md) using `update_element(backgroundColor=..., strokeColor=...)` |
| Unbound floating labels | Dragging a node leaves its label stranded | Calling `add_text` inside a rectangle instead of `create_shape(..., label=...)` | Delete floating `text` and call `update_element(element_id=shape_id, label="...")` so Excalidraw binds them |
| Disconnected arrows | Moving boxes leaves arrowheads pointing into empty space | Calling `add_arrow(x, y, x2, y2)` instead of `create_connector` | Replace with `create_connector(source_id=..., target_id=..., elbowed=True)` |
| Robotic box wall | Uniform `roughness=0`, crisp sharp corners (`roundness="sharp"`), zero gaps | Defaulting away Excalidraw warmth or skipping padding | Set `roughness=1`, `roundness="adaptive"`, `min_gap >= 30`, and frame padding `>= 40` |
| Clipped frame children | Nodes extend past container frame borders | Placing shapes near frame edges before checking child bounds | Run `auto_fix_layout(dry_run=False, repair_scope="containment")` or expand the frame with `update_element(frame_id, width=..., height=...)` |
