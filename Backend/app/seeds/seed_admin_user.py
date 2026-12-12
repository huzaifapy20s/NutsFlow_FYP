"""Create an administrator with: python -m app.seeds.seed_admin_user."""

import os

from app import create_app
from app.models import User, UserRole
from app.services.auth_service import AuthService


def main() -> None:
    app = create_app()

    with app.app_context():
        email = os.getenv("ADMIN_EMAIL", "admin@example.com").strip().lower()
        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            if existing_user.role != UserRole.ADMIN or not existing_user.is_active:
                raise SystemExit(
                    "This email belongs to an inactive or non-admin account. "
                    "Set ADMIN_EMAIL to a different email."
                )
            print(f"Admin already exists: {email}. Password unchanged.")
            return

        password = os.getenv("ADMIN_PASSWORD") or "admin12345"
        payload = {
            "full_name": os.getenv("ADMIN_NAME", "Administrator"),
            "email": email,
            "password": password,
            "role": UserRole.ADMIN.value,
        }
        try:
            AuthService.register_user(payload, created_by_role=UserRole.ADMIN.value)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc

        print("Admin created with full application access.")
        print(f"Email: {email}")
        if not os.getenv("ADMIN_PASSWORD"):
            print(f"Default password: {password}")
        else:
            print("Password: the value supplied in ADMIN_PASSWORD.")


if __name__ == "__main__":
    main()
