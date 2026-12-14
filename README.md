# Stile

A stile is the set of steps over a field wall: the one place to cross, built so people get through and the stock does not. Same job here.

One Nginx container in front of the projects under `~/source`, replacing the
Caddy container each project used to run for itself. Each project keeps its
own TCP port, so nobody's bookmarks change:

| Project | Users browse to (host port) | Stile forwards to (inside Docker) | Set by |
|---------|------------------------------------|-----------------------------|--------|
| plumb   | `https://<PLUMB_SERVER_NAME>:6443`  | `plumb:6443`, over HTTPS    | `PLUMB_PORT`, 6443 unless set in `plumb/config/plumb.env` |
| cairn   | `https://<CAIRN_SERVER_NAME>:7443`  | `cairn-web:5000`, plain HTTP | `PORT` in `cairn/.env` |
| skerry  | `https://<SKERRY_SERVER_NAME>:8443` | `skerry-web:5000`, plain HTTP | `PORT` in `skerry/.env` |

The two port columns are different things. The first is what people type and
what Stile listens on. The second is where each app listens inside its own
container, on the `stile_net` network, and is never published on the host.
CAIRN and Skerry both run Gunicorn on 5000, and that is fine: each is in its
own container with its own address. Plumb shows 6443 in both columns only
because Plumb serves its own HTTPS on that port inside the container too.

If you change `PORT` in a project's `.env`, change `<NAME>_UPSTREAM` in
`stile/.env` to match. CAIRN's compose file falls back to 5002 when `PORT` is
unset, so keep `PORT=5000` in `cairn/.env` or point `CAIRN_UPSTREAM` at 5002.

Using the proxy is a choice each project makes in its own `.env`. Caddy stays
the default, and switching back is one commented line.

## How it fits together

The proxy owns a Docker network, `stile_net`. A project that opts in loads a
small override file (`docker-compose.nginx.yml`, or `compose.nginx.yaml` for
plumb) that does two things: parks the project's Caddy behind a profile so it
no longer starts, and joins the project's web container to `stile_net` under
a unique alias. Nginx finds it by that alias.

The alias matters. CAIRN and Skerry both call their container `web`, and two
`web`s on one network is a coin toss. `cairn-web` and `skerry-web` are not.

Upstreams are resolved per request, not at startup. A project that is down
returns 502 on its own port; it does not keep nginx from starting or take the
other projects down with it.

## Requirements

Docker Compose 2.24.4 or later. Plumb's override uses `ports: !reset []` to
stop publishing 6443, which older versions do not understand. Check with
`docker compose version`.

## First run

```sh
cd ~/source/stile
cp .env.example .env          # set each *_SERVER_NAME to what users type
docker compose up -d --build
docker compose logs nginx     # shows each certificate issued
```

Then, in each project you want behind the proxy:

1. Uncomment `COMPOSE_FILE` in that project's `.env` (the "Reverse proxy"
   section of its `.env.example` has the line).
2. Stop the project's Caddy, which is still holding the port:
   `docker compose rm -sf caddy` (cairn, skerry). Plumb frees 6443 on the
   next `up`.
3. `docker compose up -d`

Order matters on the first run. The proxy creates `stile_net`; a project
started before it fails with an error that the external network
`stile_net` could not be found. After that, either side can restart on its own.

Port collisions are the other first-run snag. If `docker compose up` here
reports a port already allocated, a project's Caddy (or plumb itself) is
still bound to it. Step 2 clears it, then `docker compose up -d` here again.

## More

- [Certificates](docs/certificates.md): trusting the local CA, renewal, and real certificates for one site
- [Adding a service](docs/adding-a-service.md): `scripts/add-service.sh` and the same edits by hand
- [What carried over from Caddy](docs/migrating-from-caddy.md): headers, timeouts, uploads, and what changed
- [Files](docs/layout.md): what lives where in this repo
