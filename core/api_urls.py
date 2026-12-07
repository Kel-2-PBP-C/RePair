from django.urls import path

from . import api_views

app_name = 'core_api'

urlpatterns = [
    path('<slug:slug>/', api_views.LegalDocumentView.as_view(), name='legal'),
]
