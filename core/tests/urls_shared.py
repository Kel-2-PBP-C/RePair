from django.urls import include, path

# KUIS: Test Navbar Mandiri - Menyediakan hanya route core untuk menguji menu saat modul lain belum terpasang.
urlpatterns = [path("", include("core.urls"))]
