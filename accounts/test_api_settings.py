from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from .models import GoogleIdentity, Profile

User = get_user_model()
PASSWORD = "Rahasia-Kuat-2026"
DEPOK = {
    "code": "32.76", "name": "Kota Depok", "province_code": "32",
    "province_name": "Jawa Barat", "label": "Kota Depok, Jawa Barat",
}


class SettingsApiTestCase(TestCase):
    """Halaman Profil & Pengaturan di app, dengan aturan yang sama seperti /accounts/profile/ web."""

    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.user = User.objects.create_user(
            username="noew", email="noe@example.com", password=PASSWORD, first_name="Noe Andrew",
        )
        Profile.objects.create(
            user=self.user, domicile="Kota Medan, Sumatera Utara", domicile_code="12.71",
            birth_date=date(2005, 5, 17), social_contact="@noe",
            preferred_categories=["buku", "pakaian"], onboarding_completed=True,
        )
        self.token = self.log_in("noew")

    def log_in(self, username, password=PASSWORD):
        token = self.client.get(reverse("accounts_api:csrf")).data["csrfToken"]
        response = self.client.post(
            reverse("accounts_api:login"), {"username": username, "password": password},
            format="json", HTTP_X_CSRFTOKEN=token,
        )
        return response.data["csrfToken"]

    def send(self, method, name, data=None, token=None):
        return getattr(self.client, method)(
            reverse(f"accounts_api:{name}"), data or {}, format="json",
            HTTP_X_CSRFTOKEN=self.token if token is None else token,
        )

    def settings_status(self):
        return self.client.get(reverse("accounts_api:settings")).status_code

    def google_only_account(self):
        self.user.set_unusable_password()
        self.user.save()
        GoogleIdentity.objects.create(user=self.user, subject="google-sub-1", email="noe@example.com")
        # Mengganti password mengakhiri sesi lama, jadi akun Google ini masuk lagi.
        self.client.force_login(self.user)
        self.token = self.client.get(reverse("accounts_api:csrf")).data["csrfToken"]


class SettingsDataTests(SettingsApiTestCase):
    def test_urls_use_api_accounts_settings_prefix(self):
        for name, path in [
            ("settings", "/api/accounts/settings/"),
            ("settings_profile", "/api/accounts/settings/profile/"),
            ("settings_preferences", "/api/accounts/settings/preferences/"),
            ("settings_password", "/api/accounts/settings/password/"),
            ("settings_delete", "/api/accounts/settings/delete/"),
        ]:
            self.assertEqual(reverse(f"accounts_api:{name}"), path)

    def test_settings_return_everything_the_page_shows(self):
        response = self.client.get(reverse("accounts_api:settings"))

        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertEqual(data["username"], "noew")
        self.assertEqual(data["email"], "noe@example.com")
        self.assertEqual(data["full_name"], "Noe Andrew")
        self.assertEqual(data["initials"], "NA")
        self.assertEqual(data["domicile"], "Kota Medan, Sumatera Utara")
        self.assertEqual(data["domicile_code"], "12.71")
        self.assertEqual(data["birth_date"], "2005-05-17")
        self.assertEqual(data["social_contact"], "@noe")
        self.assertEqual(data["preferred_categories"], ["buku", "pakaian"])
        self.assertIs(data["email_notifications"], True)
        self.assertIs(data["profile_visibility"], True)
        self.assertEqual(data["language"], "id")
        self.assertIs(data["is_google_account"], False)
        self.assertIs(data["can_change_password"], True)
        self.assertIs(data["delete_requires_google"], False)
        # Statistik masih "Belum ada data", sama seperti web.
        self.assertIsNone(data["items_exchanged"])
        self.assertIsNone(data["reputation_percent"])
        self.assertTrue(data["password_help"])
        self.assertTrue(all(isinstance(text, str) for text in data["password_help"]))

    def test_settings_require_login(self):
        self.send("post", "logout")
        self.assertEqual(self.settings_status(), 401)


class SettingsProfileTests(SettingsApiTestCase):
    def valid_profile(self, **overrides):
        data = {
            "username": "noe_baru", "full_name": "Noe Andrew Silalahi", "email": "noe.baru@example.com",
            "domicile": "Kota Depok, Jawa Barat", "domicile_code": "32.76",
            "preferred_categories": ["buku", "hobi"], "birth_date": "2005-05-17", "social_contact": "@noe.baru",
        }
        data.update(overrides)
        return data

    @patch("accounts.regions.lookup_region", return_value=DEPOK)
    def test_edit_profile_saves_every_field(self, _lookup):
        response = self.send("put", "settings_profile", self.valid_profile())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["detail"], "Profil berhasil diperbarui.")
        self.user.refresh_from_db()
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(self.user.username, "noe_baru")
        self.assertEqual(self.user.get_full_name(), "Noe Andrew Silalahi")
        self.assertEqual(self.user.email, "noe.baru@example.com")
        self.assertEqual((profile.domicile, profile.domicile_code), ("Kota Depok, Jawa Barat", "32.76"))
        self.assertEqual(profile.preferred_categories, ["buku", "hobi"])
        self.assertEqual(profile.social_contact, "@noe.baru")
        # Inisial web memakai dua kata pertama nama lengkap.
        self.assertEqual(response.data["settings"]["full_name"], "Noe Andrew Silalahi")
        self.assertEqual(response.data["settings"]["initials"], "NA")

    def test_profile_rules_match_the_web_form(self):
        User.objects.create_user(username="dipakai", email="dipakai@example.com", password=PASSWORD)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()

        response = self.send("put", "settings_profile", self.valid_profile(
            username="dipakai", email="DIPAKAI@example.com", domicile_code="", birth_date=tomorrow,
        ))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["username"], ["Username ini sudah digunakan oleh akun lain."])
        self.assertEqual(response.data["email"], ["Email ini sudah digunakan oleh akun lain."])
        self.assertEqual(response.data["birth_date"], ["Tanggal lahir tidak boleh di masa depan."])
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "noew")

    def test_location_and_birth_date_are_required(self):
        response = self.send("put", "settings_profile", self.valid_profile(
            domicile="", domicile_code="", birth_date="",
        ))

        self.assertEqual(response.status_code, 400)
        self.assertIn("domicile", response.data)
        self.assertIn("birth_date", response.data)

    def test_google_account_keeps_its_verified_email(self):
        GoogleIdentity.objects.create(user=self.user, subject="google-sub-1", email="noe@example.com")

        response = self.send("put", "settings_profile", self.valid_profile(
            email="lain@example.com", domicile_code="",
        ))

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "noe@example.com")
        self.assertIs(response.data["settings"]["is_google_account"], True)

    def test_edit_profile_requires_csrf_token(self):
        response = self.client.put(reverse("accounts_api:settings_profile"), self.valid_profile(), format="json")
        self.assertEqual(response.status_code, 403)


