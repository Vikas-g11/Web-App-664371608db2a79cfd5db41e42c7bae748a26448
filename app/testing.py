"""Shared builders for test data.

Every app's tests need the same handful of objects (a category, a product with
a known price, a user with a known password), so they are built here once
instead of being copy-pasted into five separate tests.py files.
"""

import itertools
from decimal import Decimal

from allauth.socialaccount.models import SocialApp
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sites.models import Site

from goods.models import Categories, Product

PASSWORD = "Str0ng-Test-Pass!42"

_counter = itertools.count(1)


def create_category(name=None, slug=None):
    number = next(_counter)
    return Categories.objects.create(
        name=name or f"Category {number}",
        slug=slug or f"category-{number}",
    )


def create_product(
    category=None,
    *,
    name=None,
    slug=None,
    description=None,
    price="100.00",
    discount="0.00",
    quantity=10,
):
    number = next(_counter)
    return Product.objects.create(
        category=category or create_category(),
        name=name or f"Product {number}",
        slug=slug or f"product-{number}",
        description=description or "A description for a test product.",
        image="goods_images/placeholder.jpg",
        price=Decimal(price),
        discount=Decimal(discount),
        quantity=quantity,
    )


def create_google_app():
    """Create the Google SocialApp row the auth templates depend on.

    The login and registration templates render {% provider_login_url "google" %},
    and allauth resolves that provider from the database, so without this row
    those pages raise SocialApp.DoesNotExist instead of rendering.
    """
    app = SocialApp.objects.create(
        provider="google",
        name="Google",
        client_id="test-client-id",
        secret="test-secret",
    )
    app.sites.add(Site.objects.get(pk=settings.SITE_ID))
    return app


def create_user(username=None, *, email=None, password=PASSWORD, **extra):
    number = next(_counter)
    return get_user_model().objects.create_user(
        username=username or f"user{number}",
        email=email or f"user{number}@example.com",
        password=password,
        **extra,
    )
