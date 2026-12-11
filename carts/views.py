from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string

from carts.models import Cart
from carts.utils import get_user_carts
from goods.models import Product
from django.urls import reverse

def render_cart_partials(request, context):
    modal_html = render_to_string(
        "carts/includes/included_cart_modal.html",
        context,
        request=request
    )
    page_html = render_to_string(
        "carts/includes/included_cart_page.html",
        context,
        request=request
    )
    return modal_html, page_html



def cart_add(request):

    product_id = request.POST.get("product_id")
    product = get_object_or_404(Product, id=product_id)

    if request.user.is_authenticated:
        carts = Cart.objects.filter(user=request.user, product=product)
    else:
        if not request.session.session_key:
            request.session.create()
        carts = Cart.objects.filter(
            session_key=request.session.session_key, product=product)

    cart = carts.first()
    current_quantity = cart.quantity if cart else 0

    if current_quantity + 1 > product.quantity:
        user_cart = get_user_carts(request)
        context = {"carts": user_cart}
        modal_html, page_html = render_cart_partials(request, context)
        return JsonResponse({
            "message": f"Not enough stock left. Only {product.quantity} available",
            "cart_items_html_modal": modal_html,
            "cart_items_html_page": page_html,
            "cart_total_quantity": user_cart.total_quantity(),
        }, status=400)

    if cart:
        cart.quantity += 1
        cart.save()
    elif request.user.is_authenticated:
        Cart.objects.create(user=request.user, product=product, quantity=1)
    else:
        Cart.objects.create(session_key=request.session.session_key, product=product, quantity=1)

    user_cart = get_user_carts(request)
    context = {"carts": user_cart}
    modal_html, page_html = render_cart_partials(request, context)

    response_data = {
        "message": "Added to your cart",
        "cart_items_html_modal": modal_html,
        "cart_items_html_page": page_html,
        "cart_total_quantity": user_cart.total_quantity(),
    }
    return JsonResponse(response_data)

def cart_change(request):
    cart_id = request.POST.get("cart_id")
    quantity = request.POST.get("quantity")

    # Look the line up inside the requester's own cart: a bare lookup by id
    # let anyone edit someone else's basket by guessing the number.
    cart = get_object_or_404(get_user_carts(request), id=cart_id)

    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        quantity = cart.quantity

    if quantity < 1:
        quantity = 1

    if quantity > cart.product.quantity:
        quantity = cart.product.quantity

    cart.quantity = quantity
    cart.save()

    user_cart = get_user_carts(request)

    context = {"carts": user_cart}

    # if referer page is create_order add key orders: True to context
    referer = request.META.get("HTTP_REFERER") or ""
    if reverse("orders:create_order") in referer:
        context["order"] = True

    modal_html, page_html = render_cart_partials(request, context)

    response_data = {
        "message": "Quantity updated",
        "cart_items_html_modal": modal_html,
        "cart_items_html_page": page_html,
        "quantity": quantity,
        "cart_total_quantity": user_cart.total_quantity(),
    }

    return JsonResponse(response_data)

def cart_remove(request):

    cart_id = request.POST.get("cart_id")
    cart = get_object_or_404(get_user_carts(request), id=cart_id)
    quantity = cart.quantity
    cart.delete()

    user_cart = get_user_carts(request)

    context = {"carts": user_cart}

    # if referer page is create_order add key orders: True to context
    referer = request.META.get("HTTP_REFERER") or ""
    if reverse("orders:create_order") in referer:
        context["order"] = True

    modal_html, page_html = render_cart_partials(request, context)

    response_data = {
        "message": "Removed from your cart",
        "cart_items_html_modal": modal_html,
        "cart_items_html_page": page_html,
        "quantity_deleted": quantity,
        "cart_total_quantity": user_cart.total_quantity(),
    }

    return JsonResponse(response_data)