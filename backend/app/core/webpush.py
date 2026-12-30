"""Web Push messages: encryption (RFC 8291) and server identity (RFC 8292)."""
import base64
import os
import time
from functools import lru_cache
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from jose import jwt

from app.core.config import settings

_P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hkdf(secret: bytes, salt: bytes | None, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def device_key(p256dh: str) -> ec.EllipticCurvePublicKey:
    """The device's public key. ValueError if it is not one."""
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(p256dh))


@lru_cache
def _server_key(secret: str) -> ec.EllipticCurvePrivateKey:
    # Derived from SECRET_KEY, so there is nothing extra to set up and the API and
    # the background worker agree. Changing SECRET_KEY means devices must re-subscribe,
    # which the app does by itself when next opened.
    if not secret:
        raise RuntimeError("SECRET_KEY is not set")
    seed = int.from_bytes(_hkdf(secret.encode(), None, b"finance-tracker web push identity", 48), "big")
    return ec.derive_private_key(seed % (_P256_ORDER - 1) + 1, ec.SECP256R1())


def server_public_key() -> str:
    return b64(_point(_server_key(settings.SECRET_KEY).public_key()))


def encrypt(message: bytes, p256dh: str, auth: str, *, key: ec.EllipticCurvePrivateKey | None = None,
            salt: bytes | None = None) -> bytes:
    """The message readable only by the device. `key` and `salt` are fixed only in tests."""
    device = device_key(p256dh)
    key = key or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    ours = _point(key.public_key())
    secret = _hkdf(key.exchange(ec.ECDH(), device), unb64(auth), b"WebPush: info\0" + _point(device) + ours, 32)
    content_key = _hkdf(secret, salt, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _hkdf(secret, salt, b"Content-Encoding: nonce\0", 12)
    header = salt + (4096).to_bytes(4, "big") + bytes([len(ours)]) + ours
    return header + AESGCM(content_key).encrypt(nonce, message + b"\x02", None)


def headers(endpoint: str) -> dict[str, str]:
    url = urlsplit(endpoint)
    contact = next((o for o in settings.cors_origins_list if o.startswith("https://")), "mailto:admin@example.com")
    pem = _server_key(settings.SECRET_KEY).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    token = jwt.encode(
        {"aud": f"{url.scheme}://{url.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": contact},
        pem, algorithm="ES256")
    return {
        "Authorization": f"vapid t={token}, k={server_public_key()}",
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": "86400",
        "Urgency": "normal",
    }
