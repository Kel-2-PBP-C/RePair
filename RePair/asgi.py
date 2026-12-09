import os

from django.core.asgi import get_asgi_application

# KUIS: Deployment ASGI - Memilih settings Django dan membuat aplikasi untuk server ASGI.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'RePair.settings')

application = get_asgi_application()
