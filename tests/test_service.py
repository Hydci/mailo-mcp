import asyncio
import base64
import hashlib
import secrets
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

import httpx
from starlette.applications import Starlette
from starlette.routing import Route
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"mailo_mcp"))
import mail
from server import Service, origin, application, PATH

SITE="https://ha.example.org"
URI=SITE+PATH
CALLBACK="https://chatgpt.com/connector_platform_oauth_redirect"


class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s=Service(Path(self.tmp.name))
        await self.s.activate(dict(origin=SITE,email="test@example.org",password="fake",write=False))
        self.c=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.s.public),base_url=SITE)

    async def asyncTearDown(self):
        await self.c.aclose()
        await self.s.stack.aclose()
        self.tmp.cleanup()

    async def test_admin(self):
        ui=Starlette(routes=[Route("/",self.s.admin,methods=["GET","POST"])])
        for ip,expect in [("172.30.32.2",200),("10.0.0.1",403)]:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=ui,client=(ip,1)),base_url=SITE) as a:
                self.assertEqual((await a.get("/")).status_code,expect)
                self.assertEqual((await a.post("/",json={"action":"status"})).status_code,403)
                res=await a.post("/",json={"action":"status"},headers={"X-Mailo-Admin":"1"})
                self.assertEqual(res.status_code,expect)
                self.assertNotIn("fake",res.text)

    async def test_boundaries(self):
        self.assertEqual((await self.c.get("/")).status_code,404)
        self.assertEqual((await self.c.post(PATH)).status_code,401)
        self.assertEqual((await self.c.get(PATH,headers={"host":"elsewhere.example"})).status_code,403)
        self.assertEqual((await self.c.post(PATH+"/register",json={"redirect_uris":["https://elsewhere.example"]})).status_code,400)
        for s in ["http://ha.example.org","https://ha.example.org/path","https://user@ha.example.org"]:
            with self.assertRaises(ValueError): origin(s)

    async def test_oauth(self):
        c=self.c
        resource=(await c.get("/.well-known/oauth-protected-resource"+PATH)).json()
        self.assertEqual(resource["resource"],URI)
        meta=(await c.get("/.well-known/oauth-authorization-server"+PATH)).json()
        self.assertEqual(meta["issuer"],URI)
        r=await c.post(meta["registration_endpoint"],json={"redirect_uris":[CALLBACK],
            "token_endpoint_auth_method":"none","grant_types":["authorization_code","refresh_token"]})
        self.assertEqual(r.status_code,201,r.text)
        client=r.json()["client_id"]
        verifier=secrets.token_urlsafe(48)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        r=await c.get(meta["authorization_endpoint"],params=dict(response_type="code",client_id=client,
            state="test",resource=URI,redirect_uri=CALLBACK,code_challenge=challenge,code_challenge_method="S256",scope="mail"))
        self.assertEqual(r.status_code,302,r.text)
        loc=r.headers["location"]
        self.assertTrue(loc.startswith(URI+"/confirm"))
        pin=self.s.provider.pairing()
        for value,expected in [("bad",403),(pin,303),(pin,400)]:
            r=await c.post(loc,data={"pin":value},headers={"origin":SITE})
            self.assertEqual(r.status_code,expected,r.text)
            if expected==303:
                args=parse_qs(urlsplit(r.headers["location"]).query)
        self.assertEqual(args["iss"],[URI])
        form=dict(grant_type="authorization_code",code=args["code"][0],client_id=client,
            redirect_uri=CALLBACK,code_verifier=verifier,resource=URI)
        r=await c.post(meta["token_endpoint"],data=form)
        self.assertEqual(r.status_code,200,r.text)
        tokens=r.json()
        self.assertEqual((await c.post(meta["token_endpoint"],data=form)).status_code,400)
        api=dict(jsonrpc="2.0",method="tools/list",id=1)
        headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+tokens["access_token"]}
        r=await c.post(PATH,json=api,headers=headers)
        self.assertEqual(r.status_code,200,r.text)
        names=[t["name"] for t in r.json()["result"]["tools"]]
        self.assertIn("mail_search",names)
        self.assertNotIn("mail_send",names)
        form=dict(grant_type="refresh_token",client_id=client,refresh_token=tokens["refresh_token"])
        self.assertEqual((await c.post(meta["token_endpoint"],data=form)).status_code,200)
        self.assertEqual((await c.post(meta["token_endpoint"],data=form)).status_code,400)
        self.s.provider.reset()
        self.assertEqual((await c.post(PATH,json=api,headers=headers)).status_code,401)

    async def test_tools(self):
        from mcp.server.fastmcp import FastMCP
        app=FastMCP("test")
        mail.register(app,dict(email="test@example.org",write=True))
        self.assertEqual(len(await app.list_tools()),7)
        with patch.object(mail,"send") as send:
            await app.call_tool("mail_send",dict(to="friend@example.org",subject="Test",body="Hello"))
            send.assert_called_once()
            self.assertEqual(send.call_args.args[1]["To"],"friend@example.org")
        for invalid in ["a@b.c\r\nBcc: other@example.org","a@b.com,x@y.com"]:
            with self.assertRaises(ValueError): mail.address(invalid)

    async def test_admin_save(self):
        ui=Starlette(routes=[Route("/",self.s.admin,methods=["GET","POST"])])
        data=dict(action="save",email="box@example.org",password="test-only",write=True,origin=SITE)
        with patch.object(mail,"verify") as check:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=ui,client=("172.30.32.2",1)),base_url=SITE,headers={"X-Mailo-Admin":"1"}) as admin:
                r=await admin.post("/",json=data)
                check.assert_called_once()
                self.assertEqual(r.status_code,200)
                self.assertNotIn("test-only",r.text)
                self.assertTrue(r.json()["write"])
                self.assertEqual(self.s.settings.stat().st_mode & 0o777,0o600)
                self.assertEqual((await self.c.post(PATH)).status_code,401)
                self.assertIn("code",(await admin.post("/",json={"action":"pair"})).json())
                self.assertEqual((await admin.post("/",json={"action":"revoke"})).status_code,200)
                self.assertIsNone(self.s.provider.pair)

    async def test_inbox(self):
        from mcp.server.fastmcp import FastMCP
        app=FastMCP("read")
        mail.register(app,self.s.cfg)
        with patch.object(mail,"inbox") as login:
            c=login.return_value.__enter__.return_value
            raw=b"From: mail@example.org\r\nSubject: Example\r\n\r\nHello"
            c.uid.side_effect=[("OK",[b"10 20"]),("OK",[(b"",raw)]),("OK",[b"1 (RFC822.SIZE 50)"]),("OK",[(b"",raw)])]
            r=await app.call_tool("mail_search",{"limit":1})
            self.assertIn("Example",str(r))
            r=await app.call_tool("mail_get",{"uid":20})
            self.assertIn("Hello",str(r))
            self.assertIn("BODY.PEEK",str(c.uid.call_args))
