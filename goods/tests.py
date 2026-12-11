from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from app.testing import create_category, create_product
from goods.utils import q_search


class ProductModelTests(TestCase):

    def test_sell_price_without_discount_is_the_plain_price(self):
        product = create_product(price="150.00")
        self.assertEqual(product.sell_price(), Decimal("150.00"))

    def test_sell_price_applies_percentage_discount(self):
        product = create_product(price="200.00", discount="25.00")
        self.assertEqual(product.sell_price(), Decimal("150.00"))

    def test_sell_price_is_rounded_to_two_decimals(self):
        product = create_product(price="99.99", discount="33.00")
        self.assertEqual(product.sell_price(), Decimal("66.99"))

    def test_display_id_is_zero_padded(self):
        product = create_product()
        self.assertEqual(product.display_id(), f"{product.id:05}")

    def test_get_absolute_url_points_at_the_product_page(self):
        product = create_product(slug="oak-table")
        self.assertEqual(product.get_absolute_url(), reverse("catalog:product", args=["oak-table"]))


class CatalogViewTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.tables = create_category(name="Tables", slug="tables")
        cls.chairs = create_category(name="Chairs", slug="chairs")
        cls.cheap = create_product(cls.tables, name="Budget table", price="50.00")
        cls.expensive = create_product(cls.tables, name="Premium table", price="500.00")
        cls.discounted = create_product(cls.tables, name="Discounted table", price="300.00", discount="20.00")
        cls.chair = create_product(cls.chairs, name="Soft chair", price="90.00")

    def get_catalog(self, slug, **params):
        return self.client.get(reverse("catalog:index", args=[slug]), params)

    def test_all_returns_products_from_every_category(self):
        response = self.get_catalog("all")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["goods"].paginator.count, 4)

    def test_category_slug_limits_results_to_that_category(self):
        response = self.get_catalog("chairs")

        self.assertEqual(list(response.context["goods"]), [self.chair])

    def test_on_sale_filter_keeps_only_discounted_products(self):
        response = self.get_catalog("all", on_sale="on")

        self.assertEqual(list(response.context["goods"]), [self.discounted])

    def test_order_by_price_sorts_ascending(self):
        response = self.get_catalog("all", order_by="price")

        prices = [product.price for product in response.context["goods"]]
        self.assertEqual(prices, sorted(prices))

    def test_order_by_default_is_ignored(self):
        response = self.get_catalog("all", order_by="default")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["goods"].paginator.count, 4)

    def test_catalog_paginates_six_products_per_page(self):
        for index in range(8):
            create_product(self.chairs, name=f"Chair no. {index}")

        first_page = self.get_catalog("chairs")
        second_page = self.get_catalog("chairs", page=2)

        self.assertEqual(first_page.context["goods"].paginator.count, 9)
        self.assertEqual(len(first_page.context["goods"]), 6)
        self.assertEqual(len(second_page.context["goods"]), 3)

    def test_page_beyond_the_last_one_falls_back_to_the_last_page(self):
        # `?page=999` used to raise EmptyPage out of the view and return a 500.
        for index in range(5):
            create_product(self.tables, name=f"Table no. {index}")

        response = self.get_catalog("all", page=999)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["goods"].paginator.num_pages, 2)
        self.assertEqual(response.context["goods"].number, 2)

    def test_non_numeric_page_falls_back_to_the_first_page(self):
        response = self.get_catalog("all", page="abc")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["goods"].number, 1)

    def test_zero_and_negative_pages_fall_back_to_the_first_page(self):
        for page in (0, -1):
            with self.subTest(page=page):
                response = self.get_catalog("all", page=page)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["goods"].number, 1)

    def test_unknown_product_slug_is_a_404_rather_than_a_crash(self):
        response = self.client.get(reverse("catalog:product", args=["no-such-product"]))

        self.assertEqual(response.status_code, 404)

    def test_empty_category_renders_the_empty_state_instead_of_a_404(self):
        create_category(name="Rugs", slug="rugs")

        response = self.get_catalog("rugs")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["goods"]), 0)
        self.assertContains(response, "No products found")


class CatalogSearchViewTests(TestCase):
    """Regression test for `search with no results showed a raw 404`."""

    @classmethod
    def setUpTestData(cls):
        cls.category = create_category(name="Tables", slug="tables")
        cls.table = create_product(
            cls.category,
            name="Oak table",
            description="A sturdy table made of solid oak.",
        )

    def search(self, query, **params):
        return self.client.get(reverse("catalog:search"), {"q": query, **params})

    def test_search_finds_matching_products(self):
        response = self.search("table")

        self.assertEqual(response.status_code, 200)
        self.assertIn(self.table, response.context["goods"])

    def test_search_without_matches_renders_the_empty_state(self):
        response = self.search("refrigerator")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["goods"]), 0)
        self.assertContains(response, "No products found")


class QSearchTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        category = create_category()
        cls.table = create_product(
            category,
            name="Oak table",
            description="A sturdy kitchen table made of solid oak.",
        )
        cls.chair = create_product(
            category,
            name="Soft armchair",
            description="A comfortable armchair with velvet upholstery.",
        )

    def test_short_numeric_query_looks_up_by_id(self):
        self.assertEqual(list(q_search(str(self.chair.id))), [self.chair])

    def test_long_numeric_query_falls_through_to_full_text_search(self):
        # More than five digits cannot be an id, so it must not be treated as one.
        self.assertEqual(list(q_search("1234567")), [])

    def test_query_matches_a_word_in_the_name(self):
        results = list(q_search("armchair"))

        self.assertIn(self.chair, results)
        self.assertNotIn(self.table, results)

    def test_query_matches_a_word_only_present_in_the_description(self):
        results = list(q_search("velvet"))

        self.assertEqual(results, [self.chair])

    def test_query_is_stemmed_so_other_word_forms_match(self):
        # English search config: "tables" must find a name saying "table".
        self.assertEqual(list(q_search("tables")), [self.table])

    def test_results_carry_highlighted_headlines(self):
        result = q_search("armchair").first()

        self.assertIsNotNone(result)
        self.assertIn("background-color: yellow", result.headline)

    def test_query_without_matches_returns_nothing(self):
        self.assertEqual(list(q_search("refrigerator")), [])
