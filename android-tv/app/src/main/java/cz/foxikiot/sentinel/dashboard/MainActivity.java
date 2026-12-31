package cz.foxikiot.sentinel.dashboard;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.net.http.SslCertificate;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.io.ByteArrayInputStream;
import java.security.cert.CertificateEncodingException;
import java.security.cert.X509Certificate;
import java.util.Collections;

/** One full screen WebView with the page of the dashboard. Everything that is shown is decided by the page. */
public class MainActivity extends Activity {
    private static final int WEBVIEW_NEEDED = 103; // AbortSignal.timeout in the page
    private static final long RETRY_MS = 15_000, FLUSH_MS = 60_000, HOLD_MS = 1_000;
    private static final long UPDATE_MS = 24 * 60 * 60_000L;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable retry = this::load;
    private final Runnable hold = () -> {
        held = true;
        showSetup();
    };
    // A power cut must not lose the renewed cookie of the display.
    private final Runnable flush = new Runnable() {
        @Override
        public void run() {
            CookieManager.getInstance().flush();
            handler.postDelayed(this, FLUSH_MS);
        }
    };

    // At the start, then once a day for as long as the application runs.
    private final Runnable update = new Runnable() {
        @Override
        public void run() {
            checkUpdate();
            handler.postDelayed(this, UPDATE_MS);
        }
    };

