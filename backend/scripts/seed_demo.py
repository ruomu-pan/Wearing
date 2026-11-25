import asyncio
import json
from pathlib import Path

from sqlalchemy import select

from app.db.base import SessionLocal, create_all
from app.db.models import UserProfile, WardrobeItem


async def main() -> None:
    await create_all()
    data = json.loads(
        (Path(__file__).parents[2] / "data" / "sample_wardrobe.json").read_text(encoding="utf-8")
    )
    async with SessionLocal() as session:
        profile_data = data["profile"]
        profile = UserProfile(
            nickname=profile_data["nickname"],
            height_cm=profile_data["height_cm"],
            weight_kg=profile_data["weight_kg"],
            measurements_consent=profile_data["measurements_consent"],
            explicit_style=profile_data["explicit_style"],
        )
        session.add(profile)
        await session.flush()
        for item in data["items"]:
            session.add(WardrobeItem(profile_id=profile.id, **item))
        await session.commit()
        print(f"seeded profile={profile.id} items={len(data['items'])}")


if __name__ == "__main__":
    asyncio.run(main())
