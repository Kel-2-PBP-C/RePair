# KUIS: Staging Fitur - Memilih berkas Navbar atau Accounts untuk staging tanpa melakukan commit dan push.
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Navbar', 'Accounts')]
    [string]$Feature
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot

# KUIS: Pengaman Staging - Menjalankan Git pada akar repository dan menghentikan script jika perintah gagal.
function Invoke-ProjectGit {
    param([string[]]$GitArguments)
    & git --no-pager -C $repoRoot @GitArguments
    if ($LASTEXITCODE -ne 0) {
        throw 'Git gagal. Staging dihentikan; belum ada commit atau push.'
    }
}

# KUIS: Staging Fitur - Memastikan branch aktif sesuai fitur Navbar atau Accounts yang dipilih.
$expectedBranch = if ($Feature -eq 'Navbar') {
    'feat/shared-navbar'
} else {
    'Halaman-Login/Register-dan-Profil-dan-Setting'
}
$actualBranch = (Invoke-ProjectGit -GitArguments @('branch', '--show-current')).Trim()
if ($actualBranch -ne $expectedBranch) {
    throw "Branch aktif '$actualBranch'. Jalankan script dari folder branch '$expectedBranch'."
}

# KUIS: Cakupan Staging - Menentukan daftar berkas bersama dan berkas tambahan milik modul akun.
$sharedPaths = @(
    '.gitignore', '.gitattributes', '.githooks/pre-commit', '.githooks/pre-push',
    'scripts/check_git_safety.py', 'scripts/test_git_safety.py',
    'scripts/stage_feature.ps1',
    'core/context_processors.py', 'core/templates/core/landing.html',
    'core/tests/test_navigation.py', 'core/tests/urls_integrated.py',
    'static/css/site.css', 'static/css/navbar.css',
    'templates/base.html', 'templates/components/navbar.html',
    'static/img/Group 40.png', 'static/img/Group 46.png',
    'static/img/home_filled.png', 'static/img/shopping_cart.png',
    'static/img/chat_bubble_outline.png', 'static/img/insert_photo.png',
    'static/img/settings.png'
)
$accountPaths = @(
    '.env.example', 'README.md', 'RePair/settings.py', 'RePair/urls.py',
    'requirements.txt',
    'accounts', 'barter_details/static/details.css',
    'barter_details/templates/barter_details/details.html',
    'core/urls.py', 'core/views.py',
    'core/templates/core/policies.html', 'core/templates/core/privacy.html',
    'core/tests/test_public_policies.py',
    'static/img/Group 47.png',
    'static/img/Barter & Perbaiki barang tak terpakai dengan mudah..png',
    'static/img/google.jpg', 'static/img/google.png', 'static/img/Chevron 2.png'
)
$paths = @($sharedPaths)
if ($Feature -eq 'Accounts') { $paths += $accountPaths }

# Never silently include somebody else's already-staged changes.
# KUIS: Pengaman Staging - Menolak berkas yang sudah di-stage apabila berada di luar daftar fitur.
$alreadyStaged = @(Invoke-ProjectGit -GitArguments @('diff', '--cached', '--name-only'))
foreach ($file in $alreadyStaged) {
    $owned = $false
    foreach ($allowed in $paths) {
        if ($file -eq $allowed -or $file.StartsWith($allowed + '/', [StringComparison]::Ordinal)) {
            $owned = $true
            break
        }
    }
    if (-not $owned) {
        throw "File staged di luar daftar fitur: $file. Periksa dan unstage file itu dahulu."
    }
}

foreach ($file in $sharedPaths) {
    if (-not (Test-Path -LiteralPath (Join-Path $repoRoot $file))) {
        throw "Berkas bersama belum tersedia: $file. Staging dihentikan."
    }
}
# KUIS: Pemilihan Berkas - Menyaring path fitur yang tersedia sebelum menambahkannya ke index Git.
$existingPaths = @($paths | Where-Object { Test-Path -LiteralPath (Join-Path $repoRoot $_) })
Invoke-ProjectGit -GitArguments (@('add', '--') + $existingPaths)
Invoke-ProjectGit -GitArguments @('update-index', '--chmod=+x', '--', '.githooks/pre-commit', '.githooks/pre-push')

$pythonCandidates = @(
    (Join-Path $repoRoot '.venv/Scripts/python.exe'),
    (Join-Path (Split-Path -Parent $repoRoot) '.venv/Scripts/python.exe')
)
# KUIS: Pengaman Git - Memilih executable Python proyek pertama yang tersedia untuk memeriksa index.
$python = $pythonCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $python) { $python = 'python' }
# KUIS: Validasi Staging - Menjalankan pemindai index lalu menampilkan pemeriksaan whitespace dan ringkasan perubahan.
Push-Location -LiteralPath $repoRoot
try {
    & $python (Join-Path $repoRoot 'scripts/check_git_safety.py') --index
    if ($LASTEXITCODE -ne 0) { throw 'Pengaman menolak staging. Jangan commit atau push sebelum diperbaiki.' }
} finally {
    Pop-Location
}
Invoke-ProjectGit -GitArguments @('diff', '--cached', '--check')
Invoke-ProjectGit -GitArguments @('diff', '--cached', '--stat')
Write-Host 'Staging selesai. Tinjau daftar di atas; belum ada commit atau push.'
