from django.urls import path

from . import api_views

app_name = "accounts_api"

urlpatterns = [
    path("csrf/", api_views.CsrfTokenView.as_view(), name="csrf"),
    path("register/", api_views.RegisterView.as_view(), name="register"),
    path("login/", api_views.LoginView.as_view(), name="login"),
    path("google/", api_views.GoogleLoginView.as_view(), name="google"),
    path("logout/", api_views.LogoutView.as_view(), name="logout"),
    path("profile/", api_views.ProfileView.as_view(), name="profile"),
    path("profile/complete/", api_views.ProfileCompleteView.as_view(), name="profile_complete"),
    path("profile/skip/", api_views.ProfileSkipView.as_view(), name="profile_skip"),
    path("regions/", api_views.RegionSearchView.as_view(), name="regions"),
    path("settings/", api_views.SettingsView.as_view(), name="settings"),
    path("settings/profile/", api_views.SettingsProfileView.as_view(), name="settings_profile"),
    path("settings/preferences/", api_views.SettingsPreferencesView.as_view(), name="settings_preferences"),
    path("settings/password/", api_views.SettingsPasswordView.as_view(), name="settings_password"),
    path("settings/delete/", api_views.SettingsDeleteView.as_view(), name="settings_delete"),
]
