# What carried over from Caddy, and what changed

Carried over:

- **Forwarded headers.** `X-Forwarded-For` is overwritten with the connecting
  address, the way Caddy did it. CAIRN's audit trail depends on that (see the
  note in `cairn/app/routes/auth.py`). `X-Forwarded-Proto` and
  `X-Forwarded-Host` are set for the apps' ProxyFix.
- **Wrong-host requests are refused.** A request whose Host is not the site's
  name gets 421, never the app. The apps trust `X-Forwarded-Host`, so passing
  arbitrary hosts through would let a client choose the host in generated
  links.
- **CAIRN's 10-minute timeouts and uploads.** `CAIRN_MAX_BODY` defaults to
  512m to match `MAX_UPLOAD_MB`. Nginx's own default is 1 MB, which would have
  broken restores outright. Request bodies stream to the app instead of
  spooling to disk, as with Caddy.
- **Security headers.** Each app already sets its own. The proxy fills in
  `nosniff`, `X-Frame-Options`, `Referrer-Policy` and HSTS only when the app
  sent none, so plumb's stricter `no-referrer` is left alone.
- **gzip**, and `http://` on an HTTPS port redirects to `https://`.

Changed:

- One CA for all projects instead of one per project.
- Plumb still terminates its own TLS, so nginx speaks HTTPS to it and does not
  verify plumb's self-signed certificate. That hop stays on the `stile_net`
  network. If plumb gains a plain-HTTP mode, switch its `proxy_pass` to
  `http://` and drop the `proxy_ssl_*` lines.
- Each project's `SERVER_NAME` is no longer read by a proxy. Set the matching
  `<NAME>_SERVER_NAME` here, and keep `BASE_URL` in the project's `.env`
  pointed at the same name and port, since the apps still use it for links.
