# Excalidraw MCP (`exca-mcp`) Audit & Improvement Plan

> **Audit Basis**: Read-only audit of the local checkout (`HEAD` `f54df15`, tag `v0.5.0`) evaluated against [`skill-creator`](file:///home/chifuyu/.gemini/antigravity-cli/skills/skill-creator/SKILL.md) (plus `references/schemas.md`, `agents/{grader,comparator,analyzer}.md`) and [`mcp-builder`](file:///home/chifuyu/.gemini/antigravity-cli/skills/mcp-builder/SKILL.md) (plus `reference/{mcp_best_practices,python_mcp_server,evaluation}.md`). Both skills were available locally; fallback to external spec docs was not required. Zero source, test, config, or skill files were modified; only `./docs/improvement-plan.md` was written. Any item not directly observable offline is marked **UNVERIFIED** with how to verify it.

---

## 1. Executive Summary — Top 5 Problems (Ranked by Impact)

1. **Default `core` mode breaks the workflows prescribed by every skill and prompt, while 5 of 6 skills reference deleted or nonexistent tools/parameters.**
   `scene_storage`, `export_png`, `export_svg`, `generate_diagram`, and `read_diagram_guide` are disabled unless `EXCALIDRAW_TOOLSET=full`, yet every prompt (`skills.py:467-504,571,605-606`), every handoff/workflow skill, `excalidraw://capabilities` (`server.py:938`), and `entry-tool-decision-tree.md:13,35` tell agents to use `scene_storage`, `export_png`, and `generate_diagram(format="mermaid")` in `core`. Worse, the skills teach broken calls: `flowcharts-and-processes` and `anti-patterns.md` invoke deleted `connect`, `human-style-and-polish` uses wrong parameter `fontFamily` instead of `font_family`, `verify-and-editable-handoff` passes invalid `repair_scope="routing"`, `aggressiveness="conservative"`, and unreachable `customData.allow_overlap` (no tool accepts `customData`), `create_architecture_diagram` prompt passes nonexistent `width`/`height` to `create_shape` (which uses `w`/`h`), and 3 skills embed hardcoded `/home/chifuyu/...` links.
2. **Tool schema bloat and mutation duplication waste ~40–60% of `core` session tokens while giving LLMs zero parameter descriptions.**
   Measured from live FastMCP `tools/list` output, `core` (12 tools) consumes **18,099 compact JSON chars (~4,525 est. tokens)** and `full` (21 tools) consumes **29,421 compact JSON chars (~7,355 est. tokens)** — significantly higher than the `~3,133` / `~5,628` tokens (`50.4%` savings) claimed in `README.md:41,186-187`. `batch_mutate` (`4,550` chars / 25.1% of `core`) duplicates all single-element mutation tools (`10,863` chars combined) yet omits persistence/export; `anyOf: [T, {"type":"null"}]` repeats **118 times** in `core` (**175** in `full`); and the 95-char `Color` regex repeats **9 times** (**15** in `full`). Across all 21 tools, **0 of 162 parameters** have a JSON Schema `description`, and every tool has only a 1-line docstring with no return shape or when/when-not guidance.
3. **`install-skills --claude` throws away 5 of 6 `SKILL.md` guides and triggers collide across 6 overlapping skills.**
   `_build_claude_skill_content` (`installer.py:189-226`) installs only `excalidraw-workflow`'s generic 218-line body (which names **zero** actual MCP tools and relies on `"Never"`/`"Mandatory Workflow"`/`"Final Rule"` imperatives) plus 1-sentence descriptions and links for the other 5 skills — discarding the coordinate templates, diamond geometry, and tool calls in `diagram-planning`, `architecture-diagrams`, `flowcharts-and-processes`, `human-style-and-polish`, and `verify-and-editable-handoff`. Meanwhile, the 6 skills overlap heavily, encode 3 conflicting color palettes and 3 conflicting node limits (`12-16` vs `15` vs `7±2`), and have zero evals (`evals/evals.json`).
4. **Streamable HTTP and `live_server` expose unauthenticated shared global state and bypass Host/Origin protections.**
   `server.py:977` constructs one global `"default"` `SceneState` singleton: under `--transport streamable-http`, all clients mutate the same canvas with zero session isolation, zero auth, and `fastmcp.settings.http_host_origin_protection=False`. In `live_server.py`, `EXCALIDRAW_ALLOW_REMOTE=false` allows `0.0.0.0` binding because line `458` checks bare string truthiness (`not os.environ.get("EXCALIDRAW_ALLOW_REMOTE")`); `Origin: null` or scheme-less origins bypass both `POST /api/scene` (`512-519`) and `WS /ws` (`565-572`); `GET /api/scene` and `GET /api/screenshot` perform zero Origin checks; tokens travel in query strings (`?token=`); and `docs/security.md:47,57,62` makes three false claims contradicted by `live_server.py`.
5. **Silent execution bugs in `batch_mutate`, `inspect_scene`, `excalidraw://guide/{topic}`, exports, and `release.yml` undermine reliability.**
   Verified directly in code execution: `batch_mutate(action="update_element")` silently ignores `x`, `y`, `width`, `height`, and `routing_mode` (`service.py:2527-2735`); `batch_mutate(action="connect")` skips `"auto"` obstacle-aware routing (`service.py:2293`); `inspect_scene(mode="find")` drops `offset` and lacks pagination metadata; `excalidraw://guide/{topic}` strips structured `standards`, `palette`, `font_scale`, `criteria`, `styles`, and `anti_patterns` on 6 of 7 topics (`server.py:579-594`); `export_png`/`export_svg`/`export_obsidian` ignore `max_export_bytes()` and miss dangling symlinks via `.exists()`; `obsidian.py:44` still emits `%%` on `"%%%%"`; `exca-mcp print-config claude` (`README.md:86`) exits `1`; and `.github/workflows/release.yml` publishes to PyPI running `unittest discover` on Python 3.12 only without `ruff`, `mypy`, `pytest`, or tag verification.

---

## 2. Rubric Applied (Step 0)

Rules quoted directly from the workspace skill rubrics and used to grade all skills and MCP components below:

- **`skill-creator/SKILL.md:67,398` (Frontmatter & Triggering)**: *"Include both what the skill does AND specific contexts for when to use it. All 'when to use' info goes here, not in the body... make the skill descriptions a little bit 'pushy'."* Eval trigger prompts must be *"substantive enough that Claude would actually benefit from consulting a skill."*
- **`skill-creator/SKILL.md:88-98` (Progressive Disclosure)**: *"1. Metadata (name + description) - Always in context (~100 words); 2. SKILL.md body - In context whenever skill triggers (<500 lines ideal); 3. Bundled resources - As needed... Reference files clearly from SKILL.md with guidance on when to read them."*
- **`skill-creator/SKILL.md:117,139,302-304` (Instruction Style)**: Prefer imperative form; *"explain to the model why things are important in lieu of heavy-handed musty MUSTs... If you find yourself writing ALWAYS or NEVER in all caps, or using super rigid structures, that's a yellow flag."* Bundle deterministic/repeated scripts in `scripts/`.
- **`skill-creator/SKILL.md:143-405`, `references/schemas.md`, `agents/{grader,comparator,analyzer}.md` (Evals & Description Optimization)**: Create realistic prompts in `evals/evals.json`, spawn parallel with-skill vs baseline runs, capture `timing.json`, grade programmatic + qualitative assertions into `grading.json` (`text`, `passed`, `evidence`), aggregate with `scripts.aggregate_benchmark`, review via `eval-viewer/generate_review.py`, and run `scripts.run_loop` on 20 realistic queries (60% train / 40% test) to select `best_description` by held-out test score.
- **`mcp-builder/SKILL.md:25-35`, `reference/mcp_best_practices.md:9-61`, `reference/python_mcp_server.md:59-120` (Naming, Design & Annotations)**: Snake_case `{service}_{action}_{resource}` naming to prevent cross-server collisions; balance workflow tools with comprehensive API coverage; concise descriptions covering what it does, returns, and when to use vs sibling tools; set `title` plus accurate `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint` (noting `destructiveHint` defaults to `true` when omitted per `mcp_best_practices.md:197`).
- **`mcp-builder/SKILL.md:108-128`, `reference/mcp_best_practices.md:65-104,205-228`, `reference/python_mcp_server.md:150-226` (Schemas, Outputs, Pagination & Errors)**: Pydantic `Field()` descriptions, constraints, and examples; define `outputSchema`/`structuredContent` where appropriate (or clearly document compact JSON contract); `limit`/`offset` pagination returning `has_more`, `next_offset`, `total`; `async def` for network/I/O; actionable tool errors (`ToolError` / `isError: true`) telling the LLM how to fix the call.
- **`reference/mcp_best_practices.md:108-187` (Transports & Security)**: `stdio` for single local user; Streamable HTTP for remote/multi-client with Origin/DNS-rebinding protection bound to `127.0.0.1` locally and OAuth/token auth when exposed; sanitize paths, bound sizes, never leak internal details.
- **`mcp-builder/SKILL.md:162-204`, `reference/evaluation.md:11-174` (MCP Evaluation)**: 10 independent, read-only, non-destructive, idempotent, multi-hop questions requiring multiple tool calls and yielding single, stable, string-comparable answers in XML `<evaluation><qa_pair>` format.

---

## 3. Verified Facts & Discovery Inventory (Step 1)

### System-Level Inventory

| Area | Verified Reality (`HEAD` `f54df15`, `v0.5.0`) | Stale Docs / Claim Discrepancies |
|---|---|---|
| **Tools Count** | `uv run fastmcp list mcp.json`: **12** tools (`core`).<br>`uv run fastmcp list main.py`: **12** tools (`core`; note `EXCALIDRAW_TOOLSET=full uv run fastmcp list main.py` also outputs **12** because FastMCP's stdio client strips unallowlisted env vars).<br>Direct Python `create_server("core")` / `create_server("full")`: **12** / **21** tools (`server.py:166-921`). | `docs/ARCHITECTURE.md:24` claims `full: 20`; `docs/architecture.excalidraw` claims `27 Core / 48 Full`. (Prompt mentioned GitHub README "46 tools, 353 tests"; local `README.md` already updated to `12`/`21` and `551`, remote GitHub README state **UNVERIFIED**). |
| **Tool Schema Size & Token Estimate** | **Method**: `t.to_mcp_tool().model_dump(mode="json", by_alias=True, exclude_none=True)` serialized with `json.dumps(..., separators=(",", ":"))`, estimated via `len(s) / 4` (`tiktoken` and `anthropic` are not installed in `.venv` — exact BPE count **UNVERIFIED**).<br>`core` (12 tools, 104 params): **18,099** compact chars (~**4,525** est. tokens) / **46,487** pretty chars (~**11,622** est. tokens).<br>`full` (21 tools, 162 params): **29,421** compact chars (~**7,355** est. tokens) / **76,135** pretty chars (~**19,034** est. tokens).<br>Actual `core` vs `full` schema savings: **38.5%**. | `README.md:186-187` & `docs/operations.md:24` claim `~3,133` / `~5,628` tokens (`50.4%` reduction at `README.md:41`); `docs/ARCHITECTURE.md:66-67` & `docs/migration_v030.md:10-11` claim `~5,048` / `~7,937`; `server.py:935` comment claims `27` / `43` tools (`~7,940` / `~14,376` tokens). |
| **Resources, Templates, Prompts & Instructions** | **17 static resources** (`5,801` compact chars, ~`1,450` est. tokens): 4 `excalidraw://*` + 13 `exca-mcp://skills/*`.<br>**2 URI templates** (`473` compact chars, ~`118` est. tokens): `excalidraw://scenes/{name}.excalidraw`, `excalidraw://guide/{topic}`.<br>**5 prompts** (`2,620` compact chars, ~`655` est. tokens).<br>**Server `instructions`**: `268` chars, `35` words (~`67` est. tokens). | `docs/tools.md:60-70` omits all 6 `exca-mcp://skills/*/references/*` resources and omits `readability` from `excalidraw://guide/{topic}` (`docs/tools.md:65`). `resources.py` implements `theme`, `library`, `element` (unregistered in `server.py`) while omitting `fonts` and `guide` (erroring via `inspect_scene(mode="resource")`). |
| **Test Suite & Quality Gates** | `uv run --locked pytest tests/ -q`: **586 passed, 1 skipped, 87 subtests passed** in `32.09s` (skip: `tests/test_storage.py:65`, Windows-only `APPDATA` test).<br>`uv run --locked python -B -m compileall -q -f main.py excalidraw_mcp tests`: exit `0`.<br>`uvx ruff check excalidraw_mcp tests`: exit `0`.<br>`uv run --with mypy mypy excalidraw_mcp`: exit `0` (`0` errors in 33 files; 5 `annotation-unchecked` notes).<br>`uvx twine check --strict dist/*`: 6/6 `PASSED`. | `README.md:252` claims `551` tests (`587` collected). `.github/workflows/release.yml:36` runs `unittest discover` on Python 3.12 only, bypassing `ruff`, `mypy`, `pytest`, and `uv lock --check`. `tests/test_skills_distribution.py:53` mutates `dist/` by running `uv build` during test execution. |
| **Skills Folder & Install Targets** | Tracked in git under `.skills/` (**6** skills, **12** files: 6 `SKILL.md` + 6 `references/*.md`; **0** `scripts/`, **0** `assets/`).<br>Bundled inside `dist/exca_mcp-0.5.0-py3-none-any.whl` at `excalidraw_mcp/skills/` (all 12 files SHA-256 identical to `.skills/` via `pyproject.toml:56-57`).<br>Bundled inside `dist/exca_mcp-0.5.0.tar.gz` (`126` entries total; includes `.skills/`, `docs/`, `tests/`, `.github/`, `uv.lock`, `Dockerfile`, `MANIFEST.in`; excludes `research/`, `dist/`, `.venv/`).<br>Local install dirs: `~/.claude/skills/` **absent**, `~/.agents/` **absent**, `~/.codex/skills/` & `~/.cursor/skills/` contain **no** Excalidraw skills. | `MANIFEST.in` is ignored by Hatchling. `_build_claude_skill_content` (`installer.py:189-226`) emits a single `SKILL.md` (`258` lines, `1,143` words, `8,454` chars) containing only `excalidraw-workflow`'s body plus 1-line summaries + links for the other 5 skills. |
| **Transports, CLI & Env Vars** | **Transports**: `stdio` (default), `streamable-http` (`--host`, `--port`, `--path`, plus `/health`).<br>**Entry points**: `exca-mcp`, `excalidraw-mcp` (`pyproject.toml:50-51`), `python -m excalidraw_mcp`, `main.py`; subcommands `install-skills`, `print-config`, `doctor`.<br>**App Env Vars (21)**: `EXCALIDRAW_TOOLSET`, `EXCALIDRAW_TRANSPORT`, `EXCALIDRAW_HOST`, `EXCALIDRAW_PORT`, `EXCALIDRAW_HTTP_PATH`, `EXCALIDRAW_SCENE_DIR`, `EXCALIDRAW_EXPORT_DIR`, `EXCALIDRAW_HISTORY_LIMIT`, `EXCALIDRAW_MAX_HISTORY_BYTES`, `EXCALIDRAW_MAX_SCENE_BYTES`, `EXCALIDRAW_MAX_EXPORT_BYTES`, `EXCALIDRAW_MAX_ELEMENTS`, `EXCALIDRAW_SESSION_ID`, `EXCALIDRAW_WORKSPACE`, `EXCALIDRAW_LIVE_TOKEN`, `EXCALIDRAW_ALLOW_REMOTE`, `EXCALIDRAW_FONT_DIR`, `EXCALIDRAW_DEFAULT_FONT`, `EXCALIDRAW_MONO_FONT`, `EXCALIDRAW_SKILLS_DIR`, `CLAUDE_CONFIG_DIR` (plus OS vars `XDG_DATA_HOME`, `APPDATA`, `WINDIR`). | `README.md:86` prints `exca-mcp print-config claude`, which **fails** (exit `1`: `Unknown client 'claude'`). `codex` is absent from `print-config` & `install-skills`. `mcp.json` uses `uvx --from git+https://github.com/Dharshan2208/excalidraw-mcp.git exca-mcp`. `docs/operations.md:36` lists phantom `EXCALIDRAW_LIVE_PORT` (never read in code) and omits `EXCALIDRAW_SESSION_ID` / `EXCALIDRAW_WORKSPACE`. |
| **Guide & Skills Exposure** | Exposed via: (1) Wheel + `install-skills`; (2) `13` MCP resources (`exca-mcp://skills/*`); (3) `inspect_scene(mode="resource", resource_uri=...)`; (4) `5` MCP prompts (`skills.py:413-609`); (5) `read_diagram_guide` (`full`-only tool) & `excalidraw://guide/{topic}` template. | `server.py:179-183` `instructions` never mentions skills, prompts, or `excalidraw://guide/{topic}`. `inspect_scene(mode="resource")` raises `SceneError` on `excalidraw://fonts` and `excalidraw://guide/{topic}`. |

### Per-Tool Schema & Annotation Inventory (`v0.5.0`)

| Tool | Profile | Params (Req) | Param Descs | Compact Chars | Est. Tokens (`c/4`) | Pretty Chars | Annotations (`server.py` / emitted) |
|---|---|---:|---:|---:|---:|---:|---|
| `create_shape` | `core` | 17 (4) | 0 | 2,027 | 507 | 4,279 | `destructive=False, idempotent=False, openWorld=False` |
| `create_connector` | `core` | 22 (0) | 0 | 2,935 | 734 | 6,669 | `destructive=False, idempotent=False, openWorld=False` |
| `add_frame` | `core` | 13 (5) | 0 | 1,609 | 402 | 3,234 | `destructive=False, idempotent=False, openWorld=False` |
| `clear` | `core` | 0 (0) | 0 | 276 | 69 | 361 | `destructive=True, idempotent=True, openWorld=False` |
| `delete` | `core` | 1 (1) | 0 | 363 | 91 | 516 | `destructive=True, idempotent=False, openWorld=False` |
| `inspect_scene` | `core` | 12 (0) | 0 | 1,285 | 321 | 2,613 | `readOnly=True, openWorld=False` *(destructive omitted)* |
| `add_text` | `core` | 8 (3) | 0 | 1,027 | 257 | 1,919 | `destructive=False, idempotent=False, openWorld=False` |
| `update_element` | `core` | 19 (1) | 0 | 2,363 | 591 | 5,252 | `destructive=False, idempotent=True, openWorld=False` |
| `batch_mutate` | `core` | 1 (1) `[49 fields]` | 0 | 4,550 | 1,138 | 14,890 | `destructive=False, idempotent=False, openWorld=False` |
| `auto_fix_layout` | `core` | 6 (0) | 0 | 797 | 199 | 1,349 | `destructive=False, idempotent=False, openWorld=False` |
| `undo` | `core` | 0 (0) | 0 | 263 | 66 | 342 | `destructive=True, openWorld=False` *(idempotent omitted)* |
| `preview` | `core` | 5 (0) | 0 | 591 | 148 | 951 | `readOnly=True, openWorld=False` |
| `scene_storage` | `full` | 9 (0) | 0 | 977 | 244 | 1,840 | `destructive=True, openWorld=True` *(idempotent omitted)* |
| `export_png` | `full` | 6 (1) | 0 | 643 | 161 | 1,076 | `destructive=False, openWorld=False` *(idempotent omitted)* |
| `export_svg` | `full` | 5 (1) | 0 | 586 | 146 | 964 | `destructive=False, openWorld=False` *(idempotent omitted)* |
| `generate_diagram` | `full` | 22 (0) | 0 | 6,169 | 1,542 | 18,266 | `destructive=True, openWorld=False` |
| `manage_element_state` | `full` | 5 (0) | 0 | 735 | 184 | 1,345 | `idempotent=False, openWorld=False` *(destructive omitted -> defaults True!)* |
| `set_viewport` | `full` | 6 (0) | 0 | 994 | 248 | 1,892 | `destructive=False, idempotent=True, openWorld=False` |
| `export_to_excalidraw_url` | `full` | 1 (0) | 0 | 394 | 98 | 608 | `destructive=False, openWorld=True` *(idempotent omitted)* |
| `read_diagram_guide` | `full` | 1 (0) | 0 | 352 | 88 | 552 | `readOnly=True, openWorld=False` |
| `live_server` | `full` | 3 (0) | 0 | 463 | 116 | 713 | `idempotent=True, openWorld=True` *(destructive omitted -> defaults True!)* |

### Per-Skill Inventory (`.skills/`, tracked in git)

| Skill (`name`) | `SKILL.md` Metrics | `references/` (`scripts/`=0, `assets/`=0) | Frontmatter `description` | Tools Referenced (Valid `core` / `full`-only / Legacy or Broken) |
|---|---|---|---|---|
| `diagram-planning` | 105L, 909W, 6,755C (~1,689t) | `entry-tool-decision-tree.md` (48L, 301W, 3,347C) | 347C, 47W | **Core**: `add_frame`, `create_shape`, `create_connector`, `batch_mutate`, `auto_fix_layout`.<br>**Full-only**: `generate_diagram` (falsely tagged `CORE` in `entry-tool-decision-tree.md:13,35`). |
| `architecture-diagrams` | 195L, 1,025W, 8,135C (~2,034t) | `architecture-patterns.md` (51L, 408W, 3,388C) | 373C, 43W | **Core**: `clear`, `add_text`, `add_frame`, `create_shape`, `create_connector`, `batch_mutate`.<br>**Full-only**: `generate_diagram`. Uses `await client.call_tool(...)` Python client snippets. |
| `flowcharts-and-processes` | 105L, 822W, 6,403C (~1,601t) | `flowchart-patterns.md` (263L, 888W, 7,716C) | 295C, 38W | **Core**: `create_shape`, `create_connector`, `batch_mutate`, `auto_fix_layout`, `preview`.<br>**Full-only**: `generate_diagram`.<br>**Legacy/Broken**: `connect` (`SKILL.md:84,94,96`), `call_mcp_tool(...)` syntax, hardcoded `/home/chifuyu/...` links. |
| `human-style-and-polish` | 116L, 879W, 6,973C (~1,743t) | `anti-patterns.md` (59L, 468W, 3,248C)<br>`palette-catalog.md` (72L, 551W, 3,353C) | 304C, 36W | **Core**: `create_shape`, `batch_mutate`, `auto_fix_layout`, `preview`.<br>**Legacy/Broken**: `fontFamily` (`SKILL.md:35`, `palette-catalog.md:65,71` vs `font_family`), `connect` (`anti-patterns.md:39,59`), `add_frame` font sizing (`SKILL.md:83-86`), hardcoded `/home/chifuyu/...` links. |
| `verify-and-editable-handoff` | 165L, 740W, 6,390C (~1,598t) | `delivery-checklist.md` (38L, 380W, 2,712C) | 285C, 36W | **Core**: `auto_fix_layout`, `undo`, `preview`, `create_connector`, `create_shape`, `add_frame`, `inspect_scene`.<br>**Full-only**: `export_png`, `scene_storage`.<br>**Broken**: `repair_scope="routing"`, `aggressiveness="conservative"`, `customData.allow_overlap`, hardcoded `/home/chifuyu/...` links. |
| `excalidraw-workflow` | 218L, 858W, 5,851C (~1,463t) | None | 240C, 35W | **0 actual MCP tool names**. Generic prose (`"save"`, `"PNG export"`); overlaps every sibling skill. |

---

## 4. Skills Folder Audit (Step 2 — Against `skill-creator`)

### Skill Scorecard (1 = Broken / Unusable, 5 = Exemplary `skill-creator` Compliance)

| Skill | Frontmatter | Prog. Disclosure | Instruction Quality | Tool Coupling | Overall | Core Evidence |
|---|---:|---:|---:|---:|---:|---|
| `diagram-planning` | 4 | 4 | 3 | 2 | **3.2** | Clear `when` trigger and worked plan template (<110L); drops to 2 on tool coupling because `entry-tool-decision-tree.md:13,35` marks `generate_diagram(format="mermaid")` as `CORE`, and density cap `12-16` (`max 20`) conflicts with `plan_diagram` prompt (`15`) and `design_guide.py:109` (`7±2`). |
| `architecture-diagrams` | 4 | 4 | 3 | 3 | **3.5** | Good tier grid and worked code; uses `await client.call_tool(...)` Python client wrappers, prescribes a Violet/Green/Orange/Red palette (`#5f3dc4`, `#2f9e44`, `#d9480f`, `#c92a2a`) contradicting `human-style-and-polish`, and omits a `batch_mutate` example despite recommending it. |
| `flowcharts-and-processes` | 4 | 3 | 3 | 1 | **2.8** | Strong domain rules (single start, `?` diamonds, perimeter retry lane); **broken tool coupling**: calls deleted `connect` (`84,94,96`), Antigravity-only `call_mcp_tool` syntax, hardcoded `/home/chifuyu/...` file links (`45,103-105`), and unflagged `full`-only `generate_diagram`. |
| `human-style-and-polish` | 3 | 4 | 3 | 1 | **2.8** | Explains the 60-30-10 WHY and real geometry thresholds (`15px`, `24px`, `30px`, `19.5px`); **broken**: teaches wrong param `fontFamily` (`35`), deleted `connect` (`anti-patterns.md:39,59`), nonexistent frame header font sizing (`add_frame` takes no `font_size`), and hardcoded `/home/chifuyu/...` links. |
| `verify-and-editable-handoff` | 4 | 4 | 3 | 1 | **3.0** | Encodes editability goals well (bound connectors/labels, unlocked, frames); **broken**: prescribes invalid `repair_scope="routing"` (`58`), invalid `aggressiveness="conservative"` (`59`), impossible `customData.allow_overlap` (`40-47`), mandatory `full`-only `export_png`/`scene_storage`, and hardcoded `/home/chifuyu/...` links. |
| `excalidraw-workflow` | 2 | 2 | 1 | 1 | **1.5** | Redundant monolith overlapping all 5 siblings; 218 lines of rigid `"Never"`/`"Always"`/`"Mandatory Workflow"`/`"Final Rule"` without explaining WHY or naming a single MCP tool — yet `installer.py:193` uses ONLY this body for `--claude`! |

### Detailed Skills Findings

- **SK-01 [Critical] — `install-skills --claude` discards 5 of 6 `SKILL.md` bodies and serves a tool-blind monolith**
  - **Evidence**: `excalidraw_mcp/installer.py:189-226` (`_build_claude_skill_content`) strips frontmatter from `excalidraw-workflow` (which names 0 MCP tools), keeps only that body, and appends 1-sentence descriptions + `references/*.md` links for the other 5 skills. All concrete workflows, coordinate tables, and tool sequences in `diagram-planning`, `architecture-diagrams`, `flowcharts-and-processes`, `human-style-and-polish`, and `verify-and-editable-handoff` are omitted from `~/.claude/skills/excalidraw/SKILL.md`!
  - **Why it matters**: Claude Code CLI users running `exca-mcp install-skills --claude` get a generic essay (`"Discover MCP tools"`, `"Use the actual MCP saved-scene"`) with zero tool names or concrete geometry guidance.
  - **Fix**: Delete/replace `excalidraw-workflow` with a concise `excalidraw` router skill (workflow routing + core tool quick reference + pointers to `references/`), or make `--claude` assemble a complete `<500`-line `SKILL.md` router pointing to modular sub-guides in `references/`, and install individual skills cleanly where multi-skill directories are supported.

- **SK-02 [Critical] — Broken tool names, nonexistent parameters, and `core`-vs-`full` lies across `.skills/` and `skills.py`**
  - **Evidence**:
    1. `diagram-planning/references/entry-tool-decision-tree.md:13-14,35` marks `generate_diagram(format="mermaid")` as `CORE: 12 tools`; `server.py:647,757` registers `generate_diagram` ONLY when `is_full` (`EXCALIDRAW_TOOLSET=full`). (`server.py:938` `excalidraw://capabilities` makes the same false claim for `mermaid` and `architecture_dsl`!)
    2. `flowcharts-and-processes/SKILL.md:84,94,96` and `human-style-and-polish/references/anti-patterns.md:39,59` reference deleted v0.2 tool `connect` (replaced by `create_connector` in `server.py:239`).
    3. `human-style-and-polish/SKILL.md:35` and `palette-catalog.md:65,71` prescribe `fontFamily` (`server.py:210,260,417,440` accept `font_family`).
    4. `verify-and-editable-handoff/SKILL.md:58-59` prescribes `repair_scope="routing"` and `aggressiveness="conservative"`, both rejected by `auto_fix.py:17-18` (`VALID_SCOPES = ("all", "overlaps", "connectors", "containment", "text", "spacing")`; `VALID_AGGRESSIVENESS = ("gentle", "balanced", "aggressive")`).
    5. `verify-and-editable-handoff/SKILL.md:40-47` and `delivery-checklist.md:10` tell agents to set `customData: {"allow_overlap": true}` — verified via `BatchOperation.model_fields` and `server.py` that **no MCP tool accepts `customData`**.
    6. `skills.py:453` (`create_architecture_diagram` prompt) shows `create_shape(..., width=w, height=h)` — `server.py:198-199` requires `w` and `h` (`width`/`height` raises Pydantic validation error!).
    7. `human-style-and-polish/SKILL.md:83-86` specifies `20px bold` frame headers at `(x_frame + 20, y_frame + 20)` — `add_frame` (`server.py:301-315`) has no `font_size` or header-offset parameter (`renderer.py:453` hardcodes `12px` at `fx+6, fy+4`).
    8. `verify-and-editable-handoff/SKILL.md:116-143`, `delivery-checklist.md:18`, and `excalidraw-workflow/SKILL.md:105-167,209-211` require `export_png` + `scene_storage`, which fail in default `core` mode (`Tool not found`).
  - **Why it matters**: Agents following packaged skills hit immediate `ToolError` / validation failures or stall searching for unavailable tools.
  - **Fix**: Either promote lightweight `save`/`export` into `core` (recommended in Phase 2) OR gate `scene_storage`/`export_png`/`generate_diagram` behind explicit `EXCALIDRAW_TOOLSET=full` checks in skills + fix every parameter/tool name and remove `customData.allow_overlap` until an MCP field exists.

- **SK-03 [High] — Hardcoded `/home/chifuyu/...` links and client-specific tool syntax (`call_mcp_tool` / `client.call_tool`)**
  - **Evidence**: Hardcoded `file:///home/chifuyu/Coding/Self/Projects/excalidraw-mcp/.skills/...` links appear in `.skills/flowcharts-and-processes/SKILL.md:45,103-105`, `.skills/human-style-and-polish/SKILL.md:57,109,115-116`, and `.skills/verify-and-editable-handoff/SKILL.md:149,162-164`. `flowcharts-and-processes` and `verify-and-editable-handoff` use Antigravity's `call_mcp_tool("excalidraw", ...)`, while `architecture-diagrams` uses Python SDK `await client.call_tool(...)`.
  - **Why it matters**: Breaks progressive disclosure links in every user environment, wheel install, and `exca-mcp install-skills` target, and leaks author machine path `/home/chifuyu`.
  - **Fix**: Replace all links with relative paths (`./references/...`, `../other-skill/SKILL.md`) or MCP URIs (`exca-mcp://skills/...`), and standardize examples to tool-agnostic `tool_name({ ... })` JSON blocks.

- **SK-04 [High] — Severe trigger overlap and contradictory palettes/density rules across skills**
  - **Evidence**: `excalidraw-workflow/SKILL.md:3` triggers on *"Create, edit, validate, and export... diagrams"*, colliding directly with `diagram-planning`, `architecture-diagrams`, `flowcharts-and-processes`, `human-style-and-polish`, and `verify-and-editable-handoff`. Meanwhile:
    - Palettes contradict: `architecture-diagrams:48-56` uses Violet (`#5f3dc4`/`#f3f0ff`) for Core Service and Green (`#2f9e44`/`#ebfbee`) for DB, while `human-style-and-polish:50-55` + `palette-catalog.md:14-21` use Blue (`#1971c2`/`#e7f5ff`) for Primary Service and Mint (`#0ca678`/`#e6fcf5`) for Data Store, and `diagram-planning:53-59` copies `design_guide.py` (which also uses `#5f3dc4`!).
    - Density caps contradict: `diagram-planning:40` says `12-16 (max 20)`, `skills.py:435,526` says `12-15` / `15`, and `design_guide.py:109` says `7±2`.
  - **Why it matters**: Ambiguous triggers cause wrong-skill or multi-skill loading; contradictory palettes produce inconsistent multi-color diagrams.
  - **Fix**: Fold `excalidraw-workflow` into a single entrypoint router or remove it; make `palette-catalog.md` the single source of truth referenced by all skills and `design_guide.py`.

- **SK-05 [High] — Major workflow coverage gaps & non-portable skill distribution (`codex`, `opencode`, `agy`)**
  - **Evidence**:
    1. **Missing skill workflows**: No skill teaches **editing/extending an existing `.excalidraw` diagram** (only MCP prompt `edit_existing_diagram` exists, pointing to tool-blind `excalidraw-workflow`!), **code-block authoring** (`batch_mutate(action="add_code_block")`), **SVG/Obsidian/URL sharing** (`export_svg`, `scene_storage(format="obsidian")`, `export_to_excalidraw_url`), **Mermaid limits** (`mermaid.py:124` rejects `sequenceDiagram`, `classDiagram`, `stateDiagram`, `erDiagram`, `C4Context`, etc. — yet `diagram-planning:49` recommends Mermaid for *"sequence trees"* and *"state transitions"*!), or **iterative `preview` + `inspect_scene(mode="describe"|"find")` visual repair loops**.
    2. **"Human-like, easily human-editable" goal**: Partially encoded via bound labels, `create_connector` bindings, and `roughness=1`, but undermined by `excalidraw-workflow:54` telling agents to prefer *"Text elements for labels"* (risking unbound floating text) and omitting `manage_element_state` (`group`/`unlock`) and `batch_mutate` examples for multi-tier builds.
    3. **Distribution gaps**: `installer.py:441-455` supports `--claude`, `--cursor`, `--windsurf`, `--target`, omitting Codex (`~/.codex/skills/`), OpenCode (`~/.config/opencode/skills/` or `~/.agents/skills/`), and Antigravity (`~/.gemini/antigravity-cli/skills/`). `MANIFEST.in` is dead config (Hatchling uses `pyproject.toml:53-67`).
  - **Fix**: Add an `editing-and-refactoring` workflow (or section in consolidated skill), document exact Mermaid supported subset (`flowchart`/`graph` only), document `batch_mutate` + `add_code_block`, and add `--codex`, `--opencode`, `--agy`, `--agents` flags to `install-skills`.

- **SK-06 [Medium] — Heavy-handed `MUST`/`NEVER` rules in `excalidraw-workflow` and zero skill evals or scripts**
  - **Evidence**: `excalidraw-workflow/SKILL.md` uses 8 `"Never"`/`"Always"`/`"Mandatory Workflow"`/`"Final Rule"` mandates without explaining WHY (`skill-creator/SKILL.md:302` flags this as a yellow flag), contains zero good-vs-bad examples, and the `.skills/` tree contains **0** `evals/evals.json` files and **0** `scripts/` (e.g. a deterministic `.excalidraw` JSON structural validator usable offline in evals or CI).
  - **Fix**: Rewrite instructions around causal reasoning (*why* bound labels survive drags, *why* 30px gaps keep A* corridors open), add good-vs-bad examples, and ship `evals/evals.json` + a validation script (see Section 7).

---

## 5. MCP Server Audit (Step 3 — Against `mcp-builder`)

### Tool Design, Token Cost & Consolidation Analysis

- **MCP-01 [Critical] — Redundant mutation tools + repeated nullable/regex JSON Schema bloat inflate `core` by ~40–60%**
  - **Evidence**: Live schema measurement of `core` (`18,099` compact chars / ~`4,525` est. tokens):
    - `batch_mutate` alone (`4,550` chars / **25.1%** of `core`) duplicates `create_shape` (`2,027`), `create_connector` (`2,935`), `add_frame` (`1,609`), `add_text` (`1,027`), `update_element` (`2,363`), `delete` (`363`), and `auto_fix_layout` (`797`). Together, single-element mutation tools + `batch_mutate` total **15,413 chars (85.2% of `core`)** while STILL omitting file save/export!
    - `anyOf: [T, {"type": "null"}]` repeats **118 times** in `core` (**175** in `full`), costing **3,164 chars** in `core` (**17.5%**) and **4,676 chars** in `full` (**15.9%**) with zero information value.
    - The 95-char `Color` regex repeats **9 times** in `core` (**15** in `full`) instead of `$defs` or a concise hint.
    - In `full`, `export_to_excalidraw_url` (`394` chars) is a 100% duplicate of `scene_storage(action="share_url")`, `read_diagram_guide` (`352` chars) duplicates the `excalidraw://guide/{topic}` resource, and `export_png` (`643`) + `export_svg` (`586`) duplicate directory/overwrite validation (`service.py:1194-1515`).
  - **Minimum 90%-coverage tool set & measured savings**:
    - Collapsing Pydantic nullable `anyOf` wrappers in a schema hook saves **17.5%** immediately (`18,099` -> `14,935` chars, ~`3,734` tokens) with zero breaking changes.
    - Consolidating `core` to **7 tools** (`batch_mutate` [with bugs fixed + single-op ergonomics], `inspect_scene`, `auto_fix_layout`, `preview`, `clear`, `undo`, `scene_storage` [including `save`/`export_png`/`export_svg` or dedicated `export_diagram`]) + collapsing nullable `anyOf` drops schema size to **7,151 compact chars (~1,788 est. tokens)** — a **60.5% real reduction** from today's `18,099` chars while **adding** file persistence to default `core`! (If `create_shape` + `create_connector` + `update_element` are kept for simple single-step callers and `batch_mutate` + `add_frame` + `add_text` are unified or moved, keeping `7–9` tools still cuts `>45%`.)
  - **Fix**: Phase 1 strips `anyOf: [T, {"type":"null"}]` and deduplicates `Color` via schema post-processing in `server.py`; Phase 2 eliminates duplicate `full` wrappers (`export_to_excalidraw_url`, `read_diagram_guide`), merges `export_png`+`export_svg` into `export_diagram`, and exposes `save`/`export` in `core` (or unifies primitive + batch tools).

- **MCP-02 [High] — Naming inconsistencies and missing `{service}_` prefix**
  - **Evidence**: Per `mcp_best_practices.md:9-12,50-54`, tools should share a consistent `{service}_` prefix (`excalidraw_*`) and `verb_noun` format to prevent collisions when mounted alongside GitHub, Figma, filesystem, or Notion MCPs. Today names mix: bare generic verbs (`delete`, `clear`, `undo`, `preview`), `create_*` (`create_shape`, `create_connector`), `add_*` (`add_frame`, `add_text`), `noun_verb` (`scene_storage`, `live_server`), and `verb_noun` (`inspect_scene`, `export_png`, `read_diagram_guide`).
  - **Why it matters**: Generic names like `delete`, `clear`, `undo`, and `preview` collide with other MCP servers in multi-server sessions.
  - **Fix**: Either standardize on `excalidraw_*` (`exca_*`) aliases or document the trade-off explicitly if preserving backwards compatibility in `0.x`, while normalizing internal/new verbs (`export_diagram` instead of `export_png`/`export_svg`, `scene_storage` -> `manage_scene`).

- **MCP-03 [High] — Zero parameter descriptions, 1-line tool docstrings, and wrong/missing MCP annotations**
  - **Evidence**:
    1. **0 of 162 parameters** across all 21 tools have JSON Schema `description` fields (`contracts.py:8-71` uses `Field(strict=True, ...)` with zero `description=` or `examples=`).
    2. **21 of 21 tools** have 1-sentence docstrings (`server.py:213-915`) omitting return keys, `mode`/`action` sub-behavior, and when to use vs sibling tools (violating `python_mcp_server.md:278-328`).
    3. **Annotations bugs**: `mcp_best_practices.md:197` specifies `destructiveHint` defaults to `true` when omitted, yet `manage_element_state` (`server.py:847`) and `live_server` (`908`) omit `destructiveHint` (`None`, so clients treat them as destructive!); `export_png`/`export_svg`/`export_to_excalidraw_url`/`undo`/`scene_storage` omit `idempotentHint`; `auto_fix_layout` sets `idempotentHint=False` in code (`server.py:492`) while `docs/tools.md:32` claims `Idempotent`; **0 of 21 tools** set `annotations.title`.
  - **Why it matters**: LLMs guess enum semantics (`routing_mode="auto"` vs `elbowed`, `aggressiveness="gentle"` vs `"balanced"`), and MCP clients prompt users unnecessarily when `destructiveHint` is omitted.
  - **Fix**: Add concise `Field(description=...)` to critical/ambiguous params (especially `BatchOperation.action` dispatch fields, `inspect_scene.mode`, `scene_storage.action`), add 2–3 line docstrings noting return shapes and when-NOT-to-use, and set explicit `title` + all 4 boolean hints on every tool.

### Silent Bugs, Output Design & Concurrency

- **MCP-04 [Critical] — Silent mutation & query bugs in `batch_mutate`, `inspect_scene(mode="find")`, and `excalidraw://guide/{topic}`**
  - **Evidence** (reproduced directly in Section 3 / verification runs):
    1. `batch_mutate` `action="update_element"` (`service.py:2527-2735`) **ignores `x`, `y`, `width`, `height`, and `routing_mode`**, and fails to call `_reroute_connector` when `elbowed` changes on an arrow.
    2. `batch_mutate` `action="connect"` (`service.py:2265,2293`) sets `eff_op_mode = "auto"` when `elbowed` is omitted, then checks `if eff_op_mode in ("orthogonal", "curved"):` — dropping `"auto"`! Verified: `batch_mutate` produces a 2-point straight line through an obstacle where `service.connect` produces a 6-point obstacle-avoiding elbowed path.
    3. `batch_mutate` `action="move"` (`service.py:2430-2465`) translates all frame children (including cross-frame arrows) and skips `_reroute_connector` and `_reroute_blocked_non_incident` (unlike `_apply_move` at `364-406`).
    4. `inspect_scene(mode="find")` (`server.py:384-394`, `service.py:1805-1922`) drops `offset` completely and returns `{total, matches, revision}` without `offset`, `limit`, `has_more`, or `next_offset` (`mcp_best_practices.md:20-21,94-104`). `inspect_scene(mode="elements")` returns `has_more` (`service.py:582`) without `next_offset`.
    5. `diagram_guide_resource` (`server.py:576-594`) discards `standards`, `palette`, `fill_styles`, `font_scale`, `criteria`, `styles`, and `anti_patterns` from `design_guide.py` on 6 of 7 topics!
    6. `inspect_scene(mode="resource", resource_uri="excalidraw://fonts")` and `"excalidraw://guide/layout"` fail with `SceneError` (`resources.py:420`) because `resources.py` and `server.py` register disjoint resource sets.
  - **Fix**: Make `batch_mutate` delegate to shared helpers (`_apply_move`, `_apply_resize`, shared `update_element` & `connect` routing helpers), pass `offset` + return `has_more`/`next_offset` in `find_elements`, render all structured dicts in `diagram_guide_resource`, and unify `resources.py` with `server.py`.

- **MCP-05 [High] — Output size bounds, `structuredContent`, and error actionability**
  - **Evidence**: `server.py:26-47` monkey-patches `Tool.convert_result` and `mcp.tool` to strip `output_schema` and `structured_content=None`. While compact JSON saves tokens, `inspect_scene(mode="summary"|"describe"|"elements")` has no `CHARACTER_LIMIT` guard (a 2,000-element scene returns unbounded JSON/summary text), `auto_fix_layout(verbose=False)` silently truncates issues to `[:5]`, and `errors.py`/`server.py:187-191` catch `ValueError` -> `ToolError` without recovery hints (e.g., `Unknown action` doesn't list valid actions; `create_shape` doesn't hint `w`/`h` vs `width`/`height`; `BatchOperation` has `extra="allow"` at `contracts.py:174`, silently dropping misspelled keys like `from_id`/`to_id` shown in `docs/migration_v030.md:109`!).
  - **Why it matters**: `docs/migration_v030.md:109` itself passes `"from_id": "$api", "to_id": "$auth"` to `batch_mutate` — and because `BatchOperation` uses `extra="allow"`, Pydantic accepts it and fails downstream or ignores unknown fields!
  - **Fix**: Change `BatchOperation` to `extra="forbid"` (or discriminated union per `action`), enforce a `25,000`-char output truncation guard on `inspect_scene`, and attach next-step hints to `ToolError` messages.

- **MCP-06 [High] — Global `SceneState` singleton, missing undo/redo parity, and HTTP/Live-server concurrency races**
  - **Evidence**: `server.py:977` creates one global `mcp = create_server()` holding one `SceneService(session_id="default")`. `SceneState` (`state.py`) uses `RLock`, supports `expected_revision` only on `replace`/`load`/`draw_graph` (not `update_element`, `delete`, `batch_mutate`), silently skips undo recording if one scene exceeds `max_history_bytes` (`state.py:102-105`), and has no redo (`docs/operations.md:11` claims "undo/redo"). Over `--transport streamable-http`, all concurrent clients share `"default"` state; `live_server.py:599` calls `self.service.state.replace(data["scene"])` without `expected_revision` (browser edits silently clobber concurrent agent edits), and `live_server.py:377-400` mutates process-wide `SIGINT`/`SIGTERM` handlers.
  - **Fix**: Route Streamable HTTP calls to per-`Mcp-Session-Id` (or authenticated workspace) `SceneService` instances via `service.for_session(sid)`, validate `expected_revision` on browser WebSocket `replace`, and keep signal-handler registration opt-in only when running standalone.

### Transports, Security & MCP Features Beyond Tools

- **MCP-07 [Critical] — Security flaws in `live_server.py`, `streamable-http`, file exports, ReDoS parsers, and `docs/security.md`**
  - **Evidence**:
    1. **DNS Rebinding & Auth disabled on `streamable-http`**: `fastmcp.settings.http_host_origin_protection` is `False` (`fastmcp 3.4.11`), `server.py:1096-1103` never enables `http_host_origin_protection` or `http_allowed_hosts`/`http_allowed_origins` when binding locally, and `--transport streamable-http` has zero bearer authentication.
    2. **`EXCALIDRAW_ALLOW_REMOTE="false"` enables `0.0.0.0` binding**: `live_server.py:458` checks `not os.environ.get("EXCALIDRAW_ALLOW_REMOTE")`, so `"false"`, `"0"`, or `"no"` evaluates truthy (verified in live run); furthermore, non-loopback unicast IPs like `192.168.1.50` bypass the `host in ("0.0.0.0", "::")` check entirely.
    3. **`Origin: null` and scheme-less Origin bypass + missing `GET` Origin checks**: `live_server.py:512-519` (`POST /api/scene`) and `565-572` (`WS /ws`) check `if parsed.hostname and parsed.hostname.lower() not in allowed:` — `Origin: null` (sandboxed iframe / `data:` URL) has `parsed.hostname is None`, bypassing the allowlist! `GET /api/scene` and `GET /api/screenshot` lack Origin checks altogether; `HTML_PAGE` passes auth token in URL query `?token=` (`188,224,251`), leaking secrets in logs/history.
    4. **False security documentation**: `docs/security.md:47` says `GET /` auto-injects token into JS (false, `live_server.py:498`); line `57` says `https://excalidraw.com` is an allowed origin (false, `live_server.py:516,568`); line `62` says `EXCALIDRAW_ALLOW_REMOTE=true` (code error says `=1`, code accepts any non-empty string).
    5. **Export safety & limits**: `export_png`, `export_svg`, and `export_obsidian` (`service.py:1194-1515`) never enforce `max_export_bytes()`; `target_file.exists()` (`1262,1370,1472`) returns `False` on a **dangling symlink**, bypassing the `is_symlink()` check and `overwrite=False` check; `svg_renderer.py:211-212` has no max canvas dimension cap (unlike PNG's `8192px` clamp); `export_png`/`export_svg`/`export_obsidian` and `importer.py` permit `Path.cwd()` and `tempfile.gettempdir()`, which becomes a local server file-disclosure/write risk when `--transport streamable-http` is enabled remotely.
    6. **Obsidian `%%` breakout & quadratic regexes**: `obsidian.py:44` does `raw_text.replace("%%", "% %")`, so `"%%%%"` produces `"% %% %"` (still containing `%%`, verified in Python); `importer.py:70,81,89` and `obsidian.py:71,76,79` use unanchored `[\s\S]*` / `.*?` regexes across up to 25MB text (`max_scene_bytes`), vulnerable to quadratic backtracking on malformed markdown without closing fences.
    7. **Cloud sharing egress (`sharing.py`)**: `export_to_excalidraw_url` (and `scene_storage(action="share_url")`) POSTs encrypted diagram payloads including embedded image `files` to `https://json.excalidraw.com/api/v2/post/` and writes plaintext backups to `scene_directory()/backups/.tmp_*` with default umask before `os.replace` (`sharing.py:214-219`), without confirmation/elicitation.
    8. **Dependency CVE audit**: Runtime versions verified in `.venv` (`fastmcp 3.4.11`, `mcp 1.30.0`, `pydantic 2.14.1`, `pillow 13.0.0`, `pygments 2.21.0`, `cryptography 50.0.2`, `httpx 0.28.1`, `starlette 1.10.0`, `uvicorn 0.54.0`, `python-multipart 0.0.32`, `h11 0.16.0`), but an online/DB CVE check (`uvx pip-audit`) is **UNVERIFIED** here.
  - **Fix**: Enable FastMCP `http_host_origin_protection` + bearer token option for HTTP; fix `EXCALIDRAW_ALLOW_REMOTE` boolean parsing and use `_is_loopback_host(host)` in `LiveCanvasServer`; reject `Origin: null` and non-http(s) Origins lacking `hostname`; enforce `max_export_bytes()` and `os.path.lexists` in all exporters; fix Obsidian `"%%"` loop/regex and `importer.py` line-anchored parsing; rewrite `docs/security.md` to match code.

- **MCP-08 [Medium] — Under-leveraged MCP protocol primitives (`instructions`, progress/async, resources)**
  - **Evidence**:
    - `server.py:179-183` `instructions` (`268` chars) ignores `exca-mcp://skills/index`, `excalidraw://guide/{topic}`, `excalidraw://fonts`, and `EXCALIDRAW_TOOLSET=full`.
    - `13` skill static resources + `4` scene/capability resources consume `5,801` compact chars (`~1,450` est. tokens) on `resources/list` for clients that eagerly list resources; converting `exca-mcp://skills/{name}` and `.../references/{ref}` to URI templates (`exca-mcp://skills/{name}` and `exca-mcp://skills/{name}/{ref}`) cuts `resources/list` overhead by ~75% while keeping `exca-mcp://skills/index` static!
    - `server.py:50-64,503-514` swallows progress exceptions silently (`except Exception: pass`) and `auto_fix_layout`'s fallback `loop.create_task(...)` from a worker thread is unsafe; `generate_diagram` and `export_to_excalidraw_url` are synchronous `def` rather than `async def` (whereas `python_mcp_server.md:248` requires `async def` + `httpx.AsyncClient` for network I/O).
    - **Selective recommendation**: Keep `resources` + `templates` + `instructions` + `prompts`; do **not** add MCP `sampling` (unsupported by many IDE hosts and stalls headless pipelines); consider optional MCP `elicitation` only for `export_to_excalidraw_url` / `clear` if host supports it, with non-interactive fallback.

### Packaging, CI, Client Config & Docs Drift

- **MCP-09 [High] — Release CI skips quality gates; `print-config claude` crashes; `mcp.json`, `Dockerfile`, and `README.md` have drift**
  - **Evidence**:
    1. `.github/workflows/release.yml:36` runs `uv run --locked python -B -m unittest discover -s tests -v` on Python `3.12` only — completely skipping `ruff check`, `mypy`, `pytest` (`ci.yml` uses `pytest` on `3.12, 3.13, 3.14`), `uv lock --check`, and tag-vs-`pyproject.toml` version verification.
    2. `exca-mcp print-config claude` (`README.md:86`) exits `1` (`Error: Unknown client 'claude'`). `codex` is missing from `config_printer.py` and `installer.py`.
    3. `mcp.json:6-8` runs `uvx --from git+https://github.com/Dharshan2208/excalidraw-mcp.git exca-mcp` (unpinned mutable git branch instead of PyPI `exca-mcp` or local source).
    4. `Dockerfile:19` runs `pip install --no-cache-dir .` (unpinned vs `uv.lock`) and copies `.skills/` alongside `excalidraw_mcp/` (redundant since wheel includes `.skills`).
    5. `MANIFEST.in` is unused by Hatchling (`pyproject.toml:3`); `sdist` (`126` entries) ships `docs/`, `tests/`, `.github/`, `Dockerfile`, `MANIFEST.in` unnecessarily unless intentional.
    6. `server.json:17-19` declares only `stdio` transport (no Streamable HTTP option/docs or `EXCALIDRAW_TOOLSET` env config schema).
    7. `README.md` claims `~3,133` / `~5,628` tokens (`50.4%` reduction) and `551` tests (actual: `~4,525` / `~7,355` est. tokens, `38.5%`, `587` collected tests); `docs/operations.md:36` documents nonexistent `EXCALIDRAW_LIVE_PORT` and omits `EXCALIDRAW_SESSION_ID` / `EXCALIDRAW_WORKSPACE`; `docs/migration_v030.md:109` uses invalid `from_id`/`to_id` in `batch_mutate`.
    8. `tests/test_skills_distribution.py:53` runs `uv build` inside `setUpClass`, mutating `dist/` during ordinary `pytest` runs.
  - **Fix**: Align `release.yml` with `ci.yml` + tag-version check; add `claude` alias + `codex` to `config_printer.py`; update `mcp.json`, `MANIFEST.in` (delete), `Dockerfile`, `README.md`, `docs/*.md`, and move wheel build test behind an optional marker or temp `--out-dir`.

---

## 6. Phased Improvement Roadmap

Ordered by **impact per effort**, starting with zero-risk bug/trigger/token wins and progressing through schema consolidation, security hardening, and release/eval automation. Every phase is independently shippable.

### Phase 1: Fix Broken Skills, `install-skills --claude`, CLI Config, and Silent Execution Bugs (Effort: M)

- **Goal**: Make all packaged skills, prompts, and `core` execution paths factually accurate, portable, and bug-free without changing tool signatures yet.
- **Exact Files to Touch**:
  - `.skills/diagram-planning/SKILL.md`, `.skills/diagram-planning/references/entry-tool-decision-tree.md`
  - `.skills/architecture-diagrams/SKILL.md`, `.skills/architecture-diagrams/references/architecture-patterns.md`
  - `.skills/flowcharts-and-processes/SKILL.md`, `.skills/flowcharts-and-processes/references/flowchart-patterns.md`
  - `.skills/human-style-and-polish/SKILL.md`, `.skills/human-style-and-polish/references/anti-patterns.md`, `.skills/human-style-and-polish/references/palette-catalog.md`
  - `.skills/verify-and-editable-handoff/SKILL.md`, `.skills/verify-and-editable-handoff/references/delivery-checklist.md`
  - `.skills/excalidraw-workflow/SKILL.md` (replace body with lean workflow router or deprecate in favor of unified router)
  - `excalidraw_mcp/installer.py`, `excalidraw_mcp/config_printer.py`, `excalidraw_mcp/skills.py`, `excalidraw_mcp/design_guide.py`
  - `excalidraw_mcp/service.py`, `excalidraw_mcp/server.py`, `excalidraw_mcp/resources.py`
  - `tests/test_skills_installer.py`, `tests/test_skills_mcp.py`, `tests/test_mcp_contract.py`, `tests/test_docs_sync.py`
- **Step-by-Step Tasks**:
  1. Fix `.skills/` tool & parameter accuracy: replace `connect` -> `create_connector`, `fontFamily` -> `font_family`, `repair_scope="routing"` -> `"connectors"`, `aggressiveness="conservative"` -> `"gentle"`, remove impossible `customData.allow_overlap` and `add_frame` font-size claims, mark `generate_diagram`/`scene_storage`/`export_png` clearly as `EXCALIDRAW_TOOLSET=full` (and describe `core` fallback `inspect_scene(mode="elements")`/`preview`), fix `create_shape` prompt (`skills.py:453`) from `width`/`height` to `w`/`h`, unify all 3 palettes to `palette-catalog.md`, harmonize density limit (`12–15`, `7±2` ideal), clarify Mermaid supports `flowchart`/`graph` only, strip `/home/chifuyu/...` links to relative paths, and rewrite `excalidraw-workflow` without rigid `MUST`/`NEVER` bloat (explain *why*, add editing-existing-scene workflow).
  2. Fix `installer.py`: make `_build_claude_skill_content()` embed the core operational checklist + tool quick-reference (from `diagram-planning`, `architecture-diagrams`, `flowcharts-and-processes`, `human-style-and-polish`, `verify-and-editable-handoff`) under `<500` lines, and add `--codex`, `--opencode`, `--agy`, `--agents` shortcuts.
  3. Fix `config_printer.py`: map `"claude"` -> `"claude-code"` (or helpful alias), add `"codex"` (`~/.codex/config.toml` TOML snippet or CLI note).
  4. Fix `service.py` & `server.py` silent bugs:
     - `batch_mutate` `update_element` (`service.py:2527-2735`): wire `x`, `y`, `width`/`w`, `height`/`h`, `routing_mode`, and arrow rerouting via shared helper.
     - `batch_mutate` `connect` (`service.py:2293`): change `if eff_op_mode in ("orthogonal", "curved"):` to `("orthogonal", "curved", "auto")` matching `service.connect`.
     - `batch_mutate` `move` (`service.py:2430`): share `_apply_move` logic so cross-frame arrows and `_reroute_connector`/`_reroute_blocked_non_incident` work identically.
     - `inspect_scene(mode="find")`: pass `offset`, return `offset`, `limit`, `has_more`, `next_offset` (`elements` also adds `next_offset`).
     - `diagram_guide_resource` (`server.py:579-594`): serialize `standards`, `palette`, `fill_styles`, `font_scale`, `criteria`, `styles`, `anti_patterns` cleanly as Markdown. Fix `design_guide.py:83,94` stale tool names (`manage_element_state`, `create_connector`).
     - `excalidraw://capabilities` (`server.py:938`): report generators accurately for `core` vs `full` (`[]` when not `is_full`).
     - `resources.py`: add `fonts` and `guide` handlers or clearly route `inspect_scene(mode="resource")` to the same registry.
- **Acceptance Criteria**:
  - `uv run --locked pytest tests/` passes with new regression tests for `batch_mutate(update_element)` geometry/routing, `batch_mutate(connect)` `"auto"` routing, `inspect_scene(mode="find", offset=...)`, `excalidraw://guide/colors` containing `#1971c2`, and `exca-mcp print-config claude` exiting `0`.
  - `rg -n "chifuyu|repair_scope.*routing|conservative|allow_overlap|call_mcp_tool|group_elements" .skills/ excalidraw_mcp/design_guide.py excalidraw_mcp/skills.py` returns `0` matches (except documented code/tests if `allow_overlap` is kept internal).
- **Risks & Rollback**: Low risk; `config_printer` alias and `batch_mutate` bug fixes are purely additive/corrective. Rollback via `git revert` on the phase commit.

### Phase 2: Schema Token Reduction, Parameter Descriptions & Core Toolset Rationalization (Effort: L)

- **Goal**: Cut `core` schema footprint by `>=40%` while adding `Field(description=...)`, actionable tool docstrings, complete MCP annotations, and `save`/`export` usability in `core`.
- **Exact Files to Touch**:
  - `excalidraw_mcp/contracts.py`, `excalidraw_mcp/server.py`, `excalidraw_mcp/skills.py`, `excalidraw_mcp/resources.py`
  - `docs/tools.md`, `docs/migration_v030.md`, `README.md`
  - `tests/test_mcp_contract.py`, `tests/test_toolset.py`, `tests/test_docs_sync.py`
- **Step-by-Step Tasks**:
  1. **Schema post-processor in `server.py`**: Strip redundant `anyOf: [T, {"type": "null"}]` -> `type: T` (plus `nullable` hint or optional default, saving ~17.5% immediately) and move repeated `Color` regex into a shared `$defs` or concise regex + description.
  2. **Consolidate overlapping tools** (decide tool surface cleanly):
     - Delete duplicate `export_to_excalidraw_url` (keep `scene_storage(action="share_url")` or fold into unified `export_diagram`) and delete `read_diagram_guide` tool (promote `excalidraw://guide/{topic}` in `instructions` + keep `inspect_scene(mode="resource")` fallback).
     - Merge `export_png` + `export_svg` + `export_obsidian` into `export_diagram(name, format="png"|"svg"|"obsidian"|"excalidraw", ...)` and expose lightweight `save`/`export_diagram` in `core` (or promote `scene_storage` into `core`) so default `core` can complete the full end-to-end diagramming lifecycle without setting `EXCALIDRAW_TOOLSET=full`.
     - Evaluate collapsing single-op primitive tools vs `batch_mutate`: either make `batch_mutate` accept `operations` (fixed & strictly typed with `extra="forbid"` or discriminated union) and demote redundant single-op CRUD wrappers OR trim `batch_mutate`'s inline 49-field schema into compact per-action typed models / remove duplicate single-op wrappers (`6–8` core tools -> ~`1,800–2,400` est. tokens even *after* adding concise param descriptions!).
  3. **Add parameter `Field(description=...)` + rich tool docstrings**: Document key parameters (`mode`, `action`, `w`/`h`, `routing_mode`, `repair_scope`, `aggressiveness`), return structure, and "When NOT to use" guidance. Keep total compact JSON schema under `~10,000` chars (`~2,500` est. tokens) for `core`.
  4. **Fix MCP Annotations & Server `instructions`**: Set explicit `title`, `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint` on 100% of tools; convert 12 static `exca-mcp://skills/{name}[/references/{ref}]` entries to 2 URI templates (keeping `exca-mcp://skills/index` static) to shrink `resources/list` by ~75%; update `instructions` (`~60` words) to point to `exca-mcp://skills/index` and `excalidraw://guide/{topic}`.
  5. **Output Bounds**: Enforce `25,000`-char response truncation guard in `inspect_scene` (`elements`/`describe`) with pagination guidance (`has_more`, `next_offset`).
- **Acceptance Criteria**:
  - Python schema measurement script confirms `core` compact JSON chars `<= 11,000` (`<= 2,750` est. tokens), **100%** of tool parameters have non-empty `description`, **100%** of tools have all 4 `ToolAnnotations` booleans + `title` explicitly set, and `uv run --locked pytest tests/` + `ruff` + `mypy` pass.
- **Risks & Rollback**: Removing/renaming `full` tools (`export_png`, `export_svg`, `export_to_excalidraw_url`, `read_diagram_guide`) is a minor-version breaking API change (`0.6.0`); mitigate via `CHANGELOG.md` + `docs/migration_v060.md` or keeping deprecated hidden aliases during transition. Rollback via `git revert`.

### Phase 3: Security, Concurrency, and Streamable HTTP Session Isolation (Effort: L)

- **Goal**: Close all verified security vulnerabilities in `live_server.py`, `streamable-http`, exporters, and parsers, and isolate HTTP sessions.
- **Exact Files to Touch**:
  - `excalidraw_mcp/live_server.py`, `excalidraw_mcp/server.py`, `excalidraw_mcp/service.py`
  - `excalidraw_mcp/obsidian.py`, `excalidraw_mcp/importer.py`, `excalidraw_mcp/sharing.py`, `excalidraw_mcp/svg_renderer.py`
  - `docs/security.md`, `docs/operations.md`
  - `tests/test_production_hardening.py`, `tests/test_transport_http.py`, `tests/test_network_and_server_failures.py`, `tests/test_obsidian_export.py`
- **Step-by-Step Tasks**:
  1. **Streamable HTTP hardening (`server.py`)**: Configure `fastmcp.settings.http_host_origin_protection = True` with explicit `http_allowed_hosts`/`http_allowed_origins` when bound to loopback; add optional `EXCALIDRAW_HTTP_TOKEN` bearer auth middleware (refuse non-loopback `--host 0.0.0.0` unless `EXCALIDRAW_HTTP_TOKEN` or explicit `--allow-unauthenticated` flag is passed); route HTTP requests to per-`Mcp-Session-Id` `SceneService` instances via `service.for_session(...)`.
  2. **Live server hardening (`live_server.py`)**: Fix `EXCALIDRAW_ALLOW_REMOTE` to parse `"1"`/`"true"`/`"yes"` (reject `"false"`/`"0"`) and enforce `_is_loopback_host(host)` instead of `host in ("0.0.0.0", "::")`; reject `Origin: null` and any `Origin` lacking valid `scheme in ("http","https")` and matching `parsed.hostname`; enforce Origin checks on `GET /api/scene` and `GET /api/screenshot`; avoid passing token in URL query in `HTML_PAGE` (use `Authorization` / `Sec-WebSocket-Protocol` or POST login); bound `scale`/`padding` query params in `_handle_screenshot` with `400` instead of `500`; add `expected_revision` handling on WS updates.
  3. **Export & Parser hardening**: Enforce `max_export_bytes()` in `export_png`, `export_svg`, and `export_obsidian`; replace `target_file.exists()` with `os.path.lexists(target_file)` (`1262,1370,1472`) so dangling symlinks fail safely; add dimension cap in `svg_renderer.py`; gate `Path.cwd()` / `tempdir` access in `streamable-http` mode (`EXCALIDRAW_EXPORT_ALLOW_CWD=false` by default for remote HTTP); replace `.replace("%%", "% %")` in `obsidian.py:44` with loop/regex escaping and rewrite `importer.py` / `obsidian.py` block extraction line-by-line (no quadratic regex); set `0o600` on `sharing.py` backup temp file via `os.open`.
  4. **Update `docs/security.md` & `docs/operations.md`**: Remove all 3 false claims in `docs/security.md`, remove phantom `EXCALIDRAW_LIVE_PORT` from `docs/operations.md` (or wire it in code if desired), and document `EXCALIDRAW_SESSION_ID` / `EXCALIDRAW_WORKSPACE` / `EXCALIDRAW_HTTP_TOKEN`.
- **Acceptance Criteria**:
  - New security tests assert: `EXCALIDRAW_ALLOW_REMOTE=false` blocks `0.0.0.0`; `Origin: null` receives HTTP `403` / WS `1008`; `obsidian.py` output on `"%%%%"` contains zero `%%`; dangling symlink export raises `SceneError`; two Streamable HTTP clients maintain isolated scenes; `1MB` malformed Obsidian markdown fails in `<100ms`.
  - `uv run --locked pytest tests/` + `ruff` + `mypy` pass.
- **Risks & Rollback**: Enabling `http_host_origin_protection` or restricting `Path.cwd()` exports in `streamable-http` could affect reverse-proxy setups; make `http_allowed_hosts`/`EXCALIDRAW_HTTP_ALLOWED_ORIGINS` configurable via env vars. Rollback via `git revert`.

### Phase 4: Packaging, Release CI Hygiene, Eval Harness & Benchmark Automation (Effort: M)

- **Goal**: Align release CI with `ci.yml`, clean up packaging artifacts, and commit repeatable skill evals + MCP benchmark harnesses.
- **Exact Files to Touch**:
  - `.github/workflows/release.yml`, `Dockerfile`, `mcp.json`, `server.json`, `README.md`, `pyproject.toml`
  - Delete `MANIFEST.in` (after confirming Hatchling ignores it; ask user before file deletion per workspace rules)
  - `tests/test_skills_distribution.py` (build wheel into temp dir instead of dirtying repo `dist/`)
  - Add `.skills/<skill>/evals/evals.json`, `scripts/validate_scene.py`, and `evals/mcp_eval.xml`
- **Step-by-Step Tasks**:
  1. Update `.github/workflows/release.yml` to run `ruff check`, `mypy`, `pytest tests/` across Python `3.12`/`3.13`/`3.14`, `uv lock --check`, and verify `github.ref_name == "v" + pyproject.version` before publishing to PyPI.
  2. Update `mcp.json` to `{"command": "uvx", "args": ["exca-mcp"]}` (matching `README.md:114` and `server.json`); fix `Dockerfile` to install via `uv sync --frozen --no-dev` or pinned constraints and avoid redundant `.skills` copy if installing wheel; update `server.json` with optional `EXCALIDRAW_TOOLSET` env metadata; update `README.md` measured token & test numbers.
  3. Add deterministic `.skills/scripts/validate_scene.py` (checks JSON schema v2, zero overlaps, text containment, bound arrows, frame containment, unlocked state) and commit `evals/evals.json` + `evals/mcp_eval.xml` (Section 7).
  4. Run `uvx pip-audit` in CI or local online env to verify dependency CVEs.
- **Acceptance Criteria**:
  - `uvx ruff check excalidraw_mcp tests && uv run --with mypy mypy excalidraw_mcp && uv run --locked pytest tests/ && uv run --locked python -B -m compileall -q -f main.py excalidraw_mcp tests && uv build --out-dir /tmp/exca-dist && uvx twine check --strict /tmp/exca-dist/*` all pass with exit `0` and `git status` clean of build artifacts.
- **Risks & Rollback**: Deleting `MANIFEST.in` requires explicit user approval per workspace rules; `release.yml` changes only trigger on version tags.

---

## 7. Proposed Commit Boundaries (Drafts Only — Do Not Commit)

- **Phase 1 Commit**:
  ```text
  fix(skills,service): repair broken tool refs, Claude skill bundle, and batch_mutate bugs

  Fix batch_mutate update_element geometry/routing drops, connect auto-routing,
  inspect_scene(mode="find") offset pagination, and guide resource rendering.
  Align all 6 skills and prompts with live schemas, fix --claude bundling, and
  add claude/codex config support.
  ```
- **Phase 2 Commit**:
  ```text
  feat(mcp): deduplicate schemas, add param descriptions, and streamline core tools

  Strip nullable anyOf schema bloat, add Field descriptions and full MCP tool
  annotations, consolidate duplicate export/guide/share tools, expose persistence
  in core, convert static skill resources to templates, and cap output size.
  ```
- **Phase 3 Commit**:
  ```text
  security(http,live,export): isolate HTTP sessions and fix Origin/symlink/ReDoS flaws

  Enable FastMCP host/origin protection and per-session SceneState under streamable-http,
  enforce boolean EXCALIDRAW_ALLOW_REMOTE and strict Origin checks in live_server,
  guard dangling symlinks and export byte caps, fix Obsidian %% escaping, and sync docs.
  ```
- **Phase 4 Commit**:
  ```text
  chore(ci,evals): align release gates with CI, clean packaging, and add eval suites

  Run ruff, mypy, pytest matrix, and tag-version verification in release.yml; fix
  mcp.json and Dockerfile; add skill evals.json, trigger suites, validate_scene.py,
  and read-only MCP evaluation XML.
  ```

---

## 8. Eval & Benchmark Plan (Steps 2 & 3)

### A. Skills Evaluation Suite (per `skill-creator`)

1. **Workspace & Execution Protocol**: Store test definitions at `.skills/evals/evals.json` (schema per `skill-creator/references/schemas.md:11-35`). Before editing skills, snapshot `.skills/` into `<workspace>/skill-snapshot/`. For each iteration, spawn **with-skill** and **baseline** (`without_skill` or `old_skill`) runs in parallel in the same turn, capturing `timing.json` (`total_tokens`, `duration_ms`), grading assertions into `grading.json` (`text`, `passed`, `evidence`), aggregating via `python -m scripts.aggregate_benchmark <workspace>/iteration-N --skill-name excalidraw`, running `agents/analyzer.md`, and viewing via `eval-viewer/generate_review.py --static` (headless) or interactive viewer.
2. **10 Realistic Skill Eval Prompts + Programmatic `.excalidraw` Assertions**:
   1. **Multi-tier SaaS architecture**: *"Map our payments service (React SPA, Kong gateway, Auth/Checkout/Ledger Go microservices, Postgres, Redis, Stripe webhook + Datadog side column) into an editable `.excalidraw` and PNG."* -> Assertions: `>=3` frames (`type=="frame"`), all service rectangles have `frameId`, `0` box overlaps (excluding `allow_overlap`), `0` text-clipping defects (`auto_fix_layout(dry_run=True)`), `>=90%` arrows have non-null `startBinding` and `endBinding`, `<=4` distinct fill colors (60-30-10), `locked==False` on all elements, both `.excalidraw` and `.png` produced.
   2. **Conditional CI/CD flowchart with retry loop**: *"Draw our release pipeline: build, unit tests, lint check; if tests fail retry up to 2 times then alert Slack, else canary deploy -> smoke test -> prod."* -> Assertions: exactly `1` start pill, `>=2` diamonds whose bound labels end with `?`, every diamond has `>=2` outgoing bound arrows with non-empty labels (`Yes`/`No` or condition), `>=2` terminal shapes (success/failure distinct colors), retry arrow does not intersect trunk rectangles (`segment_intersects_rect == False`).
   3. **Over-dense system split (>16 components)**: *"Diagram our entire 22-service platform from mobile apps through Kafka, Flink, 8 domain services, 4 DBs, and 5 SaaS APIs."* -> Assertions: agent invokes planning gate first and either caps primary canvas to `<=16` domain nodes or produces an L1 Context diagram (`<=12` nodes) + L2 Container diagram (`auto_fix_layout` clean).
   4. **Surgical edit of existing diagram (`docs/architecture.excalidraw`)**: *"Load our architecture diagram and insert a Redis Cluster cache beside `SceneService` without moving unrelated frames or breaking existing arrows."* -> Assertions: original surviving element IDs preserved (`>=95%` intersection), new node bound by arrows (`startBinding`/`endBinding`), `0` new overlaps or frame escapes, `auto_fix_layout(dry_run=True)` passes.
   5. **Code-block embedded API flow**: *"Create a 4-step OAuth2 PKCE diagram showing the token exchange HTTP payload in a dark-themed code block next to the Token Endpoint box."* -> Assertions: element with `customData.type == "code_block"` exists, `theme == "dark"`, `0` overlaps with adjacent nodes, text width fits container.
   6. **Quick Mermaid conversion + visual polish**: *"Convert this `flowchart LR` state transition (`Draft --> Review --> Approved; Review -->|Reject| Draft`) to an Excalidraw diagram and fix any crooked arrows."* -> Assertions: valid schema v2 (`version == 2`), `3` nodes + `3` bound labeled/directed arrows, `0` intersections, `elbowed == True` or routed cleanly.
   7. **Unsupported Mermaid diagram recovery**: *"Turn this `sequenceDiagram` between Browser, API, and Auth0 into an Excalidraw diagram."* -> Assertions: agent recognizes `sequenceDiagram` is unsupported by `mermaid.py` (or recovers cleanly after error) and builds native primitive sequence/swimlane layout instead of crashing or emitting raw text.
   8. **Crowded label containment & font hierarchy**: *"Create 3 diamond decision gates with long condition text (`Has Valid OAuth2 Refresh Token?`) and monospace endpoint sublabels."* -> Assertions: title `fontSize >= 24`, node labels `>= 14`, every diamond `width >= 180` and `height >= 110`, `0` text overflow per `measure_text_dimensions` vs `required_container_size`.
   9. **Dual handoff + Obsidian export**: *"Design a 5-node event bus topology and export it for both our repo docs (PNG + `.excalidraw`) and our Obsidian vault (`.excalidraw.md`)."* -> Assertions: `.excalidraw`, `.png`, and `.excalidraw.md` all exist and parse cleanly via `load_scene`, `Image.open`, and `parse_obsidian_markdown`.
   10. **Human editability stress check**: *"Produce a 6-node microservices diagram where dragging any service box in excalidraw.com keeps its label and arrows attached."* -> Assertions: `0` unbound text labels positioned inside shape bounds (`containerId is None` overlapping a shape), `100%` arrows have `startBinding.elementId` and `endBinding.elementId`, `0` `locked: true` elements.

### B. Description Optimization Plan (`skill-creator` Trigger Tuning)

Run `python -m scripts.run_loop --eval-set <eval.json> --skill-path .skills/<skill> --model <current-model> --max-iterations 5 --verbose` (60% train / 40% held-out test, 3 trials per query) for each active skill using realistic **10 should-trigger + 10 tricky near-miss should-not-trigger** queries below (total 120 queries across the 6 current skills; re-baseline if `excalidraw-workflow` is retired in Phase 1).

1. **`diagram-planning`**
   - *Should-trigger (10)*:
     1. `"We're kicking off RFC-142 for our multi-region payments platform with ~18 services, Kafka, Redis, and Stripe—help me plan out what diagrams we should draw before creating boxes."`
     2. `"i need a system diagram for our new checkout stack (web, mobile, kong, 4 go services, postgres, sqs) — break down the layers and color scheme first so it doesn't turn into spaghetti"`
     3. `"Before touching Excalidraw, figure out whether a layered graph, mermaid, or primitive shapes fits our 14-component data ingestion pipeline best."`
     4. `"Our CEO asked for an architecture diagram of the entire company platform (28 microservices). Help scope it into C4 Context vs Container views."`
     5. `"Plan a Left-to-Right ETL workflow diagram showing S3 landing -> Glue -> Iceberg -> dbt -> Snowflake with clear tier boundaries and density limits."`
     6. `"We have a design review tomorrow at 10am for our auth migration (Cognito to Keycloak). Outline the nodes, edges, and side columns (telemetry/IAM) for the diagram."`
     7. `"Can you decide the layout direction, component roster, and 60-30-10 color palette for a Kubernetes ingress + ArgoCD deployment diagram?"`
     8. `"Don't draw yet—draft a structured component and connector plan for our webhook delivery service so I can confirm the scope first."`
     9. `"I want to visualize how user events flow from our Next.js app through CloudFront, API Gateway, Lambda, DynamoDB, and Datadog; map out the tiers and tool choice."`
     10. `"Help me scope a messy 20-box microservices whiteboard request down to a clean <16 node Excalidraw plan."`
   - *Should-not-trigger (10)*:
     1. `"Add a Redis box at x=400 y=200 to the currently open Excalidraw canvas and connect it to the Postgres node."` (Direct edit, no planning needed)
     2. `"Run auto_fix_layout on my saved diagram payments-v2.excalidraw and export a 2x PNG into ./docs/."` (`verify-and-editable-handoff`)
     3. `"Draw a 5-step login retry flowchart with a diamond check and Yes/No branches."` (Directly `flowcharts-and-processes`)
     4. `"Fix the colors and font sizes on my existing diagram so it looks hand-drawn instead of neon."` (`human-style-and-polish`)
     5. `"Write a Python pytest unit test for our OrderService retry backoff."` (Pure coding)
     6. `"Generate a Mermaid sequence diagram markdown block to paste straight into our GitHub README."` (Plain markdown, no Excalidraw)
     7. `"Inspect our active scene and tell me which rectangle ID corresponds to 'Auth Service'."` (Simple read-only tool call)
     8. `"Export the current diagram as SVG and upload an encrypted share link to excalidraw.com."` (`verify-and-editable-handoff`)
     9. `"Design a PostgreSQL database schema with SQL DDL migrations for our billing tables."` (Database design, not diagramming)
     10. `"Summarize the architectural trade-offs between Kafka and RabbitMQ in a markdown table."` (Prose comparison)

2. **`architecture-diagrams`**
   - *Should-trigger (10)*:
     1. `"Create an Excalidraw system architecture diagram for our 3-tier e-commerce backend (SPA, Envoy, Catalog/Order/Payment services, Postgres, Redis) with VPC frames."`
     2. `"Diagram our AWS cloud deployment showing CloudFront, ALB in a public subnet frame, ECS tasks in a private subnet frame, RDS, and S3."`
     3. `"Build a microservices topology in Excalidraw connecting UserService -> AuthService via gRPC (solid) and OrderService -> Kafka -> BillingWorker (dashed) with a Prometheus side column."`
     4. `"Map our Kubernetes cluster architecture in Excalidraw with Ingress, Namespace frames, StatefulSets, and external Stripe/SendGrid integrations."`
     5. `"Turn our Terraform modules in ./infra/ into a multi-tier Excalidraw infrastructure diagram showing trust boundaries and database persistence."`
     6. `"Create an event-driven architecture diagram in Excalidraw showing producers, EventBridge, dead-letter SQS queues, and downstream analytics sinks."`
     7. `"Draw a distributed cache + read-replica topology in Excalidraw with distinct frames for Primary Region and Failover Region."`
     8. `"Visualize our zero-trust network architecture (Browser -> Cloudflare WAF -> Tailscale Mesh -> Vault -> Internal APIs) as native editable shapes and frames."`
     9. `"Generate a backend service map for this FastAPI repo showing routers, Celery workers, RabbitMQ, Postgres, and external OAuth providers."`
     10. `"Build an L2 Container Excalidraw diagram for our Billing subsystem showing gRPC APIs, outbox worker, Postgres, and Stripe webhook boundary."`
   - *Should-not-trigger (10)*:
     1. `"Draw a decision flowchart for our customer refund approval workflow with 'Amount > $100?' diamond branching."` (`flowcharts-and-processes`)
     2. `"Check if any shapes overlap in the current Excalidraw scene and export a retina PNG."` (`verify-and-editable-handoff`)
     3. `"My architecture diagram looks ugly—everything is bright purple and boxes are all 100x100 squares. Polish the colors and typography."` (`human-style-and-polish`)
     4. `"Create a React flow-canvas component using @xyflow/react for our web app."` (Frontend code)
     5. `"Write a docker-compose.yml connecting FastAPI, Redis, and Postgres."` (Infra config, no diagram)
     6. `"Draw a simple state machine for order status (PENDING -> PAID -> SHIPPED -> CANCELLED)."` (`flowcharts-and-processes`)
     7. `"Delete element rect_42 from the active scene and undo the last move."` (Simple 1-step edit)
     8. `"List all saved scenes in EXCALIDRAW_SCENE_DIR."` (Simple storage query)
     9. `"Create a C4 prose ADR markdown document explaining why we split the monolith."` (ADR prose)
     10. `"Paint a watercolor-style hero illustration SVG for our landing page."` (Marketing art, not Excalidraw)

3. **`flowcharts-and-processes`**
   - *Should-trigger (10)*:
     1. `"Draw a CI/CD deployment flowchart in Excalidraw: Start -> Lint -> Unit Tests -> Passing? -> Yes: Build Docker -> Staging -> Smoke Tests? -> Prod; No: Notify Slack & Abort."`
     2. `"Create an Excalidraw decision tree for password reset (Email Exists? -> Rate Limited? -> Send Token -> Expired? -> Retry or Lockout)."`
     3. `"Visualize our payment webhook retry state machine (Pending -> Processing -> Succeeded / Retrying / Dead-Lettered) with clean loop-back arrows."`
     4. `"Build a business approval workflow diagram Left-to-Right showing Draft -> Manager Review -> >$5k? -> VP Signoff -> Approved / Rejected terminals."`
     5. `"Turn the authentication middleware logic in src/auth.py into an Excalidraw flowchart with diamonds for JWT expiry and revocation checks."`
     6. `"Draw a customer support triage process diagram with one entry point, SLA escalation branches, and distinct resolved vs escalated endpoints."`
     7. `"Create an order fulfillment lifecycle flowchart showing inventory reservation, backorder loop, payment capture failure abort, and shipment completion."`
     8. `"Diagram our database migration rollback procedure as a step-by-step decision flowchart with clear Yes/No labels on every diamond exit."`
     9. `"Convert our onboarding checklist logic into a clean Top-to-Bottom Excalidraw flowchart where retry loops route around the outside."`
     10. `"Create a state-transition diagram for a Kubernetes Pod lifecycle (Pending -> Running -> Succeeded / Failed / CrashLoopBackOff loop)."`
   - *Should-not-trigger (10)*:
     1. `"Draw a 5-tier AWS cloud architecture diagram with VPC frames, ALB, ECS, RDS, and ElastiCache."` (`architecture-diagrams`)
     2. `"Apply a clean muted color palette and 28px title font to my existing flowchart."` (`human-style-and-polish`)
     3. `"Run layout diagnostics and export my flowchart to PNG and .excalidraw."` (`verify-and-editable-handoff`)
     4. `"Write a Python state machine class using transitions for order status."` (Pure code)
     5. `"Format this GitHub Actions YAML workflow to add caching for uv."` (CI YAML edit)
     6. `"Help me scope a 25-node enterprise platform request before we draw anything."` (`diagram-planning`)
     7. `"Rename the label on diamond_3 to 'Token Valid?'."` (Single trivial update)
     8. `"Draw a Gantt chart timeline for our Q3 product roadmap."` (Timeline/Gantt, not flowchart)
     9. `"Explain how OAuth2 authorization code flow works in three paragraphs."` (Prose explanation)
     10. `"Export the current canvas to an Obsidian .excalidraw.md note."` (`verify-and-editable-handoff`)

4. **`human-style-and-polish`**
   - *Should-trigger (10)*:
     1. `"This Excalidraw diagram looks super robotic—all boxes are neon rainbow colors and identical squares. Restyle it with a clean 60-30-10 palette and purposeful sizing."`
     2. `"Fix the typography hierarchy and visual polish on our active architecture scene: title needs to stand out, endpoints should be monospace, and frames need breathing room."`
     3. `"Review our current Excalidraw canvas for visual anti-patterns (micro-text, rainbow colors, cramped frames, unlabeled arrows) and polish the styling."`
     4. `"Apply a dark-friendly or editorial warm Excalidraw aesthetic (roughness=1, muted fills, charcoal text instead of #000000) to our product workflow diagram."`
     5. `"Standardize colors across our security architecture diagram using a red/amber/blue security-enclave palette with hachure fills for untrusted internet zones."`
     6. `"Make our generated Mermaid diagram look human-drawn rather than boxy—adjust roundness, strokeWidth, font_family='excalifont', and spacing clearances."`
     7. `"Check why our labels feel cramped inside their containers and adjust box proportions and spacing to respect the 30px node gap and 40px frame padding rules."`
     8. `"Clean up our arrow styling: make async Kafka links dashed amber, sync gRPC links solid violet, and add readable 14px protocol labels."`
     9. `"Before we share this diagram with executives, give it a polished white-boarded look without changing the underlying system components."`
     10. `"Replace the harsh primary red/green/yellow fills on our 10-box flowchart with subtle pastel tones and clear visual contrast."`
   - *Should-not-trigger (10)*:
     1. `"Build a brand new 4-tier Kubernetes architecture diagram from scratch from our manifests."` (`architecture-diagrams`)
     2. `"Run auto_fix_layout, verify arrow bindings, and export PNG + .excalidraw files."` (`verify-and-editable-handoff`)
     3. `"Design a Tailwind CSS color palette for our Next.js SaaS dashboard."` (Web CSS, not Excalidraw)
     4. `"List all TrueType fonts installed on this Linux machine via fc-list."` (OS font lookup / simple `excalidraw://fonts` read)
     5. `"Plan how many diagrams we need for a 24-service fintech platform."` (`diagram-planning`)
     6. `"Draw a CI/CD decision flowchart with retry loops."` (`flowcharts-and-processes`)
     7. `"Fix our SVG export renderer in excalidraw_mcp/svg_renderer.py so CSS fonts escape quotes."` (Repo coding task)
     8. `"Import ./legacy.excalidraw and save it under the name 'backup-v1'."` (Storage IO)
     9. `"Generate a PNG screenshot of our React app running on localhost:3000 with Playwright."` (Browser screenshot)
     10. `"Update box_1's label from 'Auth' to 'Auth v2'."` (Single trivial edit)

5. **`verify-and-editable-handoff`**
   - *Should-trigger (10)*:
     1. `"I think the diagram is mostly done—check for overlapping boxes, text clipping, or broken arrow bindings, auto-repair any layout defects, preview it, and save both .excalidraw and PNG."`
     2. `"Verify that a human opening this diagram in excalidraw.com can drag every box without detaching labels or arrows, then export a 2x PNG to ./docs/."`
     3. `"Run dry-run geometry diagnostics on our active scene, fix spacing violations cleanly, visually inspect the preview image, and give me a handoff summary."`
     4. `"My last edit pushed two boxes inside a frame out of bounds and crossed an arrow over a database box—diagnose, repair with rollback safety, and verify with preview."`
     5. `"Before I commit this architecture diagram to the repo, run the full 10-point delivery checklist and produce both the editable .excalidraw and retina PNG."`
     6. `"Inspect the active canvas elements to make sure nothing was left locked, all text labels are bound inside containers, and export PNG + SVG + saved scene."`
     7. `"Check my saved scene 'checkout-v3' for layout regressions, run balanced auto-fix, preview it, and export to ./docs/images/checkout.png."`
     8. `"The auto_fix_layout run spread things out too aggressively—undo it, try gentle repair scope, inspect the preview, and save."`
     9. `"Confirm every decision arrow exiting diamonds has a label, orthogonal routing is enabled, and save the final editable Excalidraw file."`
     10. `"Validate layout cleanliness and generate an Obsidian .excalidraw.md plus a preview PNG for review."`
   - *Should-not-trigger (10)*:
     1. `"Plan the tiers, flow direction, and component list for a new Kafka streaming diagram."` (`diagram-planning`)
     2. `"Create a multi-tier microservice diagram from scratch with Kong, Auth, Orders, and Postgres."` (`architecture-diagrams`)
     3. `"Draw a customer onboarding flowchart with decision diamonds."` (`flowcharts-and-processes`)
     4. `"Change all service rectangles from blue to muted slate and switch to Excalifont."` (`human-style-and-polish`)
     5. `"Run pytest on tests/test_auto_fix_layout.py and check code coverage."` (Running software tests)
     6. `"Add a new validation rule inside excalidraw_mcp/auto_fix.py for minimum frame padding."` (Python implementation)
     7. `"Read docs/auto-fix-layout.md and summarize how Phase 2 works."` (Doc reading)
     8. `"Convert this JSON file to YAML using jq/yq."` (General CLI task)
     9. `"Start a web server to serve static PNGs from ./docs/."` (General hosting)
     10. `"Inspect element_id 'rect_9' to read its exact strokeColor."` (Single trivial read)

6. **`excalidraw-workflow`** *(Note: recommend retiring/replacing with a unified router in Phase 1; queries below test the current skill as-is)*
   - *Should-trigger (10)*:
     1. `"Modify our existing saved diagram 'payment-flow-v1' by replacing the legacy SQS queue with Kafka, adding a DLQ, revalidating geometry, and regenerating the PNG."`
     2. `"Walk me through creating, validating, saving as .excalidraw, and exporting PNG for a simple diagram using exca-mcp end-to-end."`
     3. `"Load 'system-v2.excalidraw', add two new worker nodes inside the compute frame without recreating the whole diagram, and re-export."`
     4. `"I already have an active Excalidraw scene—help me edit three components in place, verify there are no overlaps, and overwrite the saved files."`
     5. `"Create an editable Excalidraw diagram in ./diagrams/billing.excalidraw and ./diagrams/billing.png showing our 5 billing modules."`
     6. `"Update our saved architecture diagram to reflect the new Redis sidecar without losing existing element IDs and regenerate the docs PNG."`
     7. `"Don't just give me a Mermaid code fence—build a real native editable Excalidraw diagram with both .excalidraw and .png outputs."`
     8. `"Take the active canvas, add a new Auth boundary group around the two security boxes, revalidate spacing, and save both deliverables."`
     9. `"Edit our onboarding diagram to remove the deprecated Fax step, reconnect the remaining nodes cleanly, and export the updated PNG."`
     10. `"Set up a clean diagrams/ folder workflow producing paired .excalidraw source and .png preview files for our service."`
   - *Should-not-trigger (10)*:
     1. `"Write a Python script using Pillow to resize 50 PNG screenshots in ./images/."` (Pillow image processing, not Excalidraw MCP)
     2. `"Create a Mermaid diagram inside README.md so GitHub renders it natively."` (GitHub Mermaid markdown, not Excalidraw)
     3. `"Draw an SVG icon logo for our CLI tool."` (Icon design)
     4. `"Explain the Excalidraw v2 JSON file schema fields (`boundElements`, `versionNonce`)."` (Schema Q&A)
     5. `"Debug why `exca-mcp doctor` fails when `EXCALIDRAW_SCENE_DIR` is relative."` (Debugging server code)
     6. `"Install the Excalidraw skills into ~/.claude/skills/ using the CLI."` (CLI installation task)
     7. `"Run ruff and mypy across excalidraw_mcp/."` (Repo lint/typecheck)
     8. `"Generate an ASCII box diagram in our terminal output."` (ASCII text)
     9. `"Write a unit test checking `SceneState.undo()` history limits."` (Software testing)
     10. `"Check `excalidraw://capabilities` to see whether `EXCALIDRAW_TOOLSET` is core or full."` (Single read-only check)

### C. MCP Server Read-Only Evaluation Suite (per `mcp-builder/reference/evaluation.md`)

All 10 questions below were solved and **verified against `docs/architecture.excalidraw`** (`105` elements: `6` frames, `51` texts, `28` rectangles, `20` arrows) loaded as the active read-only scene, plus static MCP resources (`excalidraw://fonts`). Every question is independent, read-only, non-destructive, idempotent, multi-hop, and yields a single deterministic string-comparable answer.

```xml
<evaluation>
  <qa_pair>
    <question>Inspect the active architecture diagram. Find the frame representing Tier 3 (Application Core &amp; Transaction Orchestrator) and trace all outgoing connectors from nodes inside that frame whose target lies inside a different frame. What is the exact first line of the label of the Tier 3 component that originates those cross-tier connectors?</question>
    <answer>SceneService (Master Facade)</answer>
  </qa_pair>
  <qa_pair>
    <question>Trace the multi-hop path starting from the browser visualizer clients in Tier 1, moving through the security/firewall edge and the ASGI live server engine, and ending at the core orchestrator in Tier 3. What is the exact label on the dashed connector immediately entering the Tier 3 core orchestrator along that path?</question>
    <answer>Sync Mutations</answer>
  </qa_pair>
  <qa_pair>
    <question>Inspect all rectangle components inside the Tier 5 frame (Rendering, Export &amp; Cloud Integration) and filter to those with light coral/red fill (#ffe3e3). How many outgoing connectors originate from all such #ffe3e3 Tier 5 rectangles combined?</question>
    <answer>1</answer>
  </qa_pair>
  <qa_pair>
    <question>Find the component shape in Tier 2 whose label still displays an outdated tool count ("Core / Full Tools"). Compute the sum of its width and height in pixels as an integer.</question>
    <answer>520</answer>
  </qa_pair>
  <qa_pair>
    <question>Examine every rectangle contained in the Tier 4 frame (Layout, Routing &amp; Geometry Subsystems). Exactly one component in that frame has a different pixel height than its three siblings. What is the parenthesized tool name shown in its label?</question>
    <answer>auto_fix_layout</answer>
  </qa_pair>
  <qa_pair>
    <question>Query elements outside all frames (frameId is null) in the top-right legend region (x &gt;= 1080 and y &lt;= 125), excluding arrows and excluding the outer legend background rectangle itself. How many standalone elements (swatches, swatch labels, legend title, and legend key text) are inside that legend region?</question>
    <answer>14</answer>
  </qa_pair>
  <qa_pair>
    <question>Run read-only geometry diagnostics (auto_fix_layout with dry_run=true) and also inspect all 20 arrows in the scene. Is it true that the diagram passes diagnostics with status "no_changes_needed" AND every arrow in the diagram has elbowed=true? Answer True or False.</question>
    <answer>False</answer>
  </qa_pair>
  <qa_pair>
    <question>Filter all connectors in the scene that use a dashed stroke (strokeStyle="dashed") and identify the one inside Tier 6 that links local file storage to the MCP resource provider. What is its exact connector label?</question>
    <answer>Read Resource URI</answer>
  </qa_pair>
  <qa_pair>
    <question>Check the fontFamily integer code used on the text elements in the active diagram, then query the excalidraw://fonts resource to find the server's default font string for the corresponding semantic category (sans-serif). Return that exact default string from excalidraw://fonts.</question>
    <answer>Adwaita Sans / Droid Sans / System Sans</answer>
  </qa_pair>
  <qa_pair>
    <question>Compare the count of arrows traveling from Tier 1 nodes into Tier 2 nodes against the count of arrows leaving Tier 3's SceneService directly into Tier 4, Tier 5, and Tier 6 nodes combined. What is (Tier3_to_Tier4_5_6_count - Tier1_to_Tier2_count)?</question>
    <answer>5</answer>
  </qa_pair>
</evaluation>
```

**Execution Harness**: Save the active scene setup + XML and run via `mcp-builder/scripts/evaluation.py -t stdio -c uv -a run exca-mcp evals/mcp_eval.xml -o evals/mcp_eval_report.md` (after adapting startup to preload `docs/architecture.excalidraw` or exposing a fixture scene via `EXCALIDRAW_SCENE_DIR`).

### D. Benchmark Plan: `exca-mcp` vs Official `excalidraw/excalidraw-mcp`

- **Verified Baseline Facts on Official `excalidraw/excalidraw-mcp`**: Confirmed via `research/official-comparison.md` and GitHub/web search (`excalidraw/excalidraw-mcp`) that the official MCP server centers on `read_me` (cheat-sheet returning JSON element rules) and `create_view` (accepting raw JSON element arrays for SVG streaming/widget rendering + 512px screenshot feedback). Exact current tool schema token size and visual quality score of `excalidraw/excalidraw-mcp` require live execution (`npx excalidraw-mcp`) and are **UNVERIFIED** here.
- **Prompts (10 balanced tasks — 5 strengths of each + neutral tasks to prevent cherry-picking)**:
  1. Multi-tier 12-node microservices architecture with VPC frames (tests layout & containment).
  2. Flowchart with 2 decision diamonds and a perimeter retry loop (tests orthogonal routing & branch labeling).
  3. Dense 15-node data pipeline with parallel multi-edges between same node pairs (tests lane separation).
  4. Surgical edit: add 2 nodes + reconnect into an existing 10-node scene (tests incremental mutation vs full JSON regeneration).
  5. Long multiline text labels inside diamond + ellipse nodes (tests FreeType text containment).
  6. Dark-mode editorial product flow with syntax-highlighted code snippet (tests styling/code blocks).
  7. Mermaid `flowchart TD` with subgraphs converted to editable Excalidraw (tests syntax import).
  8. Simple 4-box linear conceptual sketch (neutral/easy baseline where `create_view` shouldn't lose to overhead).
  9. Conceptual wireframe / freehand brainstorming sketch with curved connectors & loose annotations (tests areas where official `create_view` / rough SVG may compete or excel).
  10. Export pipeline: produce editable `.excalidraw` JSON + high-res PNG >=1500px headless without a browser (tests CI/agent artifact delivery).
- **Metrics Collected per Run (3 repeats/prompt, fixed model & temperature, pinned server versions)**:
  1. **Context Overhead**: `tools/list` schema tokens at session start (`len` + Anthropic `count_tokens` API).
  2. **End-to-End Turn & Token Cost**: Total input + output tokens, tool-call roundtrips, and wall-clock latency to final artifact.
  3. **Programmatic Geometry Quality** (evaluated on emitted Excalidraw JSON via `scripts/validate_scene.py` using identical rules): overlap count, text-overflow count, unbound-text count, unbound-arrow count, obstacle-crossing arrow count, schema v2 validity.
  4. **Blind Human/Comparator Visual Score (`agents/comparator.md`)**: Render **both** servers' final Excalidraw JSON through the **exact same renderer** (official Excalidraw web/Playwright export AND/OR headless renderer) under blinded labels A/B so rendering differences don't bias geometry grading!
- **Anti-Cherry-Picking Controls**: Pre-register all 10 prompts and automated checks before running; include simple & creative tasks alongside dense tier architectures; report `mean ± stddev` across 3 runs; run identical model IDs; publish failures (e.g., if `exca-mcp` fails on conceptual freehand layouts or consumes extra planning turns).
- **Re-Run Cadence**: Re-run `pytest` + `scripts/validate_scene.py` + the 10-task `mcp_eval.xml` + `evals/evals.json` (`with_skill` vs previous snapshot) + `run_loop` trigger tests after **every phase** (`Phase 1` -> `Phase 4`), logging deltas in `history.json` / `benchmark.json`.

---

## 9. Scope Discipline — Things Explicitly NOT Recommended

1. **No MCP `sampling` or browser/Playwright dependency**: Sampling is unsupported across many MCP clients and breaks unattended CI; Playwright/Chromium destroys `exca-mcp`'s ~sub-second headless footprint.
2. **No full Excalidraw UI / React widget fork**: Replicating `excalidraw/excalidraw-mcp`'s `morphdom` chat iframe belongs in official chat apps, not a backend coding-agent tool. Keep `live_server` lightweight and optional.
3. **No generic redo stack or `structuredContent` re-enablement by default**: Adding `outputSchema` + `structuredContent` on all 21 tools re-introduces JSON duplication overhead that `v0.3.0` intentionally stripped; keep compact text JSON and fix docstrings/docs instead. (Redo is low value given single-turn `undo` + explicit saved snapshots.)
4. **No new shape primitives (freehand brush, rich sticky-note gallery, sequenceDiagram/ER Mermaid rewrites) right now**: Fixing `batch_mutate` bugs, cutting schema bloat, and making the 6 skills work accurately delivers 10x more value than adding unrequested Mermaid parsers or extra tools.
5. **No multi-tenant database backend**: `exca-mcp` is a local/ephemeral workspace tool; in-memory per-session `SceneState` (`for_session`) plus atomic `.excalidraw` files is sufficient without SQLite/Redis creep.

---

## 10. Open Questions & Unverified Items

### Open Questions for You
1. **Breaking Tool Consolidation Tolerance (`0.6.0` vs `0.5.x`)**: Do you want to keep backward-compatible `core` tool names (`create_shape`, `create_connector`, `add_frame`, `add_text`, `update_element`, `delete`) alongside `batch_mutate` (accepting ~`2,900`–`3,700` est. tokens after schema cleanup), OR aggressively consolidate to a 7–8 tool `core` (`batch_mutate` + `inspect_scene` + `auto_fix_layout` + `preview` + `scene_storage` + `export_diagram` + `clear` + `undo`, ~`1,800`–`2,200` est. tokens) as a breaking `0.6.0` release?
2. **Default `core` Persistence Policy**: Should `scene_storage(action="save"|"load"|"export")` and PNG export belong in default `core` (matching what every skill & prompt tells agents to do), or should skills stop assuming file export in `core`?
3. **Prefixing Tool Names (`excalidraw_*`)**: Are you willing to rename `delete`/`clear`/`undo`/`preview` to `excalidraw_*` (`mcp_best_practices.md` compliance to avoid cross-server collisions), or must existing short tool names stay fixed?
4. **File Deletion Confirmation**: May Phase 4 delete the dead `MANIFEST.in` file (and retire `excalidraw-workflow`)?

### Explicit `UNVERIFIED` Items

| Item | Why Unverified | Exact Command / Action to Verify |
|---|---|---|
| Exact BPE token counts of tool schemas & skills | `tiktoken` and `anthropic` SDK are absent from `.venv`; used `len(compact_json) / 4`. | `uv run --with tiktoken python -c "..."` (cl100k_base / o200k_base) or Anthropic `messages.count_tokens` API. |
| Online CVE status of runtime dependencies | Air-gapped/no CVE DB query run (`fastmcp 3.4.11`, `pillow 13.0.0`, `starlette 1.10.0`, `cryptography 50.0.2`, etc.). | `uvx pip-audit` (or `uv export --frozen --no-hashes \| uvx pip-audit -r /dev/stdin`). |
| Remote GitHub README & published PyPI `exca-mcp` `0.5.0` artifact parity | Only local checkout (`HEAD` `f54df15`) and local `dist/` wheels were inspected. | Fetch `https://raw.githubusercontent.com/Dharshan2208/excalidraw-mcp/main/README.md` and compare `pip download --no-deps exca-mcp==0.5.0` wheel hash vs `dist/exca_mcp-0.5.0-py3-none-any.whl`. |
| Live encrypted share upload (`export_to_excalidraw_url`) | Did not send diagram payloads to external `https://json.excalidraw.com/api/v2/post/`. | Run integration test calling `service.export_to_excalidraw_url()` with network enabled and open returned `excalidraw.com/#json=...` URL. |
| Official `excalidraw/excalidraw-mcp` live token & output benchmark | Official Node server (`npx excalidraw-mcp`) was not executed locally. | Run the Section 8.D 10-prompt benchmark suite against `npx excalidraw-mcp` and `uvx exca-mcp` with identical model and blind comparator. |
| Live `claude -p` skill trigger rates & with/without-skill pass rates | No `claude -p` CLI execution or subagent benchmark run was performed in this planning-only audit. | Run `skill-creator`'s `python -m scripts.run_loop` and `evals/evals.json` baseline comparison loop. |

---

## 11. Implementation & Post-Edit Verification Status

- **Phase 1 (`67a22a3`)**: Fixed `batch_mutate` geometry/routing drops, `connect` auto-routing, `inspect_scene(mode="find")` `offset` pagination, `excalidraw://guide/{topic}` structured markdown rendering, `install-skills --claude` bundling + `--codex`/`--opencode`/`--agents`/`--agy` targets, `print-config claude`/`codex`, retired `excalidraw-workflow`, and aligned all 5 skills + 6 references + prompts.
- **Phase 2 (`4f140c2`)**: Promoted `scene_storage` and merged `export_diagram` (`png`/`svg`) to `core`, dropped `export_png`/`export_svg`/`export_to_excalidraw_url`/`read_diagram_guide` (`14` core / `18` full tools), hoisted `$defs.Color` & `$defs.Arrowhead`, stripped nullable `anyOf`/`title` metadata, added 100% parameter `Field(description=...)` & full `ToolAnnotations` + `title`, converted static skill resources to templates, and capped `inspect_scene` output chars.
- **Phase 3 (`3f60bc7`)**: Isolated Streamable HTTP scenes per `Mcp-Session-Id` with `EXCALIDRAW_HTTP_TOKEN` auth and Host/Origin guards; enforced strict boolean `EXCALIDRAW_ALLOW_REMOTE` and Origin checks across `live_server` REST/WS routes; clamped SVG dimensions; hardened Obsidian escaping & linear-time parsing; unified atomic export guards (`max_export_bytes()`, `os.path.lexists`); set `0o600` on backup temps; synced `docs/security.md` & `docs/operations.md`.
- **Phase 4 (Current)**: Removed `MANIFEST.in`; upgraded `.github/workflows/release.yml` to run `ruff`, `mypy`, `pytest` across Python `3.12`/`3.13`/`3.14`, `uv lock --check`, and tag-version validation; aligned `mcp.json`, `server.json`, `README.md`, `docs/skills.md`, `docs/features.md`, `docs/ARCHITECTURE.md`, and `docs/migration_v030.md`; added `.skills/scripts/validate_scene.py`, `.skills/evals/evals.json`, and `evals/mcp_eval.xml`.
- **Resolved Previously-UNVERIFIED Checks**:
  - **Exact `tiktoken` counts** (post-Phase-3 offline measurement): `core` (`14` tools, `20,440` compact chars) = `5,118` `cl100k_base` / `5,312` `o200k_base` tokens; `full` (`18` tools, `28,987` compact chars) = `7,232` `cl100k_base` / `7,490` `o200k_base` tokens (vs baseline `core` `12` tools = `4,825` `cl100k_base` with 0 param descriptions and `full` `21` tools = `7,851` `cl100k_base`).
  - **`uvx pip-audit` online scan**: Reported 2 transitive CVEs against locked deps (`dnspython 2.9.0` -> `CVE-2026-128089`, fix `2.9.2`; `opentelemetry-api 1.45.1` -> `CVE-2026-126360`, fix `1.45.2`); `uv.lock` left untouched pending explicit dependency upgrade approval.
  - **Remote GitHub & PyPI `0.5.0` parity**: Remote `main` `README.md` matched local pre-Phase-4 (`12`/`21` tools, `~3,133`/`~5,628` tokens, `551` tests); PyPI `exca_mcp-0.5.0-py3-none-any.whl` SHA-256 matched local `dist/` (`f19701c33af8e576c7dc142bd2159644a368f7b35d18c9a1de2c85dab5d9ef87`), whereas `exca_mcp-0.5.0.tar.gz` differed (`cd012b...` on PyPI vs `8eec70...` local).
- **Remaining Intentionally Unverified / Skipped Live Checks**: Live `scene_storage(action="share_url")` (`export_to_excalidraw_url`) upload to `json.excalidraw.com`, live `npx excalidraw-mcp` comparative benchmark, and live `claude -p` `scripts.run_loop` skill trigger execution remain `UNVERIFIED`.
