#!/usr/bin/env python3
"""Deterministic Excalidraw Schema v2 quality & editability validator.

Checks schema validity, shape overlaps, frame containment, connector obstacles,
bound-text overflow, unbound connectors, unbound text inside shapes, and locks.
Uses ``excalidraw_mcp`` geometry/font helpers when available and falls back to
pure-stdlib geometry checks when invoked standalone outside the server repo.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

SHAPE_TYPES = ("rectangle", "diamond", "ellipse")


def _active_elements(doc: dict[str, Any]) -> list[dict[str, Any]]:
    raw = doc.get("elements")
    if not isinstance(raw, list):
        return []
    return [el for el in raw if isinstance(el, dict) and not el.get("isDeleted")]


def _stdlib_geometry_checks(
    active: list[dict[str, Any]],
    shapes: list[dict[str, Any]],
    frames: list[dict[str, Any]],
    bound_map: dict[str, dict[str, Any]],
    min_gap: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    overlaps: list[dict[str, Any]] = []
    gap_violations: list[dict[str, Any]] = []
    containment: list[dict[str, Any]] = []

    for i, s1 in enumerate(shapes):
        x1_min, y1_min = float(s1.get("x", 0.0)), float(s1.get("y", 0.0))
        x1_max = x1_min + float(s1.get("width", 0.0))
        y1_max = y1_min + float(s1.get("height", 0.0))
        for s2 in shapes[i + 1 :]:
            x2_min, y2_min = float(s2.get("x", 0.0)), float(s2.get("y", 0.0))
            x2_max = x2_min + float(s2.get("width", 0.0))
            y2_max = y2_min + float(s2.get("height", 0.0))
            ix = max(0.0, min(x1_max, x2_max) - max(x1_min, x2_min))
            iy = max(0.0, min(y1_max, y2_max) - max(y1_min, y2_min))
            if ix > 0.5 and iy > 0.5:
                overlaps.append(
                    {
                        "shape1_id": s1.get("id", ""),
                        "shape2_id": s2.get("id", ""),
                        "overlap_width": round(ix, 1),
                        "overlap_height": round(iy, 1),
                        "shape1_label": (bound_map.get(s1.get("id", ""), {}).get("text") or "")[:30],
                        "shape2_label": (bound_map.get(s2.get("id", ""), {}).get("text") or "")[:30],
                    }
                )
            elif min_gap > 0:
                if iy > 0.5:
                    gx = max(x1_min, x2_min) - min(x1_max, x2_max)
                    if 0.0 < gx < min_gap:
                        gap_violations.append({"shape1_id": s1.get("id", ""), "shape2_id": s2.get("id", ""), "axis": "x", "gap": round(gx, 1)})
                elif ix > 0.5:
                    gy = max(y1_min, y2_min) - min(y1_max, y2_max)
                    if 0.0 < gy < min_gap:
                        gap_violations.append({"shape1_id": s1.get("id", ""), "shape2_id": s2.get("id", ""), "axis": "y", "gap": round(gy, 1)})

    for f in frames:
        fid = f.get("id", "")
        fx, fy = float(f.get("x", 0.0)), float(f.get("y", 0.0))
        fw, fh = float(f.get("width", 0.0)), float(f.get("height", 0.0))
        fr, fb = fx + fw, fy + fh
        for s in shapes:
            if s.get("frameId") != fid:
                continue
            sx, sy = float(s.get("x", 0.0)), float(s.get("y", 0.0))
            sr, sb = sx + float(s.get("width", 0.0)), sy + float(s.get("height", 0.0))
            ox = max(0.0, fx - sx) + max(0.0, sr - fr)
            oy = max(0.0, fy - sy) + max(0.0, sb - fb)
            if ox > 1.0 or oy > 1.0:
                containment.append(
                    {
                        "frame_id": fid,
                        "frame_name": f.get("name", fid),
                        "shape_id": s.get("id", ""),
                        "overflow_x": round(ox, 1),
                        "overflow_y": round(oy, 1),
                    }
                )

    return overlaps, containment, [], gap_violations


def _check_text_overflows(
    shapes: list[dict[str, Any]],
    bound_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    try:
        from excalidraw_mcp.auto_fix import measure_shape_text_containment
    except ImportError:
        measure_shape_text_containment = None  # type: ignore[assignment]

    overflows: list[dict[str, Any]] = []
    for s in shapes:
        sid = s.get("id", "")
        text_el = bound_map.get(sid)
        if not text_el:
            continue
        raw_text = str(text_el.get("text") or "")
        if not raw_text.strip():
            continue
        if measure_shape_text_containment is not None:
            clipped, req_w, req_h, dw, dh = measure_shape_text_containment(s, text_el)
            if clipped:
                overflows.append(
                    {
                        "shape_id": sid,
                        "label": raw_text[:40],
                        "width": float(s.get("width", 0.0)),
                        "height": float(s.get("height", 0.0)),
                        "required_width": req_w,
                        "required_height": req_h,
                        "deficit_w": dw,
                        "deficit_h": dh,
                    }
                )
        else:
            fs = float(text_el.get("fontSize") or 20.0)
            lines = raw_text.splitlines() or [""]
            est_w = max(len(line) for line in lines) * fs * 0.55 + 24.0
            est_h = len(lines) * fs * 1.25 + 18.0
            cur_w, cur_h = float(s.get("width", 0.0)), float(s.get("height", 0.0))
            if est_w > cur_w or est_h > cur_h:
                overflows.append(
                    {
                        "shape_id": sid,
                        "label": raw_text[:40],
                        "width": cur_w,
                        "height": cur_h,
                        "required_width": round(max(cur_w, est_w), 1),
                        "required_height": round(max(cur_h, est_h), 1),
                    }
                )
    return overflows


def validate_scene(doc: Any, *, min_gap: float = 30.0) -> dict[str, Any]:
    """Validate an Excalidraw document dictionary for schema, layout, and editability."""
    schema_errors: list[str] = []
    if not isinstance(doc, dict):
        schema_errors.append("Root JSON value must be an object.")
        return {
            "valid": False,
            "schema_errors": schema_errors,
            "overlap_count": 0,
            "containment_violation_count": 0,
            "connector_collision_count": 0,
            "text_overflow_count": 0,
            "unbound_arrow_count": 0,
            "unbound_label_count": 0,
            "locked_count": 0,
        }

    if doc.get("type") != "excalidraw":
        schema_errors.append(f"Expected root type 'excalidraw', got {doc.get('type')!r}.")
    if doc.get("version") != 2:
        schema_errors.append(f"Expected Schema version 2, got {doc.get('version')!r}.")
    if not isinstance(doc.get("elements"), list):
        schema_errors.append("Expected 'elements' to be a list.")

    active = _active_elements(doc)
    shapes = [
        e
        for e in active
        if e.get("type") in SHAPE_TYPES
        and (e.get("customData") or {}).get("type") not in ("code_block_header",)
    ]
    shape_ids = {s.get("id") for s in shapes if s.get("id")}
    frames = [e for e in active if e.get("type") == "frame"]
    texts = [e for e in active if e.get("type") == "text"]
    bound_map = {str(t["containerId"]): t for t in texts if t.get("containerId")}

    try:
        from excalidraw_mcp.layout import check_diagram_geometry

        geom = check_diagram_geometry(doc, min_gap=min_gap)
        overlaps = geom["overlaps"]
        containment = geom["containment_violations"]
        connector_collisions = geom["connector_collisions"]
        gap_violations = geom["gap_violations"]
    except ImportError:
        overlaps, containment, connector_collisions, gap_violations = _stdlib_geometry_checks(
            active, shapes, frames, bound_map, min_gap
        )

    text_overflows = _check_text_overflows(shapes, bound_map)

    unbound_arrows: list[dict[str, Any]] = []
    for el in active:
        if el.get("type") != "arrow":
            continue
        sid = (el.get("startBinding") or {}).get("elementId")
        eid = (el.get("endBinding") or {}).get("elementId")
        if sid not in shape_ids or eid not in shape_ids:
            unbound_arrows.append(
                {
                    "arrow_id": el.get("id", ""),
                    "start_id": sid,
                    "end_id": eid,
                }
            )

    unbound_labels: list[dict[str, Any]] = []
    for t in texts:
        if t.get("containerId") is not None:
            continue
        tx = float(t.get("x", 0.0)) + float(t.get("width", 0.0)) / 2.0
        ty = float(t.get("y", 0.0)) + float(t.get("height", 0.0)) / 2.0
        for s in shapes:
            sx, sy = float(s.get("x", 0.0)), float(s.get("y", 0.0))
            sw, sh = float(s.get("width", 0.0)), float(s.get("height", 0.0))
            if sx <= tx <= sx + sw and sy <= ty <= sy + sh:
                unbound_labels.append(
                    {
                        "text_id": t.get("id", ""),
                        "shape_id": s.get("id", ""),
                        "text": str(t.get("text") or "")[:40],
                    }
                )
                break

    locked_elements = [
        {"id": el.get("id", ""), "type": el.get("type", "")}
        for el in active
        if el.get("locked") is True
    ]

    valid = (
        len(schema_errors) == 0
        and len(overlaps) == 0
        and len(containment) == 0
        and len(connector_collisions) == 0
        and len(text_overflows) == 0
        and len(unbound_arrows) == 0
        and len(unbound_labels) == 0
        and len(locked_elements) == 0
    )

    return {
        "valid": valid,
        "element_count": len(active),
        "schema_errors": schema_errors,
        "overlap_count": len(overlaps),
        "overlaps": overlaps,
        "containment_violation_count": len(containment),
        "containment_violations": containment,
        "connector_collision_count": len(connector_collisions),
        "connector_collisions": connector_collisions,
        "text_overflow_count": len(text_overflows),
        "text_overflows": text_overflows,
        "unbound_arrow_count": len(unbound_arrows),
        "unbound_arrows": unbound_arrows,
        "unbound_label_count": len(unbound_labels),
        "unbound_labels": unbound_labels,
        "locked_count": len(locked_elements),
        "locked_elements": locked_elements,
        "gap_violations": gap_violations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="validate_scene.py",
        description="Validate an .excalidraw Schema v2 file for geometry and human-editability.",
    )
    parser.add_argument("path", help="Path to the .excalidraw JSON file.")
    parser.add_argument("--min-gap", type=float, default=30.0, help="Minimum gap warning threshold (px).")
    parser.add_argument("--json", action="store_true", help="Emit full machine-readable JSON output.")
    args = parser.parse_args(argv)

    scene_path = Path(args.path)
    try:
        doc = json.loads(scene_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        err = {"valid": False, "schema_errors": [f"Failed to read scene JSON: {exc}"]}
        print(json.dumps(err, indent=2) if args.json else err["schema_errors"][0], file=sys.stderr if not args.json else sys.stdout)
        return 1

    report = validate_scene(doc, min_gap=args.min_gap)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "VALID" if report["valid"] else "INVALID"
        print(
            f"{status}: elements={report['element_count']} "
            f"overlaps={report['overlap_count']} "
            f"containment={report['containment_violation_count']} "
            f"connector_collisions={report['connector_collision_count']} "
            f"text_overflows={report['text_overflow_count']} "
            f"unbound_arrows={report['unbound_arrow_count']} "
            f"unbound_labels={report['unbound_label_count']} "
            f"locked={report['locked_count']}"
        )
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
