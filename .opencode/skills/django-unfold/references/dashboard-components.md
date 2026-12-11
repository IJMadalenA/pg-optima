# Dashboard & Components Reference

> **Related files:** `references/configuration.md` (DASHBOARD_CALLBACK setting),
> `references/theming.md` (STYLES for custom CSS in dashboard templates),
> `references/component-class.md` (Python-based component classes with BaseComponent),
> `references/advanced.md` (custom pages that use the same component system)

## 1. Dashboard Setup

```python
# settings.py
UNFOLD = {
    "DASHBOARD_CALLBACK": "myapp.utils.dashboard_callback",
}
```

```python
# myapp/utils.py
def dashboard_callback(request, context):
    """
    Inject variables into templates/admin/index.html.
    context already contains all standard Django admin variables.
    """
    from myapp.models import Order, Customer, Product
    from django.db.models import Sum
    import json

    context.update({
        # KPI values
        "total_orders": Order.objects.count(),
        "monthly_revenue": Order.objects.filter(
            created_at__month=__import__('datetime').date.today().month
        ).aggregate(t=Sum("total"))["t"] or 0,
        "new_customers": Customer.objects.filter(is_new=True).count(),
        "low_stock_items": Product.objects.filter(stock__lt=10).count(),

        # Table data (dict shape required by table.html: {headers, rows})
        "recent_orders_table": {
            "headers": ["#", "Customer", "Total", "Status"],
            "rows": [
                [o.id, o.customer.name, f"${o.total}", o.status]
                for o in Order.objects.select_related("customer").order_by("-created_at")[:5]
            ],
        },

        # Chart data (JSON string {labels, datasets} for chart/bar.html)
        "revenue_chart": json.dumps({
            "labels": ["Jan","Feb","Mar","Apr","May","Jun"],
            "datasets": [{
                "label": "Revenue",
                "data": [1200, 1900, 1500, 2100, 1800, 2400],
            }],
        }),
    })
    return context
```

Create `templates/admin/index.html` in your project:

```django
{% extends 'admin/base.html' %}
{% load i18n unfold %}

{% block title %}{{ site_title }}{% endblock %}
{% block branding %}{% include "unfold/helpers/site_branding.html" %}{% endblock %}

{% block content %}
{% component "unfold/components/container.html" %}

  {# KPI Row #}
  <div class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
    {% component "unfold/components/card.html" %}
      {% component "unfold/components/text.html" %}Total Orders{% endcomponent %}
      {% component "unfold/components/title.html" %}{{ total_orders }}{% endcomponent %}
    {% endcomponent %}

    {% component "unfold/components/card.html" %}
      {% component "unfold/components/text.html" %}Monthly Revenue{% endcomponent %}
      {% component "unfold/components/title.html" %}${{ monthly_revenue }}{% endcomponent %}
    {% endcomponent %}

    {% component "unfold/components/card.html" %}
      {% component "unfold/components/text.html" %}New Customers{% endcomponent %}
      {% component "unfold/components/title.html" %}{{ new_customers }}{% endcomponent %}
    {% endcomponent %}

    {% component "unfold/components/card.html" %}
      {% component "unfold/components/text.html" %}Low Stock Items{% endcomponent %}
      {% component "unfold/components/title.html" %}{{ low_stock_items }}{% endcomponent %}
    {% endcomponent %}
  </div>

  {# Chart + Table side by side #}
  <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
    {% component "unfold/components/card.html" %}
      {% component "unfold/components/title.html" %}Revenue{% endcomponent %}
      {% component "unfold/components/chart/bar.html" with data=revenue_chart height="300" %}{% endcomponent %}
    {% endcomponent %}

    {% component "unfold/components/card.html" %}
      {% component "unfold/components/title.html" %}Recent Orders{% endcomponent %}
      {% component "unfold/components/table.html" with table=recent_orders_table %}{% endcomponent %}
    {% endcomponent %}
  </div>

{% endcomponent %}
{% endblock %}
```

