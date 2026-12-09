from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError
from django.urls import reverse

from . import google_auth
from .models import GoogleIdentity
from .test_api_settings import PASSWORD, SettingsApiTestCase

User = get_user_model()


class AccountApiFailureTests(SettingsApiTestCase):
    """Kegagalan server dan database pada API akun app tampil sebagai pesan yang jelas."""

    def test_region_search_rejects_a_query_the_region_service_refuses(self):
        with patch("accounts.api_views.regions.search_regions", side_effect=ValueError):
            response = self.client.get(reverse("accounts_api:regions"), {"q": "dep"})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Kata pencarian tidak valid.")

    @patch("accounts.regions.lookup_region", return_value={
        "code": "32.76", "name": "Kota Depok", "province_code": "32",
        "province_name": "Jawa Barat", "label": "Kota Depok, Jawa Barat",
    })
    def test_profile_completion_reports_a_username_taken_while_saving(self, _lookup):
        with patch("accounts.api_views.GoogleProfileCompletionForm.save", side_effect=IntegrityError):
            response = self.send("post", "profile_complete", {
                "username": "noew", "domicile": "Kota Depok, Jawa Barat", "domicile_code": "32.76",
                "preferred_categories": ["buku"],
            })

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["username"], ["Username ini sudah digunakan oleh akun lain."])

    def test_settings_profile_reports_a_username_taken_while_saving(self):
        with patch("accounts.api_views.ProfileForm.save", side_effect=IntegrityError):
            response = self.send("put", "settings_profile", {
                "username": "noew", "full_name": "Noe Andrew", "email": "noe@example.com",
                "domicile": "Kota Medan, Sumatera Utara", "domicile_code": "12.71",
                "preferred_categories": ["buku"], "birth_date": "2005-05-17", "social_contact": "@noe",
            })

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["username"], ["Username ini sudah digunakan oleh akun lain."])

    def change_password(self):
        return self.send("post", "settings_password", {
            "old_password": PASSWORD, "new_password1": "Sandi-Baru-2026!", "new_password2": "Sandi-Baru-2026!",
        })

    def test_password_change_rechecks_the_old_password_inside_the_transaction(self):
        with patch.object(User, "check_password", side_effect=[True, False]):
            response = self.change_password()

        self.assertEqual(response.status_code, 400)
        self.assertIn("old_password", response.data)

    def test_password_change_for_a_removed_account_ends_the_session(self):
        with patch.object(User.objects, "select_for_update", side_effect=User.DoesNotExist):
            response = self.change_password()

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["detail"], "Sesi berakhir. Silakan masuk lagi.")
        self.assertEqual(self.settings_status(), 401)

    def test_password_change_reports_a_database_failure(self):
        with patch.object(User.objects, "select_for_update", side_effect=DatabaseError):
            response = self.change_password()

        self.assertEqual(response.status_code, 503)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_password_change_keeps_a_linked_google_account_signed_in(self):
        GoogleIdentity.objects.create(user=self.user, subject="google-sub-1", email="noe@example.com")

        response = self.change_password()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.settings_status(), 200)

    def test_google_reauthentication_that_google_rejects_blocks_deletion(self):
        self.google_only_account()
        with patch("accounts.google_auth.verify_id_token", side_effect=google_auth.GoogleLoginError("x")):
            response = self.send("post", "settings_delete", {"confirm": True, "id_token": "token"})

        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_deletion_reports_validation_and_database_failures(self):
        for error, status_code in [
            (ValidationError("Password saat ini tidak benar."), 400),
            (DatabaseError(), 503),
        ]:
            with patch("accounts.api_views.permanently_delete_account", side_effect=error):
                response = self.send("post", "settings_delete", {"password": PASSWORD, "confirm": True})

            self.assertEqual(response.status_code, status_code, error)
            self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
