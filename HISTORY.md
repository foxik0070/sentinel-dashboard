# Change history

## 2027.01.002

- After a restart of the service a display shows and sounds the first new critical finding again.
- A critical finding that comes back is announced also after the language of the display was changed.
- Wrong claims and approvals sent all at once no longer get past the limit of attempts, and they no longer hold up a
  hand-over from somebody else.
- A pinned certificate that changed is reported as a wrong certificate, not as a Sentinel that does not answer.
- Two Sentinels no longer get the same label on a public display.
- While a Sentinel is added the display keeps asking: no false "screen has no connection", and a new critical finding
  is announced by a red banner with sound over the adding screen, which stays.
- The page loads itself again only when the service answers, so it does not stay on the error page of a proxy.
- Malformed requests get a refusal instead of an internal error.
- The language of finding texts is right also when the first Sentinel of a display is no longer set up.
- One Sentinel written in two ways (letter case, `:443`) is not connected twice.

## 2027.01.001

- A count of two or more digits no longer pushes the words beside it out of the panel.
- `sentinel-dashboard edit ID` changes the name, language, layout, night hours, sound and Sentinels of a paired display
  without pairing it again.
- `claim_from_console = yes`: the first Sentinel can be connected only with a one-time code from
  `sentinel-dashboard claim-code`, so nobody else in the network can connect theirs first.
- A handed Sentinel whose answer arrives in several pieces is no longer refused.
- `forget` also removes the Sentinel from the displays and its id is never given again: a display, a public one too, could
  start to show the data of the next Sentinel.
- Tests and ruff run in CI.

## 2026.12.006

- With several Sentinels, what the controlling one switches off (sound, the panels of findings and machines) no longer
  silences or hides the alarms of the others.
- Pairing: a code that expires while the handed Sentinel is being checked stores nothing (before, the Sentinel stayed
  with a revoked key and no new code could hand it over); a code used at its last moment still pairs the display.

## 2026.12.005

- Settings of a display are made in Sentinel ("Displays", needs Sentinel Commander 2026.12.204): language, text size,
  turning globe and attack pulses, cheap mode, which panels are shown, public mode, night hours and sound. A change shows
  with the next question; the display still only reads. With several Sentinels the one that added the display first counts.
  Public mode from there only makes a display stricter, and it holds over a restart. An older Sentinel changes nothing.
- Pairing: one request lost on the way no longer replaces the code on the screen (an approval of it was lost with it).

## 2026.12.004

- Android TV application: the character of Sentinel Dashboard on the launcher banner, icon and first screens, the
  colours of the page and a filled focus of the remote.

## 2026.12.003

- Fixed: on an Android TV the pairing screen and the dashboard were drawn twice as large, off the screen.
- The dashboard uses the resolution and the shape of the screen: no black bars, the globe and the QR code are drawn at
  the pixels of the device (at 4K the globe is redrawn every 0.4 s to keep the load low).
- Android TV application: finding the dashboard in the network made more robust (IPv4 preferred over a link-local
  address, repeated resolving, Wi-Fi multicast lock).
- The dashboard announces itself also when `avahi-utils` is installed while it already runs.
- INSTALL: the first installation of the package starts the service.

## 2026.12.002

- The globe turns (once in three minutes) and attacks move along arcs from each country to home, as often as its count
  of the last 24 hours says; on a public display, which has no home, rings spread from the country. It is a picture of the
  counts, not of single attacks. A list names the six countries with the most attacks and marks the one in front.
  About 15 frames a second, nothing while the page is hidden or at night; `--weak` keeps the still flat map and a device
  set to reduced motion the still globe.
- Nothing to type on the dashboard: without a Sentinel it shows a QR code and a code. The application scans it, or an
  administrator types the code in Sentinel ("Add a display"); the screen that showed it is paired. Another Sentinel is
  added after the **+** button of a paired full display. Needs Sentinel Commander 2026.12.203.
- The package serves HTTPS in the local network with its own certificate (`tls`, `local_port`); an existing
  configuration stays as it is. The dashboard is announced by mDNS while it runs (needs `avahi-utils`).
- Commands `sentinels` and `forget`.
- Android TV application: finds the dashboard in the local network, works with its own certificate after you confirm the
  fingerprint once, offers its updates from the repository of the author, and has the version of the dashboard. Not tried
  on a television yet.
- Requests from a few addresses can no longer keep a new display from getting a code; wrong attempts are limited for each
  network alone (an IPv6 /64 counts as one).

## 2026.12.001

- A small Android TV application that shows the page (APK attached to the release); not tried on a television yet.
- A new display can be approved from Sentinel: it shows a QR code and the code, the person confirms which screen asks.
- First version: a read-only display of one or more Sentinels for a TV, a tablet or a browser.
- Full and public mode, pairing of a display by a code approved on the command line, revoking.
- Landscape and portrait, night hours, a still map for weak devices, a band for a new critical finding, Czech and English.
- A local demo with invented data.
- Reads a Sentinel in one request (`GET /api/display`, `ETag`) with a key for a display only; an older Sentinel is read
  part by part as before. Among findings of one severity the newest come first.
