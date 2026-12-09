import os

from django.core.wsgi import get_wsgi_application

# KUIS: Deployment WSGI - Memilih settings Django dan membuat aplikasi untuk server WSGI seperti Gunicorn.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'RePair.settings')

application = get_wsgi_application()
