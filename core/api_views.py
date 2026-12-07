from django.conf import settings
from django.http import Http404
from django.template.loader import render_to_string
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

# Judul dan isi sama dengan halaman /terms/ dan /privacy/ di web.
LEGAL_DOCUMENTS = {
    'terms': ('Syarat & Ketentuan dan Kebijakan Privasi.', 'core/partials/terms_body.html'),
    'privacy': ('Kebijakan Privasi RePair', 'core/partials/privacy_body.html'),
}


class LegalDocumentView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)

    def get(self, request, slug):
        if slug not in LEGAL_DOCUMENTS:
            raise Http404
        title, template = LEGAL_DOCUMENTS[slug]
        html = render_to_string(template, {'support_email': getattr(settings, 'PUBLIC_SUPPORT_EMAIL', '')})
        return Response({'slug': slug, 'title': title, 'html': html})
