# Sentinel Dashboard

![Sentinel Dashboard](assets/banner.gif)

A read-only picture of one or more Sentinels for a TV, a tablet or a browser: the state in one large number, the newest
serious findings, machines, duty, a globe of attacks, and a panel that changes between services, disks, temperatures and
the machines online. It only reads; nothing can be changed from a display.

**Status: first version.** Signed `.deb` and `.rpm` packages are in the package repository
<https://repo.foxik-iot.cz/sentinel> ([how to install](INSTALL.md#1-package)); the APK for Android TV is in
<https://repo.foxik-iot.cz/sentinel/apk-tv/> and then updates itself (it asks first). It has not run against a real Sentinel yet, only against the made-up one in
`demo/`.

**Installation guides:** [INSTALL.md](INSTALL.md) ([česky](INSTALL.cs.md)): Raspberry Pi with a TV, a service behind
HTTPS for tablets and computers, the application for Android TV.

```
Sentinel A ─┐ HTTPS, key of A                       ┌─ TV / Raspberry Pi
Sentinel B ─┴──► sentinel-dashboard ◄── HTTPS ──────┼─ tablet
                  one reader for each               └─ any browser
```

## Try it with invented data

```sh
python3 -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/python -m demo.demo                # then open http://localhost:5059
```

The demo approves every display by itself. Options: `--state normal|ok|critical|silent`, `--mode public`, `--lang en`,
`--weak`, `--night 22-6`, `--today` (only what a Sentinel of today offers).

## Configuration

`/etc/sentinel-dashboard/dashboard.conf` (or `--config`, or `SENTINEL_DASHBOARD_CONFIG`):

```ini
[dashboard]
listen = 0.0.0.0
port = 5059
tls = on
local_port = 5159
data_dir = /var/lib/sentinel-dashboard
# latitude, longitude for the globe of a full display; never shown on a public one
home = 50.1, 14.4
trusted_proxies = 127.0.0.1/32, ::1/128

[sentinel:home]
name = Home
# the label on public displays; without it "Sentinel 1"
public_name = Network A
url = https://sentinel.example.org
key_file = /etc/sentinel-dashboard/home.key
# ca_bundle = /etc/sentinel-dashboard/ca.pem
# secret_file = /etc/sentinel-dashboard/home.secret    # lets this Sentinel approve new displays
```

The package runs it as the service `sentinel-dashboard` and installs the command of the same name; from a source tree it
is `python -m sentinel_dashboard serve`. `check-config` reads the configuration and the keys.

With `tls = off` put a proxy before the service (nginx, Caddy), let it set `X-Forwarded-For` and name it in
`trusted_proxies`. The cookie of a display is `Secure`, so a display needs HTTPS (plain HTTP works on `localhost` only).

### Connecting a Sentinel

No file to edit and nothing to type on the dashboard; needs Sentinel Commander 2026.12.203 or newer. A dashboard with no
Sentinel shows a QR code and a short code (valid 10 minutes, renewed by itself).

- **Application:** the QR code carries the address of the dashboard, a one-time secret and the fingerprint of its
  certificate. The application asks the chosen Sentinel for a `read:display` key and hands it over.
- **Web:** an administrator chooses "Add a display" in Sentinel and types the code. Sentinel looks for a waiting
  dashboard in the local network (mDNS, `_sentinel-dashboard._tcp`, announced while the service runs, so that the
  Android TV application finds it too) or asks for its address. Before it sends anything, the dashboard must prove that it knows the code, bound to its certificate.

The browser that showed the code becomes the paired display (full mode). Further Sentinels are added after the **+**
button of a paired full display, so nobody else in the network can add one. `sentinel-dashboard sentinels` lists,
`forget <id>` removes (then restart).

**Know:** until it has its first Sentinel, anybody who reaches the dashboard can ask for a code and connect their own.
Connect it right after installation; a wrong one is removed with `forget`.
Where others share the network, set `claim_from_console = yes` under `[dashboard]` before the first start: the code on the
screen then hands nothing over. Run `sudo sentinel-dashboard claim-code` on the server and type the printed code (valid
10 minutes, once) in Sentinel under "Add a display" (the web way only; the QR code is not offered). Afterwards the screens
are paired as usual.

`listen`, `port` (5059), `tls = on` (own certificate, made at the first start, in the data directory) and `local_port`
(5159, plain HTTP for a browser on the same machine) are set this way by the package. A configuration without `tls`
keeps plain HTTP behind a proxy, as before.

### The key to Sentinel

For a Sentinel added in the file (a connected one gets its key by itself). One key for each Sentinel, scope `read:display`, with an expiry: it opens `GET /api/display` and nothing else. Only a
Sentinel older than 2026.12.202 needs a `read` key instead, and **a stolen `read` key reads all findings and machines**;
never use `read:root`, `write` or `admin`. With `user_scope.enabled` make the key under an account that has only
`overview`, `incidents.read`, `agents`, `reports` (the online history) and `infra`, without a limit to some machines:
Sentinel gives the numbers of Alert to no other key. Attacks also need Alert set up in Sentinel as for its own web.

