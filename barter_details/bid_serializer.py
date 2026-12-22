from django.db import transaction
from django.utils.html import strip_tags
from rest_framework import serializers, status
from rest_framework.exceptions import APIException

from barter_details.models import Barter, Bid
from keranjang.models import CartItem
from profile_post.models import BarterOffer, BarterReview
from profile_post.views import _get_user_contact


def _clean_text(value):
    return strip_tags(value).strip()


class DuplicateBidError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = (
        "Kamu sudah mengajukan penawaran untuk barang ini. Gunakan Ubah Penawaran."
    )
    default_code = "duplicate_bid"


def offer_fields_from_bid(bid):
    return {
        "offered_item_title": bid.replacement_item,
        "offered_item_description": bid.replacement_description,
        "offered_item_thumbnail": bid.replacement_thumbnail,
        "offered_item_location": bid.replacement_location,
        "offered_item_location_code": bid.replacement_location_code,
        "offered_item_category": bid.replacement_category,
        "offered_item_condition": bid.condition,
    }


def bid_fields_from_offer(offer):
    condition = offer.offered_item_condition or ""
    has_goods_details = any([
        offer.offered_item_thumbnail,
        offer.offered_item_location,
        offer.offered_item_location_code,
        offer.offered_item_category,
        condition,
    ])
    if has_goods_details:
        replacement_type = Bid.ReplacementType.GOODS
        if condition not in Bid.ConditionChoices.values:
            condition = Bid.ConditionChoices.GOOD
    else:
        replacement_type = Bid.ReplacementType.SERVICE
        condition = ""
    return {
        "replacement_type": replacement_type,
        "replacement_item": offer.offered_item_title,
        "replacement_description": offer.offered_item_description,
        "replacement_thumbnail": (
            offer.offered_item_thumbnail
            if replacement_type == Bid.ReplacementType.GOODS
            else ""
        ),
        "replacement_location": (
            offer.offered_item_location
            if replacement_type == Bid.ReplacementType.GOODS
            else ""
        ),
        "replacement_location_code": (
            offer.offered_item_location_code
            if replacement_type == Bid.ReplacementType.GOODS
            else ""
        ),
        "replacement_category": (
            offer.offered_item_category
            if replacement_type == Bid.ReplacementType.GOODS
            else ""
        ),
        "condition": condition,
    }


def create_offer_from_bid(bid):
    return BarterOffer.objects.create(
        post=bid.target,
        offerer=bid.bidder,
        offerer_contact=_get_user_contact(bid.bidder)[:100],
        **offer_fields_from_bid(bid),
    )


def sync_offer_from_bid(bid, offer):
    fields = offer_fields_from_bid(bid)
    fields["offerer_contact"] = _get_user_contact(bid.bidder)[:100]
    for field, value in fields.items():
        setattr(offer, field, value)
    offer.save(update_fields=list(fields.keys()))
    return offer


def find_matching_offer(bid, *, title=None, description=None, fallback=False):
    offers = BarterOffer.objects.filter(post=bid.target, offerer=bid.bidder)
    exact = offers.filter(
        offered_item_title=bid.replacement_item if title is None else title,
        offered_item_description=(
            bid.replacement_description if description is None else description
        ),
    ).order_by("-created_at", "-pk").first()
    if exact is not None or not fallback:
        return exact
    return offers.order_by("-created_at", "-pk").first()


def find_active_offer_pair(target, user):
    if user is None or not user.is_authenticated:
        return None, None
    active_bid = (
        Bid.objects.filter(target=target, bidder=user)
        .exclude(status=Bid.Status.REJECTED)
        .order_by("-created_at", "-pk")
        .first()
    )
    if active_bid is not None:
        return active_bid, find_matching_offer(active_bid, fallback=True)
    if Bid.objects.filter(target=target, bidder=user).exists():
        return None, None
    legacy_offer = (
        BarterOffer.objects.filter(post=target, offerer=user)
        .order_by("-is_selected", "-created_at", "-pk")
        .first()
    )
    return None, legacy_offer


def ensure_bid_for_offer(barter, offer):
    bid = (
        Bid.objects.filter(target=barter, bidder=offer.offerer)
        .exclude(status=Bid.Status.REJECTED)
        .order_by("-created_at", "-pk")
        .first()
    )
    if bid is not None:
        return bid
    status_value = (
        Bid.Status.ACCEPTED
        if offer.is_selected and barter.status == Barter.StatusChoices.BARTERED
        else Bid.Status.PENDING
    )
    return Bid.objects.create(
        target=barter,
        bidder=offer.offerer,
        status=status_value,
        **bid_fields_from_offer(offer),
    )


