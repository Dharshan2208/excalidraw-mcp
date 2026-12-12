"""Regression tests for Phase 2 tool consolidation, schema optimization, and MCP contracts."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastmcp import Client
from pydantic import ValidationError

from excalidraw_mcp.contracts import BatchOperation
from excalidraw_mcp.server import create_server
from excalidraw_mcp.service import SceneService
from excalidraw_mcp.skills import list_skills, read_reference_content, read_skill_content


def _walk_has_null_anyof(node) -> bool:
    if isinstance(node, dict):
        any_of = node.get("anyOf")
        if isinstance(any_of, list) and any(
            isinstance(branch, dict) and branch.get("type") == "null" for branch in any_of
        ):
            return True
        return any(_walk_has_null_anyof(v) for v in node.values())
    if isinstance(node, list):
        return any(_walk_has_null_anyof(item) for item in node)
    return False


class Phase2ToolsetAndSchemaTests(unittest.IsolatedAsyncioTestCase):
    async def test_core_and_full_tool_counts_and_promotions(self):
        core_tools_list = await create_server(toolset="core").list_tools()
        full_tools_list = await create_server(toolset="full").list_tools()
        core_tools = {t.name: t for t in core_tools_list}
        full_tools = {t.name: t for t in full_tools_list}

        self.assertEqual(len(core_tools), 14)
        self.assertEqual(len(full_tools), 18)

        core_compact = json.dumps(
            [t.to_mcp_tool().model_dump(mode="json", by_alias=True, exclude_none=True) for t in core_tools_list],
            separators=(",", ":"),
        )
        full_compact = json.dumps(
            [t.to_mcp_tool().model_dump(mode="json", by_alias=True, exclude_none=True) for t in full_tools_list],
            separators=(",", ":"),
        )
        self.assertLess(len(core_compact), 21_500)
        self.assertLess(len(full_compact), 30_000)

        for promoted in ("scene_storage", "export_diagram"):
            self.assertIn(promoted, core_tools)
            self.assertIn(promoted, full_tools)

        for retired in ("export_png", "export_svg", "export_to_excalidraw_url", "read_diagram_guide"):
            self.assertNotIn(retired, core_tools)
            self.assertNotIn(retired, full_tools)

    async def test_all_tools_have_titles_complete_annotations_descriptions_and_no_null_anyof(self):
        for mode in ("core", "full"):
            srv = create_server(toolset=mode)
            for tool in await srv.list_tools():
                self.assertTrue(tool.title and tool.title.strip(), f"{tool.name} missing title")
                ann = tool.annotations
                self.assertIsNotNone(ann, f"{tool.name} missing annotations")
                for hint in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
                    val = getattr(ann, hint)
                    self.assertIsInstance(val, bool, f"{tool.name}.annotations.{hint} must be bool, got {val!r}")

                schema = tool.parameters or {}
                for prop_name, prop_schema in schema.get("properties", {}).items():
                    desc = prop_schema.get("description")
                    self.assertTrue(
                        isinstance(desc, str) and len(desc.strip()) >= 4,
                        f"{tool.name}.{prop_name} missing schema description: {prop_schema}",
                    )
                self.assertFalse(
                    _walk_has_null_anyof(schema),
                    f"{tool.name} schema still contains nullable anyOf wrapper",
                )

    def test_batch_operation_forbids_unknown_fields_and_allows_arrowheads(self):
        op = BatchOperation(
            action="connect",
            source_id="a",
            target_id="b",
            endArrowhead="diamond",
        )
        self.assertEqual(op.endArrowhead, "diamond")
        with self.assertRaises(ValidationError):
            BatchOperation(action="add_rectangle", unknown_typo_param=123)

    async def test_core_mode_supports_scene_storage_and_export_diagram(self):
        srv = create_server(toolset="core")
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"EXCALIDRAW_SCENE_DIR": td}):
            async with Client(srv, timeout=5) as client:
                c = await client.call_tool(
                    "create_shape",
                    {"type": "rectangle", "x": 0, "y": 0, "w": 120, "h": 60, "label": "Core Export"},
                )
                self.assertFalse(c.is_error)

                sv = await client.call_tool("scene_storage", {"action": "save", "name": "core_doc", "overwrite": True})
                self.assertFalse(sv.is_error)
                self.assertEqual(json.loads(sv.content[0].text)["status"], "saved")

                png_res = await client.call_tool(
                    "export_diagram",
                    {"name": "core_img", "format": "png", "directory": td, "overwrite": True},
                )
                self.assertFalse(png_res.is_error)
                png_data = json.loads(png_res.content[0].text)
                self.assertEqual(png_data["status"], "png exported")
                self.assertTrue(Path(png_data["path"]).is_file())

                svg_res = await client.call_tool(
                    "export_diagram",
                    {"name": "core_vec", "format": "svg", "directory": td, "overwrite": True},
                )
                self.assertFalse(svg_res.is_error)
                svg_data = json.loads(svg_res.content[0].text)
                self.assertEqual(svg_data["status"], "svg exported")
                self.assertTrue(Path(svg_data["path"]).is_file())

    async def test_inspect_scene_truncates_oversized_response(self):
        svc = SceneService()
        ops = [
            {
                "action": "add_rectangle",
                "x": (i % 10) * 150,
                "y": (i // 10) * 100,
                "w": 120,
                "h": 60,
                "label": f"Node {i} " + ("X" * 120),
            }
            for i in range(60)
        ]
        svc.batch_mutate(ops)
        srv = create_server(svc, toolset="core")
        async with Client(srv, timeout=5) as client:
            res = await client.call_tool("inspect_scene", {"mode": "elements", "limit": 200})
            self.assertFalse(res.is_error)
            raw_text = res.content[0].text
            self.assertLessEqual(len(raw_text), 25_000)
            payload = json.loads(raw_text)
            self.assertTrue(payload.get("truncated"))

    async def test_skill_resources_use_uri_templates(self):
        srv = create_server(toolset="core")
        static_uris = {str(r.uri) for r in await srv.list_resources()}
        template_uris = {str(t.uri_template) for t in await srv.list_resource_templates()}

        self.assertIn("exca-mcp://skills/index", static_uris)
        self.assertNotIn("exca-mcp://skills/diagram-planning", static_uris)
        self.assertIn("exca-mcp://skills/{name}", template_uris)
        self.assertIn("exca-mcp://skills/{name}/references/{ref}", template_uris)

        skill_doc = await srv.read_resource("exca-mcp://skills/diagram-planning")
        self.assertIn("Diagram Planning", skill_doc.contents[0].content)

    async def test_skills_and_prompts_sync_with_phase2_tools_and_autofix_enums(self):
        from excalidraw_mcp.skills import get_skills_index

        index_map = {s["name"]: [r["name"] for r in s["references"]] for s in get_skills_index()["skills"]}
        for s_name in list_skills():
            content = read_skill_content(s_name)
            self.assertNotIn("export_png(", content)
            self.assertNotIn("export_svg(", content)
            self.assertNotIn('repair_scope="frames"', content)
            self.assertNotIn('"thorough"', content)
            for ref in index_map.get(s_name, []):
                ref_content = read_reference_content(s_name, ref)
                self.assertNotIn('repair_scope="frames"', ref_content)
                self.assertNotIn('"thorough"', ref_content)

        checklist = read_reference_content("verify-and-editable-handoff", "delivery-checklist")
        self.assertNotIn("export_png", checklist)
        self.assertIn("export_diagram", checklist)
        self.assertNotIn('"frames"', checklist)
        self.assertIn('"containment"', checklist)

        srv = create_server(toolset="core")
        p = await srv.get_prompt("verify_and_export_diagram")
        rendered = await p.render({"output_name": "demo", "directory": "docs"})
        prompt_text = rendered.messages[0].content.text
        self.assertIn("export_diagram", prompt_text)
        self.assertNotIn("export_png(", prompt_text)


if __name__ == "__main__":
    unittest.main()
