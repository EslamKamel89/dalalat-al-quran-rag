# Production deployment

[Step 12 specification](step_12/step_12_spec.md) · [Checkpoints](step_12/checkpoints.md) · [Verification](step_12/progress.md)

## 12A.1 Release checks

Run from the repository root. The [production override](../compose.prod.yaml) inherits the database volumes, health checks and worker command from [compose.yaml](../compose.yaml). Use the same Compose project name on every EC2 release to retain those volumes. Never remove production volumes during an upgrade.

### Local release candidate

```bash
npm run build
.venv/bin/python -m pytest -q --tb=short src/core/tests/runtime/test_compose.py
git status --short
git rev-parse HEAD
git ls-remote origin refs/heads/main
```

The tests check the merged production configuration with synthetic settings and exercise startup on a disposable stack. Record the tested commit only after the tree is clean and GitHub matches. A local working tree with uncommitted changes cannot be deployed by pulling its base revision.

### Production configuration

Use SCP to copy the private settings to `$HOME/.env.production` on EC2, owned by the operator with mode 600. Keep the Argon2id hash single-quoted. Compose requires `APP_PUBLIC_ORIGIN=https://dalalat.rag-ai.org`, `POSTGRES_PASSWORD`, `ADMIN_EMAIL`, `ADMIN_PASSWORD_HASH`, `APP_AUTHORIZATION_SECRET`, `APP_OPENAI_API_KEY` and the dedicated production `TUNNEL_TOKEN` even when the tunnel profile is inactive. Run from the checkout in a fresh SSH session.

```bash
dalalat_prod() {
  sudo docker compose --env-file "$HOME/.env.production" -p dalalat-prod -f compose.yaml -f compose.prod.yaml "$@"
}
dalalat_prod --profile tunnel config --quiet
dalalat_prod config --services
dalalat_prod --profile tunnel config --services
```

Expect four private services and a fifth service, `cloudflared`, with the tunnel profile enabled. Stop if a check fails. Avoid printing the full configuration because it includes credentials.

The connector uses a remotely managed Cloudflare route. Set the destination to `http://api:8000` in Cloudflare during tunnel preparation. Docker service discovery resolves `api` on the shared network. No host ports are published. The public origin stays `https://dalalat.rag-ai.org`. Start only the named services required by each checkpoint. The operator connected the tunnel early and moved DNS before database initialization. Stop the connector before private API startup. Restart it only when ready to serve public traffic.

### First initialization

Initialize the verified empty EC2 database with Alembic and only the system seeder. Leave the Mac database and its histories untouched. The operator will trigger fresh IOQS ingestion manually, generating new embeddings at API cost. Do not load demo fixtures or import Redis queues.

### Application logs

Set `APP_PR_DEBUG=true` in the private file before creating the API and worker to include developer diagnostics. The default is off. `APP_PR_BIDI` defaults to true and affects interactive terminals only. Production forces raw IOQS payload logging off. After startup, run `dalalat_prod logs --tail=100 --follow api worker` and press Ctrl+C to stop following.

### Backup and recovery

**Pending · 2026-12-26.** The operator deferred the first backup until after going live. No verified pre-ingestion recovery point exists. The Mac development database has a separate history and cannot replace production.

1. At the next opportunity, before further ingestion, migrations or major releases, record the production revision, PostgreSQL and pgvector versions, job state and counts for articles, generations, chunks, vectors and histories. Use a quiet window and account for concurrent writes.
2. Follow the private operator handbook to create a restricted custom-format PostgreSQL dump. Check its archive listing and SHA-256. Copy it to protected storage on the Mac via SCP and compare checksums. Keep submitted questions and credentials private.
3. Rehearse a full restore into a new isolated database with compatible pgvector. Stop on errors. Check the revision, model registry, dimensions, counts, ownership and representative retrieval against the captured baseline. A readable archive listing alone cannot establish recoverability.
4. Record the backup time, checksum agreement, restore duration, comparison results and rollback procedure in [Step 12 progress](step_12/progress.md#initialization-and-recovery). Identify how to preserve newer production writes before any rollback. Never restore a rehearsal over production. Retain a verified off-host copy and secure or remove temporary copies.
