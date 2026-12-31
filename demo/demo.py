"""A local demo with invented data: python -m demo.demo [--state normal|ok|critical|silent] [--mode full|public]

Starts two made-up Sentinels and the dashboard on localhost. Every code a browser shows is approved by itself
with the options given here: that is only so in the demo."""
import argparse
import asyncio
import logging
import secrets
import tempfile
from pathlib import Path

from aiohttp import web

from demo.fake_sentinel import demo_worlds, make_app
from sentinel_dashboard import app as dashboard
from sentinel_dashboard import config
from sentinel_dashboard.store import StoreError


async def serve(application, port):
    runner = web.AppRunner(application, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    return runner


async def run(args):
    worlds = demo_worlds(args.state, args.today)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        sections, runners = [], []
        for n, (sid, name, public, world) in enumerate(zip(("home", "work"), ("Domov", "Práce"), ("Síť A", "Síť B"), worlds)):
            key = secrets.token_hex(16)
            port = args.port + 1 + n
            runners.append(await serve(make_app(world, key), port))
            (folder / f"{sid}.key").write_text(key)
            sections.append(f"[sentinel:{sid}]\nname = {name}\npublic_name = {public}\n"
                            f"url = http://127.0.0.1:{port}\nkey_file = {folder / sid}.key\n")
        (folder / "dashboard.conf").write_text(
            f"[dashboard]\nport = {args.port}\ndata_dir = {folder}\nhome = 50, 14.5\n" + "".join(sections))
        cfg = config.load(folder / "dashboard.conf")
        application = dashboard.create(cfg)
        runners.append(await serve(application, args.port))
        store = application[dashboard.STORE]
        print(f"open http://localhost:{args.port}  (stop with Ctrl+C)", flush=True)
        ticks = 0
        try:
            while True:
                await asyncio.sleep(0.5)
                ticks += 1
                for row in store.db.execute("SELECT code FROM codes WHERE display IS NULL").fetchall():
                    try:
                        store.approve(row["code"], name="demo", mode=args.mode, sentinels=["home", "work"], lang=args.lang,
                                      night=args.night, weak=args.weak)
                    except StoreError as e:
                        logging.warning("demo: %s", e)
                if args.state == "critical" and ticks == int(args.after * 2):
                    worlds[1].add("critical", "Zneužívaná zranitelnost v openssl", "web1", "vulnerability")
                if args.state == "silent" and ticks == int(args.after * 2):
                    worlds[1].down = True
        finally:
            for runner in reversed(runners):
                await runner.cleanup()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=5059, help="the two fake Sentinels take the two ports after it")
    p.add_argument("--state", choices=("normal", "ok", "critical", "silent"), default="normal")
    p.add_argument("--after", type=float, default=30, help="seconds until the new finding or the silence")
    p.add_argument("--mode", choices=("full", "public"), default="full")
    p.add_argument("--lang", choices=("cs", "en"), default="cs")
    p.add_argument("--night", default="off")
    p.add_argument("--weak", action="store_true")
    p.add_argument("--today", action="store_true", help="only what a real Sentinel of today offers")
    logging.basicConfig(level=logging.WARNING)
    try:
        asyncio.run(run(p.parse_args()))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
