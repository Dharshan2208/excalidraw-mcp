"""Regression tests for Phase 1 runtime bugfixes, CLI configs, and skills overhaul."""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from excalidraw_mcp.config_printer import get_client_config, list_supported_clients
from excalidraw_mcp.design_guide import get_diagram_guide
from excalidraw_mcp.installer import (
    _build_claude_skill_content,
    run_install_skills_cli,
)
from excalidraw_mcp.server import create_server
from excalidraw_mcp.service import SceneService
from excalidraw_mcp.skills import (
    get_skills_index,
    list_skills,
    read_reference_content,
    read_skill_content,
)


def _find_tool(server, name: str):
    return server._tool_manager._tools[name] if hasattr(server, "_tool_manager") else None


class Phase1BatchMutateTests(unittest.TestCase):
    def setUp(self):
        self.svc = SceneService()

    def test_batch_update_element_applies_position_size_and_routing_mode(self):
        a = self.svc.add_shape("rectangle", 10, 20, 120, 60, label="A")["rectangle_id"]
        b = self.svc.add_shape("rectangle", 300, 20, 120, 60, label="B")["rectangle_id"]
        arrow_id = self.svc.connect(a, b, elbowed=False)["arrow_id"]

        res = self.svc.batch_mutate(
            [
                {
                    "action": "update_element",
                    "element_id": a,
                    "x": 50,
                    "y": 140,
                    "width": 200,
                    "height": 90,
                },
                {
                    "action": "update_element",
                    "element_id": arrow_id,
                    "routing_mode": "orthogonal",
                },
            ]
        )
        self.assertEqual(res["operations_executed"], 2)

        el_a = self.svc.get_element(a)["element"]
        self.assertEqual((el_a["x"], el_a["y"]), (50, 140))
        self.assertEqual((el_a["width"], el_a["height"]), (200, 90))

        arr = self.svc.get_element(arrow_id)["element"]
        self.assertTrue(arr["elbowed"])
        self.assertEqual((arr.get("customData") or {}).get("routing_mode"), "orthogonal")

    def test_batch_connect_default_auto_routes_around_obstacle(self):
        batch_res = self.svc.batch_mutate(
            [
                {"action": "add_rectangle", "client_id": "a", "x": 0, "y": 100, "w": 120, "h": 60, "label": "A"},
                {"action": "add_rectangle", "client_id": "obs", "x": 210, "y": 70, "w": 120, "h": 120, "label": "Obstacle"},
                {"action": "add_rectangle", "client_id": "b", "x": 420, "y": 100, "w": 120, "h": 60, "label": "B"},
                {"action": "connect", "client_id": "arr", "source_id": "client:a", "target_id": "client:b"},
            ]
        )
        arr_id = batch_res["ref_map"]["arr"]
        arr = self.svc.get_element(arr_id)["element"]
        self.assertTrue(arr["elbowed"])
        self.assertGreater(len(arr["points"]), 2)

    def test_batch_connect_elbowed_false_forces_straight(self):
        batch_res = self.svc.batch_mutate(
            [
                {"action": "add_rectangle", "client_id": "a", "x": 0, "y": 100, "w": 120, "h": 60, "label": "A"},
                {"action": "add_rectangle", "client_id": "obs", "x": 210, "y": 70, "w": 120, "h": 120, "label": "Obstacle"},
                {"action": "add_rectangle", "client_id": "b", "x": 420, "y": 100, "w": 120, "h": 60, "label": "B"},
                {"action": "connect", "client_id": "arr", "source_id": "client:a", "target_id": "client:b", "elbowed": False},
            ]
        )
        arr_id = batch_res["ref_map"]["arr"]
        arr = self.svc.get_element(arr_id)["element"]
        self.assertFalse(arr["elbowed"])
        self.assertEqual(len(arr["points"]), 2)

    def test_batch_move_frame_does_not_corrupt_cross_frame_arrow(self):
        inner = self.svc.add_shape("rectangle", 40, 40, 100, 60, label="In")["rectangle_id"]
        outer = self.svc.add_shape("rectangle", 400, 40, 100, 60, label="Out")["rectangle_id"]
        frm = self.svc.add_frame("Box", 20, 20, 160, 120, element_ids=[inner])["frame_id"]
        arr_id = self.svc.connect(inner, outer, elbowed=True)["arrow_id"]

        self.svc.batch_mutate([{"action": "move", "element_id": frm, "x": 20, "y": 220}])

        el_inner = self.svc.get_element(inner)["element"]
        arr = self.svc.get_element(arr_id)["element"]
        # Start of connector should stay anchored near moved inner box (y ~ 240..300),
        # while end of connector must remain anchored on outer box (x=400, y=40..100).
        end_x = arr["x"] + arr["points"][-1][0]
        end_y = arr["y"] + arr["points"][-1][1]
        self.assertEqual(el_inner["y"], 240)
        self.assertGreaterEqual(arr["y"], 200)
        self.assertGreaterEqual(end_x, 399)
        self.assertLessEqual(end_y, 101)


