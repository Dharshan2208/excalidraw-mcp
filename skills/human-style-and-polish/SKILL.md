---
name: human-style-and-polish
description: Refine an Excalidraw diagram's visual polish, typography hierarchy, color harmony (60-30-10), whitespace, roughness, and hand-drawn readability. Use whenever a draft looks cluttered, flat, overly clinical, hard to scan, or when applying or reviewing visual design, font families, and palette choices.
---

# Human Style & Visual Polish

Great hand-drawn diagrams guide the eye within three seconds through disciplined contrast, clear type hierarchy, and intentional breathing room.

## 1. Typography Hierarchy & Font Selection

Apply clear scale steps so titles, containers, components, and metadata read effortlessly at zoom-to-fit:
- **Canvas Title**: `font_size=28–32`, `#1e1e1e`, `font_family="hand"` (or `"excalifont"`).
- **Canvas Subtitle**: `font_size=14–16`, `#495057`.
- **Shape Primary Labels**: `font_size=16`, concise 1–3 words on line 1 (`\n` optional short role/protocol subtitle at most). Set `font_family="sans"` or `"hand"` (always snake_case `font_family`).
- **Connector Labels & Code/Schema Notes**: `font_size=13–14` (`font_family="code"` for routes, tables, snippets, HTTP verbs).

Always inspect `font_family` options via resource `excalidraw://fonts` or `inspect_scene(mode="resource", resource_uri="excalidraw://fonts")`.

## 2. Hand-Drawn Warmth vs Crisp Structure

- Set `roughness=1` (standard Excalidraw hand-drawn feel) and `strokeWidth=2` on primary boxes so diagrams feel human-sketched and inviting. Reserve `roughness=0` solely for architectural outer frames or dense code blocks if clean rectangles read better.
- Keep `roundness="adaptive"` for standard rectangular cards (`roundness="round"` exclusively for start/end pills and tags).
- Use `fillStyle="solid"` for primary active components, `fillStyle="hachure"` sparingly to show cached/transient/optional elements, and `strokeStyle="dashed"` exclusively on async/optional connectors.

## 3. Disciplined 60-30-10 Color & Contrast

- **60% Neutrals**: Canvas `#ffffff`, container frames `#f8f9fa` (`strokeColor="#868e96"`), borders/text `#1e1e1e`–`#495057`.
- **30% Structural Primary**: Soft pastel fills (`#e7f5ff`/`#1971c2`, `#e3fafc`/`#0c8599`) so dark `#1e1e1e` labels retain high contrast.
- **10% Semantic Accents**: Mint `#ebfbee`/`#2f9e44` (data), Warm Amber `#fff9db`/`#f08c00` (queues/decisions), Coral `#fff5f5`/`#e03131` (external/alerts).
- Never assign every microservice a random neon hue: color encodes architectural role, not arbitrary decoration.
- For dark themes, query `excalidraw://theme/dark` (`#121212` canvas, light `#f8f9fa` strokes) rather than guessing hex inversion.

## 4. Breathing Room & Decluttering

- Leave `>= 30px` whitespace between sibling nodes and `>= 40px` margin inside every frame so connector labels never collide with box corners.
- Target **35–45% whitespace** across the viewport; crowded canvases fail faster than under-annotated ones.

## Good vs Bad Polish Example

**Bad** (garish neon fill, unreadable light stroke, robotic `roughness=0` everywhere):
```json
update_element(element_id=svc, backgroundColor="#00ffff", strokeColor="#ffff00", roughness=0)
```

**Good** (high-contrast soft semantic fill, hand-drawn warmth, explicit subtitle formatting via `update_element`):
```json
update_element(element_id=svc, backgroundColor="#e7f5ff", strokeColor="#1971c2", roughness=1, roundness="adaptive", font_family="sans", font_size=16, label="Billing API\nREST / JSON")
```

Consult [references/palette-catalog.md](references/palette-catalog.md) and [references/anti-patterns.md](references/anti-patterns.md) before finalizing palette or diagnosing visual clutter.
