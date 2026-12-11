import json
from decimal import Decimal
from unittest import mock

import stripe
from django.test import TestCase
from django.urls import reverse

from app.testing import PASSWORD, create_product, create_user
from carts.models import Cart
from orders.forms import CreateOrderForm
from orders.models import Order, OrderItem

CASH_ON_DELIVERY = "1"
PAY_ONLINE = "0"

NO_DELIVERY = "0"
NEEDS_DELIVERY = "1"

# A status the shop sets later by hand, used to prove a webhook replay
# cannot drag an order backwards.
SHIPPED = "Shipped"


def form_data(**overrides):
    data = {
        "first_name": "Test",
        "last_name": "User",
        "phone_number": "0631234567",
        "requires_delivery": NO_DELIVERY,
        "delivery_address": "",
        "payment_on_get": CASH_ON_DELIVERY,
    }
    data.update(overrides)
    return data


class CreateOrderFormTests(TestCase):

    def test_valid_pickup_order(self):
        self.assertTrue(CreateOrderForm(data=form_data()).is_valid())

    def test_phone_number_must_be_digits_only(self):
        form = CreateOrderForm(data=form_data(phone_number="063-123-45-67"))

        self.assertFalse(form.is_valid())
        self.assertIn("phone_number", form.errors)

    def test_phone_number_must_be_exactly_ten_digits(self):
        for number in ("06312345", "063123456789"):
            with self.subTest(number=number):
                form = CreateOrderForm(data=form_data(phone_number=number))

                self.assertFalse(form.is_valid())
                self.assertIn("phone_number", form.errors)

    def test_delivery_address_is_required_when_delivery_is_chosen(self):
        form = CreateOrderForm(
            data=form_data(requires_delivery=NEEDS_DELIVERY, delivery_address="")
        )

        self.assertFalse(form.is_valid())
        self.assertIn("delivery_address", form.errors)

    def test_delivery_address_is_optional_for_pickup(self):
        form = CreateOrderForm(
            data=form_data(requires_delivery=NO_DELIVERY, delivery_address="")
        )

        self.assertTrue(form.is_valid())


class CreateOrderViewTests(TestCase):

    def setUp(self):
        self.user = create_user(username="shopper")
        self.client.login(username="shopper", password=PASSWORD)
        self.product = create_product(price="150.00", quantity=10)
        self.cart = Cart.objects.create(user=self.user, product=self.product, quantity=2)
        self.url = reverse("orders:create_order")

    def test_checkout_requires_a_login(self):
        self.client.logout()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/user/login/", response.url)

    def test_checkout_page_renders_for_a_signed_in_user(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "orders/create_order.html")

    def test_cash_order_is_created_from_the_cart(self):
        response = self.client.post(self.url, form_data())

        self.assertRedirects(response, reverse("user:profile"))
        order = Order.objects.get()
        self.assertEqual(order.user, self.user)
        self.assertTrue(order.payment_on_get)
        self.assertFalse(order.is_paid)

        item = OrderItem.objects.get()
        self.assertEqual(item.order, order)
        self.assertEqual(item.product, self.product)
        self.assertEqual(item.quantity, 2)

    def test_order_items_snapshot_the_name_and_price(self):
        self.product.discount = Decimal("50.00")
        self.product.save(update_fields=["discount"])

        self.client.post(self.url, form_data())

        item = OrderItem.objects.get()
        self.assertEqual(item.name, self.product.name)
        # The price at the time of sale, not whatever the product costs later.
        self.assertEqual(item.price, Decimal("75.00"))

    def test_stock_is_decremented_and_the_cart_emptied(self):
        self.client.post(self.url, form_data())

        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 8)
        self.assertFalse(Cart.objects.filter(user=self.user).exists())

    def test_delivery_details_are_stored(self):
        self.client.post(
            self.url,
            form_data(requires_delivery=NEEDS_DELIVERY, delivery_address="Main St 1"),
        )

        order = Order.objects.get()
        self.assertTrue(order.requires_delivery)
        self.assertEqual(order.delivery_address, "Main St 1")

    def test_invalid_form_creates_nothing(self):
        response = self.client.post(self.url, form_data(phone_number="nope"))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(Cart.objects.filter(user=self.user).exists())

    def test_empty_cart_creates_nothing(self):
        Cart.objects.all().delete()

        response = self.client.post(self.url, form_data())

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Order.objects.exists())

    def test_ordering_more_than_the_stock_rolls_the_whole_checkout_back(self):
        """The whole checkout runs in one transaction.

        A second product that runs out mid-loop must undo the order, the items
        already written for the first product, the stock already taken off it,
        and leave the cart exactly as the customer left it.
        """
        scarce = create_product(quantity=1)
        Cart.objects.create(user=self.user, product=scarce, quantity=5)

        response = self.client.post(self.url, form_data())

        self.assertRedirects(response, self.url)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(OrderItem.objects.exists())

        self.product.refresh_from_db()
        scarce.refresh_from_db()
        self.assertEqual(self.product.quantity, 10)
        self.assertEqual(scarce.quantity, 1)
        self.assertEqual(Cart.objects.filter(user=self.user).count(), 2)


