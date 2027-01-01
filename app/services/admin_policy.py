"""What a portal administrator may grant. Plain code, so the rule is easy to read and test.

An administrator manages people and documents but is not meant to read restricted content. Without a ceiling an
administrator could create or promote an account to level 4, reset its password, sign in as it and read everything
(separation of duties). So grants are capped, and passwords of higher-level accounts cannot be reset by an
administrator. Higher levels come from the identity provider (group mapping) or from IT security, and revoking
access (lowering a level, switching an account off) is always allowed.
"""
from typing import Any, Dict, Optional


def check_grant(max_grant: int, new_level: Optional[int], target_level: Optional[int], changing_password: bool) -> None:
    """Raises PermissionError with a message that is safe to show. target_level is None for a new account."""
    if new_level is not None and new_level > max_grant:
        raise PermissionError(f"Administrators can grant reading levels up to {max_grant}. "
                              "Higher levels are granted by IT security or through the identity provider.")
    if changing_password and target_level is not None and target_level > max_grant:
        raise PermissionError(f"Administrators cannot reset the password of an account above level {max_grant}.")


# ---------- reaching a team's documents through another account (ADMIN_SELF_ADD_TO_TEAMS=false, the production default) ----------
# An administrator cannot join a team themselves. These rules stop them doing it through an account they can sign in to.
OTHER_ADMIN = "Ask another administrator to do this. "


def check_admin_grant(makes_admin: bool) -> None:
    """A second administrator account would be a way round every rule that asks for "another administrator"."""
    if makes_admin:
        raise PermissionError("Administrators cannot make someone an administrator here. Use the administrator group in the "
                              "company directory, or scripts.manage_account on the server.")


def check_password_reset(target: Dict[str, Any], own_account: bool) -> None:
    """Whoever sets a password can sign in with it, so these accounts are reset on the server instead."""
    if own_account:
        return
    if target["is_admin"]:
        raise PermissionError("Administrators cannot reset another administrator's password here. Use scripts.manage_account on the server.")
    if target["in_team"]:
        raise PermissionError("This person is in an engagement team, so an administrator cannot reset their password here. "
                              "Use scripts.manage_account on the server.")


def check_team_add(actor: Dict[str, Any], target: Dict[str, Any], password_login: bool) -> None:
    if target["id"] == actor["id"]:
        raise PermissionError(OTHER_ADMIN + "You cannot add yourself to a team.")
    if not password_login:
        return  # nobody can sign in with a password someone else chose
    if target["password_set_by"] == actor["id"]:
        raise PermissionError(OTHER_ADMIN + "You set this person's password, so you cannot also add them to a team.")
    if actor["password_set_by"] == target["id"]:
        raise PermissionError(OTHER_ADMIN + "This person set the password of your account, so you cannot add them to a team.")