def get_barter_viewer_state(barter, user):
    is_authenticated = bool(user is not None and user.is_authenticated)
    is_owner = is_authenticated and barter.owner_id == user.id
    in_cart = False
    selected_offer_obj = None
    is_selected_offerer = False
    active_bid = None
    active_offer = None

    if is_authenticated:
        selected_offer_obj = (
            BarterOffer.objects.filter(post=barter, is_selected=True)
            .select_related("offerer", "offerer__profile")
            .first()
        )
        if not is_owner:
            in_cart = CartItem.objects.filter(user=user, barter=barter).exists()
            is_selected_offerer = bool(
                (selected_offer_obj is not None and selected_offer_obj.offerer_id == user.id)
                or Bid.objects.filter(
                    target=barter, bidder=user, status=Bid.Status.ACCEPTED,
                ).exists()
            )
            active_bid, active_offer = find_active_offer_pair(barter, user)
            if active_bid is None and active_offer is not None:
                active_bid = ensure_bid_for_offer(barter, active_offer)

    user_has_offered = bool(
        is_authenticated
        and not is_owner
        and barter.status == Barter.StatusChoices.AVAILABLE
        and active_bid is not None
    )

    owner_to_offerer_review = None
    offerer_to_owner_review = None
    if is_owner or (
        is_selected_offerer and barter.status == Barter.StatusChoices.BARTERED
    ):
        for review in BarterReview.objects.filter(post=barter):
            if review.role == BarterReview.RoleChoices.OWNER_TO_OFFERER:
                owner_to_offerer_review = review
            elif review.role == BarterReview.RoleChoices.OFFERER_TO_OWNER:
                offerer_to_owner_review = review

    return {
        "is_owner": is_owner,
        "in_cart": in_cart,
        "user_has_offered": user_has_offered,
        "is_selected_offerer": is_selected_offerer,
        "active_bid": active_bid,
        "active_offer": active_offer,
        "selected_offer_obj": selected_offer_obj,
        "owner_to_offerer_review": owner_to_offerer_review,
        "offerer_to_owner_review": offerer_to_owner_review,
    }


class BidSerializer(serializers.ModelSerializer):
    bidder_username = serializers.CharField(source="bidder.username", read_only=True)
    bidder_contact = serializers.SerializerMethodField()

    class Meta:
        model = Bid
        fields = [
            "id", "target", "bidder", "bidder_username", "bidder_contact",
            "replacement_type", "replacement_item", "replacement_description",
            "replacement_thumbnail", "replacement_location", "replacement_location_code",
            "replacement_category", "condition",
            "status", "created_at",
        ]
        read_only_fields = [
            "id", "bidder", "bidder_username", "bidder_contact", "status", "created_at",
        ]

    def get_bidder_contact(self, obj):
        return _get_user_contact(obj.bidder)

    def validate_target(self, value):
        if self.instance and value != self.instance.target:
            raise serializers.ValidationError("Target penawaran tidak bisa diubah.")
        if not self.instance and value.status != Barter.StatusChoices.AVAILABLE:
            raise serializers.ValidationError("Barang ini sudah tidak tersedia untuk ditawar.")
        return value

    def validate_replacement_item(self, value):
        value = _clean_text(value)
        if not value:
            raise serializers.ValidationError("Nama barang/jasa tidak boleh kosong.")
        return value

    def validate_replacement_description(self, value):
        value = _clean_text(value)
        if not value:
            raise serializers.ValidationError("Deskripsi tidak boleh kosong.")
        return value

    def validate_replacement_thumbnail(self, value):
        return _clean_text(value)

    def validate_replacement_location(self, value):
        return _clean_text(value)

    def validate_replacement_location_code(self, value):
        return _clean_text(value)

    def validate_replacement_category(self, value):
        return _clean_text(value)

    def validate(self, attrs):
        request = self.context.get("request")

        target = attrs.get("target") or (self.instance.target if self.instance else None)
        if request and target and request.user.is_authenticated:
            if target.owner_id == request.user.id:
                raise serializers.ValidationError("Tidak bisa menawar barang sendiri.")

        def current(name):
            if name in attrs:
                return attrs[name]
            if self.instance:
                return getattr(self.instance, name)
            return None

        replacement_type = current("replacement_type") or Bid.ReplacementType.GOODS

        if replacement_type == Bid.ReplacementType.GOODS:
            if not current("condition"):
                raise serializers.ValidationError(
                    {"condition": "Kondisi wajib diisi untuk barang."}
                )
        else:
            attrs.update({
                "replacement_thumbnail": "",
                "condition": "",
                "replacement_location": "",
                "replacement_location_code": "",
                "replacement_category": "",
            })

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        bidder = self.context["request"].user
        target = Barter.objects.select_for_update().get(pk=validated_data["target"].pk)
        if target.status != Barter.StatusChoices.AVAILABLE:
            raise serializers.ValidationError(
                {"target": "Barang ini sudah tidak tersedia untuk ditawar."}
            )
        active_bid, active_offer = find_active_offer_pair(target, bidder)
        if active_bid is not None or active_offer is not None:
            raise DuplicateBidError()

        validated_data["bidder"] = bidder
        validated_data["target"] = target
        bid = super().create(validated_data)
        create_offer_from_bid(bid)
        if not target.is_profile_post:
            target.is_profile_post = True
            target.save(update_fields=["is_profile_post", "updated_at"])
        CartItem.objects.get_or_create(user=bidder, barter=target)
        return bid

    @transaction.atomic
    def update(self, instance, validated_data):
        old_title = instance.replacement_item
        old_description = instance.replacement_description
        bid = super().update(instance, validated_data)
        matching_offer = find_matching_offer(
            bid, title=old_title, description=old_description,
        )
        if matching_offer is not None:
            sync_offer_from_bid(bid, matching_offer)
        else:
            create_offer_from_bid(bid)
        return bid
    
