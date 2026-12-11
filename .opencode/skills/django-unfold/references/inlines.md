# Inlines Reference — All Types

> **Related files:** `references/tabs.md` (inline tabs — set tab=True on inline class),
> `../SKILL.md` (Rule 3: inlines must use Unfold base classes)

## Rule: Always Use Unfold Inline Classes

```python
from unfold.admin import StackedInline, TabularInline  # NOT django.contrib.admin
```

---

## 1. Basic Inline Options

```python
from unfold.admin import StackedInline, TabularInline

class OrderItemInline(TabularInline):
    model = OrderItem
    extra = 0                     # no empty extra forms
    tab = True                    # render as tab on change form
    show_change_link = True       # link to related object's change form
    show_title = True             # inline section title (False = hide; renamed in 0.104.0, formerly hide_title)
    min_num = 0
    max_num = None
    fields = ["product", "quantity", "price"]
    readonly_fields = ["total"]
```

---

## 2. Sortable Inlines

Allow drag-and-drop reordering. The model must have an integer ordering field.

```python
from unfold.admin import StackedInline

class GalleryImageInline(StackedInline):
    model = GalleryImage
    extra = 0
    ordering_field = "position"            # the ordering integer field on the model
    hide_ordering_field = True             # hide the raw ordering number input

# models.py
class GalleryImage(models.Model):
    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE)
    image = models.ImageField(upload_to="gallery/")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position"]
```

---

## 3. Paginated Inlines

For large related sets, paginate the inline list.

```python
from unfold.admin import TabularInline

class OrderHistoryInline(TabularInline):
    model = OrderHistory
    extra = 0
    per_page = 10           # items per page in the inline
    readonly_fields = ["action", "timestamp", "user"]
    can_delete = False
    show_change_link = True
```

---

## 4. Nested Inlines

Display inlines within inlines by setting the `inlines` property on an
inline class. Use plain `StackedInline` / `TabularInline` from
`unfold.admin` — no contrib app required. Stacked and Tabular can be mixed.

```python
from unfold.admin import ModelAdmin, StackedInline, TabularInline

class VariantAttributeInline(StackedInline):
    model = VariantAttribute
    extra = 0
    fields = ["name", "value"]

class ProductVariantInline(TabularInline):
    model = ProductVariant
    extra = 0
    inlines = [VariantAttributeInline]  # nested inline (one level)

@admin.register(Product)
class ProductAdmin(ModelAdmin):
    inlines = [ProductVariantInline]
```

Limitations: only **one** level of nesting (a nested inline cannot itself
declare `inlines`), and nesting through M2M relationships is not supported.

---

## 5. Nonrelated Inlines

Show a model that has no FK to the parent — you control the queryset manually.
**Requires:** `"unfold.contrib.inlines"` in `INSTALLED_APPS`.

```python
from unfold.contrib.inlines.admin import NonrelatedStackedInline, NonrelatedTabularInline

class CustomerOrdersInline(NonrelatedTabularInline):
    model = Order
    fields = ["order_number", "total", "status", "created_at"]
    readonly_fields = ["order_number", "total", "status", "created_at"]
    can_delete = False
    extra = 0
    verbose_name_plural = "Customer Orders"
    tab = True

    def get_form_queryset(self, obj):
        """Return queryset to display for the given parent object."""
        if obj is None:
            return self.model.objects.none()
        return self.model.objects.filter(customer=obj).order_by("-created_at")[:20]

    def save_new_instance(self, parent, instance):
        """Called when a new inline form is saved (if editable)."""
        instance.customer = parent
        instance.save()

@admin.register(Customer)
class CustomerAdmin(ModelAdmin):
    inlines = [CustomerOrdersInline]
```

---

## 6. All Inline Options Reference

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `tab` | bool | False | Render as tab on change form |
| `extra` | int | 3 | Extra empty forms shown |
| `min_num` | int | 0 | Minimum required items |
| `max_num` | int | None | Maximum allowed items |
| `per_page` | int | — | Items per page (paginated) |
| `ordering_field` | str | — | Field for drag-drop sort |
| `hide_ordering_field` | bool | False | Hide ordering field input |
| `show_title` | bool | True | Show inline section title (since 0.104.0; replaces `hide_title`) |
| `collapsible` | bool | False | Collapsible StackedInline sections |
| `show_count` | bool | False | Show object count (runs `count()` on the queryset) |
| `show_change_link` | bool | False | Link to related object |
| `can_delete` | bool | True | Show delete checkbox |
| `verbose_name_plural` | str | — | Tab label / section title |

---

## 7. Performance: Prefetch Related for Inlines

Inline formsets are built per parent object; avoid N+1 queries when inline
rows display related objects (readonly fields, `get_*` display methods) by
prefetching on the parent admin:

```python
@admin.register(Order)
class OrderAdmin(ModelAdmin):
    inlines = [OrderItemInline]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("orderitem_set")
```

Use `select_related(...)` instead when rows traverse forward FKs.
