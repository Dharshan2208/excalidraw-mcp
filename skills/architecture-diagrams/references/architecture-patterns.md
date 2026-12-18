# Architecture Coordinate & Pattern Reference

All coordinates assume a clean origin (`x=80, y=100`), `>= 40px` frame padding, `>= 80px` horizontal sibling gaps, and the canonical 60-30-10 palette.

## Pattern 1: Three-Tier Request Path (Top-to-Bottom)

1. **Title (`y=40`)**: `add_text(x=80, y=40, content="Order Service Architecture", font_size=28, font_family="hand")`
2. **Tier 1 — Ingress Frame (`y=110, h=170`)**:
   - Frame: `x=80, y=110, w=560, h=170`, fill `#f8f9fa`, stroke `#868e96`
   - Nodes inside (`y=160, w=160, h=70`): `Web SPA` (`x=140`, `#e7f5ff`/`#1971c2`), `API Gateway` (`x=420`, `#e3fafc`/`#0c8599`)
3. **Tier 2 — Domain Services (`y=340, h=180`)**:
   - Frame: `x=80, y=340, w=560, h=180`, fill `#f8f9fa`, stroke `#868e96`
   - Nodes inside (`y=395, w=160, h=70`): `Orders API` (`x=140`, `#e7f5ff`/`#1971c2`), `Payment Worker` (`x=420`, `#e7f5ff`/`#1971c2`)
4. **Tier 3 — Data & Messaging (`y=580, h=180`)**:
   - Frame: `x=80, y=580, w=560, h=180`, fill `#f8f9fa`, stroke `#868e96`
   - Nodes inside (`y=635, w=160, h=70`): `Orders Postgres` (`x=140`, `#ebfbee`/`#2f9e44`), `Events Kafka` (`x=420`, `#fff9db`/`#f08c00`)
5. **Connectors**:
   - Synchronous (`strokeStyle="solid"`, `elbowed=True`): Gateway -> Orders API (`HTTPS REST`), Orders API -> Orders Postgres (`SQL`)
   - Async (`strokeStyle="dashed"`, `elbowed=True`): Orders API -> Events Kafka (`OrderCreated`), Events Kafka -> Payment Worker (`consume`)

## Pattern 2: Fan-Out / Broker Hub (Left-to-Right)

Use explicit `source_face` / `target_face` on `create_connector` (or `batch_mutate` `"connect"`) so parallel arrows fan out cleanly along distinct sides instead of overlapping:
```json
batch_mutate(operations=[
  {"action": "add_rectangle", "client_id": "pub", "x": 80, "y": 240, "w": 160, "h": 70, "label": "Ingest API", "backgroundColor": "#e7f5ff", "strokeColor": "#1971c2", "roundness": "adaptive"},
  {"action": "add_rectangle", "client_id": "bus", "x": 340, "y": 240, "w": 170, "h": 70, "label": "Event Bus", "backgroundColor": "#fff9db", "strokeColor": "#f08c00", "roundness": "adaptive"},
  {"action": "add_rectangle", "client_id": "w1", "x": 620, "y": 140, "w": 160, "h": 70, "label": "Search Indexer", "backgroundColor": "#e7f5ff", "strokeColor": "#1971c2", "roundness": "adaptive"},
  {"action": "add_rectangle", "client_id": "w2", "x": 620, "y": 340, "w": 160, "h": 70, "label": "Audit Sink", "backgroundColor": "#ebfbee", "strokeColor": "#2f9e44", "roundness": "adaptive"},
  {"action": "connect", "source_id": "client:pub", "target_id": "client:bus", "label": "publish", "strokeStyle": "dashed", "elbowed": True, "source_face": "right", "target_face": "left"},
  {"action": "connect", "source_id": "client:bus", "target_id": "client:w1", "label": "events", "strokeStyle": "dashed", "elbowed": True, "source_face": "right", "target_face": "left"},
  {"action": "connect", "source_id": "client:bus", "target_id": "client:w2", "label": "archive", "strokeStyle": "dashed", "elbowed": True, "source_face": "right", "target_face": "left"}
])
```
