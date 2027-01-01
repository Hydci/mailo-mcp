"""One OAuth resource per Home Assistant instance. No external listener."""
import asyncio
import base64
import hashlib
import html
import json
import logging
import re
import secrets
import time
from urllib.parse import parse_qsl, urlencode, urlsplit

from aiohttp import BasicAuth, web
from .const import MCP, ROUTES
from .rpc import RPC

PROTECTED = "/.well-known/oauth-protected-resource" + MCP
ISSUER = "/.well-known/oauth-authorization-server" + MCP
CALLBACK = re.compile(r"https://chatgpt\.com/(?:connector_platform_oauth_redirect|connector/oauth/[a-zA-Z0-9_-]+)")
MISTRAL_CALLBACK = "https://callback.mistral.ai/v1/integrations_auth/oauth2_callback"
CLIENT_ORIGINS = ("https://chatgpt.com", "https://vibe.mistral.ai", "https://chat.mistral.ai",
                  "https://callback.mistral.ai")
LIMIT = 100  # registered clients, and authorizations in progress
METHODS = ["client_secret_post", "client_secret_basic", "none"]
key = secrets.token_urlsafe
_LOGGER = logging.getLogger(__name__)


def valid_callback(uri):
    return isinstance(uri, str) and (uri == MISTRAL_CALLBACK or CALLBACK.fullmatch(uri) is not None)


def origin(raw):
    url = urlsplit(raw.strip())
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.path not in ("", "/") or url.query or url.fragment
            or not re.fullmatch(r"[a-z0-9.-]+(:[0-9]{1,5})?", url.netloc.lower())
            or "." not in url.hostname or url.port == 0):
        raise ValueError()
    return "https://" + url.netloc.lower()


def digest(value):
    return base64.urlsafe_b64encode(hashlib.sha256(value.encode()).digest()).decode().rstrip("=")


def fail(reason="invalid_request", status=400):
    return web.json_response({"error": reason}, status=status)


def fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError()
    return result


