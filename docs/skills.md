# Agent Skills Distribution

`excalimcp` ships with **five Agent Skills**, supporting reference documents, and a deterministic validator script designed to teach AI agents how to produce clean, human-crafted diagrams that are easy to open and edit in [excalidraw.com](https://excalidraw.com).

To ensure every user can access these skills regardless of environment, `excalimcp` provides **three unified distribution mechanisms**:

1. **PyPI Package Distribution**: All skills and references are bundled inside the published Python package. No git checkout or cloning is required.
2. **MCP Resources & Prompts**: Connected AI clients can discover and read skill instructions directly over the MCP protocol without accessing the local filesystem.
3. **CLI Skill Installer (`excalimcp install-skills`)**: Users can install the skills and reference directories into their coding agent's local directory with a single command.

---

### A. PyPI Package Distribution

All five skills, their nested reference guides, the deterministic scene validator, and skill evals are packaged directly inside the `excalimcp` wheel and source distributions under `excalidraw_mcp/skills/`.

When you install `excalimcp` via `uvx` or `pip`, all skill assets are bundled automatically:

```bash
# Ephemeral execution via uvx (fetches package and bundled skills)
uvx excalimcp

# Or standard pip installation
pip install excalimcp
```

At runtime, `excalimcp` resolves skill instructions using Python's `importlib.resources` API, guaranteeing access across wheels, source checkouts, and isolated virtual environments without relying on internet access or GitHub availability.

The packaged skills hierarchy:
```
excalidraw_mcp/skills/
├── architecture-diagrams/
│   ├── SKILL.md
│   └── references/
│       └── architecture-patterns.md
├── diagram-planning/
│   ├── SKILL.md
│   └── references/
│       └── entry-tool-decision-tree.md
├── flowcharts-and-processes/
│   ├── SKILL.md
│   └── references/
│       └── flowchart-patterns.md
├── human-style-and-polish/
│   ├── SKILL.md
│   └── references/
│       ├── anti-patterns.md
│       └── palette-catalog.md
├── verify-and-editable-handoff/
│   ├── SKILL.md
│   └── references/
│       └── delivery-checklist.md
├── evals/
│   └── evals.json
└── scripts/
    └── validate_scene.py
```

---

### B. MCP Resources & Prompts

When connected to an MCP host, `excalimcp` exposes the complete skills library through standard MCP Resources and reusable Prompts.

#### 1. Skill Discovery Index
- **`exca-mcp://skills/index`** (`application/json`): A catalog listing all available skills, summaries, supporting references, cross-skill relationships, and recommended workflow pipelines.

#### 2. Individual Skill Resource Template (`text/markdown`)
Agents can fetch any skill's complete `SKILL.md` on demand via the URI template **`exca-mcp://skills/{name}`** (`{name}` values listed in `exca-mcp://skills/index`):
- `exca-mcp://skills/architecture-diagrams`: Multi-tier cloud, distributed backend, and infrastructure architecture design.
- `exca-mcp://skills/diagram-planning`: Upfront planning, density capping ($\le 15$ nodes), layout tiering, and entry tool selection.
- `exca-mcp://skills/flowcharts-and-processes`: Flowcharts, decision trees, CI/CD pipelines, and state machines.
- `exca-mcp://skills/human-style-and-polish`: Organic hand-drawn aesthetics, 60-30-10 semantic palettes, typography hierarchy, and geometric clearances.
- `exca-mcp://skills/verify-and-editable-handoff`: 5-step quality gate, geometry diagnostics, visual PNG preview inspection, and `.excalidraw` / `.png` / Obsidian export.

#### 3. Reference Resource Template (`text/markdown`)
Detailed catalogs and geometric specifications are available on demand via **`exca-mcp://skills/{name}/references/{ref}`**:
- `exca-mcp://skills/architecture-diagrams/references/architecture-patterns`: Coordinate systems, tier grids, side columns, and component dimensions.
- `exca-mcp://skills/diagram-planning/references/entry-tool-decision-tree`: Decision tree and tradeoff matrix for selecting the right MCP entry tool.
- `exca-mcp://skills/flowcharts-and-processes/references/flowchart-patterns`: Terminal shapes, diamond dimensions, decision outlets, and perimeter loops.
- `exca-mcp://skills/human-style-and-polish/references/anti-patterns`: Common visual defects (rainbow colors, cramped frames, diagonal crossings) and immediate fixes.
- `exca-mcp://skills/human-style-and-polish/references/palette-catalog`: Restrained semantic color palettes (Cloud Architecture, Editorial Product, Security Enclave).
- `exca-mcp://skills/verify-and-editable-handoff/references/delivery-checklist`: 10-point pre-delivery verification checklist.

#### 4. Task-Oriented MCP Prompts
The server registers 5 reusable prompts that guide agents through end-to-end diagramming tasks:
- **`create_architecture_diagram`**: Guides the agent through a strict 10-step process (inspect codebase, plan tiers, construct via primitives, diagnose geometry, auto-repair, preview PNG, and export `.excalidraw` and `.png`).
- **`create_flowchart`**: Guides construction of flowcharts with single starts, clear terminals, labeled decision diamonds, and perimeter loops.
- **`plan_diagram`**: Prompts the agent to formulate a written architectural plan before making drawing tool calls.
- **`edit_existing_diagram`**: Guides non-destructive updates to active or saved diagrams while preserving existing layout and hierarchy.
- **`verify_and_export_diagram`**: Guides the final 5-step quality gate: diagnose layout, auto-repair, visual PNG preview, human editability check, and dual export.

> **:** > MCP Prompts and Resources provide standardized, discoverable instructions. However, automatic background skill activation depends on your specific MCP client's capabilities. If your client does not auto-load resources into agent context, use the CLI Installer below.

---

### C. `npx skills` & CLI Skills Installer (`excalimcp install-skills`)

Users who prefer local skill files can install all five skills directly with `npx skills` or using the built-in CLI installer:

```bash
# Install via Vercel/agentskills CLI directly from GitHub
npx skills add Dharshan2208/excalidraw-mcp
```

#### CLI Installer Basic Usage

Install Claude Code CLI skill with automatic discovery:
```bash
# Installs directly to ~/.claude/skills/excalidraw/ (or $CLAUDE_CONFIG_DIR/skills/excalidraw/)
uvx excalimcp install-skills --claude

# Preview planned changes without filesystem writes
uvx excalimcp install-skills --claude --dry-run
```

Install into Cursor, Windsurf, Codex, OpenCode, or Antigravity:
```bash
# Cursor IDE (installs to .cursor/skills/)
uvx excalimcp install-skills --cursor

# Windsurf IDE (installs to .windsurf/skills/)
uvx excalimcp install-skills --windsurf

# Codex CLI (installs to ~/.codex/skills/)
uvx excalimcp install-skills --codex

# OpenCode (installs to ~/.config/opencode/skills/)
uvx excalimcp install-skills --opencode

# Cross-client agents convention (~/.agents/skills/)
uvx excalimcp install-skills --agents

# Antigravity CLI (installs to ~/.gemini/antigravity/skills/)
uvx excalimcp install-skills --agy
```

Install all skills into a global agent skills directory:
```bash
# Using uvx without installing excalimcp globally
uvx excalimcp install-skills --target ~/.skills/

# Or using an existing pip installation
excalimcp install-skills --target ~/.skills/
```

Install into a project-local or custom agent directory:
```bash
# Project-local directory
excalimcp install-skills --target .skills/

# Custom AI agent directory (e.g., Cursor, Claude, Antigravity)
excalimcp install-skills --target ~/.agents/skills/
```

#### Safe Overwrite Controls

The installer includes strict safety guards to protect user modifications:
- **Default Protection**: Existing files are skipped automatically. The installer will never silently overwrite customized user files.
- **Idempotent**: Re-running the command skips identical files with zero side effects.
- **Force Replacement**: Use `--force` to explicitly replace existing files with the packaged canonical versions:
  ```bash
  excalimcp install-skills --target ~/.skills/ --force
  ```
- **Dry-Run Preview**: Preview exactly which files would be installed, skipped, or overwritten without modifying the filesystem:
  ```bash
  excalimcp install-skills --target ~/.skills/ --dry-run
  ```
- **List Available Skills**: Inspect all packaged skills and reference files:
  ```bash
  excalimcp install-skills --list
  ```

---

---
