from pathlib import Path
import csv
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.database import SessionLocal
from app.models import Contact, Creator


def main(path: str = "contacts.csv") -> None:
    db = SessionLocal()
    try:
        rows = db.query(Creator, Contact).join(Contact, Contact.creator_id == Creator.id).order_by(Creator.target_match_score.desc()).all()
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(["nickname", "contact_type", "contact_value", "confidence", "profile_url", "target_match_score"])
            for creator, contact in rows:
                writer.writerow([creator.nickname or "", contact.contact_type, contact.contact_value, contact.confidence, creator.profile_url, creator.target_match_score])
    finally:
        db.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "contacts.csv")
