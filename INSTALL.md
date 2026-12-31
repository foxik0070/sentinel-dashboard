# Installing Sentinel Dashboard

Czech: [INSTALL.cs.md](INSTALL.cs.md). What the dashboard shows and every setting: [README.md](README.md).

> The commands and paths below have not been run on a real Raspberry Pi, Android TV or against a real Sentinel.

Choose the way:

1. [Raspberry Pi with a TV on HDMI](#1-raspberry-pi-with-a-tv-on-hdmi): service and screen on one Pi.
2. [Service on its own host behind HTTPS](#2-service-on-its-own-host-behind-https): for tablets, computers and more screens.
3. [Android TV](#3-android-tv): a small application that shows the page.

Ways 1 and 2 start with the same [installation of the service](#the-service).

## The service

You need Debian 13 or Raspberry Pi OS based on it (Debian 12 and RHEL with `python3.11` or newer should work too),
network access during the installation (the Python libraries are downloaded and checked against recorded hashes) and,
from the dashboard host, HTTPS access to each Sentinel.

### 1. Package

Signed packages (the last three versions) are in the package repository <https://repo.foxik-iot.cz/sentinel>. Add it once;
updates then come with the usual system upgrade.

```bash
# Debian, Ubuntu, Raspberry Pi OS
curl -fsSLO https://repo.foxik-iot.cz/sentinel-release.asc
gpg --show-keys --fingerprint sentinel-release.asc       # must match the fingerprint below
sudo install -D -m 644 sentinel-release.asc /etc/apt/keyrings/sentinel-release.asc
echo "deb [signed-by=/etc/apt/keyrings/sentinel-release.asc] https://repo.foxik-iot.cz/sentinel/deb stable main" \
  | sudo tee /etc/apt/sources.list.d/sentinel.list
sudo apt update && sudo apt install sentinel-dashboard

# RHEL and derivatives
curl -fsSLO https://repo.foxik-iot.cz/sentinel-release.asc
gpg --show-keys --fingerprint sentinel-release.asc       # must match the fingerprint below
sudo install -m 644 sentinel-release.asc /etc/pki/rpm-gpg/RPM-GPG-KEY-sentinel-release
sudo curl -fsSo /etc/yum.repos.d/sentinel.repo https://repo.foxik-iot.cz/sentinel.repo
sudo dnf install sentinel-dashboard
```

Fingerprint of the release key:

```
A221 EB81 4566 FCCE 99B1  9EBF 240E E2E1 1D07 03AC
```

The package creates the user `sentinel-dashboard`, `/etc/sentinel-dashboard/dashboard.conf` and the data directory
`/var/lib/sentinel-dashboard`. It does not start anything yet.

### 2. A key of each Sentinel

Which Sentinels are shown is chosen for each installation: one or more.

In Sentinel: **Settings → REST API keys**, a name, scope **`read:display`**, an expiry. The key is shown once.

A Sentinel **older than 2026.12.202** has no such scope and needs a `read` key. **A stolen `read` key reads all findings
and machines.** Never use `read:root`, `write` or `admin`. With `user_scope.enabled` see
[the key to Sentinel](README.md#the-key-to-sentinel).

Put each key in a file of its own (`home` is a name you choose: small letters, digits, `-`, at most 20):

```bash
sudo install -m 640 -o root -g sentinel-dashboard /dev/null /etc/sentinel-dashboard/home.key
sudoedit /etc/sentinel-dashboard/home.key          # paste the key, one line
```

### 3. Configuration

```bash
sudoedit /etc/sentinel-dashboard/dashboard.conf
```

Keep the `[dashboard]` section and add one section per Sentinel:

```ini
[sentinel:home]
name = Home
public_name = Network A
url = https://sentinel.example.org
key_file = /etc/sentinel-dashboard/home.key
# only for a certificate of your own authority; the file must be readable by the service
# ca_bundle = /etc/sentinel-dashboard/ca.pem
```

`url` must be `https`; plain `http` is accepted only for a Sentinel on the same machine.

### 4. Start

```bash
sudo sentinel-dashboard check-config
sudo systemctl enable --now sentinel-dashboard
systemctl status sentinel-dashboard
journalctl -u sentinel-dashboard -n 30
```

The service listens on `127.0.0.1:5059`. After a change of the configuration run `check-config` and
`sudo systemctl restart sentinel-dashboard`.

## 1. Raspberry Pi with a TV on HDMI

Service and browser run on the same Pi and talk over `http://localhost:5059`, so no certificate and no proxy is needed
and nothing listens on the network. Raspberry Pi OS **Lite** (64-bit, based on Debian 13) or Debian 13 is enough: no
desktop. A Pi 4 or 5 with at least 2 GB is recommended (not measured on any Pi).

Install the service as above, then:

### Browser and kiosk compositor

```bash
sudo apt update
sudo apt install cage chromium curl
sudo useradd -m -s /bin/bash kiosk
```

`cage` shows one program on the whole screen. The user `kiosk` has no password and no `sudo`.

### Start script

Create `/usr/local/bin/dashboard-kiosk`:

```sh
#!/bin/sh
# wait for the service, otherwise the browser stays on an error page after boot
until curl -fsS -o /dev/null http://localhost:5059/; do sleep 2; done
exec chromium --kiosk --ozone-platform=wayland --no-first-run --noerrdialogs --password-store=basic \
    --disable-session-crashed-bubble --autoplay-policy=no-user-gesture-required http://localhost:5059/
```

```bash
sudo chmod 755 /usr/local/bin/dashboard-kiosk
```

Do not add `--incognito`: the pairing is a cookie in the profile of the browser and would be lost at every start.

### Start after boot

`/etc/pam.d/cage`:

```
auth     required pam_unix.so nullok
account  required pam_unix.so
session  required pam_unix.so
session  required pam_systemd.so
```

`/etc/systemd/system/dashboard-kiosk.service`:

```ini
[Unit]
Description=Sentinel Dashboard on the TV
After=systemd-user-sessions.service sentinel-dashboard.service getty@tty1.service
Wants=sentinel-dashboard.service
Conflicts=getty@tty1.service

[Service]
User=kiosk
PAMName=cage
TTYPath=/dev/tty1
TTYReset=yes
TTYVHangup=yes
TTYVTDisallocate=yes
StandardInput=tty-fail
UtmpIdentifier=tty1
UtmpMode=user
ExecStart=/usr/bin/cage -- /usr/local/bin/dashboard-kiosk
ExecStartPost=+/usr/bin/chvt 1
Restart=always
RestartSec=5

[Install]
WantedBy=graphical.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable dashboard-kiosk
sudo systemctl set-default graphical.target
sudo reboot
```

### Pair the screen

The TV shows a code, valid 10 minutes. On the Pi (for example over SSH):

```bash
sudo sentinel-dashboard pair ABCD-EFGH --name "Office TV" --mode full
```

`--mode public` for a screen visitors can see: no names, no addresses. Other options: `--lang en`, `--night 22-6|off`,
`--sound`, `--weak` (a still map instead of the globe, for a slower Pi). Leave the Pi running for a minute after pairing,
so that the browser writes the cookie to the card. The QR code approval from Sentinel does not fit this way: its link
would have to reach `localhost` of the Pi.

### The screen never goes dark

`cage` has no screen saver and no idle timer, so nothing has to be switched off on the Pi. Switch off the automatic power
off and energy saving in the menu of the TV. The night hours only dim the picture. If a TV switched on after the Pi stays
black, restart `dashboard-kiosk`; adding `video=HDMI-A-1:1920x1080@60D` to the single line of `/boot/firmware/cmdline.txt`
forces the output.

### When it does not work

```bash
journalctl -u dashboard-kiosk -b -n 50
curl -I http://localhost:5059/
```

`cage` does not let an attached keyboard switch to a console: reach the Pi over SSH.

## 2. Service on its own host behind HTTPS

For tablets, computers and screens elsewhere. A display needs HTTPS: its cookie is sent over plain HTTP to `localhost` only.

Install the service as above, then nginx with a certificate for the name of the dashboard:

```bash
sudo apt install nginx
```

`/etc/nginx/sites-available/sentinel-dashboard`:

```nginx
server {
    listen 80;
    server_name dashboard.example.org;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name dashboard.example.org;
    ssl_certificate     /etc/ssl/dashboard/fullchain.pem;
    ssl_certificate_key /etc/ssl/dashboard/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:5059;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/sentinel-dashboard /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

On RHEL put the file in `/etc/nginx/conf.d/` and allow the connection: `sudo setsebool -P httpd_can_network_connect 1`.

The default `trusted_proxies` already holds `127.0.0.1`. **A proxy on another machine:** set `listen` to the private
address of the dashboard host (a public one is refused), `trusted_proxies` to the address of the proxy, and let the
firewall admit only the proxy; that part of the way is not encrypted.

Keep the dashboard inside your network or VPN: it shows the state of your machines.

### On the tablet or computer

Open `https://dashboard.example.org`, then pair the code on the dashboard host as above. With a certificate of your own
authority, install the authority on the device first. Do not use a private window. In the settings of the device switch
off screen locking (the page does not keep the screen awake) and use full screen (`F11`) or "add to home screen".

### Approval from Sentinel with a QR code (optional)

Needs Sentinel 2026.12.202 or newer. One secret for each Sentinel:

```bash
sudo install -m 640 -o root -g sentinel-dashboard /dev/null /etc/sentinel-dashboard/home.secret
openssl rand -hex 32 | sudo tee /etc/sentinel-dashboard/home.secret >/dev/null
```

In `[sentinel:home]` add `secret_file = /etc/sentinel-dashboard/home.secret`, run `check-config`, restart. In
`config.yaml` of that Sentinel add the same secret and restart Sentinel:

```yaml
dashboard:
  url: "https://dashboard.example.org"
  secret: "<the content of home.secret>"
```

An administrator then opens `/dashboard/approve` in Sentinel. Keep the clocks of both servers synchronised.

## 3. Android TV

A small application shows the page of way 2 full screen and keeps the television on. Its APK is attached to the
[releases](https://github.com/foxik0070/sentinel-dashboard/releases) (not in the folder of the application updates);
installing it and what it does: [android-tv/README.md](android-tv/README.md). A browser or a "kiosk browser"
application on the TV may open the same address. **None of this has been tested on a television.**

What to expect:

- The TV needs the service on another host with HTTPS; it cannot run the service.
- Many Android TV devices come without a browser; you install one from the store or by sideloading.
- A certificate of your own authority is a problem: many TVs cannot install one, or the application ignores it. A
  publicly trusted certificate avoids that.
- The browser must be reasonably new (the page uses current JavaScript); an old system WebView may show nothing.
- The browser must keep cookies after it is closed and after a restart of the TV, otherwise it asks for a new code each
  time. Check this first: pair, restart the TV, open again.
- Starting by itself after power on, staying in front and switching off the screen saver depend on the TV and the
  application.

If it does not hold up, a Raspberry Pi on the HDMI input (way 1, or only its browser part pointed at the address of
way 2) is the predictable choice.

## Update, removal

`sudo apt upgrade` (or install the newer package file); a running service restarts by itself and the displays load the
new page. `sudo apt remove sentinel-dashboard` keeps `/etc/sentinel-dashboard` (with the keys) and
`/var/lib/sentinel-dashboard` (the paired displays); delete them by hand and delete the keys in Sentinel.
A lost or given away screen: `sudo sentinel-dashboard displays`, then `sudo sentinel-dashboard revoke ID`.
