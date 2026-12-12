---
name: architecture-diagrams
description: Construct software architecture, C4, cloud infrastructure, microservice topology, database schema, and network diagrams with frames, semantic tiers, code blocks, and bound orthogonal connectors. Use whenever designing or editing technical system topologies after scoping the diagram plan.
---

# Architecture & System Diagrams

Build crisp, layered technical topologies where every subsystem lives inside a named frame, shapes own their bound labels, and connectors cleanly distinguish synchronous requests from async events.

## Core Construction Sequence

1. **Lay Out Frames First (`add_frame`)**: Create deployment or trust boundaries (`Clients`, `API Edge`, `Core Services`, `Data & Messaging`, `External`) with `>= 40px` padding on all sides (`w` >= children span + `80px`, `h` >= children span + `90px`). Put `name` cleanly; frame styling uses `strokeColor`, `backgroundColor`, `fillStyle`.
2. **Add Tiered Shapes (`create_shape` or `batch_mutate`)**:
   - Use **exact parameter names**: `type="rectangle"|"ellipse"|"diamond"`, `x`, `y`, `w`, `h`, `label`, `font_family`, `font_size`, `roundness="adaptive"`, `roughness=1`, `frame_id`. Never pass `width`/`height` or `fontFamily` to `create_shape`.
   - Prefer bound `label=` on `create_shape` instead of floating `add_text` so moving or resizing a box in Excalidraw moves its caption automatically.
   - Standard sizes: Service (`w=160, h=70`), Database/Cache (`w=140, h=75`), Gateway (`w=180, h=65`).
3. **Add Code Snippets When Helpful (`batch_mutate` `add_code_block`)**: Embed small JSON payloads, SQL schemas, or API routes alongside components inside architecture views (`language="json"|"sql"|"python"`).
4. **Connect Boundaries & Dependencies (`create_connector`)**:
   - Always use `create_connector(source_id=..., target_id=..., ...)` with explicit IDs or `batch_mutate` `"client:<id>"` refs so arrowheads snap dynamically when humans drag boxes later.
   - Use **solid** connectors (`strokeStyle="solid"`, `elbowed=True`) for synchronous HTTP/gRPC/SQL calls.
   - Use **dashed** connectors (`strokeStyle="dashed"`, `elbowed=True`) for Kafka/SQS/webhooks/async replication.
   - Specify `source_face` / `target_face` (`"top"|"bottom"|"left"|"right"`) for fan-in/fan-out hubs so parallel lines enter cleanly on dedicated sides.
5. **Title & Legend (`add_text`)**: Place a canvas title (`font_size=28`, `#1e1e1e`) above the top frame (`y - 60`) and subtitle (`font_size=14`, `#495057`) at `y - 25`.

## Editing an Existing Architecture Diagram

When extending or refactoring an existing system diagram:
1. Call `inspect_scene(mode="find", type="frame")` and `inspect_scene(mode="summary")` to gather real IDs, bounds, and frame memberships.
2. Insert new components inside existing frames via `create_shape(..., frame_id=...)` or resize the frame first with `update_element(element_id=frame_id, width=..., height=...)` so nothing clips outside frame bounds.
3. Rewire or move nodes with `update_element(element_id=..., x=..., y=...)`; bound connectors automatically translate or reroute.

## Good vs Bad Construction Example

**Bad** (floating unlabeled boxes, raw disconnected arrow, tight coordinates):
```json
create_shape(type="rectangle", x=100, y=100, w=150, h=60)
add_text(x=130, y=120, content="API")
add_arrow(x=250, y=130, x2=350, y2=130)
```

**Good** (atomic `batch_mutate`, semantic fill, bound label, bound orthogonal connector):
```json
batch_mutate(operations=[
  {"action": "add_frame", "client_id": "edge", "name": "Edge Tier", "x": 60, "y": 100, "w": 460, "h": 170, "backgroundColor": "#f8f9fa", "strokeColor": "#868e96"},
  {"action": "add_rectangle", "client_id": "gw", "x": 100, "y": 150, "w": 160, "h": 70, "label": "API Gateway\nEnvoy / TLS", "backgroundColor": "#e3fafc", "strokeColor": "#0c8599", "roundness": "adaptive", "frame_id": "client:edge"},
  {"action": "add_rectangle", "client_id": "auth", "x": 320, "y": 150, "w": 160, "h": 70, "label": "Auth Service\nOAuth2 / JWT", "backgroundColor": "#e7f5ff", "strokeColor": "#1971c2", "roundness": "adaptive", "frame_id": "client:edge"},
  {"action": "connect", "source_id": "client:gw", "target_id": "client:auth", "label": "gRPC validate", "elbowed": True, "source_face": "right", "target_face": "left"}
])
```

See [references/architecture-patterns.md](references/architecture-patterns.md) for reusable C4/microservice/event-driven coordinate templates.