Requires your project `templates/` dir in `TEMPLATES[0]["DIRS"]` (e.g. `[BASE_DIR / "templates"]`) so `admin/index.html` override resolves. The same blocks (`title`, `branding`, `content`) match Unfold's own `templates/admin/index.html`, which renders the default dashboard (redesigned in 0.105.0) when you do not override it.

---

## 2. Component Reference

All components require `{% load unfold %}`. They support unlimited nesting via `children`.

### card.html — Container with border and shadow
```django
{% component "unfold/components/card.html" with class="col-span-2" %}
  Any content here, including nested components
{% endcomponent %}
```
Params: `title`, `title_class`, `title_icon` (boxed icon next to title), `description`, `action` (right-aligned in header), `label` (floating primary badge, top-right), `icon` + `icon_class` (background watermark icon), `footer`, `href` (renders `<a>` instead of `<div>`), `disable_border` (shadow instead of border), `size="md"` (compact padding, since 0.94.0), `class` (extra CSS on wrapper).

### title.html / text.html — Typography
```django
{% component "unfold/components/title.html" %}1,234{% endcomponent %}  {# large bold #}
{% component "unfold/components/text.html" %}Subtitle or label{% endcomponent %}  {# muted #}
```

### chart/bar.html, chart/line.html — Chart.js charts
There is no generic `chart.html`. Use `chart/bar.html` or `chart/line.html`. Pass `data` as a JSON string with top-level `labels` and `datasets` (not a full Chart.js config object):
```python
import json
context["my_chart"] = json.dumps({
    "labels": ["Mon", "Tue", "Wed", "Thu", "Fri"],
    "datasets": [{"label": "Sales", "data": [10, 20, 15, 30, 25]}],
})
```
```django
{% component "unfold/components/chart/bar.html" with data=my_chart height="300" %}{% endcomponent %}
```
Params: `data` (JSON string), `height`, `width`, `responsive`, `tooltip`, `options` (JSON string of Chart.js options; JS functions not supported), `class`. Dataset-level extras understood by Unfold: `displayYAxis` (Y axis hidden by default), `displayXAxis` (0.105.0), `maxTicksXLimit`, `suffixYAxis`. Or prepare `data`/`height` in a component class and pass only `component_class="..."` (see §3).

### table.html — Data table
```python
context["orders_table"] = {
    "headers": ["#", "Customer", "Total", "Status"],
    "rows": [
        [o.id, o.customer.name, f"${o.total}", o.status]
        for o in recent_orders
    ],
}
```
```django
{% component "unfold/components/table.html" with table=orders_table %}{% endcomponent %}
```
Headers/rows cells may be plain values or dicts: header `{"content": ..., "class": ...}`, cell `{"content": ..., "class": ...}`. A row may be a dict `{"cols": [...], "attrs": {...}}` or carry a nested collapsible table `{"cols": [...], "table": {"collapsible": True, "headers": [...], "rows": [...]}}`. Extra params: `title`, `striped=1`, `card_included=1` (+ `card_size="md"`), `height` (px, sticky header + scroll, since 0.101.0), `class` (wrapper), `table_class`.

### progress.html — Progress bar
```django
{% component "unfold/components/progress.html" with value=75 title="Goal Progress" description="Total 75%" %}
{% endcomponent %}
```
Params: `value` (percent, single bar), `title`, `description` (badge right of title), `progress_class` (extra CSS on bar), `class`. Multi-segment: pass `items=[{"title": ..., "value": 30.0, "progress_class": "..."}]` instead of `value` (key is `progress_class` with underscore in the template), plus `separated_items=1` for gaps between segments.

### button.html — Button or link
```django
{% component "unfold/components/button.html" with href="/admin/shop/order/add/" %}
  Add Order
{% endcomponent %}

{# Submit button inside a form #}
{% component "unfold/components/button.html" with submit=1 %}Save{% endcomponent %}
```
Params: `href` (renders `<a>` instead of `<button>`), `variant` (`default`, `ghost`, `secondary`, `danger`, `success`, `info`, `warning`; anything else, e.g. `primary`, falls back to primary styling), `size` (`lg`, `md`, `sm`, `xs`), `icon`, `attrs` (dict of HTML attributes, e.g. `{"disabled": "disabled"}`), `submit=1`, `type`, `form`, `name`, `value`, `title`, `extra_attrs`, `class`.

