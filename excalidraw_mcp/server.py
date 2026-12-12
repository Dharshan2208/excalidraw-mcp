"""MCP adapters; each server owns an explicit scene service."""

from hashlib import sha256
import hmac
import json
import os
from typing import Annotated, Any, Literal

import anyio
from fastmcp import FastMCP, Context
from fastmcp.exceptions import ToolError
from fastmcp.tools.base import Tool, ToolResult
from fastmcp.utilities.types import Image
from mcp.types import ContentBlock, EmbeddedResource, TextContent, TextResourceContents
from mcp.types import ToolAnnotations
from pydantic import AnyUrl, Field

_orig_convert_result = Tool.convert_result


def _compact_json(data: Any) -> str:
    """Serialize data to minified JSON without redundant whitespace."""
    if hasattr(data, "model_dump"):
        data = data.model_dump(by_alias=True, exclude_none=True)
    return json.dumps(data, separators=(",", ":"))


def _custom_convert_result(self, raw_value: Any) -> ToolResult:
    """Return single compact JSON TextContent with no structuredContent."""
    if isinstance(raw_value, (ToolResult, Image, ContentBlock, EmbeddedResource)):
        return _orig_convert_result(self, raw_value)
    return ToolResult(
        content=[TextContent(type="text", text=_compact_json(raw_value))],
        structured_content=None,
    )


Tool.convert_result = _custom_convert_result  # type: ignore[method-assign]


def _compact_schema_node(node: Any) -> Any:
    """Flatten nullable anyOf unions and drop redundant schema metadata to cut token cost."""
    if isinstance(node, list):
        return [_compact_schema_node(item) for item in node]
    if not isinstance(node, dict):
        return node

    out: dict[str, Any] = {}
    for k, v in node.items():
        if k == "title":
            continue
        if k == "default" and v is None:
            continue
        if k in ("properties", "$defs") and isinstance(v, dict):
            out[k] = {pk: _compact_schema_node(pv) for pk, pv in v.items()}
        elif k == "additionalProperties" and isinstance(v, dict):
            out[k] = _compact_schema_node(v)
        else:
            out[k] = _compact_schema_node(v)

    any_of = out.get("anyOf")
    if isinstance(any_of, list) and len(any_of) >= 2:
        non_null = [b for b in any_of if b != {"type": "null"}]
        if len(non_null) == 1 and isinstance(non_null[0], dict):
            del out["anyOf"]
            merged = dict(non_null[0])
            for mk, mv in out.items():
                if mk not in merged or mk == "description":
                    merged[mk] = mv
            out = merged
        elif len(non_null) < len(any_of):
            out["anyOf"] = non_null

    return out


def _hoist_repeated_leaf_defs(schema: dict[str, Any]) -> dict[str, Any]:
    """Extract repeated long Color patterns and Arrowhead enums into $defs cleanly."""
    color_pat_prefix = "^(?:transparent|#"
    defs: dict[str, Any] = dict(schema.get("$defs") or {})

    def _visit(node: Any, count_only: bool) -> None:
        if isinstance(node, list):
            for x in node:
                _visit(x, count_only)
            return
        if not isinstance(node, dict):
            return
        if node.get("type") == "string":
            pat = node.get("pattern")
            enum = node.get("enum")
            if isinstance(pat, str) and pat.startswith(color_pat_prefix):
                counts["Color"] += 1
                if not count_only and counts["Color"] >= 2:
                    if "Color" not in defs:
                        defs["Color"] = {"type": "string", "pattern": pat}
                    node.pop("type", None)
                    node.pop("pattern", None)
                    node["$ref"] = "#/$defs/Color"
            elif isinstance(enum, list) and len(enum) >= 8 and "crowfoot_one" in enum:
                counts["Arrowhead"] += 1
                if not count_only and counts["Arrowhead"] >= 2:
                    if "Arrowhead" not in defs:
                        defs["Arrowhead"] = {"type": "string", "enum": enum}
                    node.pop("type", None)
                    node.pop("enum", None)
                    node["$ref"] = "#/$defs/Arrowhead"
        for k, v in list(node.items()):
            if k in ("$defs", "Color", "Arrowhead"):
                continue
            _visit(v, count_only)

    counts = {"Color": 0, "Arrowhead": 0}
    # Count in properties and $defs subtrees
    _visit(schema.get("properties"), True)
    _visit(defs, True)
    if counts["Color"] >= 2 or counts["Arrowhead"] >= 2:
        _visit(schema.get("properties"), False)
        _visit(defs, False)
        schema["$defs"] = defs
    return schema


def _compact_registered_tool_schemas(mcp: FastMCP) -> None:
    """Compact parameter JSON schemas across all tools registered on the server."""
    from fastmcp.tools.function_tool import FunctionTool

    components = getattr(getattr(mcp, "_local_provider", None), "_components", {})
    for comp in components.values():
        if isinstance(comp, FunctionTool) and isinstance(comp.parameters, dict):
            compacted = _compact_schema_node(comp.parameters)
            comp.parameters = _hoist_repeated_leaf_defs(compacted)


def _configure_tool_registration(mcp: FastMCP) -> None:
    """Shared mechanism to strip outputSchema from registered tools."""
    orig_tool = mcp.tool

    def custom_tool(name_or_fn=None, **kwargs):
        kwargs["output_schema"] = None
        return orig_tool(name_or_fn, **kwargs)

    mcp.tool = custom_tool  # type: ignore[method-assign]


MAX_TOOL_RESPONSE_CHARS = 25_000


def _slice_list_to_budget(
    payload: dict[str, Any],
    list_container: dict[str, Any],
    key: str,
    max_chars: int,
    base_offset: int = 0,
) -> dict[str, Any]:
    items = list_container[key]
    lo, hi = 0, len(items)
    best = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        list_container[key] = items[:mid]
        payload["returned_count"] = mid
        payload["has_more"] = True
        payload["next_offset"] = base_offset + mid
        if len(_compact_json(payload)) <= max_chars:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    list_container[key] = items[:best]
    payload["returned_count"] = best
    payload["has_more"] = True
    payload["next_offset"] = base_offset + best
    return payload


