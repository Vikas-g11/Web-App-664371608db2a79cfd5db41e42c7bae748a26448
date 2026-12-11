"""Translate order statuses stored on existing orders.

Order.status holds free text that is rendered straight into the customer's
order history, so orders placed before the storefront switched to English
would keep showing Russian statuses forever.
"""

from django.db import migrations

STATUSES = {
    "В обработке": "Processing",
    "Ожидает оплаты": "Awaiting payment",
    "Оплачено": "Paid",
    "Отменен": "Cancelled",
}


def translate(apps, schema_editor):
    order_model = apps.get_model("orders", "Order")
    for old, new in STATUSES.items():
        order_model.objects.filter(status=old).update(status=new)


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0003_alter_order_options_alter_orderitem_options_and_more"),
    ]

    operations = [
        # One-way, like the catalogue translation: rolling back should not put
        # Russian statuses back in front of customers.
        migrations.RunPython(translate, migrations.RunPython.noop),
    ]
