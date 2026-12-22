import re

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import password_validators_help_texts, validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from .forms import LoginForm
from .models import Profile
from .utils import profile_initials

User = get_user_model()
username_model_field = User._meta.get_field(User.USERNAME_FIELD)


def _single_spaces(value):
    return " ".join(value.split())


def unique_username_from_email(email):
    # Akun Google dari app tidak melewati langkah membuat username, jadi username dibuat dari email.
    base = re.sub(r"[^\w.@+-]", "", email.split("@", 1)[0])[: username_model_field.max_length - 6] or "pengguna"
    username, suffix = base, 1
    while User.objects.filter(**{f"{User.USERNAME_FIELD}__iexact": username}).exists():
        suffix += 1
        username = f"{base}{suffix}"
    return username


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(
        max_length=username_model_field.max_length,
        validators=username_model_field.validators,
    )
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_username(self, value):
        username = User.normalize_username(value)
        if User.objects.filter(**{f"{User.USERNAME_FIELD}__iexact": username}).exists():
            raise serializers.ValidationError("Username ini sudah digunakan. Pilih username lain.")
        return username

    def validate_email(self, value):
        email = value.strip().lower()
        if not email:
            return ""
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("Email ini sudah digunakan oleh akun lain.")
        return email

    def validate(self, attrs):
        email = attrs.get("email", "").strip().lower()
        attrs["email"] = email
        # Validator password sama dengan form web, termasuk kemiripan dengan username/email.
        candidate = User(username=attrs["username"], email=email)
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": list(error.messages)})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        user = User.objects.create_user(**validated_data)
        Profile.objects.create(user=user)
        return user


class GoogleLoginSerializer(serializers.Serializer):
    # Android mengirim ID token; tombol Google di web mengirim kode dari popup.
    id_token = serializers.CharField(max_length=4096, required=False)
    code = serializers.CharField(max_length=1024, required=False)

    def validate(self, attrs):
        if not attrs.get("id_token") and not attrs.get("code"):
            raise serializers.ValidationError({"id_token": "Kirim id_token atau code dari Google."})
        return attrs


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        # LoginForm menjaga aturan login web: username atau email, dan akun harus aktif.
        form = LoginForm(request=self.context.get("request"), data=attrs)
        if not form.is_valid():
            raise serializers.ValidationError(
                [message for messages in form.errors.values() for message in messages]
            )
        attrs["user"] = form.get_user()
        return attrs


class ProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.CharField(max_length=150, write_only=True)
    is_complete = serializers.SerializerMethodField()

    class Meta:
        model = Profile
        fields = (
            "username", "email", "full_name", "domicile", "domicile_code", "social_contact",
            "preferred_categories", "is_complete",
        )
        extra_kwargs = {
            "domicile": {"allow_blank": False},
            "social_contact": {"required": False},
            # Kode wilayah dan kategori diisi lewat Lengkapi Profil (profile/complete/).
            "domicile_code": {"read_only": True},
            "preferred_categories": {"read_only": True},
        }

    @staticmethod
    def profile_complete(profile):
        # Sama seperti web: onboarding yang selesai (atau dilewati) dianggap lengkap.
        return bool(
            profile.onboarding_completed
            or (profile.user.get_full_name().strip() and profile.domicile.strip())
        )

    def get_is_complete(self, profile):
        return self.profile_complete(profile)

    def validate_full_name(self, value):
        value = _single_spaces(value)
        if not any(char.isalpha() for char in value):
            raise serializers.ValidationError("Nama lengkap harus mengandung huruf.")
        return value

    def validate_domicile(self, value):
        return _single_spaces(value)

    def validate_social_contact(self, value):
        return _single_spaces(value)

    def to_representation(self, profile):
        data = super().to_representation(profile)
        data["full_name"] = profile.user.get_full_name()
        return data

    @transaction.atomic
    def update(self, profile, validated_data):
        user = profile.user
        if "full_name" in validated_data:
            user.first_name = validated_data.pop("full_name")
            user.last_name = ""
            user.save(update_fields=["first_name", "last_name"])
        if validated_data.get("domicile", profile.domicile) != profile.domicile:
            # Domisili dari mobile diketik manual, jadi kode wilayah lama tidak berlaku lagi.
            profile.domicile_code = ""
        for field, value in validated_data.items():
            setattr(profile, field, value)
        if self.profile_complete(profile):
            profile.onboarding_completed = True
        profile.save()
        return profile


class SettingsSerializer(serializers.ModelSerializer):
    """Semua yang ditampilkan halaman Profil & Pengaturan web (accounts/profile_settings.html)."""

    username = serializers.CharField(source="user.username")
    email = serializers.EmailField(source="user.email")
    full_name = serializers.CharField(source="user.get_full_name")
    initials = serializers.SerializerMethodField()
    is_google_account = serializers.SerializerMethodField()
    can_change_password = serializers.BooleanField(source="user.has_usable_password")
    delete_requires_google = serializers.SerializerMethodField()
    items_exchanged = serializers.SerializerMethodField()
    reputation_percent = serializers.SerializerMethodField()
    password_help = serializers.SerializerMethodField()

    class Meta:
        model = Profile
        fields = (
            "username", "email", "full_name", "initials", "domicile", "domicile_code", "birth_date",
            "social_contact", "preferred_categories", "email_notifications", "profile_visibility", "language",
            "is_google_account", "can_change_password", "delete_requires_google",
            "items_exchanged", "reputation_percent", "password_help",
        )
        read_only_fields = fields

    def get_initials(self, profile):
        return profile_initials(profile.user)

    def get_is_google_account(self, profile):
        return hasattr(profile.user, "google_identity")

    def get_delete_requires_google(self, profile):
        # Sama dengan DeactivateAccountForm: akun Google tanpa password memverifikasi ulang lewat Google.
        return self.get_is_google_account(profile) and not profile.user.has_usable_password()

    def get_items_exchanged(self, profile):
        # Statistik pertukaran belum tersedia, jadi web menampilkan "Belum ada data".
        return None

    def get_reputation_percent(self, profile):
        return None

    def get_password_help(self, profile):
        return [str(text) for text in password_validators_help_texts()]
