package cz.foxikiot.sentinel.dashboard;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;

import org.junit.Test;

public class ReleaseTest {
    private static final String SUM = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

    private static String latest(String version, String file, String sum) {
        return "{\"version\": \"" + version + "\", \"file\": \"" + file + "\", \"sha256\": \"" + sum + "\"}\n";
    }

    @Test
    public void latestJson() {
        Release r = Release.parse(latest("2026.12.003", "sentinel-dashboard-tv-2026.12.003.apk", SUM));
        assertEquals("2026.12.003", r.version);
        assertEquals("sentinel-dashboard-tv-2026.12.003.apk", r.file);
        assertEquals(SUM, r.sha256);
        for (String bad : new String[]{"", "<html>", "{}",
                latest("2026.12.3", "sentinel-dashboard-tv-2026.12.3.apk", SUM),
                latest("2026.12.003", "https://example.org/a.apk", SUM),
                latest("2026.12.003", "../sentinel-dashboard-tv-2026.12.003.apk", SUM),
                latest("2026.12.003", "sentinel-dashboard-tv-2026.12.004.apk", SUM),
                latest("2026.12.003", "sentinel-dashboard-tv-2026.12.003.apk", "abc")}) {
            assertNull(bad, Release.parse(bad));
        }
    }

    @Test
    public void neverTheSameOrAnOlderVersion() {
        assertTrue(Release.newer("2026.12.003", "2026.12.002"));
        assertTrue(Release.newer("2027.01.001", "2026.12.999"));
        assertFalse(Release.newer("2026.12.002", "2026.12.002"));
        assertFalse(Release.newer("2026.12.001", "2026.12.002"));
        assertFalse(Release.newer("9999", "2026.12.002"));
        assertFalse(Release.newer("2026.12.003", "0.1"));
    }

    @Test
    public void onlyTheSameSigner() {
        assertTrue(Release.sameSigner(Collections.singleton("a"), Collections.singleton("a")));
        assertFalse(Release.sameSigner(Collections.singleton("a"), Collections.singleton("b")));
        assertFalse(Release.sameSigner(Collections.singleton("a"), new HashSet<>(Arrays.asList("a", "b"))));
        assertFalse(Release.sameSigner(Collections.<String>emptySet(), Collections.<String>emptySet()));
    }
}
