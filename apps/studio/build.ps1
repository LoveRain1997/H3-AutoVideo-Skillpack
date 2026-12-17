# Run from a local checkout with the MSVC Rust toolchain.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$env:H3_SKILLPACK_ROOT = $root
$env:CARGO_TARGET_DIR = Join-Path $PSScriptRoot 'target'
Push-Location -LiteralPath $PSScriptRoot
try {
    cargo test --locked --release
    if ($LASTEXITCODE -ne 0) { throw 'Studio tests failed' }
    cargo build --locked --release
    if ($LASTEXITCODE -ne 0) { throw 'Studio build failed' }
    $dist = Join-Path $root 'dist'
    [void](New-Item -ItemType Directory -Path $dist -Force)
    $dest = Join-Path $dist 'H3Studio.exe'
    Copy-Item -LiteralPath (Join-Path $env:CARGO_TARGET_DIR 'release\h3-studio.exe') -Destination $dest
    Get-FileHash -LiteralPath $dest -Algorithm SHA256
} finally {
    Pop-Location
}
