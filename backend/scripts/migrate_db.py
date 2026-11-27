from pathlib import Path
import sys


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.migration_runner import upgrade_database


if __name__ == "__main__":
    upgrade_database()
    print("migration_ok")
