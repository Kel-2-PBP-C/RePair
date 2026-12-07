// KUIS: API Wilayah - Menyiapkan dropdown lokasi pada halaman tanpa menambah variabel global.
(() => {
    'use strict';

    // KUIS: API Wilayah - Menghubungkan satu komponen lokasi dengan input, kode tersembunyi, popup, dan endpoint JSON.
    document.querySelectorAll('[data-location-picker]').forEach((picker) => {
        const input = picker.querySelector('.brand-location-control input');
        const codeInput = picker.querySelector('input[type="hidden"]');
        const toggle = picker.querySelector('.brand-location-toggle');
        const popup = picker.querySelector('.brand-location-popup');
        const list = picker.querySelector('[role="listbox"]');
        const status = picker.querySelector('[role="status"]');
        const endpoint = picker.dataset.locationUrl;
        if (!input || !codeInput || !toggle || !popup || !list || !status || !endpoint) return;

        let isOpen = false;
        let results = [];
        let activeIndex = -1;
        let revision = 0;
        let timer = null;
        let controller = null;
        let pendingEnter = false;
        const cachedResults = new Map();

        input.setAttribute('role', 'combobox');
        input.setAttribute('aria-autocomplete', 'list');
        input.setAttribute('aria-haspopup', 'listbox');
        input.setAttribute('aria-controls', list.id);
        input.setAttribute('aria-expanded', 'false');
        input.setAttribute('autocomplete', 'off');
        input.setAttribute('spellcheck', 'false');
        toggle.hidden = false;
        picker.classList.add('brand-location-picker--enhanced');

        // KUIS: API Wilayah - Membatalkan timer dan request lama agar hasil pencarian usang tidak dipakai.
        function cancelSearch() {
            revision += 1;
            window.clearTimeout(timer);
            timer = null;
            if (controller) controller.abort();
            controller = null;
        }

        // KUIS: API Wilayah - Mengatur opsi aktif beserta atribut aksesibilitas dan posisi gulirnya.
        function setActive(index, scrollIntoView = true) {
            activeIndex = index;
            // KUIS: API Wilayah - Menandai hanya opsi pada indeks aktif sebagai terpilih untuk pembaca layar.
            Array.from(list.children).forEach((option, optionIndex) => {
                option.setAttribute('aria-selected', String(optionIndex === index));
            });
            const activeOption = list.children[index];
            if (activeOption) {
                input.setAttribute('aria-activedescendant', activeOption.id);
                if (scrollIntoView) activeOption.scrollIntoView({ block: 'nearest' });
            } else {
                input.removeAttribute('aria-activedescendant');
            }
        }

        // KUIS: API Wilayah - Menyesuaikan tinggi popup dengan ruang layar, termasuk ketika keyboard HP terbuka.
        function resizePopup() {
            if (!isOpen) return;
            const viewport = window.visualViewport;
            const viewportHeight = viewport ? viewport.height : window.innerHeight;
            const viewportBottom = viewportHeight + (viewport ? viewport.offsetTop : 0);
            const availableHeight = viewportBottom - input.getBoundingClientRect().bottom - 14;
            popup.style.maxHeight = `${Math.max(80, Math.min(260, viewportHeight * .4, availableHeight))}px`;
        }

        // KUIS: API Wilayah - Membuka atau menutup dropdown dan membersihkan pencarian serta pilihan aktif saat ditutup.
        function setOpen(open) {
            isOpen = open;
            popup.hidden = !open;
            picker.classList.toggle('brand-location-picker--open', open);
            input.setAttribute('aria-expanded', String(open));
            toggle.setAttribute('aria-expanded', String(open));
            toggle.setAttribute('aria-label', open ? 'Tutup pilihan kota' : 'Tampilkan pilihan kota');
            if (open) resizePopup();
            else {
                pendingEnter = false;
                cancelSearch();
                setActive(-1);
                list.removeAttribute('aria-busy');
            }
        }

        // KUIS: API Wilayah - Mengosongkan hasil lama lalu menampilkan status pencarian atau pesan kesalahan.
        function clearOptions(message, busy = false) {
            results = [];
            list.replaceChildren();
            setActive(-1);
            list.setAttribute('aria-busy', String(busy));
            status.textContent = message;
            status.hidden = !message;
        }

        // KUIS: API Wilayah - Mengisi label domisili dan kode wilayah dari opsi yang dipilih lalu menutup dropdown.
        function selectResult(index) {
            const result = results[index];
            if (!result) return;
            pendingEnter = false;
            input.value = result.label;
            codeInput.value = result.code;
            setOpen(false);
            input.focus();
            input.dispatchEvent(new Event('change', { bubbles: true }));
        }

        // KUIS: API Wilayah - Memilih label yang sama persis dengan input atau hasil pertama sebagai pilihan Enter.
        function selectRecommendedResult() {
            const query = input.value.trim().toLowerCase();
            // KUIS: API Wilayah - Mencari indeks label yang cocok dengan teks input tanpa membedakan kapital.
            const exactIndex = results.findIndex((result) => result.label.trim().toLowerCase() === query);
            selectResult(exactIndex >= 0 ? exactIndex : 0);
        }

        // KUIS: API Wilayah - Mengubah hasil JSON menjadi daftar opsi kota yang dapat dipilih.
        function showResults(payload) {
            clearOptions('');
            // KUIS: API Wilayah - Menerima hanya hasil yang memiliki kode dan label berupa string.
            results = payload.results.filter((result) => (
                result && typeof result.code === 'string' && typeof result.label === 'string'
            ));
            if (!results.length) {
                pendingEnter = false;
                status.textContent = 'Kota tidak ditemukan. Kamu tetap bisa mengetik lokasi sendiri.';
                status.hidden = false;
                return;
            }
            const fragment = document.createDocumentFragment();
            // KUIS: API Wilayah - Membuat elemen pilihan wilayah dan memasang interaksi pointer untuk setiap hasil.
            results.forEach((result, index) => {
                const option = document.createElement('li');
                option.id = `${list.id}-${index}`;
                option.className = 'brand-location-option';
                option.setAttribute('role', 'option');
                option.setAttribute('aria-selected', 'false');
                option.textContent = result.label;
                // KUIS: API Wilayah - Menjaga fokus input agar pilihan dropdown tidak hilang sebelum klik diproses.
                option.addEventListener('pointerdown', (event) => event.preventDefault());
                // KUIS: API Wilayah - Menyimpan wilayah ketika pengguna mengeklik salah satu hasil.
                option.addEventListener('click', () => selectResult(index));
                // KUIS: API Wilayah - Menyorot hasil yang sedang ditunjuk pointer tanpa memaksa gulir.
                option.addEventListener('pointermove', () => setActive(index, false));
                fragment.appendChild(option);
            });
            list.appendChild(fragment);
            if (payload.has_more) {
                status.textContent = 'Ketik nama kota untuk mempersempit pilihan.';
                status.hidden = false;
            }
            if (pendingEnter) {
                pendingEnter = false;
                selectRecommendedResult();
            }
        }

        // KUIS: API Wilayah - Mengambil hasil dari cache browser atau endpoint Django dengan pembatalan request dan penanganan error.
        async function search(query) {
            cancelSearch();
            const requestRevision = revision;
            if (cachedResults.has(query)) {
                showResults(cachedResults.get(query));
                return;
            }
            clearOptions('Mencari kota…', true);
            controller = new AbortController();
            try {
                const url = new URL(endpoint, window.location.origin);
                url.searchParams.set('q', query);
                const response = await fetch(url, {
                    credentials: 'same-origin',
                    headers: { Accept: 'application/json' },
                    signal: controller.signal,
                });
                const payload = await response.json();
                if (requestRevision !== revision || !isOpen) return;
                if (!response.ok || !Array.isArray(payload.results)) {
                    const message = typeof payload.error === 'string' ? payload.error : 'Pilihan kota belum tersedia.';
                    throw new Error(message);
                }
                cachedResults.set(query, payload);
                showResults(payload);
            } catch (error) {
                if (requestRevision !== revision || !isOpen || error.name === 'AbortError') return;
                pendingEnter = false;
                const message = error instanceof SyntaxError || error instanceof TypeError
                    ? 'Pilihan kota belum tersedia.' : error.message;
                clearOptions(`${message} Kamu tetap bisa mengetik lokasi sendiri.`);
            } finally {
                if (requestRevision === revision) {
                    list.removeAttribute('aria-busy');
                    controller = null;
                }
            }
        }

        // KUIS: API Wilayah - Membuka daftar dan mencari hasil awal hanya ketika input dapat diedit.
        function openWithResults() {
            if (input.readOnly || input.disabled) return;
            setOpen(true);
            search(codeInput.value ? '' : input.value.trim());
        }

        // KUIS: API Wilayah - Membuka hasil lokasi ketika input memperoleh fokus.
        input.addEventListener('focus', () => {
            if (!isOpen) openWithResults();
        });
        // KUIS: API Wilayah - Mencegah perpindahan fokus bawaan saat tombol dropdown ditekan.
        toggle.addEventListener('pointerdown', (event) => event.preventDefault());
        // KUIS: API Wilayah - Mengganti keadaan buka atau tutup dropdown melalui tombol panah.
        toggle.addEventListener('click', () => {
            if (isOpen) {
                setOpen(false);
                toggle.focus();
            } else {
                openWithResults();
                input.focus();
            }
        });
        // KUIS: API Wilayah - Membuka ulang daftar lokasi saat input yang masih tertutup diklik.
        input.addEventListener('click', () => {
            if (!isOpen) openWithResults();
        });
        // KUIS: API Wilayah - Menghapus kode pilihan lama ketika pengguna mengetik lokasi manual dan menjadwalkan pencarian baru.
        input.addEventListener('input', () => {
            if (input.readOnly || input.disabled) return;
            pendingEnter = false;
            codeInput.value = '';
            cancelSearch();
            setOpen(true);
            clearOptions('Mencari kota…', true);
            const query = input.value.trim();
            // KUIS: API Wilayah - Menunda pencarian 300 milidetik supaya tidak mengirim request pada setiap ketukan tombol.
            timer = window.setTimeout(() => search(query), 300);
        });
        // KUIS: API Wilayah - Menangani Enter, panah, Escape, dan Tab untuk navigasi dropdown dengan keyboard.
        input.addEventListener('keydown', (event) => {
            if ((input.readOnly || input.disabled) && event.key !== 'Escape') return;
            if (event.key === 'Enter') {
                if (!isOpen) {
                    event.preventDefault();
                    pendingEnter = true;
                    openWithResults();
                } else if (results.length) {
                    event.preventDefault();
                    if (activeIndex >= 0) selectResult(activeIndex);
                    else selectRecommendedResult();
                } else if (list.getAttribute('aria-busy') === 'true') {
                    event.preventDefault();
                    pendingEnter = true;
                }
            } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault();
                if (!isOpen) {
                    openWithResults();
                    return;
                }
                if (results.length) {
                    const direction = event.key === 'ArrowDown' ? 1 : -1;
                    const nextIndex = activeIndex < 0
                        ? (direction > 0 ? 0 : results.length - 1)
                        : (activeIndex + direction + results.length) % results.length;
                    setActive(nextIndex);
                }
            } else if (event.key === 'Escape' && isOpen) {
                event.preventDefault();
                setOpen(false);
            } else if (event.key === 'Tab') {
                setOpen(false);
            }
        });
        // KUIS: API Wilayah - Menutup dropdown ketika pengguna menekan area di luar komponen lokasi.
        document.addEventListener('pointerdown', (event) => {
            if (!picker.contains(event.target)) setOpen(false);
        });
        // KUIS: API Wilayah - Menutup dropdown ketika fokus berpindah ke luar komponen lokasi.
        picker.addEventListener('focusout', (event) => {
            if (!picker.contains(event.relatedTarget)) setOpen(false);
        });
        // KUIS: API Wilayah - Menutup dropdown ketika form profil dikirim.
        input.form?.addEventListener('submit', () => setOpen(false));
        window.addEventListener('resize', resizePopup, { passive: true });
        window.addEventListener('scroll', resizePopup, { passive: true });
        window.visualViewport?.addEventListener('resize', resizePopup, { passive: true });
        window.visualViewport?.addEventListener('scroll', resizePopup, { passive: true });
    });
})();