### link.html — Styled link
```django
{% component "unfold/components/link.html" with href="/admin/shop/order/" %}
  View All Orders
{% endcomponent %}
```
Params: `href` (omit for no href), `icon` (Material Symbols name), `external=1` (new tab + external-link icon), `class`.

### navigation.html — Tab/filter navigation strip
```python
# Pass list of dicts with title, link, active (optional icon per item)
context["nav_items"] = [
    {"title": "All", "link": "/admin/shop/order/", "active": True},
    {"title": "Pending", "link": "/admin/shop/order/?status=pending"},
]
```
```django
{% component "unfold/components/navigation.html" with items=nav_items %}{% endcomponent %}
```
Item keys: `link`, `active`, optional `title` and `icon`. Extra param: `class` on the wrapper nav.

### tracker.html — Activity heatmap (e.g. commit graph)
Pass `data`: a **list** of cell dicts. Each cell accepts `color` (Tailwind classes, e.g. `"bg-primary-400 dark:bg-primary-700"`), `tooltip` (hover title), `href` (cell becomes a link), `class`.
```python
context["activity"] = [
    {"color": "bg-primary-400 dark:bg-primary-700", "tooltip": "2 commits · 2024-01-01", "href": "/admin/log/"},
    {},  # default cell color (base-300/400)
    # ... one dict per cell
]
```
```django
{% component "unfold/components/tracker.html" with data=activity %}{% endcomponent %}
```
Extra params: `size="md"` or `size="sm"` (cell height; default taller), `class` (wrapper nav). Same data can come from a component class via `component_class="..."` (see §3).

### chart/cohort.html — Cohort/retention grid
Pass `data` as a dict with `headers` (`[{"title": ..., "subtitle": ...?}]`) and `rows` (`[{"header": {"title": ..., "subtitle": ...?}, "cols": [{"value": ..., "subtitle": ...?}]}]`). Best for user retention analysis.
```python
context["cohort"] = {
    "headers": [{"title": "Cohort"}, {"title": "Jan"}, {"title": "Feb"}],
    "rows": [
        {"header": {"title": "Jan 2024"}, "cols": [{"value": "100%"}, {"value": "42%"}]},
    ],
}
```
```django
{% component "unfold/components/chart/cohort.html" with data=cohort %}{% endcomponent %}
```

### layer.html — Context injection wrapper
`layer.html` renders only its children. Its purpose: pair it with `component_class` so the class's `get_context_data()` variables are available to every nested component inside:
```django
{% component "unfold/components/layer.html" with component_class="MyLayerComponent" %}
  {% component "unfold/components/text.html" %}{{ layer_title }}{% endcomponent %}
  ...
{% endcomponent %}
```

---

## 3. Python-Based Component Class

For reusable components with Python logic:

```python
from unfold.components import BaseComponent, register_component

@register_component
class RevenueCard(BaseComponent):
    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        from myapp.models import Order
        from django.db.models import Sum
        ctx["revenue"] = Order.objects.aggregate(t=Sum("total"))["t"] or 0
        return ctx
```

Use in templates (`component_class` value is the class name; it works on any component template — the `{% component %}` tag merges the class context into the component variables):
```django
{% component "unfold/components/card.html" with component_class="RevenueCard" %}
  ...
{% endcomponent %}
```

For full details on component classes (parameters, context, registration), see `references/component-class.md`

---

## 4. Custom Dashboard Tailwind Styles

When you use Tailwind classes in your dashboard templates, they need to be compiled.
See `references/styles-scripts.md` for Tailwind 4 setup. Minimal approach:

```python
# settings.py
UNFOLD = {
    "STYLES": [lambda request: static("css/dashboard.css")],
}
```

→ For custom pages that also use components, see `references/advanced.md`
→ For COLORS theming affecting component appearance, see `references/theming.md`
