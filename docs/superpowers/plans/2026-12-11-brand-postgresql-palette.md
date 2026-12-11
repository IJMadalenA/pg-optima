# Brand PostgreSQL + Optima Orbit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the stock Unfold violet with the PostgreSQL blue/orange palette, add the Optima Orbit logo/slogan and apply both to the local admin and dashboard.

**Architecture:** Unfold drives admin colors and logo slots through `UNFOLD` settings. The dashboard keeps its server-rendered shell and custom CSS, but consumes brand tokens and removes hardcoded violet. Assets are original SVGs served by the existing dashboard static app; README/screenshot copies live under `docs/assets/brand/`.

**Tech Stack:** Django 5.2, django-unfold 0.112.0, plain CSS, SVG, pytest-django, Playwright/browser for screenshots.

---

## File map

- Create: `src/pg_optima/features/dashboard/static/brand/{logo-light,logo-dark,icon-light,icon-dark,logo-mono,favicon}.svg`
- Create: `src/pg_optima/features/dashboard/static/brand/admin.css`
- Create: `docs/assets/brand/{logo-light,logo-dark,icon,social-preview}.svg`
- Create: `docs/assets/brand/social-preview.png` (optional, render from SVG)
- Create: `tests/integration/test_brand_theme.py`
- Modify: `src/pg_optima/config/settings.py`
- Modify: `src/pg_optima/features/dashboard/static/dashboard/app.css`
- Modify: `src/pg_optima/features/dashboard/templates/dashboard/base.html`
- Modify: `README.md`
- Modify: `docs/assets/screenshots/*.png`
- Modify: `.gitignore`

## Task 1: Baseline and RED tests

**Files:**
- Create: `tests/integration/test_brand_theme.py`
- Modify: `.gitignore`

- [ ] **Step 1: Add `.superpowers/` to `.gitignore`**

Append:
```gitignore
# Local brainstorming companion artifacts
.superpowers/
```

- [ ] **Step 2: Write the failing tests**

Create `tests/integration/test_brand_theme.py`:

```python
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


def test_dashboard_css_has_no_unfold_violet() -> None:
    css = Path("src/pg_optima/features/dashboard/static/dashboard/app.css").read_text()
    assert "#7c3aed" not in css.lower()


def test_dashboard_css_uses_brand_tokens() -> None:
    css = Path("src/pg_optima/features/dashboard/static/dashboard/app.css").read_text()
    assert "--pg-blue: #336791" in css
    assert "--pg-orange: #d24b03" in css.lower()
    assert "var(--pg-blue)" in css
```

- [ ] **Step 3: Run RED**

```bash
uv run pytest tests/integration/test_brand_theme.py -q
```
Expected: failures for missing assets/settings/CSS tokens; no collection error.

- [ ] **Step 4: Commit**

```bash
git add .gitignore tests/integration/test_brand_theme.py
git commit -m "test: define postgresql brand theme contract"
```

## Task 2: Create the SVG brand assets

**Files:**
- Create the six files under `src/pg_optima/features/dashboard/static/brand/`.
- Create `src/pg_optima/features/dashboard/static/brand/admin.css`.

- [ ] **Step 1: Create the symbol**

`icon-light.svg`:
```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="pg-optima">
  <rect width="64" height="64" rx="15" fill="#336791"/>
  <circle cx="32" cy="32" r="15" fill="none" stroke="#FFFFFF" stroke-width="4"/>
  <circle cx="32" cy="32" r="5" fill="#F26522"/>
  <path d="M32 17V10M47 32H54M32 47V54M17 32H10" stroke="#008BB9" stroke-width="4" stroke-linecap="round"/>
  <path d="M42 22L31 31" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
  <path d="M22 42L33 33" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
</svg>
```

`icon-dark.svg`: same geometry, but `rect fill="#0064A5"`; keep the white ring/blades and orange core.

`favicon.svg`: simplified for 16 px:
```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="pg-optima">
  <rect width="64" height="64" rx="15" fill="#336791"/>
  <circle cx="32" cy="32" r="16" fill="none" stroke="#FFFFFF" stroke-width="6"/>
  <circle cx="32" cy="32" r="7" fill="#F26522"/>
</svg>
```

