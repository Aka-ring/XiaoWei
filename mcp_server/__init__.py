"""小微 MCP 协议服务 (ARCH2 §4).

真实 JSON-RPC 2.0:
  - stdio: 行分隔 JSON-RPC, 供本地/CI/Claude Desktop 接入
  - SSE: FastAPI /mcp/sse + /mcp/messages (云端同源)
  - 方法: initialize, ping, tools/list, tools/call, resources/list, resources/read
"""
