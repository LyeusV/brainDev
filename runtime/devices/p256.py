"""ECDSA on P-256 with SHA-256, as WebCrypto and Web Push (VAPID, RFC 8292) use it; the standard library has none. Points are
kept in Jacobian form, signing takes its nonce from the key and the message (RFC 6979: no random source to get wrong).
Not made to hide its timing: keys are used here a few times a day, on the user's own machine."""

import base64
import hashlib
import hmac
import secrets

P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5, 1)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64(text: str) -> bytes:
    if not isinstance(text, str) or not text.isascii() or not all(c.isalnum() or c in "-_" for c in text):
        raise ValueError("not base64url")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def double(p):
    x, y, z = p
    if not y or not z:
        return (0, 1, 0)
    s = 4 * x * y * y % P
    m = 3 * (x - z * z) * (x + z * z) % P  # a = -3
    x3 = (m * m - 2 * s) % P
    return x3, (m * (s - x3) - 8 * y * y * y * y) % P, 2 * y * z % P


def add(p, q):
    if not p[2]:
        return q
    if not q[2]:
        return p
    z1, z2 = p[2] * p[2] % P, q[2] * q[2] % P
    u1, u2 = p[0] * z2 % P, q[0] * z1 % P
    s1, s2 = p[1] * z2 * q[2] % P, q[1] * z1 * p[2] % P
    if u1 == u2:
        return double(p) if s1 == s2 else (0, 1, 0)
    h, r = (u2 - u1) % P, (s2 - s1) % P
    h2 = h * h % P
    h3, v = h * h2 % P, u1 * h2 % P
    x = (r * r - h3 - 2 * v) % P
    return x, (r * (v - x) - s1 * h3) % P, h * p[2] * q[2] % P


def times(k: int, p):
    out = (0, 1, 0)
    for bit in bin(k)[2:]:
        out = double(out)
        if bit == "1":
            out = add(out, p)
    return out


def plain(p) -> tuple[int, int] | None:
    if not p[2]:
        return None
    i = pow(p[2], -1, P)
    return p[0] * i * i % P, p[1] * i * i * i % P


def newKey() -> str:
    return b64((secrets.randbelow(N - 1) + 1).to_bytes(32, "big"))


def publicOf(private: str) -> str:
    """The public key as the 65 bytes 04 x y (base64url), the form of WebCrypto's "raw" and of VAPID."""
    x, y = plain(times(int.from_bytes(unb64(private), "big"), G))
    return b64(b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big"))


def point(public: str):
    """The point of a public key, or ValueError (wrong form, not on the curve)."""
    raw = unb64(public)
    if len(raw) != 65 or raw[0] != 4:
        raise ValueError("not a P-256 key")
    x, y = int.from_bytes(raw[1:33], "big"), int.from_bytes(raw[33:], "big")
    if x >= P or y >= P or (y * y - x * x * x + 3 * x - B) % P:
        raise ValueError("not on the curve")
    return x, y, 1


def nonce(d: int, h: bytes):
    """RFC 6979 3.2 with HMAC-SHA256: the candidates for k."""
    key, v = b"\0" * 32, b"\1" * 32
    seed = d.to_bytes(32, "big") + (int.from_bytes(h, "big") % N).to_bytes(32, "big")
    for step in (b"\0", b"\1"):
        key = hmac.digest(key, v + step + seed, "sha256")
        v = hmac.digest(key, v, "sha256")
    while True:
        v = hmac.digest(key, v, "sha256")
        k = int.from_bytes(v, "big")
        if 1 <= k < N:
            yield k
        key = hmac.digest(key, v + b"\0", "sha256")
        v = hmac.digest(key, v, "sha256")


def sign(private: str, message: bytes) -> bytes:
    """r and s, 32 bytes each (the form of JWT's ES256 and of WebCrypto)."""
    d, h = int.from_bytes(unb64(private), "big"), hashlib.sha256(message).digest()
    for k in nonce(d, h):
        r = plain(times(k, G))[0] % N
        s = pow(k, -1, N) * (int.from_bytes(h, "big") + r * d) % N
        if r and s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def verify(public: str, message: bytes, signature) -> bool:
    try:
        q, sig = point(public), signature if isinstance(signature, bytes) else unb64(signature)
    except ValueError:
        return False
    r, s = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
    if len(sig) != 64 or not (0 < r < N and 0 < s < N):
        return False
    w = pow(s, -1, N)
    found = plain(add(times(int.from_bytes(hashlib.sha256(message).digest(), "big") * w % N, G), times(r * w % N, q)))
    return found is not None and found[0] % N == r
