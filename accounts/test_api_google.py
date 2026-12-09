import time
from unittest.mock import patch

import requests

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from joserfc import jwt
from joserfc.jwk import RSAKey
from rest_framework.test import APIClient

from . import google_auth
from .models import GoogleIdentity, Profile

User = get_user_model()

CLIENT_ID = "web-client.apps.googleusercontent.com"
GOOGLE_KEY = RSAKey.generate_key(2048, parameters={"kid": "google-test-key"})
OTHER_KEY = RSAKey.generate_key(2048, parameters={"kid": "google-test-key"})
GOOGLE_JWKS = {"keys": [GOOGLE_KEY.as_dict(private=False)]}
CLAIMS = {"subject": "google-sub-1", "email": "noe.andrew@gmail.com", "name": "Noe Andrew"}


def google_id_token(key=GOOGLE_KEY, **overrides):
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "google-sub-1",
        "email": "Noe.Andrew@Gmail.com", "email_verified": True, "name": "Noe Andrew",
        "iat": now, "exp": now + 3600,
    }
    claims.update(overrides)
    return jwt.encode({"alg": "RS256", "kid": "google-test-key"}, claims, key)


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
@patch("accounts.google_auth.fetch_google_jwks", return_value=GOOGLE_JWKS)
class VerifyGoogleIdTokenTests(SimpleTestCase):
    """Aplikasi mengirim ID token dari Google Sign-In; Django wajib memverifikasinya sendiri."""

    def assert_rejected(self, token):
        with self.assertRaises(google_auth.GoogleLoginError):
            google_auth.verify_id_token(token)

    def test_valid_token_returns_normalized_identity(self, _jwks):
        self.assertEqual(google_auth.verify_id_token(google_id_token()), CLAIMS)

    def test_rejects_token_issued_for_another_client(self, _jwks):
        self.assert_rejected(google_id_token(aud="someone-else.apps.googleusercontent.com"))

    def test_rejects_token_from_another_issuer(self, _jwks):
        self.assert_rejected(google_id_token(iss="https://evil.example.com"))

    def test_rejects_expired_token(self, _jwks):
        now = int(time.time())
        self.assert_rejected(google_id_token(iat=now - 7200, exp=now - 3600))

    def test_rejects_unverified_email(self, _jwks):
        self.assert_rejected(google_id_token(email_verified=False))

    def test_rejects_token_signed_by_another_key(self, _jwks):
        self.assert_rejected(google_id_token(key=OTHER_KEY))

    def test_rejects_malformed_token(self, _jwks):
        self.assert_rejected("bukan-token-google")


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID, GOOGLE_ALLOW_REGISTRATION=True)
class GoogleLoginApiTests(TestCase):
    """Revisi app: Google hanya pilihan, dan langsung masuk ke main tanpa langkah username/password."""

    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)

    def csrf(self):
        return self.client.get(reverse("accounts_api:csrf")).data["csrfToken"]

    def google_login(self, data=None, claims=CLAIMS, error=None):
        with patch("accounts.google_auth.verify_id_token", return_value=claims, side_effect=error) as verify:
            response = self.client.post(
                reverse("accounts_api:google"),
                {"id_token": "token-from-app"} if data is None else data,
                format="json", HTTP_X_CSRFTOKEN=self.csrf(),
            )
        self.verify = verify
        return response

    def profile_status(self):
        return self.client.get(reverse("accounts_api:profile")).status_code

    def test_url_uses_api_accounts_prefix(self):
        self.assertEqual(reverse("accounts_api:google"), "/api/accounts/google/")

    def test_new_google_account_signs_in_without_credentials_step(self):
        response = self.google_login()

        self.assertEqual(response.status_code, 200)
        self.verify.assert_called_once_with("token-from-app")
        user = User.objects.get(email="noe.andrew@gmail.com")
        self.assertEqual(user.username, "noe.andrew")
        self.assertEqual(user.get_full_name(), "Noe Andrew")
        self.assertFalse(user.has_usable_password())
        self.assertTrue(GoogleIdentity.objects.filter(user=user, subject="google-sub-1").exists())
        self.assertTrue(Profile.objects.filter(user=user).exists())
        self.assertIn("csrfToken", response.data)
        # Akun baru: app membuka Lengkapi Profil.
        self.assertIs(response.data["new_account"], True)
        self.assertEqual(response.data["profile"], {
            "username": "noe.andrew", "email": "noe.andrew@gmail.com", "full_name": "Noe Andrew",
            "domicile": "", "domicile_code": "", "social_contact": "",
            "preferred_categories": [], "is_complete": False,
        })
        self.assertEqual(self.profile_status(), 200)

    def test_username_from_email_is_made_unique(self):
        User.objects.create_user(username="noe.andrew", email="lain@example.com", password="x-Rahasia-2026")
        self.google_login()
        self.assertEqual(User.objects.get(email="noe.andrew@gmail.com").username, "noe.andrew2")

    def test_username_keeps_only_characters_django_allows(self):
        self.google_login(claims={**CLAIMS, "email": "o'brien!@example.com"})
        self.assertEqual(User.objects.get(email="o'brien!@example.com").username, "obrien")

    def test_existing_google_account_signs_in_to_the_same_user(self):
        user = User.objects.create_user(username="lama", email="lama@gmail.com", password=None)
        GoogleIdentity.objects.create(user=user, subject="google-sub-1", email="lama@gmail.com")
        users_before = User.objects.count()

        response = self.google_login()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["profile"]["username"], "lama")
        self.assertIs(response.data["new_account"], False)
        self.assertEqual(User.objects.count(), users_before)

    def test_password_account_with_the_same_email_signs_in_directly(self):
        # Revisi app: email sudah diverifikasi Google, jadi akun lama langsung ditautkan tanpa username/password.
        user = User.objects.create_user(username="barter", email="Noe.Andrew@gmail.com", password="x-Rahasia-2026")
        users_before = User.objects.count()

        response = self.google_login()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["profile"]["username"], "barter")
        self.assertIs(response.data["new_account"], False)
        self.assertEqual(User.objects.count(), users_before)
        self.assertTrue(GoogleIdentity.objects.filter(user=user, subject="google-sub-1").exists())
        user.refresh_from_db()
        self.assertTrue(user.check_password("x-Rahasia-2026"))
        self.assertEqual(self.profile_status(), 200)

        # Login Google berikutnya memakai identitas yang sudah tertaut.
        self.client.post(reverse("accounts_api:logout"), HTTP_X_CSRFTOKEN=self.csrf())
        response = self.google_login()
        self.assertEqual(response.data["profile"]["username"], "barter")
        self.assertIs(response.data["new_account"], False)

    def test_email_shared_by_two_accounts_is_not_linked(self):
        for username in ("satu", "dua"):
            User.objects.create_user(username=username, email="noe.andrew@gmail.com", password="x-Rahasia-2026")

        response = self.google_login()

        self.assertEqual(response.status_code, 400)
        self.assertIn("Hubungi pengelola", response.data["detail"])
        self.assertFalse(GoogleIdentity.objects.exists())
        self.assertEqual(self.profile_status(), 401)

    def test_account_that_changed_before_linking_is_not_linked(self):
        user = User.objects.create_user(username="barter", email="noe.andrew@gmail.com", password="x-Rahasia-2026")
        pending = google_auth.GoogleAccountLinkRequired(user.pk, CLAIMS)
        user.is_active = False
        user.save(update_fields=["is_active"])

        with patch("accounts.google_auth.account_for_claims", side_effect=pending):
            response = self.google_login()

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Akun belum dapat ditautkan. Hubungi pengelola aplikasi.")
        self.assertFalse(GoogleIdentity.objects.exists())

    def test_link_that_collides_with_another_identity_is_rejected(self):
        user = User.objects.create_user(username="barter", email="noe.andrew@gmail.com", password="x-Rahasia-2026")

        with patch("accounts.google_auth.GoogleIdentity.objects.create", side_effect=IntegrityError):
            with self.assertRaisesMessage(google_auth.GoogleLoginError, "berbenturan"):
                google_auth.link_verified_account(user.pk, CLAIMS)
        self.assertFalse(GoogleIdentity.objects.exists())

    def test_inactive_google_account_is_rejected(self):
        user = User.objects.create_user(username="lama", email="lama@gmail.com", password=None, is_active=False)
        GoogleIdentity.objects.create(user=user, subject="google-sub-1", email="lama@gmail.com")

        response = self.google_login()

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Akun ini tidak aktif. Hubungi pengelola aplikasi.")
        self.assertEqual(self.profile_status(), 401)

    def test_invalid_google_token_is_rejected(self):
        message = "Identitas Google tidak dapat diverifikasi. Silakan coba lagi."
        response = self.google_login(error=google_auth.GoogleLoginError(message))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], message)
        self.assertFalse(User.objects.exists())
        self.assertEqual(self.profile_status(), 401)

    def test_id_token_is_required(self):
        response = self.google_login(data={})

        self.assertEqual(response.status_code, 400)
        self.assertIn("id_token", response.data)
        self.verify.assert_not_called()

    def test_requires_csrf_token(self):
        response = self.client.post(reverse("accounts_api:google"), {"id_token": "x"}, format="json")
        self.assertEqual(response.status_code, 403)

    @override_settings(GOOGLE_CLIENT_ID="")
    def test_unavailable_until_google_client_is_configured(self):
        response = self.google_login()

        self.assertEqual(response.status_code, 503)
        self.verify.assert_not_called()

    @override_settings(GOOGLE_ALLOW_REGISTRATION=False)
    def test_new_accounts_follow_the_registration_setting(self):
        response = self.google_login()

        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.exists())

    def test_google_session_can_use_other_module_apis_before_completing_profile(self):
        self.google_login()

        # API tidak boleh dialihkan ke halaman HTML Lengkapi Profil milik web.
        response = self.client.get(reverse("profile_post_api:posts-list"))
        self.assertEqual(response.status_code, 200)

    def google_code_login(self, code="code-from-popup", error=None):
        with patch("accounts.google_auth.exchange_code_for_id_token", return_value="id-token-from-code",
                   side_effect=error) as exchange,                 patch("accounts.google_auth.verify_id_token", return_value=CLAIMS) as verify:
            response = self.client.post(
                reverse("accounts_api:google"), {"code": code},
                format="json", HTTP_X_CSRFTOKEN=self.csrf(),
            )
        self.exchange, self.verify = exchange, verify
        return response

    def test_code_from_the_web_popup_signs_in_like_an_id_token(self):
        # Di Chrome tombol hijau RePair membuka popup Google yang mengembalikan kode otorisasi.
        response = self.google_code_login()

        self.assertEqual(response.status_code, 200)
        self.exchange.assert_called_once_with("code-from-popup")
        self.verify.assert_called_once_with("id-token-from-code")
        self.assertEqual(response.data["profile"]["username"], "noe.andrew")
        self.assertEqual(self.profile_status(), 200)

    def test_code_that_google_rejects_is_shown(self):
        message = "Login Google belum berhasil. Silakan coba lagi."
        response = self.google_code_login(error=google_auth.GoogleLoginError(message))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], message)
        self.verify.assert_not_called()
        self.assertEqual(self.profile_status(), 401)


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID, GOOGLE_CLIENT_SECRET="web-secret")
@patch("accounts.google_auth.requests.post")
class ExchangeGoogleCodeTests(SimpleTestCase):
    """Django menukar kode popup Google dengan ID token memakai client Web yang sama dengan situs."""

    def test_exchanges_the_code_for_an_id_token(self, post):
        post.return_value.json.return_value = {"id_token": "id-token-from-code", "access_token": "x"}

        self.assertEqual(google_auth.exchange_code_for_id_token("code-from-popup"), "id-token-from-code")

        url, = post.call_args.args
        self.assertEqual(url, "https://oauth2.googleapis.com/token")
        self.assertEqual(post.call_args.kwargs["data"], {
            "code": "code-from-popup", "client_id": CLIENT_ID, "client_secret": "web-secret",
            "redirect_uri": "postmessage", "grant_type": "authorization_code",
        })
        self.assertIn("timeout", post.call_args.kwargs)

    def test_rejected_code_raises_a_login_error(self, post):
        post.return_value.raise_for_status.side_effect = requests.HTTPError("400 invalid_grant")
        with self.assertRaises(google_auth.GoogleLoginError):
            google_auth.exchange_code_for_id_token("kode-kedaluwarsa")

    def test_response_without_id_token_raises_a_login_error(self, post):
        post.return_value.json.return_value = {"access_token": "x"}
        with self.assertRaises(google_auth.GoogleLoginError):
            google_auth.exchange_code_for_id_token("code-from-popup")

    @override_settings(GOOGLE_CLIENT_SECRET="")
    def test_missing_client_secret_raises_without_calling_google(self, post):
        with self.assertRaises(google_auth.GoogleLoginError):
            google_auth.exchange_code_for_id_token("code-from-popup")
        post.assert_not_called()
