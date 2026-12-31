Write-Host "Installing Odin..." -ForegroundColor Cyan
py -m pip install --upgrade --force-reinstall git+https://github.com/srijeetcoder/odin.build.git
if ($LASTEXITCODE -ne 0) { Write-Host "Odin install failed. Check your internet connection and Python (py --version), then run this again." -ForegroundColor Red; exit 1 }
$scriptsList = py -c "import sysconfig, site, pathlib; print(sysconfig.get_path('scripts')); print(pathlib.Path(site.getusersitepackages()).parent / 'Scripts')"
foreach ($scripts in $scriptsList) {
  $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
  if ($userPath -notlike "*$scripts*") {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$scripts", "User")
  }
  if ($env:Path -notlike "*$scripts*") { $env:Path = "$env:Path;$scripts" }
  Write-Host "PATH ready: $scripts" -ForegroundColor Yellow
}
Write-Host "Installing Odin's useful libraries (llama.cpp ~40 MB, PDF/Word, web scraping, natural voices, live dictation ~250 MB, share tunnel)..." -ForegroundColor Cyan
Write-Host "One-time download. If anything fails, Odin still opens and 'odin setup' retries." -ForegroundColor Yellow
py -m odin.cli setup --all --yes
if ($LASTEXITCODE -ne 0) { Write-Host "Some libraries could not install yet - Odin still opens; run 'odin setup' later to retry." -ForegroundColor Yellow }
Write-Host "Done. Opening Odin..." -ForegroundColor Green
py -m odin.cli
