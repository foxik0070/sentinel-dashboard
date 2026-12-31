package cz.foxikiot.sentinel.dashboard;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.os.Build;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashSet;
import java.util.Set;

/**
 * Updates from the repository of the author, as the phone application does them. Nothing about the television or its
 * dashboard is sent. Blocking: call from a background thread.
 */
final class Updater {
    private static final String BASE = "https://repo.foxik-iot.cz/sentinel/apk-tv/";
    private static final int MAX_LATEST = 4096, MAX_APK = 50 * 1024 * 1024, TIMEOUT_MS = 30_000;

    private Updater() {
    }

    /** The release newer than the installed application, null when there is none or the repository cannot be read. */
    static Release check(Context context) {
        try {
            ByteArrayOutputStream text = new ByteArrayOutputStream();
            copy("latest.json", text, MAX_LATEST, null);
            Release release = Release.parse(new String(text.toByteArray(), StandardCharsets.UTF_8));
            String installed = context.getPackageManager().getPackageInfo(context.getPackageName(), 0).versionName;
            return release != null && Release.newer(release.version, installed) ? release : null;
        } catch (IOException | PackageManager.NameNotFoundException e) {
            return null;
        }
    }

    /** Downloads, verifies and hands over to the system installer, which asks the person. */
    static void install(Context context, Release release) throws Exception {
        File apk = new File(context.getCacheDir(), "update.apk");
        try {
            MessageDigest sum = MessageDigest.getInstance("SHA-256");
            try (OutputStream out = new FileOutputStream(apk)) {
                copy(release.file, out, MAX_APK, sum);
            }
            StringBuilder hex = new StringBuilder();
            for (byte b : sum.digest()) hex.append(String.format("%02x", b & 0xff));
            if (!hex.toString().equals(release.sha256)) throw new IOException("checksum");
            verify(context, apk, release);
            commit(context, apk);
        } finally {
            apk.delete();
        }
    }

    @SuppressWarnings("deprecation") // GET_SIGNATURES: the newer flag reads nothing from a file on Android 9
    private static void verify(Context context, File apk, Release release) throws Exception {
        PackageManager pm = context.getPackageManager();
        PackageInfo mine = pm.getPackageInfo(context.getPackageName(), PackageManager.GET_SIGNATURES);
        PackageInfo theirs = pm.getPackageArchiveInfo(apk.getPath(), PackageManager.GET_SIGNATURES);
        if (theirs == null || !context.getPackageName().equals(theirs.packageName)) throw new IOException("package");
        if (!release.version.equals(theirs.versionName) || theirs.versionCode <= mine.versionCode) {
            throw new IOException("version");
        }
        if (!Release.sameSigner(signers(mine.signatures), signers(theirs.signatures))) throw new IOException("signature");
    }

    private static Set<String> signers(Signature[] signatures) {
        Set<String> out = new HashSet<>();
        if (signatures != null) {
            for (Signature s : signatures) out.add(s.toCharsString());
        }
        return out;
    }

    private static void commit(Context context, File apk) throws IOException {
        PackageInstaller installer = context.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams params =
                new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(context.getPackageName());
        int id = installer.createSession(params);
        try (PackageInstaller.Session session = installer.openSession(id)) {
            try (OutputStream out = session.openWrite("app", 0, apk.length()); InputStream in = new FileInputStream(apk)) {
                byte[] buffer = new byte[65536];
                for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
                session.fsync(out);
            }
            // Mutable: the installer adds its answer to the intent, which is explicit and stays inside the application.
            int flags = PendingIntent.FLAG_UPDATE_CURRENT
                    | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
            session.commit(PendingIntent.getBroadcast(context, id, new Intent(context, UpdateReceiver.class), flags)
                    .getIntentSender());
        }
    }

    private static void copy(String name, OutputStream out, int limit, MessageDigest sum) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(BASE + name).openConnection();
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(TIMEOUT_MS);
        connection.setReadTimeout(TIMEOUT_MS);
        connection.setUseCaches(false);
        try {
            if (connection.getResponseCode() != 200) throw new IOException("HTTP " + connection.getResponseCode());
            try (InputStream in = connection.getInputStream()) {
                byte[] buffer = new byte[65536];
                int total = 0;
                for (int n; (n = in.read(buffer)) > 0; ) {
                    total += n;
                    if (total > limit) throw new IOException("too long");
                    out.write(buffer, 0, n);
                    if (sum != null) sum.update(buffer, 0, n);
                }
            }
        } finally {
            connection.disconnect();
        }
    }
}
