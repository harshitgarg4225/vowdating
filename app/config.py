"""Settings, read once from environment variables. See .env.example for the full list."""
import os


def _bool(v):
    return str(v or "").strip().lower() in ("1", "true", "yes", "on")


class Settings:
    def __init__(self):
        e = os.environ.get
        url = e("DATABASE_URL", "sqlite:///./vow.db")
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        self.database_url = url

        self.production = bool(e("RAILWAY_ENVIRONMENT_NAME") or e("RAILWAY_ENVIRONMENT")) or e("VOW_ENV") == "production"
        self.secret_key = e("SECRET_KEY", "")
        if not self.secret_key:
            if self.production:
                raise RuntimeError("SECRET_KEY must be set in production")
            self.secret_key = "dev-only-not-a-secret"

        # VOW's own domain. A matchmaker's site can live at <slug>.<this> once a wildcard DNS record points at the app
        self.base_domain = e("BASE_DOMAIN", "vowdating.co").lower()
        # partners set their own prices; VOW takes a share of what they collect, plus a price per VOW profile opened
        # starting values only: change them any time in the dashboard under Prices and limits
        self.platform_share_pct = int(e("PLATFORM_SHARE_PCT", "40"))       # VOW's share of what a partner collects
        self.unlock_price_inr = int(e("PROFILE_UNLOCK_INR", "50"))         # what a partner pays VOW to open one VOW profile
        self.free_scroll = int(e("FREE_SCROLL", "5"))                      # profiles a member sees for free: details, no photos
        self.scroll_per_referral = int(e("SCROLL_PER_REFERRAL", "5"))      # more for each friend who joins
        self.pack_size = int(e("PACK_SIZE", "5"))                          # profiles bought at a time ("the next 5")
        self.pack_price_inr = int(e("PACK_PRICE_INR", "500"))              # what VOW asks for that pack until you set a price yourself
        self.network_owner_share_pct = int(e("NETWORK_OWNER_SHARE_PCT", "50"))   # of the opening price, to the broker whose client it is
        self.broker_split_pct = int(e("BROKER_SPLIT_PCT", "50"))              # of the partner's share of a shared sale, to the other broker
        self.biodata_per_day = int(e("BIODATA_PER_DAY", "20"))                # biodata files a partner may upload in a day
        self.partner_credit_limit_inr = int(e("PARTNER_CREDIT_LIMIT_INR", "0"))   # how far a new partner's wallet may go below zero
        self.picks_per_day = int(e("PICKS_PER_DAY", "5"))
        self.min_photo_px = int(e("MIN_PHOTO_PX", "1000"))                 # shorter side, so photos are high resolution
        self.max_photo_mb = int(e("MAX_PHOTO_MB", "12"))
        self.max_photos = 4
        self.jobs_enabled = not _bool(e("JOBS_DISABLED"))
        domain = e("RAILWAY_PUBLIC_DOMAIN", "")
        self.public_url = (e("PUBLIC_URL") or (f"https://{domain}" if domain else "http://127.0.0.1:8000")).rstrip("/")
        self.upload_dir = e("UPLOAD_DIR", "./uploads")
        self.max_upload_mb = int(e("MAX_UPLOAD_MB", "8"))
        self.setup_token = e("SETUP_TOKEN", "")
        self.seed_demo = _bool(e("SEED_DEMO"))

        # WhatsApp: one of interakt | aisensy | gupshup (empty = sending switched off)
        self.wa_provider = e("WHATSAPP_PROVIDER", "").strip().lower()
        self.interakt_api_key = e("INTERAKT_API_KEY", "")
        self.aisensy_api_key = e("AISENSY_API_KEY", "")
        self.gupshup_api_key = e("GUPSHUP_API_KEY", "")
        self.gupshup_source = e("GUPSHUP_SOURCE_NUMBER", "")
        self.gupshup_app = e("GUPSHUP_APP_NAME", "")
        self.wa_language = e("WHATSAPP_TEMPLATE_LANGUAGE", "en")
        self.webhook_token = e("WEBHOOK_TOKEN", "")
        self.ops_whatsapp = e("OPS_WHATSAPP", "")      # your own number, for alerts
        # the number matchmakers and members message when they need a person; shown on pages. A starting value only:
        # the one saved in the dashboard under Prices and limits wins
        digits = "".join(ch for ch in e("CONTACT_WHATSAPP", "") if ch.isdigit())
        self.contact_whatsapp = ("91" + digits if len(digits) == 10 else digits) if len(digits) in (10, 12) else ""

        # Sign in with Google: off until both are set. Register {PUBLIC_URL}/auth/google/callback with Google.
        self.google_client_id = e("GOOGLE_CLIENT_ID", "")
        self.google_client_secret = e("GOOGLE_CLIENT_SECRET", "")

        # AI agents (agents/llm.py): a small fast model for reading and sorting, a larger one for the weekly growth plan
        self.anthropic_api_key = e("ANTHROPIC_API_KEY", "")
        self.llm_model = e("VOW_LLM_MODEL", "claude-sonnet-5-5")
        self.llm_fast_model = e("VOW_LLM_FAST_MODEL", "claude-haiku-5-5")
        self.ai_daily_inr = int(e("AI_DAILY_INR", "100"))                 # the most the agents may spend in a day; change it in the dashboard
        self.usd_inr = float(e("USD_INR", "93"))                          # used only to show the spend in rupees

    def wa_template(self, key: str) -> str:
        """Template / campaign name on your provider for an app event, e.g. WA_TEMPLATE_PROFILE_RECEIVED."""
        return os.environ.get("WA_TEMPLATE_" + key.upper(), "")


settings = Settings()
