// KUIS: Build Aset Posts - Menyiapkan akses berkas untuk menyalin DOMPurify dari dependency npm.
const fs = require('node:fs');
const path = require('node:path');

const source = path.join(__dirname, '..', 'node_modules', 'dompurify', 'dist', 'purify.min.js');
const destination = path.join(__dirname, '..', 'static', 'js', 'vendor', 'purify.min.js');

// KUIS: Build DOMPurify - Membuat direktori vendor dan menyalin JavaScript sanitizer ke static aplikasi.
fs.mkdirSync(path.dirname(destination), { recursive: true });
fs.copyFileSync(source, destination);
