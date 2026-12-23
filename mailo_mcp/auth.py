"""OAuth provider for the official MCP SDK. One local account per installation."""
import json
import os
import re
import secrets
import time
from urllib.parse import urlencode

from mcp.server.auth import provider as p
from mcp.server.auth.routes import create_auth_routes, build_metadata
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from pydantic import AnyHttpUrl
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, PlainTextResponse
from starlette.routing import Route

PATH = "/mailoconnect"
CALLBACK = re.compile(r"https://chatgpt\.com/(?:connector_platform_oauth_redirect|connector/oauth/[a-zA-Z0-9_-]+)")
SCOPE = "mail"
random_key = secrets.token_urlsafe


def save(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as f:
        os.chmod(tmp, 0o600)
        json.dump(data, f)
    tmp.replace(path)


class Provider:
    def __init__(self, cfg, directory):
        self.cfg = cfg
        self.url = cfg["origin"] + PATH
        self.path = directory / "oauth.json"
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.clients = self.data.setdefault("clients", {})
        self.tokens = self.data.setdefault("tokens", {})
        self.pending = {}
        self.codes = {}
        self.pair = None
        self.active = True

    def flush(self):
        if self.active:
            save(self.path, self.data)

    def reset(self):
        self.pending.clear()
        self.codes.clear()
        self.pair = None
        self.tokens.clear()
        self.clients.clear()
        self.flush()

    def pairing(self):
        self.pair = (random_key(24), time.time() + 300)
        return self.pair[0]

    async def get_client(self, client_id):
        if client_id in self.clients:
            return p.OAuthClientInformationFull(**self.clients[client_id])

    async def register_client(self, client_info):
        if not client_info.redirect_uris or not all(CALLBACK.fullmatch(str(x)) for x in client_info.redirect_uris):
            raise p.RegistrationError("invalid_redirect_uri")
        if client_info.token_endpoint_auth_method == "private_key_jwt" or len(self.clients) >= 100:
            raise p.RegistrationError("invalid_client_metadata")
        self.clients[client_info.client_id] = client_info.model_dump(mode="json")
        self.flush()

    async def authorize(self, client, params):
        if params.resource and params.resource != self.url:
            raise p.AuthorizeError("invalid_request")
        if not CALLBACK.fullmatch(str(params.redirect_uri)) or not params.code_challenge:
            raise p.AuthorizeError("invalid_request")
        now = time.time()
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
        if len(self.pending) >= 100:
            raise p.AuthorizeError("temporarily_unavailable")
        nonce = random_key(32)
        self.pending[nonce] = (now + 600, client.client_id, params)
        return self.url + "/confirm?id=" + nonce

    async def confirm(self, request):
        nonce = request.query_params.get("id", "")
        item = self.pending.get(nonce)
        if not item or item[0] <= time.time():
            return PlainTextResponse("Demande expirée. Recommencez depuis ChatGPT.", 400)
        _, client_id, params = item
        if request.method == "GET":
            rights = "Lire, envoyer et déplacer des messages" if self.cfg.get("write") else "Lire les messages"
            return HTMLResponse(f"""<!doctype html><html lang="fr"><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1"><title>Mailo MCP</title>
            <main style="font:17px/1.6 system-ui;max-width:28em;margin:8vh auto;padding:1em">
            <h1>Connecter ChatGPT</h1><p>Accès demandé : <b>{rights}</b>.</p>
            <p>Continuez uniquement si vous avez lancé cette connexion. Dans Home Assistant,
            ouvrez Mailo MCP puis choisissez « Générer un code ». Ne communiquez ce code à personne.</p>
            <form method="post"><label>Code temporaire<br><input type="password" name="pin"
            autocomplete="off" required></label> <button>Autoriser ChatGPT</button></form></main></html>""",
            headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self' https://chatgpt.com"})
        if request.headers.get("origin") != self.cfg["origin"]:
            return PlainTextResponse("Origine incorrecte", 403)
        form = await request.form()
        pin = str(form.get("pin", "")).strip()
        if not self.pair or self.pair[1] < time.time() or not secrets.compare_digest(pin.encode(), self.pair[0].encode()):
            return PlainTextResponse("Code incorrect ou expiré. Revenez en arrière et réessayez.", 403)
        self.pair = None
        self.pending.pop(nonce)
        code = random_key(32)
        self.codes = {code: p.AuthorizationCode(code=code, client_id=client_id, resource=self.url,
            scopes=[SCOPE], expires_at=time.time()+90, code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri, redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly)}
        query = {"code": code, "iss": self.url}
        if params.state is not None:
            query["state"] = params.state
        return RedirectResponse(str(params.redirect_uri) + "?" + urlencode(query), 303)

    async def load_authorization_code(self, client, authorization_code):
        return self.codes.get(authorization_code)

    def issue(self, client_id):
        now = int(time.time())
        for key in list(self.tokens):
            if self.tokens[key]["expires_at"] <= now:
                del self.tokens[key]
        access, refresh = random_key(32), random_key(40)
        for key, kind, ttl in [(access, "access", 3600), (refresh, "refresh", 30*86400)]:
            self.tokens[key] = dict(client_id=client_id, expires_at=now+ttl, kind=kind)
        self.flush()
        return p.OAuthToken(access_token=access, expires_in=3600, refresh_token=refresh, scope=SCOPE)

    async def exchange_authorization_code(self, client, authorization_code):
        if self.codes.pop(authorization_code.code, None) is not authorization_code:
            raise p.TokenError("invalid_grant")
        return self.issue(client.client_id)

    def valid(self, key, kind):
        t = self.tokens.get(key)
        if self.active and t and t["kind"] == kind and t["expires_at"] > time.time():
            return dict(client_id=t["client_id"], expires_at=t["expires_at"], scopes=[SCOPE], token=key)

    async def verify_token(self, token):
        if info := self.valid(token, "access"):
            return p.AccessToken(**info, resource=self.url)

    async def load_refresh_token(self, client, refresh_token):
        if info := self.valid(refresh_token, "refresh"):
            return p.RefreshToken(**info)

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        if not self.tokens.pop(refresh_token.token, None):
            raise p.TokenError("invalid_grant")
        return self.issue(client.client_id)

    def routes(self):
        issuer = AnyHttpUrl(self.url)
        reg = ClientRegistrationOptions(enabled=True, valid_scopes=[SCOPE], default_scopes=[SCOPE])
        meta = build_metadata(issuer, None, reg, RevocationOptions()).model_dump(mode="json", exclude_none=True)
        meta["authorization_response_iss_parameter_supported"] = True
        meta["token_endpoint_auth_methods_supported"] = ["client_secret_post", "client_secret_basic", "none"]

        async def metadata(request):
            return JSONResponse(meta, headers={"Access-Control-Allow-Origin": "*"})

        routes = [Route("/.well-known/oauth-authorization-server" + PATH, metadata),
                  Route(PATH + "/confirm", self.confirm, methods=["GET", "POST"])]
        for route in create_auth_routes(self, issuer, client_registration_options=reg):
            if route.path in ("/register", "/authorize", "/token"):
                routes.append(Route(PATH + route.path, route.endpoint, methods=route.methods))
        return routes
