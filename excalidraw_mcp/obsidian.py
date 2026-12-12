"""Obsidian Excalidraw plugin (.excalidraw.md) serialization and parsing.

Generates and parses Markdown-embedded Excalidraw files compatible with the
Obsidian Excalidraw plugin (zsviczian/obsidian-excalidraw-plugin).
Note: This is specifically for the Obsidian Excalidraw plugin (.excalidraw.md),
NOT the Obsidian Canvas (.canvas) JSON format.
"""

from __future__ import annotations

import json
import re
from typing import Any


OBSIDIAN_EXCALIDRAW_HEADER = """---

excalidraw-plugin: parsed
tags: [excalidraw]

---
==Deconstruct with care==

"""


def serialize_obsidian_markdown(document: dict[str, Any]) -> str:
    """Serialize an Excalidraw document into an Obsidian Excalidraw Markdown file (.excalidraw.md).

    The format embeds the canonical Excalidraw JSON inside a Markdown comment block
    and exposes text elements as Obsidian block references for search and linking.
    """
    elements = document.get("elements", [])
    active_elements = [el for el in elements if not el.get("isDeleted")]

    # Collect text elements for the # Text Elements section
    text_lines: list[str] = []
    for el in active_elements:
        if el.get("type") == "text" and el.get("text"):
            raw_text = str(el["text"]).strip()
            eid = el.get("id", "")
            if raw_text and eid:
                # Sanitize %% delimiters iteratively to prevent breakout on runs like %%%%
                safe_text = raw_text
                while "%%" in safe_text:
                    safe_text = safe_text.replace("%%", "% %")
                # Sanitize newlines for block reference format
                single_line = " ".join(safe_text.splitlines())
                text_lines.append(f"{single_line} ^{eid}")

    # Canonical Excalidraw JSON payload
    scene_json = json.dumps(document, indent=2, ensure_ascii=False)

    parts: list[str] = [OBSIDIAN_EXCALIDRAW_HEADER]
    parts.append("%%\n# Text Elements\n")
    if text_lines:
        parts.append("\n".join(text_lines))
        parts.append("\n")
    parts.append("%%\n# Drawing\n```json\n")
    parts.append(scene_json)
    parts.append("\n```\n%%\n")

    return "".join(parts)


def extract_fenced_blocks(content: str) -> list[str]:
    """Scan fenced markdown code blocks in O(N) without regex backtracking."""
    blocks: list[str] = []
    in_block = False
    buf: list[str] = []
    for line in content.splitlines():
        stripped = line.strip()
        if not in_block:
            if stripped.startswith("```"):
                lang = stripped[3:].strip().lower()
                if lang in ("", "json", "json:excalidraw", "excalidraw"):
                    in_block = True
                    buf = []
        else:
            if stripped == "```":
                blocks.append("\n".join(buf))
                in_block = False
                buf = []
            else:
                buf.append(line)
    return blocks


def parse_obsidian_markdown(content: str) -> dict[str, Any]:
    """Extract and parse the Excalidraw document JSON from an Obsidian .excalidraw.md file."""
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Obsidian markdown content cannot be empty")

    from excalidraw_mcp.config import max_scene_bytes

    limit = max_scene_bytes()
    if len(content.encode("utf-8")) > limit:
        raise ValueError(f"Obsidian markdown content exceeds maximum size ({limit} bytes)")

    drawing_match = re.search(r"^[ \t]*#{1,3}[ \t]+Drawing[ \t]*$", content, re.IGNORECASE | re.MULTILINE)
    search_sections = [content[drawing_match.end():], content] if drawing_match else [content]

    candidate_blocks: list[str] = []
    for section in search_sections:
        for block in extract_fenced_blocks(section):
            stripped = block.strip()
            if stripped:
                candidate_blocks.append(stripped)
                break
        if candidate_blocks:
            break

    if not candidate_blocks:
        raise ValueError("Invalid Obsidian Excalidraw file: could not find embedded JSON code block")

    try:
        data = json.loads(candidate_blocks[0])
    except json.JSONDecodeError as exc:
        raise ValueError(f"Failed to decode Excalidraw JSON in Obsidian file: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("Expected JSON object in Obsidian Drawing block")

    return data
