"""python -m sentinel_dashboard [--config FILE] serve | pair CODE | displays | revoke ID | check-config"""
import argparse
import logging
import sys
import time

from aiohttp import web

from . import VERSION, app, config
from .store import LANGS, LAYOUTS, MODES, Store, StoreError


def parser():
    p = argparse.ArgumentParser(prog="sentinel-dashboard", description="A read-only wall display for Sentinel.")
    p.add_argument("--config", help=f"default {config.DEFAULT_PATH}")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="run the service")
    sub.add_parser("check-config", help="read the configuration and the keys")
    sub.add_parser("displays", help="list the paired displays")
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


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        cfg = config.load(args.config)
    except config.ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    if args.command == "check-config":
        print(f"ok: {len(cfg.sentinels)} Sentinel(s), listen {cfg.listen}:{cfg.port}")
        return 0
    if args.command == "serve":
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
        web.run_app(app.create(cfg), host=cfg.listen, port=cfg.port, access_log=None, print=None)
        return 0
    store = Store(cfg.database)
    try:
        if args.command == "displays":
            _list(store)
        elif args.command == "revoke":
            if not store.revoke(args.id):
                print("no such display", file=sys.stderr)
                return 1
            print("revoked")
        else:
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
