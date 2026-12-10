# Security release and IAS evidence

Implemented controls:
- Proof photos use authorized `/orders/proof/<id>/` routes; public media paths are denied.
- Inactivity expires authenticated sessions after 900 seconds; API polling does not refresh activity. Password-reset links expire after 1800 seconds.
- Set `PRIVILEGED_MFA_REQUIRED=True` after verifying transactional email. Owners, attendants, staff and administrators must pass a session-bound, single-use email code before accessing application pages. Codes expire in five minutes, allow five attempts, and sends are limited to three per ten minutes per account. SMTP/API failure denies access; there is no bypass endpoint.
- Security log: Admin panel > Security log. Actor ID/role, route name, object ID, timestamp and result are recorded without request bodies, passwords, codes or token URLs. Model events cover users, shops, attendants, services, slots, orders, order-status logs, refunds and commission settings. Request records supplement bulk updates. A redirect status alone does not establish business success.
- Audit events have HMAC-SHA256 signatures, no user/order foreign-key cascade, and no edit/delete operations in application/admin/ORM. `python manage.py verify_audit` verifies contents. A database/host administrator can still bypass application controls or delete rows; independent off-site audit export is required for deletion detection and stronger non-repudiation. Keep SECURITY_AUDIT_KEY stable and separate from database backups.

## Railway deployment

The .railway/railway.ts configuration runs migrations before deployment, then creates the shared database cache table, collects static files and starts Gunicorn. Variables remain managed privately in Railway. Review railway config plan before applying configuration; never apply a plan that unexpectedly deletes resources. Use DATABASE_URL for PostgreSQL. Required production settings: DEBUG=False, TRUST_X_FORWARDED_PROTO=True for Railway's trusted TLS proxy, SECURE_SSL_REDIRECT=True, SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True, SECURE_HSTS_SECONDS=3600, CACHE_BACKEND=db (or configured Redis), and the correct SITE_URL/ALLOWED_HOSTS/CSRF_TRUSTED_ORIGINS. Start with one-hour HSTS; do not enable preload or subdomains without checking every hostname. Run `manage.py check --deploy` after release.

## Backup and restore rehearsal

Set BACKUP_ENCRYPTION_KEY to a Fernet key generated with `Fernet.generate_key()` and store it in a separate password manager/secret store. Never print or commit it. Backups contain sensitive database/media data. Fernet uses AES-128-CBC and HMAC-SHA256. Commands load the archive into memory, so large deployments need a streaming backup service instead.

1. Pause application writes and background jobs for a consistent database/media snapshot.
2. Run `python manage.py security_backup /private/path/dated.backup.enc`. Never put backups under MEDIA_ROOT or a web-served directory.
3. Copy the encrypted backup to restricted off-site storage; keep its key separately. A local ephemeral Railway filesystem is not a durable backup.
4. Run `python manage.py verify_backup /private/path/dated.backup.enc --extract-to /private/new-restore-directory`. This authenticates/decrypts the archive and checks every SHA-256 manifest entry; extraction refuses an existing directory.
5. On an isolated empty database with the same application version, run migrations, then `python manage.py loaddata /private/new-restore-directory/database.json`. Restore its media into the isolated MEDIA_ROOT. Sessions and login challenges are intentionally excluded so users must sign in again.
6. Verify record counts, order values, media checksums, login and `verify_audit`; record elapsed recovery time. Never run a rehearsal against production.
7. Only after approval of the restored data, stop writes and switch the production database/media together. Retain the old copy privately until recovery is confirmed.

Proposed operational target: daily backups, 24-hour RPO, four-hour RTO. These are targets, not measured production guarantees. Schedule using a dedicated backup job and durable off-site destination; this release does not silently create a paid storage service or delete customer data.

## Retention and remaining obligations

Keep customer financial/identity data only for an approved purpose and retention period. No arbitrary customer-data purge is enabled: the operator must approve periods, exemptions and deletion requests. Remove expired Django sessions regularly. Clean expired login challenges with the provided security_cleanup command. Check production accounts manually before removing demo users. Do not claim complete compliance, immutable database logs, encrypted live media, or tested production disaster recovery solely from these code changes. The tracked development database must not be published or populated with real customer information.

## Release validation (10 December 2026)

The full 260-test suite passed against the patched Django/allauth/Requests/Pillow versions using the fast test-only password hasher and synchronous mocked email behavior. The ten security tests cover authorization, public proof blocking, inactivity, code replay/session binding/attempt limits/expiry/delivery failure, audit permissions and encrypted backup integrity. A separate synthetic-data rehearsal restored users, a password login, an order amount, media and signed audit records into a new SQLite database. This is local recovery evidence, not a production recovery-time measurement. Google-only dependencies are explicit: Requests, PyJWT and cryptography; unused OAuth1 support is not installed.

Final dependency audit: no known vulnerabilities in the resolved requirements, including PyJWT 2.15.0. Production HSTS is scoped to the service hostname; subdomain coverage and preload are intentionally not enabled.
