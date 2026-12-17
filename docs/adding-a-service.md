# Adding a service

Run from the repo root, `~/source/stile`.

```sh
scripts/add-service.sh tern 9443 8000                 # app speaks plain HTTP on 8000
scripts/add-service.sh tern 9443 8443 --tls-upstream  # app speaks HTTPS itself
```

That writes `sites/tern.conf.template`, adds port 9443 to `compose.yaml`,
appends `TERN_*` settings to `.env.example` (and `.env`), and writes a starter
override for the project to `scripts/out/tern.docker-compose.nginx.yml`.
It starts nothing. Review the output, copy the override into the project, set
`COMPOSE_FILE` in the project's `.env`, then `docker compose up -d --build`
here and `docker compose up -d` there.

Done by hand, it is the same three edits: a template in `sites/`, a port line
in `compose.yaml`, and the `<NAME>_*` variables in `.env`. Only variables named
`*_SERVER_NAME`, `*_UPSTREAM` and `*_MAX_BODY` are substituted into templates,
so nginx's own `$variables` are never touched.
