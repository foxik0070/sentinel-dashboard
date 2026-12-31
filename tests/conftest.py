import time

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from demo.fake_sentinel import make_app
from sentinel_dashboard import app as dashboard
from sentinel_dashboard import config
from sentinel_dashboard.reader import Sentinel

KEY = "test~key~0000000"


class Setup:
    """The dashboard over made-up Sentinels; readers are asked by hand, so a test decides what time it is."""

    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.servers, self.closers = [], []

    async def start(self, *worlds, names=None, home="50, 14.5", run_readers=False):
        names = names or [("Domov", "Síť A"), ("Práce", "Síť B"), ("Třetí", "Síť C"), ("Čtvrtý", "Síť D")]
        text = f"[dashboard]\ndata_dir = {self.tmp_path}\n" + (f"home = {home}\n" if home else "")
        (self.tmp_path / "key").write_text(KEY + "\n")
        for n, world in enumerate(worlds):
            server = TestServer(make_app(world, KEY), host="127.0.0.1")
            await server.start_server()
            self.servers.append(server)
            text += (f"[sentinel:s{n}]\nname = {names[n][0]}\npublic_name = {names[n][1]}\n"
                     f"url = http://127.0.0.1:{server.port}\nkey_file = {self.tmp_path}/key\n")
        (self.tmp_path / "dashboard.conf").write_text(text, encoding="utf-8")
        cfg = config.load(self.tmp_path / "dashboard.conf")
        store = dashboard.Store(cfg.database)
        self.readers = [Sentinel(s, store.languages) for s in cfg.sentinels]
        self.app = dashboard.create(cfg, store, self.readers, run_readers)
        self.store, self.builder = store, self.app[dashboard.BUILDER]
        self.client = TestClient(TestServer(self.app, host="127.0.0.1"), cookie_jar=aiohttp.DummyCookieJar())
        await self.client.start_server()
        self.session = aiohttp.ClientSession()
        return self

    async def read(self, now=None):
        for reader in self.readers:
            await reader.poll(self.session, now)
        self.builder.alarms.update(self.readers, now or time.time())        # the service does it every 5 s

    def pair(self, mode="full", now=None, **options):
        """Returns (key of the new display, its row)."""
        code, poll = self.store.open_code("192.0.2.1", now)
        options.setdefault("sentinels", [r.cfg.id for r in self.readers])
        self.store.approve(code, name="test", mode=mode, now=now, **options)
        key = self.store.poll(poll, now)
        return key, self.store.check(key)

    async def close(self):
        if hasattr(self, "client"):
            await self.session.close()
            await self.client.close()
        for server in self.servers:
            await server.close()


@pytest.fixture
async def setup(tmp_path):
    one = Setup(tmp_path)
    yield one
    await one.close()


def cookie(key):
    return {"Cookie": f"display={key}"}
