# Step 12 — Production deployment to AWS EC2

[Master plan](../master_plan.md#12-prepare-production-and-deploy-to-aws-ec2) · [Deployment requirements](../spec.md#deployment-and-data-transfer) · [Checkpoints](checkpoints.md) · [Progress](progress.md) · [Open issues](../current_step_issues.md)

**Planning complete · 2026-12-26.** Deploy the tested application on one EC2 host. Preserve the existing ChatGPT connection and passage URLs. Deployment and live verification remain pending.

## Operator workflow

The operator makes all AWS Management Console selections, submits changes and runs every deployment command. On request, the assistant may inspect the visible console to guide the operator. Give one small batch of exact steps or commands, expected results and checks at a time. Review redacted results and file changes before continuing. Ask only about decisions that block progress.

Keep operator commands in the Git-ignored root file `commands_production.md`. Record verified, reusable commands, backup, rollback and routine release procedures in `docs/deployment.md`. Use placeholders in both. Keep credentials, submitted questions and raw environment values out of documentation, screenshots, logs and shell history.

## Host and storage

| Decision | Production setting |
| --- | --- |
| Location (1F, 11A) | Europe (Stockholm), default VPC in `eu-north-1`, preferred subnet in `eu-north-1b` |
| Workload and cost (2C, 8A, 9D, 10E) | 100–1,000 searches per day. Choose the smallest suitable On-Demand instance. No fixed monthly budget or cost monitoring for now. |
| Compute (3B, 4A, 5A) | 4 GB RAM, Ubuntu Server 24.04 LTS, x86_64 subject to a successful Linux amd64 build and service startup |
| Storage (6C, 7A) | One encrypted 50 GiB EBS volume for Ubuntu and Docker, with persistent Docker named volumes |

## Network and access

- **15B, 16A, 17E, 18D.** Associate an Elastic IP. Use SSH and SCP from the Mac with the administrator’s private key. The operator temporarily permits only inbound TCP 22 from `0.0.0.0/0`. This makes SSH reachable from every IPv4 address. Verify key-only administrator access and recommend narrowing the source to the operator’s IP.
- **12A, 13B, 14A, 19A.** Run a dedicated production Cloudflare Tunnel in Compose. Route `cloudflared` to `http://api:8000` over the private Docker network. Keep default outbound access, including TCP and UDP 7844. Publish no container ports. Keep development available until cutover.
- **20A.** Keep existing session protection for diagnostics, management authorization and CSRF checks. Keep PostgreSQL and Redis private. Allow anonymous public search, MCP and citation reads.
- Switch the existing `https://dalalat.rag-ai.org` hostname to the production tunnel at cutover. Keep `APP_PUBLIC_ORIGIN` equal to that origin and preserve `https://dalalat.rag-ai.org/mcp/`. Verify encrypted tunnel transport and host filtering.

## Release and configuration

Pull the public GitHub repository on EC2 over HTTPS and verify the tested commit. Use [compose.prod.yaml](../../compose.prod.yaml) over [compose.yaml](../../compose.yaml) for the API, worker, PostgreSQL 17 with matching pgvector, Redis and cloudflared. Only the [development override](../../compose.dev.yaml) publishes a port, binding the API to `127.0.0.1:8123`. Keep the production connector behind the `tunnel` profile until cutover. Verify the frontend build and packaged CSS, JavaScript and fonts.

**21B.** Load the [seven required production variables](../deployment.md#production-configuration) securely into the current SSH session before invoking Compose. Use shell environment references and fail on missing required values. Avoid inline secrets, persisted production environment files and commands that print resolved credentials. Reload the values when a new session needs them.

## One-time data transfer

**22A.** Transfer the complete verified application dataset, including existing retrieval history with submitted questions and ordered matches, ingestion history, articles, HTML, generations, chunks, embedding registry, vectors, IDs and Alembic revision. Protect all copies as private data. Verify fixture exclusion without modifying the source. Start with fresh Redis and keep scheduling disabled.

Drain local ingestion and confirm no active jobs. Capture source counts, model settings, vector dimensions and a representative Arabic result. Account for new history writes during verification by comparing against the snapshot before live searches. Use a custom-format PostgreSQL dump, SCP and matching checksums. Restore once into a verified empty production target with production ownership and stop on errors. Retry only in a fresh empty target.

Verify parity before outstanding migrations, run Alembic upgrades and then `python -m src.core.seeders.system` before application startup. Preserve compatible embeddings. Production PostgreSQL becomes authoritative after cutover. Later releases back up and migrate it in place, repeat system seeding and preserve the volume.

## Backups and acceptance

**23A, 24A.** Trigger backups manually using documented commands and copy them to the operator’s Mac via SCP. Protect local archives, verify checksums and rehearse restoration into an isolated database. Take a backup before ingestion, migrations and significant releases. Document recovery and rollback before switching traffic. Secure or remove temporary transfer copies after verification.

Verify public and protected routes, private ChatGPT retrieval, Arabic answers on desktop and mobile, exact passage highlights and original article links. Compare against the release snapshot and check for development URLs. Record results before closing Step 12. [Store publication](../step_13/checkpoints.md) follows in Step 13.
