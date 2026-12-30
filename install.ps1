Write-Host "Installing Odin..." -ForegroundColor Cyan
py -m pip install --upgrade git+https://github.com/srijeetcoder/odin.build.git
$scripts = py -c "import sysconfig; print(sysconfig.get_path('scripts'))"
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$scripts*") {
  [Environment]::SetEnvironmentVariable("Path", "$userPath;$scripts", "User")
  $env:Path = "$env:Path;$scripts"
  Write-Host "Added $scripts to PATH" -ForegroundColor Yellow
}
Write-Host "Done. Type: odin" -ForegroundColor Green
py -m odin.cli
