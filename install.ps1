Write-Host "Installing Odin..." -ForegroundColor Cyan
py -m pip install --upgrade git+https://github.com/srijeetcoder/odin.build.git
Write-Host "Done. Type: odin" -ForegroundColor Green
odin
