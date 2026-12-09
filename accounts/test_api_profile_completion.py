from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from . import regions
from .models import Profile

User = get_user_model()

DEPOK = {
    "code": "32.76", "name": "Kota Depok", "province_code": "32",
    "province_name": "Jawa Barat", "label": "Kota Depok, Jawa Barat",
}


class ProfileCompletionApiTests(TestCase):
    """Setelah register, app membuka Lengkapi Profil seperti halaman complete_profile web."""

    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.user = User.objects.create_user(
            username="baru", email="baru@example.com", password="Rahasia-Kuat-2026",
        )
        Profile.objects.create(user=self.user)
        token = self.client.get(reverse("accounts_api:csrf")).data["csrfToken"]
        response = self.client.post(
            reverse("accounts_api:login"), {"username": "baru", "password": "Rahasia-Kuat-2026"},
            format="json", HTTP_X_CSRFTOKEN=token,
        )
        self.token = response.data["csrfToken"]

    def complete(self, data, token=None):
        return self.client.post(
            reverse("accounts_api:profile_complete"), data, format="json",
            HTTP_X_CSRFTOKEN=self.token if token is None else token,
        )

    def valid_data(self, **overrides):
        data = {
            "username": "noe_andrew", "domicile": "Kota Depok, Jawa Barat",
            "domicile_code": "32.76", "preferred_categories": ["buku", "hobi"],
        }
        data.update(overrides)
        return data

    def test_urls_use_api_accounts_prefix(self):
        self.assertEqual(reverse("accounts_api:regions"), "/api/accounts/regions/")
        self.assertEqual(reverse("accounts_api:profile_complete"), "/api/accounts/profile/complete/")
        self.assertEqual(reverse("accounts_api:profile_skip"), "/api/accounts/profile/skip/")

    # --- Dropdown lokasi (API BogorTech lewat Django) ---

    @patch("accounts.regions.search_regions", return_value=[DEPOK])
    def test_region_search_returns_code_and_label_only(self, search):
        response = self.client.get(reverse("accounts_api:regions"), {"q": "depok"})

        self.assertEqual(response.status_code, 200)
        search.assert_called_once_with("depok")
        self.assertEqual(response.data, {"results": [{"code": "32.76", "label": "Kota Depok, Jawa Barat"}]})

    @patch("accounts.regions.search_regions", return_value=[DEPOK])
    def test_empty_query_lists_the_initial_cities(self, search):
        response = self.client.get(reverse("accounts_api:regions"))

        self.assertEqual(response.status_code, 200)
        search.assert_called_once_with("")

    @patch("accounts.regions.search_regions")
    def test_region_search_rejects_long_queries(self, search):
        response = self.client.get(reverse("accounts_api:regions"), {"q": "x" * 81})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Kata pencarian maksimal 80 karakter.")
        search.assert_not_called()

    @patch("accounts.regions.search_regions", side_effect=regions.RegionServiceError("down"))
    def test_region_service_outage_is_explained(self, _search):
        response = self.client.get(reverse("accounts_api:regions"), {"q": "depok"})

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["detail"], "Daftar kota sementara tidak tersedia. Coba lagi sebentar.")

    def test_region_search_requires_login(self):
        self.client.post(reverse("accounts_api:logout"), HTTP_X_CSRFTOKEN=self.token)
        self.assertEqual(self.client.get(reverse("accounts_api:regions")).status_code, 401)

    # --- Simpan & Lanjutkan ---

    @patch("accounts.regions.lookup_region", return_value=DEPOK)
    def test_save_stores_username_location_and_categories(self, lookup):
        response = self.complete(self.valid_data())

        self.assertEqual(response.status_code, 200)
        lookup.assert_called_with("32.76")
        self.user.refresh_from_db()
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(self.user.username, "noe_andrew")
        self.assertEqual((profile.domicile, profile.domicile_code), ("Kota Depok, Jawa Barat", "32.76"))
        self.assertEqual(profile.preferred_categories, ["buku", "hobi"])
        self.assertTrue(profile.onboarding_completed)
        self.assertEqual(response.data["username"], "noe_andrew")
        self.assertEqual(response.data["domicile_code"], "32.76")
        self.assertEqual(response.data["preferred_categories"], ["buku", "hobi"])
        self.assertTrue(response.data["is_complete"])

    def test_typed_location_without_a_choice_is_saved_as_text(self):
        response = self.complete(self.valid_data(domicile="Pulau Seribu", domicile_code=""))

        self.assertEqual(response.status_code, 200)
        profile = Profile.objects.get(user=self.user)
        self.assertEqual((profile.domicile, profile.domicile_code), ("Pulau Seribu", ""))

    def test_username_taken_by_another_account_is_rejected(self):
        User.objects.create_user(username="noe_andrew", email="lain@example.com", password="x-Rahasia-2026")

        response = self.complete(self.valid_data(domicile_code=""))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["username"], ["Username ini sudah digunakan oleh akun lain."])
        self.assertFalse(Profile.objects.get(user=self.user).onboarding_completed)

    def test_location_is_required(self):
        response = self.complete(self.valid_data(domicile="", domicile_code=""))

        self.assertEqual(response.status_code, 400)
        self.assertIn("domicile", response.data)

    @patch("accounts.regions.lookup_region", return_value=None)
    def test_unknown_region_code_is_rejected(self, _lookup):
        response = self.complete(self.valid_data())

        self.assertEqual(response.status_code, 400)
        self.assertIn("domicile", response.data)

    def test_unknown_category_is_rejected(self):
        response = self.complete(self.valid_data(domicile_code="", preferred_categories=["senjata"]))

        self.assertEqual(response.status_code, 400)
        self.assertIn("preferred_categories", response.data)

    def test_save_requires_csrf_token(self):
        response = self.client.post(reverse("accounts_api:profile_complete"), self.valid_data(), format="json")
        self.assertEqual(response.status_code, 403)

    # --- Lewati Dulu ---

    def test_skip_finishes_onboarding_without_saving_anything(self):
        response = self.client.post(reverse("accounts_api:profile_skip"), HTTP_X_CSRFTOKEN=self.token)

        self.assertEqual(response.status_code, 200)
        profile = Profile.objects.get(user=self.user)
        self.assertTrue(profile.onboarding_completed)
        self.assertEqual(profile.domicile, "")
        self.assertEqual(response.data["username"], "baru")
        self.assertTrue(response.data["is_complete"])

    def test_completion_requires_login(self):
        self.client.post(reverse("accounts_api:logout"), HTTP_X_CSRFTOKEN=self.token)
        token = self.client.get(reverse("accounts_api:csrf")).data["csrfToken"]
        self.assertEqual(self.complete(self.valid_data(), token=token).status_code, 401)
        response = self.client.post(reverse("accounts_api:profile_skip"), HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 401)
