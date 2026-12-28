"""Server mode (brain.example.com behind Cloudflare Tunnel + Access): who is the user.

Cloudflare Access signs every request it lets through (header Cf-Access-Jwt-Assertion, also the CF_Authorization
cookie). The app checks that signature itself (RS256, the team's public keys), the audience (the Access app's AUD tag),
the issuer, the expiry, and that the email is in the allowed list. So even a wrong tunnel or a request that skips
Cloudflare gets nothing. Standard library only: RS256 is RSASSA-PKCS1-v1_5 with SHA-256 (RFC 7518 3.3, RFC 8017 8.2),
checked below by rebuilding the expected signed block and comparing it whole. Settings from the environment
(brainDev README, server section):
  BRAIN_WEB_TEAM    Zero Trust team name (<team>.cloudflareaccess.com)
  BRAIN_WEB_AUD     Application Audience (AUD) tag of the Access application
  BRAIN_WEB_EMAILS  allowed emails, comma separated
  BRAIN_WEB_HOST    public host name, e.g. brain.example.com
  BRAIN_WEB_SERVICES  optional: Client IDs of the Cloudflare service tokens of the user's computers, comma separated. They
                    may only use /api/link/ (devices/link.py), never a page or a note.
"""

import base64
import hashlib
import hmac
import json
import os
import threading
import time
import urllib.request

KEYS_LIFESPAN = 3600  # seconds the team's public keys are kept
KEYS_RETRY = 60  # an unknown key id fetches the keys again at most this often
MIN_BITS = 2048
SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")  # DigestInfo of SHA-256 (RFC 8017 9.2)


class AccessError(Exception):
    pass


def b64(part: str) -> bytes:
    if not isinstance(part, str) or not part.isascii() or not all(c.isalnum() or c in "-_" for c in part):
        raise ValueError("not base64url")
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def number(part: str) -> int:
    return int.from_bytes(b64(part), "big")


def rs256Ok(signed: bytes, signature: bytes, n: int, e: int) -> bool:
    """RSASSA-PKCS1-v1_5 verify with SHA-256: signature^e mod n must be exactly 00 01 FF..FF 00 DigestInfo hash."""
    k = (n.bit_length() + 7) // 8
    if n.bit_length() < MIN_BITS or e < 3 or e % 2 == 0 or len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    t = SHA256_PREFIX + hashlib.sha256(signed).digest()
    expected = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return hmac.compare_digest(em, expected)


def fetchKeys(url: str, timeout: float = 5) -> dict:
    """kid -> (n, e) of the RSA signing keys at a JWKS url."""
    with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 (https url from our own settings)
        data = json.loads(r.read(1_000_000))
    out = {}
    for key in data.get("keys", []) if isinstance(data, dict) else []:
        try:
            if key.get("kty") == "RSA" and key.get("alg", "RS256") == "RS256" and key.get("use", "sig") == "sig":
                out[str(key["kid"])] = (number(key["n"]), number(key["e"]))
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return out


class Access:
    def __init__(self, team: str, aud: str, emails: list[str], host: str, fetch=fetchKeys, clock=time.time, services=()):
        if not (team and aud and emails and host):
            raise AccessError("server mode needs BRAIN_WEB_TEAM, BRAIN_WEB_AUD, BRAIN_WEB_EMAILS and BRAIN_WEB_HOST")
        self.issuer = f"https://{team}.cloudflareaccess.com"
        self.aud, self.host = aud, host.lower()
        self.emails = {e.strip().lower() for e in emails if e.strip()}
        self.services = {s.strip() for s in services if s.strip()}
        self.odd = sum(not s.endswith(".access") for s in self.services)  # no Client ID: the secret by mistake?
        self.certs = f"{self.issuer}/cdn-cgi/access/certs"
        self.fetch, self.clock = fetch, clock
        self.keys: dict = {}
        self.fetched = None  # clock time of the last fetch try
        self.fetching = threading.Lock()

    @classmethod
    def fromEnv(cls) -> "Access":
        return cls(os.environ.get("BRAIN_WEB_TEAM", ""), os.environ.get("BRAIN_WEB_AUD", ""),
                   os.environ.get("BRAIN_WEB_EMAILS", "").split(","), os.environ.get("BRAIN_WEB_HOST", ""),
                   services=os.environ.get("BRAIN_WEB_SERVICES", "").split(","))

    @staticmethod
    def token(headers, cookies: dict) -> str:
        return headers.get("cf-access-jwt-assertion") or cookies.get("CF_Authorization") or ""

    def fetchDue(self, kid: str) -> bool:
        age = KEYS_LIFESPAN + 1 if self.fetched is None else self.clock() - self.fetched
        return age > KEYS_LIFESPAN or kid not in self.keys and age > KEYS_RETRY

    def key(self, kid: str):
        """The public key; one request fetches them, others wait for it only when they have none."""
        if self.fetchDue(kid) and self.fetching.acquire(blocking=kid not in self.keys):
            try:
                if self.fetchDue(kid):
                    self.fetched = self.clock()
                    self.keys = self.fetch(self.certs)
            except Exception:  # keys unreachable: keep the old ones (maybe none: no entry)
                pass
            finally:
                self.fetching.release()
        return self.keys.get(kid)

    def claims(self, token: str) -> dict | None:
        """The checked claims of a token, or None (bad form, signature, algorithm, audience, issuer or time)."""
        try:
            head, body, sig = token.split(".")
            header = json.loads(b64(head))
            claims = json.loads(b64(body))
            signature = b64(sig)
        except (ValueError, RecursionError):  # RecursionError: brackets in brackets, thousands deep
            return None
        if not isinstance(header, dict) or not isinstance(claims, dict) or header.get("alg") != "RS256":
            return None
        key = self.key(str(header.get("kid", "")))
        if key is None or not rs256Ok(f"{head}.{body}".encode("ascii"), signature, *key):
            return None
        now = self.clock()
        exp, iat, nbf = claims.get("exp"), claims.get("iat"), claims.get("nbf", 0)
        if not all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in (exp, iat, nbf)):
            return None
        if now >= exp or iat > now + 60 or nbf > now + 60:  # 60 s for clocks a little apart
            return None
        aud = claims.get("aud")
        if not (aud == self.aud or (isinstance(aud, list) and self.aud in aud)) or claims.get("iss") != self.issuer:
            return None
        return claims

    def service(self, headers) -> str | None:
        """The Client ID of the allowed service token of this request, or None. Cloudflare names it in common_name and gives no
        email; only the header counts, which Cloudflare sets itself."""
        token = headers.get("cf-access-jwt-assertion")
        claims = self.claims(token) if token and self.services else None
        if claims is None or claims.get("email") or not isinstance(claims.get("common_name"), str):
            return None
        return claims["common_name"] if claims["common_name"] in self.services else None

    def identity(self, headers, cookies: dict) -> str | None:
        """The allowed email of this request, or None."""
        token = self.token(headers, cookies)
        claims = self.claims(token) if token else None
        if claims is None:
            return None
        email = str(claims.get("email", "")).strip().lower()
        return email if email in self.emails else None
