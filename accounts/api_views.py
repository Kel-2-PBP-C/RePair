from django.conf import settings
from django.contrib.auth import get_user_model, login as auth_login, logout as auth_logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.middleware.csrf import get_token
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import google_auth, regions
from .api_serializers import (
    GoogleLoginSerializer, LoginSerializer, ProfileSerializer, RegisterSerializer, SettingsSerializer,
    unique_username_from_email,
)
from .deletion import permanently_delete_account
from .forms import DeactivateAccountForm, GoogleProfileCompletionForm, PreferencesForm, ProfileForm
from .models import GoogleIdentity, Profile


def form_errors(form):
    """Error form Django dalam bentuk yang sama dengan error serializer DRF."""
    return {
        ("non_field_errors" if field == "__all__" else field): list(messages)
        for field, messages in form.errors.items()
    }


class SessionApiAuthentication(SessionAuthentication):
    # Sesi yang belum login mendapat 401, sedangkan 403 tetap berarti CSRF/izin ditolak.
    def authenticate_header(self, request):
        return "Session"


class AccountApiView(APIView):
    authentication_classes = (SessionApiAuthentication,)
    permission_classes = (AllowAny,)

    def enforce_csrf(self, request):
        # DRF hanya memeriksa CSRF untuk sesi yang sudah login; login dan register juga wajib token.
        SessionApiAuthentication().enforce_csrf(request)

    def sign_in(self, request, user, status_code=status.HTTP_200_OK, **extra):
        auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        if GoogleIdentity.objects.filter(user=user).exists():
            # Pemilik akun sudah terverifikasi lewat password atau Google, jadi langkah kredensial web dilewati.
            google_auth.mark_credentials_complete(request)
        profile, _ = Profile.objects.get_or_create(user=user)
        # Django mengganti token CSRF saat login, jadi klien menerima token barunya di sini.
        return Response(
            {"csrfToken": get_token(request), "profile": ProfileSerializer(profile).data, **extra},
            status=status_code,
        )


class CsrfTokenView(AccountApiView):
    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class RegisterView(AccountApiView):
    def post(self, request):
        self.enforce_csrf(request)
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Revisi app: setelah register pengguna langsung masuk ke halaman utama.
        return self.sign_in(request, serializer.save(), status.HTTP_201_CREATED)


class LoginView(AccountApiView):
    def post(self, request):
        self.enforce_csrf(request)
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        return self.sign_in(request, serializer.validated_data["user"])


