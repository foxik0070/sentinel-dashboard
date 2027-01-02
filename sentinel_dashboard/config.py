"""Configuration: a small INI file. An unknown name is an error, so a typing mistake does not go unnoticed."""
import configparser
import ipaddress
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

DEFAULT_PATH = "/etc/sentinel-dashboard/dashboard.conf"
MAIN_KEYS = {"listen", "port", "tls", "local_port", "trusted_proxies", "data_dir", "home",
             "claim_from_console"}
SENTINEL_KEYS = {"name", "public_name", "url", "key_file", "ca_bundle", "secret_file"}
LOOPBACK_NAMES = ("localhost", "127.0.0.1", "::1")


class ConfigError(Exception):
    pass


@dataclass
class SentinelConfig:
    id: str
    name: str
    public_name: str
    url: str
    key: str = field(repr=False)
    ca_bundle: str = ""
    secret: str = field(default="", repr=False)     # shared with this Sentinel: it may approve displays
    fingerprint: str = ""                           # pinned certificate of a Sentinel that has its own


@dataclass
class Config:
    listen: str = "127.0.0.1"
    port: int = 5059
    tls: bool = False           # own certificate on `port`; off for a configuration with a proxy before the service
    local_port: int = 0         # with tls: plain HTTP for a browser on this machine
    trusted_proxies: list = field(default_factory=lambda: [ipaddress.ip_network("127.0.0.1/32"),
                                                           ipaddress.ip_network("::1/128")])
    data_dir: str = "/var/lib/sentinel-dashboard"
    home: tuple = None          # (latitude, longitude) for the globe of a full display
    claim_from_console: bool = False    # the first Sentinel only with a code made on this machine
    sentinels: list = field(default_factory=list)

    @property
    def database(self):
        return os.path.join(self.data_dir, "dashboard.db")


def _check_url(url):
    p = urlsplit(url)
    if p.scheme == "https" and p.hostname:
        return url.rstrip("/")
    if p.scheme == "http" and p.hostname in LOOPBACK_NAMES:
        return url.rstrip("/")
    raise ConfigError(f"url must be https (http only for this machine): {p.scheme}://{p.hostname}")


def _sentinel(sid, values, number):
    unknown = sorted(set(values) - SENTINEL_KEYS)
    if unknown:
        raise ConfigError(f"[sentinel:{sid}]: unknown setting {', '.join(unknown)}")
    missing = sorted({"name", "url", "key_file"} - set(values))
    if missing:
        raise ConfigError(f"[sentinel:{sid}]: {', '.join(missing)} is missing")
    try:
        with open(values["key_file"], encoding="utf-8") as f:
            key = f.read().strip()
    except OSError as e:
        raise ConfigError(f"[sentinel:{sid}]: cannot read the key: {e}") from None
    if not re.fullmatch(r"[!-~]{8,200}", key):
        raise ConfigError(f"[sentinel:{sid}]: the key file must hold one key")
    ca = values.get("ca_bundle", "")
    if ca and not os.path.isfile(ca):
        raise ConfigError(f"[sentinel:{sid}]: ca_bundle does not exist")
    secret = ""
    if values.get("secret_file"):
        try:
            with open(values["secret_file"], encoding="utf-8") as f:
                secret = f.read().strip()
        except OSError as e:
            raise ConfigError(f"[sentinel:{sid}]: cannot read the secret: {e}") from None
        if not re.fullmatch(r"[!-~]{32,200}", secret):
            raise ConfigError(f"[sentinel:{sid}]: the secret needs at least 32 characters")
    # without a label of its own a public display shows a number, never the name: a name may be an institution
    return SentinelConfig(sid, values["name"], values.get("public_name") or f"Sentinel {number}",
                          _check_url(values["url"]), key, ca, secret)


def add_linked(cfg, rows):
    """Sentinels handed to the service, after those of the file. -> the ones added."""
    added = []
    for row in rows:
        if any(s.id == row["id"] for s in cfg.sentinels):
            continue
        taken = {s.public_name for s in cfg.sentinels}       # one handed over again leaves a gap in the numbers
        label = next(f"Sentinel {n}" for n in range(1, len(taken) + 2) if f"Sentinel {n}" not in taken)
        added.append(SentinelConfig(row["id"], row["name"], label, row["url"], row["key"],
                                    row["ca_bundle"], row["secret"],
                                    row["fingerprint"] or ""))
        cfg.sentinels.append(added[-1])
    return added


def load(path=None):
    path = path or os.environ.get("SENTINEL_DASHBOARD_CONFIG") or DEFAULT_PATH
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with open(path, encoding="utf-8") as f:
            parser.read_file(f)
    except (OSError, UnicodeDecodeError, configparser.Error) as e:
        raise ConfigError(f"{path}: {e}") from None
    cfg = Config()
    values = dict(parser["dashboard"]) if parser.has_section("dashboard") else {}
    unknown = sorted(set(values) - MAIN_KEYS)
    if unknown:
        raise ConfigError(f"{path}: unknown setting {', '.join(unknown)}")
    try:
        if "listen" in values:
            cfg.listen = str(ipaddress.ip_address(values["listen"]))
        if "port" in values:
            cfg.port = int(values["port"])
        if "tls" in values:
            cfg.tls = parser["dashboard"].getboolean("tls")
        if "claim_from_console" in values:
            cfg.claim_from_console = parser["dashboard"].getboolean("claim_from_console")
        if "local_port" in values:
            cfg.local_port = int(values["local_port"])
        if "trusted_proxies" in values:
            cfg.trusted_proxies = [ipaddress.ip_network(p.strip()) for p in values["trusted_proxies"].split(",") if p.strip()]
        if "home" in values:
            lat, lon = (float(x) for x in values["home"].split(","))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("home is outside the map")
            cfg.home = (lat, lon)
    except ValueError as e:
        raise ConfigError(f"{path}: {e}") from None
    if ipaddress.ip_address(cfg.listen).is_global:
        raise ConfigError(f"{path}: listen must not be a public address, the service is made for the local network")
    cfg.data_dir = values.get("data_dir", cfg.data_dir)
    for section in parser.sections():
        if section == "dashboard":
            continue
        match = re.fullmatch(r"sentinel:([a-z0-9-]{1,20})", section)
        if not match:
            raise ConfigError(f"{path}: unknown section [{section}]")
        cfg.sentinels.append(_sentinel(match[1], dict(parser[section]), len(cfg.sentinels) + 1))
    secrets_used = [s.secret for s in cfg.sentinels if s.secret]
    if len(secrets_used) != len(set(secrets_used)):       # the secret says which Sentinel approved
        raise ConfigError(f"{path}: every Sentinel needs a secret of its own")
    return cfg
