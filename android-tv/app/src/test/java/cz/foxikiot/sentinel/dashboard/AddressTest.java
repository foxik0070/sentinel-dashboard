package cz.foxikiot.sentinel.dashboard;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.net.InetAddress;
import java.util.Arrays;
import java.util.Collections;

public class AddressTest {
    private static final String ORIGIN = "https://dashboard.example.org";

    @Test
    public void addressBecomesAnOrigin() {
        assertEquals(ORIGIN, Address.origin(" dashboard.example.org "));
        assertEquals(ORIGIN, Address.origin("HTTPS://Dashboard.Example.org:443/"));
        assertEquals("https://192.0.2.5:8443", Address.origin("192.0.2.5:8443"));
        assertEquals("https://[2001:db8::1]:8443", Address.origin("https://[2001:db8::1]:8443/"));
    }

    @Test
    public void otherAddressesAreRefused() {
        for (String bad : new String[]{"", "http://dashboard.example.org", "ftp://example.org", "file:///etc/hosts",
                "https://user@example.org", "https://example.org/dash", "https://example.org/?a=1",
                "https://example.org/#x", "https://example.org:0", "https://example.org:70000", "two words", "https://"}) {
            assertNull(bad, Address.origin(bad));
        }
    }

    @Test
    public void onlyTheOneOriginIsAllowed() {
        assertTrue(Address.allowed(ORIGIN, ORIGIN + "/"));
        assertTrue(Address.allowed(ORIGIN, "https://DASHBOARD.example.org:443/v1/state?x=a|b"));
        assertTrue(Address.allowed(ORIGIN, "blob:" + ORIGIN + "/1234"));
        assertTrue(Address.allowed(ORIGIN, "data:image/png;base64,AAAA"));
        for (String other : new String[]{"http://dashboard.example.org/", "https://dashboard.example.org:8443/",
                "https://dashboard.example.org.example.net/", "https://example.org/",
                "https://dashboard.example.org@example.net/", "file:///sdcard/a", "intent://x", "blob:https://example.net/1"}) {
            assertFalse(other, Address.allowed(ORIGIN, other));
        }
    }

    @Test
    public void versionOfTheWebView() {
        assertEquals(120, Address.chromeMajor("Mozilla/5.0 (Linux; Android 12; wv) Chrome/120.0.6099.230 Mobile"));
        assertEquals(0, Address.chromeMajor("something else"));
    }

    @Test
    public void announcedAddressIsIpv4ElseOneWithoutZone() throws Exception {
        InetAddress v4 = InetAddress.getByName("192.0.2.5"), local = InetAddress.getByName("fe80::1"),
                v6 = InetAddress.getByName("2001:db8::1");
        assertEquals(v4, Address.best(Arrays.asList(local, v6, v4)));
        assertEquals(v6, Address.best(Arrays.asList(local, v6)));
        assertNull(Address.best(Collections.singletonList(local)));
        assertNull(Address.best(Collections.emptyList()));
    }
}
