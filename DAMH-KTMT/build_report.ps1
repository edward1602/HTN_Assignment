$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot

# A fresh clone uses an installed TeX distribution. The portable toolchain is local.
if (-not (Test-Path (Join-Path $projectRoot "latex-toolchain\runtime\TinyTeX\bin\windows\latexmk.exe"))) {
    $latexmkCommand = Get-Command latexmk -ErrorAction SilentlyContinue
    if (-not $latexmkCommand) {
        throw "Install TeX Live or MiKTeX with latexmk and pdflatex on PATH. See README_LATEX_VI.md."
    }
    $systemSourceDir = Join-Path $projectRoot "HCMUT_Report_Template - Reference"
    $systemOutputDir = Join-Path $projectRoot "build"
    New-Item -ItemType Directory -Force -Path $systemOutputDir | Out-Null
    Push-Location $systemSourceDir
    try {
        & $latexmkCommand.Source -pdf -interaction=nonstopmode -file-line-error "-outdir=$systemOutputDir" report.tex
        if ($LASTEXITCODE -ne 0) {
            throw "LaTeX build failed. See build\report.log for details."
        }
    }
    finally {
        Pop-Location
    }
    Write-Host "Created: $systemOutputDir\report.pdf"
    return
}

$drive = "R:"
$toolBin = "$drive\latex-toolchain\runtime\TinyTeX\bin\windows"
$sourceDir = "$drive\HCMUT_Report_Template - Reference"
$outputDir = "$drive\build"
$mapped = $false

try {
    cmd.exe /d /c "subst $drive `"$projectRoot`"" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Cannot create temporary drive $drive. Make sure this drive letter is free."
    }
    $mapped = $true

    New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot "build") | Out-Null

    $pythonPackages = "$drive\latex-toolchain\python-packages"
    $toolWrappers = "$drive\latex-toolchain\bin"
    $command = 'set "PATH={0};{1};%PATH%" && set "PYTHONPATH={2};%PYTHONPATH%" && pushd "{3}" && latexmk.exe -g -pdf -shell-escape -interaction=nonstopmode -file-line-error -outdir="{4}" report.tex' -f $toolBin, $toolWrappers, $pythonPackages, $sourceDir, $outputDir
    cmd.exe /d /s /c $command
    if ($LASTEXITCODE -ne 0) {
        throw "LaTeX build failed. See build\report.log for details."
    }

    Write-Host "Created: $projectRoot\build\report.pdf"
}
finally {
    if ($mapped) {
        cmd.exe /d /c "subst $drive /D" | Out-Null
    }
}
