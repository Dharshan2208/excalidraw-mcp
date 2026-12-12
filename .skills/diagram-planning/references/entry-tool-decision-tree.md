# Entry Tool Decision Tree

Use the right entry mechanism up front so you spend calls refining clarity rather than tearing down generated layouts.

| Task Scenario | Recommended Entry Tool(s) | Toolset Availability | Why |
| :--- | :--- | :--- | :--- |
| Multi-tier architecture, C4, custom frame layout | `batch_mutate` or `add_frame` + `create_shape` + `create_connector` | `core` & `full` | Full control over tier coordinates, frame containment, semantic colors, and orthogonal face selection |
| Edit or extend existing `.excalidraw` scene | `inspect_scene(mode="summary" \| "find")` -> `update_element` / `delete` / `create_connector` / `batch_mutate` | `core` & `full` | Preserves human layout edits and existing frame structure with minimal diffs |
| Quick flowchart / DAG from text (`flowchart TD/LR` or `graph`) | `generate_diagram(format="mermaid", ...)` | **`EXCALIDRAW_TOOLSET=full` only** | Fast baseline layout for flowchart/graph DAGs; Mermaid parser rejects sequence/class/state/ER diagrams |
| Quick clustered DSL topology | `generate_diagram(format="architecture", ...)` or `format="graph"` | **`EXCALIDRAW_TOOLSET=full` only** | Auto-places layered nodes and frame clusters via Sugiyama layout |
| Save `.excalidraw` / Obsidian or export PNG / SVG files | `scene_storage`, `export_png`, `export_svg` | **`EXCALIDRAW_TOOLSET=full` only** | In default `core` mode, inspect PNG visually via `preview()` or read raw JSON via `inspect_scene(mode="resource", resource_uri="excalidraw://active/scene.json")` |

## Parameter Accuracy Checklist

- `create_shape` expects `w` and `h` (not `width` / `height`), plus `font_family` (not `fontFamily`).
- `batch_mutate` creates rectangles/circles/diamonds via `"action": "add_rectangle"` / `"add_circle"` / `"add_diamond"` with `client_id` and `"client:<id>"` references.
- Always pass `elbowed=True` (or leave `elbowed` unset for smart `"auto"` obstacle routing) when connecting shapes across tiers or frames.
