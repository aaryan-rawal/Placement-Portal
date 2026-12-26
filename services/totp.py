"""RFC 6238 time-based codes, encrypted secrets and one-time recovery codes."""

import base64, hashlib, hmac, secrets, struct, time
from urllib.parse import quote
import segno
from cryptography.fernet import Fernet
from flask import current_app


def newSecret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code(secret, step, digits=6):
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = mac[-1] & 15
    value = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**digits).zfill(digits)


def match(secret, given, lastStep=None, at=None):
    """Return the time step the code belongs to, or None. Used steps are refused."""
    given = given.replace(" ", "")
    if len(given) != 6 or not given.isascii() or not given.isdecimal():
        return None
    current = int((time.time() if at is None else at) // 30)
    for step in (current - 1, current, current + 1):
        if (lastStep is None or step > lastStep) and hmac.compare_digest(code(secret, step), given):
            return step
    return None


def box():
    digest = hashlib.sha256(b"totp:" + current_app.config["SECRET_KEY"].encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def seal(secret):
    return box().encrypt(secret.encode()).decode()


def unseal(value):
    return box().decrypt(value.encode()).decode()


def qr(secret, email):
    label = quote("Placement Portal:" + email)
    uri = f"otpauth://totp/{label}?secret={secret}&issuer=Placement%20Portal"
    return segno.make(uri, error="m").svg_data_uri(scale=4)


def hashCode(value):
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()


def recoveryCodes():
    plain = [secrets.token_hex(5) for _ in range(8)]
    return plain, [hashCode(value) for value in plain]
