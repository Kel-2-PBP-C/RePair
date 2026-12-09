from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient


@override_settings(PUBLIC_SUPPORT_EMAIL='')
class LegalDocumentApiTests(SimpleTestCase):
    """App menampilkan S&K dan Kebijakan Privasi dari server, bukan dari teks statis di app."""

    def setUp(self):
        self.client = APIClient()

    def get_document(self, slug):
        return self.client.get(reverse('core_api:legal', args=[slug]))

    def assert_same_as_web_page(self, html, page):
        # Satu sumber: isi yang dikirim ke app sama persis dengan isi halaman web.
        self.assertIn(html.strip(), self.client.get(reverse(page)).content.decode())

    def test_urls_use_api_legal_prefix(self):
        self.assertEqual(reverse('core_api:legal', args=['terms']), '/api/legal/terms/')
        self.assertEqual(reverse('core_api:legal', args=['privacy']), '/api/legal/privacy/')

    def test_terms_match_the_web_page(self):
        response = self.get_document('terms')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['slug'], 'terms')
        self.assertEqual(response.data['title'], 'Syarat & Ketentuan dan Kebijakan Privasi.')
        html = response.data['html']
        self.assertIn('Terakhir diperbarui', html)
        self.assertIn('<strong>Tentang RePair:</strong>', html)
        self.assertIn('href="/privacy/"', html)
        self.assert_same_as_web_page(html, 'core:terms')

    @override_settings(PUBLIC_SUPPORT_EMAIL='tim@repair.test')
    def test_privacy_matches_the_web_page_including_the_support_contact(self):
        response = self.get_document('privacy')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['slug'], 'privacy')
        self.assertEqual(response.data['title'], 'Kebijakan Privasi RePair')
        html = response.data['html']
        self.assertIn('1. Pengelola dan layanan', html)
        self.assertIn('tim@repair.test', html)
        self.assertIn('href="/terms/"', html)
        self.assert_same_as_web_page(html, 'core:privacy')

    def test_unknown_document_is_not_found(self):
        self.assertEqual(self.get_document('cookies').status_code, 404)

    def test_documents_are_public_and_read_only(self):
        self.assertEqual(self.get_document('terms').status_code, 200)
        response = self.client.post(reverse('core_api:legal', args=['terms']), {})
        self.assertEqual(response.status_code, 405)