## Displays

A new display opens the address of the service and shows a code, valid 10 minutes. An administrator approves it on the
server of the dashboard (the command goes on as the user of the service):

```sh
sudo sentinel-dashboard pair ABCD-EFGH --name "Office TV" --mode public
```

`--mode full|public` has no default. Further: `--sentinels home,work`, `--lang cs|en`, `--layout auto|landscape|portrait`,
`--night 22-6|off`, `--sound`, `--weak`. A display cannot choose or change any of it. `displays` lists them,
`revoke ID` removes one: within 10 seconds it wipes its picture and offers a new code.

`sudo sentinel-dashboard edit ID --name "Hall" --lang en --night off --sound --sentinels home` changes a paired display
without pairing it again (also `--layout`, `--weak`, `--no-sound`, `--no-weak`; the mode stays). Settings made in Sentinel
take precedence over these.

### Approval from Sentinel

With a `secret_file` (32+ characters, one for each Sentinel) and the same secret in that Sentinel (2026.12.202 or newer,
section `dashboard` of config.yaml: `url` of this service, `secret`), the display also shows a QR code and an
administrator can approve it without access to this server:

1. In Sentinel, `/dashboard/approve`: type the code, choose name, mode, language and the rest, give the password again.
2. The link leads here. The page shows which screen is asking (address, browser, how long ago); the person confirms it.

The display gets the data of that Sentinel only. It is never a sign-in to Sentinel. The two servers do not call each
other, but their clocks must agree within a few minutes. Ten refused approvals a minute for an address are the limit.

For a client of its own: `POST /v1/approve` with `{"assertion": "sdp1.…"}` returns what is to be shown,
`POST /v1/approve/confirm` with the same body pairs. The QR code holds `sentinel-dashboard:pair?v=1&code=ABCDEFGH`.
A client must take the address of the dashboard from Sentinel, never from the QR code.

**Public mode** is built from a list of allowed fields: severity, a general kind of finding, the public label of the
Sentinel, age, states of machines in a random order, values of disks and temperatures, how many services run, whether
the duty is covered, attacks by country without home. A visitor still sees that something critical is open and for how
long.

### Settings from Sentinel

With Sentinel Commander 2026.12.204 or newer an administrator without limits opens "Displays" in the user menu of Sentinel:
name, language, text size, turning globe and attack pulses, cheap mode, which panels are shown, public mode, night hours and
sound, or removal of the display's key. A change shows with the next question; the display still only reads. "As on the
display" keeps what was chosen at pairing. Public mode from there only makes a display stricter, and it holds over a
restart. With several Sentinels on one display, the one that added it first counts. An older Sentinel changes nothing.

## Screens

The page is measured in units of a 1920x1080 (portrait 1080x1920) stage, scaled to the screen and stretched to its
shape, and draws the globe and the QR code at the pixels of the device (720p to 4K, portrait, phones).

## The globe

The globe turns once in three minutes, pulses fly from each country to home as often as its count of the last 24 hours
says (without home, on a public display, rings spread from the country), and a list names the six largest with their
counts. These are counts, not single events. Drawing takes noticeably more processor time than a still page: on a weak
device pair the display with `--weak` (still flat map). Measured in headless Chrome without a graphics card on one x86
machine: about 28 % of one core at 1080p and 40 % at 4K (there the globe itself is redrawn every 0.4 s). A device set to reduced motion shows a still globe.

## What is read

A Sentinel Commander 2026.12.202 or newer is asked one thing: `GET /api/display?lang=` every 20 s (for each language of a
display), with `If-None-Match`, so an unchanged state is an empty `304`. It holds everything a wall shows and no
addresses; a key of the scope `read:display` may ask nothing else. Places of
attacks and watched services also need a Sentinel Alert 2026.12.096 or newer.

An older Sentinel has no such address. It is then asked part by part with a `read` key, and once an hour again for
`/api/display`:

| Shown | From | Every |
|---|---|---|
| Findings | `GET /api/overview` | 20 s |
| Machines, disks | `GET /api/agents/list` | 60 s |
| Duty | `GET /api/duty` | 10 min |
| Machines online over 24 h | `GET /api/health/history?days=1` | 5 min |
| Attacks, countries | `GET /api/alert/view/summary`, `countries` | 30 s, 5 min |
| Places of attacks, services | `GET /api/alert/view/places`, `services` (missing before Alert 096) | 5 min, 60 s |

About 8 requests a minute in this way. What an older Sentinel does not offer (places, services, temperatures, the kind of
a finding) is left out; without places the globe has no points and a public display says only "Finding".

## Not built

A web page on the dashboard itself for administrators of displays (their settings are made in Sentinel).
A display does not keep the previous version of the page.

## Development

```sh
venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest        # tests of the page need Chrome or Chromium, otherwise they are skipped
venv/bin/ruff check .
```

Python 3.11 or newer.

## Third-party

QR code: [qrcodejs](https://github.com/davidshimjs/qrcodejs), MIT License. Country outlines: [Natural Earth](https://www.naturalearthdata.com/), public domain. Font: Roboto, Apache License 2.0.