class Phase1PaginationAndResourceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.svc = SceneService()
        self.server = create_server(toolset="core")

    def test_find_elements_and_get_scene_pagination(self):
        for i in range(5):
            self.svc.add_shape("rectangle", i * 160, 0, 120, 60, label=f"Box {i}")

        page1 = self.svc.find_elements(type="rectangle", offset=0, limit=2)
        self.assertEqual(page1["total"], 5)
        self.assertEqual(page1["offset"], 0)
        self.assertEqual(page1["limit"], 2)
        self.assertTrue(page1["has_more"])
        self.assertEqual(page1["next_offset"], 2)
        self.assertEqual(len(page1["matches"]), 2)

        page2 = self.svc.find_elements(type="rectangle", offset=2, limit=2)
        self.assertEqual([m["label"] for m in page2["matches"]], ["Box 2", "Box 3"])
        self.assertEqual(page2["next_offset"], 4)

        page3 = self.svc.find_elements(type="rectangle", offset=4, limit=2)
        self.assertFalse(page3["has_more"])
        self.assertIsNone(page3["next_offset"])

        scene_page = self.svc.get_scene(offset=0, limit=3)
        self.assertEqual(scene_page["next_offset"], 3)
        scene_last = self.svc.get_scene(offset=8, limit=5)
        self.assertFalse(scene_last["has_more"])
        self.assertIsNone(scene_last["next_offset"])

    async def test_inspect_scene_find_passes_offset(self):
        res = await self.server.call_tool(
            "batch_mutate",
            {
                "operations": [
                    {"action": "add_rectangle", "x": 0, "y": 0, "w": 120, "h": 60, "label": "N0"},
                    {"action": "add_rectangle", "x": 200, "y": 0, "w": 120, "h": 60, "label": "N1"},
                    {"action": "add_rectangle", "x": 400, "y": 0, "w": 120, "h": 60, "label": "N2"},
                ]
            },
        )
        self.assertTrue(res.content)
        out = await self.server.call_tool(
            "inspect_scene",
            {"mode": "find", "type": "rectangle", "offset": 1, "limit": 1},
        )
        data = json.loads(out.content[0].text)
        self.assertEqual(data["offset"], 1)
        self.assertEqual(data["next_offset"], 2)
        self.assertEqual(len(data["matches"]), 1)
        self.assertEqual(data["matches"][0]["label"], "N1")

    async def test_guide_and_fonts_resources_preserve_content(self):
        colors_res = await self.server.read_resource("excalidraw://guide/colors")
        colors_md = colors_res.contents[0].content
        self.assertIn("palette", colors_md.lower())
        self.assertIn("#e7f5ff", colors_md.lower())

        typo_res = await self.server.read_resource("excalidraw://guide/typography")
        typo_md = typo_res.contents[0].content
        self.assertIn("font_scale", typo_md.lower())

        read_res = await self.server.read_resource("excalidraw://guide/readability")
        read_md = read_res.contents[0].content
        self.assertIn("anti_patterns", read_md.lower())

        fonts_via_svc = self.svc.get_resource(uri="excalidraw://fonts")
        self.assertEqual(fonts_via_svc["resource_type"], "fonts")
        self.assertIn("fonts", fonts_via_svc)

        guide_via_svc = self.svc.get_resource(uri="excalidraw://guide/colors")
        self.assertEqual(guide_via_svc["resource_type"], "guide")
        self.assertIn("guide", guide_via_svc)

    async def test_capabilities_core_does_not_claim_full_generators(self):
        cap_res = await self.server.read_resource("excalidraw://capabilities")
        cap = json.loads(cap_res.contents[0].content)
        self.assertEqual(cap["active_toolset"], "core")
        self.assertEqual(cap["capabilities"]["generators"], [])

    def test_design_guide_uses_current_tool_names(self):
        all_guides = json.dumps(get_diagram_guide())
        self.assertNotIn("`connect`", all_guides)
        self.assertNotIn("`group_elements`", all_guides)
        self.assertIn("create_connector", all_guides)
        self.assertIn("manage_element_state", all_guides)


