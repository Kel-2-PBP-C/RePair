from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils.crypto import get_random_string
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase

from accounts.models import Profile
from barter_details.models import Barter, Bid
from profile_post.models import BarterOffer, BarterReview


User = get_user_model()


class BarterBidApiIntegrationTests(APITestCase):
    def setUp(self):
        self.password = "Rahasia-Kuat-2026"
        self.owner = User.objects.create_user(
            username="item-owner",
            email="owner-secret@example.test",
            password=self.password,
        )
        self.bidder = User.objects.create_user(
            username="bidder-user",
            email="bidder-secret@example.test",
            password=self.password,
            first_name="Bidder Name",
        )
        self.other = User.objects.create_user(
            username="other-user",
            email="other-secret@example.test",
            password=self.password,
        )
        Profile.objects.create(
            user=self.owner,
            domicile="Kota Depok, Jawa Barat",
            social_contact="@owner_wa",
        )
        Profile.objects.create(
            user=self.bidder,
            domicile="Kota Bogor, Jawa Barat",
            social_contact="@bidder_wa",
        )
        self.barter = Barter.objects.create(
            owner=self.owner,
            title="Mechanical Keyboard",
            description="Blue switches, good condition",
            condition=Barter.ConditionChoices.GOOD,
            item_location="Kota Depok, Jawa Barat",
            location_code="32.76",
            category="elektronik",
        )
        self.bids_url = reverse("barter_details:barter_details_api:bid-list")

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

    def bid_payload(self, **overrides):
        data = {
            "target": str(self.barter.pk),
            "replacement_type": Bid.ReplacementType.GOODS,
            "replacement_item": "Monitor 24 inch",
            "replacement_description": "No dead pixels",
            "replacement_thumbnail": "https://example.test/monitor.png",
            "replacement_location": "Kota Bogor, Jawa Barat",
            "replacement_location_code": "32.71",
            "replacement_category": "elektronik",
            "condition": Bid.ConditionChoices.GOOD,
        }
        data.update(overrides)
        return data

    def test_session_bid_creates_single_bid_and_offer_with_contact_without_email(self):
        client, csrf = self.session_client(self.bidder)
        response = client.post(
            self.bids_url,
            self.bid_payload(
                bidder=self.other.pk,
                bidder_username="forged",
                bidder_contact="forged@example.test",
                status=Bid.Status.ACCEPTED,
            ),
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["bidder"], self.bidder.pk)
        self.assertEqual(response.data["bidder_username"], "bidder-user")
        self.assertEqual(response.data["bidder_contact"], "@bidder_wa")
        self.assertEqual(response.data["status"], Bid.Status.PENDING)
        self.assertNotContains(response, "bidder-secret@example.test", status_code=201)

        self.assertEqual(Bid.objects.count(), 1)
        self.assertEqual(BarterOffer.objects.count(), 1)
        offer = BarterOffer.objects.get()
        self.assertEqual(offer.post, self.barter)
        self.assertEqual(offer.offerer, self.bidder)
        self.assertEqual(offer.offered_item_title, "Monitor 24 inch")
        self.assertEqual(offer.offerer_contact, "@bidder_wa")
        self.barter.refresh_from_db()
        self.assertTrue(self.barter.is_profile_post)

    def test_bidder_without_contact_or_profile_never_exposes_email(self):
        client, csrf = self.session_client(self.other)
        response = client.post(
            self.bids_url,
            self.bid_payload(
                replacement_type=Bid.ReplacementType.SERVICE,
                replacement_item="Jasa Servis Laptop",
                replacement_description="Membersihkan dan ganti thermal paste",
            ),
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["bidder_username"], "other-user")
        self.assertEqual(response.data["bidder_contact"], "")
        self.assertNotContains(response, "other-secret@example.test", status_code=201)
        offer = BarterOffer.objects.get()
        self.assertEqual(offer.offerer_contact, "")

    def test_session_bid_is_visible_and_completable_via_profile_post_apis(self):
        bidder_client, bidder_csrf = self.session_client(self.bidder)
        bid_res = bidder_client.post(
            self.bids_url,
            self.bid_payload(),
            format="json",
            HTTP_X_CSRFTOKEN=bidder_csrf,
        )
        self.assertEqual(bid_res.status_code, 201)

        owner_client, owner_csrf = self.session_client(self.owner)
        posts_res = owner_client.get(reverse("profile_post_api:posts-list"))
        self.assertEqual(posts_res.status_code, 200)
        self.assertEqual(posts_res.data["results"][0]["offers_count"], 1)

        offers_res = owner_client.get(
            reverse("profile_post_api:posts-offers", args=[self.barter.pk])
        )
        self.assertEqual(offers_res.status_code, 200)
        self.assertEqual(len(offers_res.data["offers"]), 1)
        offer_id = offers_res.data["offers"][0]["id"]
        self.assertEqual(offers_res.data["offers"][0]["offerer_contact"], "@bidder_wa")

        select_res = owner_client.post(
            reverse("profile_post_api:posts-select-offer", args=[self.barter.pk]),
            {"offer_id": offer_id},
            format="json",
            HTTP_X_CSRFTOKEN=owner_csrf,
        )
        self.assertEqual(select_res.status_code, 200)

        complete_res = owner_client.post(
            reverse("profile_post_api:posts-complete", args=[self.barter.pk]),
            HTTP_X_CSRFTOKEN=owner_csrf,
        )
        self.assertEqual(complete_res.status_code, 200)

        owner_review = owner_client.post(
            reverse("profile_post_api:posts-reviews", args=[self.barter.pk]),
            {"rating": 5, "comment": "Smooth trade"},
            format="json",
            HTTP_X_CSRFTOKEN=owner_csrf,
        )
        self.assertEqual(owner_review.status_code, 201)

        bidder_review = bidder_client.post(
            reverse("profile_post_api:posts-reviews", args=[self.barter.pk]),
            {"rating": 4, "comment": "Good owner"},
            format="json",
            HTTP_X_CSRFTOKEN=bidder_csrf,
        )
        self.assertEqual(bidder_review.status_code, 201)
        self.assertEqual(BarterReview.objects.filter(post=self.barter).count(), 2)

    def test_accept_bid_synchronizes_selected_offer_and_enables_reviews(self):
        bidder_client, bidder_csrf = self.session_client(self.bidder)
        first_bid = bidder_client.post(
            self.bids_url,
            self.bid_payload(replacement_item="Item Satu"),
            format="json",
            HTTP_X_CSRFTOKEN=bidder_csrf,
        )
        self.assertEqual(first_bid.status_code, 201)

        other_client = self.token_client(self.other)
        second_bid = other_client.post(
            self.bids_url,
            self.bid_payload(replacement_item="Item Dua"),
            format="json",
        )
        self.assertEqual(second_bid.status_code, 201)

        owner_client, owner_csrf = self.session_client(self.owner)
        accept_res = owner_client.post(
            reverse("barter_details:barter_details_api:bid-accept", args=[first_bid.data["id"]]),
            HTTP_X_CSRFTOKEN=owner_csrf,
        )
        self.assertEqual(accept_res.status_code, 200)
        self.assertEqual(accept_res.data["status"], Bid.Status.ACCEPTED)
        self.assertEqual(accept_res.data["bidder_username"], "bidder-user")
        self.assertEqual(accept_res.data["bidder_contact"], "@bidder_wa")

        self.assertEqual(
            Bid.objects.get(pk=second_bid.data["id"]).status,
            Bid.Status.REJECTED,
        )
        self.barter.refresh_from_db()
        self.assertEqual(self.barter.status, Barter.StatusChoices.BARTERED)
        self.assertTrue(
            BarterOffer.objects.filter(
                post=self.barter,
                offerer=self.bidder,
                offered_item_title="Item Satu",
                is_selected=True,
            ).exists()
        )
        self.assertFalse(
            BarterOffer.objects.get(
                post=self.barter,
                offerer=self.other,
                offered_item_title="Item Dua",
            ).is_selected
        )

        bidder_review = bidder_client.post(
            reverse("profile_post_api:posts-reviews", args=[self.barter.pk]),
            {"rating": 5, "comment": "Accepted cleanly"},
            format="json",
            HTTP_X_CSRFTOKEN=bidder_csrf,
        )
        self.assertEqual(bidder_review.status_code, 201)

    def test_accept_legacy_bid_without_offer_creates_selected_offer(self):
        legacy_bid = Bid.objects.create(
            target=self.barter,
            bidder=self.bidder,
            replacement_item="Legacy Item",
            replacement_description="Legacy description",
            condition=Bid.ConditionChoices.GOOD,
        )
        owner_client, owner_csrf = self.session_client(self.owner)

        accept_res = owner_client.post(
            reverse("barter_details:barter_details_api:bid-accept", args=[legacy_bid.pk]),
            HTTP_X_CSRFTOKEN=owner_csrf,
        )

        self.assertEqual(accept_res.status_code, 200)
        offer = BarterOffer.objects.get(post=self.barter, offerer=self.bidder)
        self.assertTrue(offer.is_selected)
        self.assertEqual(offer.offered_item_title, "Legacy Item")
        self.assertEqual(offer.offerer_contact, "@bidder_wa")

    def test_patch_delete_and_reject_bid_sync_matching_offer(self):
        web_offer = BarterOffer.objects.create(
            post=self.barter,
            offerer=self.bidder,
            offered_item_title="Web Offer",
            offered_item_description="Submitted on web",
            offerer_contact="@bidder_wa",
        )
        bidder_client, bidder_csrf = self.session_client(self.bidder)
        created = bidder_client.post(
            self.bids_url,
            self.bid_payload(replacement_item="API Offer"),
            format="json",
            HTTP_X_CSRFTOKEN=bidder_csrf,
        )
        bid_id = created.data["id"]

        patched = bidder_client.patch(
            reverse("barter_details:barter_details_api:bid-detail", args=[bid_id]),
            {"replacement_item": "API Offer Edited"},
            format="json",
            HTTP_X_CSRFTOKEN=bidder_csrf,
        )
        self.assertEqual(patched.status_code, 200)
        self.assertTrue(
            BarterOffer.objects.filter(
                post=self.barter,
                offerer=self.bidder,
                offered_item_title="API Offer Edited",
            ).exists()
        )

        deleted = bidder_client.delete(
            reverse("barter_details:barter_details_api:bid-detail", args=[bid_id]),
            HTTP_X_CSRFTOKEN=bidder_csrf,
        )
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(Bid.objects.filter(pk=bid_id).exists())
        self.assertFalse(
            BarterOffer.objects.filter(offered_item_title="API Offer Edited").exists()
        )
        self.assertTrue(BarterOffer.objects.filter(pk=web_offer.pk).exists())

        second = bidder_client.post(
            self.bids_url,
            self.bid_payload(replacement_item="Reject Me"),
            format="json",
            HTTP_X_CSRFTOKEN=bidder_csrf,
        )
        offer_to_reject = BarterOffer.objects.get(offered_item_title="Reject Me")
        offer_to_reject.is_selected = True
        offer_to_reject.save(update_fields=["is_selected"])

        owner_client, owner_csrf = self.session_client(self.owner)
        reject_res = owner_client.post(
            reverse("barter_details:barter_details_api:bid-reject", args=[second.data["id"]]),
            HTTP_X_CSRFTOKEN=owner_csrf,
        )
        self.assertEqual(reject_res.status_code, 200)
        self.assertEqual(reject_res.data["status"], Bid.Status.REJECTED)
        offer_to_reject.refresh_from_db()
        self.assertFalse(offer_to_reject.is_selected)

    def test_bid_list_filters_and_exposes_bidder_fields(self):
        bidder_client, bidder_csrf = self.session_client(self.bidder)
        bidder_client.post(
            self.bids_url,
            self.bid_payload(),
            format="json",
            HTTP_X_CSRFTOKEN=bidder_csrf,
        )

        listing = bidder_client.get(
            self.bids_url,
            {"target": str(self.barter.pk), "status": Bid.Status.PENDING, "mine": "true"},
        )
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.data), 1)
        self.assertEqual(listing.data[0]["bidder_username"], "bidder-user")
        self.assertEqual(listing.data[0]["bidder_contact"], "@bidder_wa")
        self.assertNotContains(listing, "bidder-secret@example.test")

        other_client = self.token_client(self.other)
        self.assertEqual(other_client.get(self.bids_url).data, [])
