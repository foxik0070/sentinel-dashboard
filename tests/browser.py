"""A headless Chrome driven over its DevTools protocol, enough to look at the page as a display does."""
import asyncio
import base64
import json
import os
import shutil
import signal
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

import aiohttp

CHROME = next((p for p in map(shutil.which, ("google-chrome", "chromium", "chromium-browser")) if p), None)

# what a person would call broken: cut or off-screen panels, and values printed as the program sees them
PROBLEMS = """(() => {
  const out = [];
  for (const e of document.querySelectorAll('.p, .alarm, .pair')) {
    if (e.hidden) continue;
    const b = e.getBoundingClientRect(), what = e.textContent.slice(0, 40);
    if (e.scrollHeight > e.clientHeight + 2 || e.scrollWidth > e.clientWidth + 2) out.push('overflow: ' + what);
    if (b.left < -1 || b.top < -1 || b.right > document.documentElement.clientWidth + 1 || b.bottom > document.documentElement.clientHeight + 1) out.push('off screen: ' + what);
  }
  // blocks over each other; the canvas of the globe has a clear margin that may reach under the panels
  const blocks = [...document.querySelectorAll('#stage > div:not(.alarm):not(.globe):not([hidden])')];
  if (!document.querySelector('.alarm')) blocks.forEach((a, i) => blocks.slice(i + 1).forEach(b => {
    const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
    if (Math.min(p.right, q.right) - Math.max(p.left, q.left) > 2 && Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top) > 2)
      out.push('overlap: ' + a.textContent.slice(0, 30) + ' / ' + b.textContent.slice(0, 30));
  }));
  const bad = document.body.innerText.match(/\\[object [^\\]]*\\]|undefined|NaN|\\bnull\\b|Invalid Date|\\{\\w+\\}/g);
  if (bad) out.push('program text on screen: ' + bad.join(', '));
  return out;
})()"""


class Page:
    def __init__(self, socket):
        self.socket, self.number, self.errors = socket, 0, []

    async def call(self, method, **params):
        self.number += 1
        me = self.number
        await self.socket.send_json({"id": me, "method": method, "params": params})
        while True:
            message = json.loads((await self.socket.receive(timeout=30)).data)
            if message.get("id") == me:
                return message.get("result", message)
            kind = message.get("method")
            if kind == "Runtime.exceptionThrown":
                self.errors.append(message["params"]["exceptionDetails"].get("text", "exception"))
            elif kind == "Log.entryAdded":
                entry = message["params"]["entry"]
                if entry["level"] == "error" and "401" not in entry["text"]:        # 401 = not paired yet
                    self.errors.append(entry["text"])

    async def evaluate(self, expression):
        return (await self.call("Runtime.evaluate", expression=expression, returnByValue=True))["result"].get("value")

    async def text(self):
        return await self.evaluate("document.body.innerText")

    async def wait(self, expression, seconds=20):
        for _ in range(int(seconds * 5)):
            if await self.evaluate(expression):
                return
            await asyncio.sleep(0.2)
        raise TimeoutError(expression)

    async def screenshot(self, path):
        data = (await self.call("Page.captureScreenshot", format="png"))["data"]
        Path(path).write_bytes(base64.b64decode(data))


@asynccontextmanager
async def browser(url, profile, width=1920, height=1080, scale=1, mobile=False):
    """One tab with the page at `url`. Chrome is stopped by its own process group."""
    process = subprocess.Popen(
        [CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--lang=cs",
         "--no-first-run", f"--user-data-dir={profile}",
         # a fresh profile would install Chrome's own extensions a few seconds in, which aborts requests of the page
         "--disable-background-networking", "--disable-component-update", "--disable-default-apps", "--disable-extensions", "--remote-debugging-port=0", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        port_file = Path(profile) / "DevToolsActivePort"
        async with aiohttp.ClientSession() as session:
            pages = []
            for _ in range(150):
                if port_file.exists() and port_file.read_text().strip():
                    port = port_file.read_text().split()[0]
                    async with session.get(f"http://127.0.0.1:{port}/json/list") as r:
                        pages = [p for p in await r.json() if p["type"] == "page"]
                    if pages:
                        break
                await asyncio.sleep(0.1)
            async with session.ws_connect(pages[0]["webSocketDebuggerUrl"], max_msg_size=0) as socket:
                page = Page(socket)
                await page.call("Runtime.enable")
                await page.call("Log.enable")
                await page.call("Page.enable")
                await page.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                                deviceScaleFactor=scale, mobile=mobile)
                await page.call("Page.navigate", url=url)
                yield page
    finally:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(10)
