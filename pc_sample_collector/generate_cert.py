"""Tao chung chi HTTPS self-signed cho IPv4 PC, localhost, va 127.0.0.1."""
import argparse
import ipaddress
import shutil
import subprocess
from pathlib import Path

from settings import PC_LAN_IP

ROOT = Path(__file__).resolve().parent
CERT_DIR = ROOT / "certs"
FIRMWARE_CERT = ROOT.parent / "sensor_camera_firmware" / "main" / "gateway_cert.pem"


def generate(ip: str) -> None:
    ipaddress.IPv4Address(ip)
    openssl = shutil.which("openssl") or r"C:\Program Files\Git\usr\bin\openssl.exe"
    if not Path(openssl).exists():
        raise SystemExit("Can cai OpenSSL (hoac Git for Windows) de tao certificate.")
    CERT_DIR.mkdir(exist_ok=True)
    cert = CERT_DIR / "gateway.crt"
    key = CERT_DIR / "gateway.key"
    subprocess.run(
        [
            openssl, "req", "-x509", "-newkey", "rsa:2048", "-sha256",
            "-nodes", "-days", "365", "-keyout", str(key), "-out", str(cert),
            "-subj", "/CN=" + ip,
            "-addext", f"subjectAltName=IP:{ip},IP:127.0.0.1,DNS:localhost",
        ],
        check=True,
    )
    shutil.copyfile(cert, FIRMWARE_CERT)
    print(f"HTTPS certificate: {cert}")
    print(f"ESP trust certificate: {FIRMWARE_CERT}")
    print("Build va flash lai firmware sau khi doi IP/chung chi.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", default=PC_LAN_IP, help="IPv4 LAN cua PC")
    generate(parser.parse_args().ip)
