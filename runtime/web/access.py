"""Server mode (brain.example.com behind Cloudflare Tunnel + Access): who is the user.

Cloudflare Access signs every request it lets through (header Cf-Access-Jwt-Assertion, also the CF_Authorization
cookie). The app checks that signature itself (RS256, the team's public keys), the audience (the Access app's AUD tag),
the issuer, the expiry, and that the email is in the allowed list. So even a wrong tunnel or a request that skips
Cloudflare gets nothing. Settings from the environment (brainDev README, server section):
  BRAIN_WEB_TEAM    Zero Trust team name (<team>.cloudflareaccess.com)
  BRAIN_WEB_AUD     Application Audience (AUD) tag of the Access application
  BRAIN_WEB_EMAILS  allowed emails, comma separated
  BRAIN_WEB_HOST    public host name, e.g. brain.example.com
"""

import os


class AccessError(Exception):
    pass


class Access:
    def __init__(self, team: str, aud: str, emails: list[str], host: str):
        import jwt  # noqa: PLC0415 (PyJWT, only in the web venv)
        if not (team and aud and emails and host):
            raise AccessError("server mode needs BRAIN_WEB_TEAM, BRAIN_WEB_AUD, BRAIN_WEB_EMAILS and BRAIN_WEB_HOST")
        self.jwt = jwt
        self.issuer = f"https://{team}.cloudflareaccess.com"
        self.aud, self.host = aud, host.lower()
        self.emails = {e.strip().lower() for e in emails if e.strip()}
        self.keys = jwt.PyJWKClient(f"{self.issuer}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600)

    @classmethod
    def fromEnv(cls) -> "Access":
        return cls(os.environ.get("BRAIN_WEB_TEAM", ""), os.environ.get("BRAIN_WEB_AUD", ""),
                   os.environ.get("BRAIN_WEB_EMAILS", "").split(","), os.environ.get("BRAIN_WEB_HOST", ""))

    @staticmethod
    def token(headers, cookies: dict) -> str:
        return headers.get("cf-access-jwt-assertion") or cookies.get("CF_Authorization") or ""

    def identity(self, headers, cookies: dict) -> str | None:
        """The allowed email of this request, or None."""
        token = self.token(headers, cookies)
        if not token:
            return None
        try:
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = self.jwt.decode(token, key, algorithms=["RS256"], audience=self.aud, issuer=self.issuer,
                                     options={"require": ["exp", "iat", "aud", "iss"]})
        except Exception:  # bad, expired, wrong audience, keys unreachable: no entry
            return None
        email = str(claims.get("email", "")).strip().lower()
        return email if email in self.emails else None
