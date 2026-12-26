from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from flask import current_app
from sqlalchemy import select

from ..cms.legal_review import pending_legal_review
from ..cms.routing import OVERRIDABLE_PATHS
from ..cms.settings_registry import AI_TRAINING_CRAWLERS, SOCIAL_PLATFORMS, training_crawler_key
from ..extensions import db
from ..models import MediaAsset, Page, SiteSetting
from ..utils.validation import is_https_url
from .admin.announcement_admin import public_announcements
from .branding_service import public_branding
from .navigation_service import hidden_prefixes, is_hidden_destination, public_navigation
from .serializers import iso
from .settings_service import get_values


def _media_image(asset_id: Any, preset: str = "responsive") -> dict[str, Any] | None:
    if not isinstance(asset_id, int):
        return None
    asset = db.session.get(MediaAsset, asset_id)
    if asset is None or asset.visibility != "public" or asset.status == "archived":
        return None
    return asset.as_image(preset)


def _display_currencies() -> list[str]:
    from .commerce.catalogue import display_currencies

    return display_currencies()


def usd_estimate(v: dict[str, Any]) -> dict[str, Any] | None:
    """The display-only KES→USD rate, or None (then the site shows KES only).

    Only when the setting is on, the rate is valid and KES is the primary currency."""
    from ..cms.settings_registry import parse_exchange_rate
    from ..commerce.currency_policy import primary_currency

    # Only for a KES-first shop: with USD prices there is nothing to estimate.
    if not v.get("shop.usd_estimate") or primary_currency() != "KES":
        return None
    rate = parse_exchange_rate(v.get("shop.usd_rate"))
    if rate is None:
        return None
    record = db.session.get(SiteSetting, "shop.usd_rate")
    return {
        "from": "KES",
        "to": "USD",
        "kes_per_usd": format(rate, "f"),
        "updated_at": iso(record.updated_at) if record else None,
    }


def overridden_builtin_paths() -> list[str]:
    """Built-in pages currently replaced by a published CMS page."""
    live = db.session.scalars(
        select(Page.published_path).where(
            Page.status == "published", Page.published_path.in_(OVERRIDABLE_PATHS)
        )
    )
    return sorted(live)


def _policy_page(path: str | None) -> dict[str, str] | None:
    """A trust page (editorial / corrections policy) only while it is a published CMS page:
    nothing is linked or claimed until the policy itself exists."""
    if not path or not path.startswith("/"):
        return None
    page = db.session.scalar(
        select(Page).where(Page.status == "published", Page.published_path == path)
    )
    if page is None or pending_legal_review((page.published_snapshot or {}).get("sections")):
        return None  # nothing is claimed while the policy is pending legal review
    snap = (page.published_snapshot or {}).get("page") or {}
    return {"path": path, "title": snap.get("title") or page.title}


def _privacy(v: dict[str, Any]) -> dict[str, Any]:
    """Cookie settings: the categories come from the application (only technologies the
    site actually uses are listed), the wording from Settings › Footer › Privacy choices."""
    cfg = current_app.config
    statistics = cfg.get("ANALYTICS_TRACKING") == "enabled"
    categories = [
        {
            "key": "necessary",
            "label": v["privacy.necessary_label"],
            "description": v["privacy.necessary_description"],
            "required": True,
        }
    ]
    if statistics:
        categories.append(
            {
                "key": "statistics",
                "label": v["privacy.statistics_label"],
                "description": v["privacy.statistics_description"],
                "required": False,
            }
        )
    return {
        # "objection" (no banner; switch off any time) or "consent" (ask first).
        "statistics_mode": cfg.get("PRIVACY_STATISTICS_MODE", "consent"),
        "version": v["privacy.consent_version"],
        "settings_label": v["privacy.settings_label"],
        "intro": v["privacy.panel_intro"],
        "notice": v["privacy.notice_text"],
        "policy_path": v["privacy.policy_path"],
        "categories": categories,
    }


