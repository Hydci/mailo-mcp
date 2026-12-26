import asyncio
import sys
import types
import unittest
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

package = types.ModuleType("standalone")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/mailo_mcp")]
sys.modules["standalone"] = package
from standalone.endpoint import Endpoint, MCP, PROTECTED, ISSUER, digest

SITE = "https://ha.example.org"
URI = "https://chatgpt.com/connector_platform_oauth_redirect"


class NativeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def save(data):
            self.saved = data
        self.service = Endpoint(dict(origin=SITE), asyncio.to_thread, {}, save)
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self.service.handle)
        self.client = TestClient(TestServer(app), headers={"Host": "ha.example.org"})
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def test_native(self):
        c = self.client
        self.assertEqual((await c.get(MCP)).status, 401)
        self.assertEqual((await (await c.get(PROTECTED)).json())["resource"], SITE+MCP)
        self.assertEqual((await (await c.get(ISSUER)).json())["issuer"], SITE+MCP)
        reg = await c.post(MCP+"/register", json=dict(redirect_uris=[URI], token_endpoint_auth_method="none"))
        cid = (await reg.json())["client_id"]
        verifier = "a"*50
        params = dict(client_id=cid, redirect_uri=URI, response_type="code", state="test",
                      code_challenge_method="S256", code_challenge=digest(verifier))
        res = await c.get(MCP+"/authorize", params=params, allow_redirects=False)
        path = res.headers["Location"][len(SITE):]
        page = await c.get(path)
        self.assertEqual(page.headers["Referrer-Policy"], "same-origin")
        nonce = parse_qs(urlsplit(path).query)["id"][0]
        html = await page.text()
        self.assertIn(f'name="id" value="{nonce}"', html)
        self.assertIn('<meta name="referrer" content="same-origin">', html)
        self.assertEqual((await c.post(MCP+"/confirm", headers={"Origin": "null"}, data=dict(id=nonce, pin="incorrect"))).status, 403)
        pin = self.service.pairing()
        self.assertEqual((await c.post(MCP+"/confirm", data=dict(id=nonce, pin=pin))).status, 403)
        self.assertEqual((await c.post(path, headers={"Origin": SITE}, data=dict(id="different", pin=pin))).status, 400)
        self.assertEqual((await c.post(MCP+"/confirm", headers={"Origin": SITE}, data=dict(pin=pin))).status, 400)
        self.assertEqual((await c.post(MCP+"/confirm", headers={"Origin": SITE}, data=dict(id=nonce, pin="incorrect"))).status, 403)
        res = await c.post(MCP+"/confirm", headers={"Origin": SITE}, data=dict(id=nonce, pin=pin), allow_redirects=False)
        self.assertEqual((await c.post(MCP+"/confirm", headers={"Origin": SITE}, data=dict(id=nonce, pin=pin))).status, 400)
        self.assertEqual(res.status, 303)
        args = parse_qs(urlsplit(res.headers["Location"]).query)
        self.assertEqual(args["state"], ["test"])
        grant = dict(client_id=cid, redirect_uri=URI, code=args["code"][0], grant_type="authorization_code")
        async def token(data):
            return await c.post(MCP+"/token", data=data)
        self.assertEqual((await token(dict(grant, code_verifier="b"*50))).status, 400)
        grant["code_verifier"] = verifier
        creds = await (await token(grant)).json()
        self.assertEqual((await token(grant)).status, 400)
        headers = {"Authorization": "Bearer "+creds["access_token"]}
        async def rpc(method, **params):
            return await c.post(MCP, json=dict(jsonrpc="2.0", id=1, method=method, params=params), headers=headers)
        self.assertEqual((await rpc("initialize")).status, 200)
        catalog = (await (await rpc("tools/list")).json())["result"]["tools"]
        self.assertEqual(len(catalog), 4)
        self.assertTrue(all(x["annotations"]["readOnlyHint"] for x in catalog))
        self.assertIn("error", await (await rpc("tools/call", name="mail_send")).json())
        refresh = dict(client_id=cid, grant_type="refresh_token", refresh_token=creds["refresh_token"])
        self.assertEqual((await token(refresh)).status, 200)
        self.assertEqual((await token(refresh)).status, 400)
        await self.service.revoke()
        self.assertEqual((await rpc("tools/list")).status, 401)

    async def test_reject(self):
        c = self.client
        self.assertEqual((await c.get(MCP, headers={"Host":"wrong.example.org"})).status, 403)
        self.assertEqual((await c.get(MCP, headers={"Origin":"null"})).status, 403)
        self.assertEqual((await c.post(MCP+"/register", json={"redirect_uris":[URI+".bad"]})).status, 400)
        self.assertEqual((await c.post(MCP+"/token", data=b"x"*17000)).status, 413)
        self.assertEqual((await c.post(MCP+"/admin")).status, 405)

    async def test_full_registry_keeps_authorized_clients(self):
        body = dict(redirect_uris=[URI], token_endpoint_auth_method="none")
        async def register():
            res = await self.client.post(MCP+"/register", json=body)
            self.assertEqual(res.status, 201)
            return (await res.json())["client_id"]
        owner = await register()
        self.service.tokens["held"] = dict(kind="refresh", cid=owner, exp=2**40)
        oldest = await register()
        for _ in range(100):
            await register()
        self.assertEqual(len(self.service.clients), 100)
        self.assertIn(owner, self.service.clients)
        self.assertNotIn(oldest, self.service.clients)
