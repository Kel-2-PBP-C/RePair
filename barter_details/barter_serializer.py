from django.db.models import Avg, Count
from rest_framework import serializers

from accounts.utils import profile_initials
from profile_post.models import BarterReview
from profile_post.views import _get_user_contact
from barter_details.models import Barter

class BarterSerializer(serializers.ModelSerializer):
    category_label = serializers.SerializerMethodField()
    status_label = serializers.SerializerMethodField()

    class Meta:
        model = Barter
        fields = "__all__"

    def get_category_label(self, obj):
        return obj.get_category_display() if obj.category else ""

    def get_status_label(self, obj):
        return obj.get_status_display()


def owner_data(user):
    stats = BarterReview.objects.filter(reviewee=user).aggregate(
        avg=Avg("rating"),
        count=Count("id"),
    )
    return {
        "id": user.pk,
        "username": user.username,
        "name": user.get_full_name() or user.username,
        "initials": profile_initials(user),
        "contact": _get_user_contact(user),
        "rating": round(stats["avg"] or 0.0, 1),
        "review_count": stats["count"],
    }