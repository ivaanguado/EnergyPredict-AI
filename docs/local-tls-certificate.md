# Local TLS certificate for antivirus HTTPS inspection (Windows)

Some antivirus products (for example Norton Web/Mail Shield) inspect HTTPS
traffic by re-signing every certificate with their own root CA. Windows trusts
that root, but `requests` validates against the `certifi` bundle, so every
ENTSO-E call fails and the service only logs:

```text
Error durante el ciclo: RuntimeError
```

This guide makes the project's virtual environment trust that root **without
disabling SSL verification** and without touching code, `.env` or any other
Python environment. Section 4 reuses the same bundle for Docker, where the
inspection also breaks `pip install` during the image build.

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

## 4. Docker (optional)

HTTPS inspection usually reaches containers too: the build fails at
`pip install` with `CERTIFICATE_VERIFY_FAILED`, and the worker cannot reach
ENTSO-E. The image and `compose.yaml` stay generic; the bundle from step 2 is
supplied only on this machine through a local Compose override:

```cmd
copy compose.override.example.yaml compose.override.yaml
docker compose up -d --build
```

`compose.override.yaml` is ignored by git, and Docker Compose loads it
automatically next to `compose.yaml`. It:

- passes the bundle to the build as the optional `local_ca` secret, which the
  `Dockerfile` hands to pip through `PIP_CERT`. Build secrets are mounted only
  for that step and are not stored in the image;
- mounts the bundle read-only at `/etc/energypredict/ca-bundle.pem` in every
  service and sets `REQUESTS_CA_BUNDLE` to it.

Without the override (CI, machines without HTTPS inspection) the secret is
absent and pip uses its default CAs, exactly as before. Do not put
`REQUESTS_CA_BUNDLE` in `.env`: Compose passes `.env` to the containers, where
the Windows path does not exist.

Verify the build and runtime:

```cmd
docker compose build
docker compose run --rm --no-deps worker python -c "import os, requests; print(os.environ['REQUESTS_CA_BUNDLE']); print(requests.get('https://web-api.tp.entsoe.eu/api', timeout=30).status_code)"
```

To use only `compose.yaml` and ignore the override, pass the file explicitly
(`docker compose -f compose.yaml ...`). Docker caches the `pip install` layer
without looking at the secret, so add `--no-cache` when you need the build to
run pip again.

## When to regenerate

Repeat step 2 after:

- recreating `.venv`;
- upgrading `certifi` (for example `pip install -r requirements.txt`), so the
  bundle picks up the new public CAs;
- the antivirus renewing or replacing its root certificate.

## Remove

Delete `.venv\ssl\energypredict-ca-bundle.pem` and
`.venv\Lib\site-packages\energypredict_local_ca.pth`, and
`compose.override.yaml` if you created it (otherwise Compose fails because the
secret file is missing).

## Scope and limits

- Verification stays on: only a root that Windows already trusts is added.
- Docker uses the bundle only through the local `compose.override.yaml`
  (section 4). The image itself and CI never contain it.
- Never use `verify=False` or `PYTHONHTTPSVERIFY=0`.
