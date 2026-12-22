import uuid

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils.crypto import get_random_string
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase

from accounts.models import Profile
from barter_details.models import Barter, Bid
from keranjang.models import CartItem
from profile_post.models import BarterOffer, BarterReview


User = get_user_model()


class KeranjangApiTests(APITestCase):
    def setUp(self):
        self.password = "Rahasia-Kuat-2026"
        self.user = User.objects.create_user(
            username="cart-buyer",
            email="buyer-secret@example.test",
            password=self.password,
        )
        self.other = User.objects.create_user(
            username="cart-other",
            email="other-secret@example.test",
            password=self.password,
        )
        self.owner = User.objects.create_user(
            username="cart-owner",
            email="owner-secret@example.test",
            password=self.password,
            first_name="Seller Name",
        )
        Profile.objects.create(
            user=self.owner,
            domicile="Kota Depok, Jawa Barat",
            social_contact="@seller_wa",
        )
        self.barter = Barter.objects.create(
            owner=self.owner,
            title="Kamera Film",
            description="Kamera analog terawat",
            condition=Barter.ConditionChoices.GOOD,
            item_location="Kota Depok, Jawa Barat",
            location_code="32.76",
            item_replacement="Lensa",
            category="elektronik",
        )
        self.other_barter = Barter.objects.create(
            owner=self.owner,
            title="Sepeda Lipat",
            description="Sepeda siap pakai",
            condition=Barter.ConditionChoices.NEW,
            item_location="Kota Bandung, Jawa Barat",
            location_code="32.73",
            item_replacement="Jaket",
            category="hobi",
        )
        self.cart_url = reverse("barter_details:barter_details_api:cart-add")

    def session_client(self, user):
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(client.login(username=user.username, password=self.password))
        csrf_token = get_random_string(32)
        client.cookies["csrftoken"] = csrf_token
        return client, csrf_token

    def token_client(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        return client

    def remove_url(self, barter_id):
        return reverse(
            "barter_details:barter_details_api:cart-remove",
            args=[barter_id],
        )

    def favorite_url(self, barter_id):
        return reverse(
            "barter_details:barter_details_api:cart-toggle-favorite",
            args=[barter_id],
        )

    def test_cart_urls_are_under_api_prefix(self):
        self.assertEqual(self.cart_url, "/api/v1/cart/")
        self.assertEqual(
            self.remove_url(self.barter.pk),
            f"/api/v1/cart/{self.barter.pk}/",
        )
        self.assertEqual(
            self.favorite_url(self.barter.pk),
            f"/api/v1/cart/{self.barter.pk}/favorite/",
        )

    def test_cart_endpoints_require_authentication(self):
        anon = APIClient()
        self.assertEqual(anon.get(self.cart_url).status_code, 401)
        self.assertEqual(
            anon.post(self.cart_url, {"barter": str(self.barter.pk)}, format="json").status_code,
            401,
        )
        self.assertEqual(anon.delete(self.remove_url(self.barter.pk)).status_code, 401)
        self.assertEqual(anon.post(self.favorite_url(self.barter.pk)).status_code, 401)

    def test_cart_add_works_with_session_and_token_authentication(self):
        client, csrf = self.session_client(self.user)

        no_csrf = client.post(
            self.cart_url,
            {"barter": str(self.barter.pk)},
            format="json",
        )
        self.assertEqual(no_csrf.status_code, 403)

        created = client.post(
            self.cart_url,
            {"barter": str(self.barter.pk)},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["barter_id"], str(self.barter.pk))
        self.assertFalse(created.data["is_favorite"])

        duplicate = client.post(
            self.cart_url,
            {"barter": str(self.barter.pk)},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(CartItem.objects.filter(user=self.user).count(), 1)

        token_client = self.token_client(self.other)
        token_add = token_client.post(
            self.cart_url,
            {"barter": str(self.barter.pk)},
            format="json",
        )
        self.assertEqual(token_add.status_code, 201)

    def test_cart_add_validates_target_ownership_and_availability(self):
        client, csrf = self.session_client(self.user)
        self.assertEqual(
            client.post(
                self.cart_url,
                {"barter": "invalid-uuid"},
                format="json",
                HTTP_X_CSRFTOKEN=csrf,
            ).status_code,
            404,
        )
        self.assertEqual(
            client.post(
                self.cart_url,
                {"barter": str(uuid.uuid4())},
                format="json",
                HTTP_X_CSRFTOKEN=csrf,
            ).status_code,
            404,
        )

        owner_client, owner_csrf = self.session_client(self.owner)
        self.assertEqual(
            owner_client.post(
                self.cart_url,
                {"barter": str(self.barter.pk)},
                format="json",
                HTTP_X_CSRFTOKEN=owner_csrf,
            ).status_code,
            400,
        )

        self.barter.status = Barter.StatusChoices.NEGOTIATING
        self.barter.save(update_fields=["status"])
        self.assertEqual(
            client.post(
                self.cart_url,
                {"barter": str(self.barter.pk)},
                format="json",
                HTTP_X_CSRFTOKEN=csrf,
            ).status_code,
            409,
        )

    def test_get_cart_returns_only_own_items_with_barter_details_without_email(self):
        regular = CartItem.objects.create(user=self.user, barter=self.barter, is_favorite=False)
        favorite = CartItem.objects.create(user=self.user, barter=self.other_barter, is_favorite=True)
        CartItem.objects.create(user=self.other, barter=self.barter, is_favorite=True)

        client, _ = self.session_client(self.user)
        response = client.get(self.cart_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)
        self.assertEqual(response.data[0]["id"], favorite.id)
        self.assertTrue(response.data[0]["is_favorite"])
        self.assertEqual(response.data[0]["barter_id"], str(self.other_barter.pk))
        self.assertEqual(response.data[0]["barter"]["title"], "Sepeda Lipat")
        self.assertEqual(response.data[0]["barter"]["category_label"], "Hobi")
        self.assertEqual(response.data[0]["barter"]["status_label"], "Tersedia")
        self.assertEqual(response.data[0]["owner_username"], "cart-owner")
        self.assertEqual(response.data[0]["owner_name"], "Seller Name")
        self.assertEqual(response.data[0]["owner_contact"], "@seller_wa")
        self.assertEqual(response.data[1]["id"], regular.id)
        self.assertFalse(response.data[1]["is_favorite"])
        self.assertNotContains(response, "owner-secret@example.test")

        filtered = client.get(self.cart_url, {"q": "Kamera", "location": "Depok"})
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual([item["id"] for item in filtered.data], [regular.id])

    def test_toggle_favorite_and_delete_under_session_enforce_ownership(self):
        own_item = CartItem.objects.create(user=self.user, barter=self.barter, is_favorite=False)
        other_item = CartItem.objects.create(
            user=self.other, barter=self.other_barter, is_favorite=False,
        )

        client, csrf = self.session_client(self.user)

        toggled_on = client.post(
            self.favorite_url(self.barter.pk),
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(toggled_on.status_code, 200)
        self.assertTrue(toggled_on.data["is_favorite"])
        own_item.refresh_from_db()
        self.assertTrue(own_item.is_favorite)

        explicit_off = client.post(
            self.favorite_url(self.barter.pk),
            {"is_favorite": False},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(explicit_off.status_code, 200)
        self.assertFalse(explicit_off.data["is_favorite"])

        invalid_fav = client.post(
            self.favorite_url(self.barter.pk),
            {"is_favorite": "invalid-bool"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(invalid_fav.status_code, 400)

        other_fav = client.post(
            self.favorite_url(self.other_barter.pk),
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(other_fav.status_code, 404)
        other_item.refresh_from_db()
        self.assertFalse(other_item.is_favorite)

        other_del = client.delete(
            self.remove_url(self.other_barter.pk),
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(other_del.status_code, 404)
        self.assertTrue(CartItem.objects.filter(pk=other_item.pk).exists())

        own_del = client.delete(
            self.remove_url(self.barter.pk),
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(own_del.status_code, 204)
        self.assertFalse(CartItem.objects.filter(pk=own_item.pk).exists())

    def test_get_cart_exposes_offer_status_winner_and_review_state(self):
        barter_pending = self.barter
        barter_rejected = Barter.objects.create(
            owner=self.owner,
            title="Kamera Rejected",
            description="Rejected bid test",
            condition=Barter.ConditionChoices.GOOD,
            item_location="Kota Depok, Jawa Barat",
        )
        barter_selected = self.other_barter
        barter_no_offer = Barter.objects.create(
            owner=self.owner,
            title="Meja Kayu",
            description="Belum ditawar",
            condition=Barter.ConditionChoices.NEW,
            item_location="Kota Bekasi, Jawa Barat",
        )

        CartItem.objects.create(user=self.user, barter=barter_pending)
        CartItem.objects.create(user=self.user, barter=barter_rejected)
        CartItem.objects.create(user=self.user, barter=barter_selected, is_favorite=True)
        CartItem.objects.create(user=self.user, barter=barter_no_offer)

        Bid.objects.create(
            target=barter_pending,
            bidder=self.user,
            replacement_item="Lensa",
            replacement_description="Jernih",
            condition=Bid.ConditionChoices.GOOD,
            status=Bid.Status.PENDING,
        )
        Bid.objects.create(
            target=barter_rejected,
            bidder=self.user,
            replacement_item="Tripod",
            replacement_description="Kokoh",
            condition=Bid.ConditionChoices.GOOD,
            status=Bid.Status.REJECTED,
        )
        barter_selected.status = Barter.StatusChoices.BARTERED
        barter_selected.is_profile_post = True
        barter_selected.save(update_fields=["status", "is_profile_post"])
        BarterOffer.objects.create(
            post=barter_selected,
            offerer=self.user,
            offered_item_title="Jaket",
            offered_item_description="Baru",
            is_selected=True,
        )
        BarterReview.objects.create(
            post=barter_selected,
            reviewer=self.user,
            reviewee=self.owner,
            role=BarterReview.RoleChoices.OFFERER_TO_OWNER,
            rating=5,
            comment="Barang sesuai",
        )

        client, _ = self.session_client(self.user)
        response = client.get(self.cart_url)

        self.assertEqual(response.status_code, 200)
        by_barter = {item["barter_id"]: item for item in response.data}

        self.assertTrue(by_barter[str(barter_selected.pk)]["has_user_offered"])
        self.assertEqual(by_barter[str(barter_selected.pk)]["user_offer_status"], "selected")
        self.assertTrue(by_barter[str(barter_selected.pk)]["is_selected_offerer"])
        self.assertEqual(
            by_barter[str(barter_selected.pk)]["to_owner_review"],
            {"rating": 5, "comment": "Barang sesuai"},
        )

        self.assertTrue(by_barter[str(barter_pending.pk)]["has_user_offered"])
        self.assertEqual(by_barter[str(barter_pending.pk)]["user_offer_status"], "pending")
        self.assertFalse(by_barter[str(barter_pending.pk)]["is_selected_offerer"])
        self.assertIsNone(by_barter[str(barter_pending.pk)]["to_owner_review"])

        self.assertFalse(by_barter[str(barter_rejected.pk)]["has_user_offered"])
        self.assertEqual(by_barter[str(barter_rejected.pk)]["user_offer_status"], "rejected")
        self.assertFalse(by_barter[str(barter_rejected.pk)]["is_selected_offerer"])

        self.assertFalse(by_barter[str(barter_no_offer.pk)]["has_user_offered"])
        self.assertEqual(by_barter[str(barter_no_offer.pk)]["user_offer_status"], "")
        self.assertFalse(by_barter[str(barter_no_offer.pk)]["is_selected_offerer"])
