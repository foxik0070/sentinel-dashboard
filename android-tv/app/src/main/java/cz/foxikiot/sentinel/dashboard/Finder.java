package cz.foxikiot.sentinel.dashboard;

import android.content.Context;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.util.ArrayDeque;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.function.BiConsumer;

/** Dashboards that announce themselves in the local network (mDNS). All its state is kept on the main thread. */
final class Finder {
    private static final String TYPE = "_sentinel-dashboard._tcp";
    private static final int TRIES = 3;

    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayDeque<NsdServiceInfo> queue = new ArrayDeque<>(); // older Android resolves one at a time
    private final HashMap<String, Integer> tried = new HashMap<>(); // failed resolves by service name
    private final NsdManager nsd;
    private final WifiManager.MulticastLock multicast; // without it some Wi-Fi chips drop the announcements
    private final BiConsumer<String, String> found; // name, origin
    private NsdManager.DiscoveryListener listener;
    private boolean resolving;

    Finder(Context context, BiConsumer<String, String> found) {
        this.nsd = context.getSystemService(NsdManager.class);
        this.found = found;
        WifiManager wifi = context.getApplicationContext().getSystemService(WifiManager.class);
        multicast = wifi == null ? null : wifi.createMulticastLock("sentinel-dashboard");
        if (multicast != null) multicast.setReferenceCounted(false);
    }

    void start() {
        if (listener != null || nsd == null) return;
        listener = new NsdManager.DiscoveryListener() {
            @Override
            public void onServiceFound(NsdServiceInfo service) {
                main.post(() -> {
                    queue.add(service);
                    next();
                });
            }

            @Override
            public void onServiceLost(NsdServiceInfo service) {
            }

            @Override
            public void onDiscoveryStarted(String type) {
            }

            @Override
            public void onDiscoveryStopped(String type) {
            }

            @Override
            public void onStartDiscoveryFailed(String type, int code) {
                Log.w("SentinelDashboard", "discovery failed: " + code);
                main.post(Finder.this::stop); // so that the next start() tries again
            }

            @Override
            public void onStopDiscoveryFailed(String type, int code) {
            }
        };
        if (multicast != null) multicast.acquire();
        nsd.discoverServices(TYPE, NsdManager.PROTOCOL_DNS_SD, listener);
    }

    void stop() {
        if (listener == null) return;
        try {
            nsd.stopServiceDiscovery(listener);
        } catch (IllegalArgumentException e) {
            // the discovery never started
        }
        listener = null;
        queue.clear();
        tried.clear();
        if (multicast != null) multicast.release();
    }

    @SuppressWarnings("deprecation")
    private void next() {
        if (resolving || listener == null) return;
        NsdServiceInfo service = queue.poll();
        if (service == null) return;
        resolving = true;
        nsd.resolveService(service, new NsdManager.ResolveListener() {
            @Override
            public void onServiceResolved(NsdServiceInfo info) {
                main.post(() -> {
                    InetAddress host = Address.best(addresses(info));
                    if (listener != null && host != null) {
                        String name = host.getHostAddress();
                        String origin = Address.origin((host instanceof Inet4Address ? name : "[" + name + "]")
                                + ":" + info.getPort());
                        if (origin != null) found.accept(info.getServiceName(), origin);
                    }
                    finishResolve();
                });
            }

            @Override
            public void onResolveFailed(NsdServiceInfo info, int code) {
                main.post(() -> {
                    Log.w("SentinelDashboard", "resolve failed: " + code);
                    int failed = tried.merge(service.getServiceName(), 1, Integer::sum);
                    if (listener != null && failed < TRIES) queue.add(service);
                    finishResolve();
                });
            }
        });
    }

    @SuppressWarnings("deprecation")
    private static List<InetAddress> addresses(NsdServiceInfo info) {
        // Android 14 knows all of them; getHost() is one, and that may be the link-local IPv6 address
        if (Build.VERSION.SDK_INT >= 34) return info.getHostAddresses();
        InetAddress host = info.getHost();
        return host == null ? Collections.emptyList() : Collections.singletonList(host);
    }

    private void finishResolve() {
        resolving = false;
        next();
    }
}
