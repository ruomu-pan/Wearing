from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.db.models import (
    FavoriteOutfit,
    Feedback,
    RecommendationRecord,
    UsageEvent,
    UserProfile,
    WardrobeItem,
)


SOURCE = Path(
    os.environ.get(
        "SQLITE_SOURCE",
        r"C:\Users\若木\Documents\ChatGPT\AIWardrobePro\backend\aiwardrobe_pro.db",
    )
)
TARGET = os.environ.get(
    "POSTGRES_TARGET",
    "postgresql+psycopg://wardrobe:wardrobe@127.0.0.1:5432/wardrobe",
)

TABLES = [
    (
        "user_profiles",
        UserProfile,
        {"learned_style_weights"},
        {"measurements_consent"},
        {"created_at"},
    ),
    (
        "wardrobe_items",
        WardrobeItem,
        {"style_tags", "season_tags", "usage_tags", "metadata_json"},
        {"rain_safe"},
        {"created_at"},
    ),
    (
        "recommendation_records",
        RecommendationRecord,
        {"request_json", "response_json", "trace_json"},
        set(),
        {"created_at"},
    ),
    (
        "feedback",
        Feedback,
        set(),
        set(),
        {"created_at"},
    ),
    (
        "favorite_outfits",
        FavoriteOutfit,
        {"outfit_json"},
        set(),
        {"created_at"},
    ),
    (
        "usage_events",
        UsageEvent,
        set(),
        set(),
        {"created_at"},
    ),
]


def parse_datetime(value):
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def copy_rows(
    source: sqlite3.Connection,
    session: Session,
    table: str,
    model,
    json_columns: set[str],
    bool_columns: set[str],
    datetime_columns: set[str],
) -> int:
    source.row_factory = sqlite3.Row
    rows = source.execute(f'SELECT * FROM "{table}" ORDER BY id').fetchall()
    for row in rows:
        data = dict(row)
        for key in json_columns:
            value = data.get(key)
            if isinstance(value, str):
                data[key] = json.loads(value)
        for key in bool_columns:
            if key in data and data[key] is not None:
                data[key] = bool(data[key])
        for key in datetime_columns:
            if key in data:
                data[key] = parse_datetime(data[key])
        session.add(model(**data))
    session.flush()
    return len(rows)


def main() -> None:
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)

    source = sqlite3.connect(SOURCE)
    engine = create_engine(TARGET)

    with Session(engine) as target:
        occupied = {
            "user_profiles": target.scalar(select(func.count(UserProfile.id))),
            "wardrobe_items": target.scalar(select(func.count(WardrobeItem.id))),
            "favorite_outfits": target.scalar(select(func.count(FavoriteOutfit.id))),
        }
        if any(occupied.values()):
            raise RuntimeError(f"目标 PostgreSQL 不是空业务库，拒绝覆盖：{occupied}")

        copied = {}
        for table, model, json_columns, bool_columns, datetime_columns in TABLES:
            copied[table] = copy_rows(
                source,
                target,
                table,
                model,
                json_columns,
                bool_columns,
                datetime_columns,
            )
        target.commit()

        source_counts = {}
        for table, *_ in TABLES:
            source_counts[table] = source.execute(
                f'SELECT COUNT(*) FROM "{table}"'
            ).fetchone()[0]
        target_counts = {}
        for table, model, *_ in TABLES:
            target_counts[table] = target.scalar(select(func.count(model.id)))
        if source_counts != target_counts:
            raise RuntimeError(
                f"迁移行数不一致 source={source_counts} target={target_counts}"
            )

        for table, model, *_ in TABLES:
            max_id = target.execute(
                select(func.max(model.id)).select_from(model)
            ).scalar()
            if max_id is not None:
                target.execute(
                    text(
                        "SELECT setval(pg_get_serial_sequence(:table_name, 'id'), "
                        ":max_id, true)"
                    ),
                    {"table_name": table, "max_id": max_id},
                )
        target.commit()

    source.close()
    print(
        json.dumps(
            {
                "status": "ok",
                "source": str(SOURCE),
                "target": TARGET,
                "copied": copied,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
