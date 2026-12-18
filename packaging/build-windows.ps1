#requires -Version 5.1
# 构建 Windows 自包含安装包。
#
# 产物：
#   dist\JJXiangqi\JJXiangqi.exe              （免安装目录）
#   dist\JJXiangqi-Setup-<version>.exe        （Inno Setup 存在时）
#   或 dist\JJXiangqi-<version>-windows-x64.zip
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "未找到 $Python。请先在 Windows 上创建虚拟环境并执行：py -3.12 -m venv .venv; .\.venv\Scripts\python.exe -m pip install -e `".[dev,probe,build]`""
}

if (-not (Test-Path "third_party\pikafish-win\pikafish.exe") -or
    -not (Test-Path "third_party\pikafish-win\pikafish.nnue")) {
    Write-Host "未找到 Pikafish，先下载 Windows 引擎 ..."
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ProjectRoot "scripts\install-pikafish-windows.ps1")
}

if (-not (Test-Path "assets\icon.ico") -or -not (Test-Path "assets\logo_64.png")) {
    Write-Host "生成图标与 Logo ..."
    & $Python scripts/make_assets.py
}

& $Python -m pip install -q pyinstaller pillow
& $Python -m PyInstaller packaging/jj_assistant.spec --noconfirm --clean --distpath dist --workpath build
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 构建失败。" }

$DistDir = Join-Path $ProjectRoot "dist\JJXiangqi"
if (-not (Test-Path (Join-Path $DistDir "JJXiangqi.exe"))) {
    throw "未生成 dist\JJXiangqi\JJXiangqi.exe"
}

$Version = & $Python -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
$Version = $Version.Trim()
$OutDir = Join-Path $ProjectRoot "dist"

$IsccCandidates = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if ($Iscc) {
    Write-Host "使用 Inno Setup 生成安装程序 ..."
    & $Iscc "/DAppVersion=$Version" (Join-Path $ProjectRoot "packaging\installer.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup 打包失败。" }
    $Setup = Join-Path $OutDir "JJXiangqi-Setup-$Version.exe"
    if (Test-Path $Setup) {
        Write-Host "构建完成：$Setup"
    } else {
        throw "未找到 Inno Setup 输出：$Setup"
    }
} else {
    $Zip = Join-Path $OutDir "JJXiangqi-$Version-windows-x64.zip"
    if (Test-Path $Zip) { Remove-Item $Zip -Force }
    Compress-Archive -Path (Join-Path $DistDir "*") -DestinationPath $Zip
    Write-Host "未安装 Inno Setup，已生成免安装压缩包：$Zip"
    Write-Host "如需 Setup.exe，请安装 Inno Setup 6 后重新运行本脚本。"
}
