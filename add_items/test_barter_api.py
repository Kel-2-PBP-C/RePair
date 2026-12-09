"""Test REST API Barter yang dipakai Main Page Flutter.

Memakai login sesi asli (client.login) dan pemeriksaan CSRF aktif,
bukan force_authenticate, supaya sama dengan cara Flutter mengirim request.
"""
from django.contrib.auth import get_user_model
from django.utils.crypto import get_random_string
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from barter_details.models import Barter


PAYLOAD = {
    'title': 'Kamera Analog',
    'thumbnail': 'https://placehold.co/600x400.png',
    'description': 'Kamera analog masih berfungsi',
    'condition': 'GOOD',
    'condition_percentage': 75,
    'item_year': 2015,
    'item_replacement': 'Lensa',
    'item_location': 'Depok',
}


class BarterApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.password = 'test-only-password-123'
        self.owner = User.objects.create_user('pemilik', password=self.password)
        self.other = User.objects.create_user('orang_lain', password=self.password)
        self.barter = Barter.objects.create(owner=self.owner, **PAYLOAD)
        self.list_url = reverse('add_items:barter_api')
        self.detail_url = reverse('add_items:barter_api_detail', args=[self.barter.pk])

    def login(self, user):
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(client.login(username=user.username, password=self.password))
        # Cookie csrftoken seperti yang disetel Django setelah login.
        token = get_random_string(32)
        client.cookies['csrftoken'] = token
        return client, token

    def test_list_public_and_is_owner(self):
        response = APIClient().get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]['title'], 'Kamera Analog')
        self.assertFalse(response.data[0]['is_owner'])

        client, _ = self.login(self.owner)
        self.assertTrue(client.get(self.list_url).data[0]['is_owner'])
        client, _ = self.login(self.other)
        self.assertFalse(client.get(self.list_url).data[0]['is_owner'])

    def test_create_requires_login(self):
        response = APIClient().post(self.list_url, PAYLOAD, format='json')
        self.assertEqual(response.status_code, 403)

    def test_create_requires_csrf_token(self):
        client, _ = self.login(self.owner)
        response = client.post(self.list_url, PAYLOAD, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertIn('CSRF', str(response.data))

    def test_create_sets_owner_from_session(self):
        client, csrf = self.login(self.other)
        data = {**PAYLOAD, 'title': 'Barang Baru', 'owner': self.owner.pk}
        response = client.post(self.list_url, data, format='json', HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 201)
        created = Barter.objects.get(pk=response.data['id'])
        self.assertEqual(created.owner, self.other)  # owner dari request diabaikan

    def test_create_invalid_data_returns_400(self):
        client, csrf = self.login(self.owner)
        data = {**PAYLOAD, 'condition_percentage': 150, 'item_year': 1800}
        response = client.post(self.list_url, data, format='json', HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 400)
        self.assertIn('condition_percentage', response.data)
        self.assertIn('item_year', response.data)

    def test_create_requires_same_fields_as_web_form(self):
        client, csrf = self.login(self.owner)
        data = {k: v for k, v in PAYLOAD.items()
                if k not in ('thumbnail', 'item_year', 'condition_percentage')}
        response = client.post(self.list_url, data, format='json', HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 400)
        for field in ('thumbnail', 'item_year', 'condition_percentage'):
            self.assertIn(field, response.data)

    def test_response_has_no_removed_fields(self):
        response = APIClient().get(self.list_url)
        self.assertNotIn('shipping_method', response.data[0])

    def test_owner_can_patch_partially(self):
        client, csrf = self.login(self.owner)
        response = client.patch(self.detail_url, {'title': 'Kamera Edit'},
                                format='json', HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 200)
        self.barter.refresh_from_db()
        self.assertEqual(self.barter.title, 'Kamera Edit')
        self.assertEqual(self.barter.item_location, 'Depok')

    def test_other_user_cannot_patch_or_delete(self):
        client, csrf = self.login(self.other)
        patch = client.patch(self.detail_url, {'title': 'x'}, format='json', HTTP_X_CSRFTOKEN=csrf)
        delete = client.delete(self.detail_url, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(patch.status_code, 403)
        self.assertEqual(delete.status_code, 403)
        self.assertTrue(Barter.objects.filter(pk=self.barter.pk, title='Kamera Analog').exists())

    def test_anonymous_cannot_patch_or_delete(self):
        client = APIClient()
        self.assertEqual(client.patch(self.detail_url, {'title': 'x'}, format='json').status_code, 403)
        self.assertEqual(client.delete(self.detail_url).status_code, 403)

    def test_owner_can_delete(self):
        client, csrf = self.login(self.owner)
        response = client.delete(self.detail_url, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Barter.objects.filter(pk=self.barter.pk).exists())
        self.assertEqual(client.get(self.detail_url).status_code, 404)
