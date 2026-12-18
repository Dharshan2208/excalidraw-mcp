# Canonical Semantic Color Palette (60-30-10 Rule)

All skills share this single color vocabulary so diagrams remain cohesive across planning, authoring, and visual polish.

## Light Canvas Defaults (Recommended)

- **Canvas Background**: `#ffffff`
- **Primary Titles & Text**: `#1e1e1e` (subtitles/annotations `#495057`)
- **Default Connector Stroke**: `#495057`

| Role | Proportion | Fill (`backgroundColor`) | Stroke (`strokeColor`) | Common Component Types |
| :--- | :--- | :--- | :--- | :--- |
| Frame / Cluster Boundary | 60% Neutral | `#f8f9fa` | `#868e96` | VPC, Zone, Tier Frame, Swimlane |
| Primary Service / Process | 30% Structural | `#e7f5ff` | `#1971c2` | API Service, Worker, Core Process Step |
| Edge / Gateway / UI | 30% Structural | `#e3fafc` | `#0c8599` | Web SPA, Load Balancer, API Gateway |
| Start Pill / Entry | 10% Accent | `#e6fcf5` | `#0ca678` | Flowchart Start Pill |
| Persistence / Success | 10% Accent | `#ebfbee` | `#2f9e44` | Postgres, S3, Redis, Success Terminal |
| Queue / Decision / Async | 10% Accent | `#fff9db` | `#f08c00` | Kafka, SQS, Decision Diamond, Caution |
| External / Security / Alert | 10% Accent | `#fff5f5` | `#e03131` | 3rd-Party SaaS, Firewall/Auth, Failure Terminal |

## Contrast & Dark Mode Notes

- Keep fill tones soft pastels with `#1e1e1e` labels for WCAG-friendly contrast; avoid dark saturated fills under dark text.
- When designing on dark themes, read `excalidraw://theme/dark` (`#121212` canvas, `#f8f9fa` foreground, muted vibrant strokes) via `inspect_scene(mode="resource", resource_uri="excalidraw://theme/dark")` instead of manually inverting hex codes.
