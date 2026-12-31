# Change history

## 2026.12.001

- A small Android TV application that shows the page (APK attached to the release); not tried on a television yet.
- A new display can be approved from Sentinel: it shows a QR code and the code, the person confirms which screen asks.
- First version: a read-only display of one or more Sentinels for a TV, a tablet or a browser.
- Full and public mode, pairing of a display by a code approved on the command line, revoking.
- Landscape and portrait, night hours, a still map for weak devices, a band for a new critical finding, Czech and English.
- A local demo with invented data.
- Reads a Sentinel in one request (`GET /api/display`, `ETag`) with a key for a display only; an older Sentinel is read
  part by part as before. Among findings of one severity the newest come first.
