from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from app.testing import PASSWORD, create_google_app, create_product, create_user
from carts.models import Cart
from orders.models import Order

User = get_user_model()


class AuthPageMixin:
    """The login and registration templates need a Google SocialApp to render."""

    @classmethod
    def setUpTestData(cls):
        create_google_app()


class GuestCartMergeTests(AuthPageMixin, TestCase):
    """A basket built before signing in must survive the sign-in."""

    def setUp(self):
        self.product = create_product(quantity=5)

    def fill_guest_cart(self):
        self.client.post(reverse("cart:cart_add"), {"product_id": self.product.id})
        return Cart.objects.get(session_key=self.client.session.session_key)

    def test_guest_cart_is_claimed_on_login(self):
        user = create_user()
        cart = self.fill_guest_cart()
        self.assertIsNone(cart.user)

        self.client.post(
            reverse("user:login"),
            {"username": user.username, "password": PASSWORD},
        )

        cart.refresh_from_db()
        self.assertEqual(cart.user, user)

    def test_guest_cart_is_claimed_on_registration(self):
        cart = self.fill_guest_cart()

        self.client.post(
            reverse("user:registration"),
            {
                "first_name": "Test",
                "last_name": "User",
                "username": "newcomer",
                "email": "newcomer@example.com",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )

        cart.refresh_from_db()
        self.assertEqual(cart.user, User.objects.get(username="newcomer"))

    def test_merged_line_stops_belonging_to_the_old_session(self):
        user = create_user()
        cart = self.fill_guest_cart()

        self.client.post(
            reverse("user:login"),
            {"username": user.username, "password": PASSWORD},
        )

        cart.refresh_from_db()
        self.assertIsNone(cart.session_key)

    def test_a_product_already_in_the_account_is_folded_into_one_line(self):
        """The guest basket used to be re-pointed at the account wholesale.

        A product the account already held then appeared twice in the cart,
        as two separate lines for the same thing.
        """
        user = create_user()
        Cart.objects.create(user=user, product=self.product, quantity=1)
        self.fill_guest_cart()

        self.client.post(
            reverse("user:login"),
            {"username": user.username, "password": PASSWORD},
        )

        lines = Cart.objects.filter(user=user, product=self.product)
        self.assertEqual(lines.count(), 1)
        self.assertEqual(lines.get().quantity, 2)

    def test_a_merged_line_never_exceeds_the_available_stock(self):
        user = create_user()
        Cart.objects.create(user=user, product=self.product, quantity=4)
        self.fill_guest_cart()
        self.product.quantity = 4
        self.product.save(update_fields=["quantity"])

        self.client.post(
            reverse("user:login"),
            {"username": user.username, "password": PASSWORD},
        )

        self.assertEqual(Cart.objects.get(user=user).quantity, 4)

    def test_products_the_account_does_not_have_are_carried_over(self):
        user = create_user()
        other_product = create_product(quantity=5)
        Cart.objects.create(user=user, product=other_product, quantity=1)
        self.fill_guest_cart()

        self.client.post(
            reverse("user:login"),
            {"username": user.username, "password": PASSWORD},
        )

        self.assertEqual(Cart.objects.filter(user=user).count(), 2)
        self.assertEqual(Cart.objects.filter(user=user).total_quantity(), 2)

    def test_failed_login_leaves_the_cart_with_the_session(self):
        create_user(username="owner")
        cart = self.fill_guest_cart()

        self.client.post(
            reverse("user:login"),
            {"username": "owner", "password": "wrong-password"},
        )

        cart.refresh_from_db()
        self.assertIsNone(cart.user)


class LoginTests(AuthPageMixin, TestCase):

    def setUp(self):
        self.user = create_user(username="shopper")

    def test_login_page_renders(self):
        response = self.client.get(reverse("user:login"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "users/login.html")

    def test_valid_credentials_sign_the_user_in(self):
        response = self.client.post(
            reverse("user:login"),
            {"username": "shopper", "password": PASSWORD},
        )

        self.assertRedirects(response, reverse("main:index"))
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.id))

    def test_invalid_credentials_redisplay_the_form(self):
        response = self.client.post(
            reverse("user:login"),
            {"username": "shopper", "password": "wrong-password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_next_parameter_is_honoured(self):
        response = self.client.post(
            reverse("user:login"),
            {
                "username": "shopper",
                "password": PASSWORD,
                "next": reverse("user:profile"),
            },
        )

        self.assertRedirects(response, reverse("user:profile"))

    def test_next_cannot_bounce_the_user_straight_back_out(self):
        response = self.client.post(
            reverse("user:login"),
            {
                "username": "shopper",
                "password": PASSWORD,
                "next": reverse("user:logout"),
            },
        )

        self.assertRedirects(response, reverse("main:index"))


class RegistrationTests(AuthPageMixin, TestCase):

    def test_registration_page_renders(self):
        response = self.client.get(reverse("user:registration"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "users/registration.html")

    def post(self, **overrides):
        data = {
            "first_name": "Test",
            "last_name": "User",
            "username": "newcomer",
            "email": "newcomer@example.com",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(overrides)
        return self.client.post(reverse("user:registration"), data)

    def test_registration_creates_the_user_and_signs_them_in(self):
        response = self.post()

        self.assertRedirects(response, reverse("main:index"))
        user = User.objects.get(username="newcomer")
        self.assertEqual(self.client.session["_auth_user_id"], str(user.id))

    def test_mismatched_passwords_are_rejected(self):
        response = self.post(password2="something-else")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="newcomer").exists())

    def test_duplicate_username_is_rejected(self):
        create_user(username="newcomer")

        self.post()

        self.assertEqual(User.objects.filter(username="newcomer").count(), 1)


class ProfileTests(AuthPageMixin, TestCase):

    def setUp(self):
        self.user = create_user(username="shopper")
        self.client.login(username="shopper", password=PASSWORD)

    def test_profile_requires_a_login(self):
        self.client.logout()

        response = self.client.get(reverse("user:profile"))

        self.assertRedirects(
            response, "/user/login/?next=" + reverse("user:profile")
        )

    def test_profile_lists_only_the_signed_in_users_orders(self):
        mine = Order.objects.create(user=self.user, phone_number="0631234567")
        Order.objects.create(user=create_user(), phone_number="0639999999")

        response = self.client.get(reverse("user:profile"))

        self.assertEqual(list(response.context["orders"]), [mine])

    def test_orders_are_listed_newest_first(self):
        older = Order.objects.create(user=self.user, phone_number="0631234567")
        newer = Order.objects.create(user=self.user, phone_number="0631234567")

        response = self.client.get(reverse("user:profile"))

        self.assertEqual(list(response.context["orders"]), [newer, older])

    def test_profile_can_be_updated(self):
        response = self.client.post(
            reverse("user:profile"),
            {
                "first_name": "Updated",
                "last_name": "Name",
                "username": "shopper",
                "email": "updated@example.com",
            },
        )

        self.assertRedirects(response, reverse("user:profile"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Updated")
        self.assertEqual(self.user.email, "updated@example.com")


class LogoutTests(TestCase):

    def test_logout_clears_the_session_and_returns_home(self):
        create_user(username="shopper")
        self.client.login(username="shopper", password=PASSWORD)

        response = self.client.get(reverse("user:logout"))

        self.assertRedirects(response, reverse("main:index"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_a_login(self):
        response = self.client.get(reverse("user:logout"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/user/login/", response.url)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PasswordResetTests(TestCase):

    def setUp(self):
        self.user = create_user(username="shopper", email="shopper@example.com")

    def test_reset_form_renders(self):
        response = self.client.get(reverse("user:password_reset"))

        self.assertEqual(response.status_code, 200)

    def request_reset(self, email="shopper@example.com"):
        return self.client.post(reverse("user:password_reset"), {"email": email})

    def test_known_address_receives_a_reset_link(self):
        response = self.request_reset()

        self.assertRedirects(response, reverse("user:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("shopper@example.com", mail.outbox[0].to)
        self.assertIn("/user/reset/", mail.outbox[0].body)

    def test_emailed_link_actually_sets_a_new_password(self):
        """The reset URLs live under the `user` namespace.

        Django's stock email template reverses the un-namespaced name
        `password_reset_confirm`, which does not exist here - so requesting a
        reset used to raise NoReverseMatch and no email was ever sent.
        """
        self.request_reset()
        link = next(
            line.strip()
            for line in mail.outbox[0].body.splitlines()
            if "/user/reset/" in line
        )
        new_password = "An0ther-Str0ng-Pass!7"

        # The confirm view swaps the token for a session-held one and redirects.
        response = self.client.get(link)
        response = self.client.post(
            response.url,
            {"new_password1": new_password, "new_password2": new_password},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))

    def test_unknown_address_is_not_told_it_is_unknown(self):
        response = self.client.post(
            reverse("user:password_reset"),
            {"email": "nobody@example.com"},
        )

        # Same redirect as a hit, and nothing sent: no account enumeration.
        self.assertRedirects(response, reverse("user:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)
