# ATHENA KeyForge

This local implementation manages access credentials, never intelligence. The current gateway is one project and one environment per process. It binds exclusively to `127.0.0.1`. There is no network bootstrap endpoint.

## Issuance and verification

An explicit `athena-gateway --bootstrap` initializes an empty store with a separate administrative identity. Bootstrap emits its secret once and exits. Repeating it is rejected, including after revocation. There are no shipped secrets or default passwords. The bootstrap administrator expires after 365 days; rotate it before expiration. Lost or expired administrative access requires deliberate offline recovery of the private state, not unauthenticated issuance.

Tokens have `ath_test_<id>_<secret>` or `ath_live_<id>_<secret>` format. OpenSSL `RAND_bytes` supplies a 12-byte public identifier and a 32-byte secret, encoded as hex. SQLite enforces identifier uniqueness. Randomness failures abort issuance.

Only an authenticated identity with both the administrative flag and `keys:manage` may manage credentials. API issuance creates ordinary identities only and cannot grant `keys:manage`. Granted scopes must be a subset of the issuer's scopes. Expiration cannot exceed one year or the issuing administrator's lifetime. Project and environment must match the issuer and gateway. Test/live prefixes convey environment metadata; they are not security primitives.

The database stores an HMAC-SHA256 verifier of the complete token. OpenSSL `EVP_Q_mac` implements HMAC; `CRYPTO_memcmp` compares fixed-length verifiers. A separate 32-byte server key lives in `server-verifier.key`. No recoverable API secrets are written to SQLite. Metadata includes permissions, project, environment, creation/expiry/use timestamps, revocation and usage counters. Queries use prepared statements. Full secrets appear only in issuance/rotation responses; lists and inspection omit both secrets and verifiers.

## Lifecycle and controls

- Authentication enforces expiration and revocation server-side on every request.
- Rotation inserts a replacement and retires the previous token in one transaction. An explicit overlap of 0–3600 seconds is allowed; zero invalidates immediately. The replacement retains the original expiration. Renewed lifetime and multiple administrators require a separately reviewed administrative recovery design.
- The active administrative identity cannot revoke itself; it can rotate itself. Save the replacement immediately and update client authentication.
- Each credential has a 60-request fixed minute window, plus an optional persistent total usage limit. Minute counters reset on restart; total usage does not. Quotas include requests that authenticate successfully but later fail authorization or validation.
- Administrative state is owner-only: directory 0700, files 0600; existing unsafe permissions or symlinks are refused. The gateway applies umask 077. SQLite stores metadata only, with synchronous transactions and secure deletion enabled.
- HTTP request bodies are limited to 64 KiB. JSON objects reject duplicate keys and more than 16 nesting levels. Workers are bounded to four, with a queue of 16; saturated connections may be closed by the HTTP library. Read/write inactivity timeouts are five seconds. Keep-alive is limited to ten requests and two seconds.
- Request history contains method, route category, status, duration and request ID. Headers and bodies are excluded. HTTP errors are sanitized. Responses use no-store. The desktop app does not use the gateway or any credential. It saves chats, including message text, in the Git-ignored `.athena/chats` folder on the device.

## Client storage

`ATHENA_API_KEY` supplies ephemeral automation credentials. `athena auth login --token-stdin` verifies a supplied token using `/v1/auth/status`, then stores it in the macOS login Keychain. No token flag exposes secrets in process arguments. `auth logout` removes the Keychain item; it cannot clear an inherited environment variable. An environment credential takes precedence. Native UI and CLI share this resolution path.

On other platforms, persistent login fails explicitly; use environment injection until an OS credential-store adapter is implemented. Windows private state ACL support is pending, so KeyForge refuses to initialize there. Linux uses POSIX private state permissions but has not been tested on Linux.

## Limits

The server key is protected by filesystem permissions, not a hardware vault. Anyone controlling this OS account or process memory can access credentials. Memory wiping is best effort: standard strings, JSON copies, HTTP buffers, crash reports and OS clipboard retention are not secure-memory containers. Clipboard copying is explicit and is never automatic. Clear it after use. Database and verifier-key backups together restore verification authority and must remain private.

Login Keychain integration compiles, but interactive login/logout was not exercised against the user's credential store. It uses Apple's login Keychain API; the OS may ask for access approval. There is no plaintext fallback.

No TLS is implemented because service exposure is prohibited in this phase. Do not forward the port or use this local configuration remotely. Remote deployment requires HTTPS, deployment review, durable distributed quotas, administrative recovery, secure server-key management, OS-specific persistence review, dependency updates and independent security assessment. These are implementation limits, not claims of production readiness.

The interactive terminal uses existing client authentication; it never asks users to paste secrets into the conversation. Raw messages go only to the fixed local gateway and are excluded from gateway request history/logs. Client context is held in memory and bounded to six turns per request. Backend reply text has terminal control characters stripped before printing. `/new` clears context. Natural-language intake is a reserved authenticated transport boundary, not permission to execute tools or data acquisition.
