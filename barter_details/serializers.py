from rest_framework import serializers
from barter_details.models import Barter


class BarterSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(
        source='owner.username',
        read_only=True,
    )
    # True kalau barang ini milik user yang sedang login (dipakai Flutter
    # untuk menampilkan tombol Edit/Delete). Ownership tetap dicek di view.
    is_owner = serializers.SerializerMethodField()

    class Meta:
        model = Barter
        fields = [
            'id',
            'owner',
            'owner_username',
            'is_owner',
            'thumbnail',
            'title',
            'description',
            'condition',
            'condition_percentage',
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
        # Sama dengan form web (add_items/forms.py di main): foto, tahun, dan
        # persentase kondisi wajib diisi walaupun di model boleh kosong.
        extra_kwargs = {
            'thumbnail': {'required': True, 'allow_blank': False},
            'item_year': {'required': True, 'allow_null': False},
            'condition_percentage': {'required': True, 'allow_null': False},
        }

    def get_is_owner(self, obj):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        return bool(
            user is not None
            and user.is_authenticated
            and obj.owner_id == user.pk
        )
