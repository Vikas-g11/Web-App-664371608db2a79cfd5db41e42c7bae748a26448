from django.db import models
from goods.models import Product
from users.models import User

class CartQuerySet(models.QuerySet):

    def total_price(self):
        return sum(cart.products_price() for cart in self)

    def total_quantity(self):
        if self:
            return sum(cart.quantity for cart in self)
        return 0

class Cart(models.Model):

    user = models.ForeignKey(to=User, blank=True, null=True, on_delete=models.CASCADE, verbose_name='Customer')
    product = models.ForeignKey(to=Product, on_delete=models.CASCADE, verbose_name='Product')
    quantity = models.PositiveSmallIntegerField(default=0.0, verbose_name='Quantity')
    session_key = models.CharField(blank=True, null=True, max_length=40)
    created_timestamp = models.DateTimeField(auto_now_add=True, verbose_name='Added at')

    class Meta:
        db_table = 'cart'
        verbose_name = 'Cart item'
        verbose_name_plural = 'Cart items'
        ordering = ("id",)

    objects = CartQuerySet.as_manager()

    def products_price(self):
        return round(self.product.sell_price() * self.quantity, 2)

    def __str__(self):
        # Guest lines have no user at all, so reading .username would raise.
        owner = self.user.username if self.user else "guest"
        return f"Cart of {owner} | {self.product.name} | quantity {self.quantity}"
