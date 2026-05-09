import os
import sys
from typing import Optional

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from backend.services.memory_manager import rebuild_user_memories
from db.session import SessionLocal


def main(user_id: int = 1) -> None:
    db = SessionLocal()
    try:
        created = rebuild_user_memories(db, user_id=user_id)
        print(f"rebuilt {created} memories for user {user_id}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