class GoogleLoginView(AccountApiView):
    def post(self, request):
        self.enforce_csrf(request)
        if not settings.GOOGLE_CLIENT_ID:
            return Response(
                {"detail": "Login Google belum tersedia. Hubungi pengelola RePair."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        serializer = GoogleLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            id_token = data.get("id_token") or google_auth.exchange_code_for_id_token(data["code"])
            claims = google_auth.verify_id_token(id_token)
            known = GoogleIdentity.objects.filter(subject=claims["subject"]).exists()
            try:
                user = google_auth.account_for_claims(claims, username=unique_username_from_email(claims["email"]))
                new_account = not known
            except google_auth.GoogleAccountLinkRequired as pending:
                # Revisi app: akun lama dengan email Google yang sama langsung masuk tanpa username/password.
                user = google_auth.link_verified_account(pending.user_id, pending.claims)
                new_account = False
        except google_auth.GoogleLoginError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        # Akun baru membuka Lengkapi Profil di app; akun yang pernah masuk langsung ke halaman utama.
        return self.sign_in(request, user, new_account=new_account)


class LogoutView(AccountApiView):
    def post(self, request):
        auth_logout(request)
        return Response({"detail": "Kamu telah keluar dari akun."})


class OwnProfileView(AccountApiView):
    permission_classes = (IsAuthenticated,)

    def get_object(self):
        profile, _ = Profile.objects.get_or_create(user=self.request.user)
        return profile


class ProfileView(OwnProfileView):
    def get(self, request):
        return Response(ProfileSerializer(self.get_object()).data)

    def put(self, request):
        return self._update(request, partial=False)

    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, partial):
        serializer = ProfileSerializer(self.get_object(), data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class RegionSearchView(AccountApiView):
    """Dropdown lokasi Lengkapi Profil: kota/kabupaten BogorTech, sama dengan web."""

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        query = request.query_params.get("q", "")
        if len(query) > regions.MAX_QUERY_LENGTH:
            return Response(
                {"detail": "Kata pencarian maksimal 80 karakter."}, status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            results = regions.search_regions(query)
        except ValueError:
            return Response({"detail": "Kata pencarian tidak valid."}, status=status.HTTP_400_BAD_REQUEST)
        except regions.RegionServiceError:
            return Response(
                {"detail": "Daftar kota sementara tidak tersedia. Coba lagi sebentar."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"results": [{"code": region["code"], "label": region["label"]} for region in results]})


class ProfileCompleteView(OwnProfileView):
    """Simpan & Lanjutkan di Lengkapi Profil, dengan aturan form complete_profile web."""

    def post(self, request):
        form = GoogleProfileCompletionForm(request.data, user=request.user, instance=self.get_object())
        if form.is_valid():
            try:
                profile = form.save()
            except IntegrityError:
                form.add_error("username", "Username ini sudah digunakan oleh akun lain.")
            else:
                return Response(ProfileSerializer(profile).data)
        return Response(form_errors(form), status=status.HTTP_400_BAD_REQUEST)


class ProfileSkipView(OwnProfileView):
    """Lewati Dulu: onboarding selesai tanpa menyimpan isian."""

    def post(self, request):
        profile = self.get_object()
        profile.onboarding_completed = True
        profile.save(update_fields=["onboarding_completed"])
        return Response(ProfileSerializer(profile).data)


class SettingsApiView(OwnProfileView):
    def saved(self, detail):
        # Setiap aksi mengirim data halaman terbaru agar app tidak perlu memuat ulang.
        return Response({"detail": detail, "settings": SettingsSerializer(self.get_object()).data})


class SettingsView(SettingsApiView):
    """Profil & Pengaturan: data yang sama dengan halaman /accounts/profile/ web."""

    def get(self, request):
        return Response(SettingsSerializer(self.get_object()).data)


class SettingsProfileView(SettingsApiView):
    """Edit Profil, memakai ProfileForm web agar aturannya sama persis."""

    def put(self, request):
        form = ProfileForm(request.data, user=request.user, instance=self.get_object())
        if form.is_valid():
            try:
                form.save()
            except IntegrityError:
                form.add_error("username", "Username ini sudah digunakan oleh akun lain.")
            else:
                return self.saved("Profil berhasil diperbarui.")
        return Response(form_errors(form), status=status.HTTP_400_BAD_REQUEST)


class SettingsPreferencesView(SettingsApiView):
    def put(self, request):
        form = PreferencesForm(request.data, instance=self.get_object())
        if not form.is_valid():
            return Response(form_errors(form), status=status.HTTP_400_BAD_REQUEST)
        form.save()
        return self.saved("Preferensi berhasil disimpan.")


class SettingsPasswordView(SettingsApiView):
    def post(self, request):
        if not request.user.has_usable_password():
            return Response(
                {"detail": "Keamanan akun ini dikelola melalui Google."}, status=status.HTTP_400_BAD_REQUEST,
            )
        form = PasswordChangeForm(user=request.user, data=request.data)
        if not form.is_valid():
            return Response(form_errors(form), status=status.HTTP_400_BAD_REQUEST)
        User = get_user_model()
        try:
            with transaction.atomic():
                # Sama seperti web: kunci baris user dan periksa ulang password lama sebelum menyimpan.
                user = User.objects.select_for_update().get(pk=request.user.pk, is_active=True)
                if not user.check_password(form.cleaned_data["old_password"]):
                    form.add_error("old_password", ValidationError(
                        form.error_messages["password_incorrect"], code="password_incorrect",
                    ))
                    return Response(form_errors(form), status=status.HTTP_400_BAD_REQUEST)
                user.set_password(form.cleaned_data["new_password1"])
                user.save(update_fields=["password"])
        except User.DoesNotExist:
            auth_logout(request)
            return Response({"detail": "Sesi berakhir. Silakan masuk lagi."}, status=status.HTTP_401_UNAUTHORIZED)
        except DatabaseError:
            return Response(
                {"detail": "Password belum dapat diperbarui. Silakan coba lagi."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        # Sesi app tetap berlaku setelah password berubah.
        request.user = user
        update_session_auth_hash(request, user)
        if GoogleIdentity.objects.filter(user=user).exists():
            google_auth.mark_credentials_complete(request)
        return self.saved("Password berhasil diubah.")


class SettingsDeleteView(SettingsApiView):
    """Hapus Akun: password RePair, atau verifikasi ulang Google untuk akun Google tanpa password."""

    GOOGLE_REAUTH_REQUIRED = "Verifikasi ulang akun Google terlebih dahulu sebelum menghapus akun."

    def google_verified(self, request):
        # App mengirim ID token (Android) atau kode popup (web) dari akun Google yang baru dipilih.
        id_token, code = request.data.get("id_token"), request.data.get("code")
        if not (isinstance(id_token, str) and id_token) and not (isinstance(code, str) and code):
            return False
        try:
            claims = google_auth.verify_id_token(id_token or google_auth.exchange_code_for_id_token(code))
        except google_auth.GoogleLoginError:
            return False
        identity = GoogleIdentity.objects.filter(user=request.user).first()
        return identity is not None and claims["subject"] == identity.subject

    def post(self, request):
        user = request.user
        requires_google = hasattr(user, "google_identity") and not user.has_usable_password()
        google_authenticated = requires_google and self.google_verified(request)
        if requires_google and not google_authenticated:
            return Response({"detail": self.GOOGLE_REAUTH_REQUIRED}, status=status.HTTP_400_BAD_REQUEST)
        form = DeactivateAccountForm(request.data, user=user, google_authenticated=google_authenticated)
        if not form.is_valid():
            return Response(form_errors(form), status=status.HTTP_400_BAD_REQUEST)
        try:
            permanently_delete_account(
                user_id=user.pk, password=form.cleaned_data.get("password", ""),
                google_authenticated=google_authenticated, session_key=request.session.session_key,
            )
        except ValidationError as error:
            return Response({"detail": error.messages[0]}, status=status.HTTP_400_BAD_REQUEST)
        except (DatabaseError, get_user_model().DoesNotExist):
            return Response(
                {"detail": "Akun belum dapat dihapus. Silakan coba lagi."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        auth_logout(request)
        return Response({
            "detail": "Akun dan data milikmu berhasil dihapus permanen. "
            "Kamu dapat mendaftar lagi dengan email yang sama.",
        })
