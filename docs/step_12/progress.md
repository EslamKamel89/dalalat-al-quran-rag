# Step 12 progress

[Specification](step_12_spec.md) · [Checkpoints](checkpoints.md) · [Open issues](../current_step_issues.md)

**Complete · 2026-12-26.** The operator closed the deployment after reporting live service and successful ChatGPT use. [Deferred verification](#deferred-verification) remains outstanding.

| Checkpoint | Status | Evidence |
| --- | --- | --- |
| [12A.1 Production Compose and release checks](checkpoints.md#12a1-production-compose-and-release-checks) | Complete | [Local checks](#12a1-local-checks) |
| [12A.2 EC2 and operator access](checkpoints.md#12a2-ec2-and-operator-access) | Complete | [Console preparation](#12a2-console-preparation) |
| [12A.3 Production tunnel and data services](checkpoints.md#12a3-production-tunnel-and-data-services) | Complete | [Tunnel preparation](#12a3-tunnel-preparation) |
| [12B.1 Fresh production database](checkpoints.md#12b1-fresh-production-database) | Complete | [Initialization](#initialization-and-recovery) |
| [12B.2 Startup and recovery rehearsal](checkpoints.md#12b2-startup-and-recovery-rehearsal) | Complete · recovery deferred | [Startup and backup gap](#initialization-and-recovery) |
| [12C.1 Permanent hostname and release acceptance](checkpoints.md#12c1-permanent-hostname-and-release-acceptance) | Complete · operator acceptance | [Operator test](#cutover-and-acceptance) |

## Planning decisions

2026-12-26 · The operator completed three batches covering 24 decisions. The [specification](step_12_spec.md) records the final choices. Public HTTPS repository access replaces the planned deploy key. The production tunnel preserves the Step 11 hostname. The operator selected temporary worldwide IPv4 SSH access, full retrieval history transfer and manual backups to the Mac.

## Verification log

### 12A.1 Local checks

2026-12-26 · Tested the [production override](../../compose.prod.yaml) and [release procedure](../deployment.md#12a1-release-checks) in the working tree based on `cb43c45`. GitHub main still points to that baseline. Record and verify the reviewed release commit before provisioning.

The initial [Compose regression](../../src/core/tests/runtime/test_compose.py) checked all six required inputs, tunnel profile isolation, private ports, volumes and origin. Runtime, configuration, authentication, retrieval context and public tests passed 59 tests and 32 subtests. Black, targeted Pyright, frontend build, source map and ingestion map checks passed.

Disposable Linux amd64 API and worker images ran under emulation with native ARM64 PostgreSQL and Redis. The worker reported ready. A peer reached health, homepage, CSS, JavaScript, font and favicon over `http://api:8000`. The API received the intact synthetic Argon2id hash. A test table and Redis value survived container recreation. Disposable volumes were removed. The pinned amd64 connector accepted the token option in offline help. Live Cloudflare routing and EC2 checks remain pending.

2026-12-26 · Follow-up review · Only development publishes `127.0.0.1:8123`. The base and production configurations publish no ports. The SSH session now supplies `APP_PUBLIC_ORIGIN` as the seventh required value. All three Compose tests and nine subtests passed, including the disposable stack and rejection of each empty input. The amd64 checks above preceded this revision. Verify the final release commit before provisioning.

### 12A.2 Console preparation

2026-12-26 · The operator accepted 12A.1 and began EC2 configuration. The instance was launched before the release commit was published. Verify the exact release on GitHub before pulling the application because the Step 11 baseline lacks the production override.

2026-12-26 · The launch form showed a t3.medium in eu-north-1b, one encrypted 50 GiB gp3 disk retained on termination, termination protection enabled and TCP 22 open to all IPv4 sources. The operator confirmed an Ubuntu SSH shell on Ubuntu 24.04.5 LTS, x86_64, 2 CPUs, 3.7 GiB RAM, no swap and 46 GiB available on a 48 GiB root filesystem. Release and runtime environment checks remain pending.

2026-12-26 · Operator verified Docker Engine 29.10.2 active on EC2 after enabling the service, Compose v5.8.1, Buildx v0.39.1 and Git 2.43.0. The amd64 hello-world container ran successfully with sudo. At this check GitHub main was still at Step 11 revision `cb43c45`.

2026-12-26 · The operator verified that `/home/ubuntu/apps` is writable, Docker is enabled at boot, sudo preserves the exported public origin and EC2 can read GitHub main over HTTPS. The next check is to match the EC2 checkout to the published release and confirm the production override is present.

2026-12-26 · The operator cloned the public repository over HTTPS into `/home/ubuntu/apps/dalalat-al-quran-rag`. EC2 reported a clean main branch at `d7570479b66cf72957e784442a14ebe98bcb522d`, matching the published release, and verified `compose.prod.yaml` exists. The checkout issue is resolved. The seven-variable Compose check on EC2 remains pending.

2026-12-26 · 12A.2 complete. The operator ran Compose configuration validation on EC2 with seven temporary shell values passed through sudo. The tunnel profile listed exactly redis, postgres, worker, api and cloudflared. This verified configuration loading only. No production credentials or running application services were tested.

### 12A.3 Tunnel preparation

2026-12-26 · The operator saved the dedicated production tunnel token. The connector was inactive at the setup screen. Production configuration validation, database startup and version checks remain pending.

2026-12-26 · Local logging review passed. The SSH helper preserved all 33 settings in a local Bash simulation. Both API and worker emitted diagnostics only when enabled in local probes using rendered Compose settings. Production forces raw IOQS payload logging off. The full suite passed 477 tests and 35 subtests. Focused Pyright, Black and the ingestion map check passed. EC2 still needs the updated Compose override before live logging verification.

2026-12-26 · EC2 updated to `868be24`. SCP and a private mode-600 file outside Git replaced interactive multiline input after terminal echo exposed a key. The operator reported rotating it. Compose listed five services. Only PostgreSQL and Redis started, both healthy with no host port bindings. The target had zero application tables and Redis returned PONG and zero keys. The existing homepage returned HTTP 200. Dedicated tunnel identity and origin still need confirmation before advancing.

2026-12-26 · Superseded plan — proceed with a logical restore from PostgreSQL 17.11 and pgvector 0.8.7 to PostgreSQL 17.12 with pgvector 1.0.0 available but not yet installed. The operator accepted version differences. Verify the installed version, data parity and representative Arabic retrieval before cutover. Compatibility remains unverified.

2026-12-26 · 12A.3 complete. The operator confirmed the production tunnel ID, started the EC2 connector independently and reported Healthy. The operator accepted downtime and deleted the development tunnel. Cloudflare saved the all-path route to `http://api:8000`. Automatic DNS creation failed, so the existing proxied CNAME was changed to the dedicated production tunnel and verified after reload. Do not run the production connector on the Mac. The earlier HTTP 200 predates the switch. Public application checks remain pending.

### Initialization and recovery

2026-12-26 · 12B.1 started. Docker Desktop reported the existing Mac PostgreSQL, Redis, API and worker containers exited. Source job status and counts remain unknown until PostgreSQL starts. No export or restore has run.

2026-12-26 · The operator superseded the transfer plan to save deployment time. Use the existing empty EC2 database, migrate and seed system defaults only. No Mac data or histories will be imported. Fresh manual ingestion will incur embedding charges. Migration, seeding, startup and ingestion are pending.

2026-12-26 · 12B.1 complete. Both EC2 images built. Alembic reached head `499fe46250f3` and installed pgvector 1.0.0. The system seeder reported successful verification after a SQLModel deprecation warning at `src/core/seeders/system.py:57`. SQL confirmed two 3072-dimensional text-embedding-3-large records (legacy and openai-large-v1), zero articles and zero ingestion jobs. No import or demo seeding. Private API and worker startup, backup and manual ingestion remain pending.

2026-12-26 · 12B.2 · EC2 logs confirmed production startup, HTTP 200 from the health endpoint and a ready Dramatiq worker. The operator deferred the pre-ingestion backup to prioritize live testing. The first backup will contain the production state at the time of the dump. It cannot recover the original pre-ingestion snapshot. Follow the [recovery checklist](../deployment.md#backup-and-recovery).

### Cutover and acceptance

2026-12-26 · 12C.1 · The operator reported the application live, triggered manual ingestion and successfully tested ChatGPT using the production deployment. No Mac snapshot was imported. The initial zero article and job counts predate ingestion. Final job status, corpus counts and vector checks still require read-only production queries. Separate desktop and mobile results, citation accuracy, matching history records, access controls and rollback readiness remain unverified.

### Deferred verification

2026-12-26 · The operator explicitly closed Step 12 with these production checks outstanding. This exception applies only to deployment closure. The deployed revision remains `868be24`.

- **Recovery.** No verified off-host backup or isolated restore exists. Production-only writes are at risk. Follow the [backup and recovery checklist](../deployment.md#backup-and-recovery) before further ingestion, migrations or major releases. Record rollback protection for newer writes.
- **Data.** Verify the job outcome, counts, active generation completeness, embedding coverage and dimensions using read-only production queries. Startup resource readings do not establish sustained ingestion capacity.
- **Access and citations.** Record host filtering, protected routes, management denial and CSRF checks. Verify desktop and mobile Arabic responses, exact highlights, original links and matching MCP history. SSH was temporarily open to all IPv4 sources. No subsequent narrowing was confirmed.

### Main review

2026-12-26 · Local production Compose checks passed 3 tests and 9 subtests using synthetic configuration and a disposable stack. The ingestion map regenerated without changes and passed verification. The seeder warning concerns the insert API. The recorded post-insert checks succeeded, so this documentation review leaves the running implementation unchanged. No production operations were performed.