class StripeCheckoutSessionTests(TestCase):

    def setUp(self):
        self.user = create_user(username="shopper", email="shopper@example.com")
        self.client.login(username="shopper", password=PASSWORD)
        self.product = create_product(price="150.00", quantity=10)
        Cart.objects.create(user=self.user, product=self.product, quantity=2)
        self.url = reverse("orders:create_order")
        self.session = mock.Mock(
            id="cs_test_123",
            url="https://checkout.stripe.com/c/pay/cs_test_123",
        )

    def test_online_payment_redirects_to_the_stripe_session(self):
        with mock.patch("stripe.checkout.Session.create", return_value=self.session):
            response = self.client.post(self.url, form_data(payment_on_get=PAY_ONLINE))

        self.assertRedirects(response, self.session.url, fetch_redirect_response=False)

        order = Order.objects.get()
        self.assertEqual(order.status, Order.STATUS_AWAITING_PAYMENT)
        self.assertEqual(order.stripe_session_id, "cs_test_123")
        self.assertFalse(order.is_paid)

    def test_line_items_mirror_the_order(self):
        with mock.patch(
            "stripe.checkout.Session.create", return_value=self.session
        ) as create:
            self.client.post(self.url, form_data(payment_on_get=PAY_ONLINE))

        kwargs = create.call_args.kwargs
        self.assertEqual(kwargs["mode"], "payment")
        self.assertEqual(kwargs["metadata"], {"order_id": Order.objects.get().pk})
        self.assertEqual(len(kwargs["line_items"]), 1)

        line = kwargs["line_items"][0]
        self.assertEqual(line["quantity"], 2)
        # Stripe wants the smallest currency unit: 150.00 UAH -> 15000 kopiykas.
        self.assertEqual(line["price_data"]["unit_amount"], 15000)
        self.assertEqual(line["price_data"]["product_data"]["name"], self.product.name)


class PaymentSuccessTests(TestCase):

    def setUp(self):
        self.user = create_user(username="shopper")
        self.client.login(username="shopper", password=PASSWORD)
        self.order = Order.objects.create(
            user=self.user, phone_number="0631234567", status=Order.STATUS_AWAITING_PAYMENT
        )

    def url(self, order=None, session_id="cs_test_123"):
        target = reverse("orders:payment_success", args=[(order or self.order).pk])
        return f"{target}?session_id={session_id}"

    def stripe_session(self, order=None, payment_status="paid"):
        return mock.Mock(
            payment_status=payment_status,
            metadata={"order_id": str((order or self.order).pk)},
        )

    def test_paid_session_marks_the_order_paid(self):
        with mock.patch(
            "stripe.checkout.Session.retrieve", return_value=self.stripe_session()
        ):
            response = self.client.get(self.url())

        self.assertRedirects(response, reverse("user:profile"))
        self.order.refresh_from_db()
        self.assertTrue(self.order.is_paid)
        self.assertEqual(self.order.status, Order.STATUS_PAID)

    def test_unpaid_session_leaves_the_order_alone(self):
        with mock.patch(
            "stripe.checkout.Session.retrieve",
            return_value=self.stripe_session(payment_status="unpaid"),
        ):
            self.client.get(self.url())

        self.order.refresh_from_db()
        self.assertFalse(self.order.is_paid)

    def test_session_belonging_to_another_order_is_ignored(self):
        someone_elses = Order.objects.create(user=self.user, phone_number="0630000000")

        with mock.patch(
            "stripe.checkout.Session.retrieve",
            return_value=self.stripe_session(order=someone_elses),
        ):
            self.client.get(self.url())

        self.order.refresh_from_db()
        self.assertFalse(self.order.is_paid)

    def test_another_users_order_is_not_reachable(self):
        self.client.logout()
        create_user(username="intruder")
        self.client.login(username="intruder", password=PASSWORD)

        with mock.patch(
            "stripe.checkout.Session.retrieve", return_value=self.stripe_session()
        ):
            response = self.client.get(self.url())

        self.assertEqual(response.status_code, 404)


