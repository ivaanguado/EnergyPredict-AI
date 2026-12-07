# Local TLS certificate for antivirus HTTPS inspection (Windows)

Some antivirus products (for example Norton Web/Mail Shield) inspect HTTPS
traffic by re-signing every certificate with their own root CA. Windows trusts
that root, but `requests` validates against the `certifi` bundle, so every
ENTSO-E call fails and the service only logs:

```text
Error durante el ciclo: RuntimeError
```

This guide makes the project's virtual environment trust that root **without
disabling SSL verification** and without touching code, `.env`, Docker or any
other Python environment.

## 1. Confirm the cause

```cmd
.venv\Scripts\python.exe -c "import requests; requests.get('https://web-api.tp.entsoe.eu/api', timeout=30)"
```

An `SSLCertVerificationError ... unable to get local issuer certificate` points
to HTTPS inspection. To see who signed the certificate that reaches this
machine (PowerShell):

```powershell
$tcp = New-Object Net.Sockets.TcpClient("web-api.tp.entsoe.eu", 443)
$ssl = New-Object Net.Security.SslStream($tcp.GetStream(), $false, { $true })
$ssl.AuthenticateAsClient("web-api.tp.entsoe.eu")
$ssl.RemoteCertificate.Issuer; $ssl.Dispose(); $tcp.Dispose()
```

If the issuer is your antivirus instead of a public CA, continue.

## 2. Create or regenerate the local bundle

Run from the repository root in PowerShell. Set `$subject` to match the
issuer found above.

```powershell
$subject = "*Norton Web/Mail Shield Root*"   # adapt to your antivirus
$venv = (Resolve-Path .venv).Path
$python = "$venv\Scripts\python.exe"

$root = Get-ChildItem Cert:\LocalMachine\Root, Cert:\CurrentUser\Root |
    Where-Object Subject -like $subject | Select-Object -First 1
if (-not $root) { throw "Root certificate not found in the Windows store." }

$pem = "-----BEGIN CERTIFICATE-----`n" +
    [Convert]::ToBase64String($root.RawData, "InsertLineBreaks") +
    "`n-----END CERTIFICATE-----`n"

# Public CAs (certifi) + the antivirus root, stored inside the venv.
$certifi = & $python -c "import certifi; print(certifi.where())"
New-Item -ItemType Directory -Force "$venv\ssl" | Out-Null
$bundle = "$venv\ssl\energypredict-ca-bundle.pem"
[IO.File]::WriteAllText($bundle,
    [IO.File]::ReadAllText($certifi) + "`n# $($root.Subject)`n" + $pem)

# Startup hook: only this venv's interpreter sets REQUESTS_CA_BUNDLE.
$site = & $python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"
[IO.File]::WriteAllText("$site\energypredict_local_ca.pth",
    "import os; os.environ.setdefault('REQUESTS_CA_BUNDLE', r'$bundle')`n")
```

Both files live inside `.venv`, which is ignored by git and Docker.
`setdefault` keeps any `REQUESTS_CA_BUNDLE` that is already set.

## 3. Verify

```cmd
.venv\Scripts\python.exe -c "import os, requests; print(os.environ['REQUESTS_CA_BUNDLE']); print(requests.get('https://web-api.tp.entsoe.eu/api', timeout=30).status_code)"
```

Any HTTP status code (ENTSO-E answers `401` without a token) means TLS
verification succeeded. Then run the live tests:

```cmd
set PYTHONPATH=src;.
set ENERGYPREDICT_LIVE_TESTS=1
python -m unittest discover -s tests -v
```

## When to regenerate

Repeat step 2 after:

- recreating `.venv`;
- upgrading `certifi` (for example `pip install -r requirements.txt`), so the
  bundle picks up the new public CAs;
- the antivirus renewing or replacing its root certificate.

## Remove

Delete `.venv\ssl\energypredict-ca-bundle.pem` and
`.venv\Lib\site-packages\energypredict_local_ca.pth`.

## Scope and limits

- Verification stays on: only a root that Windows already trusts is added.
- Docker containers do not use this bundle. If the antivirus also intercepts
  container traffic, add an antivirus exclusion for `web-api.tp.entsoe.eu` or
  provide the root to the image explicitly.
- Never use `verify=False` or `PYTHONHTTPSVERIFY=0`.
