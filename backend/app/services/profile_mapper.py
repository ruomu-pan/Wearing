from app.db.models import UserProfile
from app.domain.schemas import ProfileResponse


def to_profile_response(profile: UserProfile) -> ProfileResponse:
    measurements_available = bool(profile.height_cm and profile.weight_kg)
    return ProfileResponse(
        id=profile.id,
        email=profile.email,
        nickname=profile.nickname,
        height_cm=profile.height_cm,
        weight_kg=profile.weight_kg,
        shoe_size=profile.shoe_size,
        shoe_size_system=profile.shoe_size_system,
        measurements_available=measurements_available,
        home_location=profile.home_location,
        measurements_masked=(
            {"bust": "已授权", "waist": "已授权", "hip": "已授权"}
            if profile.measurements_consent
            else None
        ),
        explicit_style=profile.explicit_style,
        learned_style_weights=profile.learned_style_weights or {},
    )
