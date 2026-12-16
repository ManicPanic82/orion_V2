# Runs inside the Windows Sandbox (disposable VM)
$ErrorActionPreference = "Stop"
$log = "C:\results\hostile-e2e.log"
Start-Transcript -Path $log -Force | Out-Null
try {
    Write-Host "== Orion hostile-repo E2E inside a disposable sandbox =="
    $env:ORION_DISPOSABLE_VM = "1"
    $env:QT_QPA_PLATFORM = "offscreen"

    # The repo is mounted read-only; work on a writable copy.
    New-Item -ItemType Directory -Path C:\work -Force | Out-Null
    Copy-Item C:\Orion\* C:\work -Recurse -Force
    Set-Location C:\work

    # Python is not preinstalled in the sandbox: install it silently.
    $python = "https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe"
    Invoke-WebRequest $python -OutFile C:\python.exe -UseBasicParsing
    Start-Process C:\python.exe -ArgumentList "/quiet", "InstallAllUsers=0", "PrependPath=1" -Wait
    $env:Path = "$env:LOCALAPPDATA\Programs\Python\Python311;$env:LOCALAPPDATA\Programs\Python\Python311\Scripts;$env:Path"
    python --version

    # Only what the E2E drill needs (no GUI stack).
    python -m pip install --quiet --upgrade pip
    python -m pip install --quiet -e . --no-deps
    python -m pip install --quiet pytest pywin32 psutil pydantic httpx GitPython SQLAlchemy

    python -m pytest tests/e2e -q
    $code = $LASTEXITCODE
    Write-Host "pytest exit code: $code"
    Set-Content -Path "C:\results\hostile-e2e-exit-code.txt" -Value "$code"
}
finally {
    Stop-Transcript | Out-Null
}
