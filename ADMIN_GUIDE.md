# Stile Administrator Guide

**Last updated:** 2026-12-11  
**Audience:** Whoever runs the Stile proxy host, and anyone putting a project behind it

The [README](README.md) explains what Stile is and how it replaced each project's Caddy. This guide covers running it: starting it, changing it, adding and parking services, keeping the certificates current, and finding out why it stopped.

---

## Table of Contents

1. [Architecture](#1-architecture)
2. [Installation](#2-installation)
3. [Day-to-Day Operation](#3-day-to-day-operation)
4. [Making Changes](#4-making-changes)
5. [Services](#5-services)
6. [Certificates](#6-certificates)
7. [Backups](#7-backups)
8. [SBOM](#8-sbom)
9. [Security Posture](#9-security-posture)
10. [Troubleshooting](#10-troubleshooting)
11. [Known Limitations](#11-known-limitations)
12. [Settings Reference](#12-settings-reference)

---

## 1. Architecture

Stile is one Nginx container, `stile`, in front of every project on the host. Each project keeps the HTTPS port it had under Caddy, so nobody's bookmarks changed.

| Service | Users browse to | Stile forwards to | Status |
|---|---|---|---|
| cairn | `https://<CAIRN_SERVER_NAME>:7443` | `cairn-web:5000`, plain HTTP | Live |
| skerry | `https://<SKERRY_SERVER_NAME>:8443` | `skerry-web:5000`, plain HTTP | Live |
| plumb | `https://<PLUMB_SERVER_NAME>:6443` | `plumb:6443`, HTTPS | Parked (section 5.3) |

Stile owns a Docker network, `stile_net`. A project that opts in joins its web container to that network under a unique alias, and Nginx finds it by that alias. The apps' own ports are never published on the host; only Stile's are.

Three design choices matter when something goes wrong:

- **Upstreams are looked up per request, not at startup.** A project that is down returns 502 on its own port. It does not keep Nginx from starting, and it does not take the other projects down with it.
- **The site configs are rendered at startup.** `sites/*.conf.template` is filled in from `.env` each time the container starts. Editing a template changes nothing until a restart.
- **Certificates are issued at startup, before Nginx runs.** `docker-entrypoint.d/40-local-ca.sh` gives every rendered site a certificate. If that script fails, Nginx never starts and the container restart-loops (section 10.1).

### 1.1 What lives where

| Path | Baked into the image | Read at start | Change needs |
|---|---|---|---|
| `nginx/nginx.conf` | Yes | | Rebuild |
| `nginx/snippets/*.conf` | Yes | | Rebuild |
| `docker-entrypoint.d/40-local-ca.sh` | Yes | | Rebuild |
| `sites/*.conf.template` | | Yes, bind mount | Recreate |
| `.env` | | Yes | Recreate |
| `certs/` | | Yes, bind mount | Recreate |
| `stile_state` volume | | Yes | Holds the CA and issued certificates. Never edit by hand |

That table is the answer to most "I changed it and nothing happened" questions. See section 4.

---

## 2. Installation

### 2.1 Prerequisites

- Docker Engine and Docker Compose 2.24.4 or later. Plumb's override uses `ports: !reset []`, which older versions do not understand. Check with `docker compose version`.
- The ports in section 1 free on the host. Any Caddy a project used to run has to be stopped first.

### 2.2 First start

The proxy host runs its own clone of the repo. Changes are made on a workstation, pushed, and pulled on the host; never edit the host's copy by hand, or the two drift.

```sh
git clone https://github.com/cyberclarities/stile.git ~/stile
cd ~/stile
cp .env.example .env
```

Edit `.env`. For each live service, set `<NAME>_SERVER_NAME` to exactly what users type in the browser: a hostname or IP, space-separated if more than one, and **never with a port or a scheme**. Remove or comment out the block for any service you are not running (section 5.3).

```sh
docker compose up -d --build
docker compose logs nginx
```

A good start prints one `40-local-ca:` line per site, then `Configuration complete; ready for start up`.

### 2.3 Putting a project behind Stile

Stile has to be running first; it creates `stile_net`, and a project started before it fails with *network stile_net could not be found*. After the first run, either side can restart on its own.

In the project's folder:

1. Uncomment `COMPOSE_FILE` in the project's `.env`. The "Reverse proxy" section of its `.env.example` has the line.
2. Stop the project's Caddy, which is still holding the port: `docker compose rm -sf caddy`.
3. `docker compose up -d`

Keep the project's own `BASE_URL` pointed at the same name and port as its `<NAME>_SERVER_NAME` here. The apps still use it for links, and Stile does not read it.

---

## 3. Day-to-Day Operation

```sh
cd ~/stile
docker compose ps                          # want: Up (healthy)
docker compose logs --tail=50 nginx        # access log and errors
docker exec stile nginx -t                 # test the running config
```

`Up` without `(healthy)` for more than a minute means the health check is failing. `Restarting` means startup is failing; go to section 10.1.

The access log goes to stdout, one line per request, with the port, host, status, response time and which upstream answered. Docker keeps three files of 10 MB each and drops the oldest.

To follow one service, filter on its port:

```sh
docker compose logs -f nginx | grep ' 7443 '
```

---

## 4. Making Changes

Every change starts in git on a workstation: edit, commit, push. Then on the host:

```sh
cd ~/stile && git pull
```

What comes next depends on what changed (section 1.1):

| You changed | Run |
|---|---|
| `nginx/`, `docker-entrypoint.d/`, or `Dockerfile` | `docker compose up -d --build` |
| `sites/`, `.env`, `certs/`, or `compose.yaml` | `docker compose up -d --force-recreate` |
| Nothing, you just want a restart | `docker compose restart` |

When in doubt, `docker compose up -d --build`. It costs a few seconds and covers every case.

A plain `restart` reuses the image and the container as they are. It does not pick up a pulled change to anything baked into the image, and it does not re-read `.env`. If a pull "did nothing," that is usually why. The other usual reason is that the change was made on a workstation and never pushed. Check `git log -1` on the host.

After any change, confirm:

```sh
docker compose ps
docker exec stile nginx -t
```

---

## 5. Services

### 5.1 Adding a service

```sh
./add-service.sh tern 9443 8000                 # app speaks plain HTTP on 8000
./add-service.sh tern 9443 8443 --tls-upstream  # app speaks HTTPS itself
```

The script writes `sites/tern.conf.template`, adds port 9443 to `compose.yaml`, appends `TERN_*` settings to `.env.example` and `.env`, and writes a starter override for the project to `service-template/out/tern.docker-compose.nginx.yml`. It starts nothing.

Before restarting:

1. Set `TERN_SERVER_NAME` in `.env`. The script writes `localhost`.
2. Check `TERN_MAX_BODY`. The script writes `10m`; anything that takes larger uploads needs more. Flambe, for one, needs at least `50m`.
3. Copy the override into the project, set the service name in it to the project's web container, and set `COMPOSE_FILE` in the project's `.env`.
4. Commit and push, pull on the host, then `docker compose up -d --build` here and `docker compose up -d` in the project.

### 5.2 Removing a service for good

Delete its template from `sites/`, its port line from `compose.yaml`, and its block from `.env.example` and `.env`. Commit, pull on the host, `docker compose up -d --force-recreate`. Its certificate stays in the `stile_state` volume and does no harm.

### 5.3 Parking a service

A service with a template in `sites/` but no settings in `.env` will stop Stile from starting. The template renders with an unfilled `${<NAME>_SERVER_NAME}`, the certificate script cannot issue a certificate for that, and the container restart-loops. That is what happened with plumb on 2026-11-30.

To take a service out without losing its config:

1. Rename `sites/<name>.conf.template` to `sites/<name>.conf.template.off`. Only files ending in `.template` are rendered.
2. Comment out its port line in `compose.yaml`.
3. Commit, pull on the host, `docker compose up -d --build`.

Plumb is parked this way now. To bring it back, rename the template, uncomment the port line, and put the three `PLUMB_*` settings back in `.env`.

---

## 6. Certificates

### 6.1 The local CA

On first start, Stile creates a CA and keeps it in the `stile_state` volume. Every site gets a certificate from it. Trust the CA once on a workstation, and every site behind Stile is trusted, including ones added later.

```sh
docker compose cp nginx:/var/lib/stile/ca/ca.crt ./stile-ca.crt
```

On macOS, open the file in Keychain Access, add it to the System keychain, and set it to Always Trust. On Windows, import it into Trusted Root Certification Authorities. The CA is good for ten years from its creation.

### 6.2 Renewal

A site's certificate lasts 825 days. It is reissued at startup when the site's names change, or when it is within 30 days of expiry. It is **not** renewed while the container keeps running. Restart the proxy at least once a year, and after any change to a `<NAME>_SERVER_NAME`.

To check a site's expiry:

```sh
docker exec stile openssl x509 -enddate -noout -in /var/lib/stile/certs/cairn.crt
```

### 6.3 A real certificate for one site

Drop the full chain and the unencrypted key in `certs/`, named for the site:

```
certs/cairn.crt   full chain, leaf first
certs/cairn.key   private key
```

Then `docker compose up -d --force-recreate`. That site uses them, every other site keeps the local CA, and the startup log says `using supplied certificate`. On a Linux host, Nginx runs as uid 101 and must be able to read the key:

```sh
sudo chown 101 certs/*.key && chmod 600 certs/*.key
```

Keys in `certs/` are ignored by git. Supplied certificates are not renewed by Stile; track their expiry wherever the rest of your certificates are tracked.

---

## 7. Backups

The repo is in git. The one thing that is not is the `stile_state` volume, which holds the CA and every certificate issued from it. Lose it, and Stile makes a new CA on the next start. Every site still comes up, but every workstation that trusted the old CA now sees a certificate warning until it trusts the new one.

```sh
docker run --rm -v stile_state:/state:ro -v "$PWD":/backup alpine \
    tar czf /backup/stile_state-$(date +%F).tgz -C /state .
```

Treat that archive as a secret. It holds the CA's private key, and anyone with it can issue a certificate that every one of your workstations will trust, for any name. Store it where you store other keys, not on a file share.

To restore onto a fresh host, before the first start:

```sh
docker volume create stile_state
docker run --rm -v stile_state:/state -v "$PWD":/backup alpine \
    sh -c 'tar xzf /backup/stile_state-YYYY-MM-DD.tgz -C /state && chown -R 101:101 /state'
```

---

## 8. SBOM

There are two, and they answer different questions.

**`manifest/sbom.spdx.json`** is in git. It says what Stile is built from: its own files with SHA-1 and SHA-256 checksums, the base image tag, and the apk packages the Dockerfile adds. Rebuild it from the repo root whenever any of those change:

```sh
python3 scripts/build_spdx_sbom.py
```

It needs Python 3 and nothing else, and prints `Wrote` or `Unchanged`. A new `apk add` in the Dockerfile stops it until the package gets a one-line reason in the script, so nothing new slips in unexplained. It cannot give versions for the base image or openssl, because the source does not pin them. Those show as unversioned.

**The image SBOM** says what is really in one build, versions included. `./sbom.sh` writes an SPDX 2.3 SBOM for the built image to `sbom/`, in JSON and tag-value. Run it on the host, after a build:

```sh
docker compose build && ./sbom.sh
```

It scans the image, not the Dockerfile. The base image and openssl are not pinned, so only the built image knows which packages are really in it. The files are named for the image ID, which ties each SBOM to one build. An SBOM from last month describes last month's image, not today's.

syft does the scanning from its own container, with no network and no Docker socket. Set `SYFT_IMAGE` to pin its version. `sbom/` is ignored by git; keep the files with whatever release record needs them.

---

## 9. Security Posture

What Stile does, so nobody has to read the configs to answer an auditor:

- **Container hardening.** Read-only root filesystem, every Linux capability dropped, `no-new-privileges`, 256 MB memory limit, 256-process limit. Nginx runs as uid 101, never root. Scratch space is two small tmpfs mounts.
- **TLS.** TLS 1.2 and 1.3 only. Session tickets off. HTTP/2 on. `http://` on an HTTPS port redirects to `https://`.
- **Wrong-host requests are refused.** A request whose Host does not match a site's `<NAME>_SERVER_NAME` gets 421 and never reaches the app. The apps trust `X-Forwarded-Host`, so passing other names through would let a client pick the host in generated links.
- **Forwarded headers are overwritten, not appended.** `X-Forwarded-For` is the connecting address and nothing a client sent. CAIRN's audit trail depends on this.
- **Security headers fill gaps; they do not overrule.** `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin` and HSTS are sent only when the app sent none. Every current app sets its own, some stricter.
- **No version banner.** `server_tokens off`.
- **Large transfers stream.** Uploads go straight to the app, and large downloads are never spooled to the tmpfs. A slow client holds the app's connection for the length of the transfer; that is the trade.

What it does not do is just as important:

- **Plumb's upstream certificate is not verified.** Plumb terminates its own TLS with a self-signed certificate. The hop never leaves `stile_net`, but it is unverified.
- **No rate limiting, WAF, or authentication.** Each app does its own.
- **The CA key is only as safe as the host and its backups** (section 7).

---

## 10. Troubleshooting

### 10.1 Container restart-loops

`docker compose ps` shows `Restarting`, and the log stops right after one `40-local-ca:` line, with no error.

The certificate script failed on the *next* site, the one with no log line. The script stops at the first failure and hides openssl's error message (section 11), so the silence is the clue. Nearly always, that site's `<NAME>_SERVER_NAME` is missing from `.env`, or holds something that isn't a name: a port, a URL, a typo.

Find the site and the failing step:

```sh
docker compose run --rm --no-deps --entrypoint sh nginx -c '
  /docker-entrypoint.d/20-envsubst-on-templates.sh >/dev/null &&
  grep -n server_name /etc/nginx/conf.d/*.conf &&
  sh -x /docker-entrypoint.d/40-local-ca.sh'
```

Any `server_name` that still shows `${...}`, or carries a colon, is the problem. Fix it in `.env`, or park the service (section 5.3), then `docker compose up -d --force-recreate`.

### 10.2 Everything else

| Symptom | Likely cause | Fix |
|---|---|---|
| A pulled change doesn't take effect | Plain `restart`, or the change is baked into the image | `docker compose up -d --build` (section 4) |
| Fix works on the workstation, not the host | The change was never pushed, or never pulled | `git log -1` on both |
| *port is already allocated* on start | A project's old Caddy still holds the port | `docker compose rm -sf caddy` in that project |
| *network stile_net could not be found* in a project | Stile isn't running | Start Stile first |
| 502 on one port | That project is down, not on `stile_net`, or its alias doesn't match `<NAME>_UPSTREAM` | `docker network inspect stile_net` shows who is attached and under what alias |
| 421 Misdirected Request | The Host the browser sent isn't in `<NAME>_SERVER_NAME`; often someone typed the IP | Add the name or IP, space-separated, then recreate |
| 413 Request Entity Too Large | Upload bigger than `<NAME>_MAX_BODY` | Raise it in `.env`, then recreate |
| 504 Gateway Timeout | App slower than the site's `proxy_read_timeout` | Raise it in the site template, at or above the app's own timeout |
| Browser certificate warning | CA not trusted on that workstation, or the name typed isn't on the certificate | Section 6.1; check the name is in `<NAME>_SERVER_NAME` |
| Large download stops partway | Fixed in `proxy.conf` on 2026-11-30. If it comes back, the running image predates the fix, or the setting was lost | `docker exec stile grep max_temp /etc/nginx/snippets/proxy.conf` |
| App's audit log shows Stile's address for every user | The app isn't trusting forwarded headers | Check the app's ProxyFix or forwarded-allow settings |

---

## 11. Known Limitations

- **The base image floats.** `nginx-unprivileged:stable-alpine` and `apk add openssl` are not pinned, so two builds a month apart can differ. That is why the SBOM is per build. Pinning the base image by digest would fix it.
- **The certificate script fails silently.** It sends openssl's errors to `/dev/null`. A bad name restart-loops the container with no message. Section 10.1 is the workaround until that is changed.
- **Certificates renew only at startup.** A container that runs for two years straight will serve an expired certificate.
- **Template changes need a restart.** `nginx -s reload` re-reads the rendered configs but does not re-render templates, so it is rarely what you want.
- **Plumb's upstream TLS is unverified** (section 9).

---

## 12. Settings Reference

All in `.env`. Nothing in it is a secret. After any change: `docker compose up -d --force-recreate`.

| Setting | Default | What it does |
|---|---|---|
| `PROXY_CA_NAME` | `Stile Local CA` | Name on the CA certificate. Read only when the CA is first created |
| `PROXY_NETWORK` | `stile_net` | The shared network. Must match `STILE_NETWORK` in each project if changed |
| `<NAME>_SERVER_NAME` | `localhost` | What users type. Hostnames or IPs, space-separated. No ports, no scheme |
| `<NAME>_UPSTREAM` | varies | Alias and port on `stile_net`, e.g. `cairn-web:5000` |
| `<NAME>_HTTPS_PORT` | varies | Host port users connect to |
| `<NAME>_MAX_BODY` | `10m` from add-service | Largest upload passed through |

Current values for the live services:

| Service | `UPSTREAM` | `HTTPS_PORT` | `MAX_BODY` | Keep in step with |
|---|---|---|---|---|
| cairn | `cairn-web:5000` | 7443 | `512m` | `PORT` and `MAX_UPLOAD_MB` in `cairn/.env`. CAIRN falls back to 5002 if `PORT` is unset |
| skerry | `skerry-web:5000` | 8443 | `100m` | `PORT` in `skerry/.env`, and the largest database you expect to restore |

Only variables named `*_SERVER_NAME`, `*_UPSTREAM` and `*_MAX_BODY` are substituted into templates. Nginx's own `$variables` pass through untouched.
