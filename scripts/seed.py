from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.database import Base, SessionLocal, engine
from app.models import Creator


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.query(Creator).delete()
        creator = Creator(
            profile_url="https://www.douyin.com/user/sec_1",
            sec_uid="sec_1",
            nickname=None,
            niche_tags="[]",
            target_match_reason=json.dumps({"seed": True}, ensure_ascii=False),
            female_ratio=None,
            female_ratio_source="unknown",
            status="pending",
        )
        db.add(creator)
        db.commit()
        print("Seeded 1 pending creator.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
