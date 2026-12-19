# Adsenze Production Operations

## Required external actions

1. Configure DNS for the production and staging hostnames.
2. Verify `www.adsenze.site` in Google Search Console using its DNS TXT record, then submit `https://www.adsenze.site/sitemap.xml`. The application serves `/sitemap.xml` and `/robots.txt`; set `FRONTEND_BASE_URL=https://www.adsenze.site` and `VITE_SITE_URL=https://www.adsenze.site` before deployment. The frontend build generates route-specific HTML metadata for search crawlers. Search Console submission itself is an operator action and requires a Google account with verified property ownership.
3. Configure Google OAuth in Google Cloud Console:
   - add the exact HTTPS production origin;
   - add staging and development origins explicitly;
   - use the same client ID in `GOOGLE_OAUTH_CLIENT_ID` and `VITE_GOOGLE_OAUTH_CLIENT_ID`;
   - configure the frontend as a Web application, not a service account.
4. Configure SMTP credentials, SPF, DKIM, and DMARC for the production sender domain.
5. Run `python manage.py smtp_test <allowlisted-recipient>` once credentials are available.
6. Issue and renew TLS certificates with Certbot or an equivalent CA.
7. Configure off-server encrypted backup copies and alert delivery credentials.
8. Start the Docker daemon/isolated PostgreSQL and Redis services before integration verification.

## HTTPS

- `deploy/nginx.production.conf` is a template. Replace `${ADSENSE_DOMAIN}` by rendering it for the real hostname.
- Keep HTTP on port 80 only for ACME validation and redirect traffic to HTTPS.
- Enable HSTS only after certificate renewal and browser redirects are verified.
- Production settings require HTTPS CORS, CSRF origins, and a separate frontend domain.

## Backups

Run the database and media archive script on an isolated operator workstation or server:

```powershell
.\scripts\backup-postgres.ps1
```

Before restoring, verify the SHA-256 checksum and use an isolated database only:

```powershell
.\scripts\restore-postgres.ps1 -BackupDirectory <absolute-backup-directory> -RestoreMedia
```

No restore script is authorized to restore over production. Copy backups off the application server and encrypt them with an operator-managed GPG or equivalent key.

Suggested RPO: 24 hours for initial controlled launch. Adjust to measured operational requirements.
Suggested RTO: operator-defined until an isolated restore is timed. Do not claim a guaranteed RTO.

## Monitoring

`/health/` checks PostgreSQL and Redis and returns HTTP 503 when either is unavailable. Add uptime, 5xx, disk, container, certificate, and backup monitoring around this endpoint.

## SMTP test

Set `SMTP_TEST_ALLOWLIST` to one or more exact approved recipients, then run:

```powershell
python manage.py smtp_test operator@example.com
```

The command refuses recipients outside the allowlist and never prints SMTP passwords.

## External exclusions

PayPal and Visa/Mastercard remain unavailable. Automatic blockchain verification remains unavailable. Cryptocurrency deposits remain a manual, administrator-reviewed workflow.
