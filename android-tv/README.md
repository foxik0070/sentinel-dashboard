# Sentinel Dashboard for Android TV

A shell for the page of [Sentinel Dashboard](../README.md): it shows the page full screen and keeps the television on.
All that is shown is decided by the page, so a new page needs no new APK.

**Status: not tried on a television or an emulator yet.** It builds and the tests of the address rules pass.

## What it does

- An entry and a banner in the Android TV launcher; everything is done with the remote.
- At the first start it asks for the HTTPS address of the dashboard. **Hold Back (or Menu) for one second** to change it.
  A short Back leaves the application (or closes the address screen).
- The screen stays on and the screen saver does not start while the application is in front.
- Only the origin of that address is loaded (scheme, host, port). The address has no path: the dashboard runs at the root.
- When the address cannot be opened, it says so and tries again every 15 seconds.
- The display is paired as any other: the page shows a code, see the README of the dashboard. Its cookie is kept over
  restarts. It is excluded from backups; removing the application or its data means pairing again.
- Czech and English, by the language of the television (the page has the language chosen at pairing).
- The only permission is `INTERNET`. No analytics, no libraries; the metrics and Safe Browsing of the WebView are off.

**It does not start by itself after the television is switched on.** Android 10 and newer do not let an ordinary
application open its window from the background, and the application does not ask for a permission to try. Start it from
the launcher. Many televisions return to the last application after standby; that depends on the maker.

Android 8 or newer, and an Android System WebView of version 103 or newer (updated by Google Play).

## Install

The APK is attached to the [releases](https://github.com/foxik0070/sentinel-dashboard/releases) of Sentinel Dashboard. Allow developer
options and network debugging on the television, then:

```sh
adb connect 192.0.2.10
adb install <downloaded file>.apk      # own build: app/build/outputs/apk/debug/app-debug.apk
```

## HTTPS and an own certificate authority

A certificate error is never ignored: nothing is shown until the certificate is trusted. Plain HTTP is refused.

- **The simplest way is a certificate of a public authority** (for example Let's Encrypt, which also works for a name that
  is reachable only inside, with the DNS challenge).
- **An authority installed on the television** is trusted (`res/xml/network_security_config.xml`): copy the certificate
  of the authority (not the server, never its key) to the television and add it in Settings, under security,
  credentials, "CA certificate". The server must send the name it is opened by in `subjectAltName`.
- **Many televisions have no such screen.** Then build the application with the authority inside: put its certificate
  (PEM) to `app/src/main/res/raw/own_ca.pem`, add `<certificates src="@raw/own_ca" />` to the `trust-anchors` in
  `network_security_config.xml` and build. Do not commit it: the file names your network.

## Build

JDK 17 or newer and the Android SDK with platform 35 (`ANDROID_HOME`, or `sdk.dir` in `local.properties`).

```sh
./gradlew testDebugUnitTest assembleDebug     # app/build/outputs/apk/debug/app-debug.apk
./gradlew assembleRelease                     # unsigned: sign it with your own key before installing
```

The debug APK is signed by the debug key of the machine that built it and is debuggable (whoever has debugging access to
the television can read the cookie of the display). It is for trying out; for a wall use a signed release.
An update must be signed by the same key, otherwise remove the application first.
