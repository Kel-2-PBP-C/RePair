from django.urls import path
from barter_details import api_views
from keranjang import api_views as keranjang_api_views

app_name = "barter_details_api"

urlpatterns = [
    path("bids/", api_views.bid_list, name="bid-list"),
    path("bids/<uuid:pk>/", api_views.bid_detail, name="bid-detail"),
    path("bids/<uuid:pk>/accept/", api_views.bid_accept, name="bid-accept"),
    path("bids/<uuid:pk>/reject/", api_views.bid_reject, name="bid-reject"),
    path("barters/<uuid:pk>/", api_views.barter_detail_api, name="barter-detail"),
    path("cart/", api_views.cart_add, name="cart-add"),
    path(
        "cart/<uuid:barter_id>/",
        keranjang_api_views.cart_remove,
        name="cart-remove",
    ),
    path(
        "cart/<uuid:barter_id>/favorite/",
        keranjang_api_views.cart_toggle_favorite,
        name="cart-toggle-favorite",
    ),
]