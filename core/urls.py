from django.urls import path

from . import views

app_name = "core"

# KUIS: Routing Halaman Publik - Menghubungkan beranda, Syarat dan Ketentuan, serta Kebijakan Privasi.
urlpatterns = [
    path("landing/", views.landing, name="landing"),
    path("terms/", views.policies, name="terms"),
    path("privacy/", views.policies, name="privacy"),
]
