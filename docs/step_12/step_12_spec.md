# Step 12 — Production deployment to AWS EC2

[Master plan](../master_plan.md#12-prepare-production-and-deploy-to-aws-ec2) · [Deployment requirements](../spec.md#deployment-and-data-transfer) · [Checkpoints](checkpoints.md) · [Progress](progress.md) · [Open issues](../current_step_issues.md)

**Complete · 2026-12-26.** The application is live on one EC2 host with the permanent hostname. The operator deferred the initial backup and [remaining production checks](progress.md#deferred-verification).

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
- **12A, 13B, 14A, 19A.** Run a dedicated production Cloudflare Tunnel in Compose. Route `cloudflared` to `http://api:8000` over the private Docker network. Keep default outbound access, including TCP and UDP 7844. Publish no container ports. The operator accepted downtime and removed the development tunnel.
- **20A.** Keep existing session protection for diagnostics, management authorization and CSRF checks. Keep PostgreSQL and Redis private. Allow anonymous public search, MCP and citation reads.
- DNS moved to the production tunnel before initialization. Stop the connector before private API startup and restart it at public acceptance. Keep `APP_PUBLIC_ORIGIN` equal to that origin and preserve `https://dalalat.rag-ai.org/mcp/`. Verify encrypted tunnel transport and host filtering.

## Release and configuration

Pull the public GitHub repository on EC2 over HTTPS and verify the tested commit. Use [compose.prod.yaml](../../compose.prod.yaml) over [compose.yaml](../../compose.yaml) for the API, worker, PostgreSQL 17 with pgvector, Redis and cloudflared. Only the [development override](../../compose.dev.yaml) publishes a port, binding the API to `127.0.0.1:8123`. Keep the production connector behind the `tunnel` profile. Verify the frontend build and packaged CSS, JavaScript and fonts.

**21B revised.** Copy the private production settings with SCP to `$HOME/.env.production` outside the checkout, owned by the operator with mode 600. Use the [Compose helper](../deployment.md#production-configuration). Keep secrets out of shell input, Git and resolved configuration output.

## Fresh production database

**22A revised · 2026-12-26.** Initialize the verified empty EC2 database with Alembic and only the system seeder. Leave the Mac database and its histories untouched. The operator will trigger fresh IOQS ingestion manually, generating new embeddings at API cost. Do not load demo fixtures or import Redis queues.

Verify pgvector, schema revision and both model defaults before startup. Back up before ingestion. Check the resulting production corpus, generations, vector dimensions, Arabic evidence and citations. Production is authoritative. Migrate it in place and repeat system seeding on later releases.

## Backups and acceptance

**23A, 24A.** Trigger backups manually using documented commands and copy them to the operator’s Mac via SCP. Protect local archives, verify checksums and rehearse restoration into an isolated database. Take a backup before ingestion, migrations and significant releases. Document recovery and rollback before switching traffic. Secure or remove temporary transfer copies after verification.

Verify public and protected routes, private ChatGPT retrieval, Arabic answers on desktop and mobile, exact passage highlights and original article links. Compare against the fresh production baseline and check for development URLs. Record follow-up results in the deployment log. [Store publication](../archive/steps_13_14.md#13-publish-the-app-to-the-chatgpt-store) is deferred.
