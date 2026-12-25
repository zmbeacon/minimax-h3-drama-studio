"""
Local HTTP bridge wrapping Google's official `colab_mcp` WebSocket server (v2.0 Security-Hardened).
- Uses ONLY dependencies already bundled in official `colab-mcp` (starlette + uvicorn)
- Preserves `?authuser=1` so the user's Colab Pro account opens directly
- Binds strictly to 127.0.0.1 and blocks DNS-rebinding (Host allowlist) & cross-origin browser CSRF (Origin guard)
"""
import argparse
import json
import sys
import traceback
import webbrowser
from contextlib import asynccontextmanager

sys.dont_write_bytecode = True

import uvicorn
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from colab_mcp.websocket_server import ColabWebSocketServer, COLAB, SCRATCH_PATH
from colab_mcp.session import ColabProxyClient


class LocalhostSecurityMiddleware(BaseHTTPMiddleware):
    """Blocks browser-based DNS rebinding & cross-origin CSRF against localhost bridge."""

    def __init__(self, app, http_port: int):
        super().__init__(app)
        self.allowed_hosts = {f"127.0.0.1:{http_port}", f"localhost:{http_port}", "127.0.0.1", "localhost"}

    async def dispatch(self, request: Request, call_next):
        host = (request.headers.get("host") or "").lower().strip()
        if host not in self.allowed_hosts:
            return JSONResponse({"error": "Forbidden host"}, status_code=403)
        origin = request.headers.get("origin")
        if origin:
            return JSONResponse({"error": "Cross-origin browser requests rejected"}, status_code=403)
        return await call_next(request)


class ColabBridgeState:
    def __init__(self, notebook_url: str | None = None, authuser: int = 0, open_now: bool = False):
        self.notebook_url = notebook_url
        self.authuser = authuser
        self.open_now = open_now
        self.wss: ColabWebSocketServer | None = None
        self.proxy_client: ColabProxyClient | None = None
        self.connect_url: str = ""

    def build_colab_url(self) -> str:
        base = self.notebook_url or f"{COLAB}{SCRATCH_PATH}?authuser={self.authuser}"
        base = base.split("#", 1)[0]
        return f"{base}#mcpProxyToken={self.wss.token}&mcpProxyPort={self.wss.port}"

    async def start(self):
        self.wss = ColabWebSocketServer()
        await self.wss.__aenter__()
        self.proxy_client = ColabProxyClient(self.wss)
        await self.proxy_client.__aenter__()
        self.connect_url = self.build_colab_url()
        print(json.dumps({
            "event": "ready",
            "ws_port": self.wss.port,
            "notebook_base": self.connect_url.split("#", 1)[0],
        }, ensure_ascii=False), flush=True)
        if self.open_now:
            webbrowser.open_new(self.connect_url)

    async def stop(self):
        if self.proxy_client:
            await self.proxy_client.__aexit__(None, None, None)
        if self.wss:
            await self.wss.__aexit__(None, None, None)


STATE: ColabBridgeState | None = None


async def handle_status(request: Request):
    connected = bool(STATE and STATE.proxy_client and STATE.proxy_client.is_connected())
    return JSONResponse({
        "connected": connected,
        "ws_port": STATE.wss.port if STATE and STATE.wss else None,
        "notebook_base": STATE.connect_url.split("#", 1)[0] if STATE and STATE.connect_url else "",
    })


async def handle_open(request: Request):
    try:
        data = await request.json()
    except Exception:
        data = {}
    if data.get("notebook_url"):
        url = str(data["notebook_url"]).strip()
        if not url.startswith("https://colab.research.google.com/"):
            return JSONResponse({"error": "Only official colab.research.google.com URLs allowed"}, status_code=400)
        STATE.notebook_url = url
        STATE.connect_url = STATE.build_colab_url()
    if data.get("open_browser", True):
        webbrowser.open_new(STATE.connect_url)
    return JSONResponse({
        "opened": True,
        "connected": bool(STATE.proxy_client and STATE.proxy_client.is_connected()),
    })


async def handle_list_tools(request: Request):
    if not STATE.proxy_client or not STATE.proxy_client.is_connected():
        return JSONResponse({"error": "Not connected to Colab UI"}, status_code=503)
    try:
        async with STATE.proxy_client.client_factory() as client:
            tools = await client.list_tools()
            out = [
                {
                    "name": t.name,
                    "description": t.description,
                    "inputSchema": getattr(t, "inputSchema", None),
                }
                for t in tools
            ]
            return JSONResponse({"tools": out})
    except Exception as e:
        return JSONResponse({"error": str(e), "trace": traceback.format_exc()}, status_code=500)


async def handle_call_tool(request: Request):
    if not STATE.proxy_client or not STATE.proxy_client.is_connected():
        return JSONResponse({"error": "Not connected to Colab UI"}, status_code=503)
    body = await request.json()
    name = body.get("name")
    arguments = body.get("arguments") or {}
    if not name:
        return JSONResponse({"error": "Missing tool name"}, status_code=400)
    try:
        async with STATE.proxy_client.client_factory() as client:
            res = await client.call_tool(name, arguments)
            items = []
            content = getattr(res, "content", res)
            if isinstance(content, list):
                for c in content:
                    items.append(c.model_dump() if hasattr(c, "model_dump") else str(c))
            else:
                items.append(str(content))
            return JSONResponse({
                "ok": True,
                "is_error": getattr(res, "is_error", False),
                "content": items,
            })
    except Exception as e:
        return JSONResponse({"error": str(e), "trace": traceback.format_exc()}, status_code=500)


@asynccontextmanager
async def lifespan(app):
    await STATE.start()
    try:
        yield
    finally:
        await STATE.stop()


def main():
    global STATE
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-port", type=int, default=18765)
    parser.add_argument("--notebook-url", type=str, default=None)
    parser.add_argument("--authuser", type=int, default=0)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()

    STATE = ColabBridgeState(
        notebook_url=args.notebook_url,
        authuser=args.authuser,
        open_now=args.open,
    )
    app = Starlette(
        routes=[
            Route("/status", handle_status, methods=["GET"]),
            Route("/open", handle_open, methods=["POST"]),
            Route("/tools", handle_list_tools, methods=["GET"]),
            Route("/call", handle_call_tool, methods=["POST"]),
        ],
        lifespan=lifespan,
    )
    app.add_middleware(LocalhostSecurityMiddleware, http_port=args.http_port)
    uvicorn.run(app, host="127.0.0.1", port=args.http_port, log_level="warning")


if __name__ == "__main__":
    main()
