import argparse
import asyncio
import uuid

from sqlalchemy import select

from app.core.db import AsyncSessionLocal
from app.core.security import hash_password
from app.models.auth import DepartmentModel, User


async def create_user_cli(email: str, display_name: str, role: str, password: str, department: str | None, must_change: bool) -> None:
    async with AsyncSessionLocal() as db:
        if department:
            dept = await db.scalar(select(DepartmentModel).where(DepartmentModel.id == department))
            if dept is None:
                db.add(DepartmentModel(id=department, name=department.title(), is_active=(department == "orthopaedics")))
                await db.flush()

        existing = await db.scalar(select(User).where(User.email == email.strip().lower()))
        if existing is not None:
            print(f"User {email} already exists (id={existing.id}).")
            return

        user = User(
            id=f"USR-{uuid.uuid4().hex[:12].upper()}",
            email=email.strip().lower(),
            display_name=display_name.strip(),
            role=role,
            department=department,
            password_hash=hash_password(password),
            is_active=True,
            must_change_password=must_change,
        )
        db.add(user)
        await db.commit()
        print(f"Created user {user.email} (id={user.id}, role={user.role}).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an OrthoNova staff/admin user.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", required=True, choices=["reception", "orthopaedics", "admin"])
    parser.add_argument("--password", required=True)
    parser.add_argument("--department", choices=["orthopaedics"], default=None)
    parser.add_argument("--must-change-password", action="store_true")
    args = parser.parse_args()

    dept = args.department
    if args.role == "orthopaedics" and dept is None:
        dept = args.role

    asyncio.run(create_user_cli(args.email, args.name, args.role, args.password, dept, args.must_change_password))


if __name__ == "__main__":
    main()
