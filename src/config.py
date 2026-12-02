"""Application configuration loaded from environment variables / .env file.

INFRA-01: All credentials stored via env-based secret management; never in source.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Quiz-funnel landing pages (funnel v3): page_view_lp -> quiz_complete ->
# lead_submit is tracked only for these lp_slug values. Kept as a plain module
# constant (not a Settings field) since it's a fixed product taxonomy, not
# environment-configurable -- mirrors the ALL_MIGRATIONS registry pattern in
# src/db/schema.py. Consumers (dashboard queries, ingestion) take this as an
# explicit parameter rather than importing Settings, so they stay decoupled
# from the required-env-var Settings class (see src/dashboard/settings.py
# "standalone" rationale).
QUIZ_LP_SLUGS: list[str] = ["routine-break", "big-feelings-type", "screen-kid"]

# Canonical preorder-funnel landing pages (Overview v2 / Funnel segment
# cleanup, 2026-07-22). get_segment_mini_funnels sees a long tail of junk
# lp_slug values from legacy traffic -- old display-name-style slugs
# ('6A Nostalgia Bridge', '1A Screen Time'), '(not set)', and near-duplicates
# of the current slugs (plain 'big-feelings' predates 'big-feelings-type').
# Any lp_slug NOT in QUIZ_LP_SLUGS or PREORDER_LP_SLUGS is bucketed into a
# single "(other)" group by get_segment_mini_funnels so the segment
# comparison only ever shows the current, real landing pages individually.
PREORDER_LP_SLUGS: list[str] = [
    "home", "routine", "big-feelings", "screen-anxious", "preorder",
    # LP A/B variants (video-prospecting LP test, 2026-10-25): B pages live at
    # /pages/homepage-short and /for/<slug>/version-b/.
    "homepage-short", "routine-homepage", "screen-anxious-homepage",
    # Bible Edition pages (/for/bible/parents|gift|safe/, live 2026-11-28;
    # Christmas Sale campaign 2026-12-02). utm_content = <slug>__<AD-CODE>.
    "bible-parents", "bible-gift", "bible-safe",
]

# UTM <-> campaign-name mapping (Campaign Detail "Meta vs GA4 attribution"
# fix, 2026-07-22). GA4's utm_campaign values for this campaign generation
# are 'nowa_preorder' / 'nowa_quiz', while Meta campaign names look like
# 'Nowa | SALES | broad | 20260715' / 'Nowa | LEADS | quiz | 20260715' --
# the repo's exact-name join (campaign_utm = campaign_name, CLAUDE.md's
# stated join key) can never match for these, so any query joining GA4 to
# a specific Meta campaign by name returns empty for this generation. Maps
# utm_campaign value -> the Meta campaign-name substring shared by every
# campaign under that utm, so callers can look up GA4 data by utm when the
# exact-name join comes back empty (see pages/1_Campaign_Detail.py).
# 'nowa_bible' (2026-12-02) is listed FIRST so a Bible campaign resolves to it
# even if its name also carries a generic word like SALES. Its Meta names are
# 'Nowa | BIBLE | Cold purchase test | US | 202611' and
# 'Nowa | PRO | Bible Christmas | 202612' -- the substring match in
# db.match_campaign_to_utm is case-insensitive so 'BIBLE' covers both.
# A value may also be a tuple of substrings (any one matches). From
# 2026-12-02 Meta campaigns are named 'Nowa | <PRO|RMK|TEST> | <theme> |
# <YYYYMM>' (no SALES/LEADS word; see brand/channels.md), so non-Bible
# campaigns in that form resolve to nowa_preorder by their funnel slot. The
# slot is matched with its ' | ' separators so 'PRO' never hits words like
# 'prospecting' or 'product'.
utm_campaign_map: dict[str, str | tuple[str, ...]] = {
    "nowa_bible": "BIBLE",
    "nowa_preorder": ("SALES", "| PRO |", "| RMK |", "| TEST |"),
    "nowa_quiz": "LEADS",
    "nowa_preorder_prospecting": "LEADS",
    "nowa_lastcall": "SALES",
}


class Settings(BaseSettings):
    # ---- Telegram (required) ----
    telegram_bot_token: SecretStr
    # Union type (str | list[int]) prevents pydantic-settings from hard-failing on JSON decode
    # for CSV env values like "123,456". The field_validator below normalizes to list[int].
    telegram_allowed_chat_ids: str | list[int] = Field(default_factory=list)
    telegram_allowed_user_ids: str | list[int] = Field(default_factory=list)

    # ---- Meta Ads (Phase 2; declared now to fail fast on misspelled keys) ----
    meta_app_id: str | None = None
    meta_app_secret: SecretStr | None = None
    meta_access_token: SecretStr | None = None
    meta_ad_account_id: str | None = None
    # Multi-brand ad accounts (agency/BM shared across products) need a name filter so
    # another brand's campaigns don't get ingested into this brand's dashboard. Empty =
    # no filtering (single-brand account, backward compatible default).
    meta_campaign_name_prefix: str = ""

    # ---- Meta Pixel health (Phase C: tracking-health page) ----
    # Pixel/dataset ID used for /{pixel_id}/stats (event counts) + best-effort
    # dataset_quality (EMQ) calls. Unset (None) => pixel health ingestion is a
    # clean no-op, same graceful-degradation pattern as Shopify/Sheets below.
    # Intentionally NOT hardcoded/defaulted here — see .env.example for Nowa's value.
    meta_pixel_id: str | None = None

    # ---- Report scheduling (Phase 2) ----
    meta_ingest_hour: int = 2
    daily_report_hour: int = 9
    heartbeat_url: str | None = None

    # ---- Alert thresholds (Phase 2, D-16) ----
    alert_spend_spike_pct: float = 50.0
    alert_roas_floor: float = 1.0
    alert_zero_conv_spend_threshold: float = 50.0
    alert_budget_pacing_pct: float = 20.0
    alert_cpc_spike_multiplier: float = 2.0

    # ---- GA4 (Phase 3) ----
    ga4_property_id: str | None = None
    ga4_service_account_json: Path | None = None
    ga4_conversion_event: str = "purchase"

    # ---- Shopify (funnel-v3: preorder purchases) ----
    # Both unset (default) => src/shopify/ingest.py is a clean no-op — same graceful
    # degradation pattern as the other optional sources (Sheets/Stripe, Sentry).
    shopify_store_domain: str | None = None       # e.g. "shop.nowaplanet.com"
    shopify_admin_token: SecretStr | None = None  # custom-app Admin API access token
    shopify_api_version: str = "2025-01"
    # Orders numbered below this are excluded from every order figure. Shopify
    # order names are "#1020"-style, and the pre-launch test orders on this store
    # are everything below #1020. A number rather than a date because the order
    # number is the actual identity of the cutoff — a date is only a proxy for it,
    # and would not catch a test order placed after launch. 0 = no filtering.
    orders_min_order_number: int = 0

    # Test/pre-launch orders pollute the funnel: internal test orders placed before
    # the campaign actually launched (order_date < this cutoff) are excluded from
    # every dashboard query that counts/sums shopify_orders. Filtered at QUERY TIME
    # only -- rows are never deleted. Empty string (default) = no filtering, so this
    # is backward compatible for products/environments with no pre-launch test data.
    orders_valid_from: str = ""

    # ---- Funnel v3: config-driven event/conversion definitions ----
    # New preorder funnel (ads -> LP -> GA4 session -> reserve click -> add_to_cart ->
    # begin_checkout -> purchase) + quiz funnel (page_view_lp -> quiz_complete ->
    # lead_submit). Consumed by the new GA4 events ingestion (src/ga4/ingest.py) so it
    # stops hardcoding event names. Existing FSD/Stripe dashboard pages are NOT
    # refactored to use these yet (out of scope for this data-layer change).
    primary_conversion_event: str = "begin_checkout"
    purchase_event: str = "purchase"
    lead_event: str = "lead_submit"
    ga4_event_list: str | list[str] = Field(
        default_factory=lambda: [
            "page_view_lp",
            # cta_click is remapped on-site to cta_click_<cta_type> before it reaches
            # GA4 (verified live: no plain "cta_click" event exists on the property).
            # cta_click_convert = buy-intent CTA; cta_click_scroll = anchor scrolls.
            "cta_click_convert",
            "cta_click_scroll",
            "add_to_cart",
            "begin_checkout",
            "add_payment_info",
            "purchase",
            "lead_submit",
            "quiz_complete",
        ]
    )

    # ---- Anthropic (Phase 4) ----
    anthropic_api_key: SecretStr | None = None
    anthropic_monthly_budget_usd: float = 20.0

    # MMM: monetary value of one deposit in USD; 0.0 = report in deposits-per-$1000 units (D-09)
    deposit_value_usd: float = 0.0

    # ---- Google Sheets (optional — for stripe_payments pull) ----
    google_sheets_spreadsheet_id: str | None = None
    # Simplest setup: reuse the GA4 service account file (share the sheet with its email)
    google_service_account_json_path: str | None = None  # file path to service account JSON
    google_service_account_json: str | None = None       # full JSON string (alternative)
    google_oauth_token_path: str | None = None           # OAuth2 token file path

    # ---- Email leads sheet (Preorder Leads Dashboard) ----
    # Separate spreadsheet from the legacy stripe one above. Unset = clean no-op,
    # matching the Shopify/Sentry graceful-degradation pattern.
    google_sheets_leads_spreadsheet_id: str | None = None
    # Substrings that mark an email as internal/test rather than a real lead. Stored
    # on the row (is_internal) rather than dropped at ingest, so changing this list
    # re-classifies existing rows on the next pull instead of needing a backfill.
    #
    # Matched case-insensitively anywhere in the address, so a bare domain also
    # catches plus-addressing (huyle+1@resonancetech.co) and "nowaplanet" catches
    # any TLD. Verified against a live snapshot: this list flags exactly the 19
    # addresses the sheet itself describes as internal — 8 @resonancetech.co,
    # 3 @nowaplanet, and the 8 personal test accounts — with no real lead caught.
    #
    # "nghia" and "tradanghi" cover one teammate's test series (nghiatran@,
    # tdnghia.sdh221@hcmut.edu.vn, tradanghi1999chung/chuyennganh/try2@gmail.com);
    # "nghia" already subsumes "tdnghia", so that longer form is not listed again.
    # These are name substrings rather than domains, so they would also exclude a
    # real lead whose address contained them; acceptable while the campaigns target
    # US parents, and narrowable via this env var if that ever changes.
    #
    # Another teammate's addresses are matched as "tai@" + "taihoang" rather than a
    # bare "tai" on purpose: "tai" is a substring of ordinary English words that US
    # parents put in handles (mountain, retail, detail, captain, sustainable), and a
    # false positive here is silent — the lead count just reads low with no error.
    # The two narrow forms catch every known address (tai@resonancetech.co,
    # tai@tester.com, contact.taihoang@gmail.com) with no such collision. A new test
    # address in a different shape needs its own pattern added here.
    leads_internal_email_patterns: str = (
        "resonancetech.co,nowaplanet,testingthis.com,example.com,"
        "nghia,tradanghi,tai@,taihoang,tester"
    )

    # ---- Sentry (Phase 5) ----
    sentry_dsn: SecretStr | None = None
    sentry_environment: str = "production"

    # ---- App config ----
    db_path: Path = Path("/data/metrics.db")
    log_level: str = "INFO"
    report_timezone: str = "UTC"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        env_ignore_empty=True,
    )

    @field_validator("telegram_allowed_chat_ids", "telegram_allowed_user_ids", mode="before")
    @classmethod
    def _split_csv(cls, v: object) -> object:
        """Accept comma-separated values from .env (e.g. "123,456") in addition to JSON.

        Also handles pydantic-settings v2 behavior of pre-parsing bare integers via JSON
        (e.g. env value "789" becomes int 789 before reaching this validator).
        """
        if isinstance(v, int):
            return [v]
        if isinstance(v, str):
            stripped = v.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                return v  # let pydantic parse JSON
            return [int(x.strip()) for x in stripped.split(",") if x.strip()]
        return v

    @field_validator("ga4_event_list", mode="before")
    @classmethod
    def _split_event_list_csv(cls, v: object) -> object:
        """Accept comma-separated event names from .env (e.g. "page_view_lp,cta_click")
        in addition to a JSON array, mirroring _split_csv above for chat/user ids."""
        if isinstance(v, str):
            stripped = v.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                return v  # let pydantic parse JSON
            return [x.strip() for x in stripped.split(",") if x.strip()]
        return v


def load_settings() -> Settings:
    """Load settings once at boot. Raises ValidationError immediately on missing required config."""
    return Settings()  # type: ignore[call-arg]
