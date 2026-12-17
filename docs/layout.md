# Files

```
compose.yaml                     the proxy container, ports, network, hardening
Dockerfile                       nginx-unprivileged plus openssl
.env.example                     per-service names, upstreams, ports, body limits
nginx/nginx.conf                 global settings, resolver, header defaults
nginx/snippets/proxy.conf        forwarded headers, streaming, security headers
nginx/snippets/https-listener.conf  http2, http-to-https redirect
sites/*.conf.template            one per service
docker-entrypoint.d/40-local-ca.sh  local CA and per-site certificates
certs/                           optional real certificates (docs/certificates.md)
scripts/add-service.sh           scaffolds a new service
scripts/templates/               what add-service.sh fills in
scripts/out/                     add-service.sh output (gitignored)
docs/                            everything past first run
.gitattributes                   keeps every text file LF, even on Windows
```
