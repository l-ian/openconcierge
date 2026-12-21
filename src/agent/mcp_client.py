import json
import logging
from typing import Any

import httpx2

logger = logging.getLogger(__name__)

MCP_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


class MCPClient:
    """Async HTTP client for the OpenConcierge MCP server."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        timeout: float = 30.0,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._owns_client = http_client is None
        self._client = http_client or httpx2.AsyncClient(
            base_url=self.base_url,
            timeout=httpx2.Timeout(timeout),
        )
        self._request_id = 0

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    async def _rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        response = await self._client.post(
            "/mcp",
            headers=MCP_HEADERS,
            json={
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": method,
                "params": params or {},
            },
        )
        response.raise_for_status()
        payload = response.json()
        if "error" in payload:
            err = payload["error"]
            raise RuntimeError(f"MCP JSON-RPC error ({err.get('code')}): {err.get('message')}")
        return payload.get("result", {})

    async def list_tools(self) -> list[dict[str, Any]]:
        """Retrieve all tool definitions exposed by the MCP server."""
        result = await self._rpc("tools/list")
        return list(result.get("tools", []))

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke an MCP tool and return its structured JSON result."""
        try:
            result = await self._rpc(
                "tools/call",
                {"name": name, "arguments": arguments or {}},
            )
        except Exception as exc:
            logger.exception("Failed calling MCP tool '%s'", name)
            return {"status": "error", "message": f"MCP tool call failed: {exc}"}

        if "structuredContent" in result and isinstance(result["structuredContent"], dict):
            return result["structuredContent"]

        content_blocks = result.get("content", [])
        if content_blocks and isinstance(content_blocks[0], dict):
            text = content_blocks[0].get("text", "")
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                return {
                    "status": "error" if result.get("isError") else "ok",
                    "message": text,
                }

        return {
            "status": "error" if result.get("isError") else "ok",
            "result": result,
        }

    async def log_activity(
        self,
        *,
        user_id: int | None,
        action: str,
        outcome: str,
        input_tokens: int,
        output_tokens: int,
    ) -> None:
        """Send turn metrics and outcome to /internal/activity-log."""
        try:
            response = await self._client.post(
                "/internal/activity-log",
                json={
                    "user_id": user_id,
                    "action": action,
                    "outcome": outcome,
                    "input_tokens": int(input_tokens),
                    "output_tokens": int(output_tokens),
                },
            )
            response.raise_for_status()
        except Exception as exc:
            logger.warning("Failed to record activity log: %s", exc)
