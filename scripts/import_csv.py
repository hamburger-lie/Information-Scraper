from pathlib import Path
import csv
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.database import Base, SessionLocal, engine
from app.models import Creator


def main(path: str) -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                db.add(Creator(profile_url=row["profile_url"], sec_uid=row.get("sec_uid") or None, douyin_id=row.get("douyin_id") or None))
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    main(sys.argv[1])
