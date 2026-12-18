#requires -Version 5.1
# 下载官方 Pikafish Windows 版引擎到 third_party\pikafish-win\
# 优先使用 7z.exe / tar.exe 解压发布包。
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Dest = Join-Path $ProjectRoot "third_party\pikafish-win"
if (Test-Path (Join-Path $Dest "pikafish.exe")) {
    Write-Host "Pikafish 已存在：$Dest"
    exit 0
}

$Api = "https://api.github.com/repos/official-pikafish/Pikafish/releases/latest"
$Release = Invoke-RestMethod -Uri $Api -Headers @{ "User-Agent" = "jj-xiangqi-assistant" }
$Asset = $Release.assets | Where-Object { $_.name -like "*.7z" -or $_.name -like "*.zip" } | Select-Object -First 1
if (-not $Asset) { throw "未找到 Pikafish Windows 发布包。" }

$TempRoot = Join-Path $env:TEMP ("pikafish-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TempRoot | Out-Null
$Archive = Join-Path $TempRoot $Asset.name

Write-Host "下载 $($Asset.name) ..."
Invoke-WebRequest -Uri $Asset.browser_download_url -OutFile $Archive -UseBasicParsing

$ExtractDir = Join-Path $TempRoot "extracted"
New-Item -ItemType Directory -Path $ExtractDir | Out-Null

$SevenZip = @(
    "C:\Program Files\7-Zip\7z.exe",
    "C:\Program Files (x86)\7-Zip\7z.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($SevenZip) {
    & $SevenZip x $Archive "-o$ExtractDir" -y | Out-Null
} else {
    # Windows 10+ 自带 bsdtar，可解压 7z/zip
    & tar.exe -xf $Archive -C $ExtractDir
}
if ($LASTEXITCODE -ne 0) { throw "解压 Pikafish 发布包失败。" }

$Exe = Get-ChildItem -Path $ExtractDir -Recurse -Filter "pikafish.exe" | Select-Object -First 1
$Nnue = Get-ChildItem -Path $ExtractDir -Recurse -Filter "*.nnue" | Select-Object -First 1
if (-not $Exe -or -not $Nnue) { throw "发布包中未找到 pikafish.exe 或 *.nnue。" }

New-Item -ItemType Directory -Path $Dest -Force | Out-Null
Copy-Item $Exe.FullName (Join-Path $Dest "pikafish.exe") -Force
Copy-Item $Nnue.FullName (Join-Path $Dest "pikafish.nnue") -Force
Remove-Item $TempRoot -Recurse -Force

Write-Host "已安装 Pikafish：$Dest"
