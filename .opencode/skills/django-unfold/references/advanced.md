# Advanced Reference — Custom Pages, Sites, Changelist, Command Palette, Multi-Language

> **Related files:** `references/configuration.md` (full UNFOLD dict context),
> `references/theming.md` (sidebar navigation needing manual custom page entries),
> `references/dashboard-components.md` (custom pages using same component system)

---

## 1. Custom Pages

Create class-based views with Unfold styling.

### View Definition

```python
from django.urls import path
from django.views.generic import TemplateView
from unfold.admin import ModelAdmin
from unfold.views import UnfoldModelAdminViewMixin

class MyCustomView(UnfoldModelAdminViewMixin, TemplateView):
    title = "Custom Page Title"
    permission_required = ()  # tuple of permissions
    template_name = "myapp/custom_page.html"


@admin.register(MyModel)
class MyModelAdmin(ModelAdmin):
    def get_urls(self):
        custom_view = self.admin_site.admin_view(
            MyCustomView.as_view(model_admin=self)  # model_admin kwarg is required
        )
        return super().get_urls() + [
            path("custom-url/", custom_view, name="custom_name"),
        ]
```

### Template

```django
{% extends "unfold/layouts/base.html" %}
{% load i18n unfold %}

{% block content %}
    {% tab_list "my_tab_key" %}
    <h1>{% trans "Custom page" %}</h1>
{% endblock %}
```

Extending `unfold/layouts/base.html` gives the full Unfold chrome (header,
sidebar). `title` and `permission_required` on the view are required.

### Add to Sidebar Navigation

Custom pages are NOT added to sidebar automatically. Add manually:

```python
UNFOLD = {
    "SIDEBAR": {
        "navigation": [
            {
                "title": _("Custom"),
                "items": [
                    {
                        "title": _("My Custom Page"),
                        "icon": "settings",
                        "link": reverse_lazy("admin:custom_name"),
                    },
                ],
            },
        ],
    },
}
```

---

## 2. Custom Sites

Run multiple admin sites with Unfold.

Always subclass `unfold.sites.UnfoldAdminSite` — with the plain Django
`AdminSite` you get `NoReverseMatch` errors because Unfold's extra URL
patterns are missing:

```python
# admin_sites.py
from unfold.admin import ModelAdmin
from unfold.sites import UnfoldAdminSite

class CustomAdminSite(UnfoldAdminSite):
    site_header = "Custom Site"

custom_admin_site = CustomAdminSite(name="custom_admin")


@admin.register(MyModel, site=custom_admin_site)
class MyModelAdmin(ModelAdmin):
    pass
```

```python
# urls.py
from .admin_sites import custom_admin_site

urlpatterns = [
    path("custom-admin/", custom_admin_site.urls),
]
```

To replace the **default** admin site instead (custom `AdminConfig` with
`default_site = CustomAdminSite`), subclass `unfold.apps.BasicAppConfig` for
your config: the default `"unfold"` app config replaces `admin.site` with an
`UnfoldAdminSite` in `ready()`, which would fight your own `default_site`.

---

## 3. Sortable Changelist

Enable drag-and-drop reordering on the changelist.

### Model Setup

```python
from django.db import models

class Slide(models.Model):
    title = models.CharField(max_length=100)
    sort = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort"]
```

### Admin Setup

```python
from unfold.admin import ModelAdmin

class SlideAdmin(ModelAdmin):
    ordering_field = "sort"          # model field used for drag-and-drop ordering
    hide_ordering_field = True       # hide it from list_display (default: False)
```

Requirements: the ordering field must be a `PositiveIntegerField`
(recommended `db_index=True`) and must be part of `Meta.ordering` or the
queryset ordering. Limitation: reordering only works among records on the
current changelist page — save before paginating away.

---

## 4. Command Palette

Unfold includes a command palette (Cmd+K / Ctrl+K) for quick navigation and search across models.

The palette is always available (sidebar search box is separate,
`SIDEBAR.show_search`). By default it searches app/model names only.
Configure data search via `UNFOLD["COMMAND"]` (see
`references/configuration.md`): `search_models` accepts `True` (all models —
expensive, each searched model needs `search_fields` on its admin), a list
of `"app.model"` strings, or a dotted callback `fn(request) -> ["app.model"]`.
`search_callback` injects custom results (`unfold.dataclasses.SearchResult`);
check permissions manually inside it. `show_history` stores queries in
browser localStorage.

### Keyboard Shortcuts

All shortcuts are ignored while typing in an input/textarea:

