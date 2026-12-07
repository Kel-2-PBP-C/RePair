from django.apps import AppConfig


# KUIS: Aplikasi Core - Mendaftarkan nama aplikasi navigasi bersama dan jenis primary key default.
class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "Navigasi bersama RePair"
