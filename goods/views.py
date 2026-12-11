from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from goods.models import Product
from goods.utils import q_search

def catalog(request, category_slug=None):
    page = request.GET.get('page', 1)
    on_sale = request.GET.get('on_sale', None)
    order_by = request.GET.get('order_by', None)
    query = request.GET.get('q', None)

    if category_slug == 'all':
        goods = Product.objects.all()
    elif query:
        goods = q_search(query)
    else:
        goods = Product.objects.filter(category__slug=category_slug)

    if on_sale:
        goods = goods.filter(discount__gt=0)

    if order_by and order_by != "default":
        goods = goods.order_by(order_by)

    paginator = Paginator(goods, 6)
    # get_page, not page: a hand-typed or crawled ?page=abc / ?page=999 used to
    # raise straight out of the view and return a 500.
    current_page = paginator.get_page(page)

    context = {
        'title': 'Treasure Chest - Catalogue',
        'goods': current_page,
        'slug_url': category_slug,
    }

    return render(request, 'goods/catalog.html', context)


def product(request, product_slug):
    # Slugs changed when the catalogue was translated, so links to the old ones
    # need a 404 rather than an unhandled DoesNotExist.
    product = get_object_or_404(Product, slug=product_slug)

    context = {
        'title': f'Treasure Chest - {product.name}',
        'product': product,
    }

    return render(request, "goods/product.html", context)