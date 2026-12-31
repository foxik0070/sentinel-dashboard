package cz.foxikiot.sentinel.dashboard;

import android.content.Context;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.os.Handler;
import android.os.Looper;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.util.ArrayDeque;
import java.util.function.BiConsumer;

/** Dashboards that announce themselves in the local network (mDNS). All its state is kept on the main thread. */
final class Finder {
    private static final String TYPE = "_sentinel-dashboard._tcp";

    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayDeque<NsdServiceInfo> queue = new ArrayDeque<>(); // older Android resolves one at a time
    private final NsdManager nsd;
    private final BiConsumer<String, String> found; // name, origin
    private NsdManager.DiscoveryListener listener;
    private boolean resolving;

    Finder(Context context, BiConsumer<String, String> found) {
        this.nsd = context.getSystemService(NsdManager.class);
        this.found = found;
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
            }

            @Override
            public void onStopDiscoveryFailed(String type, int code) {
            }
        };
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
                    InetAddress host = info.getHost();
                    // IPv4 or an IPv6 address that needs no zone: the address must be usable in a URL
                    if (listener != null && host != null && (host instanceof Inet4Address || !host.isLinkLocalAddress())) {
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
                main.post(Finder.this::finishResolve);
            }
        });
    }

    private void finishResolve() {
        resolving = false;
        next();
    }
}
