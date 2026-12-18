"""Regression tests for Phase 4 packaging, release CI, docs parity, and eval harnesses."""

import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from excalidraw_mcp.server import create_server
from excalidraw_mcp.service import SceneService

REPO_ROOT = Path(__file__).resolve().parent.parent


class Phase4PackagingAndCITests(unittest.TestCase):
    def test_dead_manifest_in_removed(self):
        self.assertFalse((REPO_ROOT / "MANIFEST.in").exists())

    def test_release_workflow_aligned_with_ci(self):
        release_yml = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn("ruff check", release_yml)
        self.assertIn("mypy", release_yml)
        self.assertIn("pytest", release_yml)
        self.assertIn("uv lock --check", release_yml)
        for py_ver in ("3.12", "3.13", "3.14"):
            self.assertIn(py_ver, release_yml)
        self.assertIn("pyproject.toml", release_yml)
        self.assertIn("softprops/action-gh-release@v2", release_yml)
        self.assertIn("contents: write", release_yml)
        self.assertIn("files: dist/*", release_yml)

    def test_mcp_and_server_manifests_consistent(self):
        mcp_json = json.loads((REPO_ROOT / "mcp.json").read_text(encoding="utf-8"))
        exca_cfg = mcp_json["mcpServers"]["excalidraw"]
        self.assertEqual(exca_cfg["command"], "uvx")
        self.assertEqual(exca_cfg["args"], ["excalimcp"])

        server_json = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
        pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn(f'version = "{server_json["version"]}"', pyproject)
        pkg = server_json["packages"][0]
        env_names = {entry["name"] for entry in pkg.get("environmentVariables", [])}
        self.assertIn("EXCALIDRAW_TOOLSET", env_names)

    def test_docs_and_readme_reflect_current_tools_and_skills(self):
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("| **`core`** *(default)* | **14**", readme)
        self.assertIn("| **`full`** | **18**", readme)
        self.assertIn("export_diagram", readme)
        self.assertIn("EXCALIDRAW_HTTP_TOKEN", readme)
        self.assertNotIn("~3,133", readme)
        self.assertNotIn("~5,628", readme)
        self.assertNotIn("551 unit & integration tests", readme)
        self.assertNotIn("packages 6", readme.lower())
        self.assertIn("5 agent skills", readme.lower())
        self.assertNotIn("read_diagram_guide", readme)
        self.assertNotIn("export_to_excalidraw_url", readme)

        skills_doc = (REPO_ROOT / "docs" / "skills.md").read_text(encoding="utf-8")
        self.assertIn("five", skills_doc.lower())
        self.assertNotIn("excalidraw-workflow", skills_doc)
        self.assertIn("exca-mcp://skills/{name}", skills_doc)
        for flag in ("--claude", "--cursor", "--windsurf", "--codex", "--opencode", "--agents", "--agy"):
            self.assertIn(flag, skills_doc)

        arch_doc = (REPO_ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
        self.assertIn("14 curated tools", arch_doc)
        self.assertIn("18 tools", arch_doc)
        self.assertIn("images/before_autofix.png", arch_doc)
        self.assertIn("images/after_autofix.png", arch_doc)
        self.assertNotIn("12 curated tools", arch_doc)
        self.assertNotIn("21 tools", arch_doc)
        self.assertNotIn("auto-fix-layout.md", arch_doc)

        tools_doc = (REPO_ROOT / "docs" / "tools.md").read_text(encoding="utf-8")
        self.assertIn("## 6. End-to-End Workflows", tools_doc)
        self.assertIn('format="graph"', tools_doc)
        self.assertNotIn("migration_v030.md", tools_doc)

        for obsolete_doc in (
            "docs/ROUTING_DESIGN.md",
            "docs/migration_v030.md",
            "docs/improvement-plan.md",
            "docs/graph-generation.md",
            "docs/features.md",
            "docs/auto-fix-layout.md",
        ):
            self.assertFalse((REPO_ROOT / obsolete_doc).exists(), f"Obsolete doc still exists: {obsolete_doc}")
            self.assertNotIn(obsolete_doc, readme, f"README still links removed doc: {obsolete_doc}")


class Phase4EvalHarnessTests(unittest.TestCase):
    def test_validate_scene_script_passes_clean_and_flags_defects(self):
        script = REPO_ROOT / ".skills" / "scripts" / "validate_scene.py"
        self.assertTrue(script.is_file(), f"Missing validator script: {script}")

        svc = SceneService()
        f = svc.add_frame(name="Backend", x=80, y=80, w=620, h=220)
        a = svc.add_shape(
            "rectangle",
            120,
            130,
            180,
            90,
            "API Gateway",
            frame_id=f["frame_id"],
        )
        b = svc.add_shape(
            "rectangle",
            420,
            130,
            180,
            90,
            "Auth Service",
            frame_id=f["frame_id"],
        )
        svc.connect(source_id=a["rectangle_id"], target_id=b["rectangle_id"], label="verify")
        clean_raw = svc.export_scene()
        clean_text = clean_raw if isinstance(clean_raw, str) else json.dumps(clean_raw)

        with tempfile.TemporaryDirectory() as tmpdir:
            clean_path = Path(tmpdir) / "clean.excalidraw"
            clean_path.write_text(clean_text, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(script), str(clean_path), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            report = json.loads(proc.stdout)
            self.assertTrue(report["valid"], report)
            self.assertEqual(report["overlap_count"], 0)
            self.assertEqual(report["text_overflow_count"], 0)
            self.assertEqual(report["unbound_arrow_count"], 0)
            self.assertEqual(report["unbound_label_count"], 0)
            self.assertEqual(report["locked_count"], 0)

            bad_doc = {
                "type": "excalidraw",
                "version": 2,
                "source": "test",
                "elements": [
                    {
                        "id": "frame1",
                        "type": "frame",
                        "x": 100,
                        "y": 100,
                        "width": 200,
                        "height": 120,
                        "name": "Box Frame",
                        "locked": False,
                    },
                    {
                        "id": "r1",
                        "type": "rectangle",
                        "x": 110,
                        "y": 120,
                        "width": 40,
                        "height": 20,
                        "frameId": "frame1",
                        "locked": True,
                        "boundElements": [{"id": "t1", "type": "text"}],
                    },
                    {
                        "id": "t1",
                        "type": "text",
                        "x": 112,
                        "y": 122,
                        "width": 200,
                        "height": 24,
                        "text": "Extremely Long Overflowing Label Text",
                        "fontSize": 20,
                        "fontFamily": 1,
                        "containerId": "r1",
                    },
                    {
                        "id": "r2",
                        "type": "rectangle",
                        "x": 120,
                        "y": 125,
                        "width": 220,
                        "height": 140,
                        "frameId": "frame1",
                        "locked": False,
                    },
                    {
                        "id": "free_lbl",
                        "type": "text",
                        "x": 160,
                        "y": 160,
                        "width": 60,
                        "height": 20,
                        "text": "Unbound inside r2",
                        "fontSize": 16,
                        "fontFamily": 1,
                        "containerId": None,
                    },
                    {
                        "id": "arr1",
                        "type": "arrow",
                        "x": 10,
                        "y": 10,
                        "width": 100,
                        "height": 0,
                        "points": [[0, 0], [100, 0]],
                        "startBinding": None,
                        "endBinding": None,
                    },
                ],
                "appState": {},
                "files": {},
            }
            bad_path = Path(tmpdir) / "bad.excalidraw"
            bad_path.write_text(json.dumps(bad_doc), encoding="utf-8")
            bad_proc = subprocess.run(
                [sys.executable, str(script), str(bad_path), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_proc.returncode, 0)
            bad_report = json.loads(bad_proc.stdout)
            self.assertFalse(bad_report["valid"])
            self.assertGreater(bad_report["overlap_count"], 0)
            self.assertGreater(bad_report["containment_violation_count"], 0)
            self.assertGreater(bad_report["text_overflow_count"], 0)
            self.assertGreater(bad_report["unbound_arrow_count"], 0)
            self.assertGreater(bad_report["unbound_label_count"], 0)
            self.assertGreater(bad_report["locked_count"], 0)

    def test_skill_evals_json_valid(self):
        evals_path = REPO_ROOT / ".skills" / "evals" / "evals.json"
        self.assertTrue(evals_path.is_file(), f"Missing skill evals file: {evals_path}")
        payload = json.loads(evals_path.read_text(encoding="utf-8"))
        self.assertIn("skill_name", payload)
        evals = payload.get("evals", [])
        self.assertGreaterEqual(len(evals), 8)
        self.assertLessEqual(len(evals), 12)
        seen_ids = set()
        for item in evals:
            self.assertIn(item["id"], range(1, 100))
            self.assertNotIn(item["id"], seen_ids)
            seen_ids.add(item["id"])
            self.assertTrue(str(item["prompt"]).strip())
            self.assertTrue(str(item["expected_output"]).strip())
            self.assertIsInstance(item["expectations"], list)
            self.assertGreaterEqual(len(item["expectations"]), 2)
            self.assertIsInstance(item["files"], list)

    def test_mcp_eval_xml_valid_and_answers_grounded(self):
        eval_xml = REPO_ROOT / "evals" / "mcp_eval.xml"
        self.assertTrue(eval_xml.is_file(), f"Missing MCP eval XML: {eval_xml}")
        root = ET.fromstring(eval_xml.read_text(encoding="utf-8"))
        self.assertEqual(root.tag, "evaluation")
        pairs = root.findall("qa_pair")
        self.assertEqual(len(pairs), 10)
        qa_answers = []
        for pair in pairs:
            q = (pair.findtext("question") or "").strip()
            a = (pair.findtext("answer") or "").strip()
            self.assertTrue(q)
            self.assertTrue(a)
            qa_answers.append(a)

        # Verify grounded answers against docs/architecture.excalidraw and server resources
        raw_text = (REPO_ROOT / "docs" / "architecture.excalidraw").read_text(encoding="utf-8")
        doc = json.loads(raw_text)
        els = [e for e in doc["elements"] if not e.get("isDeleted")]
        texts_by_container = {
            e["containerId"]: e.get("text", "")
            for e in els
            if e.get("type") == "text" and e.get("containerId")
        }
        arrows = [e for e in els if e.get("type") == "arrow"]
        frames = {e["id"]: e.get("name", "") for e in els if e.get("type") == "frame"}
        by_id = {e["id"]: e for e in els}

        svc = SceneService()
        svc.import_scene(data=raw_text, mode="replace")
        diag = svc.auto_fix_layout(dry_run=True)

        async def _typo():
            srv = create_server(toolset="core")
            res = await srv.read_resource("excalidraw://guide/typography")
            return res.contents[0].content

        typo_md = asyncio.run(_typo())
        self.assertIn("**connector_label**: 14", typo_md)

        min_fs = min(int(e["fontSize"]) for e in els if e.get("type") == "text" and e.get("fontSize"))
        t1_id = next(fid for fid, n in frames.items() if "Tier 1" in n)
        t2_id = next(fid for fid, n in frames.items() if "Tier 2" in n)
        t3_id = next(fid for fid, n in frames.items() if "Tier 3" in n)
        t456_ids = {fid for fid, n in frames.items() if any(t in n for t in ("Tier 4", "Tier 5", "Tier 6"))}
        t1_to_t2 = sum(
            1
            for a in arrows
            if by_id.get((a.get("startBinding") or {}).get("elementId"), {}).get("frameId") == t1_id
            and by_id.get((a.get("endBinding") or {}).get("elementId"), {}).get("frameId") == t2_id
        )
        t3_to_456 = sum(
            1
            for a in arrows
            if by_id.get((a.get("startBinding") or {}).get("elementId"), {}).get("frameId") == t3_id
            and by_id.get((a.get("endBinding") or {}).get("elementId"), {}).get("frameId") in t456_ids
        )

        self.assertEqual(qa_answers[0], "SceneService (Master Facade)")
        self.assertEqual(qa_answers[1], "Sync Mutations")
        self.assertEqual(qa_answers[2], "1")
        self.assertEqual(qa_answers[3], "520")
        self.assertEqual(qa_answers[4], "auto_fix_layout")
        self.assertEqual(qa_answers[5], "14")
        self.assertEqual(qa_answers[6], str(diag["status"] == "no_changes_needed" and all(bool(a.get("elbowed")) for a in arrows)))
        self.assertEqual(qa_answers[7], "Read Resource URI")
        self.assertEqual(qa_answers[8], f"{min_fs}/14")
        self.assertEqual(qa_answers[9], str(t3_to_456 - t1_to_t2))
        self.assertTrue(any("Core / 48 Full Tools" in lbl for lbl in texts_by_container.values()))
