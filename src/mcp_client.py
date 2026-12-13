"""
Asynchronous YouGile MCP Client.
Communicates via JSON-RPC 2.0 Streamable HTTP POST.
Uses standard library urllib in asyncio thread pool for zero external dependency lock-in.
"""
import asyncio
import json
import logging
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class YouGileMCPClient:
    def __init__(self, endpoint: str, auth_token: str):
        self.endpoint = endpoint
        self.auth_token = auth_token
        self._tools_cache: Optional[List[Dict[str, Any]]] = None
        self._req_id = 0

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def _sync_request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint,
            data=data,
            headers={
                "Authorization": self.auth_token,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read().decode("utf-8")
                if not body.strip():
                    return {"result": {}}
                return json.loads(body)
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8")
            logger.error(f"HTTPError {e.code}: {err_body}")
            try:
                data = json.loads(err_body)
                err_msg = data.get("error", {}).get("message", "")
                if "No open YouGile tab is serving this MCP connection" in err_msg:
                    data["error"]["message"] = (
                        "Вкладка YouGile закрыта или не активна в браузере.\n\n"
                        "💡 Интеграция YouGile MCP работает через живую сессию браузера. "
                        "Пожалуйста, откройте сайт yougile.com на компьютере, войдите в аккаунт и оставьте вкладку открытой, "
                        "после чего повторите команду."
                    )
                return data
            except Exception:
                return {
                    "error": {
                        "code": -32000,
                        "message": f"HTTP {e.code}: {e.reason}",
                    }
                }
        except Exception as e:
            logger.error(f"MCP Request failed: {e}")
            return {"error": {"code": -32000, "message": str(e)}}

    async def _post(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await asyncio.to_thread(self._sync_request, payload)

    async def list_tools(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """Fetch all available tools from the MCP server."""
        if self._tools_cache is not None and not force_refresh:
            return self._tools_cache

        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/list",
            "params": {},
        }
        res = await self._post(payload)
        if "result" in res and "tools" in res["result"]:
            self._tools_cache = res["result"]["tools"]
            return self._tools_cache
        logger.error(f"Failed to fetch tools: {res.get('error')}")
        return []

    async def call_tool(
        self, tool_name: str, arguments: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Call a specific tool on the MCP server."""
        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments or {},
            },
        }
        res = await self._post(payload)
        if "error" in res:
            return {
                "success": False,
                "error": res["error"].get("message", "Unknown MCP error"),
                "raw": res,
            }
        result = res.get("result", {})
        # Flatten content if returned in MCP standard format
        content_items = result.get("content", [])
        text_output = ""
        for item in content_items:
            if isinstance(item, dict) and item.get("type") == "text":
                text_output += item.get("text", "")

        return {
            "success": True,
            "text": text_output,
            "data": result,
            "raw": res,
        }
