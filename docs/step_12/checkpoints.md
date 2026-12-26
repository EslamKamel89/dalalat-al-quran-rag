# Step 12 — AWS EC2 deployment

[Specification](step_12_spec.md) · [Master plan](../master_plan.md#12-prepare-production-and-deploy-to-aws-ec2) · [Progress](progress.md) · [Open issues](../current_step_issues.md)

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

Prepare the dedicated tunnel and its internal API destination. Leave the public hostname on the existing tunnel. Start only PostgreSQL and fresh Redis on EC2.

**Pass when** — Confirm the current service remains reachable, the production target is empty, PostgreSQL and pgvector versions match the source, and neither data service exposes a host port.

## Part B — Transfer and verify data

### 12B.1 One-time PostgreSQL transfer

Start with the [source checks](step_12_spec.md#one-time-data-transfer). Check worker availability separately from job records. Drain ingestion, capture the baseline, export the full verified snapshot, transfer it by SCP and restore it into the confirmed empty target.

**Pass when** — Verify checksums, restore success, revision, counts including both histories, generation ownership, active chunks, embedding settings and vector dimensions before new searches. Preserve the local source and confirm no re-embedding occurred.

### 12B.2 Startup and recovery rehearsal

Apply outstanding migrations and run the system seeder. Start the API and worker privately. Compare the sample Arabic evidence, ranks and citation paths. Make a manual backup, transfer it to the Mac and restore a copy in isolation.

**Pass when** — Verify health, worker availability, MCP discovery and invocation, asset delivery, backup integrity and restored data. Document rollback, including how to protect writes after cutover. Confirm the existing public route is still available.

## Part C — Cutover and acceptance

### 12C.1 Permanent hostname and release acceptance

Start the production connector and switch the permanent hostname to EC2. Repeat public, private and ChatGPT checks through the actual hostname. Record redacted evidence in [progress](progress.md).

**Pass when** — Verify encrypted access, host filtering, anonymous search and passage reads, authenticated dashboards, unauthorized management denial, CSRF enforcement and disabled development routes. Confirm desktop and mobile Arabic answers, highlighted passages, original article links and one private history entry per valid MCP call. Check for development URLs. Finish the release and rollback guide, secure temporary archives and resolve open issues before closing Step 12.
