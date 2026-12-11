import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.forms import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from carts.models import Cart
from orders.forms import CreateOrderForm
from orders.models import Order, OrderItem

stripe.api_key = settings.STRIPE_SECRET_KEY
stripe.api_version = settings.STRIPE_API_VERSION


def create_stripe_checkout_session(request, order):
    line_items = [
        {
            "price_data": {
                "currency": "uah",
                "product_data": {"name": item.name},
                "unit_amount": int(item.price * 100),
            },
            "quantity": item.quantity,
        }
        for item in order.orderitem_set.all()
    ]

    session = stripe.checkout.Session.create(
        mode="payment",
        payment_method_types=["card"],
        line_items=line_items,
        customer_email=request.user.email or None,
        metadata={"order_id": order.pk},
        success_url=request.build_absolute_uri(
            reverse("orders:payment_success", args=[order.pk])
        ) + "?session_id={CHECKOUT_SESSION_ID}",
        cancel_url=request.build_absolute_uri(
            reverse("orders:payment_cancel", args=[order.pk])
        ),
    )

    order.stripe_session_id = session.id
    order.save(update_fields=["stripe_session_id"])
    return session


@login_required
def create_order(request):
        if request.method == 'POST':
            form = CreateOrderForm(data=request.POST)
            if form.is_valid():
                try:
                    with transaction.atomic():
                        user = request.user
                        cart_items = Cart.objects.filter(user=user)

                        if cart_items.exists():
                            # Create the order
                            order = Order.objects.create(
                                user=user,
                                phone_number=form.cleaned_data['phone_number'],
                                requires_delivery=form.cleaned_data['requires_delivery'],
                                delivery_address=form.cleaned_data['delivery_address'],
                                payment_on_get=form.cleaned_data['payment_on_get'],
                            )
                            # Create the ordered items
                            for cart_item in cart_items:
                                product=cart_item.product
                                name=cart_item.product.name
                                price=cart_item.product.sell_price()
                                quantity=cart_item.quantity


                                if product.quantity < quantity:
                                    raise ValidationError(
                                        f'Not enough {name} in stock. '
                                        f'Only {product.quantity} available.'
                                    )

                                OrderItem.objects.create(
                                    order=order,
                                    product=product,
                                    name=name,
                                    price=price,
                                    quantity=quantity,
                                )
                                product.quantity -= quantity
                                product.save()

                            # The cart has become the order, so empty it
                            cart_items.delete()

                            # payment_on_get == "1" -> cash or card on delivery
                            if form.cleaned_data['payment_on_get'] == '1':
                                messages.success(request, 'Your order has been placed!')
                                return redirect('user:profile')

                            # payment_on_get == "0" -> pay online by card through Stripe
                            order.status = Order.STATUS_AWAITING_PAYMENT
                            order.save(update_fields=['status'])
                            session = create_stripe_checkout_session(request, order)
                            return redirect(session.url, permanent=False)
                except ValidationError as e:
                    messages.error(request, str(e))
                    return redirect('orders:create_order')
        else:
            initial = {
                'first_name': request.user.first_name,
                'last_name': request.user.last_name,
                }

            form = CreateOrderForm(initial=initial)

        context = {
            'title': 'Treasure Chest - Checkout',
            'form': form,
            'order': True,
        }
        return render(request, 'orders/create_order.html', context=context)


@login_required
def payment_success(request, order_id):
    order = get_object_or_404(Order, pk=order_id, user=request.user)
    session_id = request.GET.get('session_id')

    if session_id:
        session = stripe.checkout.Session.retrieve(session_id)
        if session.payment_status == 'paid' and session.metadata["order_id"] == str(order.pk):
            order.is_paid = True
            order.status = Order.STATUS_PAID
            order.save(update_fields=['is_paid', 'status'])

    if order.is_paid:
        messages.success(request, 'Payment successful. Your order has been placed.')
    else:
        messages.warning(request, 'We could not confirm the payment yet. If you were charged, the status will update automatically within a few minutes.')

    return redirect('user:profile')


@login_required
def payment_cancel(request, order_id):
    order = get_object_or_404(Order, pk=order_id, user=request.user)

    if not order.is_paid:
        with transaction.atomic():
            for item in order.orderitem_set.all():
                if item.product:
                    item.product.quantity += item.quantity
                    item.product.save(update_fields=['quantity'])
            order.status = Order.STATUS_CANCELLED
            order.save(update_fields=['status'])

    messages.warning(request, 'Payment cancelled. The order was cancelled and the items returned to stock.')
    return redirect('user:profile')


@csrf_exempt
@require_POST
def stripe_webhook(request):
    payload = request.body
    sig_header = request.META.get('HTTP_STRIPE_SIGNATURE')

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )
    except (ValueError, stripe.error.SignatureVerificationError):
        return HttpResponse(status=400)

    if event['type'] == 'checkout.session.completed':
        session = event['data']['object']
        order_id = session["metadata"]["order_id"] if session["metadata"] else None

        if order_id:
            Order.objects.filter(pk=order_id, is_paid=False).update(
                is_paid=True, status=Order.STATUS_PAID
            )

    return HttpResponse(status=200)
