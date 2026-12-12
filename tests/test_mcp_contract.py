import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from excalidraw_mcp.service import SceneService
from fastmcp import Client
from excalidraw_mcp.server import create_server


class MCPContractTests(unittest.TestCase):
    @staticmethod
    def metadata(server):
        return {tool.name: tool for tool in asyncio.run(server.list_tools())}

    def test_tools_have_constraints_outputs_and_behavior_annotations(self):
        tools = self.metadata(create_server(toolset="full"))
        # Output schemas stripped from tools/list to reduce client schema footprint
        self.assertTrue(all(tool.output_schema is None for tool in tools.values()))
        width = tools["create_shape"].parameters["properties"]["w"]
        self.assertEqual((width["exclusiveMinimum"], width["maximum"]), (0, 100000))
        self.assertEqual(
            tools["create_shape"].parameters["properties"]["fillStyle"]["enum"],
            ["solid", "hachure", "cross-hatch", "zigzag"],
        )
        self.assertTrue(tools["inspect_scene"].annotations.readOnlyHint)
        self.assertFalse(tools["inspect_scene"].annotations.openWorldHint)
        self.assertTrue(tools["clear"].annotations.destructiveHint)
        self.assertTrue(tools["scene_storage"].annotations.destructiveHint)
        self.assertTrue(tools["scene_storage"].annotations.openWorldHint)
        self.assertFalse(tools["manage_element_state"].annotations.idempotentHint)
        self.assertFalse(tools["update_element"].annotations.destructiveHint)
        self.assertFalse(tools["set_viewport"].annotations.destructiveHint)
        self.assertFalse(tools["export_diagram"].annotations.openWorldHint)
        self.assertTrue(tools["export_diagram"].annotations.idempotentHint)
        self.assertTrue(tools["generate_diagram"].annotations.destructiveHint)
        self.assertTrue(all(tool.run_in_thread for tool in tools.values()))

    def test_graph_schema_rejects_unknown_fields_and_has_enums(self):
        schema = self.metadata(create_server(toolset="full"))["generate_diagram"].parameters
        nodes_schema = schema["properties"]["nodes"]
        node_definition = nodes_schema["anyOf"][0]["items"] if "anyOf" in nodes_schema else nodes_schema["items"]
        self.assertFalse(node_definition["additionalProperties"])
        self.assertEqual(
            node_definition["properties"]["shape"]["enum"],
            ["rectangle", "ellipse", "diamond"],
        )
        self.assertEqual(
            schema["properties"]["layout"]["enum"],
            ["layered", "horizontal", "vertical"],
        )

    def test_missing_targets_are_tool_errors_at_adapter_boundary(self):
        tools = {
            tool.name: tool.fn for tool in asyncio.run(create_server().list_tools())
        }
        from fastmcp.exceptions import ToolError

        with self.assertRaises(ToolError):
            tools["inspect_scene"](mode="element", element_id="missing")
        with self.assertRaises(ToolError):
            tools["delete"]("missing")

    def test_saved_scene_resource_template_reads_without_loading(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"EXCALIDRAW_SCENE_DIR": directory}),
        ):
            service = SceneService()
            service.add_text(0, 0, "saved")
            service.save("example")
            service.clear()
            server = create_server(service)
            templates = asyncio.run(server.list_resource_templates())
            template_uris = {str(item.uri_template) for item in templates}
            self.assertEqual(
                template_uris,
                {
                    "excalidraw://scenes/{name}.excalidraw",
                    "excalidraw://guide/{topic}",
                    "exca-mcp://skills/{name}",
                    "exca-mcp://skills/{name}/references/{ref}",
                },
            )
            provider = next(t for t in templates if str(t.uri_template) == "excalidraw://scenes/{name}.excalidraw")
            result = asyncio.run(provider.read({"name": "example"}))
            text = (
                result
                if isinstance(result, str)
                else (result.content if hasattr(result, "content") else result.text)
            )
            self.assertEqual(json.loads(text)["elements"][0]["text"], "saved")
            self.assertEqual(service.state.all(), [])


class MCPExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_protocol_calls_return_structured_success_and_errors(self):
        async with Client(create_server(toolset="full"), timeout=5) as client:
            created = await client.call_tool(
                "create_shape",
                {
                    "type": "rectangle",
                    "x": 0,
                    "y": 0,
                    "w": 100,
                    "h": 80,
                    "label": "API",
                },
            )
            inspected = await client.call_tool("inspect_scene", {"mode": "elements"})
            invalid = await client.call_tool(
                "create_shape",
                {
                    "type": "rectangle",
                    "x": 0,
                    "y": 0,
                    "w": -1,
                    "h": 80,
                },
                raise_on_error=False,
            )
            missing = await client.call_tool(
                "delete",
                {
                    "element_id": "missing",
                },
                raise_on_error=False,
            )
            graph = await client.call_tool(
                "generate_diagram",
                {
                    "format": "graph",
                    "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
                    "edges": [{"id": "a-to-b", "source": "a", "target": "b"}],
                },
            )
        self.assertFalse(created.is_error)
        self.assertEqual(json.loads(inspected.content[0].text)["total"], 2)
        self.assertTrue(invalid.is_error)
        self.assertTrue(missing.is_error)
        self.assertEqual(json.loads(graph.content[0].text)["node_map"].keys(), {"a", "b"})


    async def test_active_scene_resource(self):
        """Active scene can be read directly via excalidraw://active/scene.json and excalidraw://active."""
        service = SceneService()
        service.add_shape("rectangle", 10, 20, 100, 50, label="Resource Box")
        server = create_server(service)

        # 1. Read excalidraw://active/scene.json
        res_json = await server.read_resource("excalidraw://active/scene.json")
        self.assertTrue(len(res_json.contents) > 0)
        data_json = json.loads(res_json.contents[0].content)
        self.assertEqual(data_json["type"], "excalidraw")
        self.assertEqual(data_json["version"], 2)
        texts = [el for el in data_json["elements"] if el["type"] == "text"]
        self.assertEqual(texts[0]["text"], "Resource Box")

        # 2. Read excalidraw://active alias
        res_alias = await server.read_resource("excalidraw://active")
        self.assertTrue(len(res_alias.contents) > 0)
        data_alias = json.loads(res_alias.contents[0].content)
        self.assertEqual(data_alias["type"], "excalidraw")

    async def test_auto_fix_layout_progress_reporting(self):
        """auto_fix_layout executes cleanly with FastMCP Context progress reporting."""
        service = SceneService()
        service.add_shape("rectangle", 0, 0, 100, 100, label="Box 1")
        service.add_shape("rectangle", 20, 20, 100, 100, label="Box 2")  # Overlapping
        server = create_server(service)

        progress_calls = []

        class MockContext:
            async def report_progress(self, progress: float, total: float | None = None, message: str | None = None):
                progress_calls.append((progress, total, message))

        # Test tool handler with MockContext directly inside AnyIO worker thread
        import anyio
        tool = await server.get_tool("auto_fix_layout")
        tool_fn = tool.fn
        await anyio.to_thread.run_sync(lambda: tool_fn(dry_run=False, repair_scope="all", ctx=MockContext()))
        self.assertGreaterEqual(len(progress_calls), 5)
        self.assertEqual(progress_calls[0][0], 1)
        self.assertEqual(progress_calls[-1][0], 5)

        async with Client(server) as client:
            res = await client.call_tool("auto_fix_layout", {"dry_run": False, "repair_scope": "all"})
            self.assertFalse(res.is_error)
            data = json.loads(res.content[0].text)
            self.assertIn("status", data)
            self.assertIn("applied_change_count", data)

    async def test_generate_diagram_progress_reporting(self):
        """generate_diagram executes cleanly with FastMCP Context progress reporting (P-030)."""
        service = SceneService()
        server = create_server(service, toolset="full")

        progress_calls = []
        info_calls = []

        class MockContext:
            async def report_progress(self, progress: float, total: float | None = None):
                progress_calls.append((progress, total))

            async def info(self, message: str):
                info_calls.append(message)

        import anyio
        tool = await server.get_tool("generate_diagram")
        tool_fn = tool.fn
        await anyio.to_thread.run_sync(
            lambda: tool_fn(
                format="mermaid",
                mermaid_code="graph TD\nA --> B",
                ctx=MockContext(),
            )
        )
        self.assertGreaterEqual(len(progress_calls), 2)
        self.assertEqual(progress_calls[-1][0], 100)
        self.assertGreaterEqual(len(info_calls), 2)

        async with Client(server) as client:
            res = await client.call_tool("generate_diagram", {"format": "mermaid", "mermaid_code": "graph TD\nStart --> End"})
            self.assertFalse(res.is_error)
            data = json.loads(res.content[0].text)
            self.assertEqual(data["status"], "graph drawn")
            self.assertEqual(data["nodes"], 2)

    async def test_update_element_is_atomic_on_error_and_single_undo(self):
        service = SceneService()
        server = create_server(service, toolset="core")
        created = service.add_shape("rectangle", 10, 20, 100, 80, label="Old")
        eid = created["rectangle_id"]
        rev_before = service.state.revision

        async with Client(server) as client:
            res = await client.call_tool(
                "update_element",
                {
                    "element_id": eid,
                    "x": 200,
                    "y": 300,
                    "width": 250,
                    "height": 150,
                    "frame_id": "nonexistent",
                },
                raise_on_error=False,
            )
            self.assertTrue(res.is_error)
            self.assertEqual(service.state.revision, rev_before)
            el = service.state.get(eid)
            self.assertEqual((el["x"], el["y"], el["width"], el["height"]), (10, 20, 100, 80))

            ok_res = await client.call_tool(
                "update_element",
                {"element_id": eid, "x": 200, "y": 300, "width": 250, "height": 150, "label": "New"},
            )
            self.assertFalse(ok_res.is_error)
            self.assertEqual(service.state.revision, rev_before + 1)

    async def test_generate_diagram_forwards_styles_and_connector_rejects_mixed_modes(self):
        service = SceneService()
        server = create_server(service, toolset="full")
        async with Client(server) as client:
            res = await client.call_tool(
                "generate_diagram",
                {
                    "format": "graph",
                    "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
                    "edges": [{"source": "a", "target": "b"}],
                    "strokeColor": "#1971c2",
                    "backgroundColor": "#e7f5ff",
                },
            )
            self.assertFalse(res.is_error)
            data = json.loads(res.content[0].text)
            a_el = service.state.get(data["node_map"]["a"]["element_id"])
            self.assertEqual(a_el["strokeColor"], "#1971c2")
            self.assertEqual(a_el["backgroundColor"], "#e7f5ff")

            mixed = await client.call_tool(
                "create_connector",
                {
                    "source_id": data["node_map"]["a"]["element_id"],
                    "target_id": data["node_map"]["b"]["element_id"],
                    "x": 0,
                    "y": 0,
                    "x2": 100,
                    "y2": 100,
                },
                raise_on_error=False,
            )
            self.assertTrue(mixed.is_error)


if __name__ == "__main__":
    unittest.main()