    private Finder finder;
    private LinearLayout found;
    private View trust;
    private String asked; // the fingerprint that waits for the person, null none
    private AlertDialog offer;
    private WebView web;
    private TextView message;
    private View setup;
    private EditText address;
    private String origin;
    private boolean failed, held;
    private int pressed; // the key that went down here, 0 none

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.main);
        message = findViewById(R.id.message);
        setup = findViewById(R.id.setup);
        address = findViewById(R.id.address);
        found = findViewById(R.id.found);
        trust = findViewById(R.id.trust);
        finder = new Finder(this, this::addFound);
        findViewById(R.id.save).setOnClickListener(v -> save());
        findViewById(R.id.confirm).setOnClickListener(v -> confirm());
        findViewById(R.id.refuse).setOnClickListener(v -> refuse());
        handler.post(update);
        address.setOnEditorActionListener((v, action, event) -> {
            if (action != EditorInfo.IME_ACTION_DONE) return false;
            save();
            return true;
        });

        int version = Address.chromeMajor(WebSettings.getDefaultUserAgent(this));
        if (version != 0 && version < WEBVIEW_NEEDED) {
            show(getString(R.string.old_webview, version, WEBVIEW_NEEDED));
            return;
        }
        createWebView();
        String stored = getPreferences(MODE_PRIVATE).getString("origin", null);
        origin = stored == null ? null : Address.origin(stored);
        if (origin == null) showSetup();
        else load();
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void createWebView() {
        web = new WebView(this);
        web.setBackgroundColor(0);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setUseWideViewPort(true);
        s.setTextZoom(100); // the page sizes itself; the font size of the TV would break its layout
        s.setMediaPlaybackRequiresUserGesture(false); // the tone of a critical finding, if the display has it on
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new Client());
        web.clearSslPreferences(); // every confirmed certificate is compared again
        ((FrameLayout) findViewById(R.id.page)).addView(web);
    }

    private void load() {
        handler.removeCallbacks(retry);
        if (web == null || origin == null || asked != null) return;
        web.loadUrl(origin + "/");
    }

    private void show(String text) {
        message.setText(text);
        message.setVisibility(View.VISIBLE);
    }

    private void fail(String text) {
        if (asked != null) return; // the question about the certificate is on the screen
        failed = true;
        show(text);
        handler.removeCallbacks(retry);
        handler.postDelayed(retry, RETRY_MS);
    }

    private void showSetup() {
        if (web == null || asked != null) return;
        address.setText(origin == null ? "" : origin);
        ((TextView) findViewById(R.id.error)).setText("");
        setup.setVisibility(View.VISIBLE);
        address.requestFocus();
        found.removeAllViews();
        finder.start();
    }

    /** A dashboard the network announced: one press of OK, nothing to type. */
    private void addFound(String name, String entry) {
        if (setup.getVisibility() != View.VISIBLE || found.findViewWithTag(entry) != null || found.getChildCount() >= 6) {
            return;
        }
        Button button = (Button) getLayoutInflater().inflate(R.layout.found, found, false);
        button.setTag(entry);
        button.setText(name + "  " + entry);
        button.setOnClickListener(v -> {
            address.setText(entry);
            save();
        });
        found.addView(button);
        if (found.getChildCount() == 1) button.requestFocus();
    }

    private void hideSetup() {
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(address.getWindowToken(), 0);
        finder.stop();
        setup.setVisibility(View.GONE);
        web.requestFocus();
    }

    private void save() {
        String entered = Address.origin(address.getText().toString());
        if (entered == null) {
            ((TextView) findViewById(R.id.error)).setText(R.string.bad_address);
            return;
        }
        origin = entered;
        getPreferences(MODE_PRIVATE).edit().putString("origin", origin).apply();
        hideSetup();
        message.setVisibility(View.GONE);
        web.stopLoading();
        web.clearSslPreferences();
        load();
    }

    /** The certificate is not one a public authority vouches for: only the one the person confirmed passes. */
    private void certificate(SslErrorHandler decision, SslError error) {
        byte[] der = der(error.getCertificate());
        if (!Address.allowed(origin, error.getUrl()) || der == null) {
            decision.cancel();
            if (Address.allowed(origin, error.getUrl())) fail(getString(R.string.bad_certificate, origin));
            return;
        }
        String presented = Pin.fingerprint(der);
        Pin.Answer answer = Pin.decide(getPreferences(MODE_PRIVATE).getString("pin:" + origin, null), presented);
        if (answer == Pin.Answer.PASS) {
            decision.proceed();
            return;
        }
        decision.cancel();
        if (asked != null) return;
        asked = presented;
        handler.removeCallbacks(retry);
        if (setup.getVisibility() == View.VISIBLE) hideSetup();
        ((TextView) findViewById(R.id.question)).setText(getString(
                answer == Pin.Answer.ASK_NEW ? R.string.certificate_new : R.string.certificate_changed, origin));
        ((TextView) findViewById(R.id.fingerprint)).setText(presented.replaceAll("((?:..:){8})", "$1\n"));
        trust.setVisibility(View.VISIBLE);
        findViewById(R.id.refuse).requestFocus(); // a hasty OK must not trust anything
    }

    private static byte[] der(SslCertificate certificate) {
        if (Build.VERSION.SDK_INT >= 29) {
            X509Certificate x509 = certificate.getX509Certificate();
            try {
                return x509 == null ? null : x509.getEncoded();
            } catch (CertificateEncodingException e) {
                return null;
            }
        }
        return SslCertificate.saveState(certificate).getByteArray("x509-certificate");
    }

    private void confirm() {
        getPreferences(MODE_PRIVATE).edit().putString("pin:" + origin, asked).apply();
        closeQuestion();
        web.clearSslPreferences();
        load();
    }

    private void refuse() {
        closeQuestion();
        showSetup();
    }

    private void closeQuestion() {
        asked = null;
        trust.setVisibility(View.GONE);
        web.requestFocus();
    }

    private void checkUpdate() {
        Context context = getApplicationContext();
        new Thread(() -> {
            Release release = Updater.check(context);
            if (release != null) handler.post(() -> offerUpdate(release));
        }).start();
    }

    private void offerUpdate(Release release) {
        if (isFinishing() || isDestroyed() || (offer != null && offer.isShowing())) return;
        offer = new AlertDialog.Builder(this)
                .setMessage(getString(R.string.update_offer, release.version))
                .setPositiveButton(R.string.update_install, (d, w) -> installUpdate(release))
                .setNegativeButton(R.string.update_later, null)
                .show();
        offer.getWindow().setBackgroundDrawableResource(R.drawable.panel);
        remoteButton(offer.getButton(AlertDialog.BUTTON_POSITIVE));
        remoteButton(offer.getButton(AlertDialog.BUTTON_NEGATIVE));
        offer.getButton(AlertDialog.BUTTON_NEGATIVE).requestFocus(); // as above: nothing by a hasty OK
    }

    /** The buttons of a system dialog show the focus as the others do. */
    private void remoteButton(Button button) {
        button.setAllCaps(false);
        button.setBackgroundResource(R.drawable.button);
        button.setTextColor(getColorStateList(R.color.button_text));
        button.setTextSize(20);
        button.setPadding(48, 16, 48, 16);
    }

    private void installUpdate(Release release) {
        Context context = getApplicationContext();
        Toast.makeText(context, R.string.update_downloading, Toast.LENGTH_LONG).show();
        new Thread(() -> {
            try {
                Updater.install(context, release);
            } catch (Exception e) {
                Log.w("SentinelDashboard", "update: " + e);
                handler.post(() -> Toast.makeText(context, R.string.update_failed, Toast.LENGTH_LONG).show());
            }
        }).start();
    }

    /** Back and Menu: held for a second they open the address; a short Back closes it, or leaves the application. */
    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        int key = event.getKeyCode();
        if (key != KeyEvent.KEYCODE_BACK && key != KeyEvent.KEYCODE_MENU) return super.dispatchKeyEvent(event);
        if (event.getAction() == KeyEvent.ACTION_DOWN) {
            if (event.getRepeatCount() == 0) {
                pressed = key;
                held = false;
                handler.postDelayed(hold, HOLD_MS);
            }
        } else if (event.getAction() == KeyEvent.ACTION_UP) {
            handler.removeCallbacks(hold);
            boolean shortBack = pressed == key && !held && !event.isCanceled() && key == KeyEvent.KEYCODE_BACK;
            pressed = 0;
            if (shortBack) {
                if (asked != null) refuse();
                else if (setup.getVisibility() == View.VISIBLE && origin != null) hideSetup();
                else finish();
            }
        }
        return true;
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
        if (setup.getVisibility() == View.VISIBLE) finder.start();
        handler.postDelayed(flush, FLUSH_MS);
    }

    @Override
    protected void onPause() {
        handler.removeCallbacks(flush);
        handler.removeCallbacks(hold);
        finder.stop();
        CookieManager.getInstance().flush();
        if (web != null) web.onPause();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        if (web != null) {
            ((FrameLayout) findViewById(R.id.page)).removeView(web);
            web.destroy();
        }
        super.onDestroy();
    }

    private class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            return !Address.allowed(origin, request.getUrl().toString());
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            if (Address.allowed(origin, request.getUrl().toString())) return null;
            return new WebResourceResponse("text/plain", "utf-8", 403, "Blocked", Collections.emptyMap(),
                    new ByteArrayInputStream(new byte[0]));
        }

        @Override
        public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
            failed = false;
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (failed) return;
            message.setVisibility(View.GONE);
            CookieManager.getInstance().flush();
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            // A part of a loaded page that fails is the business of the page itself.
            if (request.isForMainFrame()) fail(getString(R.string.unreachable, origin, error.getDescription()));
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
            if (request.isForMainFrame()) fail(getString(R.string.unreachable, origin, "HTTP " + response.getStatusCode()));
        }

        @Override
        public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
            certificate(handler, error);
        }

        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            recreate(); // weeks of running: the system may take the renderer away
            return true;
        }
    }
}
