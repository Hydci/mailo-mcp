import sys
import unittest
from pathlib import Path
from aiohttp import web, ClientSession, DummyCookieJar
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'custom_components/mailo_mcp'))
import bridge

class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def receive(r):
            self.requests.append((r.path, r.headers, await r.read()))
            return web.Response(status=401, headers={'WWW-Authenticate':'Bearer','Set-Cookie':'bad=yes'})
        self.requests=[]
        upstream=web.Application()
        upstream.router.add_route('*','/{any:.*}',receive)
        self.server=TestServer(upstream)
        await self.server.start_server()
        bridge.SERVICE=str(self.server.make_url('/')).rstrip('/')
        self.session=ClientSession(cookie_jar=DummyCookieJar())
        async def handler(r):
            return await bridge.forward(r,self.session)
        app=web.Application()
        app.router.add_route('*','/{any:.*}',handler)
        self.client=TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        await self.session.close()
        await self.server.close()

    async def test_forward(self):
        r=await self.client.post('/mailoconnect',data=b'{}',headers={'Authorization':'Bearer sample','Cookie':'private=hidden','Host':'ha.example.org'})
        self.assertEqual(r.status,401)
        self.assertEqual(r.headers['WWW-Authenticate'],'Bearer')
        self.assertNotIn('Set-Cookie',r.headers)
        _,headers,body=self.requests[-1]
        self.assertEqual(headers['Host'],'ha.example.org')
        self.assertEqual(headers['Authorization'],'Bearer sample')
        self.assertNotIn('Cookie',headers)
        self.assertEqual(body,b'{}')

    async def test_limits(self):
        for url in ['/','/mailoconnect/admin','/api/config','/mailoconnect/other']:
            self.assertEqual((await self.client.get(url)).status,404)
        self.assertEqual((await self.client.get('/mailoconnect/token')).status,405)
        self.assertEqual((await self.client.post('/mailoconnect/token',data=b'x'*17000)).status,413)
        self.assertFalse(self.requests)

    async def test_discovery(self):
        for what in ('protected-resource','authorization-server'):
            path='/.well-known/oauth-'+what+'/mailoconnect'
            await self.client.get(path,headers={'Authorization':'Bearer aaa.bbb.ccc'})
            self.assertEqual(self.requests[-1][0],path)
            self.assertNotIn('Authorization',self.requests[-1][1])
