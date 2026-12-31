# Sentinel Dashboard for Android TV

A shell for the page of [Sentinel Dashboard](../README.md): it shows the page full screen and keeps the television on.
All that is shown is decided by the page, so a new page needs no new APK.

**Status: the TV application has been tried on a TV (one Android 14 television); the pairing screen has not been tried on a TV yet.** It builds and the unit tests (addresses, certificate pin, versions of updates) pass.

**Resolution.** The page is drawn at the pixels the system gives the WebView. Many 4K televisions give applications a
1920x1080 surface and scale it up; Android offers its full resolution to video surfaces only, so this shell cannot ask
for more.

## What it does

- An entry and a banner in the Android TV launcher; everything is done with the remote.
- At the first start it looks for the dashboard in the local network (mDNS, `_sentinel-dashboard._tcp`; the dashboard
  needs `avahi-utils`) and offers what it finds: press OK. The HTTPS address can also be typed.
  **Hold Back (or Menu) for one second** to choose again, for example after the dashboard got another IP address.
  A short Back leaves the application (or closes that screen).
- The screen stays on and the screen saver does not start while the application is in front.
- Only the origin of that address is loaded (scheme, host, port). The address has no path: the dashboard runs at the root.
- When the address cannot be opened, it says so and tries again every 15 seconds.
- The display is paired as any other: the page shows a code, see the README of the dashboard. Its cookie is kept over
  restarts. It is excluded from backups; removing the application or its data means pairing again.
- Czech and English, by the language of the television (the page has the language chosen at pairing).
- Permissions: `INTERNET`, `CHANGE_WIFI_MULTICAST_STATE` (the search) and `REQUEST_INSTALL_PACKAGES` (updates). No analytics, no libraries; the metrics and Safe Browsing of the WebView are off.

**It does not start by itself after the television is switched on.** Android 10 and newer do not let an ordinary
application open its window from the background, and the application does not ask for a permission to try. Start it from
the launcher. Many televisions return to the last application after standby; that depends on the maker.

Android 8 or newer, and an Android System WebView of version 103 or newer (updated by Google Play).

## Install

```sh
adb connect 192.0.2.10
adb install sentinel-dashboard-tv-<version>.apk   # from https://repo.foxik-iot.cz/sentinel/apk-tv/
```

Allow developer options and network debugging on the television first.

## Updates

At the start and then once a day the application reads `https://repo.foxik-iot.cz/sentinel/apk-tv/latest.json`; nothing
about the television is sent. A newer version is offered; after **Download and install** the package must match the
SHA-256, carry the same signing certificate as the installed application and be newer. Then the installer of Android
takes over and asks you: nothing is installed silently. Android may first want you to allow this application to install
packages; a television without that setting is updated by `adb install -r`. A build signed by another key (a debug
build) does not accept these updates.

## Certificate

Plain HTTP is refused. A certificate of a public authority, or of an authority installed on the television, is used
without questions. For any other certificate, which includes the one the dashboard makes itself, the application shows
its SHA-256 fingerprint. Compare it on the machine of the dashboard:

```sh
sudo openssl x509 -in /var/lib/sentinel-dashboard/tls-cert.pem -noout -fingerprint -sha256
```

After you confirm it, exactly that certificate is accepted for that address. A changed certificate is refused and asked
about again.

## Build

JDK 17 or newer and the Android SDK with platform 35 (`ANDROID_HOME`, or `sdk.dir` in `local.properties`).

```sh
./gradlew testDebugUnitTest assembleDebug     # app/build/outputs/apk/debug/app-debug.apk
./gradlew assembleRelease                     # unsigned: sign it with your own key before installing
# version: the file VERSION of the dashboard
```

The debug APK is signed by the debug key of the machine that built it and is debuggable (whoever has debugging access to
the television can read the cookie of the display). It is for trying out; for a wall use a signed release.
An update must be signed by the same key, otherwise remove the application first.
