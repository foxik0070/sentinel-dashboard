package cz.foxikiot.sentinel.dashboard;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class PinTest {
    @Test
    public void fingerprintAsOpensslWritesIt() {
        assertEquals("BA:78:16:BF:8F:01:CF:EA:41:41:40:DE:5D:AE:22:23:B0:03:61:A3:96:17:7A:9C:B4:10:FF:61:F2:00:15:AD",
                Pin.fingerprint(new byte[]{'a', 'b', 'c'}));
    }

    @Test
    public void onlyTheConfirmedCertificatePasses() {
        String one = Pin.fingerprint(new byte[]{1}), other = Pin.fingerprint(new byte[]{2});
        assertEquals(Pin.Answer.ASK_NEW, Pin.decide(null, one));
        assertEquals(Pin.Answer.PASS, Pin.decide(one, one));
        assertEquals(Pin.Answer.ASK_CHANGED, Pin.decide(one, other));
    }
}
