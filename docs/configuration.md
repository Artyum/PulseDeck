# Configuration

Settings come from the environment file on startup, and a few of them can be changed later in **Administration → Settings**. Portal settings saved in the UI override the values that were only a first-run seed (description length, reply length, reopen window).

Full templates: [`deploy/example/.env.dev.example`](../deploy/example/.env.dev.example), [`deploy/example/.env.prod.example`](../deploy/example/.env.prod.example).

## Required

| Variable         | Description                                                                                      |
| ---------------- | ------------------------------------------------------------------------------------------------ |
| `DATABASE_URL`   | PostgreSQL URL, for example `postgresql+psycopg://user:pass@host:5432/pulsedeck`                 |
| `STORAGE_SECRET` | Signs the session cookie. Use a long random value in production. Changing it signs everyone out. |
| `ENVIRONMENT`    | `development`, `preprod`, or `prod`                                                              |
| `APP_BASE_URL`   | Public URL used in email links (scheme and host, no path)                                        |
| `ALLOWED_HOSTS`  | Comma-separated hostnames the app will answer                                                    |

`ADMIN_EMAIL` and `ADMIN_PASSWORD` create the first administrator on an empty database. After that account exists, later starts keep the users already in the database.

## Mail and sign-in

| Variable                   | Default     | Description                                                                                              |
| -------------------------- | ----------- | -------------------------------------------------------------------------------------------------------- |
| `SMTP_SERVER`              | —           | SMTP host. Set this to send outbound mail.                                                               |
| `SMTP_PORT`                | `587`       | SMTP port                                                                                                |
| `SMTP_USER` / `SMTP_PASS`  | —           | SMTP credentials                                                                                         |
| `EMAIL_FROM`               | —           | From address                                                                                             |
| `MFA_ENABLED`              | `false`     | After the password, email a 6-digit code. Requires SMTP outside development.                             |
| `MFA_TTL`                  | `30d`       | How long “don’t ask on this device” lasts, from 1 to 365 days                                            |
| `MFA_TOTP_KEYS`            | —           | Keyring for authenticator-app secrets: `<version>:<base64 32 bytes>,...`. Empty disables the app method. |
| `MFA_TOTP_ACTIVE_KEY`      | highest     | Key version used for new secrets. Must exist in `MFA_TOTP_KEYS`.                                         |
| `AUTH_MFA_TOTP_RATE_LIMIT` | `10/minute` | Rate limit for app-code verification and enrollment confirmation.                                        |
| `SESSION_MAX_AGE_SECONDS`  | `28800`     | Session length. Activity extends it.                                                                     |

SMTP, the from-address, and a test message can also be set in **Administration → Settings → Mail**. The code is valid for 10 minutes. A wrong code can be tried 5 times.

### Authenticator app (TOTP)

The email code is always available. The app method is optional and per user:

1. Set `MFA_TOTP_KEYS` (for example `1:<base64>`) and `MFA_TOTP_ACTIVE_KEY`. Generate a key with `python -c "import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"`. Never commit it.
2. Restart. Users sign in normally (password + email code), then open **Profile → Security → Connect authenticator app**.
3. They scan the QR code, confirm a 6-digit code, and afterwards may choose the app code at sign-in.

Each secret is random and stored only as AES-256-GCM ciphertext. The nonce is random per write, and the AAD binds the ciphertext to the user id, purpose, and key version. Without `MFA_TOTP_KEYS` the stored secrets cannot be decrypted, and the app method is hidden.

Trusted browsers (`MFA_TTL`) skip both methods. Disconnecting the app requires the password and revokes trusted browsers.

Because email stays available, an attacker who controls the mailbox can still pass MFA. The app method protects against password reuse, not against mailbox takeover.

#### Rotating keys

```bash
python scripts/rotate_mfa_totp_key.py --new-version 2 --new-key "$NEW_KEY" --dry-run
python scripts/rotate_mfa_totp_key.py --new-version 2 --new-key "$NEW_KEY"
```

Rotation runs in one transaction: if any record cannot be decrypted, nothing is written. After it succeeds, add the new key to `MFA_TOTP_KEYS`, set `MFA_TOTP_ACTIVE_KEY=2`, restart, verify sign-in, back up the database, and only then remove the old key. Users do not re-enroll.

If the key is lost, stored secrets cannot be recovered. Users must have the record deleted (Disconnect in **Profile → Security** or a database delete) and enroll again; keep the previous key in the keyring until the new one is verified.

## Tickets and uploads

These environment values seed the database. Change them afterwards in **Administration → Settings**.

| Variable                     | Default  | Description                                                          |
| ---------------------------- | -------- | -------------------------------------------------------------------- |
| `TICKET_REOPEN_DAYS`         | `7`      | Days after close when the reporter may reopen. `0` means staff only. |
| `TICKET_DESCRIPTION_MAX_LEN` | `100000` | Description length, including Markdown                               |
| `TICKET_REPLY_MAX_LEN`       | `100000` | Comment length, including Markdown                                   |

Attachment limits (count, image size, other file size) live in the same settings screen. Allowed images: JPG, PNG, WebP, GIF. Allowed other files: PDF, DOCX, XLSX, PPTX, TXT, CSV, LOG, JSON, XML, ZIP, RAR, 7Z.

## Process

| Variable                | Default     | Description                                                                          |
| ----------------------- | ----------- | ------------------------------------------------------------------------------------ |
| `UVICORN_HOST`          | `127.0.0.1` | Bind address inside the container. Use `0.0.0.0` when a proxy reaches the container. |
| `UVICORN_PORT`          | `8000`      | HTTP port                                                                            |
| `UVICORN_WORKERS`       | `1`         | Worker processes                                                                     |
| `UVICORN_PROXY_HEADERS` | `false`     | Turn on behind a reverse proxy                                                       |

Password length, rate limits, upload directories, and log settings are in the example env files.

Previous: [Install](install.md) · Next: [Roles](roles.md)
