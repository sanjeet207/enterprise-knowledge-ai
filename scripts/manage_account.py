"""Account changes that administrators cannot make in the portal in production, run on the server by whoever operates it.

Making someone an administrator, or resetting the password of an administrator or of an engagement team member, would let
one administrator reach documents through another account (app/services/admin_policy.py). Both are written to the change history.

Usage: python -m scripts.manage_account make-admin person@company.com
       python -m scripts.manage_account reset-password person@company.com     (asks for the new password)
"""
import argparse
import getpass
import sys
from dataclasses import replace

from app.services import admin, users, validation


def run(action: str, email: str, ask=getpass.getpass) -> str:
    """What was done, or ValueError."""
    found = users.get_with_password_hash(email)
    if found is None:
        raise ValueError("No account has that email address")
    person = found[0]
    operator = replace(person, email="server operator")  # the change history needs an account; the name says who it was
    if action == "make-admin":
        admin.update_user(person.tenant_id, person.id, {"is_admin": True})
        admin.record(operator, "user.make_admin_on_server", person.email)
        return f"{person.email} is now an administrator"
    password = ask("New temporary password: ")
    validation.check_password(password)
    admin.update_user(person.tenant_id, person.id, {"password": password, "temporary": True, "password_set_by": None})
    admin.record(operator, "user.reset_password_on_server", person.email)
    return f"Password changed for {person.email}; every session of theirs has ended"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("make-admin", "reset-password"))
    parser.add_argument("email")
    args = parser.parse_args()
    try:
        print(run(args.action, args.email))
    except ValueError as exc:
        sys.exit(str(exc))
