// KUIS: Profil - Menyiapkan interaksi Edit Profil, Simpan Profil, dan Batal pada halaman Settings.
(() => {
    'use strict';
    const editor = document.querySelector('[data-profile-editor]');
    if (!editor) return;
    const editButton = editor.querySelector('[data-profile-edit]');
    const saveActions = editor.querySelector('[data-profile-save]');
    const extraFields = editor.querySelector('[data-profile-extra]');
    const cancelLink = editor.querySelector('[data-profile-cancel]');
    const summaryInputs = [...editor.querySelectorAll('.settings-profile-fields > .settings-field input:not([type="hidden"])')];
    const categories = [...editor.querySelectorAll('.settings-category input')];
    const locationToggle = editor.querySelector('.brand-location-toggle');
    const locationInput = editor.querySelector('.brand-location-control input');
    // KUIS: Profil - Menyimpan nilai awal setiap input dan checkbox agar tombol Batal dapat memulihkannya.
    const initialValues = [...editor.elements].map((field) => ({ field, value: field.value, checked: field.checked }));
    const hasErrors = editor.dataset.profileInvalid === 'true';
    let editing = hasErrors;
    // KUIS: Profil - Mengganti mode baca atau edit, status tombol, field tambahan, dan fokus keyboard.
    function setEditing(nextEditing, focus = false) {
        editing = nextEditing;
        editor.classList.toggle('settings-summary--editing', editing);
        editButton.hidden = editing;
        editButton.setAttribute('aria-expanded', String(editing));
        saveActions.hidden = !editing;
        extraFields.hidden = !editing;
        // KUIS: Profil - Mengatur readonly input ringkasan sesuai mode edit dan memperbarui atribut aksesibilitas.
        summaryInputs.forEach((input) => {
            input.readOnly = !editing;
            input.setAttribute('aria-readonly', String(!editing));
        });
        // KUIS: Profil - Mengaktifkan pilihan kategori hanya ketika pengguna mengedit profil.
        categories.forEach((input) => { input.disabled = !editing; });
        if (locationToggle) locationToggle.disabled = !editing;
        if (!editing) locationInput?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        if (focus) (editing ? summaryInputs[0] : editButton)?.focus();
    }
    editor.classList.add('settings-summary--enhanced');
    // KUIS: Profil - Membuka mode edit dan memindahkan fokus ke input profil pertama.
    editButton.addEventListener('click', () => setEditing(true, true));
    // KUIS: Profil - Membuka mode edit ketika input lokasi memperoleh fokus.
    locationInput?.addEventListener('focus', () => {
        if (!editing) setEditing(true);
    });
    // KUIS: Profil - Membatalkan edit lokal dan memulihkan nilai awal, atau mengikuti tautan muat ulang jika ada error server.
    cancelLink.addEventListener('click', (event) => {
        if (hasErrors) return;
        event.preventDefault();
        // KUIS: Profil - Mengembalikan nilai input dan keadaan checkbox ke snapshot sebelum pengeditan.
        initialValues.forEach(({ field, value, checked }) => {
            field.value = value;
            if ('checked' in field) field.checked = checked;
        });
        setEditing(false, true);
    });
    // KUIS: Profil - Mencegah form terkirim ketika halaman masih dalam mode baca.
    editor.addEventListener('submit', (event) => {
        if (!editing) event.preventDefault();
    });
    setEditing(hasErrors);
    // KUIS: Settings - Membuka bagian detail yang ID-nya sesuai fragmen hash pada alamat halaman.
    function openHashSection() {
        const section = document.getElementById(window.location.hash.slice(1));
        if (section?.matches('.settings-detail')) section.open = true;
    }
    openHashSection();
    window.addEventListener('hashchange', openHashSection);
})();
