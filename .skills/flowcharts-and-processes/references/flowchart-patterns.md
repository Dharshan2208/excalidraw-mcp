# Flowchart Patterns & Geometry Templates

## Pattern 1: Retry Loop Around Perimeter (Top-to-Bottom)

Keep the golden-path spine centered vertically (`x=240`) and send retry loops cleanly down the **left** perimeter (`source_face="left"`, `target_face="left"`) while putting failure escalation to the **right**:

```json
batch_mutate(operations=[
  {"action": "add_rectangle", "client_id": "start", "x": 240, "y": 60, "w": 160, "h": 55, "roundness": "round", "label": "Start Job", "backgroundColor": "#e6fcf5", "strokeColor": "#0ca678"},
  {"action": "add_rectangle", "client_id": "exec", "x": 240, "y": 175, "w": 160, "h": 65, "roundness": "adaptive", "label": "Call Payment API", "backgroundColor": "#e7f5ff", "strokeColor": "#1971c2"},
  {"action": "add_diamond", "client_id": "ok", "x": 220, "y": 300, "w": 200, "h": 115, "label": "Charge Succeeded?", "backgroundColor": "#fff9db", "strokeColor": "#f08c00"},
  {"action": "add_rectangle", "client_id": "done", "x": 240, "y": 480, "w": 160, "h": 55, "roundness": "round", "label": "Mark Paid", "backgroundColor": "#ebfbee", "strokeColor": "#2f9e44"},
  {"action": "add_diamond", "client_id": "can_retry", "x": 510, "y": 300, "w": 190, "h": 115, "label": "Retries < 3?", "backgroundColor": "#fff9db", "strokeColor": "#f08c00"},
  {"action": "add_rectangle", "client_id": "fail", "x": 525, "y": 480, "w": 160, "h": 55, "roundness": "round", "label": "Dead Letter", "backgroundColor": "#fff5f5", "strokeColor": "#e03131"},
  {"action": "connect", "source_id": "client:start", "target_id": "client:exec", "elbowed": True, "source_face": "bottom", "target_face": "top"},
  {"action": "connect", "source_id": "client:exec", "target_id": "client:ok", "elbowed": True, "source_face": "bottom", "target_face": "top"},
  {"action": "connect", "source_id": "client:ok", "target_id": "client:done", "label": "Yes", "elbowed": True, "source_face": "bottom", "target_face": "top"},
  {"action": "connect", "source_id": "client:ok", "target_id": "client:can_retry", "label": "No", "elbowed": True, "source_face": "right", "target_face": "left"},
  {"action": "connect", "source_id": "client:can_retry", "target_id": "client:exec", "label": "Retry (Backoff)", "elbowed": True, "strokeStyle": "dashed", "source_face": "top", "target_face": "right"},
  {"action": "connect", "source_id": "client:can_retry", "target_id": "client:fail", "label": "Exhausted", "elbowed": True, "source_face": "bottom", "target_face": "top"}
])
```

## Pattern 2: Horizontal CI/CD Stage Pipeline (Left-to-Right)

- Place stages sequentially at `x = 80, 320, 560, 800`, uniform `y = 180`, `w = 160, h = 70`.
- Place quality gates as `diamond` (`w = 190, h = 115`, centered at same `y - 22` so vertical midline aligns).
- Drop rejection terminals below (`y = 360`) via `source_face="bottom"`, `target_face="top"` labeled `"Failed"`.

## Font Parameter Reminder

Always pass `font_family="sans"` or `"hand"` or `"code"` (snake_case), never `fontFamily`.
