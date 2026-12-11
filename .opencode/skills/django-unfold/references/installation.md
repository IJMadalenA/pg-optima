# Installation & Setup Reference

> **Related files:** `../SKILL.md` (global rules), `references/configuration.md` (full UNFOLD dict),
> `references/theming.md` (sidebar/colors after setup)

## 1. Install the Package

```bash
pip install django-unfold
# or
uv add django-unfold
# or
poetry add django-unfold
```

Pin exact version to match this skill: `pip install django-unfold==0.112.0`.

## 2. INSTALLED_APPS (order critical)

```python
INSTALLED_APPS = [
    "unfold",                           # MUST BE FIRST
    "unfold.contrib.filters",           # optional: advanced filter types
    "unfold.contrib.forms",             # optional: WYSIWYG, Array widgets, crispy
    "unfold.contrib.inlines",           # optional: nonrelated inlines
    "unfold.contrib.import_export",     # optional: django-import-export
    "unfold.contrib.simple_history",    # optional: django-simple-history
    "unfold.contrib.guardian",          # optional: django-guardian
    "unfold.contrib.constance",         # optional: django-constance
    "unfold.contrib.location_field",    # optional: django-location-field
    "unfold.contrib.hijack",            # optional: django-hijack (before "hijack")
    "unfold.contrib.reversion",         # optional: django-reversion (before "reversion")
    "unfold.contrib.reversion_compare", # optional: django-reversion-compare (before "reversion_compare")
    "django.contrib.admin",             # AFTER unfold
    "django.contrib.auth",
    "django.contrib.contenttypes",
    # ... your apps
]
```

## 3. URLs — no changes needed

```python
# urls.py — default Django admin URLs work unchanged
from django.contrib import admin
from django.urls import path

urlpatterns = [
    path("admin/", admin.site.urls),
]
```

## 4. User & Group Re-registration (Required)

Django's built-in User and Group models won't have Unfold styling unless re-registered:

```python
# admin.py (in any app, e.g. your main app)
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.models import User, Group
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

admin.site.unregister(User)
admin.site.unregister(Group)

@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm

@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass
```

> **Note:** The MRO (Method Resolution Order) matters: `BaseUserAdmin` must come before `ModelAdmin`.

## 5. Minimal ModelAdmin

```python
from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import MyModel

@admin.register(MyModel)
class MyModelAdmin(ModelAdmin):
    pass  # Already styled — add options as needed
```

## 6. Parallel Admin (Two Unfold Sites Side by Side)

Unfold overrides `admin/base.html` and other admin templates app-wide
(`"unfold"` first in `INSTALLED_APPS`), so a plain
`django.contrib.admin.AdminSite` renders Unfold templates and crashes with
`NoReverseMatch` (Unfold URL patterns missing). Every additional site must
subclass `unfold.sites.UnfoldAdminSite` (see `references/advanced.md` §2):

```python
# admin_sites.py
from unfold.sites import UnfoldAdminSite

legacy_admin = UnfoldAdminSite(name="legacy_admin")
```

```python
# urls.py
from django.contrib import admin  # Unfold-powered
from .admin_sites import legacy_admin

urlpatterns = [
    path("admin/", admin.site.urls),            # default Unfold site
    path("legacy-admin/", legacy_admin.urls),   # second Unfold site
]
```

Models are registered per site: `@admin.register(MyModel, site=legacy_admin)`
on one site does not make the model appear on the other.

## 7. Collectstatic (Production)

```bash
python manage.py collectstatic
```

Forgetting this is the most common cause of missing styles in production.

## 8. Version Requirements (as of 0.112.0)

| Unfold | Django | Python |
|--------|--------|--------|
| ≥ 0.111.0 (incl. current 0.112.0) | >=5.2 | >=3.13 |
| 0.97.0 – 0.110.x | >=5.2 | >=3.12 |
| 0.92.0 – 0.96.x | >=5.1 | >=3.12 |
| 0.91.0 | >=5.1 | >=3.11 |
| 0.90.0 | >=5.0 | >=3.11 |
| < 0.90.0 | >=4.2 | >=3.11 |

Dropping points: 0.90.0 dropped Django 4.2, 0.91.0 dropped Django 5.0, 0.92.0 dropped Python 3.11, 0.97.0 dropped Django 5.1, 0.111.0 dropped Python 3.12.

→ Next steps: configure `UNFOLD` dict in `references/configuration.md`
→ Set up sidebar navigation and colors in `references/theming.md`
→ Load custom CSS/JS in `references/styles-scripts.md`