`logo-mono.svg`:
```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 64" role="img" aria-label="pg-optima — deterministic SQL audit">
  <circle cx="32" cy="32" r="15" fill="none" stroke="#FFFFFF" stroke-width="4"/>
  <circle cx="32" cy="32" r="5" fill="#FFFFFF"/>
  <text x="80" y="35" font-family="ui-sans-serif, system-ui, sans-serif" font-size="28" font-weight="800" fill="#FFFFFF">pg-optima</text>
  <text x="82" y="51" font-family="ui-sans-serif, system-ui, sans-serif" font-size="8" letter-spacing="1.6" fill="#FFFFFF">DETERMINISTIC SQL AUDIT</text>
</svg>
```

`logo-light.svg`:
```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 64" role="img" aria-label="pg-optima — deterministic SQL audit">
  <rect width="64" height="64" rx="15" fill="#336791"/>
  <circle cx="32" cy="32" r="15" fill="none" stroke="#FFFFFF" stroke-width="4"/>
  <circle cx="32" cy="32" r="5" fill="#F26522"/>
  <path d="M32 17V10M47 32H54M32 47V54M17 32H10" stroke="#008BB9" stroke-width="4" stroke-linecap="round"/>
  <path d="M42 22L31 31" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
  <path d="M22 42L33 33" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
  <text x="80" y="34" font-family="ui-sans-serif, system-ui, sans-serif" font-size="30" font-weight="800" fill="#585858">pg<tspan fill="#D24B03">-</tspan>optima</text>
  <text x="82" y="52" font-family="ui-sans-serif, system-ui, sans-serif" font-size="8" letter-spacing="1.7" fill="#848484">DETERMINISTIC SQL AUDIT</text>
</svg>
```

`logo-dark.svg`: same as light, but wordmark `fill="#F5F5F5"` and slogan `fill="#D4D4D4"`.

`admin.css`:
```css
:root {
  --pg-blue: #336791;
  --pg-blue-dark: #0064a5;
  --pg-blue-light: #008bb9;
  --pg-orange: #d24b03;
  --pg-orange-light: #f26522;
  --pg-grey-dark: #585858;
  --pg-grey: #666666;
  --pg-grey-light: #848484;
}

#nav-sidebar {
  background-color: var(--pg-grey-dark);
}
```

- [ ] **Step 2: Verify assets are valid**

```bash
python3 - <<'PY'
from pathlib import Path
for path in sorted(Path("src/pg_optima/features/dashboard/static/brand").glob("*.svg")):
    text = path.read_text()
    assert text.startswith("<svg"), path
    assert "</svg>" in text, path
    print(path.name, "ok")
PY
```

- [ ] **Step 3: Commit**

```bash
git add src/pg_optima/features/dashboard/static/brand
git commit -m "feat: add optima orbit brand assets"
```

## Task 3: Configure Unfold

**Files:**
- Modify: `src/pg_optima/config/settings.py`
- Test: `tests/integration/test_brand_theme.py`

- [ ] **Step 1: Add the static import and settings**

At the top:
```python
from django.templatetags.static import static
```

Inside `UNFOLD`, add:
```python
    "SITE_LOGO": {
        "light": lambda request: static("brand/logo-light.svg"),
        "dark": lambda request: static("brand/logo-dark.svg"),
    },
    "SITE_ICON": {
        "light": lambda request: static("brand/icon-light.svg"),
        "dark": lambda request: static("brand/icon-dark.svg"),
    },
    "SITE_FAVICONS": [
        {
            "rel": "icon",
            "sizes": "32x32",
            "type": "image/svg+xml",
            "href": lambda request: static("brand/favicon.svg"),
        }
    ],
    "STYLES": [lambda request: static("brand/admin.css")],
    "COLORS": {
        "primary": {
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
        },
        "base": {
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
        },
    },
```

- [ ] **Step 2: Run tests**

```bash
uv run pytest tests/integration/test_brand_theme.py -q
```
Expected: asset and settings tests PASS; CSS tests still RED until Task 4.

- [ ] **Step 3: Commit**

```bash
git add src/pg_optima/config/settings.py
git commit -m "feat: apply postgresql palette to unfold"
```

## Task 4: Apply tokens to the dashboard

**Files:**
- Modify: `src/pg_optima/features/dashboard/static/dashboard/app.css`
- Modify: `src/pg_optima/features/dashboard/templates/dashboard/base.html`
- Test: `tests/integration/test_brand_theme.py`