def _enforce_char_limit(data: Any, max_chars: int = MAX_TOOL_RESPONSE_CHARS) -> Any:
    """Cap oversized tool payloads cleanly while preserving pagination and guidance."""
    raw = _compact_json(data)
    if len(raw) <= max_chars:
        return data
    hint = (
        f"Response exceeded {max_chars:,} characters; pass a smaller limit, "
        "use next_offset to paginate, or query mode='find' / mode='summary'."
    )
    if isinstance(data, dict):
        out = dict(data)
        out["truncated"] = True
        out["hint"] = hint
        if isinstance(out.get("elements"), list):
            return _slice_list_to_budget(out, out, "elements", max_chars, int(out.get("offset", 0) or 0))
        if isinstance(out.get("matches"), list):
            return _slice_list_to_budget(out, out, "matches", max_chars, int(out.get("offset", 0) or 0))
        if isinstance(out.get("document"), dict) and isinstance(out["document"].get("elements"), list):
            out["document"] = dict(out["document"])
            return _slice_list_to_budget(out, out["document"], "elements", max_chars, 0)
        if isinstance(out.get("content"), str):
            head = out["content"][: max_chars - 300]
            out["content"] = head
            return out
    return {
        "truncated": True,
        "original_chars": len(raw),
        "preview": raw[: max_chars - 250],
        "hint": hint,
    }


def _report_tool_progress(
    ctx: Context | None,
    progress: float,
    total: float,
    message: str | None = None,
) -> None:
    """Safely report progress and logging notifications when Context is provided."""
    if ctx is None:
        return
    try:
        if message:
            anyio.from_thread.run(ctx.info, message)
        anyio.from_thread.run(ctx.report_progress, progress, total)
    except Exception:
        pass


from excalidraw_mcp.contracts import (
    Aggressiveness,
    Arrowhead,
    BatchOperation,
    BatchResult,
    Boolean,
    Color,
    ConnectorFace,
    Coordinate,
    CreateResult,
    CreateShapeType,
    DeleteResult,
    DiagramFormat,
    DiagramResult,
    Dimension,
    Direction,
    ElementId,
    ElementStateAction,
    ElementType,
    FillStyle,
    FocusResult,
    FontSize,
    FontFamily,
    GraphCluster,
    GraphEdge,
    GraphNode,
    InspectMode,
    Label,
    LayoutType,
    LiveServerAction,
    LiveServerResult,
    MinGap,
    NonEmptyText,
    Offset,
    Opacity,
    PageLimit,
    PngExportResult,
    Port,
    SvgExportResult,
    PreviewFormat,
    PreviewMaxDimension,
    PreviewPadding,
    PreviewScale,
    RepairScope,
    Roughness,
    Roundness,
    RoutingMode,
    SceneName,
    StatusResult,
    StorageAction,
    StorageFormat,
    StrokeStyle,
    StrokeWidth,
    UndoResult,
    ViewportResult,
    Zoom,
)
from excalidraw_mcp.config import configured_toolset
from excalidraw_mcp.document import MIME_TYPE
from excalidraw_mcp.service import SceneService

MUTATING = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
)
READ_ONLY = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
)


def _style_kwargs(
    strokeColor: str | None = None,
    backgroundColor: str | None = None,
    fillStyle: str | None = None,
    strokeWidth: int | None = None,
    strokeStyle: str | None = None,
    opacity: int | None = None,
    roughness: int | None = None,
    roundness: str | None = None,
    font_family: Any = None,
    font_size: int | None = None,
    startArrowhead: str | None = None,
    endArrowhead: str | None = None,
    routing_mode: RoutingMode | None = None,
    source_face: ConnectorFace | None = None,
    target_face: ConnectorFace | None = None,
) -> dict:
    """Collect non-None style keyword arguments into a dict."""
    return {k: v for k, v in locals().items() if v is not None}


def get_server_version() -> str:
    """Return dynamically detected package version with safe fallback."""
    try:
        from importlib.metadata import version
        return version("exca-mcp")
    except Exception:
        return "0.5.0"