class Endpoint:
    def __init__(self, cfg, execute, data, save):
        self.site = origin(cfg["origin"])
        self.url = self.site + MCP
        self.write = cfg.get("write", False)
        self.rpc = RPC(cfg, execute)
        self.save = save
        self.data = data
        self.clients = data.setdefault("clients", {})
        self.tokens = data.setdefault("tokens", {})
        self.pending = {}
        self.codes = {}
        self.pin = None
        self.lock = asyncio.Lock()
        self.active = True

    def pairing(self):
        pin = key(24)
        self.pin = (digest(pin), time.time() + 300)
        return pin

    async def revoke(self):
        async with self.lock:
            self.pin = None
            self.tokens.clear()
            self.clients.clear()
            self.codes.clear()
            self.pending.clear()
            await self.save(self.data)

    async def handle(self, request):
        path = request.path
        if request.method not in ROUTES.get(path, ()):
            return fail(status=405)
        if "https://" + request.host.lower() != self.site:
            _LOGGER.warning("OAuth %s %s: host mismatch", request.method, path)
            return fail("invalid_host", 403)
        if request.headers.get("Origin") not in (None, self.site, *CLIENT_ORIGINS):
            _LOGGER.warning("OAuth %s %s: %s origin rejected", request.method, path,
                            "null" if request.headers.get("Origin") == "null" else "foreign")
            return fail("invalid_origin", 403)
        if request.headers.get("Content-Encoding"):
            _LOGGER.warning("OAuth %s %s: unsupported content encoding", request.method, path)
            return fail("unsupported_content_encoding", 415)
        limit = 512000 if path == MCP else 16384
        if len(request.query_string) > 16384 or (request.content_length or 0) > limit:
            return fail(status=413)
        body = bytearray()
        async for part in request.content.iter_chunked(8192):
            body.extend(part)
            if len(body) > limit:
                return fail(status=413)
        if not self.active:
            return fail(status=503)
        if path == MCP:
            kind, _, token = request.headers.get("Authorization", "").partition(" ")
            item = self.tokens.get(digest(token))
            if kind.lower() != "bearer" or not item or item["kind"] != "access" or item["exp"] <= time.time():
                return web.json_response({"error": "invalid_token"}, status=401, headers={
                    "WWW-Authenticate": f'Bearer resource_metadata="{self.site}{PROTECTED}", scope="mail"',
                    "Cache-Control": "no-store"})
            return await self.rpc.handle(request, body)
        async with self.lock:
            if not self.active:
                return fail(status=503)
            try:
                result = await self.oauth(request, body)
            except (ValueError, KeyError, TypeError, RecursionError) as exc:
                # Do not log request URLs, headers, form contents or credentials.
                _LOGGER.warning("OAuth %s %s: invalid request (%s)",
                                request.method, path, type(exc).__name__)
                result = fail()
            if result.status >= 400 and path in (MCP + "/confirm", MCP + "/token"):
                _LOGGER.warning("OAuth %s %s: HTTP %s", request.method, path, result.status)
            result.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                   "Referrer-Policy": "same-origin" if path == MCP + "/confirm" and request.method == "GET" else "no-referrer"})
            return result

    def make_room(self):
        """Evict the oldest never-authorized client, so strangers cannot lock us out."""
        if len(self.clients) < LIMIT:
            return True
        authorized = {token["cid"] for token in self.tokens.values()}
        for cid in self.clients:
            if cid not in authorized:
                del self.clients[cid]
                return True
        return False

    async def oauth(self, req, body):
        path = req.path
        if path == PROTECTED:
            return self.resource_metadata()
        if path == ISSUER:
            return self.server_metadata()
        self.purge()
        if path == MCP + "/register":
            return await self.register(req, body)
        query = fields(list(req.query.items()))
        form = {}
        if req.method == "POST":
            if req.content_type != "application/x-www-form-urlencoded":
                return fail(status=415)
            form = fields(parse_qsl(body.decode(), keep_blank_values=True, max_num_fields=40))
        if path == MCP + "/authorize":
            return self.authorize(form if req.method == "POST" else query)
        if path == MCP + "/confirm":
            return self.confirm(req, query, form)
        if path == MCP + "/token":
            return await self.token(req, form)
        return fail(status=404)

    def resource_metadata(self):
        return web.json_response(dict(resource=self.url, authorization_servers=[self.url],
            scopes_supported=["mail"], bearer_methods_supported=["header"]))

    def server_metadata(self):
        return web.json_response(dict(issuer=self.url, authorization_endpoint=self.url+"/authorize",
            registration_endpoint=self.url+"/register", token_endpoint=self.url+"/token",
            scopes_supported=["mail"], response_types_supported=["code"],
            grant_types_supported=["authorization_code", "refresh_token"],
            token_endpoint_auth_methods_supported=METHODS, code_challenge_methods_supported=["S256"],
            authorization_response_iss_parameter_supported=True))

    def purge(self):
        now = int(time.time())
        for bucket in (self.pending, self.codes, self.tokens, self.clients):
            for name in list(bucket):
                if bucket[name]["exp"] <= now:
                    del bucket[name]

    async def register(self, req, body):
        if req.content_type != "application/json":
            return fail(status=415)
        data = json.loads(body)
        if not isinstance(data, dict):
            return fail()
        uris = data["redirect_uris"]
        if not isinstance(uris, list) or not uris or not all(valid_callback(u) for u in uris):
            return fail("invalid_redirect_uri")
        method = data.get("token_endpoint_auth_method", "client_secret_basic")
        if method not in METHODS or not self.make_room():
            return fail("invalid_client_metadata")
        cid = key(24)
        reply = dict(client_id=cid, redirect_uris=uris, token_endpoint_auth_method=method,
                     grant_types=["authorization_code", "refresh_token"], response_types=["code"], scope="mail")
        client = dict(uris=uris, method=method, exp=int(time.time())+3600)
        if method != "none":
            reply.update(client_secret=key(32), client_secret_expires_at=0)
            client["secret"] = digest(reply["client_secret"])
        self.clients[cid] = client
        await self.save(self.data)
        return web.json_response(reply, status=201)

    def authorize(self, values):
        cid = values["client_id"]
        client = self.clients.get(cid)
        if (not client or values["redirect_uri"] not in client["uris"] or values["response_type"] != "code"
                or values.get("resource", self.url) != self.url or values.get("scope", "mail") != "mail"
                or values["code_challenge_method"] != "S256"
                or not re.fullmatch(r"[\w-]{43}", values["code_challenge"], re.ASCII)):
            return fail()
        if len(self.pending) >= LIMIT:
            del self.pending[next(iter(self.pending))]
        nonce = key(32)
        self.pending[nonce] = dict(exp=int(time.time())+600, params=values)
        return web.Response(status=303, headers={"Location": self.url + "/confirm?id=" + nonce})

    def confirm(self, req, q, form):
        now = int(time.time())
        # A POST form carries its own nonce. Some browsers or reverse
        # proxies strip the query from the form submission URL.
        nonce = q.get("id")
        if req.method == "POST":
            submitted = form.get("id")
            if nonce and submitted and nonce != submitted:
                return web.Response(status=400, text="Demande incohérente. Recommencez depuis votre connecteur IA.")
            nonce = submitted or nonce
        if not nonce:
            return web.Response(status=400, text="Identifiant de connexion manquant. Recommencez depuis votre connecteur IA.")
        item = self.pending.get(nonce)
        if not item:
            return web.Response(status=400, text="Demande expirée. Recommencez depuis votre connecteur IA.")
        if req.method == "GET":
            rights = "Lire, envoyer, marquer et déplacer les messages" if self.write else "Lire les messages"
            provider = "Mistral Vibe" if item["params"]["redirect_uri"] == MISTRAL_CALLBACK else "ChatGPT"
            return web.Response(content_type="text/html", text=f"""<!doctype html><html lang="fr" translate="no"><meta charset="utf-8">
            <meta name="referrer" content="same-origin">
            <meta name="viewport" content="width=device-width,initial-scale=1"><title>Mailo MCP</title>
            <main style="font:17px/1.6 system-ui;max-width:28em;margin:8vh auto;padding:1em">
            <h1>Connecter {provider}</h1><p>{rights}</p>
            <p>Continuez uniquement si vous avez lancé cette connexion. Dans Home Assistant, ouvrez
            Appareils et services → Mailo MCP → Configurer → Générer un code. Gardez ce code secret.</p>
            <form method="post" action="{MCP}/confirm">
            <input type="hidden" name="id" value="{nonce}">
            <label>Code temporaire<br><input type="password" name="pin"
            autocomplete="off" required></label> <button>Autoriser {provider}</button></form></main></html>""",
            headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self' https://chatgpt.com https://callback.mistral.ai"})
        if req.headers.get("Origin") != self.site:
            _LOGGER.warning("OAuth confirmation: same-origin check failed")
            return web.Response(status=403, text="Origine de connexion incorrecte. Ouvrez la page d’autorisation directement depuis votre connecteur IA.")
        if not self.pin or self.pin[1] <= now:
            return web.Response(status=403, text="Code expiré. Générez un nouveau code dans Home Assistant.")
        if not secrets.compare_digest(self.pin[0], digest(form.get("pin", "").strip())):
            return web.Response(status=403, text="Code incorrect. Revenez en arrière et réessayez.")
        self.pin = None
        params = self.pending.pop(nonce)["params"]
        code = key(32)
        self.codes[digest(code)] = dict(exp=now+90, params=params)
        args = dict(code=code, iss=self.url)
        if "state" in params:
            args["state"] = params["state"]
        target = params["redirect_uri"] + "?" + urlencode(args)
        if params["redirect_uri"] == MISTRAL_CALLBACK:
            # The Mistral callback renders a blank page in browsers. Confirm on
            # a readable page, deliver the code from it, and never leave the
            # user staring at an empty screen after a successful pairing.
            return web.Response(content_type="text/html", text=f"""<!doctype html><html lang="fr" translate="no"><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1"><title>Mailo MCP</title>
            <main style="font:17px/1.6 system-ui;max-width:28em;margin:8vh auto;padding:1em">
            <h1>✅ Connexion autorisée</h1>
            <p>L’accès à la boîte Mailo a été accordé à Mistral Vibe. Vous pouvez fermer cette page.</p>
            <p>Si votre assistant IA n’affiche pas la connexion dans les secondes qui suivent,
            <a href="{html.escape(target, quote=True)}" rel="noopener">continuez via ce lien</a>.</p>
            </main>
            <script>fetch({json.dumps(target)}, {{mode: "no-cors", cache: "no-store"}}).catch(function(){{}});</script>
            </html>""",
            headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src https://callback.mistral.ai; frame-ancestors 'none'"})
        return web.Response(status=303, headers={"Location": target})

    async def token(self, req, form):
        now = int(time.time())
        cid, secret = form.get("client_id"), form.get("client_secret")
        method = "none" if secret is None else "client_secret_post"
        if req.headers.get("Authorization"):
            auth = BasicAuth.decode(req.headers["Authorization"])
            if secret or cid not in (None, auth.login):
                return fail()
            cid, secret, method = auth.login, auth.password, "client_secret_basic"
        client = self.clients.get(cid)
        if (not client or client["method"] != method or
                (method != "none" and not secrets.compare_digest(client["secret"], digest(secret)))):
            return fail("invalid_client", 401)
        if form.get("resource", self.url) != self.url or form.get("scope", "mail") != "mail":
            return fail("invalid_grant")
        if form["grant_type"] == "authorization_code":
            name = digest(form["code"])
            grant = self.codes.get(name, {}).get("params")
            if (not grant or grant["client_id"] != cid or grant["redirect_uri"] != form["redirect_uri"]
                    or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", form["code_verifier"])
                    or not secrets.compare_digest(grant["code_challenge"], digest(form["code_verifier"]))):
                return fail("invalid_grant")
            del self.codes[name]
        elif form["grant_type"] == "refresh_token":
            name = digest(form["refresh_token"])
            token = self.tokens.get(name)
            if not token or token["kind"] != "refresh" or token["cid"] != cid:
                return fail("invalid_grant")
            del self.tokens[name]
        else:
            return fail("unsupported_grant_type")
        access, refresh = key(32), key(40)
        client["exp"] = now+30*86400
        self.tokens[digest(access)] = dict(kind="access", cid=cid, exp=now+3600)
        self.tokens[digest(refresh)] = dict(kind="refresh", cid=cid, exp=client["exp"])
        await self.save(self.data)
        return web.json_response(dict(access_token=access, token_type="Bearer", expires_in=3600,
                                      refresh_token=refresh, scope="mail"))
