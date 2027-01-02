package cz.foxikiot.sentinel.dashboard;

import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/** The certificate a person confirmed for one origin: only exactly that one passes. */
final class Pin {
    enum Answer { PASS, ASK_NEW, ASK_CHANGED }

    private Pin() {
    }

    /** SHA-256 of the certificate (DER), written as `openssl x509 -fingerprint -sha256` writes it. */
    static String fingerprint(byte[] der) {
        try {
            StringBuilder out = new StringBuilder();
            for (byte b : MessageDigest.getInstance("SHA-256").digest(der)) {
                if (out.length() > 0) out.append(':');
                out.append(String.format("%02X", b & 0xff));
            }
            return out.toString();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    /** `stored`: the confirmed fingerprint of this origin, null when none was confirmed. */
    static Answer decide(String stored, String presented) {
        if (stored == null) return Answer.ASK_NEW;
        return stored.equals(presented) ? Answer.PASS : Answer.ASK_CHANGED;
    }
}
