"""Regression tests for Phase 3 security hardening, ReDoS fixes, and HTTP session isolation."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from fastmcp import Client
from websockets.exceptions import ConnectionClosedError
from websockets.sync.client import connect as ws_connect

from excalidraw_mcp.errors import SceneError
from excalidraw_mcp.importer import parse_scene_payload
from excalidraw_mcp.live_server import LiveCanvasServer
from excalidraw_mcp.obsidian import parse_obsidian_markdown, serialize_obsidian_markdown
from excalidraw_mcp.server import create_server
from excalidraw_mcp.service import SceneService
from excalidraw_mcp.svg_renderer import render_scene_svg


class Phase3LiveServerSecurityTests(unittest.TestCase):
    def setUp(self):
        self.svc = SceneService()

    def test_allow_remote_rejects_false_and_non_loopback_unicast_hosts(self):
        for env_val in ("", "false", "0", "no"):
            with patch.dict(os.environ, {"EXCALIDRAW_ALLOW_REMOTE": env_val}, clear=False):
                with self.assertRaises(SceneError):
                    LiveCanvasServer(self.svc, host="0.0.0.0", port=0)
                with self.assertRaises(SceneError):
                    LiveCanvasServer(self.svc, host="192.168.1.50", port=0)
                srv = LiveCanvasServer(self.svc, host="127.0.0.1", port=0)
                with self.assertRaises(SceneError):
                    srv.start(host="10.0.0.5", port=0)

        with patch.dict(os.environ, {"EXCALIDRAW_ALLOW_REMOTE": "true"}, clear=False):
            srv = LiveCanvasServer(self.svc, host="0.0.0.0", port=0)
            self.assertEqual(srv.host, "0.0.0.0")

    def test_origin_null_and_cross_origin_get_rejected(self):
        srv = LiveCanvasServer(self.svc, host="127.0.0.1", port=0)
        try:
            res = srv.start(port=0)
            base = res["url"]

            for bad_origin in ("null", "", "https://evil.example"):
                r_get = httpx.get(f"{base}/api/scene", headers={"Origin": bad_origin}, timeout=2.0)
                self.assertEqual(r_get.status_code, 403, f"GET /api/scene allowed Origin={bad_origin!r}")

                r_shot = httpx.get(f"{base}/api/screenshot", headers={"Origin": bad_origin}, timeout=2.0)
                self.assertEqual(r_shot.status_code, 403, f"GET /api/screenshot allowed Origin={bad_origin!r}")

                r_post = httpx.post(
                    f"{base}/api/scene",
                    json={"type": "excalidraw", "elements": []},
                    headers={"Origin": bad_origin},
                    timeout=2.0,
                )
                self.assertEqual(r_post.status_code, 403, f"POST /api/scene allowed Origin={bad_origin!r}")

            ws_url = f"ws://127.0.0.1:{res['port']}/ws"
            with self.assertRaises((ConnectionClosedError, Exception)):
                with ws_connect(ws_url, additional_headers={"Origin": "null"}, open_timeout=2.0) as ws:
                    ws.recv(timeout=2.0)
        finally:
            srv.stop()

    def test_screenshot_rejects_invalid_scale_and_padding(self):
        srv = LiveCanvasServer(self.svc, host="127.0.0.1", port=0)
        try:
            res = srv.start(port=0)
            base = res["url"]
            for query in ("scale=99", "scale=0", "scale=nan", "padding=-5", "padding=999"):
                r = httpx.get(f"{base}/api/screenshot?{query}", timeout=2.0)
                self.assertEqual(r.status_code, 400, f"Expected 400 for {query}, got {r.status_code}")
        finally:
            srv.stop()

    def test_websocket_update_enforces_expected_revision(self):
        self.svc.add_shape("rectangle", 0, 0, 100, 60, label="Keep")
        initial_rev = self.svc.state.revision
        srv = LiveCanvasServer(self.svc, host="127.0.0.1", port=0)
        try:
            res = srv.start(port=0)
            ws_url = f"ws://127.0.0.1:{res['port']}/ws"
            with ws_connect(ws_url, open_timeout=2.0) as ws:
                _ = json.loads(ws.recv(timeout=2.0))
                ws.send(
                    json.dumps(
                        {
                            "type": "update",
                            "expected_revision": initial_rev + 999,
                            "scene": {"type": "excalidraw", "version": 2, "elements": []},
                        }
                    )
                )
                reply = json.loads(ws.recv(timeout=2.0))
                self.assertEqual(reply["type"], "error")
                self.assertEqual(self.svc.state.revision, initial_rev)
                self.assertEqual(len(self.svc.state.all()), 2)
        finally:
            srv.stop()


class Phase3HttpIsolationAndAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_streamable_http_isolates_sessions_enforces_host_origin_and_optional_token(self):
        srv = create_server(toolset="core")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        port = sock.getsockname()[1]

        with patch.dict(os.environ, {"EXCALIDRAW_HTTP_TOKEN": "topsecret-http"}):
            app = srv.http_app(transport="streamable-http")
            us = uvicorn.Server(uvicorn.Config(app, log_level="error"))
            task = asyncio.create_task(us.serve(sockets=[sock]))
            await asyncio.sleep(0.3)

            base = f"http://127.0.0.1:{port}"
            try:
                async with httpx.AsyncClient() as hc:
                    # Spoofed Host rejected
                    r_host = await hc.post(
                        f"{base}/mcp",
                        headers={"Host": "attacker.example", "Authorization": "Bearer topsecret-http"},
                        json={},
                    )
                    self.assertIn(r_host.status_code, (403, 421))

                    # Cross-origin rejected
                    r_orig = await hc.post(
                        f"{base}/mcp",
                        headers={"Origin": "https://attacker.example", "Authorization": "Bearer topsecret-http"},
                        json={},
                    )
                    self.assertEqual(r_orig.status_code, 403)

                    # Missing/wrong token rejected with 401
                    r_noauth = await hc.post(f"{base}/mcp", json={})
                    self.assertEqual(r_noauth.status_code, 401)
                    r_badauth = await hc.post(f"{base}/mcp", headers={"Authorization": "Bearer wrong"}, json={})
                    self.assertEqual(r_badauth.status_code, 401)

                    # Health stays accessible
                    r_health = await hc.get(f"{base}/health")
                    self.assertEqual(r_health.status_code, 200)

                # Two concurrent MCP HTTP clients get isolated scenes
                from fastmcp.client.transports import StreamableHttpTransport

                t1 = StreamableHttpTransport(f"{base}/mcp", headers={"Authorization": "Bearer topsecret-http"})
                t2 = StreamableHttpTransport(f"{base}/mcp", headers={"Authorization": "Bearer topsecret-http"})
                async with Client(t1, timeout=5) as c1, Client(t2, timeout=5) as c2:
                    await c1.call_tool(
                        "create_shape",
                        {"type": "rectangle", "x": 0, "y": 0, "w": 120, "h": 60, "label": "ClientOneOnly"},
                    )
                    s1 = json.loads((await c1.call_tool("inspect_scene", {"mode": "summary"})).content[0].text)
                    s2 = json.loads((await c2.call_tool("inspect_scene", {"mode": "summary"})).content[0].text)
                    self.assertEqual(s1["element_count"], 2)
                    self.assertEqual(s2["element_count"], 0)
            finally:
                us.should_exit = True
                try:
                    await asyncio.wait_for(task, timeout=3.0)
                except Exception:
                    pass


class Phase3ExportAndParserSecurityTests(unittest.TestCase):
    def test_exports_reject_dangling_symlinks_and_enforce_max_export_bytes(self):
        svc = SceneService()
        for i in range(6):
            svc.add_shape("rectangle", i * 180, 0, 140, 80, label=f"ExportTest {i} Detail")

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            for name, ext, fn in (
                ("d_png", ".png", lambda: svc.export_png("d_png", directory=td, overwrite=True)),
                ("d_svg", ".svg", lambda: svc.export_svg("d_svg", directory=td, overwrite=True)),
                ("d_md", ".excalidraw.md", lambda: svc.export_obsidian("d_md", directory=td, overwrite=True)),
            ):
                link_path = td_path / f"{name}{ext}"
                link_path.symlink_to(td_path / "does_not_exist_target")
                self.assertFalse(link_path.exists())
                self.assertTrue(os.path.lexists(link_path))
                with self.assertRaisesRegex(SceneError, "not a regular file"):
                    fn()

            with patch.dict(os.environ, {"EXCALIDRAW_MAX_EXPORT_BYTES": "1024"}):
                with self.assertRaisesRegex(SceneError, "exceeds maximum export size"):
                    svc.export_png("too_big", directory=td, scale=2.0, overwrite=True)
                with self.assertRaisesRegex(SceneError, "exceeds maximum export size"):
                    svc.export_svg("too_big", directory=td, overwrite=True)
                with self.assertRaisesRegex(SceneError, "exceeds maximum export size"):
                    svc.export_obsidian("too_big", directory=td, overwrite=True)

    def test_obsidian_percent_escaping_and_linear_parser_performance(self):
        doc = {
            "type": "excalidraw",
            "version": 2,
            "elements": [{"id": "t1", "type": "text", "x": 0, "y": 0, "text": "test%%%%breakout"}],
            "appState": {},
        }
        md = serialize_obsidian_markdown(doc)
        text_section = md.split("# Drawing")[0]
        # Only delimiter lines should contain %%, never the escaped text line
        text_lines = [ln for ln in text_section.splitlines() if "breakout" in ln]
        self.assertEqual(len(text_lines), 1)
        self.assertNotIn("%%", text_lines[0])

        # ReDoS stress: 1MB unclosed fence should fail fast in O(N), never backtrack
        bad_payload = "# Excalidraw Data\n## Drawing\n```json\n" + ("{" * 300_000) + "\n"
        t0 = time.monotonic()
        with self.assertRaises(ValueError):
            parse_obsidian_markdown(bad_payload)
        with self.assertRaises(SceneError):
            parse_scene_payload(bad_payload)
        self.assertLess(time.monotonic() - t0, 1.0)

    def test_svg_renderer_clamps_extreme_dimensions(self):
        doc = {
            "type": "excalidraw",
            "version": 2,
            "elements": [
                {"id": "a", "type": "rectangle", "x": 0, "y": 0, "width": 100, "height": 100},
                {"id": "b", "type": "rectangle", "x": 95000, "y": 95000, "width": 100, "height": 100},
            ],
            "appState": {},
        }
        svg_str, w, h = render_scene_svg(doc, padding=40)
        self.assertLessEqual(w, 16384.0)
        self.assertLessEqual(h, 16384.0)
        self.assertIn("viewBox=", svg_str)


if __name__ == "__main__":
    unittest.main()
