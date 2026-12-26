# Step 12 — AWS EC2 deployment

[Specification](step_12_spec.md) · [Master plan](../master_plan.md#12-prepare-production-and-deploy-to-aws-ec2) · [Progress](progress.md) · [Open issues](../current_step_issues.md)

**Complete · 2026-12-26.** The operator accepted startup and cutover with the [listed checks deferred](progress.md#deferred-verification). The criteria below describe the planned checks.

Start from the [accepted Step 11 integration](../step_11/progress.md#private-testing). Follow the [operator workflow](step_12_spec.md#operator-workflow) throughout. Pause after each batch for review. Keep the permanent hostname unchanged and use «ما الفرق بين منه وفيه؟» to compare ranked evidence before and after cutover.

## Part A — Prepare the release and host

### 12A.1 Production Compose and release checks

**Complete · 2026-12-26** · [Verification](progress.md#12a1-local-checks)

Start with [compose.yaml](../../compose.yaml) and the [application image](../../docker/Dockerfile.app). Prepare production configuration and the local command guide. Test with disposable services and synthetic credentials. Verify that only development publishes the API port.

**Pass when** — Validate configuration, missing-variable failures, internal tunnel routing, persistent volumes and absence of published ports. Verify the amd64 build, frontend assets, application startup and relevant regressions. Identify the tested GitHub revision before provisioning.

### 12A.2 EC2 and operator access

**Complete · 2026-12-26** · [Verification](progress.md#12a2-console-preparation)

Guide the operator through the Stockholm console using the [host settings](step_12_spec.md#host-and-storage). Check the security group, Elastic IP, key access and storage. Install Docker Compose and pull the tested public revision over HTTPS.

**Pass when** — Confirm the selected instance, encrypted disk, SSH key authentication, inbound rules, Compose availability and exact Git revision. Confirm the operator can load runtime variables without sharing their values.

### 12A.3 Production tunnel and data services

Prepare the dedicated tunnel and its internal API destination. Start PostgreSQL and fresh Redis on EC2. The operator accepted an early DNS switch with the connector running and the API and worker stopped.

**Pass when** — Confirm the dedicated tunnel is healthy and DNS points to it, the production target is empty, the available database versions are recorded, and neither data service exposes a host port.

## Part B — Initialize and verify production

### 12B.1 Fresh production database

Follow the [initialization plan](step_12_spec.md#fresh-production-database). Build both images, migrate the verified empty target and run only the system seeder.

**Pass when** — Confirm Alembic head, installed pgvector, two default embedding models and zero articles and ingestion jobs.

### 12B.2 Startup and recovery rehearsal

Verify the seeded database. Stop the connector before private API and worker startup. Check empty retrieval, then back up before the operator triggers ingestion. After ingestion verify the job, corpus, embeddings and Arabic citations. Make a manual backup, transfer it to the Mac and restore a copy in isolation.

**Pass when** — Verify health, worker availability, MCP discovery and invocation, asset delivery, backup integrity and restored data. Document rollback, including how to protect writes after cutover. Verify the production route is configured for activation.

## Part C — Cutover and acceptance

### 12C.1 Permanent hostname and release acceptance

Restart the production connector and verify the hostname already points to EC2. Repeat public, private and ChatGPT checks through the actual hostname. Record redacted evidence in [progress](progress.md).

**Pass when** — Verify encrypted access, host filtering, anonymous search and passage reads, authenticated dashboards, unauthorized management denial, CSRF enforcement and disabled development routes. Confirm desktop and mobile Arabic answers, highlighted passages, original article links and one private history entry per valid MCP call. Check for development URLs. Finish the release and rollback guide, secure temporary archives and record outstanding checks.
