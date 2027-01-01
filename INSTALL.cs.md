# Instalace Sentinel Dashboardu

Anglicky: [INSTALL.md](INSTALL.md). Co dashboard ukazuje a všechna nastavení: [README.md](README.md) (anglicky).

> Příkazy a cesty níže nejsou vyzkoušené na skutečném Raspberry Pi ani proti skutečnému Sentinelu. Aplikace pro televizi je
> vyzkoušená na televizi (jedna televize s Androidem 14); párovací obrazovka na televizi zatím vyzkoušená není.

Vyberte si cestu:

1. [Raspberry Pi s televizí přes HDMI](#1-raspberry-pi-s-televizí-přes-hdmi): služba i obrazovka na jednom Pi.
2. [Služba na vlastním stroji za HTTPS](#2-služba-na-vlastním-stroji-za-https): pro tablety, počítače a více obrazovek.
3. [Android TV](#3-android-tv): malá aplikace, která ukazuje stránku.

Cesty 1 a 2 začínají stejnou [instalací služby](#služba).

## Služba

Potřebujete Debian 13 nebo Raspberry Pi OS na něm založený (Debian 12 a RHEL s `python3.11` nebo novějším by měly
fungovat také), síť během instalace (knihovny Pythonu se stahují a kontrolují proti zapsaným otiskům) a ze stroje
dashboardu přístup přes HTTPS ke každému Sentinelu.

### 1. Balíček

Podepsané balíčky (poslední tři verze) jsou v repozitáři balíčků <https://repo.foxik-iot.cz/sentinel>. Přidá se jednou;
aktualizace pak přicházejí s běžnou aktualizací systému.

```bash
# Debian, Ubuntu, Raspberry Pi OS
curl -fsSLO https://repo.foxik-iot.cz/sentinel-release.asc
gpg --show-keys --fingerprint sentinel-release.asc       # musí souhlasit s otiskem níže
sudo install -D -m 644 sentinel-release.asc /etc/apt/keyrings/sentinel-release.asc
echo "deb [signed-by=/etc/apt/keyrings/sentinel-release.asc] https://repo.foxik-iot.cz/sentinel/deb stable main" \
  | sudo tee /etc/apt/sources.list.d/sentinel.list
sudo apt update && sudo apt install sentinel-dashboard

# RHEL a odvozené
curl -fsSLO https://repo.foxik-iot.cz/sentinel-release.asc
gpg --show-keys --fingerprint sentinel-release.asc       # musí souhlasit s otiskem níže
sudo install -m 644 sentinel-release.asc /etc/pki/rpm-gpg/RPM-GPG-KEY-sentinel-release
sudo curl -fsSo /etc/yum.repos.d/sentinel.repo https://repo.foxik-iot.cz/sentinel.repo
sudo dnf install sentinel-dashboard
```

Otisk vydávacího klíče:

```
A221 EB81 4566 FCCE 99B1  9EBF 240E E2E1 1D07 03AC
```

Balíček vytvoří uživatele `sentinel-dashboard`, soubor `/etc/sentinel-dashboard/dashboard.conf` a datový adresář
`/var/lib/sentinel-dashboard`. První instalace službu také povolí a spustí; aktualizace ji nechá tak, jak ji nechal
správce.

### 2. Spuštění

Po první instalaci služba už běží; když byla zastavená nebo zakázaná:

```bash
sudo systemctl enable --now sentinel-dashboard
```

Nic se neupravuje. Na obrazovce, která má být displejem, otevřete `https://<jméno nebo adresa stroje>:5059/`. Služba má
vlastní certifikát vytvořený při prvním startu, prohlížeč proto jednou varuje; potvrďte ho. Na samotném stroji funguje
bez varování `http://localhost:5159/`. Firewall musí z vaší sítě pustit TCP 5059.

Obrazovka ukáže QR kód a krátký kód. Připojí se jedním ze dvou způsobů (Sentinel Commander 2026.12.203 a novější):

- **Aplikace:** naskenujte QR kód, vyberte Sentinel a potvrďte.
- **Web:** v Sentinelu jako správce bez omezení na stroje zvolte **Přidat displej**, opište kód a zadejte heslo.
  Sentinel si dashboard v místní síti najde sám (`avahi-utils` a `avahi-daemon` na obou); když ho nenajde, zeptá se na
  adresu dashboardu.

Obrazovka, která kód ukázala, je tím spárovaná. Další Sentinel se přidá stejně po stisku tlačítka **+** na spárované
plné obrazovce.

Nastavení spárované obrazovky (jazyk, velikost textu, panely, veřejný režim, noční hodiny, zvuk a další) se pak dělá
v Sentinelu: uživatelské menu, **Displeje** (Sentinel Commander 2026.12.204 nebo novější). Displej dál jen čte a změnu si
vyzvedne s dalším dotazem. Veřejný režim odtud ho jen zpřísní; s více Sentinely platí ten, který ho přidal jako první.

### 3. Ruční nastavení (volitelné)

Jen pro Sentinel zapsaný v konfiguračním souboru. V Sentinelu: **Nastavení → Klíče REST API**, název, rozsah
**`read:display`**, platnost. Každý klíč do vlastního souboru:

```bash
sudo install -m 640 -o root -g sentinel-dashboard /dev/null /etc/sentinel-dashboard/home.key
sudoedit /etc/sentinel-dashboard/home.key          # vložte klíč, jeden řádek
sudoedit /etc/sentinel-dashboard/dashboard.conf
```

```ini
[sentinel:home]
name = Home
public_name = Network A
url = https://sentinel.example.org
key_file = /etc/sentinel-dashboard/home.key
# jen pro certifikát vlastní autority; soubor musí být pro službu čitelný
# ca_bundle = /etc/sentinel-dashboard/ca.pem
```

`url` musí být `https`; obyčejné `http` jen pro Sentinel na stejném stroji. Potom
`sudo sentinel-dashboard check-config` a `sudo systemctl restart sentinel-dashboard`.

## 1. Raspberry Pi s televizí přes HDMI

Služba i prohlížeč běží na stejném Pi a mluví spolu přes `http://localhost:5159`, takže není potřeba certifikát ani
proxy a do sítě nic neposlouchá. Stačí Raspberry Pi OS **Lite** (64bitový, na Debianu 13) nebo Debian 13: žádné
pracovní prostředí. Doporučeno Pi 4 nebo 5 s aspoň 2 GB (na žádném Pi neměřeno).

Nainstalujte službu podle návodu výše a pak:

### Prohlížeč a kioskový kompozitor

```bash
sudo apt update
sudo apt install cage chromium curl
sudo useradd -m -s /bin/bash kiosk
```

`cage` ukazuje jeden program přes celou obrazovku. Uživatel `kiosk` nemá heslo ani `sudo`.

### Spouštěcí skript

Vytvořte `/usr/local/bin/dashboard-kiosk`:

```sh
#!/bin/sh
# počkat na službu, jinak prohlížeč po startu zůstane na chybové stránce
until curl -fsS -o /dev/null http://localhost:5159/; do sleep 2; done
exec chromium --kiosk --ozone-platform=wayland --no-first-run --noerrdialogs --password-store=basic \
    --disable-session-crashed-bubble --autoplay-policy=no-user-gesture-required http://localhost:5159/
```

```bash
sudo chmod 755 /usr/local/bin/dashboard-kiosk
```

Nepřidávejte `--incognito`: spárování je cookie v profilu prohlížeče a při každém startu by se ztratilo.

### Spuštění po startu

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

### Spárování obrazovky

Televize ukáže kód platný 10 minut. Na Pi (například přes SSH):

```bash
sudo sentinel-dashboard pair ABCD-EFGH --name "TV v kanceláři" --mode full
```

`--mode public` pro obrazovku, kterou vidí návštěvy: bez jmen a adres. Další volby: `--lang en`, `--night 22-6|off`,
`--sound`, `--weak` (nehybná mapa místo glóbu pro pomalejší Pi). Po spárování nechte Pi aspoň minutu běžet, aby
prohlížeč zapsal cookie na kartu. Schválení QR kódem ze Sentinelu se k této cestě nehodí: odkaz by musel vést na
`localhost` toho Pi.

### Obrazovka nezhasíná

`cage` nemá spořič ani časovač nečinnosti, na Pi tedy není co vypínat. V nabídce televize vypněte automatické vypnutí a
úsporný režim. Noční hodiny obraz jen ztlumí. Když televize zapnutá až po Pi zůstane černá, restartujte
`dashboard-kiosk`; výstup vynutí `video=HDMI-A-1:1920x1080@60D` přidané do jediného řádku `/boot/firmware/cmdline.txt`.

### Když to nefunguje

```bash
journalctl -u dashboard-kiosk -b -n 50
curl -I http://localhost:5159/
```

`cage` nedovolí přepnout z připojené klávesnice na konzoli: připojte se k Pi přes SSH.

## 2. Služba na vlastním stroji za HTTPS

V `/etc/sentinel-dashboard/dashboard.conf` tu nastavte `listen = 127.0.0.1` a `tls = off`: TLS dělá proxy.

Pro tablety, počítače a obrazovky jinde. Obrazovka potřebuje HTTPS: cookie se přes holé HTTP posílá jen na `localhost`.

Nainstalujte službu podle návodu výše a pak nginx s certifikátem pro jméno dashboardu:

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

Na RHEL dejte soubor do `/etc/nginx/conf.d/` a povolte spojení: `sudo setsebool -P httpd_can_network_connect 1`.

Výchozí `trusted_proxies` už `127.0.0.1` obsahuje. **Proxy na jiném stroji:** `listen` nastavte na neveřejnou adresu
stroje dashboardu (veřejná se odmítne), `trusted_proxies` na adresu proxy a firewallem pusťte jen proxy; tento úsek
není šifrovaný.

Dashboard nechte uvnitř své sítě nebo VPN: ukazuje stav vašich strojů.

### Na tabletu nebo počítači

Otevřete `https://dashboard.example.org` a kód spárujte na stroji dashboardu jako výše. S certifikátem vlastní autority
nejdřív autoritu nainstalujte do zařízení. Nepoužívejte anonymní okno. V nastavení zařízení vypněte zamykání obrazovky
(stránka obrazovku sama neudrží zapnutou) a použijte celou obrazovku (`F11`) nebo „přidat na plochu".

### Schválení ze Sentinelu QR kódem (volitelné)

Potřebuje Sentinel 2026.12.202 nebo novější. Pro každý Sentinel vlastní tajemství:

```bash
sudo install -m 640 -o root -g sentinel-dashboard /dev/null /etc/sentinel-dashboard/home.secret
openssl rand -hex 32 | sudo tee /etc/sentinel-dashboard/home.secret >/dev/null
```

Do `[sentinel:home]` přidejte `secret_file = /etc/sentinel-dashboard/home.secret`, spusťte `check-config` a restartujte.
Do `config.yaml` toho Sentinelu přidejte stejné tajemství a restartujte Sentinel:

```yaml
dashboard:
  url: "https://dashboard.example.org"
  secret: "<obsah souboru home.secret>"
```

Správce pak v Sentinelu otevře `/dashboard/approve`. Hodiny obou serverů držte synchronizované.

## 3. Android TV

Malá aplikace ukazuje stránku z cesty 2 přes celou obrazovku a drží televizi zapnutou. Její APK je v
<https://repo.foxik-iot.cz/sentinel/apk-tv/> a své aktualizace aplikace nabízí sama. Dashboard si najde v místní síti a
u jeho vlastního certifikátu chce jednou potvrdit otisk. Instalace a co dělá:
[android-tv/README.md](android-tv/README.md) (anglicky). Stejnou adresu může otevřít i prohlížeč nebo aplikace typu
„kiosk browser“ v televizi.
Aplikace pro televizi je vyzkoušená na televizi (jedna televize s Androidem 14); párovací obrazovka na televizi zatím
vyzkoušená není.

S čím počítat:

- Televize potřebuje službu na jiném stroji s HTTPS; službu sama nespustí.
- Mnoho zařízení s Android TV nemá prohlížeč; nainstalujete ho z obchodu nebo ručně (sideload).
- V prohlížeči je certifikát vlastní autority problém: mnoho televizí ho neumí nainstalovat. Veřejně důvěryhodný
  certifikát to obejde; aplikace výše nepotřebuje ani jedno.
- Prohlížeč musí být rozumně nový (stránka používá současný JavaScript); starý systémový WebView nemusí ukázat nic.
- Prohlížeč musí uchovat cookies po zavření i po restartu televize, jinak bude pokaždé chtít nový kód. Ověřte to jako
  první: spárovat, restartovat televizi, otevřít znovu.
- Samospuštění po zapnutí, držení v popředí a vypnutí spořiče závisí na televizi a aplikaci.

Když se to neosvědčí, spolehlivá volba je Raspberry Pi v HDMI vstupu (cesta 1, nebo jen její část s prohlížečem
nasměrovaná na adresu z cesty 2).

## Aktualizace a odebrání

`sudo apt upgrade` (nebo instalace novějšího souboru); běžící služba se restartuje sama a obrazovky si načtou novou
stránku. `sudo apt remove sentinel-dashboard` ponechá `/etc/sentinel-dashboard` (s klíči) a
`/var/lib/sentinel-dashboard` (spárované obrazovky); smažte je ručně a klíče smažte i v Sentinelu.
Ztracená nebo předaná obrazovka: `sudo sentinel-dashboard displays` a `sudo sentinel-dashboard revoke ID`.
