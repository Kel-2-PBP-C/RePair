from rest_framework import serializers
from barter_details.models import Barter


class BarterSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(
        source='owner.username',
        read_only=True,
    )

    class Meta:
        model = Barter
        fields = [
            'id',
            'owner',
            'owner_username',
            'thumbnail',
            'title',
            'description',
            'condition',
            'condition_percentage',
            'shipping_method',
            'status',
            'item_year',
            'item_replacement',
            'item_location',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'owner',
            'created_at',
            'updated_at',
        ]