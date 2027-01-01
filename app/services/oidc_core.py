"""The pure, testable parts of single sign-on (OpenID Connect, authorization code flow with PKCE).

No network and no third-party packages here: PKCE, the signed state cookie, claim checks and the account rule.
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

COOKIE_SECONDS = 600
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class OidcError(ValueError):
    """Sign-in could not be completed. The message is for logs; the person only sees a generic failure."""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def new_verifier() -> str:
    return secrets.token_urlsafe(48)


def code_challenge(verifier: str) -> str:
    return _b64(hashlib.sha256(verifier.encode("ascii")).digest())


def sign_cookie(secret: str, payload: Dict[str, Any], now: Optional[float] = None) -> str:
    body = dict(payload, exp=int((now if now is not None else time.time()) + COOKIE_SECONDS))
    raw = _b64(json.dumps(body, separators=(",", ":")).encode())
    mac = hmac.new((secret + ":sso").encode(), raw.encode(), hashlib.sha256).digest()
    return raw + "." + _b64(mac)


def read_cookie(secret: str, value: str, now: Optional[float] = None) -> Dict[str, Any]:
    try:
        raw, mac = value.split(".", 1)
        expected = hmac.new((secret + ":sso").encode(), raw.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(_unb64(mac), expected):
            raise OidcError("bad signature")
        body = json.loads(_unb64(raw))
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise OidcError("unreadable state") from exc
    if body.get("exp", 0) < (now if now is not None else time.time()):
        raise OidcError("state expired")
    return body


def pick_email(claims: Dict[str, Any]) -> str:
    email = str(claims.get("email") or claims.get("preferred_username") or "").strip().lower()
    if not _EMAIL.match(email):
        raise OidcError("no usable email in the token")
    return email


# Microsoft's public and national clouds, for one tenant only: "common" and "organizations" let in any company.
_ENTRA_ISSUER = re.compile(r"^https://login\.(?:microsoftonline\.(?:com|us)|partner\.microsoftonline\.cn)/"
                           r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/v2\.0$", re.I)


def email_is_verified(claims: Dict[str, Any], issuer: str) -> Optional[bool]:
    """True or False when the provider says so, None when it does not.
    Entra never sends email_verified. Its optional claim xms_edov says that the email belongs to a domain the company has
    proven it owns. That counts only for the email claim itself (not for the sign-in name used when there is none) and
    only from the company's own tenant, where nobody outside the company can choose the address."""
    verified = claims.get("email_verified")
    if isinstance(verified, bool):
        return verified
    tenant = _ENTRA_ISSUER.match(issuer)
    if tenant and claims.get("email") and str(claims.get("tid", "")).lower() == tenant[1].lower():
        if str(claims.get("xms_edov", "")).lower() in ("true", "1"):
            return True
    return None


def validate_claims(claims: Dict[str, Any], *, issuer: str, client_id: str, nonce: str,
                    now: Optional[float] = None) -> Tuple[str, str]:
    """Checks that remain after the signature is verified. Returns (subject, email)."""
    if claims.get("iss") != issuer:
        raise OidcError("wrong issuer")
    aud = claims.get("aud")
    if client_id not in (aud if isinstance(aud, list) else [aud]):
        raise OidcError("wrong audience")
    if float(claims.get("exp", 0)) < (now if now is not None else time.time()):
        raise OidcError("token expired")
    if not hmac.compare_digest(str(claims.get("nonce", "")), nonce):
        raise OidcError("nonce mismatch")
    if claims.get("email_verified") is False:
        raise OidcError("email not verified")
    subject = str(claims.get("sub") or "")
    if not subject:
        raise OidcError("no subject")
    return subject, pick_email(claims)


def choose_account(by_subject, unlinked_by_email):
    """Who is signing in? Returns (account, first_time).
    A person already linked to this identity, or a provisioned person who has not linked one yet (matched by email).
    Anyone else is refused: administrators create accounts, the identity provider only proves who you are."""
    if by_subject is not None:
        return by_subject, False
    if unlinked_by_email is not None:
        return unlinked_by_email, True
    return None, False


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str
    groups: Tuple[str, ...] = ()
    groups_overage: bool = False
    email_verified: Optional[bool] = None  # None: the provider did not say


def identity_from_claims(claims: Dict[str, Any], **checks) -> Identity:
    """Verified claims to an Identity. Group ids are lower-cased. Entra omits the group list for people in too many
    groups and points to a lookup instead (`_claim_names`); we never follow that, so the list is marked unreliable."""
    subject, email = validate_claims(claims, **checks)
    raw = claims.get("groups")
    groups = tuple(str(g).strip().lower() for g in raw if str(g).strip()) if isinstance(raw, list) else ()
    overage = "groups" in (claims.get("_claim_names") or {})
    return Identity(subject, email, groups, overage, email_is_verified(claims, checks["issuer"]))


def parse_group_map(text: str) -> Dict[str, int]:
    """'<group-id>:<level>,...' to {group-id: level}. A malformed setting is an error, never a silent default."""
    mapping: Dict[str, int] = {}
    for part in (p.strip() for p in text.split(",") if p.strip()):
        group, _, level = part.rpartition(":")
        if not group.strip() or not level.strip().isdigit() or not 1 <= int(level) <= 4:
            raise OidcError(f"bad OIDC_GROUP_LEVELS entry: {part!r}")
        mapping[group.strip().lower()] = int(level)
    return mapping


def directory_access(identity: Identity, level_map: Dict[str, int], admin_group: str = "") -> Optional[Tuple[int, bool]]:
    """(reading level, is administrator) from the person's groups, or None when they have no mapped group.
    The highest mapped level wins. The administrator group alone gives level 1: running the portal is not the right to
    read restricted documents. An unreliable group list (overage) gives nothing."""
    if identity.groups_overage:
        return None
    levels = [level_map[g] for g in identity.groups if g in level_map]
    is_admin = bool(admin_group) and admin_group.lower() in identity.groups
    if not levels and not is_admin:
        return None
    return (max(levels) if levels else 1), is_admin
