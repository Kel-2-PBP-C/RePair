from django.utils.html import strip_tags
from rest_framework import serializers
from barter_details.models import Barter, Bid

def _clean_text(value):
    return strip_tags(value).strip()

class BidSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bid
        fields = [
            "id", "target", "bidder",
            "replacement_type", "replacement_item", "replacement_description",
            "replacement_thumbnail", "replacement_location", "replacement_location_code",
            "replacement_category", "item_year", "condition", "condition_percentage",
            "status", "created_at",
        ]
        read_only_fields = ["id", "bidder", "status", "created_at"]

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

    def create(self, validated_data):
        validated_data["bidder"] = self.context["request"].user
        return super().create(validated_data)
    
