import re

from django.test import Client, TestCase
from django.urls import reverse

from app.testing import (
    PASSWORD,
    create_category,
    create_google_app,
    create_product,
    create_user,
)


class PublicPageTests(TestCase):
    """The pages a visitor can reach without an account must all render."""

    def test_static_pages_render(self):
        for name in ("main:index", "main:about", "main:delivery", "main:contact"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_favicon_is_served_from_the_site_root(self):
        response = self.client.get("/favicon.ico")

        self.assertEqual(response.status_code, 302)
        self.assertIn("favicon.ico", response.url)

    def test_index_uses_its_own_template(self):
        response = self.client.get(reverse("main:index"))
        self.assertTemplateUsed(response, "main/index.html")
        self.assertTemplateUsed(response, "base.html")


class EnglishOnlyTests(TestCase):
    """The storefront is English-only.

    Every page used to be a mix of English markup and Russian copy coming from
    view titles, flash messages and the seeded catalogue. This walks the pages
    a customer actually sees and fails on any Cyrillic that creeps back in.
    """

    CYRILLIC = re.compile(r"[Ѐ-ӿ]")

    @classmethod
    def setUpTestData(cls):
        create_google_app()
        cls.user = create_user(username="shopper")
        cls.category = create_category(name="Kitchen", slug="kitchen")
        cls.product = create_product(cls.category, name="Oak table", slug="oak-table")

    def assertNoCyrillic(self, response, page):
        found = self.CYRILLIC.findall(response.content.decode())
        self.assertEqual(
            found, [], f"{page} still renders Cyrillic: {''.join(found[:60])!r}"
        )

    def test_pages_open_to_a_visitor_are_english(self):
        pages = {
            "home": reverse("main:index"),
            "about": reverse("main:about"),
            "delivery": reverse("main:delivery"),
            "contact": reverse("main:contact"),
            "catalog": reverse("catalog:index", args=["all"]),
            "category": reverse("catalog:index", args=[self.category.slug]),
            "product": reverse("catalog:product", args=[self.product.slug]),
            "cart": reverse("cart:cart"),
            "login": reverse("user:login"),
            "registration": reverse("user:registration"),
        }

        for page, url in pages.items():
            with self.subTest(page=page):
                self.assertNoCyrillic(self.client.get(url), page)

    def test_pages_behind_the_login_are_english(self):
        self.client.login(username="shopper", password=PASSWORD)

        for page, url in {
            "profile": reverse("user:profile"),
            "checkout": reverse("orders:create_order"),
        }.items():
            with self.subTest(page=page):
                self.assertNoCyrillic(self.client.get(url), page)

    def test_cart_responses_are_english(self):
        response = self.client.post(
            reverse("cart:cart_add"), {"product_id": self.product.id}
        )

        self.assertNoCyrillic(response, "cart_add")


class CsrfCookieTests(TestCase):
    """Regression test for the AJAX cart being dead on first visit.

    The hidden {% csrf_token %} form used to live inside base.html's default
    {% block footer %}, which six templates override with a footer of their
    own - so the csrftoken cookie was never set on those pages. Every AJAX
    cart action reads that cookie for the X-CSRFToken header, so "add to cart"
    silently 403'd for anyone who landed on the home page or catalogue first.
    """

    @classmethod
    def setUpTestData(cls):
        category = create_category(slug="tables")
        cls.product = create_product(category, slug="oak-table")
        cls.category_slug = category.slug

    def page_urls(self):
        return {
            "home": reverse("main:index"),
            "about": reverse("main:about"),
            "delivery": reverse("main:delivery"),
            "contact": reverse("main:contact"),
            "catalog-all": reverse("catalog:index", args=["all"]),
            "catalog-category": reverse("catalog:index", args=[self.category_slug]),
            "product": reverse("catalog:product", args=[self.product.slug]),
        }

    def test_csrftoken_cookie_is_set_on_every_public_page(self):
        for page, url in self.page_urls().items():
            with self.subTest(page=page):
                # A fresh client per page: the test client keeps cookies between
                # requests, so a shared one would carry a token set by an earlier
                # page and hide a page that never sets its own.
                response = Client().get(url)

                self.assertEqual(response.status_code, 200)
                self.assertIn(
                    "csrftoken",
                    response.cookies,
                    f"{page} never sets the csrftoken cookie, so AJAX cart calls "
                    f"from it would be rejected with a 403",
                )
                self.assertTrue(response.cookies["csrftoken"].value)
