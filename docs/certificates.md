# Certificates

Every site gets a certificate at startup from a local CA the proxy creates
once and keeps in the `stile_state` volume. Trust that CA on a
workstation and every site behind this proxy is trusted, including ones added
later:

```sh
docker compose cp nginx:/var/lib/stile/ca/ca.crt ./stile-ca.crt
```

On macOS, open the file in Keychain Access, add it to the System keychain,
and set it to Always Trust. This replaces the per-project Caddy roots that
workstations trusted before; those can be removed once every project is
moved over.

A site's certificate is reissued at startup when its names change or it is
within 30 days of expiry. It is not renewed while the container keeps
running, so restart the proxy at least once a year.

## Real certificates (optional)

Leave `certs/` empty and every site gets a certificate from the proxy's
local CA. To use a certificate from your own PKI or a public CA for one site,
drop two files in `certs/`, named for the site template:

    certs/cairn.crt   full chain, leaf first
    certs/cairn.key   private key, unencrypted

Then `docker compose up -d --force-recreate`. A site with files here uses
them; every other site keeps using the local CA. Keys in `certs/` are
gitignored. On Docker Desktop (macOS, Windows) file permissions in `certs/` do not
matter. On a Linux host, nginx runs as uid 101 inside the container and must
be able to read the key: `sudo chown 101 certs/*.key && chmod 600 certs/*.key`.
