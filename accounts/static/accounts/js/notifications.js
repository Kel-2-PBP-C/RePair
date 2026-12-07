// KUIS: Notifikasi Akun Lama - Menyiapkan komponen notifikasi penghapusan jika markup lama tersedia di halaman.
(() => {
    'use strict';

    const containers = document.querySelectorAll('[data-account-deleted-notifications]');
    if (!containers.length) return;

    if (window.location.hash === '#account-status') {
        window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
    }

    // KUIS: Notifikasi Akun Lama - Menghubungkan pesan dan tombol tutup pada setiap wadah notifikasi.
    containers.forEach((container) => {
        const notification = container.querySelector('[data-notification]');
        const close = container.querySelector('[data-notification-close]');
        if (!notification || !close) return;

        let timer;
        let dismissed = false;
        // KUIS: Notifikasi Akun Lama - Menghentikan timer penutupan otomatis selama pesan sedang diperhatikan.
        const pause = () => window.clearTimeout(timer);
        // KUIS: Notifikasi Akun Lama - Menghapus notifikasi beserta timer dan listener perubahan visibilitasnya.
        const dismiss = () => {
            dismissed = true;
            pause();
            document.removeEventListener('visibilitychange', schedule);
            container.remove();
        };
        // KUIS: Notifikasi Akun Lama - Menjadwalkan penutupan delapan detik ketika halaman terlihat dan pesan tidak difokuskan atau ditunjuk.
        function schedule() {
            pause();
            if (!dismissed && !document.hidden && !notification.matches(':hover') && !notification.contains(document.activeElement)) {
                timer = window.setTimeout(dismiss, 8000);
            }
        }

        close.hidden = false;
        close.addEventListener('click', dismiss);
        notification.addEventListener('mouseenter', pause);
        notification.addEventListener('mouseleave', schedule);
        notification.addEventListener('focusin', pause);
        // KUIS: Notifikasi Akun Lama - Memeriksa ulang timer setelah perpindahan fokus selesai diproses browser.
        notification.addEventListener('focusout', () => window.queueMicrotask(schedule));
        document.addEventListener('visibilitychange', schedule);
        schedule();
    });
})();
