Write-Host "Installing Odin..." -ForegroundColor Cyan
py -m pip install --upgrade --force-reinstall git+https://github.com/srijeetcoder/odin.build.git
$scriptsList = py -c "import sysconfig, site, pathlib; print(sysconfig.get_path('scripts')); print(pathlib.Path(site.getusersitepackages()).parent / 'Scripts')"
foreach ($scripts in $scriptsList) {
  $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
  if ($userPath -notlike "*$scripts*") {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$scripts", "User")
  }
  if ($env:Path -notlike "*$scripts*") { $env:Path = "$env:Path;$scripts" }
  Write-Host "PATH ready: $scripts" -ForegroundColor Yellow
}
Write-Host "Done. Opening Odin..." -ForegroundColor Green
py -m odin.cli
