"""Translate the seeded catalogue from Russian to English.

The storefront is English-only, but categories and products were seeded with
Russian names, descriptions and slugs, so every catalogue page still showed
Russian to visitors. Rows are matched on their old slug and left untouched if
they have since been renamed by hand in the admin.
"""

from django.db import migrations
from django.db.models import Q

# Rows are matched on the old slug *or* the old name, because the "all
# products" category is keyed by the slug the catalogue view treats specially
# and so never carried a transliterated one.
CATEGORIES = {
    # (old slug, old name): (new name, new slug)
    ("vse-tovary", "Все товары"): ("All products", "all"),
    ("kuhnya", "Кухня"): ("Kitchen", "kitchen"),
    ("spalnya", "Спальня"): ("Bedroom", "bedroom"),
    ("gostinnaya", "Гостинная"): ("Living room", "living-room"),
    ("ofis", "Офис"): ("Office", "office"),
    ("furnitura", "Фурнитура"): ("Fittings", "fittings"),
    ("dekor", "Декор"): ("Decor", "decor"),
}

PRODUCTS = {
    # old slug: (new name, new slug, new description)
    "chajnyj-stolik-i-tri-stula": (
        "Tea table with three chairs",
        "tea-table-with-three-chairs",
        "A designer coffee table with three matching chairs for the living room.",
    ),
    "chajnyj-stolik-i-dva-stula": (
        "Tea table with two chairs",
        "tea-table-with-two-chairs",
        "A minimalist set of one table and two chairs.",
    ),
    "dvuhspalnaya-krovat": (
        "Double bed",
        "double-bed",
        "A double bed with a headboard and a genuinely orthopaedic base.",
    ),
    "kuhonnyj-stol-s-rakovinoj": (
        "Kitchen table with sink",
        "kitchen-table-with-sink",
        "A kitchen dining table with a built-in sink and matching chairs.",
    ),
    "kuhonnyj-stol-s-vstrojkoj": (
        "Kitchen table with built-in hob",
        "kitchen-table-with-built-in-hob",
        "A kitchen table with a built-in hob and sink, plenty of shelves, and a clean look.",
    ),
    "uglovoj-divan-dlya-gostinnoj": (
        "Corner sofa for the living room",
        "corner-sofa-for-the-living-room",
        "A corner sofa that folds out into a double bed - ideal for a living room and for guests.",
    ),
    "prikrovatnyj-stolik": (
        "Bedside table",
        "bedside-table",
        "A bedside table with two pull-out drawers (the plant is not included).",
    ),
    "divan-obyknovennyj": (
        "Classic sofa",
        "classic-sofa",
        "A plain, comfortable sofa - nothing flashy, just a good place to sit.",
    ),
    "stul-ofisnyj": (
        "Office chair",
        "office-chair",
        "A supportive office chair for long days at the desk.",
    ),
    "rastenie": (
        "House plant",
        "house-plant",
        "A house plant that brings freshness and calm to any interior.",
    ),
    "cvetok-stilizirovannyj": (
        "Decorative flower",
        "decorative-flower",
        "A designer flower (possibly artificial) for decorating an interior.",
    ),
    "prikrovatnyj-stolik1": (
        "Compact bedside table",
        "compact-bedside-table",
        "An unusual-looking little table that works well next to a bed.",
    ),
}


def translate(apps, schema_editor):
    category_model = apps.get_model("goods", "Categories")
    for (old_slug, old_name), (name, slug) in CATEGORIES.items():
        category_model.objects.filter(
            Q(slug=old_slug) | Q(name=old_name)
        ).update(name=name, slug=slug)

    product_model = apps.get_model("goods", "Product")
    for old_slug, (name, slug, description) in PRODUCTS.items():
        product_model.objects.filter(slug=old_slug).update(
            name=name, slug=slug, description=description
        )


class Migration(migrations.Migration):

    dependencies = [
        ("goods", "0005_alter_categories_options_alter_product_options_and_more"),
    ]

    operations = [
        # Deliberately one-way: the English copy is the catalogue now, so
        # rolling back should leave it alone rather than reinstate the old text.
        migrations.RunPython(translate, migrations.RunPython.noop),
    ]
