from django.db import models
from goods.models import Product

from users.models import User

class OrderitemQueryset(models.QuerySet):

    def total_price(self):
        return sum(cart.products_price() for cart in self)

    def total_quantity(self):
        if self:
            return sum(cart.quantity for cart in self)
        return 0


class Order(models.Model):
    STATUS_PROCESSING = "Processing"
    STATUS_AWAITING_PAYMENT = "Awaiting payment"
    STATUS_PAID = "Paid"
    STATUS_CANCELLED = "Cancelled"

    user = models.ForeignKey(to=User, on_delete=models.SET_DEFAULT, blank=True, null=True, verbose_name="Customer",
                             default=None)
    created_timestamp = models.DateTimeField(auto_now_add=True, verbose_name="Placed at")
    phone_number = models.CharField(max_length=20, verbose_name="Phone number")
    requires_delivery = models.BooleanField(default=False, verbose_name="Requires delivery")
    delivery_address = models.TextField(null=True, blank=True, verbose_name="Delivery address")
    payment_on_get = models.BooleanField(default=False, verbose_name="Pay on delivery")
    is_paid = models.BooleanField(default=False, verbose_name="Paid")
    status = models.CharField(max_length=50, default=STATUS_PROCESSING, verbose_name="Order status")
    stripe_session_id = models.CharField(max_length=200, null=True, blank=True, verbose_name="Stripe Checkout Session")

    class Meta:
        db_table = "order"
        verbose_name = "Order"
        verbose_name_plural = "Orders"

    def __str__(self):
        if self.user:
            return f"Order #{self.pk} | Customer {self.user.first_name} {self.user.last_name}"
        return f"Order #{self.pk} | Customer deleted"


class OrderItem(models.Model):
    order = models.ForeignKey(to=Order, on_delete=models.CASCADE, verbose_name="Order")
    product = models.ForeignKey(to=Product, on_delete=models.SET_DEFAULT, null=True, verbose_name="Product",
                                default=None)
    name = models.CharField(max_length=150, verbose_name="Name")
    price = models.DecimalField(max_digits=7, decimal_places=2, verbose_name="Price")
    quantity = models.PositiveIntegerField(default=0, verbose_name="Quantity")
    created_timestamp = models.DateTimeField(auto_now_add=True, verbose_name="Sold at")

    class Meta:
        db_table = "order_item"
        verbose_name = "Sold item"
        verbose_name_plural = "Sold items"

    objects = OrderitemQueryset.as_manager()

    def products_price(self):
        return round(self.price * self.quantity, 2)

    def __str__(self):
        return f"{self.name} | Order #{self.order.pk}"
