---
name: flowcharts-and-processes
description: Build clear flowcharts, branching decision trees, state machines, CI/CD pipelines, swimlanes, and step-by-step process diagrams. Use when visualizing conditional branching (diamonds), loop-backs, sequential workflows, or editing process steps rather than static service/database architecture.
---

# Flowcharts & Process Diagrams

Design scannable execution flows with a single entry point, unambiguous branching diamonds, labeled branches, and non-crossing retry loops.

## Structural Rules That Prevent Spaghetti Flows

1. **Single Start Entry**: Create one rounded pill (`create_shape(type="rectangle", x=..., y=..., w=160, h=55, roundness="round", backgroundColor="#e6fcf5", strokeColor="#0ca678", label="Start: ...")`). Multiple entry points confuse readers about initialization order.
2. **True Diamonds for Decisions**: Only conditional branches use `type="diamond"`. Size diamonds **at least `w=180, h=110`** so multi-word questions ending with `?` fit inside the tapered center without overflowing slanted edges.
3. **Label Every Outlet Branch**: Every `create_connector` exiting a diamond MUST carry a `label=` (`"Yes"`, `"No"`, `"Retry"`, `"Timeout"`, `"Valid"`). Unlabeled decision edges force readers to guess which path matches true/false.
4. **Explicit Outcome Terminals**: End every branch at a rounded terminal pill:
   - Success / Done: `backgroundColor="#ebfbee"`, `strokeColor="#2f9e44"`
   - Abort / Error / Dead-letter: `backgroundColor="#fff5f5"`, `strokeColor="#e03131"`
   - Action step: `backgroundColor="#e7f5ff"`, `strokeColor="#1971c2"`
   - Async wait / Queue check: `backgroundColor="#fff9db"`, `strokeColor="#f08c00"`
5. **Perimeter Routing for Loops & Retries**: Set `elbowed=True` (or `routing_mode="orthogonal"`) on branching/retry connectors. Route backward loops cleanly off the lateral perimeter (`source_face="left"` -> `target_face="left"` or `"right"` -> `"right"`) with `>= 60px` clearance from the main trunk so backward edges never bisect foreground steps.
6. **Swimlanes (`add_frame`)**: For cross-actor workflows (Client / API / Worker / Reviewer), create parallel horizontal or vertical frames spaced cleanly apart before placing steps inside `frame_id`.

## Editing Existing Flowcharts

To add a branch or fallback path in an existing flowchart:
1. Run `inspect_scene(mode="find")` to locate upstream and downstream step IDs and their `x`/`y` coordinates.
2. Shift downstream shapes cleanly using `batch_mutate` `"move"` operations (preserving `>= 80px` step gaps), then insert the new `diamond` step and rebind connectors via `delete` + `create_connector`.
3. Finish with `auto_fix_layout(dry_run=True)` and `preview()`.

## Good vs Bad Flowchart Branching

**Bad** (small diamond causes text overflow, unlabeled exit arrows collide on trunk):
```json
create_shape(type="diamond", x=100, y=200, w=100, h=60, label="Token Valid Check Passed?")
create_connector(source_id=d1, target_id=ok)
create_connector(source_id=d1, target_id=err)
```

**Good** (generous diamond, orthogonal face assignments, labeled branches, color-coded outcomes):
```json
batch_mutate(operations=[
  {"action": "add_diamond", "client_id": "chk", "x": 110, "y": 200, "w": 200, "h": 120, "label": "Token Valid?", "backgroundColor": "#fff9db", "strokeColor": "#f08c00"},
  {"action": "add_rectangle", "client_id": "ok", "x": 130, "y": 400, "w": 160, "h": 60, "roundness": "round", "label": "Allow Request", "backgroundColor": "#ebfbee", "strokeColor": "#2f9e44"},
  {"action": "add_rectangle", "client_id": "err", "x": 400, "y": 230, "w": 160, "h": 60, "roundness": "round", "label": "Return 401", "backgroundColor": "#fff5f5", "strokeColor": "#e03131"},
  {"action": "connect", "source_id": "client:chk", "target_id": "client:ok", "label": "Yes", "elbowed": True, "source_face": "bottom", "target_face": "top"},
  {"action": "connect", "source_id": "client:chk", "target_id": "client:err", "label": "No", "elbowed": True, "source_face": "right", "target_face": "left"}
])
```

See [references/flowchart-patterns.md](references/flowchart-patterns.md) for retry loops, CI/CD pipelines, and swimlane coordinate templates.
