from django.db.models import Prefetch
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
from barter_details.models import Barter, Bid
from keranjang.models import CartItem
from profile_post.models import BarterOffer, BarterReview
from profile_post.views import _get_user_contact


AUTH_CLASSES = [TokenAuthentication, SessionAuthentication]


def user_cart_queryset(user):
    return (
        CartItem.objects.filter(user=user)
        .select_related(
            "barter",
            "barter__owner",
            "barter__owner__profile",
        )
        .prefetch_related(
            Prefetch(
                "barter__offers",
                queryset=BarterOffer.objects.filter(offerer=user).order_by(
                    "-is_selected", "-created_at", "-pk"
                ),
                to_attr="cart_user_offers",
            ),
            Prefetch(
                "barter__bids_received",
                queryset=Bid.objects.filter(bidder=user).order_by(
                    "-created_at", "-pk"
                ),
                to_attr="cart_user_bids",
            ),
            Prefetch(
                "barter__reviews",
                queryset=BarterReview.objects.filter(
                    reviewer=user,
                    role=BarterReview.RoleChoices.OFFERER_TO_OWNER,
                ),
                to_attr="cart_user_reviews",
            ),
        )
    )


def resolve_user_cart_state(barter, user):
    offers = getattr(barter, "cart_user_offers", None)
    if offers is None:
        offers = list(
            BarterOffer.objects.filter(post=barter, offerer=user).order_by(
                "-is_selected", "-created_at", "-pk"
            )
        )
    bids = getattr(barter, "cart_user_bids", None)
    if bids is None:
        bids = list(
            Bid.objects.filter(target=barter, bidder=user).order_by(
                "-created_at", "-pk"
            )
        )
    reviews = getattr(barter, "cart_user_reviews", None)
    if reviews is None:
        reviews = list(
            BarterReview.objects.filter(
                post=barter,
                reviewer=user,
                role=BarterReview.RoleChoices.OFFERER_TO_OWNER,
            )
        )

    selected_offer = next((offer for offer in offers if offer.is_selected), None)
    accepted_bid = next(
        (bid for bid in bids if bid.status == Bid.Status.ACCEPTED), None
    )
    is_selected_offerer = (selected_offer is not None) or (accepted_bid is not None)

    if is_selected_offerer:
        has_user_offered = True
        user_offer_status = "selected"
    elif any(bid.status == Bid.Status.PENDING for bid in bids) or (
        not bids and bool(offers)
    ):
        if barter.status == Barter.StatusChoices.BARTERED:
            has_user_offered = False
            user_offer_status = "rejected"
        else:
            has_user_offered = True
            user_offer_status = "pending"
    elif any(bid.status == Bid.Status.REJECTED for bid in bids):
        has_user_offered = False
        user_offer_status = "rejected"
    else:
        has_user_offered = False
        user_offer_status = ""

    review = next(iter(reviews), None)
    return {
        "selected_offer": selected_offer,
        "has_user_offered": has_user_offered,
        "user_offer_status": user_offer_status,
        "is_selected_offerer": is_selected_offerer,
        "review": review,
    }


class CartItemSerializer(serializers.ModelSerializer):
    barter_id = serializers.UUIDField(source="barter.id", read_only=True)
    barter = BarterSerializer(read_only=True)
    owner_username = serializers.CharField(
        source="barter.owner.username",
        read_only=True,
    )
    owner_name = serializers.SerializerMethodField()
    owner_contact = serializers.SerializerMethodField()
    has_user_offered = serializers.SerializerMethodField()
    user_offer_status = serializers.SerializerMethodField()
    is_selected_offerer = serializers.SerializerMethodField()
    to_owner_review = serializers.SerializerMethodField()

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
            "has_user_offered",
            "user_offer_status",
            "is_selected_offerer",
            "to_owner_review",
        ]
        read_only_fields = fields

    def _state(self, obj):
        cache = getattr(obj, "_cached_cart_state", None)
        if cache is None:
            request = self.context.get("request")
            user = getattr(request, "user", None) or obj.user
            cache = resolve_user_cart_state(obj.barter, user)
            obj._cached_cart_state = cache
        return cache

    def get_owner_name(self, obj):
        owner = obj.barter.owner
        return owner.get_full_name() or owner.username

    def get_owner_contact(self, obj):
        return _get_user_contact(obj.barter.owner)

    def get_has_user_offered(self, obj):
        return self._state(obj)["has_user_offered"]

    def get_user_offer_status(self, obj):
        return self._state(obj)["user_offer_status"]

    def get_is_selected_offerer(self, obj):
        return self._state(obj)["is_selected_offerer"]

    def get_to_owner_review(self, obj):
        review = self._state(obj)["review"]
        if review is None:
            return None
        return {"rating": review.rating, "comment": review.comment}


class CartFavoriteSerializer(serializers.Serializer):
    is_favorite = serializers.BooleanField()


def cart_list_response(request):
    items = user_cart_queryset(request.user).order_by("-is_favorite", "-created_at")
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