- [ ] **Step 1: Add tokens and replace violet**

At the top of `app.css`:
```css
:root {
    --pg-blue: #336791;
    --pg-blue-dark: #0064a5;
    --pg-blue-light: #008bb9;
    --pg-orange: #d24b03;
    --pg-orange-light: #f26522;
    --pg-grey-dark: #585858;
    --pg-grey: #666666;
    --pg-grey-light: #848484;
}
```

Replace:
- `.dashboard-form button { background: #7c3aed; }` with `background: var(--pg-blue);`
- `.schema-tables a.selected { border-color: #7c3aed; color: #7c3aed; }` with both `var(--pg-blue)`.
- Add:
```css
a:focus-visible,
button:focus-visible,
input:focus-visible,
select:focus-visible,
textarea:focus-visible {
    outline: 2px solid var(--pg-orange-light);
    outline-offset: 2px;
}
```

- [ ] **Step 2: Point the dashboard stylesheet at the brand version**

In `base.html`:
```django
<link rel="stylesheet" href="{% static 'dashboard/app.css' %}?v=20261211-brand">
```

- [ ] **Step 3: Run tests**

```bash
uv run pytest tests/integration/test_brand_theme.py tests/integration/test_dashboard_views.py -q
```
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add src/pg_optima/features/dashboard/static/dashboard/app.css src/pg_optima/features/dashboard/templates/dashboard/base.html
git commit -m "feat: apply brand tokens to dashboard"
```

## Task 5: README, docs assets and screenshots

**Files:**
- Create: `docs/assets/brand/logo-light.svg`, `logo-dark.svg`, `icon.svg`, `social-preview.svg`
- Modify: `README.md`
- Modify: `docs/assets/screenshots/*.png`

- [ ] **Step 1: Copy the brand assets to docs**

```bash
mkdir -p docs/assets/brand
cp src/pg_optima/features/dashboard/static/brand/logo-light.svg docs/assets/brand/logo-light.svg
cp src/pg_optima/features/dashboard/static/brand/logo-dark.svg docs/assets/brand/logo-dark.svg
cp src/pg_optima/features/dashboard/static/brand/icon-light.svg docs/assets/brand/icon.svg
```

Create `docs/assets/brand/social-preview.svg` at 1280×640 with `#F4F5F7` background,
the icon at 180 px, the wordmark and the slogan. Keep it text-safe and original.

- [ ] **Step 2: Update README hero**

Replace the current hero image with `docs/assets/brand/logo-dark.svg` on a dark band, or
`logo-light.svg` on the existing light hero. Add one sentence:

> Identidad visual inspirada en PostgreSQL: azul para precisión, naranja para el foco y
> grises para la estructura.

Keep the existing screenshots section and alt text.

- [ ] **Step 3: Refresh screenshots with the rebuilt app**

```bash
docker compose up -d --build app
```
Log in as `demo`, capture `/admin/`, `/dashboard/`, runs, detail, errors, schema and
settings at 1280–1400 px. Save over `docs/assets/screenshots/`. Do not commit credentials.

- [ ] **Step 4: Verify README images**

```bash
python3 - <<'PY'
from pathlib import Path
import re
text = Path("README.md").read_text()
for src in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text):
    if src.startswith("http"):
        continue
    assert Path(src).exists(), src
print("readme images ok")
PY
```

- [ ] **Step 5: Commit**

```bash
git add README.md docs/assets
git commit -m "docs: refresh brand assets and screenshots"
```

## Task 6: Verification

- [ ] **Step 1: Full suite and static checks**

```bash
uv run python -m pytest -q --cov=pg_optima --cov-fail-under=90
uv run ruff check .
uv run ruff format --check src tests
uv run ty check
uv run prek run --all-files
uvx --offline bandit -r src
uv run python manage.py makemigrations --check --dry-run
```

- [ ] **Step 2: Live pages**

With the stack healthy:
- `/admin/` and `/admin/auth/user/` render the new logo/palette.
- `/dashboard/` uses blue buttons, grey sidebar, orange focus; no violet.
- Anonymous `/dashboard/` → 302 login.
- Favicon returns 200 `image/svg+xml`.
- No `sk-`, DSN or credentials in HTML/logs.

- [ ] **Step 3: Final commit**

```bash
git add -A
git commit -m "chore: verify postgresql brand rollout"
```
