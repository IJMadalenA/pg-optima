"""Acceptance tests for the PostgreSQL + Optima Orbit brand theme.

These tests freeze the observable brand contract: static assets are
discoverable, Unfold receives the PostgreSQL palette and logo callbacks, and
the dashboard stylesheet no longer uses the stock Unfold violet.

The asset and settings assertions pass once Tasks 2 and 3 land; the CSS
assertions stay RED until Task 4. Failures must be assertions or missing
settings keys, never import or collection errors.
"""

from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders

BRAND_ASSETS = [
    "brand/logo-light.svg",
    "brand/logo-dark.svg",
    "brand/icon-light.svg",
    "brand/icon-dark.svg",
    "brand/logo-mono.svg",
    "brand/favicon.svg",
    "brand/admin.css",
]


def test_brand_assets_are_discoverable() -> None:
    for asset in BRAND_ASSETS:
        assert finders.find(asset) is not None, asset


def test_unfold_uses_postgres_primary_and_grey_base() -> None:
    colors = settings.UNFOLD["COLORS"]
    assert colors["primary"]["600"] == "oklch(49.7% 0.0875 245.2)"
    assert colors["base"]["600"] == "oklch(51.0% 0.0000 89.9)"


def test_unfold_has_brand_logo_and_favicon() -> None:
    unfold = settings.UNFOLD
    assert "SITE_LOGO" in unfold
    assert "SITE_ICON" in unfold
    assert "SITE_FAVICONS" in unfold
    favicon_href = unfold["SITE_FAVICONS"][0]["href"](None)
    assert "brand/favicon.svg" in favicon_href


def test_unfold_styles_load_brand_stylesheet() -> None:
    styles = settings.UNFOLD["STYLES"]
    assert any("brand/admin.css" in style(None) for style in styles)


def test_dashboard_css_has_no_unfold_violet() -> None:
    css = Path("src/pg_optima/features/dashboard/static/dashboard/app.css").read_text()
    assert "#7c3aed" not in css.lower()


def test_dashboard_css_uses_brand_tokens() -> None:
    css = Path("src/pg_optima/features/dashboard/static/dashboard/app.css").read_text()
    assert "--pg-blue: #336791" in css
    assert "--pg-orange: #d24b03" in css.lower()
    assert "var(--pg-blue)" in css
