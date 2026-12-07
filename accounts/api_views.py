from django.contrib.auth import login as auth_login, logout as auth_logout
from django.middleware.csrf import get_token
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import google_auth
from .api_serializers import LoginSerializer, ProfileSerializer, RegisterSerializer
from .models import GoogleIdentity, Profile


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

    def sign_in(self, request, user, status_code=status.HTTP_200_OK):
        auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        if GoogleIdentity.objects.filter(user=user).exists():
            # Username dan password RePair sudah diverifikasi, sama seperti langkah kredensial di web.
            google_auth.mark_credentials_complete(request)
        profile, _ = Profile.objects.get_or_create(user=user)
        # Django mengganti token CSRF saat login, jadi klien menerima token barunya di sini.
        return Response(
            {"csrfToken": get_token(request), "profile": ProfileSerializer(profile).data},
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


class LogoutView(AccountApiView):
    def post(self, request):
        auth_logout(request)
        return Response({"detail": "Kamu telah keluar dari akun."})


class ProfileView(AccountApiView):
    permission_classes = (IsAuthenticated,)

    def get_object(self):
        profile, _ = Profile.objects.get_or_create(user=self.request.user)
        return profile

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
