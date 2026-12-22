from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from . import google_auth
from .api_serializers import RegisterSerializer
from .forms import LoginForm, ProfileForm
from .models import GoogleIdentity, Profile

User = get_user_model()


@override_settings(GOOGLE_ONLY_AUTH=True)
class AccountsRestApiTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)

    def csrf(self):
        response = self.client.get(reverse("accounts_api:csrf"))
        self.assertEqual(response.status_code, 200)
        return response.data["csrfToken"]

    def post(self, name, data=None, token=None):
        return self.client.post(
            reverse(f"accounts_api:{name}"), data or {}, format="json",
            HTTP_X_CSRFTOKEN=token or self.csrf(),
        )

    def make_user(self, username="barter", password="Rahasia-Kuat-2026", **profile):
        user = User.objects.create_user(
            username=username, email=f"{username}@example.com", password=password,
            first_name=profile.pop("full_name", ""),
        )
        Profile.objects.create(user=user, **profile)
        return user

    def test_urls_use_api_accounts_prefix(self):
        self.assertEqual(reverse("accounts_api:login"), "/api/accounts/login/")
        self.assertEqual(reverse("accounts_api:profile"), "/api/accounts/profile/")

    def test_register_creates_account_and_signs_in(self):
        old_token = self.csrf()
        response = self.post("register", {
            "username": "pengguna", "email": "Pengguna@Example.com", "password": "Rahasia-Kuat-2026",
        }, old_token)
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(username="pengguna")
        self.assertEqual(user.email, "pengguna@example.com")
        self.assertTrue(user.check_password("Rahasia-Kuat-2026"))
        self.assertTrue(Profile.objects.filter(user=user, domicile="").exists())
        # Revisi app: setelah register pengguna langsung masuk ke halaman utama.
        self.assertNotEqual(response.data["csrfToken"], old_token)
        self.assertEqual(response.data["profile"], {
            "username": "pengguna", "email": "pengguna@example.com", "full_name": "",
            "domicile": "", "domicile_code": "", "social_contact": "",
            "preferred_categories": [], "is_complete": False,
        })
        self.assertEqual(self.client.get(reverse("accounts_api:profile")).status_code, 200)

    def test_register_session_can_save_profile_with_returned_token(self):
        response = self.post("register", {
            "username": "pengguna", "email": "pengguna@example.com", "password": "Rahasia-Kuat-2026",
        })
        response = self.client.patch(
            reverse("accounts_api:profile"), {"domicile": "Depok"}, format="json",
            HTTP_X_CSRFTOKEN=response.data["csrfToken"],
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["domicile"], "Depok")

    def test_register_rejects_duplicates_and_weak_password(self):
        self.make_user()
        response = self.post("register", {
            "username": "BARTER", "email": "barter@example.com", "password": "12345678",
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"username", "email"})

        response = self.post("register", {
            "username": "baru", "email": "baru@example.com", "password": "12345678",
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)

    def test_login_and_register_require_csrf_token(self):
        self.make_user()
        for name in ("login", "register"):
            response = self.client.post(
                reverse(f"accounts_api:{name}"),
                {"username": "barter", "password": "Rahasia-Kuat-2026"}, format="json",
            )
            self.assertEqual(response.status_code, 403)

    def test_login_returns_profile_and_rotated_csrf_token(self):
        self.make_user(full_name="Noe Andrew", domicile="Depok", social_contact="@noe")
        old_token = self.csrf()
        response = self.post("login", {"username": "barter", "password": "Rahasia-Kuat-2026"}, old_token)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.data["csrfToken"], old_token)
        self.assertEqual(response.data["profile"], {
            "username": "barter", "email": "barter@example.com", "full_name": "Noe Andrew",
            "domicile": "Depok", "domicile_code": "", "social_contact": "@noe",
            "preferred_categories": [], "is_complete": True,
        })

    def test_login_accepts_email_and_rejects_wrong_password(self):
        self.make_user()
        response = self.post("login", {"username": "barter@example.com", "password": "Rahasia-Kuat-2026"})
        self.assertEqual(response.status_code, 200)
        self.client.logout()
        response = self.post("login", {"username": "barter", "password": "salah"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("non_field_errors", response.data)

    def test_profile_requires_login(self):
        response = self.client.get(reverse("accounts_api:profile"))
        self.assertEqual(response.status_code, 401)

    def login(self, user):
        response = self.post("login", {"username": user.username, "password": "Rahasia-Kuat-2026"})
        self.assertEqual(response.status_code, 200)
        return response.data["csrfToken"]

    def test_complete_profile_then_edit_from_settings(self):
        user = self.make_user()
        token = self.login(user)
        response = self.client.get(reverse("accounts_api:profile"))
        self.assertFalse(response.data["is_complete"])

        response = self.client.put(reverse("accounts_api:profile"), {
            "full_name": "  Noe   Andrew ", "domicile": "Kota Depok", "social_contact": "@noe",
        }, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["full_name"], "Noe Andrew")
        self.assertTrue(response.data["is_complete"])

        Profile.objects.filter(user=user).update(domicile_code="3276")
        response = self.client.patch(
            reverse("accounts_api:profile"), {"domicile": "Bogor"}, format="json", HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, 200)
        profile = Profile.objects.get(user=user)
        self.assertEqual((profile.domicile, profile.domicile_code), ("Bogor", ""))
        self.assertTrue(profile.onboarding_completed)
        self.assertEqual(profile.social_contact, "@noe")

    def test_profile_update_validates_and_requires_csrf(self):
        token = self.login(self.make_user())
        url = reverse("accounts_api:profile")
        response = self.client.put(url, {"full_name": "123", "domicile": ""}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"full_name", "domicile"})
        response = self.client.patch(url, {"domicile": "Depok"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_logout_ends_session(self):
        token = self.login(self.make_user())
        response = self.post("logout", token=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(reverse("accounts_api:profile")).status_code, 401)

    def test_google_account_can_use_repair_credentials_from_mobile(self):
        user = self.make_user()
        GoogleIdentity.objects.create(user=user, subject="google-sub", email=user.email)
        self.login(user)
        self.assertTrue(self.client.session[google_auth.CREDENTIALS_KEY])
        # Profil Google yang belum lengkap tetap bisa dibaca API, bukan diarahkan ke HTML.
        response = self.client.get(reverse("accounts_api:profile"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_complete"])

    def test_register_without_email_creates_account_with_empty_email(self):
        response = self.post("register", {"username": "mobile1", "password": "Rahasia-Kuat-2026"})

        self.assertEqual(response.status_code, 201)
        user = User.objects.get(username="mobile1")
        self.assertEqual(user.email, "")
        self.assertEqual(response.data["profile"]["email"], "")
        self.assertEqual(response.data["profile"]["username"], "mobile1")
        self.assertFalse(response.data["profile"]["is_complete"])

    def test_register_normalizes_blank_and_whitespace_email_without_collision(self):
        first = self.post("register", {"username": "mobile1", "password": "Rahasia-Kuat-2026"})
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.data["profile"]["email"], "")

        self.client.logout()
        second = self.post("register", {
            "username": "mobile2", "email": "", "password": "Rahasia-Kuat-2026",
        })
        self.assertEqual(second.status_code, 201)
        self.assertEqual(second.data["profile"]["email"], "")

        self.client.logout()
        third = self.post("register", {
            "username": "mobile3", "email": "   ", "password": "Rahasia-Kuat-2026",
        })
        self.assertEqual(third.status_code, 201)
        self.assertEqual(third.data["profile"]["email"], "")
        self.assertEqual(User.objects.filter(email="").count(), 3)
        self.assertEqual(RegisterSerializer().validate_email("   "), "")

    def test_register_with_nonempty_email_lowercases_and_rejects_duplicates(self):
        self.post("register", {"username": "mobile1", "password": "Rahasia-Kuat-2026"})
        self.client.logout()

        created = self.post("register", {
            "username": "web1", "email": "  Baru@Example.COM ", "password": "Rahasia-Kuat-2026",
        })
        self.assertEqual(created.status_code, 201)
        self.assertEqual(User.objects.get(username="web1").email, "baru@example.com")

        self.client.logout()
        duplicate = self.post("register", {
            "username": "web2", "email": "BARU@example.com", "password": "Rahasia-Kuat-2026",
        })
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("email", duplicate.data)

        invalid = self.post("register", {
            "username": "web3", "email": "bukan-email", "password": "Rahasia-Kuat-2026",
        })
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("email", invalid.data)

    def test_register_without_email_still_validates_password(self):
        response = self.post("register", {"username": "mobileuser", "password": "mobileuser"})

        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)

    def test_no_email_user_works_with_profile_settings_form_and_login(self):
        register = self.post("register", {"username": "mobile1", "password": "Rahasia-Kuat-2026"})
        self.assertEqual(register.status_code, 201)
        token = register.data["csrfToken"]

        profile_res = self.client.get(reverse("accounts_api:profile"))
        self.assertEqual(profile_res.status_code, 200)
        self.assertEqual(profile_res.data["email"], "")

        patch_res = self.client.patch(
            reverse("accounts_api:profile"),
            {"full_name": "Mobile User", "domicile": "Depok"},
            format="json", HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.data["email"], "")

        settings_res = self.client.get(reverse("accounts_api:settings"))
        self.assertEqual(settings_res.status_code, 200)
        self.assertEqual(settings_res.data["email"], "")
        self.assertEqual(settings_res.data["initials"], "MU")

        user = User.objects.get(username="mobile1")
        profile = Profile.objects.get(user=user)
        unbound_form = ProfileForm(user=user, instance=profile)
        self.assertEqual(unbound_form["email"].value(), "")

        invalid_form = ProfileForm(user=user, instance=profile, data={
            "username": "mobile1", "full_name": "Mobile User", "email": "",
            "domicile": "Depok", "birth_date": "2000-01-01",
        })
        self.assertFalse(invalid_form.is_valid())
        self.assertIn("email", invalid_form.errors)

        valid_form = ProfileForm(user=user, instance=profile, data={
            "username": "mobile1", "full_name": "Mobile User", "email": "Mobile1@Example.com",
            "domicile": "Depok", "birth_date": "2000-01-01",
        })
        self.assertTrue(valid_form.is_valid(), valid_form.errors)

        self.client.logout()
        login_res = self.post("login", {"username": "mobile1", "password": "Rahasia-Kuat-2026"})
        self.assertEqual(login_res.status_code, 200)
        self.assertEqual(login_res.data["profile"]["email"], "")

        self.client.logout()
        for blank in ("", "   "):
            with self.subTest(identifier=blank):
                blank_res = self.post("login", {"username": blank, "password": "Rahasia-Kuat-2026"})
                self.assertEqual(blank_res.status_code, 400)
                form = LoginForm(data={"username": blank, "password": "Rahasia-Kuat-2026"})
                self.assertFalse(form.is_valid())
