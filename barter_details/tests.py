from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import Profile
from keranjang.models import CartItem
from profile_post.models import BarterOffer, BarterReview
from .models import Barter, Bid


class BarterDetailTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            username='item-owner',
            first_name='Owner',
            last_name='Person',
            password='test-password',
        )
        self.viewer = user_model.objects.create_user(
            username='viewer-user',
            first_name='Viewer',
            last_name='Person',
            password='test-password',
        )
        Profile.objects.create(user=self.owner, social_contact='@owner-contact')
        Profile.objects.create(user=self.viewer, social_contact='@viewer-contact')
        self.barter = Barter.objects.create(
            owner=self.owner,
            title='A repairable lamp',
            description='A' * 600,
            item_year=None,
            condition=Barter.ConditionChoices.GOOD,
            condition_percentage=None,
            item_location='',
            item_replacement='',
        )

    def test_details_use_the_listing_owner_profile(self):
        self.client.force_login(self.viewer)

        response = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['profile_initials'], 'OP')
        self.assertEqual(response.context['preferred_contact'], '@owner-contact')
        self.assertNotContains(response, '@viewer-contact')

    def test_optional_details_and_shipping_method_are_not_rendered_as_none(self):
        self.client.force_login(self.viewer)

        response = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )

        self.assertNotContains(response, 'None')
        self.assertNotContains(response, 'COD / Temu Langsung')
        self.assertContains(response, 'A' * 600)
        self.assertContains(response, 'class="item-description"')

    def test_owner_does_not_see_the_details_action_footer(self):
        self.client.force_login(self.owner)

        response = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )

        self.assertNotContains(response, 'class="site-footer"')
        self.assertNotContains(response, 'id="bid-modal"')

    def test_offer_form_uses_listing_fields_without_requested_item_field(self):
        self.client.force_login(self.viewer)
        response = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )

        self.assertContains(response, 'name="replacement_location"')
        self.assertContains(response, 'name="replacement_category"')
        self.assertContains(response, 'value="goods"')
        self.assertNotContains(response, 'name="item_replacement"')
        self.assertNotContains(response, 'name="condition_percentage"')

    def test_offer_submission_accepts_one_character_description_and_profile_fields(self):
        self.client.force_login(self.viewer)

        response = self.client.post(
            reverse('barter_details:submit_bid_ajax', args=[self.barter.pk]),
            {
                'replacement_type': Bid.ReplacementType.GOODS,
                'replacement_item': 'A',
                'replacement_description': 'B',
                'replacement_thumbnail': '',
                'replacement_location': 'Depok',
                'replacement_location_code': '32.76',
                'replacement_category': 'buku',
                'condition': Bid.ConditionChoices.GOOD,
            },
        )

        self.assertEqual(response.status_code, 201, response.content)
        offer = BarterOffer.objects.get()
        self.assertEqual(offer.post, self.barter)
        self.assertEqual(offer.offerer, self.viewer)
        self.assertEqual(offer.offered_item_title, 'A')
        self.assertEqual(offer.offered_item_location, 'Depok')
        self.assertEqual(offer.offered_item_location_code, '32.76')
        self.assertEqual(offer.offered_item_category, 'buku')
        self.assertEqual(offer.offered_item_condition, Bid.ConditionChoices.GOOD)
        bid = Bid.objects.get()
        self.assertEqual(bid.target, self.barter)
        self.assertEqual(bid.bidder, self.viewer)
        self.assertEqual(bid.replacement_item, 'A')
        self.assertEqual(bid.condition, Bid.ConditionChoices.GOOD)
        self.assertTrue(
            CartItem.objects.filter(user=self.viewer, barter=self.barter).exists()
        )

        self.client.force_login(self.owner)
        self.barter.refresh_from_db()
        self.assertTrue(self.barter.is_profile_post)
        owner_posts_response = self.client.get(
            reverse('profile_post:get_posts_json')
        )
        self.assertIn(
            str(self.barter.pk),
            [post['id'] for post in owner_posts_response.json()['posts']],
        )
        inbox_response = self.client.get(
            reverse('profile_post:get_post_offers', args=[self.barter.pk])
        )
        self.assertEqual(inbox_response.status_code, 200)
        self.assertEqual(len(inbox_response.json()['offers']), 1)
        self.assertEqual(inbox_response.json()['offers'][0]['offered_item_title'], 'A')

    def test_submit_bid_ajax_updates_existing_active_offer_and_cancel_removes_both(self):
        self.client.force_login(self.viewer)
        payload = {
            'replacement_type': Bid.ReplacementType.GOODS,
            'replacement_item': 'Old Item',
            'replacement_description': 'Old desc',
            'replacement_thumbnail': '',
            'replacement_location': 'Depok',
            'replacement_location_code': '32.76',
            'replacement_category': 'buku',
            'condition': Bid.ConditionChoices.GOOD,
        }
        create_res = self.client.post(
            reverse('barter_details:submit_bid_ajax', args=[self.barter.pk]),
            payload,
        )
        self.assertEqual(create_res.status_code, 201)

        update_res = self.client.post(
            reverse('barter_details:submit_bid_ajax', args=[self.barter.pk]),
            {
                **payload,
                'replacement_item': 'Updated Item',
                'replacement_description': 'Updated desc',
                'condition': Bid.ConditionChoices.NEW,
            },
        )
        self.assertEqual(update_res.status_code, 200)
        self.assertTrue(update_res.json()['updated'])
        self.assertEqual(Bid.objects.count(), 1)
        self.assertEqual(BarterOffer.objects.count(), 1)
        self.assertEqual(Bid.objects.get().replacement_item, 'Updated Item')
        self.assertEqual(BarterOffer.objects.get().offered_item_title, 'Updated Item')
        self.assertEqual(
            BarterOffer.objects.get().offered_item_condition,
            Bid.ConditionChoices.NEW,
        )

        detail_res = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )
        self.assertContains(detail_res, 'Tersedia')
        self.assertContains(detail_res, 'Sudah di Keranjang')
        self.assertContains(detail_res, 'Penawaran Sudah Diajukan')
        self.assertContains(detail_res, 'Ubah Penawaran')
        self.assertContains(detail_res, 'Batalkan Penawaran')
        self.assertContains(detail_res, 'value="Updated Item"')
        self.assertContains(detail_res, 'value="32.76"')

        cancel_res = self.client.post(
            reverse('barter_details:cancel_bid_ajax', args=[self.barter.pk])
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertFalse(Bid.objects.exists())
        self.assertFalse(BarterOffer.objects.exists())
        self.assertTrue(
            CartItem.objects.filter(user=self.viewer, barter=self.barter).exists()
        )

        missing_cancel = self.client.post(
            reverse('barter_details:cancel_bid_ajax', args=[self.barter.pk])
        )
        self.assertEqual(missing_cancel.status_code, 404)

        self.barter.status = Barter.StatusChoices.NEGOTIATING
        self.barter.save(update_fields=['status'])
        non_avail_cancel = self.client.post(
            reverse('barter_details:cancel_bid_ajax', args=[self.barter.pk])
        )
        self.assertEqual(non_avail_cancel.status_code, 400)

        self.client.logout()
        anon_cancel = self.client.post(
            reverse('barter_details:cancel_bid_ajax', args=[self.barter.pk])
        )
        self.assertEqual(anon_cancel.status_code, 401)

    def test_detail_page_hides_percentage_and_renders_negotiating_and_bartered_states(self):
        self.barter.condition_percentage = 85
        self.barter.save(update_fields=['condition_percentage'])
        offer = BarterOffer.objects.create(
            post=self.barter,
            offerer=self.viewer,
            offered_item_title='Buku',
            offered_item_description='Bagus',
            offerer_contact='@viewer-contact',
            is_selected=True,
        )
        self.barter.status = Barter.StatusChoices.NEGOTIATING
        self.barter.is_profile_post = True
        self.barter.save(update_fields=['status', 'is_profile_post'])

        self.client.force_login(self.viewer)
        neg_winner = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )
        self.assertNotContains(neg_winner, '(85%)')
        self.assertContains(neg_winner, 'Bekas - Layak Pakai')
        self.assertContains(neg_winner, 'Dalam Negosiasi')
        self.assertContains(neg_winner, 'Penawaran Anda Dipilih')
        self.assertContains(neg_winner, '@owner-contact')
        self.assertNotContains(neg_winner, 'id="open-cart"')
        self.assertNotContains(neg_winner, 'id="open-bid"')

        bystander = get_user_model().objects.create_user(
            username='bystander', password='test-password',
        )
        self.client.force_login(bystander)
        neg_other = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )
        self.assertContains(neg_other, 'Barang Sedang Dalam Negosiasi')
        self.assertNotContains(neg_other, 'Penawaran Anda Dipilih')

        self.barter.status = Barter.StatusChoices.BARTERED
        self.barter.save(update_fields=['status'])
        bartered_other = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )
        self.assertContains(bartered_other, 'Barang Sudah Dibarter')

        self.client.force_login(self.viewer)
        bartered_winner = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )
        self.assertContains(bartered_winner, 'id="detail-review-form"')

        BarterReview.objects.create(
            post=self.barter,
            reviewer=self.viewer,
            reviewee=self.owner,
            role=BarterReview.RoleChoices.OFFERER_TO_OWNER,
            rating=5,
            comment='Sangat baik',
        )
        BarterReview.objects.create(
            post=self.barter,
            reviewer=self.owner,
            reviewee=self.viewer,
            role=BarterReview.RoleChoices.OWNER_TO_OFFERER,
            rating=4,
            comment='Tepat waktu',
        )
        reviewed_winner = self.client.get(
            reverse('barter_details:barter_detail', args=[self.barter.pk])
        )
        self.assertNotContains(reviewed_winner, 'id="detail-review-form"')
        self.assertContains(reviewed_winner, 'Rating: 5/5')
        self.assertContains(reviewed_winner, 'Sangat baik')
        self.assertContains(reviewed_winner, 'Ulasan dari Pemilik Barang')
        self.assertContains(reviewed_winner, 'Tepat waktu')
        self.assertTrue(offer.is_selected)