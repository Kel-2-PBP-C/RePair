from django.contrib import admin
from django.urls import include, path
from accounts.views import entry

# KUIS: Routing Proyek - Menghubungkan URL admin, akun, modul tim, halaman publik, dan pintu masuk aplikasi.
urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('barter_details.urls')),
    path('add_items/', include('add_items.urls')),
    path('accounts/', include('accounts.urls')),
    path('api/accounts/', include('accounts.api_urls')),
    path('api/legal/', include('core.api_urls')),
    path(
        'api/profile-post/',
        include(('profile_post.api_urls', 'profile_post_api'), namespace='profile_post_api'),
    ),
    path('posts/', include('profile_post.urls')),
    path('keranjang/', include('keranjang.urls')),
    path('landing/', include('main_page.urls')),
    path('', include('core.urls')),
    path('', entry, name='home'),
]
