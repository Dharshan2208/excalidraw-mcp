# Security Guide

This document describes the security model, configuration, and controls for the Excalidraw MCP Server (`excalimcp`).

---

## Protocol Security & Execution Boundaries

Excalidraw MCP communicates with AI agents over standard input/output (`stdio`) using the Model Context Protocol (MCP) JSON-RPC 2.0 specification.

- **Local Process Execution**: When running as an MCP stdio server, `excalimcp` executes locally as a child process of your MCP client (Claude Desktop, Cursor, Zed, OpenCode, Codex, Antigravity, etc.).
- **Process Isolation**: The server operates with the privileges of the executing user account. It does not spawn background processes or listen on network sockets unless the optional live server is explicitly launched.

---

## Filesystem Write Confinement & Sandboxing

The server strictly restricts filesystem write access to prevent directory traversal or unauthorized file modification.

### 1. Scene Persistence (`scene_storage`)
- Saved `.excalidraw` scenes are written only to the directory specified by `EXCALIDRAW_SCENE_DIR` (defaults to the platform-standard user data directory: `$XDG_DATA_HOME/excalidraw-mcp/scenes` on Linux, `~/Library/Application Support/excalidraw-mcp/scenes` on macOS, and `%APPDATA%\excalidraw-mcp\scenes` on Windows).
- File names must strictly match `^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$`. Path separators (`/`, `\`), null bytes, parent references (`..`), and symlinks are rejected.

### 2. Image Exports (`export_diagram`)
- PNG and SVG exports are restricted to an explicit whitelist of allowed directories:
  1. Configured export directory (`EXCALIDRAW_EXPORT_DIR`, defaults to `EXCALIDRAW_SCENE_DIR/exports`)
  2. Configured scene directory (`EXCALIDRAW_SCENE_DIR`)
  3. Current working directory (`Path.cwd()`)
  4. System temporary directory (`tempfile.gettempdir()`)
- Any export path outside these roots, existing directories, or symlinks (including dangling symlinks) are rejected.
- Export payloads are bounded by `EXCALIDRAW_MAX_EXPORT_BYTES` (default 25 MB).
- Image names are validated against `^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$`.

### 3. Agent Skills Installation (`excalimcp install-skills`)
- Skill installation requires an explicit target directory (`--target <path>`).
- Writing directly to the system root (`/`, `C:\`) is explicitly rejected.
- Directory traversal and escaping symlinks are rejected.
- Existing skill directories are never overwritten unless the `--force` flag is provided.

---

## Live Canvas Server Security

When the optional browser canvas server is started (`live_server(action="start")`), additional network security controls are enforced:

### 1. Token Authentication (`EXCALIDRAW_LIVE_TOKEN`)
Set `EXCALIDRAW_LIVE_TOKEN` to require a shared secret for all live canvas operations:
- **Browser UI (`GET /`)**: The web UI automatically injects the secret into its WebSocket connection (`/ws?token=<token>`).
- **REST API (`POST /api/scene`)**: Mutating requests require the token via:
  - Header: `Authorization: Bearer <token>`
  - Header: `x-auth-token: <token>`
  - Query parameter: `?token=<token>`
  - Unauthenticated mutations return HTTP `401 Unauthorized`.
- **WebSocket Synchronization (`/ws`)**: WebSockets require the token via query parameter or header. Unauthorized attempts are closed with code `1008` (Policy Violation).

### 2. Streamable HTTP Protection & Session Isolation
When running with `--transport streamable-http`:
- **Host & Origin Guard**: Requests are validated by FastMCP's `HostOriginGuardMiddleware` (`host_origin_protection=True` on loopback by default; configurable via `EXCALIDRAW_HTTP_ALLOWED_HOSTS` and `EXCALIDRAW_HTTP_ALLOWED_ORIGINS`), rejecting spoofed `Host` headers (`421`) and unauthorized `Origin` headers (`403`).
- **Optional Bearer Auth (`EXCALIDRAW_HTTP_TOKEN`)**: Set `EXCALIDRAW_HTTP_TOKEN` to require `Authorization: Bearer <token>` or `X-Auth-Token: <token>` on `/mcp` requests (`/health` stays accessible for container probes).
- **Per-Session Canvas Isolation**: Concurrent Streamable HTTP clients are isolated in memory by their `Mcp-Session-Id` header so separate clients cannot clobber each other's active scene.

### 3. Live Canvas Server Security

When the optional browser canvas server is started (`live_server(action="start")`, `EXCALIDRAW_TOOLSET=full`), additional network security controls are enforced:

#### Token Authentication (`EXCALIDRAW_LIVE_TOKEN`)
Set `EXCALIDRAW_LIVE_TOKEN` to require a shared secret for all live canvas operations (`/api/scene`, `/api/screenshot`, and `/ws`):
- **REST API (`GET`/`POST /api/scene`, `GET /api/screenshot`)**: Require token via `Authorization: Bearer <token>`, `X-Auth-Token: <token>`, or `?token=<token>`. Unauthenticated requests return HTTP `401 Unauthorized`.
- **WebSocket Synchronization (`/ws`)**: Requires valid token via header or `?token=`; unauthorized attempts close with code `1008`. WebSocket `update` frames enforce `expected_revision` optimistic concurrency when supplied.

#### Origin Validation
All sensitive live-server endpoints (`GET`/`POST /api/scene`, `GET /api/screenshot`, and `/ws`) validate any present `Origin` header:
- Permitted origins: HTTP/HTTPS on `localhost`, `127.0.0.1`, `::1`, and the server's explicitly bound non-wildcard host.
- `Origin: null`, empty origins, non-HTTP schemes, and cross-site origins are rejected (`403` on HTTP, `1008` on WebSocket).

#### Remote Network Binding Guard (`EXCALIDRAW_ALLOW_REMOTE`)
- By default, binding to any non-loopback address (`0.0.0.0`, `::`, or LAN/public unicast IPs) is blocked.
- Remote binding is permitted only when `EXCALIDRAW_ALLOW_REMOTE` is set to a truthy value (`1`, `true`, `yes`).

---

## Cloud Sharing Encryption (`scene_storage(action="share_url")`)

When publishing scenes to `excalidraw.com`:
- Diagrams are encrypted in memory using client-side 128-bit AES-GCM before transmission.
- The decryption key is embedded solely in the URL fragment (`#json=...`) and is never sent to the remote sharing server.

---

## Reporting a Vulnerability

If you discover a security vulnerability in Excalidraw MCP, please report it via the [GitHub Security Advisory form](https://github.com/Dharshan2208/excalidraw-mcp/security/advisories/new) or see [SECURITY.md](../SECURITY.md).
