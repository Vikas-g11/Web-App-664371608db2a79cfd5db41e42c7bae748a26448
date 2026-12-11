from django.shortcuts import render


def index(request):
    context: dict = {
        'title': 'Treasure Chest - Home',
    }
    return render(request, 'main/index.html', context)

def about(request):
    context: dict = {
        'title': 'Treasure Chest - About us',
    }
    return render(request, 'main/about.html', context)

def delivery(request):
    context: dict = {
        'title': 'Treasure Chest - Delivery',
    }
    return render(request, 'main/delivery.html', context)

def contact(request):
    context: dict = {
        'title': 'Treasure Chest - Contact',
    }
    return render(request, 'main/contact.html', context)
