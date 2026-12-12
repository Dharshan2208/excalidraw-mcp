---
name: diagram-planning
description: Plan Excalidraw diagrams upfront before creating elements or choosing tools. Use whenever starting a new architecture diagram, flowchart, system overview, or modifying an unfamiliar existing scene where scope, node inventory, tier structure, 60-30-10 color palette, or tool choice (`create_shape`/`batch_mutate` vs `generate_diagram`) needs to be decided first.
---

# Diagram Planning

Produce a brief written blueprint before placing shapes on the canvas. Five minutes of structure upfront prevents overlapping frames, crossed connectors, and full-canvas redraws later.

## 1. Identify Goal, Scope, and Entry Path

Choose the entry workflow based on what the user already has:

1. **New multi-tier architecture or rich diagram**: Use `batch_mutate` (or `add_frame` + `create_shape` + `create_connector`) with explicit coordinates, semantic fills, and frame containers.
2. **Quick flowchart / DAG (`EXCALIDRAW_TOOLSET=full` only)**: Use `generate_diagram(format="mermaid", ...)` for `flowchart` or `graph` syntax, or `format="architecture"` / `"graph"`, then inspect and refine. Mermaid supports `flowchart`/`graph` only — build sequence, ER, state, and custom C4 layouts directly with primitives.
3. **Modifying or extending an existing scene**: Read first (`inspect_scene(mode="summary")`, `inspect_scene(mode="find")`, or `preview()`), plan minimal diffs (`update_element`, `create_connector`, `delete`, or `batch_mutate`), and preserve untouched clusters.
4. **Saving & Exporting (`core` & `full`)**: Use `scene_storage` for `.excalidraw`/Obsidian save & export and `export_diagram(format="png"|"svg")` for raster or vector disk files in BOTH `core` and `full` modes.

See [references/entry-tool-decision-tree.md](references/entry-tool-decision-tree.md) for the exact `core` vs `EXCALIDRAW_TOOLSET=full` matrix.

## 2. Node Inventory and Cognitive Density Cap

- List every node, boundary frame, data store, and edge explicitly before emitting geometry.
- **Target `<= 7` primary nodes per view or frame** (cognitive 7±2 limit so a viewer scans the whole diagram in one glance).
- **Split above 12–15 total nodes**: Break larger topologies into a Level-1 System Overview plus focused Level-2 subsystem frames or separate `.excalidraw` files rather than cramming boxes into a spider-web.
- Keep node labels concise (`1–3 words` title + optional short subtitle on line 2). Extended notes belong outside boxes as canvas annotations or markdown companions.

## 3. Tiering and Reading Direction

Establish one consistent primary axis because mixed axes make dependencies hard to trace:
- **Left-to-Right (LR)**: Request pipelines, event streams, CI/CD workflows, state machines.
- **Top-to-Bottom (TB)**: Multi-tier client -> gateway -> service -> storage stacks, cloud infrastructure, decision trees.

Standard spacing budget:
- **Horizontal gap (`dx`)**: `80–100px` between sibling columns (`minimum 30px`).
- **Vertical gap (`dy`)**: `60–80px` between tiers.
- **Frame padding**: `>= 40px` around every child so frame titles and connector elbows have clean corridors.

## 4. Semantic 60-30-10 Palette Plan

Assign colors by architectural role rather than decorating at random:
- **60% Neutrals**: Canvas `#ffffff`, frame fill `#f8f9fa` (`strokeColor="#868e96"`), borders `#495057`, primary text `#1e1e1e`.
- **30% Core Structure**: Primary services / steps `#e7f5ff` fill + `#1971c2` stroke; gateways `#e3fafc` fill + `#0c8599` stroke.
- **10% Accents**: Databases / storage `#ebfbee` fill + `#2f9e44` stroke; queues / async `#fff9db` fill + `#f08c00` stroke; auth / external / failure `#fff5f5` fill + `#e03131` stroke.

## Good vs Bad Plan Example

**Bad** (leaps straight into overlapping coordinates, floating arrows, unlabeled edges):
> "Drawing 18 microservices with `add_arrow` at arbitrary coordinates."

**Good** (scoped blueprint with exact tools and roles):
> - **View**: Checkout & Payment Context (TB, 6 primary nodes across 3 tiers)
> - **Frames**: `Edge & API` (`#f8f9fa`), `Core Domain` (`#f8f9fa`), `Persistence` (`#f8f9fa`)
> - **Nodes**: Web App, API Gateway (`#e3fafc`), Orders API & Payment Svc (`#e7f5ff`), Orders DB (`#ebfbee`), Event Bus (`#fff9db`)
> - **Entry**: `batch_mutate` creating shapes (`w=160, h=70`) and `connect` (`elbowed=True`), followed by `auto_fix_layout(dry_run=True)` and `preview()`.
