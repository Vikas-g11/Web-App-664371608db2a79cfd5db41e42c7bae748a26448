from django.test import TestCase
from django.urls import reverse

from app.testing import PASSWORD, create_product, create_user
from carts.models import Cart


class CartQuerySetTests(TestCase):

    def test_total_quantity_of_an_empty_cart_is_zero(self):
        self.assertEqual(Cart.objects.none().total_quantity(), 0)

    def test_total_quantity_sums_line_quantities(self):
        user = create_user()
        Cart.objects.create(user=user, product=create_product(), quantity=2)
        Cart.objects.create(user=user, product=create_product(), quantity=3)

        self.assertEqual(Cart.objects.filter(user=user).total_quantity(), 5)

    def test_total_price_uses_the_discounted_price(self):
        user = create_user()
        Cart.objects.create(user=user, product=create_product(price="100.00"), quantity=2)
        Cart.objects.create(
            user=user,
            product=create_product(price="200.00", discount="50.00"),
            quantity=3,
        )

        # 2 x 100 + 3 x (200 - 50%) = 200 + 300
        self.assertEqual(Cart.objects.filter(user=user).total_price(), 500)


class CartAddTests(TestCase):

    def setUp(self):
        self.product = create_product(quantity=5)
        self.url = reverse("cart:cart_add")

    def add(self):
        return self.client.post(self.url, {"product_id": self.product.id})

    def test_guest_cart_is_keyed_by_session(self):
        response = self.add()

        self.assertEqual(response.status_code, 200)
        cart = Cart.objects.get()
        self.assertIsNone(cart.user)
        self.assertEqual(cart.session_key, self.client.session.session_key)
        self.assertEqual(cart.quantity, 1)

    def test_authenticated_cart_is_keyed_by_user(self):
        user = create_user()
        self.client.login(username=user.username, password=PASSWORD)

        self.add()

        cart = Cart.objects.get()
        self.assertEqual(cart.user, user)
        self.assertIsNone(cart.session_key)

    def test_adding_the_same_product_twice_increments_the_line(self):
        self.add()
        self.add()

        self.assertEqual(Cart.objects.count(), 1)
        self.assertEqual(Cart.objects.get().quantity, 2)

    def test_response_carries_the_rerendered_cart_partials(self):
        payload = self.add().json()

        self.assertEqual(payload["cart_total_quantity"], 1)
        self.assertIn(self.product.name, payload["cart_items_html_modal"])
        self.assertIn(self.product.name, payload["cart_items_html_page"])

    def test_cannot_add_more_items_than_are_in_stock(self):
        self.product.quantity = 1
        self.product.save(update_fields=["quantity"])

        self.add()
        response = self.add()

        self.assertEqual(response.status_code, 400)
        self.assertIn("Not enough stock", response.json()["message"])
        self.assertEqual(Cart.objects.get().quantity, 1)

    def test_out_of_stock_product_cannot_be_added_at_all(self):
        self.product.quantity = 0
        self.product.save(update_fields=["quantity"])

        response = self.add()

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Cart.objects.exists())

    def test_unknown_product_is_a_404_rather_than_a_crash(self):
        response = self.client.post(self.url, {"product_id": 999999})

        self.assertEqual(response.status_code, 404)


class CartChangeTests(TestCase):

    def setUp(self):
        self.product = create_product(quantity=5)
        self.user = create_user()
        self.cart = Cart.objects.create(user=self.user, product=self.product, quantity=2)
        self.client.login(username=self.user.username, password=PASSWORD)
        self.url = reverse("cart:cart_change")

    def change(self, quantity):
        return self.client.post(self.url, {"cart_id": self.cart.id, "quantity": quantity})

    def test_quantity_is_updated(self):
        payload = self.change(4).json()

        self.cart.refresh_from_db()
        self.assertEqual(self.cart.quantity, 4)
        self.assertEqual(payload["quantity"], 4)
        self.assertEqual(payload["cart_total_quantity"], 4)

    def test_quantity_is_clamped_to_the_available_stock(self):
        payload = self.change(99).json()

        self.cart.refresh_from_db()
        self.assertEqual(self.cart.quantity, self.product.quantity)
        self.assertEqual(payload["quantity"], self.product.quantity)

    def test_quantity_below_one_is_clamped_to_one(self):
        self.change(0)

        self.cart.refresh_from_db()
        self.assertEqual(self.cart.quantity, 1)

    def test_non_numeric_quantity_leaves_the_line_untouched(self):
        self.change("abc")

        self.cart.refresh_from_db()
        self.assertEqual(self.cart.quantity, 2)


class CartRemoveTests(TestCase):

    def setUp(self):
        self.user = create_user()
        self.product = create_product(quantity=5)
        self.cart = Cart.objects.create(user=self.user, product=self.product, quantity=3)
        self.client.login(username=self.user.username, password=PASSWORD)

    def test_removing_a_line_deletes_it_and_reports_the_lost_quantity(self):
        response = self.client.post(reverse("cart:cart_remove"), {"cart_id": self.cart.id})
        payload = response.json()

        self.assertFalse(Cart.objects.filter(id=self.cart.id).exists())
        self.assertEqual(payload["quantity_deleted"], 3)
        self.assertEqual(payload["cart_total_quantity"], 0)

    def test_remaining_lines_are_still_counted(self):
        other = Cart.objects.create(user=self.user, product=create_product(), quantity=2)

        payload = self.client.post(reverse("cart:cart_remove"), {"cart_id": self.cart.id}).json()

        self.assertEqual(payload["cart_total_quantity"], other.quantity)


class CartOwnershipTests(TestCase):
    """Cart lines used to be looked up by bare id.

    Anyone who guessed a number could edit or empty a stranger's basket, so
    every endpoint now resolves the line inside the requester's own cart.
    """

    def setUp(self):
        self.victim = create_user(username="victim")
        self.product = create_product(quantity=10)
        self.victim_cart = Cart.objects.create(
            user=self.victim, product=self.product, quantity=1
        )

    def sign_in_as_someone_else(self):
        create_user(username="intruder")
        self.client.login(username="intruder", password=PASSWORD)

    def test_another_user_cannot_change_someone_elses_line(self):
        self.sign_in_as_someone_else()

        response = self.client.post(
            reverse("cart:cart_change"),
            {"cart_id": self.victim_cart.id, "quantity": 7},
        )

        self.assertEqual(response.status_code, 404)
        self.victim_cart.refresh_from_db()
        self.assertEqual(self.victim_cart.quantity, 1)

    def test_another_user_cannot_remove_someone_elses_line(self):
        self.sign_in_as_someone_else()

        response = self.client.post(
            reverse("cart:cart_remove"), {"cart_id": self.victim_cart.id}
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Cart.objects.filter(id=self.victim_cart.id).exists())

    def test_a_guest_cannot_touch_a_signed_in_users_line(self):
        response = self.client.post(
            reverse("cart:cart_remove"), {"cart_id": self.victim_cart.id}
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Cart.objects.filter(id=self.victim_cart.id).exists())

    def test_unknown_line_id_is_a_404_rather_than_a_crash(self):
        self.client.login(username="victim", password=PASSWORD)

        response = self.client.post(
            reverse("cart:cart_change"), {"cart_id": 999999, "quantity": 2}
        )

        self.assertEqual(response.status_code, 404)