def create_server(
    service: SceneService | None = None,
    toolset: str | None = None,
    session_id: str | None = None,
) -> FastMCP:
    if service is None:
        service = SceneService(session_id=session_id)
    elif session_id is not None:
        service = service.for_session(session_id)
    active_toolset = (
        toolset if toolset is not None else configured_toolset()
    ).strip().lower()
    is_full = active_toolset == "full"
    instructions = (
        "Design, edit, validate, and export human-friendly Excalidraw diagrams. Use add_frame, "
        "create_shape, create_connector, add_text, or batch_mutate for canvas edits; inspect_scene "
        "to query elements/metrics; auto_fix_layout and preview to verify layout; scene_storage "
        "and export_diagram to save or render PNG/SVG. Read excalidraw://guide/{topic} or "
        "exca-mcp://skills/index for design patterns, and use MCP prompts for guided workflows."
    )
    mcp = FastMCP("Excalidraw MCP", instructions=instructions, version=get_server_version())
    _configure_tool_registration(mcp)

    def invoke(operation, *args, **kwargs):
        try:
            return operation(*args, **kwargs)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool(title="Create Shape", annotations=MUTATING)
    def create_shape(
        type: Annotated[CreateShapeType, Field(description="Shape kind.")],
        x: Annotated[Coordinate, Field(description="Top-left X (px).")],
        y: Annotated[Coordinate, Field(description="Top-left Y (px).")],
        w: Annotated[Dimension, Field(description="Width (px).")],
        h: Annotated[Dimension | None, Field(description="Height (px); defaults to w.")] = None,
        label: Annotated[Label, Field(description="Centered bound label.")] = "",
        frame_id: Annotated[ElementId | None, Field(description="Parent frame ID.")] = None,
        roundness: Annotated[Roundness | None, Field(description="Corner style.")] = None,
        strokeColor: Annotated[Color | None, Field(description="Border color.")] = None,
        backgroundColor: Annotated[Color | None, Field(description="Fill color.")] = None,
        fillStyle: Annotated[FillStyle | None, Field(description="Fill pattern.")] = None,
        strokeWidth: Annotated[StrokeWidth | None, Field(description="Border width px.")] = None,
        strokeStyle: Annotated[StrokeStyle | None, Field(description="Line style.")] = None,
        opacity: Annotated[Opacity | None, Field(description="Alpha 0-100.")] = None,
        roughness: Annotated[Roughness | None, Field(description="Sketch roughness.")] = None,
        font_family: Annotated[FontFamily | None, Field(description="Label font ('hand'|'sans'|'code'|ID).")] = None,
        font_size: Annotated[FontSize | None, Field(description="Label size px.")] = None,
    ) -> dict[str, Any]:
        """Create a labeled rectangle, ellipse, circle, or diamond; auto-sizes text bounds."""
        shape_type = "ellipse" if type == "circle" else type
        height = h if h is not None else w
        style = _style_kwargs(
            strokeColor=strokeColor,
            backgroundColor=backgroundColor,
            fillStyle=fillStyle,
            strokeWidth=strokeWidth,
            strokeStyle=strokeStyle,
            opacity=opacity,
            roughness=roughness,
            roundness=roundness,
            font_family=font_family,
            font_size=font_size,
        )
        res = invoke(
            service.add_shape, shape_type, x, y, w, height, label, frame_id=frame_id, **style
        )
        res_dict = dict(res)
        primary_id = res_dict.get("rectangle_id") or res_dict.get("circle_id") or res_dict.get("diamond_id")
        if primary_id:
            res_dict["id"] = primary_id
            res_dict["element_id"] = primary_id
        return res_dict

    @mcp.tool(title="Create Connector", annotations=MUTATING)
    def create_connector(
        source_id: Annotated[ElementId | None, Field(description="Start shape ID (pairs with target_id).")] = None,
        target_id: Annotated[ElementId | None, Field(description="End shape ID (pairs with source_id).")] = None,
        x: Annotated[Coordinate | None, Field(description="Freehand start X.")] = None,
        y: Annotated[Coordinate | None, Field(description="Freehand start Y.")] = None,
        x2: Annotated[Coordinate | None, Field(description="Freehand end X.")] = None,
        y2: Annotated[Coordinate | None, Field(description="Freehand end Y.")] = None,
        label: Annotated[Label, Field(description="Connector text.")] = "",
        elbowed: Annotated[Boolean | None, Field(description="True=orthogonal, False=straight, None=auto.")] = None,
        routing_mode: Annotated[RoutingMode | None, Field(description="Routing strategy.")] = None,
        source_face: Annotated[ConnectorFace | None, Field(description="Start dock side.")] = None,
        target_face: Annotated[ConnectorFace | None, Field(description="End dock side.")] = None,
        startArrowhead: Annotated[Arrowhead | None, Field(description="Start cap.")] = None,
        endArrowhead: Annotated[Arrowhead | None, Field(description="End cap.")] = None,
        strokeColor: Annotated[Color | None, Field(description="Line color.")] = None,
        backgroundColor: Annotated[Color | None, Field(description="Cap fill color.")] = None,
        strokeStyle: Annotated[StrokeStyle | None, Field(description="Line style.")] = None,
        strokeWidth: Annotated[StrokeWidth | None, Field(description="Line width px.")] = None,
        roughness: Annotated[Roughness | None, Field(description="Sketch roughness.")] = None,
        opacity: Annotated[Opacity | None, Field(description="Alpha 0-100.")] = None,
        roundness: Annotated[Roundness | None, Field(description="Curve/bend style.")] = None,
        font_family: Annotated[FontFamily | None, Field(description="Label font.")] = None,
        font_size: Annotated[FontSize | None, Field(description="Label size px.")] = None,
    ) -> dict[str, Any]:
        """Create a connector bound between shapes (recommended) or between free coordinates."""
        style = _style_kwargs(
            strokeColor=strokeColor,
            backgroundColor=backgroundColor,
            strokeWidth=strokeWidth,
            strokeStyle=strokeStyle,
            opacity=opacity,
            roughness=roughness,
            roundness=roundness,
            font_family=font_family,
            font_size=font_size,
            startArrowhead=startArrowhead,
            endArrowhead=endArrowhead,
            routing_mode=routing_mode,
            source_face=source_face,
            target_face=target_face,
        )
        has_ids = source_id is not None or target_id is not None
        has_coords = any(v is not None for v in (x, y, x2, y2))
        if has_ids and has_coords:
            raise ToolError(
                "create_connector cannot mix element bindings (source_id/target_id) with explicit coordinates (x, y, x2, y2)."
            )
        if source_id and target_id:
            res = invoke(service.connect, source_id, target_id, label, elbowed=elbowed, **style)
        elif x is not None and y is not None and x2 is not None and y2 is not None:
            res = invoke(service.add_arrow, x, y, x2, y2, label, elbowed=bool(elbowed), **style)
        else:
            raise ToolError(
                "create_connector requires either both source_id and target_id, or coordinate points (x, y, x2, y2)."
            )
        res_dict = dict(res)
        if "arrow_id" in res_dict:
            res_dict["id"] = res_dict["arrow_id"]
            res_dict["element_id"] = res_dict["arrow_id"]
        return res_dict

    @mcp.tool(title="Add Frame", annotations=MUTATING)
    def add_frame(
        name: Annotated[Label, Field(description="Frame header title.")],
        x: Annotated[Coordinate, Field(description="Top-left X (px).")],
        y: Annotated[Coordinate, Field(description="Top-left Y (px).")],
        w: Annotated[Dimension, Field(description="Width (px).")],
        h: Annotated[Dimension, Field(description="Height (px).")],
        element_ids: Annotated[list[ElementId] | None, Field(description="Element IDs to enclose.")] = None,
        strokeColor: Annotated[Color | None, Field(description="Border color.")] = None,
        backgroundColor: Annotated[Color | None, Field(description="Fill color.")] = None,
        fillStyle: Annotated[FillStyle | None, Field(description="Fill pattern.")] = None,
        strokeWidth: Annotated[StrokeWidth | None, Field(description="Border width px.")] = None,
        strokeStyle: Annotated[StrokeStyle | None, Field(description="Border style.")] = None,
        opacity: Annotated[Opacity | None, Field(description="Alpha 0-100.")] = None,
        roughness: Annotated[Roughness | None, Field(description="Sketch roughness.")] = None,
    ) -> CreateResult:
        """Create a frame container, optionally enclosing existing element IDs."""
        style = _style_kwargs(
            strokeColor=strokeColor,
            backgroundColor=backgroundColor,
            fillStyle=fillStyle,
            strokeWidth=strokeWidth,
            strokeStyle=strokeStyle,
            opacity=opacity,
            roughness=roughness,
        )
        return invoke(
            service.add_frame,
            name,
            x,
            y,
            w,
            h,
            element_ids=element_ids,
            **style,
        )

    @mcp.tool(
        title="Clear Scene",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False
        ),
    )
    def clear() -> StatusResult:
        """Clear all elements and reset the active scene canvas."""
        return invoke(service.clear)

    @mcp.tool(
        title="Delete Element",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False
        ),
    )
    def delete(
        element_id: Annotated[ElementId, Field(description="ID of active element to delete.")],
    ) -> DeleteResult:
        """Delete an unlocked element and its bound label; detaches surviving connectors."""
        return invoke(service.delete, element_id)

    @mcp.tool(title="Inspect Scene", annotations=READ_ONLY)
    def inspect_scene(
        mode: Annotated[InspectMode, Field(description="Query mode.")] = "summary",
        element_id: Annotated[ElementId | None, Field(description="Target element ID.")] = None,
        query: Annotated[str | None, Field(description="Text/ID substring (find).")] = None,
        type: Annotated[ElementType | None, Field(description="Element type filter (find).")] = None,
        frame_id: Annotated[ElementId | None, Field(description="Frame ID filter (find).")] = None,
        connected_to: Annotated[ElementId | None, Field(description="Bound ID filter (find).")] = None,
        include_bound_labels: Annotated[bool, Field(description="Include bound labels (find).")] = False,
        limit: Annotated[PageLimit, Field(description="Page size 1-200.")] = 50,
        offset: Annotated[Offset, Field(description="Pagination start offset.")] = 0,
        detailed: Annotated[Boolean, Field(description="Include bounds/links (describe).")] = True,
        include_raw: Annotated[Boolean, Field(description="Include raw elements (describe).")] = False,
        resource_uri: Annotated[str | None, Field(description="Resource URI (mode='resource').")] = None,
    ) -> dict[str, Any]:
        """Read-only inspection of scene metrics, spatial descriptions, elements, search, or resources."""
        if mode == "summary":
            out = invoke(service.get_scene_summary)
        elif mode == "describe":
            res = invoke(service.describe_scene, detailed=detailed)
            out = res if include_raw else {"summary": res["summary"]}
        elif mode == "elements":
            out = invoke(service.get_scene, offset, limit)
        elif mode == "element":
            if not element_id:
                raise ToolError("inspect_scene(mode='element') requires element_id parameter.")
            out = invoke(service.get_element, element_id)
        elif mode == "find":
            out = invoke(
                service.find_elements,
                query=query,
                type=type,
                frame_id=frame_id,
                element_id=element_id,
                connected_to=connected_to,
                include_bound_labels=include_bound_labels,
                offset=offset,
                limit=limit,
            )
        elif mode == "viewport":
            out = invoke(service.get_viewport)
        elif mode == "live_server":
            out = invoke(service.get_live_server_status)
        elif mode == "resource":
            if not resource_uri:
                raise ToolError("inspect_scene(mode='resource') requires resource_uri parameter.")
            out = invoke(
                service.get_resource,
                uri=resource_uri,
                resource_type=None,
                identifier=element_id,
            )
        else:
            raise ToolError(f"Unknown inspect mode: '{mode}'")
        return _enforce_char_limit(out)

    @mcp.tool(title="Add Standalone Text", annotations=MUTATING)
    def add_text(
        x: Annotated[Coordinate, Field(description="Top-left X (px).")],
        y: Annotated[Coordinate, Field(description="Top-left Y (px).")],
        content: Annotated[NonEmptyText, Field(description="Display text.")],
        font_size: Annotated[FontSize, Field(description="Size in px (8-200).")] = 20,
        font_family: Annotated[FontFamily | None, Field(description="Font name/ID.")] = None,
        frame_id: Annotated[ElementId | None, Field(description="Parent frame ID.")] = None,
        strokeColor: Annotated[Color | None, Field(description="Text color.")] = None,
        opacity: Annotated[Opacity | None, Field(description="Alpha 0-100.")] = None,
    ) -> CreateResult:
        """Add standalone canvas text (for shape labels, prefer create_shape/update_element)."""
        return invoke(
            service.add_text,
            x,
            y,
            content,
            font_size,
            font_family=font_family,
            frame_id=frame_id,
            **_style_kwargs(strokeColor=strokeColor, opacity=opacity),
        )

    @mcp.tool(
        title="Update Element",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    def update_element(
        element_id: Annotated[ElementId, Field(description="Target element ID.")],
        label: Annotated[Label | None, Field(description="Label text ('' clears).")] = None,
        font_family: Annotated[FontFamily | None, Field(description="Font name/ID.")] = None,
        font_size: Annotated[FontSize | None, Field(description="Font size px.")] = None,
        roundness: Annotated[Roundness | None, Field(description="Corner style.")] = None,
        frame_id: Annotated[ElementId | None, Field(description="Frame ID ('' detaches).")] = None,
        elbowed: Annotated[Boolean | None, Field(description="Arrow elbows flag.")] = None,
        routing_mode: Annotated[RoutingMode | None, Field(description="Arrow routing.")] = None,
        strokeColor: Annotated[Color | None, Field(description="Border/line color.")] = None,
        backgroundColor: Annotated[Color | None, Field(description="Fill color.")] = None,
        fillStyle: Annotated[FillStyle | None, Field(description="Fill pattern.")] = None,
        strokeWidth: Annotated[StrokeWidth | None, Field(description="Line width px.")] = None,
        strokeStyle: Annotated[StrokeStyle | None, Field(description="Line style.")] = None,
        opacity: Annotated[Opacity | None, Field(description="Alpha 0-100.")] = None,
        roughness: Annotated[Roughness | None, Field(description="Sketch roughness.")] = None,
        x: Annotated[Coordinate | None, Field(description="New X (px).")] = None,
        y: Annotated[Coordinate | None, Field(description="New Y (px).")] = None,
        width: Annotated[Dimension | None, Field(description="New width (>0).")] = None,
        height: Annotated[Dimension | None, Field(description="New height (>0).")] = None,
    ) -> dict[str, Any]:
        """Atomically move, resize, relabel, reroute, or restyle an element."""
        return invoke(
            service.update_element,
            element_id,
            label,
            strokeColor,
            backgroundColor,
            fillStyle,
            strokeWidth,
            strokeStyle,
            opacity,
            roughness,
            roundness=roundness,
            frame_id=frame_id,
            elbowed=elbowed,
            routing_mode=routing_mode,
            font_family=font_family,
            font_size=font_size,
            x=x,
            y=y,
            width=width,
            height=height,
        )

    @mcp.tool(
        title="Batch Mutate Scene",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False
        ),
    )
    def batch_mutate(
        operations: Annotated[list[BatchOperation], Field(description="Ordered mutation list executed atomically as one undoable revision.")],
    ) -> BatchResult:
        """Execute up to 500 element/frame/connector/layout operations atomically using client_id refs."""
        return invoke(
            service.batch_mutate,
            [op.model_dump(exclude_none=True) if hasattr(op, "model_dump") else op for op in operations],
        )

    @mcp.tool(
        title="Auto Fix Layout",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    def auto_fix_layout(
        name: Annotated[SceneName | None, Field(description="Saved scene name to repair.")] = None,
        dry_run: Annotated[Boolean, Field(description="Report defects without mutating.")] = False,
        repair_scope: Annotated[RepairScope, Field(description="Defect scope filter.")] = "all",
        aggressiveness: Annotated[Aggressiveness, Field(description="Expansion intensity.")] = "balanced",
        min_gap: Annotated[MinGap, Field(description="Sibling gap target (px).")] = 30.0,
        verbose: Annotated[Boolean, Field(description="Return full issue details.")] = False,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        """Diagnose and repair overlaps, clipped text, frame containment, and arrow routing safely."""
        def sync_progress(phase: int, total: int, msg: str):
            if ctx:
                try:
                    import anyio.from_thread
                    anyio.from_thread.run(ctx.report_progress, phase, total, msg)
                except Exception:
                    try:
                        import asyncio
                        loop = asyncio.get_running_loop()
                        loop.create_task(ctx.report_progress(phase, total, msg))
                    except Exception:
                        pass

        result = invoke(
            service.auto_fix_layout,
            name=name,
            dry_run=dry_run,
            repair_scope=repair_scope,
            aggressiveness=aggressiveness,
            min_gap=min_gap,
            progress_callback=sync_progress,
        )
        if verbose:
            return result
        res = dict(result)
        init_issues = res.get("initial_issues", [])
        unres_issues = res.get("unresolved_issues", [])
        fin_issues = res.get("final_issues", [])
        applied = res.pop("applied_changes", [])
        res["initial_issue_count"] = len(init_issues)
        res["unresolved_issue_count"] = len(unres_issues)
        res["issues_truncated"] = len(init_issues) > 5 or len(unres_issues) > 5
        res["initial_issues"] = init_issues[:5]
        res["unresolved_issues"] = unres_issues[:5]
        if "final_issues" in res:
            res["final_issues"] = fin_issues[:5]
        res["applied_change_count"] = len(applied)
        if "changed_element_ids" not in res:
            res["changed_element_ids"] = []
        return res

    @mcp.tool(
        title="Undo Last Mutation",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False
        ),
    )
    def undo() -> UndoResult:
        """Restore the active scene to the state before the latest mutation."""
        return invoke(service.undo)

    @mcp.resource("excalidraw://active/scene.json", mime_type=MIME_TYPE)
    def active_scene_json_resource() -> str:
        """Read the current in-memory active canvas scene as native Excalidraw JSON."""
        doc, _ = service.state.snapshot()
        import json
        return json.dumps(doc, separators=(",", ":"))

    @mcp.resource("excalidraw://active", mime_type=MIME_TYPE)
    def active_scene_resource() -> str:
        """Read the current in-memory active canvas scene."""
        doc, _ = service.state.snapshot()
        import json
        return json.dumps(doc, separators=(",", ":"))

    @mcp.resource("excalidraw://scenes/{name}.excalidraw", mime_type=MIME_TYPE)
    def saved_scene_resource(name: SceneName) -> str:
        """Read a validated saved scene without changing the active scene."""
        return invoke(service.read_saved_scene, name)

    @mcp.resource("excalidraw://fonts", mime_type="application/json")
    def fonts_resource() -> str:
        """Read discoverable fonts and semantic categories available on the server."""
        import json
        return json.dumps(invoke(service.list_fonts))

    @mcp.resource("excalidraw://guide/{topic}", mime_type="text/markdown")
    def diagram_guide_resource(topic: str) -> Any:
        """Read diagram guidelines for layout, spacing, colors, typography, and arrows."""
        from fastmcp.resources import ResourceContent, ResourceResult

        res = invoke(service.read_diagram_guide, topic=topic)
        guide = res.get("guide", {})

        def _render_topic(topic_dict: dict[str, Any], heading_level: int = 1) -> list[str]:
            prefix = "#" * heading_level
            sub_prefix = "#" * (heading_level + 1)
            out = [f"{prefix} {topic_dict.get('title', topic.title())}\n"]
            for sec_key, sec_val in topic_dict.items():
                if sec_key == "title":
                    continue
                sec_title = sec_key.replace("_", " ").title()
                out.append(f"{sub_prefix} {sec_title} (`{sec_key}`)\n")
                if isinstance(sec_val, list):
                    for item in sec_val:
                        out.append(f"- {item}")
                    out.append("")
                elif isinstance(sec_val, dict):
                    for k, v in sec_val.items():
                        if isinstance(v, dict):
                            details = ", ".join(f"{sk}={sv}" for sk, sv in v.items())
                            out.append(f"- **{k}**: {details}")
                        else:
                            out.append(f"- **{k}**: {v}")
                    out.append("")
                else:
                    out.append(f"{sec_val}\n")
            return out

        if isinstance(guide, dict):
            if "title" in guide:
                text_out = "\n".join(_render_topic(guide, heading_level=1)).strip()
            else:
                lines = ["# Diagram Design Guide\n"]
                for t_name, t_val in guide.items():
                    if isinstance(t_val, dict):
                        lines.extend(_render_topic(t_val, heading_level=2))
                text_out = "\n".join(lines).strip()
        else:
            text_out = str(guide)
        return ResourceResult([ResourceContent(content=text_out, mime_type="text/markdown")])

    @mcp.tool(title="Preview Canvas Image", annotations=READ_ONLY)
    def preview(
        scale: Annotated[PreviewScale, Field(description="Scale factor 0.25-4.0.")] = 1.0,
        padding: Annotated[PreviewPadding, Field(description="Margin around content (px).")] = 40,
        background: Annotated[Boolean, Field(description="Include canvas fill.")] = True,
        max_dimension: Annotated[PreviewMaxDimension, Field(description="Max side px (50-4096).")] = 1568,
        format: Annotated[PreviewFormat, Field(description="Output image format.")] = "png",
    ) -> Image:
        """Render an inline PNG or JPEG preview of the active scene for visual verification."""
        data = invoke(
            service.preview,
            scale=scale,
            padding=padding,
            background=background,
        )
        fmt = format.lower()
        if max_dimension is not None and max_dimension > 0:
            import io
            from PIL import Image as PILImage

            with PILImage.open(io.BytesIO(data)) as im:
                w, h = im.size
                needs_resize = max(w, h) > max_dimension
                needs_format_change = fmt == "jpeg"

                if needs_resize or needs_format_change:
                    if needs_resize:
                        ratio = max_dimension / max(w, h)
                        new_w = max(1, int(round(w * ratio)))
                        new_h = max(1, int(round(h * ratio)))
                        im = im.resize((new_w, new_h), PILImage.Resampling.LANCZOS)  # type: ignore[assignment]

                    out_buf = io.BytesIO()
                    if fmt == "jpeg":
                        if im.mode in ("RGBA", "LA", "P"):
                            rgb_im = PILImage.new("RGB", im.size, (255, 255, 255))
                            if im.mode == "P":
                                im = im.convert("RGBA")  # type: ignore[assignment]
                            rgb_im.paste(
                                im, mask=im.split()[-1] if "A" in im.mode else None
                            )
                            rgb_im.save(out_buf, format="JPEG", quality=85)
                        else:
                            im.save(out_buf, format="JPEG", quality=85)
                        data = out_buf.getvalue()
                    elif needs_resize:
                        im.save(out_buf, format="PNG")
                        data = out_buf.getvalue()

        return Image(data=data, format=fmt)

    @mcp.tool(
        title="Scene Storage & Sharing",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True
        ),
    )
    def scene_storage(
        action: Annotated[StorageAction, Field(description="Storage action.")] = "save",
        name: Annotated[SceneName | None, Field(description="Scene base name.")] = None,
        overwrite: Annotated[Boolean, Field(description="Overwrite existing saved file.")] = False,
        data: Annotated[str | None, Field(description="Raw JSON/Markdown to import.")] = None,
        mode: Annotated[Literal["replace", "merge"], Field(description="Import merge mode.")] = "replace",
        offset_x: Annotated[Coordinate, Field(description="Merge X offset.")] = 0.0,
        offset_y: Annotated[Coordinate, Field(description="Merge Y offset.")] = 0.0,
        format: Annotated[StorageFormat, Field(description="File format.")] = "excalidraw",
        directory: Annotated[str | None, Field(description="Workspace dir (obsidian save).")] = None,
    ) -> Any:
        """Save, load, list, export, import, or generate shareable URLs for diagrams."""
        if action == "save":
            if not name:
                raise ToolError("scene_storage(action='save') requires name parameter.")
            if format == "obsidian":
                return invoke(service.export_obsidian, name, directory=directory, overwrite=overwrite)
            return invoke(service.save, name, overwrite=overwrite)
        elif action == "load":
            if not name:
                raise ToolError("scene_storage(action='load') requires name parameter.")
            return invoke(service.load, name)
        elif action == "list":
            return invoke(service.list_saved_scenes)
        elif action == "export":
            if format == "obsidian":
                payload = invoke(service.export_scene, format="obsidian")
                snapshot_id = sha256(payload.encode("utf-8")).hexdigest()
                return EmbeddedResource(
                    type="resource",
                    resource=TextResourceContents(
                        uri=AnyUrl(f"excalidraw://export/{snapshot_id}/scene.excalidraw.md"),
                        mimeType="text/markdown",
                        text=payload,
                    ),
                )
            payload = invoke(service.export_scene)
            snapshot_id = sha256(payload.encode("utf-8")).hexdigest()
            return EmbeddedResource(
                type="resource",
                resource=TextResourceContents(
                    uri=AnyUrl(f"excalidraw://export/{snapshot_id}/scene.excalidraw"),
                    mimeType=MIME_TYPE,
                    text=payload,
                ),
            )
        elif action == "import":
            if not data:
                raise ToolError("scene_storage(action='import') requires data parameter.")
            return invoke(
                service.import_scene,
                data=data,
                mode=mode,
                offset_x=offset_x,
                offset_y=offset_y,
            )
        elif action == "share_url":
            return invoke(service.export_to_excalidraw_url, name=name)
        else:
            raise ToolError(f"Unsupported storage action: {action}")

    @mcp.tool(
        title="Export Diagram Image",
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    def export_diagram(
        name: Annotated[SceneName, Field(description="Output base filename.")],
        format: Annotated[Literal["png", "svg"], Field(description="Output format.")] = "png",
        directory: Annotated[str | None, Field(description="Workspace output dir.")] = None,
        scale: Annotated[PreviewScale, Field(description="PNG scale (0.25-4.0).")] = 1.0,
        padding: Annotated[PreviewPadding, Field(description="Canvas margin (px).")] = 40,
        background: Annotated[Boolean, Field(description="Include background fill.")] = True,
        overwrite: Annotated[Boolean, Field(description="Overwrite existing file.")] = False,
    ) -> PngExportResult | SvgExportResult:
        """Export the active scene to a standalone PNG or SVG image file on disk."""
        if format == "png":
            return invoke(
                service.export_png,
                name=name,
                directory=directory,
                scale=scale,
                padding=padding,
                background=background,
                overwrite=overwrite,
            )
        elif format == "svg":
            return invoke(
                service.export_svg,
                name=name,
                directory=directory,
                padding=padding,
                background=background,
                overwrite=overwrite,
            )
        raise ToolError(f"Unsupported export format '{format}'. Use 'png' or 'svg'.")

    if is_full:
        @mcp.tool(
            title="Generate Diagram",
            annotations=ToolAnnotations(
                readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False
            ),
        )
        def generate_diagram(
            format: Annotated[DiagramFormat, Field(description="Input syntax format.")] = "mermaid",
            mermaid_code: Annotated[str | None, Field(description="Mermaid flowchart/graph code.")] = None,
            prompt: Annotated[str | None, Field(description="Architecture DSL string.")] = None,
            nodes: Annotated[list[GraphNode] | None, Field(description="Graph node specs.")] = None,
            edges: Annotated[list[GraphEdge] | None, Field(description="Directed graph edges.")] = None,
            clusters: Annotated[list[GraphCluster] | None, Field(description="Frame clusters.")] = None,
            layout: Annotated[LayoutType, Field(description="Layout mode.")] = "layered",
            direction: Annotated[Direction | None, Field(description="Flow direction.")] = None,
            elbowed: Annotated[Boolean | None, Field(description="Orthogonal edges.")] = None,
            routing_mode: Annotated[RoutingMode | None, Field(description="Routing strategy.")] = None,
            roundness: Annotated[Roundness | None, Field(description="Corner style.")] = None,
            font_family: Annotated[FontFamily | None, Field(description="Label font.")] = None,
            font_size: Annotated[FontSize | None, Field(description="Font size px.")] = None,
            cycle_fallback: Annotated[Boolean, Field(description="Break graph cycles.")] = False,
            expected_revision: Annotated[int | None, Field(description="Concurrency revision.")] = None,
            strokeColor: Annotated[Color | None, Field(description="Border color.")] = None,
            backgroundColor: Annotated[Color | None, Field(description="Fill color.")] = None,
            fillStyle: Annotated[FillStyle | None, Field(description="Fill pattern.")] = None,
            strokeWidth: Annotated[StrokeWidth | None, Field(description="Border width px.")] = None,
            strokeStyle: Annotated[StrokeStyle | None, Field(description="Border style.")] = None,
            opacity: Annotated[Opacity | None, Field(description="Alpha 0-100.")] = None,
            roughness: Annotated[Roughness | None, Field(description="Sketch roughness.")] = None,
            ctx: Context | None = None,
        ) -> DiagramResult:
            """Generate a diagram from Mermaid, architecture shorthand, or graph specs (replaces active scene)."""
            _report_tool_progress(ctx, 10, 100, f"Initializing diagram generation for format='{format}'")
            style = _style_kwargs(
                strokeColor=strokeColor,
                backgroundColor=backgroundColor,
                fillStyle=fillStyle,
                strokeWidth=strokeWidth,
                strokeStyle=strokeStyle,
                opacity=opacity,
                roughness=roughness,
                font_family=font_family,
                font_size=font_size,
            )
            if format == "mermaid":
                if not mermaid_code or not mermaid_code.strip():
                    raise ToolError("generate_diagram(format='mermaid') requires non-empty mermaid_code parameter.")
                _report_tool_progress(ctx, 40, 100, "Parsing Mermaid syntax and computing layout")
                res = invoke(
                    service.draw_mermaid,
                    mermaid_code=mermaid_code,
                    direction=direction,
                    layout=layout,
                    elbowed=elbowed,
                    routing_mode=routing_mode,
                    roundness=roundness,
                    style=style or None,
                )
                _report_tool_progress(ctx, 100, 100, "Mermaid diagram generated successfully")
                return res
            elif format == "architecture":
                if not prompt or not prompt.strip():
                    raise ToolError("generate_diagram(format='architecture') requires non-empty prompt parameter.")
                _report_tool_progress(ctx, 40, 100, "Synthesizing architecture layout from prompt")
                res = invoke(service.draw_architecture, prompt, **style)
                _report_tool_progress(ctx, 100, 100, "Architecture diagram generated successfully")
                return res
            elif format == "graph":
                if nodes is None or edges is None:
                    raise ToolError("generate_diagram(format='graph') requires nodes and edges parameters.")
                _report_tool_progress(ctx, 40, 100, "Routing nodes, edges, and clusters into scene graph")
                res = invoke(
                    service.draw_graph,
                    [node.model_dump() if hasattr(node, "model_dump") else node for node in nodes],
                    [edge.model_dump() if hasattr(edge, "model_dump") else edge for edge in edges],
                    clusters=[cluster.model_dump() if hasattr(cluster, "model_dump") else cluster for cluster in clusters]
                    if clusters
                    else None,
                    layout=layout,
                    direction=direction or "horizontal",
                    elbowed=elbowed,
                    routing_mode=routing_mode,
                    roundness=roundness,
                    style=style or None,
                    font_family=font_family,
                    font_size=font_size,
                    cycle_fallback=cycle_fallback,
                    expected_revision=expected_revision,
                )
                _report_tool_progress(ctx, 100, 100, "Graph diagram generated successfully")
                return res
            else:
                raise ToolError(f"Unsupported diagram format: {format}")

    if is_full:
        @mcp.tool(
            title="Manage Element State",
            annotations=ToolAnnotations(
                readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
            ),
        )
        def manage_element_state(
            element_ids: Annotated[list[ElementId] | None, Field(description="Target element IDs.")] = None,
            action: Annotated[ElementStateAction, Field(description="State action.")] = "lock",
            group_id: Annotated[str | None, Field(description="Group ID (ungroup).")] = None,
            offset_x: Annotated[Coordinate, Field(description="Duplicate X offset.")] = 20.0,
            offset_y: Annotated[Coordinate, Field(description="Duplicate Y offset.")] = 20.0,
        ) -> Any:
            """Lock, unlock, group, ungroup, or duplicate active elements."""
            if action == "lock":
                return invoke(service.set_element_locked, element_ids or [], locked=True)
            elif action == "unlock":
                return invoke(service.set_element_locked, element_ids or [], locked=False)
            elif action in ("group", "ungroup"):
                return invoke(service.manage_groups, element_ids=element_ids, group_id=group_id, action=action)
            elif action == "duplicate":
                if not element_ids:
                    raise ToolError("manage_element_state(action='duplicate') requires element_ids parameter.")
                return invoke(service.duplicate_elements, element_ids=element_ids, offset_x=offset_x, offset_y=offset_y)
            else:
                raise ToolError(f"Unsupported element action: {action}")

    if is_full:
        @mcp.tool(
            title="Set Canvas Viewport",
            annotations=ToolAnnotations(
                readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
            ),
        )
        def set_viewport(
            scroll_x: Annotated[Coordinate | None, Field(description="Horizontal scroll offset.")] = None,
            scroll_y: Annotated[Coordinate | None, Field(description="Vertical scroll offset.")] = None,
            zoom: Annotated[Zoom | None, Field(description="Zoom factor 0.01-50.")] = None,
            background_color: Annotated[Color | None, Field(description="Canvas background color.")] = None,
            focus_element_ids: Annotated[list[ElementId] | None, Field(description="Element IDs to frame.")] = None,
            padding: Annotated[PreviewPadding, Field(description="Focus padding (px).")] = 50,
        ) -> ViewportResult | FocusResult:
            """Configure viewport scroll, zoom, canvas background color, or focus framing."""
            return invoke(
                service.set_viewport,
                scroll_x=scroll_x,
                scroll_y=scroll_y,
                zoom=zoom,
                background_color=background_color,
                focus_element_ids=focus_element_ids,
                padding=padding,
            )

    if is_full:
        @mcp.tool(
            title="Control Live Canvas Server",
            annotations=ToolAnnotations(
                readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True
            ),
        )
        def live_server(
            action: Annotated[LiveServerAction, Field(description="Server action.")] = "start",
            host: Annotated[str, Field(description="Bind host address.")] = "127.0.0.1",
            port: Annotated[Port, Field(description="TCP listen port.")] = 8080,
        ) -> LiveServerResult:
            """Start or stop the live browser WebSocket canvas preview server."""
            if action == "start":
                return invoke(service.start_live_server, host=host, port=port)
            elif action == "stop":
                return invoke(service.stop_live_server)
            else:
                raise ToolError(f"Unsupported live_server action: {action}")

    @mcp.resource("excalidraw://capabilities", mime_type="application/json")
    def capabilities_resource() -> str:
        """Read active server capabilities, toolset mode, and configuration metadata."""
        import json
        from .config import scene_directory, max_elements

        info = {
            "active_toolset": active_toolset,
            "session_id": service.session_id,
            "active_sessions": service.list_sessions(),
            "available_toolsets": ["core", "full"],
            "server_version": get_server_version(),
            "tool_count": 18 if is_full else 14,
            "capabilities": {
                "generators": (
                    ["mermaid", "architecture_dsl", "sugiyama_graph"] if is_full else []
                ),
                "export": ["png", "svg", "excalidraw_json", "obsidian_markdown"],
                "repair": "5-phase topological auto_fix_layout with rollback",
                "full_only_features": [
                    "generate_diagram",
                    "manage_element_state",
                    "set_viewport",
                    "live_server",
                ],
            },
            "config": {
                "scene_dir": str(scene_directory()),
                "max_elements": max_elements(),
            },
            "upgrade_instructions": "To enable advanced tools, set environment variable EXCALIDRAW_TOOLSET=full.",
        }
        return json.dumps(info, indent=2)

    # Register agent skills discovery index, individual skills, and task prompts
    from .skills import register_skills_mcp

    register_skills_mcp(mcp)

    _compact_registered_tool_schemas(mcp)

    class _HttpSecurityAndSessionMiddleware:
        """Enforce optional bearer auth and isolate per-session Streamable HTTP state."""

        def __init__(self, app: Any, scene_service: SceneService) -> None:
            self.app = app
            self.scene_service = scene_service

        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            if scope.get("type") != "http":
                await self.app(scope, receive, send)
                return

            from starlette.datastructures import Headers
            from starlette.responses import JSONResponse
            from excalidraw_mcp.service import reset_active_http_session, set_active_http_session

            path = scope.get("path", "")
            headers = Headers(scope=scope)
            expected_token = os.environ.get("EXCALIDRAW_HTTP_TOKEN", "").strip()
            if expected_token and path != "/health":
                token = headers.get("x-auth-token")
                auth_header = headers.get("authorization", "")
                if auth_header.startswith("Bearer "):
                    token = auth_header[7:].strip()
                if not token or not hmac.compare_digest(token, expected_token):
                    resp = JSONResponse({"error": "Unauthorized: invalid or missing token"}, status_code=401)
                    await resp(scope, receive, send)
                    return

            raw_sid = headers.get("mcp-session-id")
            sid = raw_sid.strip() if raw_sid and raw_sid.strip() else None
            method = scope.get("method", "").upper()
            token_ctx = set_active_http_session(sid)
            try:
                await self.app(scope, receive, send)
            finally:
                reset_active_http_session(token_ctx)
                if method == "DELETE" and sid:
                    self.scene_service.close_session(sid)

    orig_http_app = mcp.http_app

    def _secured_http_app(*args: Any, **kwargs: Any) -> Any:
        from starlette.middleware import Middleware

        if not kwargs.get("host_origin_protection"):
            allow_remote = os.environ.get("EXCALIDRAW_ALLOW_REMOTE", "").strip().lower() in (
                "1",
                "true",
                "yes",
            )
            kwargs["host_origin_protection"] = "auto" if allow_remote else True
        if kwargs.get("allowed_hosts") is None:
            env_hosts = [
                h.strip() for h in os.environ.get("EXCALIDRAW_HTTP_ALLOWED_HOSTS", "").split(",") if h.strip()
            ]
            if env_hosts:
                kwargs["allowed_hosts"] = env_hosts
        if kwargs.get("allowed_origins") is None:
            env_origins = [
                o.strip() for o in os.environ.get("EXCALIDRAW_HTTP_ALLOWED_ORIGINS", "").split(",") if o.strip()
            ]
            if env_origins:
                kwargs["allowed_origins"] = env_origins

        existing_mw = list(kwargs.get("middleware") or [])
        existing_mw.append(Middleware(_HttpSecurityAndSessionMiddleware, scene_service=service))
        kwargs["middleware"] = existing_mw
        return orig_http_app(*args, **kwargs)

    mcp.http_app = _secured_http_app  # type: ignore[method-assign]

    @mcp.custom_route("/health", methods=["GET"])
    async def health_check(request: Any) -> Any:
        """Health check endpoint for container probes and uptime monitors."""
        from starlette.responses import JSONResponse

        return JSONResponse({"status": "healthy", "version": get_server_version()})

    return mcp


mcp = create_server()


def _is_loopback_host(host: str) -> bool:
    """Determine whether a host address is a local loopback interface."""
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        import ipaddress

        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _build_argument_parser() -> Any:
    """Build the command-line argument parser for exca-mcp."""
    import argparse
    import os

    parser = argparse.ArgumentParser(
        prog="exca-mcp",
        description="Excalidraw MCP Server: programmatic diagram generation, inspection, and repair.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {get_server_version()}",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default=os.getenv("EXCALIDRAW_TRANSPORT", "stdio"),
        help="Transport protocol to use: 'stdio' (default) or 'streamable-http'",
    )
    parser.add_argument(
        "--host",
        default=os.getenv("EXCALIDRAW_HOST", "127.0.0.1"),
        help="Host address to bind HTTP transport (default: 127.0.0.1; never binds to 0.0.0.0 by default)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("EXCALIDRAW_PORT", "8000")),
        help="Port to bind HTTP transport (default: 8000)",
    )
    parser.add_argument(
        "--path",
        default=os.getenv("EXCALIDRAW_HTTP_PATH", None),
        help="Custom HTTP endpoint path (optional, defaults to '/mcp')",
    )
    subparsers = parser.add_subparsers(dest="subcommand", title="subcommands")
    subparsers.add_parser(
        "install-skills",
        help="Install agent skills into Claude Code, Cursor, Windsurf, or custom directory.",
    )
    subparsers.add_parser(
        "print-config",
        help="Print copy-pasteable MCP client configuration snippets (Claude, Cursor, Zed, Windsurf, OpenCode).",
    )
    subparsers.add_parser(
        "doctor",
        help="Run non-destructive diagnostics on Python runtime, TrueType fonts, scene storage, and skills.",
    )
    return parser


def parse_cli_args(args: list[str]) -> Any:
    """Parse and validate command-line arguments."""
    parser = _build_argument_parser()
    parsed = parser.parse_args(args)
    if parsed.port < 1 or parsed.port > 65535:
        parser.error(f"Invalid port: {parsed.port}. Port must be between 1 and 65535.")
    return parsed


def main(argv: list[str] | None = None) -> None:
    """Run the MCP server (stdio or streamable-http) or CLI subcommands."""
    import sys

    if argv is None:
        if (
            any(arg.startswith(("-W", "--import-mode", "--capture")) for arg in sys.argv[1:])
            or "pytest" in sys.argv[0]
            or "unittest" in sys.argv[0]
            or (sys.argv[1:] and sys.argv[1] == "discover")
        ):
            args = []
        else:
            args = sys.argv[1:]
    else:
        args = argv

    if args and args[0] == "install-skills":
        from .installer import run_install_skills_cli

        sys.exit(run_install_skills_cli(args[1:]))

    if args and args[0] == "print-config":
        from .config_printer import run_config_printer_cli

        sys.exit(run_config_printer_cli(args[1:]))

    if args and args[0] == "doctor":
        from .doctor import run_doctor_cli

        sys.exit(run_doctor_cli(args[1:]))

    opts = parse_cli_args(args)

    if opts.transport == "streamable-http":
        has_token = bool(os.getenv("EXCALIDRAW_HTTP_TOKEN", "").strip())
        if not _is_loopback_host(opts.host) and not has_token:
            sys.stderr.write(
                f"WARNING: Excalidraw MCP server is binding to non-loopback address '{opts.host}'. "
                "The server does not enforce authentication without EXCALIDRAW_HTTP_TOKEN. "
                "Ensure it is protected by a network firewall, reverse proxy, or VPC boundary.\n"
            )
            sys.stderr.flush()

        run_kwargs: dict[str, Any] = {
            "transport": "streamable-http",
            "host": opts.host,
            "port": opts.port,
        }
        if opts.path:
            run_kwargs["path"] = opts.path
        mcp.run(show_banner=False, **run_kwargs)
    else:
        mcp.run(show_banner=False)


def run():
    """Run the installed stdio MCP server."""
    mcp.run(show_banner=False)


if __name__ == "__main__":
    main()
