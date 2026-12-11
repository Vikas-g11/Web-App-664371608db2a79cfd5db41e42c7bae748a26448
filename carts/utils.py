from django.db import transaction

from carts.models import Cart


def get_user_carts(request):
    if request.user.is_authenticated:
        return Cart.objects.filter(user=request.user).select_related('product')

    if not request.session.session_key:
        request.session.create()
    return Cart.objects.filter(session_key=request.session.session_key).select_related('product')


@transaction.atomic
def merge_session_cart(session_key, user):
    """Hand a guest basket over to the account that just signed in.

    A guest line for a product the account already holds is folded into the
    existing line instead of being kept alongside it, which used to show the
    same product twice in the cart.
    """
    if not session_key:
        return

    guest_carts = Cart.objects.filter(session_key=session_key).select_related('product')
    owned_carts = {cart.product_id: cart for cart in Cart.objects.filter(user=user)}

    for guest_cart in guest_carts:
        owned_cart = owned_carts.get(guest_cart.product_id)

        if owned_cart is None:
            guest_cart.user = user
            guest_cart.session_key = None
            guest_cart.save(update_fields=['user', 'session_key'])
            owned_carts[guest_cart.product_id] = guest_cart
            continue

        # Merged lines are capped at what is actually on the shelf, so the
        # merge cannot hand the checkout a quantity it would only reject.
        merged_quantity = owned_cart.quantity + guest_cart.quantity
        owned_cart.quantity = max(1, min(merged_quantity, guest_cart.product.quantity))
        owned_cart.save(update_fields=['quantity'])
        guest_cart.delete()
