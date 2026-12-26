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

In the operator’s private SSH session, set `APP_PUBLIC_ORIGIN=https://dalalat.rag-ai.org` and export it. Export `POSTGRES_PASSWORD`, `ADMIN_EMAIL`, `ADMIN_PASSWORD_HASH` (raw Argon2id hash), `APP_AUTHORIZATION_SECRET`, `APP_OPENAI_API_KEY` and the production `TUNNEL_TOKEN` using hidden prompts. Compose resolves all seven during parsing, even with the tunnel profile inactive. Use the private command guide for the prompts. Keep the session free of development overrides.

```bash
dalalat_prod() {
  sudo --preserve-env=APP_PR_DEBUG,APP_PR_BIDI,APP_PUBLIC_ORIGIN,POSTGRES_PASSWORD,ADMIN_EMAIL,ADMIN_PASSWORD_HASH,APP_AUTHORIZATION_SECRET,APP_OPENAI_API_KEY,TUNNEL_TOKEN \
    docker compose --env-file /dev/null -p dalalat-prod -f compose.yaml -f compose.prod.yaml "$@"
}
dalalat_prod --profile tunnel config --quiet
dalalat_prod config --services
dalalat_prod --profile tunnel config --services
```

Expect four private services and a fifth service, `cloudflared`, with the tunnel profile enabled. Stop if a check fails. Avoid printing the full configuration because it includes credentials.

The connector uses a remotely managed Cloudflare route. Set the destination to `http://api:8000` in Cloudflare during tunnel preparation. Docker service discovery resolves `api` on the shared network. No host ports are published. The public origin stays `https://dalalat.rag-ai.org`. Start only the named services required by each checkpoint. Keep the tunnel stopped until the explicit cutover.

### Application logs

Export `APP_PR_DEBUG=true` before creating the API and worker to include developer diagnostics. The default is off. `APP_PR_BIDI` defaults to true and affects interactive terminals only. Production forces raw IOQS payload logging off. After startup, run `dalalat_prod logs --tail=100 --follow api worker` and press Ctrl+C to stop following.

Backup, recovery and cutover commands will be recorded as they are verified in the remaining checkpoints.