def get_site_settings() -> dict[str, Any]:
    """Public site settings (Batch 01 shape plus CMS branding, SEO, footer and navigation)."""
    v = get_values()
    label = v["community.linkedin_followers_label"]
    contact = v["contact.email"] or None
    social = [
        {"platform": p, "label": name, "url": v[f"social.{p}"]}
        for p, name in SOCIAL_PLATFORMS.items()
        if v.get(f"social.{p}") and is_https_url(v[f"social.{p}"])
    ]
    return {
        "name": v["site.name"],
        "short_name": v["site.short_name"],
        "tagline": v["site.tagline"],
        "description": v["site.description"],
        "mission": v["site.mission"],
        "community": {
            "linkedin_followers_label": label,
            "linkedin_followers_text": (
                f"more than {label.rstrip('+')} people who follow {v['site.name']} on LinkedIn"
            ),
        },
        "newsletter": _newsletter(),
        "contact": {
            "email": contact,
            "partnerships_email": v["contact.partnerships_email"] or contact,
        },
        "social_links": social,
        "media_kit_url": v["partnerships.media_kit_url"]
        if is_https_url(v["partnerships.media_kit_url"] or "")
        else None,
        "branding": public_branding(v),
        "seo": {
            "default_title": v["seo.default_title"],
            "default_description": v["seo.default_description"],
            "default_og_image": v["seo.default_og_image"],
            "organization_schema": v["seo.organization_schema"] is not False,
            "website_schema": v["seo.website_schema"] is not False,
            "organization_logo": _media_image(v["seo.organization_logo_media_id"]),
            "allow_indexing": v["seo.allow_indexing"] is not False,
            "canonical_site_url": v["seo.canonical_site_url"] or None,
            # Rendered once as <meta name="p:domain_verify"> in every prerendered page.
            "pinterest_verification": v["seo.pinterest_verification"] or None,
            # robots.txt: training crawlers not approved in Admin › Settings › Technical.
            "blocked_training_crawlers": [
                token
                for token, _who, _what in AI_TRAINING_CRAWLERS
                if v.get(training_crawler_key(token)) is not True
            ],
        },
        "trust": {
            "editorial_policy": _policy_page(v["trust.editorial_policy_path"]),
            "corrections_policy": _policy_page(v["trust.corrections_policy_path"]),
        },
        "header": {
            "cta": {"label": v["header.cta_label"], "href": v["header.cta_url"]}
            if v["header.show_cta"]
            and v["header.cta_label"]
            and v["header.cta_url"]
            and not is_hidden_destination(v["header.cta_url"], hidden_prefixes())
            else None,
        },
        # Areas switched on in Settings › Website sections (off: left out of menus, the
        # header and promotions; their pages stay reachable).
        "features": {
            "shop": v.get("visibility.shop_public") is True,
            "courses": v.get("visibility.courses_public") is True,
        },
        "footer": {
            "text": v["footer.text"],
            "show_newsletter_link": v["footer.show_newsletter_link"] is not False,
            "newsletter_label": v["footer.newsletter_label"],
            "show_contact": bool(v["footer.show_contact"]) and bool(contact),
            "show_social": v["footer.show_social"] is not False,
            "copyright": v["footer.copyright"],
            "promo": {
                "text": v["footer.promo_text"],
                "cta": {"label": v["footer.promo_cta_label"], "href": v["footer.promo_cta_url"]}
                if v["footer.promo_cta_label"] and v["footer.promo_cta_url"]
                else None,
            }
            if v["footer.promo_text"]
            else None,
        },
        "shop": {
            "title": v["shop.title"],
            "intro": v["shop.intro"],
            "notice": v["shop.notice"],
            "display_currencies": _display_currencies(),
            "primary_currency": _display_currencies()[0],
            # Approximate USD amounts next to KES prices (display only; never charged).
            "usd_estimate": usd_estimate(v),
            "guest_checkout": bool(v["shop.guest_checkout"]),
            # False while no payment provider is set up (Paystack isn't connected yet): the
            # shop shows products but offers no buy buttons, so nobody starts a payment that
            # can't be taken. Opens by itself once checkout is configured.
            "purchases_open": _purchases_open(),
        },
        "privacy": _privacy(v),
        "navigation": public_navigation(),
        "announcements": public_announcements(),
        # Optional label shown before every announcement (Admin › Announcements); "" is none.
        "announcement_label": v.get("announcements.label") or None,
        # Lets the browser hydrate time-limited content exactly as it was rendered.
        "generated_at": iso(datetime.now(UTC)),
        "cms_overrides": overridden_builtin_paths(),
    }


def _purchases_open() -> bool:
    from ..payments.config import effective_mode

    return effective_mode() != "disabled"


def _newsletter() -> dict:
    """Signup is open only when the "sign-ups open" setting is on and the current signup
    mode is ready (double opt-in: delivery configured; collection-only: consent wording)."""
    from .newsletter.config import public_status

    status = public_status()
    return {
        "name": status["name"],
        "tagline": status["tagline"],
        "cadence": "daily",
        "is_open": status["signup_open"],
        "signup_mode": status["signup_mode"],
        "confirmation_email": status["confirmation_email"],
        "consent_text": status["consent_text"],
        "consent_version": status["consent_version"],
        "preferences": status["preferences"],
        "default_preferences": status["default_preferences"],
    }
