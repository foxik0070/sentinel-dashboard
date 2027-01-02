"""python -m sentinel_dashboard [--config FILE] serve | sentinels | forget ID | pair CODE | claim-code | displays |
edit ID | revoke ID | check-config"""
import argparse
import asyncio
import logging
import os
import signal
import ssl
import sys
import time

from aiohttp import web

from . import VERSION, app, config, lan
from .store import CODE_S, LANGS, LAYOUTS, MODES, Store, StoreError


def parser():
    p = argparse.ArgumentParser(prog="sentinel-dashboard", description="A read-only wall display for Sentinel.")
    p.add_argument("--config", help=f"default {config.DEFAULT_PATH}")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="run the service")
    sub.add_parser("check-config", help="read the configuration and the keys")
    sub.add_parser("sentinels", help="list the Sentinels")
    sub.add_parser("forget", help="remove a handed over Sentinel (then restart the service)").add_argument("id")
    sub.add_parser("displays", help="list the paired displays")
    sub.add_parser("claim-code", help="a one-time code for the first Sentinel (with claim_from_console = yes)")
    edit = sub.add_parser("edit", help="change a paired display without pairing it again")
    edit.add_argument("id")
    edit.add_argument("--name")
    edit.add_argument("--lang", choices=LANGS)
    edit.add_argument("--layout", choices=LAYOUTS)
    edit.add_argument("--night", help='hours of the dim picture, "off" to never dim')
    edit.add_argument("--sound", action=argparse.BooleanOptionalAction)
    edit.add_argument("--weak", action=argparse.BooleanOptionalAction)
    edit.add_argument("--sentinels", help="ids separated by commas")
    sub.add_parser("revoke", help="remove a display").add_argument("id")
    pair = sub.add_parser("pair", help="approve the code a new display shows")
    pair.add_argument("code")
    pair.add_argument("--name", required=True)
    pair.add_argument("--mode", required=True, choices=MODES, help="no default: who sees the screen?")
    pair.add_argument("--sentinels", help="ids from the configuration, separated by commas; default all")
    pair.add_argument("--lang", choices=LANGS, default="cs")
    pair.add_argument("--layout", choices=LAYOUTS, default="auto")
    pair.add_argument("--night", default="22-6", help='hours of the dim picture, "off" to never dim')
    pair.add_argument("--sound", action="store_true", help="one soft tone for a new critical finding")
    pair.add_argument("--weak", action="store_true", help="a still flat map in place of the globe")
    return p


def _list(store):
    rows = store.displays()
    if not rows:
        print("no displays")
    for d in rows:
        seen = time.strftime("%Y-%m-%d %H:%M", time.localtime(d["last_seen"])) if d["last_seen"] else "never"
        two = "  ! used from two addresses at once" if d["two_at"] and time.time() - d["two_at"] < 86400 else ""
        print(f"{d['id']}  {d['mode']:6}  {d['lang']}  {d['sentinels']}  last {seen}  {d['address'] or '-'}  "
              f"page {d['version'] or '-'}  {d['name']}"
              f"{'  approved by ' + d['approved_by'] if d['approved_by'] else ''}{two}")


async def serve(application, cfg):
    """The configured port, with the own certificate when `tls` is on, and then also plain HTTP for this machine."""
    context = None
    if cfg.tls:
        cert, key, _ = lan.certificate(cfg.data_dir)
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.load_cert_chain(cert, key)
    runner = web.AppRunner(application, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, cfg.listen, cfg.port, ssl_context=context).start()
        if cfg.tls and cfg.local_port:
            await web.TCPSite(runner, "127.0.0.1", cfg.local_port).start()
        stop = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
        await stop.wait()
    finally:
        await runner.cleanup()


def _linked(cfg):
    """With the Sentinels added on the page; a configuration that was never served has no database."""
    if os.path.exists(cfg.database):
        store = Store(cfg.database)
        config.add_linked(cfg, store.linked())
        store.close()
    return cfg


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        cfg = config.load(args.config)
    except config.ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    if args.command == "check-config":
        _linked(cfg)
        print(f"ok: {len(cfg.sentinels)} Sentinel(s), listen {cfg.listen}:{cfg.port}")
        return 0
    if args.command == "serve":
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
        asyncio.run(serve(app.create(cfg), cfg))
        return 0
    store = Store(cfg.database)
    config.add_linked(cfg, store.linked())
    try:
        if args.command == "sentinels":
            linked = {r["id"] for r in store.linked()}
            for s in cfg.sentinels:
                print(f"{s.id}  {s.url}  {'handed over' if s.id in linked else 'configuration file'}  {s.name}")
        elif args.command == "forget":
            if not store.forget(args.id):
                print("no such handed over Sentinel", file=sys.stderr)
                return 1
            print("forgotten; restart the service, and revoke the key in Sentinel (Settings, REST API keys)")
        elif args.command == "displays":
            _list(store)
        elif args.command == "claim-code":
            if cfg.sentinels:
                print("there is a Sentinel already; another one is added from a paired display", file=sys.stderr)
                return 1
            code = store.console_code()
            print(f"{code[:4]}-{code[4:]}  valid {CODE_S // 60} minutes, once: type it in Sentinel under \"Add a display\"")
        elif args.command == "edit":
            changes = {k: v for k in ("name", "lang", "layout", "night", "sound", "weak")
                       if (v := getattr(args, k)) is not None}
            if args.sentinels is not None:
                chosen = [s.strip() for s in args.sentinels.split(",") if s.strip()]
                known = [s.id for s in cfg.sentinels]
                if set(chosen) - set(known):
                    print(f"unknown Sentinel; configured: {', '.join(known)}", file=sys.stderr)
                    return 1
                changes["sentinels"] = chosen
            if not store.edit(args.id, **changes):
                print("no such display", file=sys.stderr)
                return 1
            print("changed; the display shows it within a few seconds (settings made in Sentinel still take precedence)")
        elif args.command == "revoke":
            if not store.revoke(args.id):
                print("no such display", file=sys.stderr)
                return 1
            print("revoked")
        elif args.command == "pair":
            known = [s.id for s in cfg.sentinels]
            chosen = [s.strip() for s in args.sentinels.split(",")] if args.sentinels else known
            if set(chosen) - set(known):
                print(f"unknown Sentinel; configured: {', '.join(known)}", file=sys.stderr)
                return 1
            display = store.approve(args.code, name=args.name, mode=args.mode, sentinels=chosen, lang=args.lang,
                                    layout=args.layout, night=args.night, sound=args.sound, weak=args.weak)
            print(f"paired as {display}")
    except StoreError as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
