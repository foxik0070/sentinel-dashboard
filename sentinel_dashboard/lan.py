"""What makes the service reachable in the local network without any setting: its own certificate, its address, and the
announcement (mDNS through Avahi) that lets Sentinel and the Android TV application find the dashboard."""
import hashlib
import ipaddress
import logging
import os
import socket
import ssl
import subprocess

log = logging.getLogger("sentinel-dashboard")
SERVICE = "_sentinel-dashboard._tcp"


def address():
    """The address of this machine in its network, "" without one. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
        except OSError:
            return ""
        ip = s.getsockname()[0]
    return "" if ipaddress.ip_address(ip).is_loopback else ip


def certificate(folder):
    """-> (certificate file, key file, SHA-256 of the certificate). Made at the first start, then kept."""
    cert, key = os.path.join(folder, "tls-cert.pem"), os.path.join(folder, "tls-key.pem")
    if not (os.path.isfile(cert) and os.path.isfile(key)):
        os.makedirs(folder, mode=0o700, exist_ok=True)
        host = socket.gethostname().split(".")[0]
        host = host if host.isascii() and host.replace("-", "").isalnum() else "sentinel-dashboard"
        names = [f"DNS:{host}", f"DNS:{host}.local", "DNS:localhost", "IP:127.0.0.1"]
        if address():
            names.append(f"IP:{address()}")
        try:
            subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                            "-days", "3650", "-subj", "/CN=Sentinel Dashboard", "-addext", "subjectAltName=" + ",".join(names),
                            "-addext", "extendedKeyUsage=serverAuth", "-keyout", key, "-out", cert],
                           check=True, capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as e:
            raise RuntimeError(f"cannot make a certificate, is openssl installed? {e}") from None
        os.chmod(key, 0o600)
    with open(cert, encoding="ascii") as f:
        der = ssl.PEM_cert_to_DER_cert(f.read())
    return cert, key, hashlib.sha256(der).hexdigest()


class Announcer:
    """One `avahi-publish` while the dashboard runs, started again when it dies."""

    def __init__(self, port, start=subprocess.Popen):
        self.port, self.start, self.process, self.missing = port, start, None, False

    def set(self, on):
        running = self.process is not None and self.process.poll() is None
        if on and not running:
            name = f"Sentinel Dashboard {socket.gethostname()}"[:63]
            try:
                self.process = self.start(["avahi-publish", "-s", name, SERVICE, str(self.port)],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:                 # tried again at the next round: avahi-utils may be installed later
                if self.missing:
                    return
                self.missing = True
                log.info("not announced in the network (avahi-utils is missing): the address is typed instead")
        elif not on and self.process is not None:
            if running:
                self.process.terminate()
            self.process.wait()
            self.process = None
