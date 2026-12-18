# Architecture & Implementation

This document provides a technical deep dive into the internal design, subsystems, and execution flow of the Excalidraw MCP Server (`excalimcp`).

![Excalidraw MCP Architecture](architecture.png)
*Figure: Multi-tier architectural topology of the Excalidraw MCP server.*

---

## Architectural Overview

The server operates as an in-memory Model Context Protocol (MCP) server running on FastMCP, mediating between AI coding assistants, human editors, and diagram files.

```mermaid
flowchart TD
    subgraph ClientLayer["AI Clients & Hosts"]
        Claude["Claude Desktop / Claude Code"]
        Cursor["Cursor / Zed / OpenCode"]
        Agy["Google Antigravity CLI"]
    end

    subgraph ProtocolEdge["MCP Protocol Gateway (FastMCP)"]
        RPC["stdio JSON-RPC 2.0 Handler"]
        Filter["Toolset Filter (core: 14 / full: 18)"]
        ResMgr["Resource & Prompt Registry"]
    end

    subgraph CoreEngine["Application Core (SceneService)"]
        State["SceneState (In-Memory Element Graph)"]
        History["Undo / Redo Snapshot Stack"]
        Trans["Transactional Mutation Coordinator"]
    end

    subgraph Geometry["Geometric & Layout Engine"]
        Routing["routing.py: Obstacle Routing & Lanes"]
        TextPadding["text_padding.py: FreeType Metrics"]
        AutoFix["auto_fix.py: 5-Phase Repair Engine"]
    end

    subgraph OutputPersist["Persistence, Rendering & Visualizer"]
        Pillow["renderer.py: Headless Pillow PNG"]
        SceneIO["scene.py: Atomic Schema v2 JSON"]
        ShareAES["sharing.py: AES-GCM excalidraw.com"]
        LiveWS["live_server.py: Starlette WebSocket"]
    end

    ClientLayer -->|"stdio JSON-RPC"| RPC
    RPC --> Filter
    Filter --> Trans
    ResMgr -.->|"Static / Parameterized"| ClientLayer
    Trans --> State
    Trans --> History
    State <--> Geometry
    State --> OutputPersist
    LiveWS -.->|"Bidirectional Sync"| Browser["Interactive Browser Canvas"]
```

---

## Subsystems

### 1. Protocol Layer (FastMCP & stdio)
- Implements the MCP JSON-RPC 2.0 specification over standard input/output (`stdio`).
- Registers tools with explicit input and output schemas, JSON Schema constraints, and safety annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`).
- Controls tool schema exposure based on `EXCALIDRAW_TOOLSET`:
  - `core` (default): 14 curated tools (~5,118 `cl100k_base` tokens compact JSON).
  - `full`: 18 tools (~7,232 `cl100k_base` tokens compact JSON).
- Strips redundant `outputSchema` definitions, hoists shared `$defs`, flattens nullable unions, and serializes tool outputs to minified compact JSON.
- Serves static and parameterized MCP resources (`excalidraw://capabilities`, `excalidraw://fonts`, `excalidraw://guide/{topic}`, `exca-mcp://skills/index`, `exca-mcp://skills/{name}`) and task prompts.

### 2. State & Transaction Engine (`SceneService`)
- **Single Source of Truth (`SceneState`)**: Maintains the active scene elements, app state, and embedded files in memory.
- **Atomic Mutations**: Mutations increment a monotonic revision counter. Operations that encounter errors abort cleanly without leaving partial state.
- **Undo History**: Process-local undo history stack, bounded by `EXCALIDRAW_HISTORY_LIMIT` (snapshots) and `EXCALIDRAW_MAX_HISTORY_BYTES` (memory budget).

### 3. Geometric Computation Subsystems

#### Obstacle-Aware Routing (`routing.py`)
- Calculates orthogonal connector paths between shapes using Manhattan routing.
- Identifies bounding box obstacles and routes connectors through free clearance corridors (15 px margin).
- Dynamically attaches to cardinal-face dock ports (top, bottom, left, right) on shapes.
- Displaces parallel multi-edge connections into distinct lanes (24 px displacement) to avoid line superposition.

#### Text Metrics & Font Padding (`text_padding.py`, `fonts.py`)
- Analyzes font metrics and string lengths using FreeType and Pillow.
- Ensures text labels fit within inscribed rectangular, rhombus, and ellipse boundaries with proper internal margins.

#### Automated Layout Repair Engine (`auto_fix.py` / `auto_fix_layout`)
- Implements a deterministic 5-phase repair pipeline:
  1. Container text clipping expansion outward from center (never modifies user label text).
  2. Minimal-displacement overlap resolution along the axis of least resistance (preserves grouped elements and shapes marked `customData.allow_overlap = true`).
  3. Frame boundary containment padding expansion.
  4. Obstacle-aware connector rerouting around intermediate obstacles.
  5. Component spacing adjustments (`min_gap` threshold scaled by `min_gap * 0.65`, ~`19.5px` at default `30.0px`).
- **Repair controls**: `dry_run` (simulate without mutating state), `repair_scope` (`"all" | "overlaps" | "connectors" | "containment" | "text" | "spacing"`), `aggressiveness` (`"gentle"` `0.8x` | `"balanced"` `1.0x` | `"aggressive"` `1.35x`), and `verbose` (`False` returns compact summaries).
- **Transactional Rollback Guarantee**: Snapshots the active scene before applying repairs; if post-repair diagnostics detect regression, restores the snapshot cleanly (`rolled_back = True`), or returns `status = "no_changes_needed"` when clean.

```mermaid
flowchart LR
    P0["Defect Diagnostics"] --> P1["Phase 1: Text Clipping Expansion"]
    P1 --> P2["Phase 2: Minimal De-Collision"]
    P2 --> P3["Phase 3: Frame Padding Expansion"]
    P3 --> P4["Phase 4: Connector Rerouting"]
    P4 --> P5["Phase 5: Node Spacing Adjustment"]
    P5 --> P6{"Defects Improved?"}
    P6 -- "Yes" --> P7["Commit Revision"]
    P6 -- "Regression Detected" --> P8["Rollback to Snapshot"]
```

| Before Auto-Fix (Overlapping & Crowded Nodes) | After Auto-Fix (Repaired Clearances & Aligned Routing) |
|---|---|
| ![Before Auto-Fix](images/before_autofix.png) | ![After Auto-Fix](images/after_autofix.png) |

### 4. Rendering & Export Subsystems
- **Headless Rasterization (`renderer.py`)**: Pillow-powered rasterization generating PNG exports up to 8192 px and inline previews capped to model envelopes (`max_dimension=1568`).
- **Scene Serialization (`scene.py`)**: Confined, atomic scene persistence in native Excalidraw Schema v2 format (`.excalidraw`).
- **Encrypted Web Sharing (`sharing.py`)**: Client-side 128-bit AES-GCM encrypted URL generation for direct sharing to `excalidraw.com`.

### 5. Live Canvas Synchronization Engine (`live_server.py`)
- Starlette / Uvicorn ASGI engine running on a background thread.
- WebSocket bi-directional sync between the in-memory `SceneService` and an interactive browser canvas.
- Protected by token authentication (`EXCALIDRAW_LIVE_TOKEN`), CSWSH origin validation, and remote interface binding restrictions (`EXCALIDRAW_ALLOW_REMOTE`). See [docs/security.md](security.md).
