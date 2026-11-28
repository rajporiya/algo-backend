from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.user import Role


def main() -> None:
    with SessionLocal() as db:
        for role_name in ("normal_user", "sub_admin", "super_admin"):
            exists = db.scalar(select(Role).where(Role.name == role_name))
            if not exists:
                db.add(Role(name=role_name))
        db.commit()
        print("Seeded roles: normal_user, sub_admin, super_admin")


if __name__ == "__main__":
    main()
