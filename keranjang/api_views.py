from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from barter_details.barter_serializer import BarterSerializer
from keranjang.models import CartItem
from profile_post.views import _get_user_contact


AUTH_CLASSES = [TokenAuthentication, SessionAuthentication]


class CartItemSerializer(serializers.ModelSerializer):
    barter_id = serializers.UUIDField(source="barter.id", read_only=True)
    barter = BarterSerializer(read_only=True)
    owner_username = serializers.CharField(
        source="barter.owner.username",
        read_only=True,
    )
    owner_name = serializers.SerializerMethodField()
    owner_contact = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = [
            "id",
            "barter_id",
            "is_favorite",
            "created_at",
            "barter",
            "owner_username",
            "owner_name",
            "owner_contact",
        ]
        read_only_fields = fields

    def get_owner_name(self, obj):
        owner = obj.barter.owner
        return owner.get_full_name() or owner.username

    def get_owner_contact(self, obj):
        return _get_user_contact(obj.barter.owner)


class CartFavoriteSerializer(serializers.Serializer):
    is_favorite = serializers.BooleanField()


def cart_list_response(request):
    items = (
        CartItem.objects.filter(user=request.user)
        .select_related("barter", "barter__owner", "barter__owner__profile")
        .order_by("-is_favorite", "-created_at")
    )
    search_query = request.query_params.get("q", "").strip()
    if search_query:
        items = items.filter(barter__title__icontains=search_query)

    location_query = request.query_params.get("location", "").strip()
    if location_query:
        items = items.filter(barter__item_location__icontains=location_query)

    serializer = CartItemSerializer(items, many=True, context={"request": request})
    return Response(serializer.data, status=status.HTTP_200_OK)


@api_view(["DELETE"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def cart_remove(request, barter_id):
    item = get_object_or_404(CartItem, user=request.user, barter_id=barter_id)
    item.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def cart_toggle_favorite(request, barter_id):
    item = get_object_or_404(CartItem, user=request.user, barter_id=barter_id)
    if "is_favorite" in request.data:
        serializer = CartFavoriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item.is_favorite = serializer.validated_data["is_favorite"]
    else:
        item.is_favorite = not item.is_favorite
    item.save(update_fields=["is_favorite"])
    message = (
        "Barang berhasil ditambahkan ke favorit."
        if item.is_favorite
        else "Barang dihapus dari favorit."
    )
    return Response(
        {
            "success": True,
            "id": item.id,
            "barter_id": str(item.barter_id),
            "is_favorite": item.is_favorite,
            "message": message,
        },
        status=status.HTTP_200_OK,
    )
