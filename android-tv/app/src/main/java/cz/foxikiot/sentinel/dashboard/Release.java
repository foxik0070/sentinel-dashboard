package cz.foxikiot.sentinel.dashboard;

import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** What the repository offers, and the rules of an update. Plain Java, so that it is tested without a device. */
final class Release {
    private static final Pattern VERSION = Pattern.compile("(\\d{4})\\.(\\d{2})\\.(\\d{3})");

    final String version, file, sha256;

    private Release(String version, String file, String sha256) {
        this.version = version;
        this.file = file;
        this.sha256 = sha256;
    }

    /** latest.json; null when it is not a release. The address of the package is never taken from it. */
    static Release parse(String json) {
        String version = field(json, "version"), file = field(json, "file"), sum = field(json, "sha256");
        if (version == null || !VERSION.matcher(version).matches()
                || !("sentinel-dashboard-tv-" + version + ".apk").equals(file)
                || sum == null || !sum.matches("[0-9a-f]{64}")) {
            return null;
        }
        return new Release(version, file, sum);
    }

    private static String field(String json, String name) {
        Matcher m = Pattern.compile("\"" + name + "\"\\s*:\\s*\"([^\"\\\\]*)\"").matcher(json);
        return m.find() ? m.group(1) : null;
    }

    /** Never the same or an older one; false for anything that is not a version. */
    static boolean newer(String offered, String installed) {
        if (offered == null || installed == null || !VERSION.matcher(offered).matches()
                || !VERSION.matcher(installed).matches()) {
            return false;
        }
        return offered.compareTo(installed) > 0; // fixed width
    }

    /** The package must be signed by exactly the certificates of the installed application. */
    static boolean sameSigner(Set<String> installed, Set<String> offered) {
        return !installed.isEmpty() && installed.equals(offered);
    }
}
