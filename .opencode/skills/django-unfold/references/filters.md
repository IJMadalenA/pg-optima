# Filters Reference — All Types

> **Related files:** `../SKILL.md` (list_filter_sheet, list_filter_submit ModelAdmin options),
> `references/configuration.md` (global UNFOLD settings),
> `references/tabs.md` (TABS + filters can appear together on same changelist)

**Prerequisite:** Add `"unfold.contrib.filters"` to `INSTALLED_APPS`.

---

## 1. Filter Display Mode

```python
@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_filter_sheet = True    # bottom sheet panel (default)
    # list_filter_sheet = False  # sidebar mode
    list_filter_submit = True   # show Apply button (useful for expensive filters)
```

Notes:

- In sheet (modal) mode, keyboard focus is trapped inside the filter panel
  (since 0.101.0).
- Pressing `f` toggles filters (when not typing in an input); see shortcuts
  in `references/advanced.md`.
- Typing an invalid value in a filter shows a warning (since 0.111.0) —
  this is built-in behavior, not an error in your filter class.

---

## 2. Text Filter

Filter by typing text. Applies a case-insensitive `__icontains` lookup.

```python
from unfold.contrib.filters.admin import FieldTextFilter

@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_filter = [
        ("customer_name", FieldTextFilter),
        ("email", FieldTextFilter),
    ]
```

---

## 3. Datetime / Date Range Filter

```python
from unfold.contrib.filters.admin import RangeDateFilter, RangeDateTimeFilter

@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_filter = [
        ("created_at", RangeDateTimeFilter),   # datetime picker (from/to)
        ("due_date",   RangeDateFilter),        # date picker (from/to)
    ]
```

---

## 4. Dropdown Filters

```python
from unfold.contrib.filters.admin import (
    DropdownFilter,
    ChoicesDropdownFilter,          # for CharField with choices
    MultipleChoicesDropdownFilter,  # multi-select variant
    RelatedDropdownFilter,          # for ForeignKey / ManyToManyField
    MultipleRelatedDropdownFilter,  # multi-select variant
)

@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_filter = [
        ("status",   ChoicesDropdownFilter),            # uses field's choices
        ("customer", RelatedDropdownFilter),            # FK — shows related model items
        ("tags",     MultipleRelatedDropdownFilter),    # M2M multi-select
    ]
```

Custom dropdown filter with your own queryset:

```python
from unfold.contrib.filters.admin import DropdownFilter

class RegionFilter(DropdownFilter):
    title = "Region"
    parameter_name = "region"

    def lookups(self, request, model_admin):
        return [
            ("north", "North"),
            ("south", "South"),
            ("east",  "East"),
            ("west",  "West"),
        ]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(region=self.value())
        return queryset
```

---

## 5. Autocomplete Filter

For ForeignKey fields where the related model has too many items for a dropdown.
The related model's admin must define `search_fields`.

```python
from unfold.contrib.filters.admin import (
    AutocompleteSelectFilter,           # single FK
    AutocompleteSelectMultipleFilter,   # M2M
)

@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_filter = [
        ("customer", AutocompleteSelectFilter),
        ("tags",     AutocompleteSelectMultipleFilter),
    ]

# Required: related admin must have search_fields
@admin.register(Customer)
class CustomerAdmin(ModelAdmin):
    search_fields = ["name", "email"]
```

---

## 6. Numeric Filters

```python
from unfold.contrib.filters.admin import (
    RangeNumericListFilter,   # two inputs: min and max
    SingleNumericFilter,      # single number (exact or gt/lt)
    SliderNumericFilter,      # slider UI
)

# Range filter — subclass it
class PriceRangeFilter(RangeNumericListFilter):
    parameter_name = "price"
    title = "Price Range"

@admin.register(Product)
class ProductAdmin(ModelAdmin):
    list_filter = [PriceRangeFilter]
```

---

## 7. Horizontal Layout Filter

Two official mechanisms (since 0.93.0):

**a) Per-field, via `list_filter_options`** — moves the filter to the
horizontal bar above the changelist results and can override its label:

```python
@admin.register(Report)
class ReportAdmin(ModelAdmin):
    list_filter = ["status", "region"]
    list_filter_options = {
        "status": {"label": "Status", "horizontal": True},
        "region": {"horizontal": True},
    }
```

`list_filter_options` keys are matched against the filter's `field_path`
(or `parameter_name` for `SimpleListFilter`s).

**b) Per-class, via `horizontal = True`** — subclass any filter and set the
class attribute so its choices render horizontally:

```python
from django.contrib.admin.filters import ChoicesFieldListFilter

class HorizontalChoicesFieldListFilter(ChoicesFieldListFilter):
    horizontal = True

@admin.register(User)
class UserAdmin(ModelAdmin):
    list_filter = [("other_model_field", HorizontalChoicesFieldListFilter)]
```

---

## 8. Checkbox and Radio Filters

```python
from unfold.contrib.filters.admin import (
    CheckboxFilter,    # multi-select checkboxes
    RadioFilter,       # single-select radio buttons
)

class StatusCheckboxFilter(CheckboxFilter):
    title = "Status"
    parameter_name = "status"

    def lookups(self, request, model_admin):
        return [
            ("active",   "Active"),
            ("inactive", "Inactive"),
            ("pending",  "Pending"),
        ]

    def queryset(self, request, queryset):
        values = self.value()  # returns list for checkbox, single for radio
        if values:
            return queryset.filter(status__in=values)
        return queryset
```

---

## 9. Combining Multiple Filter Types

```python
@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_filter_sheet = True
    list_filter_submit = True

    list_filter = [
        ("status",       ChoicesDropdownFilter),
        ("customer",     AutocompleteSelectFilter),
        ("created_at",   RangeDateTimeFilter),
        ("total",        RangeNumericListFilter),
        ("customer_name",FieldTextFilter),
        ("is_paid",      CheckboxFilter),
    ]
```

→ For `list_filter_sheet` and `list_filter_submit` ModelAdmin options, see `../SKILL.md`
→ For changelist tabs alongside filters, see `references/tabs.md`
