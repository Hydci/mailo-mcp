"""Forward only the public MCP and OAuth resources to the official local app."""
from aiohttp import ClientError, ClientTimeout, web
from yarl import URL

SERVICE = "http://25ec8f18-mailo-mcp:8787"
MCP = "/mailoconnect"
ROUTES = {
    MCP: {"GET", "POST", "DELETE"},
    MCP + "/authorize": {"GET", "POST"},
    MCP + "/confirm": {"GET", "POST"},
    MCP + "/register": {"POST"},
    MCP + "/token": {"POST"},
    "/.well-known/oauth-authorization-server" + MCP: {"GET"},
    "/.well-known/oauth-protected-resource" + MCP: {"GET"},
}
INCOMING = ("Accept", "Content-Type", "Origin", "MCP-Protocol-Version", "Mcp-Session-Id")
OUTGOING = ("Content-Type", "Location", "WWW-Authenticate", "Mcp-Session-Id",
            "Content-Security-Policy", "Referrer-Policy", "X-Content-Type-Options",
            "Cache-Control", "Pragma", "Allow", "Retry-After")


async def forward(request, session):
    path = request.path
    if path not in ROUTES:
        return web.Response(status=404)
    if request.method not in ROUTES[path]:
        return web.Response(status=405)
    if request.headers.get("Content-Encoding"):
        return web.Response(status=415)
    limit = 512000 if path == MCP else 16384
    if (request.content_length or 0) > limit or len(request.query_string) > 16384:
        return web.Response(status=413)
    body = bytearray()
    async for part in request.content.iter_chunked(8192):
        body.extend(part)
        if len(body) > limit:
            return web.Response(status=413)
    headers = {k: request.headers[k] for k in INCOMING if k in request.headers}
    headers["Host"] = request.host
    # The app checks Host against the configured public origin. Never forward HA
    # cookies, Supervisor headers, or HA JWTs to the app.
    auth = request.headers.get("Authorization", "")
    if path == MCP and auth.lower().startswith("bearer ") and "." not in auth:
        headers["Authorization"] = auth
    if path == MCP + "/token" and auth.lower().startswith("basic "):
        headers["Authorization"] = auth
    # Use a fixed authority and a known path. Never join arbitrary user URLs.
    target = URL(SERVICE + path).with_query(request.rel_url.query)
    try:
        async with session.request(request.method, target, headers=headers,
                                   data=bytes(body), allow_redirects=False,
                                   timeout=ClientTimeout(total=100, connect=5)) as res:
            returned = {k: res.headers[k] for k in OUTGOING if k in res.headers}
            return web.Response(status=res.status, body=await res.read(), headers=returned)
    except (ClientError, TimeoutError):
        return web.Response(status=503, text="Mailo MCP indisponible. Vérifiez le démarrage de l’application.")