class PaymentCancelTests(TestCase):

    def setUp(self):
        self.user = create_user(username="shopper")
        self.client.login(username="shopper", password=PASSWORD)
        self.product = create_product(quantity=8)
        self.order = Order.objects.create(
            user=self.user, phone_number="0631234567", status=Order.STATUS_PROCESSING
        )
        OrderItem.objects.create(
            order=self.order,
            product=self.product,
            name=self.product.name,
            price=self.product.price,
            quantity=2,
        )

    def cancel(self, order=None):
        return self.client.get(
            reverse("orders:payment_cancel", args=[(order or self.order).pk])
        )

    def test_cancelling_returns_the_reserved_stock(self):
        response = self.cancel()

        self.assertRedirects(response, reverse("user:profile"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 10)

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.STATUS_CANCELLED)

    def test_a_paid_order_is_never_cancelled_or_restocked(self):
        self.order.is_paid = True
        self.order.status = Order.STATUS_PAID
        self.order.save(update_fields=["is_paid", "status"])

        self.cancel()

        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 8)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.STATUS_PAID)

    def test_another_users_order_cannot_be_cancelled(self):
        self.client.logout()
        create_user(username="intruder")
        self.client.login(username="intruder", password=PASSWORD)

        response = self.cancel()

        self.assertEqual(response.status_code, 404)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 8)


class StripeWebhookTests(TestCase):

    def setUp(self):
        self.user = create_user(username="shopper")
        self.order = Order.objects.create(
            user=self.user, phone_number="0631234567", status=Order.STATUS_AWAITING_PAYMENT
        )
        self.url = reverse("orders:stripe_webhook")

    def post(self, payload=None):
        return self.client.post(
            self.url,
            data=json.dumps(payload or {}),
            content_type="application/json",
            headers={"stripe-signature": "t=1,v1=whatever"},
        )

    def completed_event(self, order=None):
        return {
            "type": "checkout.session.completed",
            "data": {
                "object": {"metadata": {"order_id": str((order or self.order).pk)}}
            },
        }

    def test_get_is_rejected(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)

    def test_a_forged_signature_is_rejected(self):
        with mock.patch(
            "stripe.Webhook.construct_event",
            side_effect=stripe.error.SignatureVerificationError("bad", "t=1,v1=bad"),
        ):
            response = self.post()

        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.assertFalse(self.order.is_paid)

    def test_a_malformed_payload_is_rejected(self):
        with mock.patch(
            "stripe.Webhook.construct_event", side_effect=ValueError("not json")
        ):
            response = self.post()

        self.assertEqual(response.status_code, 400)

    def test_completed_checkout_marks_the_order_paid(self):
        with mock.patch(
            "stripe.Webhook.construct_event", return_value=self.completed_event()
        ):
            response = self.post()

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertTrue(self.order.is_paid)
        self.assertEqual(self.order.status, Order.STATUS_PAID)

    def test_a_replayed_event_does_not_overwrite_a_later_status(self):
        """Stripe retries webhooks, so the same event can arrive twice.

        By then the order may have moved on - the second delivery must not
        drag it back to "just paid".
        """
        with mock.patch(
            "stripe.Webhook.construct_event", return_value=self.completed_event()
        ):
            self.post()

            self.order.refresh_from_db()
            self.order.status = SHIPPED
            self.order.save(update_fields=["status"])

            response = self.post()

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertTrue(self.order.is_paid)
        self.assertEqual(self.order.status, SHIPPED)

    def test_an_unrelated_event_type_is_acknowledged_but_ignored(self):
        event = {"type": "payment_intent.created", "data": {"object": {"metadata": {}}}}

        with mock.patch("stripe.Webhook.construct_event", return_value=event):
            response = self.post()

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertFalse(self.order.is_paid)

    def test_an_event_without_metadata_is_acknowledged(self):
        event = {"type": "checkout.session.completed", "data": {"object": {"metadata": None}}}

        with mock.patch("stripe.Webhook.construct_event", return_value=event):
            response = self.post()

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertFalse(self.order.is_paid)