| Keys | Action |
|------|--------|
| `Cmd/Ctrl + K` | Open command palette |
| `Shift + ?` | Toggle shortcuts help panel |
| `/` | Focus changelist search |
| `[` | Toggle sidebar |
| `f` | Toggle filters |
| `c` | Click "Add" link |
| `Cmd/Ctrl + E` | Switch light/dark theme (unless `THEME` forced) |

---

## 5. Multi-Language

### Language Switcher

Enable the language switcher in the admin header with
`UNFOLD = {"SHOW_LANGUAGES": True}`. Project setup (Django side):

```python
MIDDLEWARE = ["django.middleware.locale.LocaleMiddleware"]
LANGUAGE_CODE = "en"
USE_I18N = True
LANGUAGES = (("de", _("German")), ("en", _("English")))
```

### Internationalized URLs

The `i18n/` include must sit **outside** `i18n_patterns`:

```python
# urls.py
from django.conf.urls.i18n import i18n_patterns
from django.urls import include, path

urlpatterns = [
    path("i18n/", include("django.conf.urls.i18n")),
] + i18n_patterns(
    path("admin/", admin.site.urls),
)
```

### Overriding the Language List

By default Unfold mirrors your Django `LANGUAGES` setting. Override the
selector contents (subset, order, custom names) or the submit action via
`UNFOLD["LANGUAGES"]`; `navigation` may also be a dotted callback:

```python
UNFOLD = {
    "LANGUAGES": {
        "navigation": [
            {
                "bidi": False,
                "code": "de",
                "name": "German",
                "name_local": "Deutsch",
                "name_translated": "German",
            },
        ],
        # "navigation": "myapp.utils.languages_callback",
        "action": reverse_lazy("custom_form_submit"),
    },
}
```

(The old `EXTENSIONS.modeltranslation.flags` config is gone since the
modeltranslation integration was deprecated in 0.102.0 — see
`references/integrations.md` §7.)

### Translatable Strings

Use Django's `gettext_lazy` for settings:

```python
from django.utils.translation import gettext_lazy as _

UNFOLD = {
    "SITE_TITLE": _("My Admin"),
    "SIDEBAR": {
        "navigation": [
            {
                "title": _("Dashboard"),
                "items": [
                    {"title": _("Orders"), "link": reverse_lazy("admin:shop_order_changelist")},
                ],
            },
        ],
    },
}
```

---

## 6. Paginator

### Infinite Paginator

For very large datasets:

Set it per ModelAdmin (there is no global `UNFOLD` paginator setting):
`InfinitePaginator` skips the expensive `COUNT()` query and shows only
Previous/Next navigation:

```python
# admin.py
from unfold.paginator import InfinitePaginator

class LargeDatasetAdmin(ModelAdmin):
    paginator = InfinitePaginator
    show_full_result_count = False  # required/recommended with infinite paginator
```

---

## 7. Development / Contributing

### Starting the Testing Server

The Unfold repository has a testing server at `tests/server` (`uv` resolves dependencies automatically):

```bash
cd tests/server
uv run -- python manage.py runserver        # http://localhost:8000
uv run -- python manage.py createsuperuser  # needed once to log in
```

### Running Tests

From the repository root (tests live in `tests/`):

```bash
uv run -- pytest .
```

### Compiling Tailwind (for Unfold source development)

Unfold uses the standalone `tailwindcss` CLI binary (no npm scripts in the repo —
there is no `package.json`). Install it (e.g. `brew install tailwindcss` on macOS,
or download the prebuilt binary from the Tailwind CSS release page), then:

```bash
tailwindcss -i src/unfold/styles.css -o src/unfold/static/unfold/css/styles.css --minify --watch
```

Recompile whenever you change `src/unfold/styles.css` or class usage. Some widgets
(datepickers, calendars, selectors) are styled only here, not via template overrides.

### Pre-commit

```bash
pip install pre-commit
pre-commit install
pre-commit install --hook-type commit-msg
pre-commit run --all-files
```

---

## Common Mistakes

- **Custom page returns 404** → URL not registered in `get_urls()` or wrong path
- **Custom page not styled** → template must extend `unfold/layouts/base.html`, not Django's default
- **Custom admin site crashes with NoReverseMatch** → subclass `unfold.sites.UnfoldAdminSite`, not `django.contrib.admin.AdminSite`
- **Sortable changelist not working** → set `ordering_field` on ModelAdmin; field must be in `Meta.ordering`/queryset ordering
- **Command palette finds no objects** → data search needs `COMMAND.search_models` enabled and `search_fields` on the model admins
- **Language switcher not appearing** → `SHOW_LANGUAGES = True` in `UNFOLD`, plus `USE_I18N = True` and `LocaleMiddleware` in MIDDLEWARE
