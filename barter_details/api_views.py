from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.decorators import (api_view, authentication_classes, permission_classes,)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from barter_details.bid_serializer import (
    BidSerializer,
    create_offer_from_bid,
    find_matching_offer,
    get_barter_viewer_state,
)
from barter_details.models import Barter, Bid
from rest_framework.permissions import AllowAny
from barter_details.barter_serializer import BarterSerializer, owner_data
from django.core.exceptions import ValidationError
from keranjang.api_views import cart_list_response
from keranjang.models import CartItem
from profile_post.views import _get_offer_contact

AUTH_CLASSES = [TokenAuthentication, SessionAuthentication]

def _visible_bids(user):
    """Bid yang boleh dilihat user: bid miliknya, atau bid masuk ke barangnya."""
    return (
        Bid.objects.select_related("target", "bidder", "bidder__profile")
        .filter(Q(bidder=user) | Q(target__owner=user))
        .order_by("-created_at")
    )

@api_view(["GET", "POST"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def bid_list(request):
    if request.method == "GET":
        bids = _visible_bids(request.user)

        target = request.query_params.get("target", "").strip()
        if target:
            bids = bids.filter(target_id=target)

        bid_status = request.query_params.get("status", "").strip()
        if bid_status:
            bids = bids.filter(status=bid_status)

        mine = request.query_params.get("mine", "").strip().lower()
        if mine in ("1", "true"):
            bids = bids.filter(bidder=request.user)

        serializer = BidSerializer(bids, many=True, context={"request": request})
        return Response(serializer.data)

    serializer = BidSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        serializer.save()
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["GET", "PATCH", "DELETE"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def bid_detail(request, pk):
    bid = get_object_or_404(_visible_bids(request.user), pk=pk)

    if request.method == "GET":
        return Response(BidSerializer(bid, context={"request": request}).data)
    
    if bid.bidder_id != request.user.id:
        return Response(
            {"detail": "Hanya penawar yang bisa mengubah atau menghapus penawaran."},
            status=status.HTTP_403_FORBIDDEN,
        )
    if bid.status != Bid.Status.PENDING:
        return Response(
            {"detail": "Penawaran yang sudah diproses tidak bisa diubah."},
            status=status.HTTP_409_CONFLICT,
        )

    if request.method == "DELETE":
        with transaction.atomic():
            matching_offer = find_matching_offer(bid, fallback=True)
            if matching_offer is not None:
                matching_offer.delete()
            bid.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = BidSerializer(
        bid, data=request.data, partial=True, context={"request": request},
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)

def _respond_to_bid(request, pk, new_status):
    with transaction.atomic():
        bid = get_object_or_404(
            Bid.objects.select_for_update().select_related("target"), pk=pk,
        )
        barter = bid.target

        if barter.owner_id != request.user.id:
            return Response(
                {"detail": "Hanya pemilik barang yang bisa merespons penawaran."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if bid.status != Bid.Status.PENDING:
            return Response(
                {"detail": "Penawaran ini sudah diproses."},
                status=status.HTTP_409_CONFLICT,
            )
        if barter.status == Barter.StatusChoices.BARTERED:
            return Response(
                {"detail": "Barang ini sudah dibarter."},
                status=status.HTTP_409_CONFLICT,
            )

        bid.status = new_status
        bid.save()

        if new_status == Bid.Status.ACCEPTED:
            Bid.objects.filter(
                target=barter, status=Bid.Status.PENDING,
            ).exclude(pk=bid.pk).update(status=Bid.Status.REJECTED)

            matching_offer = find_matching_offer(bid, fallback=True)
            if matching_offer is None:
                matching_offer = create_offer_from_bid(bid)
            barter.offers.update(is_selected=False)
            matching_offer.is_selected = True
            matching_offer.save(update_fields=["is_selected"])

            barter.status = Barter.StatusChoices.BARTERED
            barter.completed_at = timezone.now()
            barter.is_profile_post = True
            barter.save(update_fields=["status", "completed_at", "is_profile_post", "updated_at"])
        else:
            matching_offer = find_matching_offer(bid)
            if matching_offer is not None and matching_offer.is_selected:
                matching_offer.is_selected = False
                matching_offer.save(update_fields=["is_selected"])

    return Response(BidSerializer(bid, context={"request": request}).data)

@api_view(["POST"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def bid_accept(request, pk):
    return _respond_to_bid(request, pk, Bid.Status.ACCEPTED)

@api_view(["POST"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def bid_reject(request, pk):
    return _respond_to_bid(request, pk, Bid.Status.REJECTED)

def _serialize_review(review):
    if review is None:
        return None
    return {"rating": review.rating, "comment": review.comment}


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([AllowAny])
def barter_detail_api(request, pk):
    barter = get_object_or_404(
        Barter.objects.select_related("owner", "owner__profile"), pk=pk,
    )
    other_items = (
        Barter.objects.filter(owner=barter.owner, status=Barter.StatusChoices.AVAILABLE)
        .exclude(pk=pk)[:6]
    )
    context = {"request": request}
    state = get_barter_viewer_state(barter, request.user)
    selected_offer_obj = state["selected_offer_obj"]
    selected_offer_data = None
    if (state["is_owner"] or state["is_selected_offerer"]) and selected_offer_obj is not None:
        selected_offer_data = {
            "id": selected_offer_obj.pk,
            "offerer_name": (
                selected_offer_obj.offerer.get_full_name()
                or selected_offer_obj.offerer.username
            ),
            "offerer_contact": _get_offer_contact(selected_offer_obj),
            "offered_item_title": selected_offer_obj.offered_item_title,
            "offered_item_description": selected_offer_obj.offered_item_description,
        }

    reviews_data = None
    if state["is_owner"] or (
        state["is_selected_offerer"] and barter.status == Barter.StatusChoices.BARTERED
    ):
        reviews_data = {
            "to_offerer": _serialize_review(state["owner_to_offerer_review"]),
            "to_owner": _serialize_review(state["offerer_to_owner_review"]),
        }

    return Response({
        "barter": BarterSerializer(barter, context=context).data,
        "owner": owner_data(barter.owner),
        "is_owner": state["is_owner"],
        "other_items": BarterSerializer(other_items, many=True, context=context).data,
        "in_cart": state["in_cart"],
        "user_has_offered": state["user_has_offered"],
        "is_selected_offerer": state["is_selected_offerer"],
        "my_offer": (
            BidSerializer(state["active_bid"], context=context).data
            if state["active_bid"] is not None
            else None
        ),
        "selected_offer": selected_offer_data,
        "reviews": reviews_data,
    })

@api_view(["GET", "POST"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def cart_add(request):
    if request.method == "GET":
        return cart_list_response(request)

    barter_id = request.data.get("barter") or request.data.get("barter_id")
    try:
        barter = Barter.objects.filter(pk=barter_id).first()
    except (ValueError, ValidationError):
        barter = None
    if barter is None:
        return Response({"detail": "Barang tidak ditemukan."}, status=status.HTTP_404_NOT_FOUND)
    if barter.owner_id == request.user.id:
        return Response({"detail": "Tidak bisa menambahkan barang sendiri."}, status=status.HTTP_400_BAD_REQUEST)
    if barter.status != Barter.StatusChoices.AVAILABLE:
        return Response({"detail": "Barang ini sudah tidak tersedia."}, status=status.HTTP_409_CONFLICT)

    cart_item, created = CartItem.objects.get_or_create(user=request.user, barter=barter)
    return Response(
        {
            "detail": "Ditambahkan ke keranjang." if created else "Sudah ada di keranjang.",
            "id": cart_item.id,
            "barter_id": str(barter.id),
            "is_favorite": cart_item.is_favorite,
        },
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )