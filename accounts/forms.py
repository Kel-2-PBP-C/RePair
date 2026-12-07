from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm, UsernameField
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.utils import timezone

from .models import Profile
from . import regions

User = get_user_model()
username_model_field = User._meta.get_field(User.USERNAME_FIELD)


class ProfileFieldsMixin:
    # KUIS: Profil - Verifikasi tanggal lahir: menolak tanggal di masa depan; tidak menetapkan batas umur minimum.
    def clean_birth_date(self):
        birth_date = self.cleaned_data.get("birth_date")
        if birth_date and birth_date > timezone.localdate():
            raise forms.ValidationError("Tanggal lahir tidak boleh di masa depan.")
        return birth_date

    # KUIS: Profil - Menormalkan email dan menolak email yang sudah dipakai akun lain.
    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        users = User.objects.filter(email__iexact=email)
        current_user = getattr(self, "current_user", None)
        if current_user is not None:
            users = users.exclude(pk=current_user.pk)
        if users.exists():
            raise forms.ValidationError("Email ini sudah digunakan oleh akun lain.")
        return email


class RegistrationForm(ProfileFieldsMixin, UserCreationForm):
    full_name = forms.CharField(label="Nama lengkap", max_length=150)
    email = forms.EmailField(label="Email", max_length=254)
    domicile = forms.CharField(label="Domisili", max_length=150)
    birth_date = forms.DateField(
        label="Tanggal lahir", widget=forms.DateInput(attrs={"type": "date"})
    )
    social_contact = forms.CharField(
        label="Kontak pilihan", max_length=200, required=False,
        help_text="Opsional. Isi kontak yang Anda pilih, misalnya WhatsApp, LINE, atau username media sosial.",
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            "username", "full_name", "email", "domicile", "birth_date",
            "social_contact", "password1", "password2",
        )

    # KUIS: Register Lama - Menyiapkan label dan autocomplete input pendaftaran username, nama, email, dan password.
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Username"
        self.fields["password1"].label = "Password"
        self.fields["password2"].label = "Konfirmasi password"
        self.fields["username"].widget.attrs["autocomplete"] = "username"
        self.fields["full_name"].widget.attrs["autocomplete"] = "name"
        self.fields["email"].widget.attrs["autocomplete"] = "email"
        self.fields["password1"].widget.attrs["autocomplete"] = "new-password"
        self.fields["password2"].widget.attrs["autocomplete"] = "new-password"

    # KUIS: Register Lama - Menyertakan nama lengkap saat Django memvalidasi kemiripan password dengan data pengguna.
    def _post_clean(self):
        # Validasi kemiripan password juga memakai nama profil.
        self.instance.first_name = self.cleaned_data.get("full_name", "")
        super()._post_clean()

    # KUIS: Register Lama - Menyimpan user dan profil dalam satu transaksi ketika commit diaktifkan.
    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.first_name = self.cleaned_data["full_name"]
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            Profile.objects.update_or_create(
                user=user,
                defaults={
                    field: self.cleaned_data[field]
                    for field in ("domicile", "birth_date", "social_contact")
                },
            )
        return user


class LoginForm(AuthenticationForm):
    username = UsernameField(
        label="Username atau email",
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )
    password = forms.CharField(
        label="Password", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    # KUIS: Login Lama - Menyiapkan panjang input agar kolom login dapat menerima username atau email.
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].max_length = 254
        self.fields["username"].widget.attrs["maxlength"] = 254

    # KUIS: Login Lama - Memeriksa username dan password, lalu mencoba email yang cocok dengan tepat satu akun.
    def clean(self):
        identifier = self.cleaned_data.get("username")
        password = self.cleaned_data.get("password")
        if not identifier or not password:
            return super().clean()
        try:
            # Username yang berisi @ diperiksa sebelum pencarian email.
            return super().clean()
        except forms.ValidationError:
            matches = list(User.objects.filter(email__iexact=identifier)[:2])
            if len(matches) != 1:
                raise self.get_invalid_login_error() from None
            self.cleaned_data["username"] = matches[0].get_username()


            return super().clean()


class RegionSelectionMixin:
    # KUIS: API Wilayah - Memverifikasi kode pilihan BogorTech dan memakai label wilayah resmi sebelum form disimpan.
    def clean(self):
        cleaned_data = super().clean()
        code = cleaned_data.get("domicile_code", "")
        if "domicile_code" in self.errors:
            self.add_error("domicile", "Pilihan lokasi tidak valid. Cari dan pilih daerah lagi.")
        elif code and not (
            code == self.instance.domicile_code
            and cleaned_data.get("domicile") == self.instance.domicile
        ):
            try:
                region = regions.lookup_region(code)
            except regions.RegionServiceError:
                self.add_error(
                    "domicile",
                    "Pilihan lokasi belum dapat diverifikasi. Coba lagi atau ketik lokasi secara manual.",
                )
            else:
                if region is None:
                    self.add_error("domicile", "Pilihan lokasi tidak valid. Cari dan pilih daerah lagi.")
                elif "domicile" in cleaned_data:
                    cleaned_data["domicile"] = region["label"]
                    cleaned_data["domicile_code"] = region["code"]
        return cleaned_data


class ProfileForm(ProfileFieldsMixin, RegionSelectionMixin, forms.ModelForm):
    username = UsernameField(
        label="Username", max_length=username_model_field.max_length,
        validators=username_model_field.validators,
        widget=forms.TextInput(attrs={"autocomplete": "username"}),
    )
    full_name = forms.CharField(label="Nama lengkap", max_length=150)
    email = forms.EmailField(label="Email", max_length=254)
    domicile_code = forms.CharField(required=False, max_length=20, widget=forms.HiddenInput)
    preferred_categories = forms.MultipleChoiceField(
        label="Kategori barang pilihan", choices=Profile.CATEGORY_CHOICES,
        required=False, widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Profile
        fields = (
            "username", "full_name", "email", "domicile", "domicile_code",
            "preferred_categories", "birth_date", "social_contact",
        )
        labels = {"social_contact": "Kontak pilihan"}
        help_texts = {
            "social_contact": (
                "Opsional. Isi kontak yang Anda pilih, misalnya WhatsApp, LINE, "
                "atau username media sosial."
            )
        }
        widgets = {"birth_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}

    # KUIS: Profil - Mengisi nilai awal form, mengunci email Google, dan mewajibkan domisili serta tanggal lahir.
    def __init__(self, *args, user, **kwargs):
        self.current_user = user
        self.is_google_account = hasattr(user, "google_identity")
        super().__init__(*args, **kwargs)
        self._original_domicile = self.instance.domicile
        self.fields["username"].initial = user.get_username()
        self.fields["username"].required = not self.is_bound or "username" in self.data
        self.fields["full_name"].initial = user.get_full_name()
        self.fields["email"].initial = user.email
        self.fields["full_name"].widget.attrs["autocomplete"] = "name"
        self.fields["email"].widget.attrs["autocomplete"] = "email"
        if self.is_google_account:
            self.fields["email"].disabled = True
            self.fields["email"].help_text = (
                "Email terverifikasi dari akun Google dan tidak dapat diubah di sini."
            )
        for field in ("domicile", "birth_date"):
            self.fields[field].required = True

    # KUIS: Profil - Mempertahankan email Google meskipun request mencoba mengubahnya; email akun lama tetap divalidasi.
    def clean_email(self):
        if self.is_google_account:
            # Email Google tidak boleh diganti lewat POST.
            return self.current_user.email
        return super().clean_email()

    # KUIS: Profil - Menormalkan username, mempertahankan nilai yang tidak dikirim, dan menolak duplikasi akun lain.
    def clean_username(self):
        if self.is_bound and "username" not in self.data:
            return self.current_user.get_username()
        username = User.normalize_username(self.cleaned_data["username"])
        if User.objects.filter(**{User.USERNAME_FIELD: username}).exclude(pk=self.current_user.pk).exists():
            raise forms.ValidationError("Username ini sudah digunakan oleh akun lain.")
        return username

    # KUIS: Profil - Mempertahankan kategori lama jika field tidak dikirim, atau menerima pilihan kategori yang telah divalidasi.
    def clean_preferred_categories(self):
        if self.is_bound and not self.data.get("preferred_categories_present") and "preferred_categories" not in self.data:
            return self.instance.preferred_categories
        return self.cleaned_data["preferred_categories"]

    # KUIS: API Wilayah - Mempertahankan kode wilayah lama ketika teks domisili tidak berubah dan field kode tidak dikirim.
    def clean_domicile_code(self):
        if self.is_bound and "domicile_code" not in self.data and self.cleaned_data.get("domicile") == self._original_domicile:
            return self.instance.domicile_code
        return self.cleaned_data.get("domicile_code", "")

    # KUIS: Profil - Menyimpan User dan Profile secara atomik serta menghapus kode wilayah lama untuk lokasi manual yang berubah.
    @transaction.atomic
    def save(self, commit=True):
        profile = super().save(commit=False)
        if profile.domicile != self._original_domicile and not self.cleaned_data.get("domicile_code"):
            # Lokasi manual tidak boleh menyimpan kode wilayah dari pilihan sebelumnya.
            profile.domicile_code = ""
        self.current_user.first_name = self.cleaned_data["full_name"]
        self.current_user.last_name = ""
        self.current_user.email = self.cleaned_data["email"]
        self.current_user.username = self.cleaned_data["username"]
        if commit:
            self.current_user.save(update_fields=["first_name", "last_name", "email", "username"])
            profile.save()
        return profile


#         cleaned_data = super().clean()
#         # " ".join(teks.split()) = buang spasi di pinggir sekaligus spasi ganda di tengah
#         nama = " ".join(cleaned_data.get("full_name", "").split())
#         if nama:
#             if any(ch.isalpha() for ch in nama):
#                 cleaned_data["full_name"] = nama.title()
#             else:
#                 self.add_error("full_name", "Nama lengkap harus mengandung huruf.")
#         for field in ("domicile", "social_contact"):
#             if cleaned_data.get(field):
#                 cleaned_data[field] = " ".join(cleaned_data[field].split())
#         return cleaned_data
class GoogleProfileCompletionForm(RegionSelectionMixin, forms.ModelForm):
    username = UsernameField(
        label="Username", max_length=username_model_field.max_length,
        validators=username_model_field.validators,
        widget=forms.TextInput(attrs={"autocomplete": "username"}),
    )
    domicile_code = forms.CharField(
        required=False, max_length=20, widget=forms.HiddenInput,
    )
    preferred_categories = forms.MultipleChoiceField(
        label="Kategori barang preferred", choices=Profile.CATEGORY_CHOICES,
        required=False, widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Profile
        fields = ("username", "domicile", "domicile_code", "preferred_categories")
        labels = {"domicile": "Location"}
        widgets = {"domicile": forms.TextInput(attrs={"autocomplete": "address-level2"})}

    # KUIS: Lengkapi Profil - Mengisi username awal pengguna dan mewajibkan domisili pada form onboarding.
    def __init__(self, *args, user, **kwargs):
        self.current_user = user
        super().__init__(*args, **kwargs)
        self.fields["username"].initial = user.get_username()
        self.fields["domicile"].required = True

    # KUIS: Lengkapi Profil - Menormalkan username dan memastikan username tidak dimiliki pengguna lain.
    def clean_username(self):
        username = User.normalize_username(self.cleaned_data["username"])
        if User.objects.filter(**{User.USERNAME_FIELD: username}).exclude(pk=self.current_user.pk).exists():
            raise forms.ValidationError("Username ini sudah digunakan oleh akun lain.")
        return username

    # KUIS: Lengkapi Profil - Menyimpan username dan profil serta menandai onboarding selesai dalam satu transaksi.
    @transaction.atomic
    def save(self, commit=True):
        profile = super().save(commit=False)
        self.current_user.username = self.cleaned_data["username"]
        profile.onboarding_completed = True
        if commit:
            self.current_user.save(update_fields=["username"])
            profile.save()
        return profile

    


class GoogleCredentialsForm(forms.Form):
    username = UsernameField(
        label="Username",
        max_length=username_model_field.max_length,
        validators=username_model_field.validators,
        widget=forms.TextInput(attrs={"autocomplete": "username"}),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"placeholder": "Type Your Password Here"}),
    )

    # KUIS: Kredensial RePair - Menentukan mode pembuatan atau verifikasi password setelah identitas Google diperiksa.
    def __init__(self, *args, user, setup, **kwargs):
        self.user = user
        self.setup = setup
        super().__init__(*args, **kwargs)
        self.fields["password"].widget.attrs["autocomplete"] = (
            "new-password" if setup else "current-password"
        )

    # KUIS: Kredensial RePair - Menormalkan username dan memeriksa keunikannya pada pembuatan kredensial baru.
    def clean_username(self):
        username = User.normalize_username(self.cleaned_data["username"])
        if self.setup:
            users = User.objects.filter(
                **{User.USERNAME_FIELD: username}
            ).exclude(pk=self.user.pk)
            if users.exists():
                raise forms.ValidationError("Username ini sudah digunakan oleh akun lain.")
        return username

    # KUIS: Kredensial RePair - Memvalidasi kekuatan password baru terhadap username dan data pengguna pada mode setup.
    def clean(self):
        cleaned_data = super().clean()
        if self.setup and "username" in cleaned_data and "password" in cleaned_data:
            password_user = User(
                **{
                    User.USERNAME_FIELD: cleaned_data["username"],
                    "email": self.user.email,
                    "first_name": self.user.first_name,
                    "last_name": self.user.last_name,
                }
            )
            try:
                validate_password(cleaned_data["password"], user=password_user)
            except forms.ValidationError as error:
                self.add_error("password", error)
        return cleaned_data


class PreferencesForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("email_notifications", "profile_visibility", "language")


class DeactivateAccountForm(forms.Form):
    password = forms.CharField(
        label="Password saat ini", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "id": "id_deactivate_password"}),
    )
    confirm = forms.BooleanField(
        label=(
            "Saya memahami bahwa akun, profil, dan semua data milik saya akan dihapus "
            "permanen dan tidak dapat dipulihkan."
        ),
        required=True,
    )

    # KUIS: Hapus Akun - Menentukan apakah form meminta password RePair atau bukti verifikasi ulang Google.
    def __init__(self, *args, user, google_authenticated=False, **kwargs):
        self.user = user
        self.is_google_account = hasattr(user, "google_identity")
        self.google_authenticated = google_authenticated
        super().__init__(*args, **kwargs)
        self.requires_google_reauth = self.is_google_account and not user.has_usable_password()
        if self.requires_google_reauth:
            self.fields.pop("password")

    # KUIS: Hapus Akun - Memeriksa kecocokan password yang dimasukkan dengan password pengguna saat ini.
    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("Password tidak benar.")
        return password

    # KUIS: Hapus Akun - Menolak akun Google tanpa password apabila verifikasi ulang Google belum tersedia.
    def clean(self):
        cleaned_data = super().clean()
        if self.requires_google_reauth and not self.google_authenticated:
            raise forms.ValidationError(
                "Verifikasi ulang akun Google terlebih dahulu sebelum menghapus akun."
            )
        return cleaned_data


class GoogleAccountLinkForm(forms.Form):
    username = UsernameField(
        label="Username",
        max_length=username_model_field.max_length,
        validators=username_model_field.validators,
        widget=forms.TextInput(attrs={"autocomplete": "username"}),
    )

    password = forms.CharField(
        label="Kata sandi RePair lama",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    confirm = forms.BooleanField(
        label="Saya ingin menautkan akun RePair ini dengan akun Google yang dipilih.",
        required=True,
    )

    # KUIS: Tautkan Google - Menormalkan username akun RePair lama sebelum proses penautan.
    def clean_username(self):
        return User.normalize_username(self.cleaned_data["username"])





































# def validasi_username_maks_30(username):
#     if len(username) > 30:
#         raise forms.ValidationError("Username maksimal 30 karakter.")
#

# def validasi_username_uppercase(username):
#     # "BUDI_01" sama dengan versi upper()-nya -> lolos; "Budi" beda -> ditolak.
#     if username != username.upper():
#         raise forms.ValidationError("Username hanya boleh huruf kapital (tanpa huruf kecil).")

#     def clean_username(self):
#         username = self.cleaned_data["username"]
#         validasi_username_maks_30(username)
#         validasi_username_uppercase(username)
#         # Bawaan UserCreationForm (Django 4.2+): tolak username kembar, besar-kecil dianggap sama.
#         return super().clean_username()

# KUIS: Register Lama - Merapikan isian sebelum save(): nama lengkap (tanpa spasi ganda, awal kata kapital), domisili, dan kontak.
#     def clean(self):
#         cleaned_data = super().clean()
#         # " ".join(teks.split()) = buang spasi di pinggir sekaligus spasi ganda di tengah
#         nama = " ".join(cleaned_data.get("full_name", "").split())
#         if nama:
#             if any(ch.isalpha() for ch in nama):
#                 cleaned_data["full_name"] = nama.title()
#             else:
#                 self.add_error("full_name", "Nama lengkap harus mengandung huruf.")
#         for field in ("domicile", "social_contact"):
#             if cleaned_data.get(field):
#                 cleaned_data[field] = " ".join(cleaned_data[field].split())
#         return cleaned_data


# def buat_username_unik(nama_lengkap, maks=30):
#     # "Budi   Santoso!" -> ["Budi", "Santoso"] -> "BUDI_SANTOSO"
#     kata = ["".join(ch for ch in k if ch.isalnum()) for k in nama_lengkap.split()]
#     dasar = "_".join(k for k in kata if k).upper()[:maks].rstrip("_") or "USER"
#     kandidat, nomor = dasar, 1
#     # cek ke database; selama masih ada yang pakai, coba nomor berikutnya
#     while User.objects.filter(**{f"{User.USERNAME_FIELD}__iexact": kandidat}).exists():
#         nomor += 1
#         suffix = f"_{nomor}"
#         # potong dasar supaya panjang total (dasar + suffix) tetap <= maks
#         kandidat = dasar[: maks - len(suffix)].rstrip("_") + suffix
#     return kandidat














        
        

