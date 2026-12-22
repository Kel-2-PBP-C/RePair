from django.db import transaction
from django.utils.html import strip_tags
from rest_framework import serializers
from barter_details.models import Barter, Bid
from profile_post.models import BarterOffer
from profile_post.views import _get_user_contact


def _clean_text(value):
    return strip_tags(value).strip()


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


def create_offer_from_bid(bid):
    return BarterOffer.objects.create(
        post=bid.target,
        offerer=bid.bidder,
        offerer_contact=_get_user_contact(bid.bidder)[:100],
        **offer_fields_from_bid(bid),
    )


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


class BidSerializer(serializers.ModelSerializer):
    bidder_username = serializers.CharField(source="bidder.username", read_only=True)
    bidder_contact = serializers.SerializerMethodField()

    class Meta:
        model = Bid
        fields = [
            "id", "target", "bidder", "bidder_username", "bidder_contact",
            "replacement_type", "replacement_item", "replacement_description",
            "replacement_thumbnail", "replacement_location", "replacement_location_code",
            "replacement_category", "item_year", "condition", "condition_percentage",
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
                "item_year": None,
                "condition": "",
                "condition_percentage": None,
                "replacement_location": "",
                "replacement_location_code": "",
                "replacement_category": "",
            })

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        validated_data["bidder"] = self.context["request"].user
        bid = super().create(validated_data)
        create_offer_from_bid(bid)
        if not bid.target.is_profile_post:
            bid.target.is_profile_post = True
            bid.target.save(update_fields=["is_profile_post", "updated_at"])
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
            fields = offer_fields_from_bid(bid)
            for field, value in fields.items():
                setattr(matching_offer, field, value)
            matching_offer.save(update_fields=list(fields.keys()))
        return bid
    
