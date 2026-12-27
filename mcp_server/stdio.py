"""MCP stdio transport: 行分隔 JSON-RPC 2.0 (供本地/CI/Claude Desktop)."""
from __future__ import annotations

import json
import sys

from mcp_server.protocol import handle


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if isinstance(req, list):
                resp = [handle(r) for r in req]
            else:
                resp = handle(req)
        sys.stdout.write(json.dumps(resp, ensure_ascii=False, default=str) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
