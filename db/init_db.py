import os
import sys

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from db.base import Base
from db.models import UserProfile
from db.session import SessionLocal, engine


def init_db(create_demo_user: bool = True) -> None:
    Base.metadata.create_all(bind=engine)

    if not create_demo_user:
        return

    db = SessionLocal()
    try:
        user = db.query(UserProfile).filter(UserProfile.user_code == "demo_user").first()
        if user is None:
            db.add(
                UserProfile(
                    user_code="demo_user",
                    nickname="干饭测试员",
                    budget_min=0,
                    budget_max=35,
                    default_persona="毒舌室友",
                    preferred_tags_json='["热食","高满足感"]',
                    disliked_tags_json='["轻食类"]',
                )
            )
            db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    init_db()
    print("database initialized")