class Phase1ConfigAndSkillsTests(unittest.IsolatedAsyncioTestCase):
    def test_config_printer_supports_claude_alias_and_codex(self):
        self.assertIn("codex", list_supported_clients())
        claude_cfg = get_client_config("claude")
        self.assertIn("claude mcp add", claude_cfg)
        codex_cfg = get_client_config("codex", full=True)
        self.assertIn("[mcp_servers.excalidraw]", codex_cfg)
        self.assertIn("EXCALIDRAW_TOOLSET", codex_cfg)

    def test_skills_inventory_retired_workflow_and_no_stale_refs(self):
        skills = list_skills()
        self.assertEqual(
            skills,
            [
                "architecture-diagrams",
                "diagram-planning",
                "flowcharts-and-processes",
                "human-style-and-polish",
                "verify-and-editable-handoff",
            ],
        )
        index = get_skills_index()
        self.assertEqual(index["total_skills"], 5)

        forbidden_patterns = [
            re.compile(r"fontFamily\s*="),
            re.compile(r'repair_scope\s*=\s*["\']routing["\']'),
            re.compile(r'aggressiveness\s*=\s*["\']conservative["\']'),
            re.compile(r"allow_overlap"),
            re.compile(r"/home/chifuyu"),
            re.compile(r"`connect\("),
            re.compile(r"group_elements"),
        ]
        for s_name in skills:
            content = read_skill_content(s_name)
            self.assertLessEqual(len(content.splitlines()), 250, f"{s_name}/SKILL.md exceeds 250 lines")
            for pat in forbidden_patterns:
                self.assertIsNone(pat.search(content), f"{s_name}/SKILL.md matched forbidden pattern {pat.pattern}")
            meta_refs = [r["name"] for r in next(x for x in index["skills"] if x["name"] == s_name)["references"]]
            for ref in meta_refs:
                ref_content = read_reference_content(s_name, ref)
                for pat in forbidden_patterns:
                    self.assertIsNone(pat.search(ref_content), f"{s_name}/references/{ref}.md matched {pat.pattern}")

    async def test_mcp_prompts_use_accurate_parameters(self):
        server = create_server(toolset="core")
        p = await server.get_prompt("create_architecture_diagram")
        rendered = await p.render({"system_description": "auth svc"})
        text = rendered.messages[0].content.text
        self.assertNotIn("width=w, height=h", text)
        self.assertIn("w=", text)

        p2 = await server.get_prompt("edit_existing_diagram")
        rendered2 = await p2.render({"instructions": "move api box"})
        self.assertNotIn("exca-mcp://skills/excalidraw-workflow", rendered2.messages[0].content.text)

    def test_claude_unified_skill_and_new_cli_targets(self):
        unified = _build_claude_skill_content()
        self.assertLessEqual(len(unified.splitlines()), 350)
        self.assertIn("create_shape", unified)
        self.assertIn("create_connector", unified)
        self.assertIn("auto_fix_layout", unified)
        self.assertIn("references/entry-tool-decision-tree.md", unified)
        self.assertIn("references/architecture-patterns.md", unified)
        self.assertIn("references/flowchart-patterns.md", unified)
        self.assertIn("references/palette-catalog.md", unified)
        self.assertIn("references/delivery-checklist.md", unified)

        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            with patch("pathlib.Path.home", return_value=home), patch.dict(os.environ, {}, clear=True):
                self.assertEqual(run_install_skills_cli(["--codex"]), 0)
                self.assertTrue((home / ".codex" / "skills" / "diagram-planning" / "SKILL.md").is_file())

                self.assertEqual(run_install_skills_cli(["--opencode"]), 0)
                self.assertTrue((home / ".config" / "opencode" / "skills" / "architecture-diagrams" / "SKILL.md").is_file())

                self.assertEqual(run_install_skills_cli(["--agents"]), 0)
                self.assertTrue((home / ".agents" / "skills" / "flowcharts-and-processes" / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
