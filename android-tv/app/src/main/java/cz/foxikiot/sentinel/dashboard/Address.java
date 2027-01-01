package cz.foxikiot.sentinel.dashboard;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.MalformedURLException;
import java.net.URI;
import java.net.URISyntaxException;
import java.net.URL;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The one origin the application may load. Plain Java, so that it is tested without a device. */
final class Address {
    private static final Pattern CHROME = Pattern.compile("Chrome/(\\d{1,4})\\.");

    private Address() {
    }

    /** "host[:port]" or an https URL without a path, as "https://host[:port]"; null when it is not acceptable. */
    static String origin(String input) {
        String text = input.trim();
        if (!text.contains("://")) text = "https://" + text;
        try {
            URI uri = new URI(text).parseServerAuthority();
            String path = uri.getRawPath();
            int port = uri.getPort();
            if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null || uri.getRawUserInfo() != null
                    || uri.getRawQuery() != null || uri.getRawFragment() != null
                    || !(path.isEmpty() || path.equals("/")) || port == 0 || port > 65535) {
                return null;
            }
            return "https://" + uri.getHost().toLowerCase(Locale.ROOT) + (port == -1 || port == 443 ? "" : ":" + port);
        } catch (URISyntaxException e) {
            return null;
        }
    }

    /** Whether the page may load this URL: the same origin, or content that the page made itself. */
    static boolean allowed(String origin, String url) {
        if (url.startsWith("data:") || url.startsWith("about:")) return true;
        if (url.startsWith("blob:")) url = url.substring(5);
        try {
            URL u = new URL(url);
            if (!u.getProtocol().equals("https") || u.getUserInfo() != null) return false;
            int port = u.getPort();
            String other = "https://" + u.getHost().toLowerCase(Locale.ROOT) + (port == -1 || port == 443 ? "" : ":" + port);
            return other.equals(origin);
        } catch (MalformedURLException e) {
            return false;
        }
    }

    /**
     * Which of the announced addresses to offer: IPv4, which the dashboard listens on, else an IPv6 address that needs
     * no zone and so can stand in a URL; null when there is neither.
     */
    static InetAddress best(List<InetAddress> addresses) {
        InetAddress other = null;
        for (InetAddress a : addresses) {
            if (a instanceof Inet4Address) return a;
            if (other == null && !a.isLinkLocalAddress()) other = a;
        }
        return other;
    }

    /** The major version of Chromium in a user agent, 0 when it cannot be told. */
    static int chromeMajor(String userAgent) {
        Matcher m = CHROME.matcher(userAgent);
        return m.find() ? Integer.parseInt(m.group(1)) : 0;
    }
}
