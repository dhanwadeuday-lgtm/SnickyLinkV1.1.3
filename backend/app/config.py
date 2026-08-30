"""SNICKYLINK — central configuration.

All business rules are configurable here. In production these values are
overridden with environment variables (see .env.example). Boot-time guards
refuse to start in production with development defaults.
"""
import os

_DEV_JWT = "snickylink-dev-secret-change-in-prod"


def _env_bool(key: str, default: bool) -> bool:
    v = os.getenv(key)
    if v is None:
        return default
    return v.lower() in ("1", "true", "yes", "on")


class Settings:
    APP_NAME = "SnickyLink API"
    VERSION = "2.1.0"

    # development | staging | production
    ENV = os.getenv("SNICKY_ENV", "development")

    # Database: SQLite for sandbox, PostgreSQL via env in production
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./snickylink.db")

    # Auth
    JWT_SECRET = os.getenv("JWT_SECRET", _DEV_JWT)
    JWT_ALGORITHM = "HS256"
    ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", 60 * 24))
    REFRESH_TOKEN_DAYS = int(os.getenv("REFRESH_TOKEN_DAYS", 30))

    # CORS: wildcard is only allowed outside production
    CORS_ORIGINS = [o.strip() for o in
                    os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

    # ── Snick scheduling: 5 independent daily slots, each its own 2h window ──
    DAILY_SNICK_COUNT = 5                 # 4 personalized + 1 mystery
    PERSONALIZED_COUNT = 4
    MYSTERY_COUNT = 1
    SNICK_WINDOW_HOURS = 2
    DEFAULT_SNICK_XP = 5
    # Configurable local-time slots: (start_h, start_m, end_h, end_m)
    DAILY_SLOTS = [
        (8, 0, 10, 0),      # S1 08:00–10:00
        (10, 30, 12, 30),   # S2 10:30–12:30
        (13, 0, 15, 0),     # S3 13:00–15:00
        (17, 0, 19, 0),     # S4 17:00–19:00
        (21, 0, 23, 0),     # S5 21:00–23:00
    ]
    # DEV/DEMO ONLY: if no slot is currently open, anchor slot 1 at "now" so
    # the app is usable at any hour. Forced OFF in production.
    DEMO_OPEN_FIRST_SLOT = _env_bool("DEMO_OPEN_FIRST_SLOT", True)
    # TEST ONLY: open every slot immediately (never honored in production)
    ALL_SLOTS_OPEN = _env_bool("SNICKY_ALL_SLOTS_OPEN", False)

    # Adaptive Pillar-Weighted Algorithm (workbook "Pillar Algorithm")
    PILLAR_ALPHA = 0.18
    PILLAR_BASE_FLOOR = 15
    PILLAR_EXPONENT = 1.3
    PILLAR_INITIAL_SCORE = 70.0
    PILLAR_DIVERSITY_CAP = 3              # max slots per pillar per day
    CATEGORY_DIVERSITY_CAP = 2            # max slots per category per day
    RECENT_EXPOSURE_DAYS = 7              # no-repeat window for tasks
    NOVELTY_BOOST = 1.35                  # never-seen task multiplier
    MAX_HIGH_INTIMACY_PER_DAY = 1         # deep/vulnerable task governor

    # XP awarding (workbook section 8)
    STREAK_XP_CAP = 15
    VARIABLE_BONUS_XP = 10
    VARIABLE_BONUS_PROB = 1 / 6

    # AI verification — configurable thresholds (spec section 3)
    AI_PROVIDER = os.getenv("AI_PROVIDER", "")          # openai | mock | ""(auto)
    AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")
    AI_VERIFIED_THRESHOLD = float(os.getenv("AI_VERIFIED_THRESHOLD", 0.85))
    AI_REVIEW_THRESHOLD = float(os.getenv("AI_REVIEW_THRESHOLD", 0.60))

    # Streak rules
    STREAK_GRACE_DAYS = 1

    # Diamond Vault milestones (snicks completed → diamond)
    MILESTONES = [5, 10, 25, 50, 100, 250, 500, 1000]
    MILESTONE_META = {
        5:    ("First Sparks", "Your first five Snicks together.", "COMMON"),
        10:   ("Kindling", "Ten shared moments and counting.", "COMMON"),
        25:   ("Rose Quartz", "Twenty-five Snicks of showing up.", "UNCOMMON"),
        50:   ("Copper Bond", "Fifty acts of choosing each other.", "RARE"),
        100:  ("Forest Heart", "One hundred Snicks — a real habit.", "EPIC"),
        250:  ("Deep Roots", "Two hundred fifty moments woven together.", "EPIC"),
        500:  ("Lotus Diamond", "Five hundred Snicks. Extraordinary.", "LEGENDARY"),
        1000: ("Eternal Thread", "A thousand Snicks. A living legend.", "MYTHIC"),
    }

    # Level ladder — finite named levels, then infinite Legendary N
    LEVELS = [
        ("New Couple", 0),
        ("Getting Closer", 100),
        ("In Sync", 250),
        ("Strong Bond", 500),
        ("Deep Connection", 1000),
        ("Soulmates", 2000),
    ]
    LEGENDARY_BASE_XP = 3500              # Legendary I
    LEGENDARY_GROWTH = 1.8                # each tier costs 1.8x the previous gap

    # Async jobs / infrastructure
    REDIS_URL = os.getenv("REDIS_URL", "")
    JOB_POLL_SECONDS = float(os.getenv("JOB_POLL_SECONDS", "2"))
    JOB_MAX_ATTEMPTS = int(os.getenv("JOB_MAX_ATTEMPTS", "5"))

    # Push notifications (FCM HTTP v1)
    FCM_PROJECT_ID = os.getenv("FCM_PROJECT_ID", "")
    FCM_SERVICE_ACCOUNT_JSON = os.getenv("FCM_SERVICE_ACCOUNT_JSON", "")
    PUSH_ENABLED = _env_bool("PUSH_ENABLED", False)

    # Media (secure private storage)
    MAX_UPLOAD_MB = 10
    ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
    MEDIA_DIR = os.getenv("MEDIA_DIR",
                          os.path.join(os.path.dirname(os.path.dirname(__file__)),
                                       "media_store"))
    MEDIA_SIGN_SECRET = os.getenv("MEDIA_SIGN_SECRET", JWT_SECRET + ":media")
    MEDIA_URL_TTL_SECONDS = int(os.getenv("MEDIA_URL_TTL_SECONDS", 600))
    MEDIA_RETENTION_DAYS = int(os.getenv("MEDIA_RETENTION_DAYS", 30))

    # Rate limiting (per-IP sliding windows; use Redis in multi-node prod)
    RATE_LIMIT_AUTH_PER_MIN = int(os.getenv("RATE_LIMIT_AUTH_PER_MIN", 10))
    RATE_LIMIT_POST_PER_MIN = int(os.getenv("RATE_LIMIT_POST_PER_MIN", 8))
    RATE_LIMIT_GENERAL_PER_MIN = int(os.getenv("RATE_LIMIT_GENERAL_PER_MIN", 240))

    # Community moderation
    COMMUNITY_REPORT_AUTOHIDE = int(os.getenv("COMMUNITY_REPORT_AUTOHIDE", 3))

    @property
    def is_production(self) -> bool:
        return self.ENV == "production"

    def validate_production(self):
        """Refuse to boot in production with development defaults."""
        if not self.is_production:
            return
        problems = []
        if self.JWT_SECRET == _DEV_JWT:
            problems.append("JWT_SECRET is the development default")
        if "*" in self.CORS_ORIGINS:
            problems.append("CORS_ORIGINS must not contain '*' in production")
        if self.DATABASE_URL.startswith("sqlite"):
            problems.append("SQLite is not allowed in production (use PostgreSQL)")
        if self.ALL_SLOTS_OPEN:
            problems.append("SNICKY_ALL_SLOTS_OPEN is a test-only flag")
        if self.AI_PROVIDER == "mock":
            problems.append("AI_PROVIDER=mock is not allowed in production")
        if problems:
            raise RuntimeError("Production misconfiguration: " + "; ".join(problems))


settings = Settings()
settings.validate_production()

# demo/test conveniences are hard-disabled in production
if settings.is_production:
    settings.DEMO_OPEN_FIRST_SLOT = False
    settings.ALL_SLOTS_OPEN = False