class SettingsPreferencesTests(SettingsApiTestCase):
    def test_save_preferences(self):
        response = self.send("put", "settings_preferences", {
            "email_notifications": False, "profile_visibility": False, "language": "en",
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["detail"], "Preferensi berhasil disimpan.")
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(
            (profile.email_notifications, profile.profile_visibility, profile.language), (False, False, "en"),
        )
        self.assertIs(response.data["settings"]["email_notifications"], False)
        self.assertEqual(response.data["settings"]["language"], "en")

    def test_unknown_language_is_rejected(self):
        response = self.send("put", "settings_preferences", {
            "email_notifications": True, "profile_visibility": True, "language": "jv",
        })

        self.assertEqual(response.status_code, 400)
        self.assertIn("language", response.data)


class SettingsPasswordTests(SettingsApiTestCase):
    def change(self, old=PASSWORD, new="Kata-Sandi-Baru-2026", confirm=None):
        return self.send("post", "settings_password", {
            "old_password": old, "new_password1": new,
            "new_password2": new if confirm is None else confirm,
        })

    def test_change_password_keeps_the_session(self):
        response = self.change()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["detail"], "Password berhasil diubah.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Kata-Sandi-Baru-2026"))
        self.assertEqual(self.settings_status(), 200)

    def test_wrong_old_password_is_rejected(self):
        response = self.change(old="salah")

        self.assertEqual(response.status_code, 400)
        self.assertIn("old_password", response.data)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_new_passwords_must_match_and_pass_validation(self):
        self.assertIn("new_password2", self.change(confirm="Berbeda-2026").data)
        self.assertIn("new_password2", self.change(new="12345678").data)

    def test_accounts_without_a_password_are_managed_by_google(self):
        self.google_only_account()

        response = self.change()

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Keamanan akun ini dikelola melalui Google.")


@override_settings(GOOGLE_CLIENT_ID="web-client.apps.googleusercontent.com")
class SettingsDeleteAccountTests(SettingsApiTestCase):
    DELETED = (
        "Akun dan data milikmu berhasil dihapus permanen. "
        "Kamu dapat mendaftar lagi dengan email yang sama."
    )

    def test_delete_with_password_removes_everything_and_signs_out(self):
        response = self.send("post", "settings_delete", {"password": PASSWORD, "confirm": True})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["detail"], self.DELETED)
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertFalse(Profile.objects.filter(user_id=self.user.pk).exists())
        self.assertEqual(self.settings_status(), 401)

    def test_wrong_password_or_missing_confirmation_keeps_the_account(self):
        response = self.send("post", "settings_delete", {"password": "salah", "confirm": True})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["password"], ["Password tidak benar."])

        response = self.send("post", "settings_delete", {"password": PASSWORD, "confirm": False})
        self.assertEqual(response.status_code, 400)
        self.assertIn("confirm", response.data)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_google_account_without_password_deletes_after_google_verification(self):
        self.google_only_account()
        claims = {"subject": "google-sub-1", "email": "noe@example.com", "name": "Noe"}

        with patch("accounts.google_auth.verify_id_token", return_value=claims) as verify:
            response = self.send("post", "settings_delete", {"confirm": True, "id_token": "fresh-token"})

        self.assertEqual(response.status_code, 200)
        verify.assert_called_once_with("fresh-token")
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())

    def test_google_verification_must_be_for_the_same_account(self):
        self.google_only_account()
        self.assertIs(self.client.get(reverse("accounts_api:settings")).data["delete_requires_google"], True)
        message = "Verifikasi ulang akun Google terlebih dahulu sebelum menghapus akun."

        response = self.send("post", "settings_delete", {"confirm": True})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], message)

        other = {"subject": "google-sub-lain", "email": "lain@gmail.com", "name": "Lain"}
        with patch("accounts.google_auth.verify_id_token", return_value=other):
            response = self.send("post", "settings_delete", {"confirm": True, "id_token": "token-akun-lain"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], message)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_delete_requires_csrf_token(self):
        response = self.client.post(
            reverse("accounts_api:settings_delete"), {"password": PASSWORD, "confirm": True}, format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
