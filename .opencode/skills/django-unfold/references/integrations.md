# Integrations Reference — Third-Party Packages

> **Related files:** `references/installation.md` (INSTALLED_APPS setup),
> `../SKILL.md` (Rule 2: INSTALLED_APPS order, Common Pitfalls)

---

## Overview

Integration patterns vary by package:

1. **Contrib app (templates):** add `unfold.contrib.*` to `INSTALLED_APPS`
   **before** the third-party package so Unfold templates win.
2. **Admin swap:** unregister the third-party admins and re-register with
   `unfold.admin.ModelAdmin` (multiple inheritance with their admin class).
3. **Automatic:** money, djangoql, django-json-widget need no Unfold config.

---

## 1. django-celery-beat

No Unfold contrib app exists for celery-beat. Its default admins use plain
Django `ModelAdmin`, so unregister all five and re-register with Unfold
(multiple inheritance where celery-beat has custom admin behavior):

```python
from django.contrib import admin
from django_celery_beat.admin import (
    ClockedScheduleAdmin as BaseClockedScheduleAdmin,
    CrontabScheduleAdmin as BaseCrontabScheduleAdmin,
    PeriodicTaskAdmin as BasePeriodicTaskAdmin,
    PeriodicTaskForm,
    TaskSelectWidget,
)
from django_celery_beat.models import (
    ClockedSchedule, CrontabSchedule, IntervalSchedule, PeriodicTask, SolarSchedule,
)
from unfold.admin import ModelAdmin
from unfold.widgets import UnfoldAdminSelectWidget, UnfoldAdminTextInputWidget

admin.site.unregister(PeriodicTask)
admin.site.unregister(IntervalSchedule)
admin.site.unregister(CrontabSchedule)
admin.site.unregister(SolarSchedule)
admin.site.unregister(ClockedSchedule)


class UnfoldTaskSelectWidget(UnfoldAdminSelectWidget, TaskSelectWidget):
    pass


class UnfoldPeriodicTaskForm(PeriodicTaskForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["task"].widget = UnfoldAdminTextInputWidget()
        self.fields["regtask"].widget = UnfoldTaskSelectWidget()


@admin.register(PeriodicTask)
class PeriodicTaskAdmin(BasePeriodicTaskAdmin, ModelAdmin):
    form = UnfoldPeriodicTaskForm


@admin.register(IntervalSchedule)
class IntervalScheduleAdmin(ModelAdmin):
    pass


@admin.register(CrontabSchedule)
class CrontabScheduleAdmin(BaseCrontabScheduleAdmin, ModelAdmin):
    pass


@admin.register(SolarSchedule)
class SolarScheduleAdmin(ModelAdmin):
    pass


@admin.register(ClockedSchedule)
class ClockedScheduleAdmin(BaseClockedScheduleAdmin, ModelAdmin):
    pass
```

---

## 2. django-import-export

```python
INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.import_export",  # <-- add
    "django.contrib.admin",
    "import_export",
]
```

Inherit from Unfold's `ModelAdmin` **and** django-import-export's own
`ImportExportModelAdmin`, and point the form classes at Unfold's styled
forms (`ExportActionModelAdmin` from older Unfold versions is gone and not
needed with django-import-export 4.x):

```python
from unfold.admin import ModelAdmin
from import_export.admin import ImportExportModelAdmin
from unfold.contrib.import_export.forms import (
    ExportForm,
    ImportForm,
    SelectableFieldsExportForm,
)


@admin.register(Product)
class ProductAdmin(ModelAdmin, ImportExportModelAdmin):
    import_form_class = ImportForm
    export_form_class = ExportForm
    # export_form_class = SelectableFieldsExportForm  # selectable-fields variant
```

Place `"unfold.contrib.import_export"` before `"import_export"` in
`INSTALLED_APPS` so Unfold's template overrides load first.

---

## 3. django-guardian

```python
INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.guardian",  # <-- add
    "django.contrib.admin",
    "guardian",
]
```

The contrib app overrides guardian's templates — no admin re-registration
required for styling. An "Object permissions" button then appears on change
forms. Place `"unfold.contrib.guardian"` before `"guardian"`.

Models that use guardian's `GuardedModelAdmin` keep it combined with
Unfold's `ModelAdmin` in the MRO. If you also re-register `User`/`Group`
(see `references/installation.md` §4), merge both patterns into one admin
class instead of unregistering twice.

---

## 4. django-simple-history

```python
INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.simple_history",  # <-- add
    "django.contrib.admin",
    "simple_history",
]
```

Place `"unfold.contrib.simple_history"` after `"unfold"` and before
`"simple_history"` so its templates override. Combine both admin bases:

```python
from simple_history.admin import SimpleHistoryAdmin
from unfold.admin import ModelAdmin

@admin.register(MyModel)
class MyModelAdmin(SimpleHistoryAdmin, ModelAdmin):
    pass
```

---

## 5. django-constance

```python
INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.constance",  # <-- add
    "django.contrib.admin",
    "constance",
]
```

