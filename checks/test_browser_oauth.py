"""Regression with an actual Chromium form and HA's response middleware.
Run with MAILO_TEST_BROWSER=/path/to/chromium python -m unittest discover -s checks.
The fixture uses isolated, local HTTPS and synthetic credentials only.
"""
import asyncio
import os
import re
from pathlib import Path
import ssl
import subprocess
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

from aiohttp import ClientSession, TCPConnector, web
from aiohttp.test_utils import TestServer
from test_native import Endpoint, MCP, URI, MISTRAL_URI, digest


@unittest.skipUnless(os.environ.get("MAILO_TEST_BROWSER"), "local browser test is opt-in")
class BrowserOAuthTest(unittest.IsolatedAsyncioTestCase):
    async def test_confirmation_with_ha_headers(self):
        await self.check_confirmation(URI, "ChatGPT")

    async def test_mistral_confirmation_with_ha_headers(self):
        await self.check_confirmation(MISTRAL_URI, "Mistral Vibe")

    async def check_confirmation(self, uri, provider):
        from playwright.async_api import async_playwright

        # Home Assistant's headers middleware always rewrites Referrer-Policy.
        @web.middleware
        async def ha_headers(req, handler):
            res = await handler(req)
            res.headers["Referrer-Policy"] = "no-referrer"
            return res

        origins = []
        callbacks = []
        callback = urlsplit(uri)
        async def handler(req):
            if req.host == callback.netloc and req.path == callback.path:
                callbacks.append(dict(req.query))
                return web.Response(text="callback fixture")
            if req.path == MCP + "/confirm" and req.method == "POST":
                origins.append(req.headers.get("Origin"))
            return await service.handle(req)

        async def save(_):
            pass

        with tempfile.TemporaryDirectory() as tmp:
            cert, key = str(Path(tmp)/"cert.pem"), str(Path(tmp)/"key.pem")
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-keyout", key, "-out", cert, "-days", "1",
                            "-subj", "/CN=127.0.0.1"], check=True, capture_output=True)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, key)
            app = web.Application(middlewares=[ha_headers])
            app.router.add_route("*", "/{tail:.*}", handler)
            server = TestServer(app)
            await server.start_server(ssl=ctx)
            try:
                site = str(server.make_url("/")).rstrip("/")
                service = Endpoint(dict(origin=site), asyncio.to_thread, {}, save)
                async with ClientSession(connector=TCPConnector(ssl=False)) as session:
                    reg = await session.post(site+MCP+"/register", json=dict(redirect_uris=[uri], token_endpoint_auth_method="none"))
                    cid = (await reg.json())["client_id"]
                    params = dict(client_id=cid, redirect_uri=uri, response_type="code", state="test",
                                  code_challenge_method="S256", code_challenge=digest("a"*50))
                    auth = await session.get(site+MCP+"/authorize", params=params, allow_redirects=False)
                    target = auth.headers["Location"]
                async with async_playwright() as pw:
                    browser = await pw.chromium.launch(executable_path=os.environ["MAILO_TEST_BROWSER"], headless=True,
                                                       args=["--no-sandbox", "--no-proxy-server",
                                                              f"--host-resolver-rules=MAP {callback.hostname} 127.0.0.1:{urlsplit(site).port}, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
                    try:
                        context = await browser.new_context(ignore_https_errors=True)
                        # Chromium resolves the callback to our local HTTPS fixture.
                        # All other hostnames are blocked by the host-resolver rules.
                        page = await context.new_page()
                        page.on("console", lambda msg: print("Browser:", msg.text) if msg.type == "error" else None)
                        page.on("requestfailed", lambda req: print("Request failed:", urlsplit(req.url).netloc, req.failure))
                        await page.goto(target)
                        await page.locator('input[name="pin"]').fill(service.pairing())
                        await page.get_by_role("button", name="Autoriser "+provider).click()
                        self.assertEqual(origins, [site])
                        if uri == MISTRAL_URI:
                            # The pairing confirms on a readable page and
                            # delivers the code from that page itself.
                            await page.get_by_text("Vous pouvez fermer").wait_for(timeout=10000)
                            for _ in range(200):
                                if callbacks:
                                    break
                                await asyncio.sleep(0.05)
                            self.assertEqual(len(callbacks), 1)
                            self.assertEqual(callbacks[0]["iss"], site+MCP)
                            self.assertEqual(callbacks[0]["state"], "test")
                            code = callbacks[0]["code"]
                        else:
                            await page.wait_for_url(re.compile(re.escape(uri) + r"\?"),
                                                    wait_until="domcontentloaded", timeout=10000)
                            self.assertTrue(page.url.startswith(uri+"?"))
                            result = parse_qs(urlsplit(page.url).query)
                            self.assertEqual(result["iss"], [site+MCP])
                            self.assertEqual(result["state"], ["test"])
                            self.assertEqual(len(callbacks), 1)
                            self.assertEqual(callbacks[0]["code"], result["code"][0])
                            code = result["code"][0]
                        async with ClientSession(connector=TCPConnector(ssl=False)) as session:
                            exchange = await session.post(site+MCP+"/token", data=dict(
                                grant_type="authorization_code", client_id=cid, redirect_uri=uri,
                                code=code, code_verifier="a"*50))
                            self.assertEqual(exchange.status, 200)
                            self.assertEqual((await exchange.json())["token_type"], "Bearer")
                    finally:
                        await browser.close()
            finally:
                await server.close()
