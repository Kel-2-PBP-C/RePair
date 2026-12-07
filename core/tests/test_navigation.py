from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import resolve

from core.context_processors import navigation
from core.views import landing


@override_settings(ROOT_URLCONF="core.tests.urls_shared", REQUIRE_LOGIN_FOR_LANDING=False)
class SharedNavigationTests(SimpleTestCase):
    # KUIS: Test Navbar - Menyiapkan RequestFactory untuk membuat request tanpa server.
    def setUp(self):
        self.factory = RequestFactory()

    # KUIS: Test Navbar - Membuat request tamu atau pengguna login beserta hasil pencocokan route.
    def request(self, path="/landing/", authenticated=False):
        request = self.factory.get(path)
        request.user = (
            # KUIS: Test Navbar - Mengembalikan nama pendek Noe pada objek pengguna tiruan.
            SimpleNamespace(is_authenticated=True, username="noe", get_short_name=lambda: "Noe")
            if authenticated
            else AnonymousUser()
        )
        request.resolver_match = resolve(path)
        return request

    # KUIS: Test Navbar - Memastikan route opsional yang belum terpasang menghasilkan URL kosong tanpa error.
    def test_missing_optional_apps_do_not_break_navigation(self):
        nav = navigation(self.request())["navigation"]
        self.assertEqual(nav["home_url"], "/landing/")
        self.assertTrue(nav["items"][0]["active"])
        self.assertIsNone(nav["items"][1]["url"])
        self.assertIsNone(nav["items"][2]["url"])
        self.assertIsNone(nav["items"][3]["url"])
        self.assertIsNone(nav["profile_url"])
        self.assertIsNone(nav["login_url"])
        self.assertIsNone(nav["logout_url"])

    # KUIS: Test Navbar - Memastikan beranda tamu tetap tampil dengan tiga menu nonaktif tanpa app akun.
    def test_shared_branch_renders_for_guests_without_accounts(self):
        response = landing(self.request())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "semangat ngerjainnya guys-noe")
        self.assertContains(response, 'aria-disabled="true"', count=3)
        self.assertNotContains(response, "/accounts/")

    # KUIS: Test Navbar - Memastikan urutan empat nama menu, kunci, dan ikon konsisten.
    def test_navigation_keeps_four_menus_and_icons_in_order(self):
        request = self.request()
        nav = navigation(request)["navigation"]
        self.assertEqual([item["label"] for item in nav["items"]], ["Home", "Cart", "Posts", "Settings"])
        self.assertEqual([item["key"] for item in nav["items"]], ["home", "cart", "posts", "settings"])
        response = landing(request)
        html = response.content.decode()
        nav_html = html[html.index("<nav "):html.index("</nav>")]
        icon_positions = [nav_html.index(item["icon"]) for item in nav["items"]]
        self.assertEqual(icon_positions, sorted(icon_positions))

    # KUIS: Test Navbar - Memastikan route modul terpasang mengaktifkan tautan dan penanda halaman Cart.
    @override_settings(ROOT_URLCONF="core.tests.urls_integrated")
    def test_registered_routes_replace_disabled_links(self):
        request = self.request("/keranjang/")
        nav = navigation(request)["navigation"]
        self.assertEqual(nav["items"][1]["url"], "/keranjang/")
        self.assertTrue(nav["items"][1]["active"])
        self.assertFalse(nav["items"][0]["active"])
        self.assertEqual(nav["items"][2]["url"], "/posts/")
        self.assertEqual(nav["login_url"], "/accounts/auth/")

    # KUIS: Test Navbar - Memastikan Settings mengarah ke login untuk tamu tanpa tombol logout.
    @override_settings(ROOT_URLCONF="core.tests.urls_integrated")
    def test_guest_is_offered_authentication(self):
        request = self.request()
        nav = navigation(request)["navigation"]
        self.assertEqual(nav["items"][3]["url"], "/accounts/auth/")
        response = landing(request)
        self.assertContains(response, 'href="/accounts/auth/"')
        self.assertNotContains(response, 'action="/accounts/logout/"')

    # KUIS: Test Navbar - Memastikan Settings membuka profil pengguna login dan logout tidak tampil di navbar.
    @override_settings(ROOT_URLCONF="core.tests.urls_integrated")
    def test_signed_in_settings_opens_profile_without_logout_in_navigation(self):
        request = self.request(authenticated=True)
        nav = navigation(request)["navigation"]
        self.assertEqual(nav["items"][3]["url"], "/accounts/profile/")
        response = landing(request)
        self.assertContains(response, "semangat ngerjainnya guys-noe")
        self.assertContains(response, 'href="/accounts/profile/"')
        self.assertNotContains(response, 'action="/accounts/logout/"')
        self.assertEqual(nav["logout_url"], "/accounts/logout/")

    # KUIS: Test Navbar - Memastikan route Settings menandai hanya kelompok menu profil sebagai aktif.
    @override_settings(ROOT_URLCONF="core.tests.urls_integrated")
    def test_settings_uses_same_active_profile_group(self):
        request = self.request("/accounts/settings/", authenticated=True)
        nav = navigation(request)["navigation"]
        self.assertTrue(nav["account_active"])
        self.assertEqual(nav["profile_url"], "/accounts/profile/")
        self.assertTrue(nav["items"][3]["active"])
        self.assertEqual(nav["items"][3]["url"], "/accounts/profile/")
        self.assertEqual(sum(item["active"] for item in nav["items"]), 1)

    # KUIS: Test Navbar - Memastikan halaman forum tidak mengaktifkan salah satu dari empat menu.
    @override_settings(ROOT_URLCONF="core.tests.urls_integrated")
    def test_removed_forum_route_does_not_activate_any_menu(self):
        nav = navigation(self.request("/forum/topics/12/"))["navigation"]
        self.assertEqual(sum(item["active"] for item in nav["items"]), 0)

    # KUIS: Test Landing - Memastikan kewajiban login mengalihkan tamu dan tetap menerima pengguna terautentikasi.
    @override_settings(
        ROOT_URLCONF="core.tests.urls_integrated",
        REQUIRE_LOGIN_FOR_LANDING=True,
        LOGIN_URL="accounts:auth",
    )
    def test_landing_requires_auth_only_when_integration_enables_it(self):
        response = landing(self.request())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/accounts/auth/?next=/landing/")
        self.assertEqual(landing(self.request(authenticated=True)).status_code, 200)

    # KUIS: Test Navbar - Memastikan konfigurasi nama route Posts mengganti tujuan menu.
    @override_settings(ROOT_URLCONF="core.tests.urls_integrated", NAVBAR_POSTS_URL_NAME="custom_post_list")
    def test_post_module_can_supply_its_actual_route_name(self):
        nav = navigation(self.request())["navigation"]
        self.assertEqual(nav["items"][2]["url"], "/my-posts/")

    # KUIS: Test Navbar - Memastikan route Posts yang tidak ditemukan memakai route cadangan yang tersedia.
    @override_settings(ROOT_URLCONF="core.tests.urls_integrated", NAVBAR_POSTS_URL_NAME="posts:missing")
    def test_unknown_configured_posts_route_uses_available_default(self):
        nav = navigation(self.request())["navigation"]
        self.assertEqual(nav["items"][2]["url"], "/posts/")