Place `"unfold.contrib.constance"` before `"constance"`. Unfold provides
styled constance pages plus ready-made widget mappings via
`CONSTANCE_ADDITIONAL_FIELDS` — merge them in (covers `str`, `int`,
`float`, `bool`, `date`, `datetime`, `time`, `"file_field"` and
`"image_field"` keys):

```python
from unfold.contrib.constance.settings import UNFOLD_CONSTANCE_ADDITIONAL_FIELDS

CONSTANCE_ADDITIONAL_FIELDS = {
    **UNFOLD_CONSTANCE_ADDITIONAL_FIELDS,
}
```

---

## 6. django-location-field

```python
INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.location_field",  # <-- add
    "django.contrib.admin",
    "location_field",
]
```

Place `"unfold.contrib.location_field"` before `"location_field"`. Swap the
widget in a custom form (widget lives in core `unfold.widgets`):

```python
from django import forms
from unfold.widgets import UnfoldAdminLocationWidget


class ExampleModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].widget = UnfoldAdminLocationWidget(
            # base_fields=["city"],
            # zoom=7,
        )
```

---

## 7. django-modeltranslation — DEPRECATED upstream (0.102.0)

Unfold deprecated this integration in 0.102.0; the former
`UNFOLD["EXTENSIONS"]["modeltranslation"]["flags"]` setting no longer
exists in 0.112.0 — do not use it. The historical pattern was multiple
inheritance with `TabbedTranslationAdmin`:

```python
from modeltranslation.admin import TabbedTranslationAdmin
from unfold.admin import ModelAdmin

@admin.register(MyModel)
class MyModelAdmin(ModelAdmin, TabbedTranslationAdmin):
    pass
```

---

## 8. django-money

No Unfold contrib package or configuration needed. When django-money is
installed, Unfold automatically maps its `MoneyField` to
`unfold.widgets.UnfoldAdminMoneyWidget` (amount input + currency dropdown).

---

## 9. djangoql

No Unfold contrib package and no configuration needed: Unfold styles
djangoql's default search UI (input, toggle, dropdown) automatically.
Custom djangoql pages (e.g. embedded docs) are not styled, and Unfold hides
djangoql's help link via CSS.

---

## 10. django-json-widget

No Unfold contrib package. Install and use directly — Unfold renders JSON widgets with default styling.

---

## 11. django-hijack (since 0.95.0)

Install django-hijack per its docs, then add `"unfold.contrib.hijack"`
before `"hijack"` in `INSTALLED_APPS`. Styles the impersonation notice and
the hijack buttons on the user changelist. No admin re-registration needed.

## 12. django-waffle (since 0.103.0)

No templates to override — Unfold only replaces the `Flag` admin (its
`users` and `groups` fields become autocomplete fields). Unregister waffle's
admins and re-register:

```python
from django.contrib import admin
from waffle.admin import SampleAdmin as BaseSampleAdmin
from waffle.admin import SwitchAdmin as BaseSwitchAdmin
from waffle.models import Flag, Sample, Switch

from unfold.admin import ModelAdmin
from unfold.contrib.waffle.admin import FlagAdmin as BaseFlagAdmin

admin.site.unregister(Flag)
admin.site.unregister(Switch)
admin.site.unregister(Sample)


@admin.register(Flag)
class FlagAdmin(BaseFlagAdmin):
    pass


@admin.register(Switch)
class SwitchAdmin(ModelAdmin, BaseSwitchAdmin):
    pass


@admin.register(Sample)
class SampleAdmin(ModelAdmin, BaseSampleAdmin):
    pass
```

## 13. django-reversion (since 0.109.0)

Install django-reversion per its docs, then add
`"unfold.contrib.reversion"` **before** `"reversion"` in `INSTALLED_APPS`
(templates only — that's the whole integration).

## 14. django-reversion-compare (since 0.109.0)

Works only together with django-reversion (configure §13 first). Add
`"unfold.contrib.reversion_compare"` before `"reversion_compare"`:

```python
INSTALLED_APPS = [
    "unfold.contrib.reversion",
    "unfold.contrib.reversion_compare",
    # ...
    "reversion",
    "reversion_compare",
]
```

---

## Common Mistakes

- **Third-party admin unstyled** → forgot to add `unfold.contrib.*` (before the package) or re-register with `ModelAdmin`
- **django-guardian + User model** → merge guardian/Unfold bases into the single User admin instead of unregistering twice
- **django-celery-beat tasks not styled** → there is no `unfold.contrib.celery` app; unregister/re-register its five admins (§1)
- **import-export buttons unstyled** → inherit `ModelAdmin` first in MRO and set `import_form_class`/`export_form_class` to Unfold's forms (§2)
- **waffle Flag users field unstyled** → use `unfold.contrib.waffle.admin.FlagAdmin`, not waffle's default (§12)
- **reversion templates not overridden** → `unfold.contrib.reversion` must come before `"reversion"` in `INSTALLED_APPS` (§13)
