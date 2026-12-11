# Brand PostgreSQL + Optima Orbit — Design

**Status:** Approved by the user on 2026-12-11.
**Scope:** local admin/dashboard, brand assets, README and screenshots. No API, sandbox or orchestrator changes.

## 1. Context

`pg-optima` currently uses the stock django-unfold violet. The product is a deterministic
PostgreSQL SQL audit engine; the visual identity should read as PostgreSQL-adjacent,
precise and friendly, not as a generic Django admin.

The user selected the PostgreSQL palette and logo C (Optima Orbit) with logo A's slogan
`deterministic SQL audit`.

## 2. Decisions

- Blue is the main color. Orange is an accent only: logo, focus rings and small highlights.
  It never replaces semantic warning.
- Greys provide structure: sidebar, borders, secondary text and surfaces.
- The logo is an original orbit/aperture mark, not the PostgreSQL elephant and not a
  PostgreSQL trademark.
- Deliverable assets are SVG so they scale from favicon to README. No AI raster is used
  for the production logo; an image model would only be a moodboard.
- The slogan remains English: `deterministic SQL audit`.
- The admin and dashboard share the same tokens. No SPA, no new dependency, no CDN.

## 3. Palette

| Role | Hex | Use |
| :--- | :--- | :--- |
| Blue dark | `#0064A5` | hover, active, dark-mode primary |
| Blue base | `#336791` | primary buttons, links, active nav |
| Blue light | `#008BB9` | focus, charts, secondary data |
| Grey dark | `#585858` | sidebar, strong secondary text |
| Grey base | `#666666` | body secondary text |
| Grey light | `#848484` | captions, borders at low emphasis |
| Orange dark | `#CC3B03` | pressed orange accent |
| Orange base | `#D24B03` | logo dash, small accent |
| Orange light | `#F26522` | logo core, focus highlight |

Surfaces: canvas `#F4F5F7`, surface `#FFFFFF`, border `#E1E3E6`.
Dark mode: canvas `#1F1F1F`, surface `#2A2A2A`, sidebar `#2E2E2E`, text `#F5F5F5`.

Semantic status colors remain conventional: success `#15803D`, warning `#B45309`,
danger `#B91C1C`, info `#0064A5`. Orange is not a status color.

### Unfold ramps

`UNFOLD["COLORS"]["primary"]` (base `#336791`):

```python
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
}
```

`UNFOLD["COLORS"]["base"]` (neutral `#666666`):

```python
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
}
```

## 4. Logo

Optima Orbit: rounded-square app icon, blue `#336791` field, white orbit ring, orange
`#F26522` core, blue `#008BB9` cardinal ticks and two white blades. The small favicon
variant drops the blades and ticks to remain legible at 16 px.

Lockup: mark + `pg-optima` wordmark (`pg` blue, hyphen orange, `optima` grey) + uppercase
slogan `deterministic SQL audit`.

Variants:
- horizontal light: grey wordmark for light surfaces;
- horizontal dark: white/light wordmark for dark surfaces;
- symbol light/dark;
- mono (white / grey) for one-color contexts;
- favicon 32×32 SVG.

Minimum sizes: symbol 16 px; horizontal 120 px wide. Clear space = half the mark width.

## 5. Integration

- `src/pg_optima/config/settings.py`: add `UNFOLD["COLORS"]`, `SITE_LOGO`, `SITE_ICON`,
  `SITE_FAVICONS`; use `django.templatetags.static.static` for callbacks.
- `src/pg_optima/features/dashboard/static/dashboard/app.css`: define `--pg-*` custom
  properties; replace every `#7c3aed` with the primary token; add visible focus using
  orange; keep semantic status colors.
- `dashboard/base.html`: keep the existing nav; load the brand stylesheet cache-busted.
- No admin template fork unless Unfold cannot render the logo from `SITE_LOGO`.
- Assets live in `src/pg_optima/features/dashboard/static/brand/`; README copies live in
  `docs/assets/brand/`.

## 6. Assets and documentation

- `src/pg_optima/features/dashboard/static/brand/logo-light.svg`, `logo-dark.svg`,
  `icon-light.svg`, `icon-dark.svg`, `favicon.svg`, `logo-mono.svg`.
- `docs/assets/brand/logo-light.svg`, `logo-dark.svg`, `icon.svg`,
  `social-preview.svg` and a 1280×640 PNG if rendering is available.
- README hero uses the new logo and a short brand line; existing screenshots are refreshed.
- GitHub social preview: generate the asset; upload is manual if the API does not support it.

## 7. Accessibility

- Primary text/background pairs meet WCAG AA: blue on white, white on blue, grey on canvas.
- Orange is never the only signal; labels and text accompany status color.
- Focus visible on links, buttons and inputs.
- Logo images have empty alt when decorative, descriptive alt in README.

## 8. Verification

- Tests for static asset 200, `UNFOLD` logo callbacks, palette keys, absence of `#7c3aed`
  in dashboard CSS/templates, and admin/dashboard pages 200 for staff.
- Screenshots at 1280–1400 px with demo data; no secrets.
- Full suite + coverage ≥90; ruff, ty, prek, bandit; migrations unchanged.

## 9. Non-goals

- No changes to domain logic, API contracts, sandbox, LLM, auth model or deployment.
- No custom Tailwind build; use Unfold `COLORS` and plain CSS.
- No multilingual brand tagline in this iteration.

## 10. Acceptance

- Admin and dashboard visibly use the PostgreSQL palette, not violet.
- Logo and favicon render in light and dark mode, at 16 px and in README.
- All tests and static checks pass; screenshots and README are current.
