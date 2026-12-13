<div align="center">

# Excalidraw MCP Server
<!-- mcp-name: io.github.Dharshan2208/excalidraw-mcp -->

**A headless, in-memory Model Context Protocol server enabling AI agents to programmatically generate, inspect, repair, and export native Excalidraw diagrams.**

[![License: MIT](https://img.shields.io/github/license/Dharshan2208/excalidraw-mcp?style=for-the-badge)](LICENSE)
[![PyPI Version](https://img.shields.io/pypi/v/exca-mcp?style=for-the-badge)](https://pypi.org/project/exca-mcp/)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![CI Status](https://img.shields.io/github/actions/workflow/status/Dharshan2208/excalidraw-mcp/ci.yml?style=for-the-badge)](https://github.com/Dharshan2208/excalidraw-mcp/actions)
[![GitHub Stars](https://img.shields.io/github/stars/Dharshan2208/excalidraw-mcp?style=for-the-badge)](https://github.com/Dharshan2208/excalidraw-mcp/stargazers)
[![Dharshan2208/excalidraw-mcp MCP server](https://glama.ai/mcp/servers/Dharshan2208/excalidraw-mcp/badges/score.svg)](https://glama.ai/mcp/servers/Dharshan2208/excalidraw-mcp)

</div>

---

**Excalidraw MCP** is a backend-oriented Model Context Protocol (MCP) server that empowers AI coding agents to create, inspect, edit, diagnose, and export native [Excalidraw](https://excalidraw.com) diagrams over standard `stdio`.

Operating directly on scene graphs and element trees in memory with FreeType font metrics and topological collision solvers, it eliminates browser automation overhead to achieve sub-millisecond diagram mutations. All diagrams serialize strictly to Excalidraw Schema v2 JSON, guaranteeing immediate compatibility with excalidraw.com, IDE plugins, and high-resolution export pipelines.

---

## Visual Showcase

![Excalidraw MCP System Architecture](https://raw.githubusercontent.com/Dharshan2208/excalidraw-mcp/main/docs/architecture.png)
*System architecture diagram generated programmatically by Excalidraw MCP itself. Editable source: [docs/architecture.excalidraw](https://raw.githubusercontent.com/Dharshan2208/excalidraw-mcp/main/docs/architecture.excalidraw).*

---

## Key Features

- **Headless In-Memory Operations**: Operates 100% in pure Python on scene graphs in server memory with zero browser runtime or Node.js dependencies.
- **Native Excalidraw Schema v2**: Outputs fully valid, editable `.excalidraw` JSON documents compatible with [excalidraw.com](https://excalidraw.com).
- **Obstacle-Aware Orthogonal Routing**: Calculates Manhattan arrow paths around intervening shapes with 15 px clearance corridors and dynamic cardinal-face docking.
- **Parallel Multi-Edge Lanes**: Displaces parallel connectors between the same shapes into distinct 24 px lanes to prevent overlapping lines.
- **Font-Aware Text Metrics**: Uses FreeType and Pillow to measure exact typographic envelopes, preventing label clipping inside rectangles, rhombuses, and ellipses.
- **Automated Layout Repair (`auto_fix_layout`)**: Detects bounding box collisions, text clipping, and frame escapes, executing 5-phase de-collision and spacing with transactional regression rollback.
- **Atomic Batch Authoring (`batch_mutate`)**: Enables agents to create, move, style, connect, lock, group, and repair up to 500 operations in a single roundtrip with dynamic `client_id` resolution.
- **Compact Schema Context Footprint**: Shared `$defs`, stripped nullable/title schema clutter, and minified JSON responses keep the 14-tool `core` surface at ~5,118 `cl100k_base` tokens (`20,440` compact chars).
- **High-Resolution Headless Export (`export_diagram`)**: Headless Pillow rasterization generating PNG exports up to 8192 px, vector SVG exports (`export_diagram(format="svg")`), Obsidian Excalidraw plugin Markdown files (`scene_storage(action="export", format="obsidian")`), and inline vision previews (`preview`) capped to optimal model envelopes (`max_dimension=1568`).
- **Interactive Live Canvas (`live_server`)**: Real-time Starlette/Uvicorn WebSocket visualizer streaming agent mutations live into an open browser tab.
- **Encrypted Web Sharing (`scene_storage`)**: Publishes scenes directly to excalidraw.com using 128-bit AES-GCM client-side encryption via `scene_storage(action="share_url")`.
- **Bundled Agent Skills**: Packages 5 agent skills covering architecture design, flowcharts, 60-30-10 color palettes, planning, and quality gates (plus `.skills/scripts/validate_scene.py`), installable via `exca-mcp install-skills` (including Claude Code discovery via `--claude` and Codex CLI via `--codex`).

---

## Quick Start

Run Excalidraw MCP instantly with [`uvx`](https://docs.astral.sh/uv/) (zero install required):

```bash
uvx exca-mcp
```

Or install via `pip`:

```bash
pip install exca-mcp
python -m excalidraw_mcp
```

---

## Installation

| Method | Command | Description |
|---|---|---|
| **uvx** *(Recommended)* | `uvx exca-mcp` | Zero-install ephemeral execution. |
| **pip** | `pip install exca-mcp` | Standard Python package installation. |
| **Docker** | `docker run -i --rm exca-mcp` | Containerized execution via stdio. |
| **Source** | `uv sync --locked && uv run exca-mcp` | Local clone for development. |

---

## CLI Utilities

`exca-mcp` includes built-in subcommands for environment diagnostics, configuration generation, and agent skill distribution:

```bash
# Run environment & dependency diagnostics (Python, fonts, storage, skills)
exca-mcp doctor

# Print copy-pasteable client configuration JSON
exca-mcp print-config claude      # Claude Desktop / Claude Code
exca-mcp print-config cursor      # Cursor (.cursor/mcp.json)
exca-mcp print-config zed         # Zed (settings.json)
exca-mcp print-config windsurf    # Windsurf
exca-mcp print-config opencode    # OpenCode
exca-mcp print-config codex       # Codex CLI (TOML snippet)
exca-mcp print-config antigravity # Google Antigravity / Gemini CLI

# Install agent skills into your editor
exca-mcp install-skills --claude    # ~/.claude/skills/excalidraw/
exca-mcp install-skills --cursor    # .cursor/skills/
exca-mcp install-skills --windsurf  # .windsurf/skills/
exca-mcp install-skills --codex     # ~/.codex/skills/
exca-mcp install-skills --opencode  # ~/.config/opencode/skills/
exca-mcp install-skills --agents    # ~/.agents/skills/
exca-mcp install-skills --agy       # ~/.gemini/antigravity/skills/
exca-mcp install-skills --target <path>
```

---

## MCP Client Configuration

Add Excalidraw MCP to your AI development environment:

### Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "excalidraw": {
      "command": "uvx",
      "args": ["exca-mcp"]
    }
  }
}
```

### Cursor

Add to `.cursor/mcp.json` or Global MCP Settings:

```json
{
  "mcpServers": {
    "excalidraw": {
      "command": "uvx",
      "args": ["exca-mcp"]
    }
  }
}
```

### Zed

Add to `~/.config/zed/settings.json`:

```json
{
  "context_servers": {
    "excalidraw": {
      "command": {
        "path": "uvx",
        "args": ["exca-mcp"]
      }
    }
  }
}
```

### Remote Daemon / Streamable HTTP (Docker & Kubernetes)

Excalidraw MCP natively supports the MCP `streamable-http` transport for remote deployments in containers, Kubernetes clusters, or standalone daemons:

```bash
# Local development daemon (binds to 127.0.0.1:8000/mcp)
exca-mcp --transport streamable-http --port 8000

# Container / Kubernetes daemon (binds to 0.0.0.0:8000/mcp)
exca-mcp --transport streamable-http --host 0.0.0.0 --port 8000
```

Minimal Dockerfile for remote deployments:

```dockerfile
FROM python:3.12-slim
RUN pip install --no-cache-dir exca-mcp
EXPOSE 8000
CMD ["exca-mcp", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8000"]
```

> **Security Note**: Loopback Streamable HTTP binds default to Host/Origin protection enabled and isolate scenes per `Mcp-Session-Id`. For any shared or non-loopback deployment (`0.0.0.0`), set `EXCALIDRAW_HTTP_TOKEN` (validated on `Authorization: Bearer` or `X-Auth-Token`, excluding `/health`) and configure `EXCALIDRAW_HTTP_ALLOWED_HOSTS` / `EXCALIDRAW_HTTP_ALLOWED_ORIGINS` behind an authenticated TLS reverse proxy. See [docs/security.md](docs/security.md).

> For configuration in OpenCode, Claude Code CLI, Gemini/Antigravity CLI, or Docker environments, see [docs/operations.md](docs/operations.md#extended-client-configurations).

---

## Toolset Overview (`core` vs `full`)

Excalidraw MCP provides two toolset profiles controlled by the `EXCALIDRAW_TOOLSET` environment variable:

| Profile | Tools | Context Overhead | Primary Capabilities |
|---|---:|---:|---|
| **`core`** *(default)* | **14** | **~5,118 `cl100k_base` tokens** | Primitives (`create_shape`, `create_connector`, `add_text`, `add_frame`), mutations (`update_element`, `delete`, `clear`, `undo`), atomic batches (`batch_mutate`), inspection (`inspect_scene`), layout repair (`auto_fix_layout`), vision previews (`preview`), file persistence & encrypted sharing (`scene_storage`), and PNG/SVG disk export (`export_diagram`). |
| **`full`** | **18** | **~7,232 `cl100k_base` tokens** | Includes all `core` tools plus generators (`generate_diagram`), element locking/grouping (`manage_element_state`), viewport framing (`set_viewport`), and live browser sync (`live_server`). Design guides are available on `excalidraw://guide/{topic}`. |

To enable the complete 18-tool profile:

```bash
export EXCALIDRAW_TOOLSET=full
```

See [docs/tools.md](docs/tools.md) for the complete reference of all 18 tools, safety annotations, parameter schemas, and MCP resources.

---

## Minimal Usage Example

AI agents can construct, connect, repair, and preview diagrams using the default `core` toolset:

```python
# 1. Create container boundary frame
f = add_frame(name="Application Tier", x=100, y=100, w=600, h=220)

# 2. Add styled components inside the frame
s1 = create_shape(type="rectangle", x=140, y=160, w=180, h=90, label="API Gateway", frame_id=f["frame_id"], backgroundColor="#e7f5ff")
s2 = create_shape(type="rectangle", x=460, y=160, w=180, h=90, label="Auth Service", frame_id=f["frame_id"], backgroundColor="#fff3bf")

# 3. Connect components with an elbowed directional arrow
create_connector(source_id=s1["rectangle_id"], target_id=s2["rectangle_id"], label="verify_token()", elbowed=True)

# 4. Diagnose layout defects and render an inline visual preview
auto_fix_layout(dry_run=False, aggressiveness="balanced")
preview(max_dimension=1568, format="png")
```

For comprehensive end-to-end multi-tier cloud and flowchart workflows, see [docs/features.md](docs/features.md#end-to-end-workflow-examples).

---

## Documentation Index

| Guide | Description |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Technical architecture, subsystem request flow, state management, and geometry algorithms. |
| [docs/features.md](docs/features.md) | Detailed capability breakdown and end-to-end workflow examples. |
| [docs/tools.md](docs/tools.md) | Complete MCP tools reference, parameter schemas, code examples, resources, and task prompts. |
| [docs/auto-fix-layout.md](docs/auto-fix-layout.md) | 5-phase layout repair engine, parameters, visual comparisons, and rollback guarantees. |
| [docs/operations.md](docs/operations.md) | Environment variables reference, storage semantics, extended client configurations, and troubleshooting. |
| [docs/security.md](docs/security.md) | Security model, write sandboxing, live server origin protection, and cloud sharing encryption. |
| [docs/skills.md](docs/skills.md) | Packaged agent skills catalog, design guides, and CLI installer (`exca-mcp install-skills`). |
| [docs/graph-generation.md](docs/graph-generation.md) | Structured Sugiyama layered graph generation, ranking, and geometry rules. |
| [docs/migration_v030.md](docs/migration_v030.md) | Migration guide mapping all 48 legacy v0.2.x tools to v0.3.0 equivalents. |
| [CHANGELOG.md](CHANGELOG.md) | Version release history and migration notes. |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Developer guide, test suite execution, and pull request guidelines. |
| [SECURITY.md](SECURITY.md) | Vulnerability disclosure procedures and policy. |

---

## Development & Contribution

```bash
# Clone the repository
git clone https://github.com/Dharshan2208/excalidraw-mcp.git
cd excalidraw-mcp

# Synchronize dependencies with uv (including test & dev tools)
uv sync --locked

# Run the full test suite
uv run --locked pytest tests/

# Run code quality gates (linting & typechecking)
uvx ruff check excalidraw_mcp tests
uv run --with mypy mypy excalidraw_mcp

# Verify byte-compilation
uv run --locked python -B -m compileall -q -f main.py excalidraw_mcp tests

# Validate package build
uv build
uvx twine check dist/*
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines.


---

## License

This project is licensed under the [MIT License](LICENSE).




