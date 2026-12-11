"""Boundary checks for the PostgreSQL + Optima Orbit brand tokens.

These tests freeze the exact palette contract from the design spec:
Unfold ramps, dashboard CSS custom properties, brand SVGs and the social
preview dimensions. Failures must be assertions or missing settings keys,
never import or collection errors.
"""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from django.conf import settings

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_CSS = REPO_ROOT / "src/pg_optima/features/dashboard/static/dashboard/app.css"
BRAND_ASSETS_DIR = REPO_ROOT / "src/pg_optima/features/dashboard/static/brand"
SOCIAL_PREVIEW = REPO_ROOT / "docs/assets/brand/social-preview.svg"

PRIMARY_RAMP = {
    "50": "oklch(97.5% 0.0293 245.2)",
    "100": "oklch(95.0% 0.0324 245.2)",
    "200": "oklch(89.9% 0.0385 245.2)",
    "300": "oklch(82.4% 0.0477 245.2)",
    "400": "oklch(72.4% 0.0599 245.2)",
    "500": "oklch(60.8% 0.0740 245.2)",
    "600": "oklch(49.7% 0.0875 245.2)",
    "700": "oklch(42.8% 0.0838 245.2)",
    "800": "oklch(35.8% 0.0802 245.2)",
    "900": "oklch(28.8% 0.0765 245.2)",
    "950": "oklch(21.9% 0.0728 245.2)",
}

BASE_RAMP = {
    "50": "oklch(97.6% 0.0000 89.9)",
    "100": "oklch(95.1% 0.0000 89.9)",
    "200": "oklch(90.2% 0.0000 89.9)",
    "300": "oklch(82.9% 0.0000 89.9)",
    "400": "oklch(73.1% 0.0000 89.9)",
    "500": "oklch(61.8% 0.0000 89.9)",
    "600": "oklch(51.0% 0.0000 89.9)",
    "700": "oklch(43.9% 0.0000 89.9)",
    "800": "oklch(36.7% 0.0000 89.9)",
    "900": "oklch(29.6% 0.0000 89.9)",
    "950": "oklch(22.5% 0.0000 89.9)",
}

EXPECTED_CSS_TOKENS = {
    "--pg-blue": "#336791",
    "--pg-blue-dark": "#0064a5",
    "--pg-blue-light": "#008bb9",
    "--pg-orange": "#d24b03",
    "--pg-orange-light": "#f26522",
    "--pg-grey-dark": "#585858",
    "--pg-grey": "#666666",
    "--pg-grey-light": "#848484",
}

EXPECTED_BRAND_ASSET_COUNT = 6


def _xml_root(path: Path) -> ET.Element:
    return ET.fromstring(path.read_text(encoding="utf-8"))


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def test_unfold_primary_ramp_matches_design() -> None:
    assert settings.UNFOLD["COLORS"]["primary"] == PRIMARY_RAMP


def test_unfold_base_ramp_matches_design() -> None:
    assert settings.UNFOLD["COLORS"]["base"] == BASE_RAMP


def test_dashboard_css_defines_all_brand_tokens() -> None:
    css = DASHBOARD_CSS.read_text(encoding="utf-8")
    for token, expected_value in EXPECTED_CSS_TOKENS.items():
        pattern = rf"{re.escape(token)}\s*:\s*(#[0-9a-fA-F]{{6}})\s*;"
        matches = re.findall(pattern, css)
        assert len(matches) == 1, f"{token} must be defined exactly once"
        assert matches[0].lower() == expected_value


def test_static_brand_svgs_are_well_formed_xml() -> None:
    svg_paths = sorted(BRAND_ASSETS_DIR.glob("*.svg"))
    assert len(svg_paths) == EXPECTED_BRAND_ASSET_COUNT, [path.name for path in svg_paths]
    for path in svg_paths:
        root = _xml_root(path)
        assert _local_name(root.tag) == "svg", path.name


def test_social_preview_svg_is_1280x640() -> None:
    assert SOCIAL_PREVIEW.is_file(), f"missing {SOCIAL_PREVIEW}"
    root = _xml_root(SOCIAL_PREVIEW)
    assert _local_name(root.tag) == "svg"
    assert root.get("width") == "1280"
    assert root.get("height") == "640"
    view_box = root.get("viewBox")
    assert view_box, "viewBox is required"
    dimensions = {float(value) for value in view_box.replace(",", " ").split()}
    assert 1280.0 in dimensions and 640.0 in dimensions, view_box
