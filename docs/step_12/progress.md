# Step 12 progress

[Specification](step_12_spec.md) · [Checkpoints](checkpoints.md) · [Open issues](../current_step_issues.md)

**In progress.** 12A.1 and 12A.2 are complete. Production tunnel preparation has started.

| Checkpoint | Status | Evidence |
| --- | --- | --- |
| [12A.1 Production Compose and release checks](checkpoints.md#12a1-production-compose-and-release-checks) | Complete | [Local checks](#12a1-local-checks) |
| [12A.2 EC2 and operator access](checkpoints.md#12a2-ec2-and-operator-access) | Complete | [Console preparation](#12a2-console-preparation) |
| [12A.3 Production tunnel and data services](checkpoints.md#12a3-production-tunnel-and-data-services) | In progress | [Tunnel preparation](#12a3-tunnel-preparation) |
| [12B.1 One-time PostgreSQL transfer](checkpoints.md#12b1-one-time-postgresql-transfer) | Pending | — |
| [12B.2 Startup and recovery rehearsal](checkpoints.md#12b2-startup-and-recovery-rehearsal) | Pending | — |
| [12C.1 Permanent hostname and release acceptance](checkpoints.md#12c1-permanent-hostname-and-release-acceptance) | Pending | — |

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

### Transfer and recovery

Record snapshot time, schema revision, source and restored counts, model and vector checks, checksum agreement and isolated restore results. Keep private questions and credentials out of the log.

### Cutover and acceptance

Record the hostname switch, public and protected access results, desktop and mobile ChatGPT checks, passage accuracy, history verification and rollback readiness.
