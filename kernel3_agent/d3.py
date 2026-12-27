"""P0 mock 3D evolution (ARCH §4.2)."""
def render_3d(event_ids: list[str]) -> dict:
    return {"frames": len(event_ids), "mode": "mock", "ids": event_ids[:5]}
