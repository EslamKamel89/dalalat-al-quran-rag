# Step 14 — Connect tags and release Steps 13–14

[Roadmap](../master_plan.md#active-roadmap) · [IOQS observations](../data_api_ssot.md#tags) · [Open issues](../current_step_issues.md)

## 14.1 Map and persist tags

Start at the Step 13 handler boundary. Map `get-mcp-tags/{limit}/{page}` into the common input. Extend the [ERD](../erd.dbml) and add a reviewed migration for `tags`. Preserve the whole name and nullable description. Rehearse an upgrade with existing articles, vectors, jobs and history. Verify no existing records or URLs change.

## 14.2 Connect ingestion and maintenance

Register the tag actor and route all five modes through the [shared scanner](../spec.md#63-later-resource-synchronization). Use the whole tag name in every embedding input. Test gaps in IDs, null creation times, invalid update times, null and empty descriptions, content becoming empty, skipped records acquiring content, timestamp cutoffs, deletion safeguards and retries. Verify equal article and tag IDs remain independent.

## 14.3 Connect the dashboard and reader

Add the Tags navigation entry, list, detail, job and reset controls using shared components. Provide the public tag reader and exact passage links. Verify the original public URL pattern before showing an external link. Check safe previews, unauthorized access, confirmation, overlapping IDs, deleted passages and article navigation.

## 14.4 Connect search, FastAPI, history and MCP

Follow the [retrieval contract](../spec.md#multi-resource-retrieval). Add the tag endpoint, tag tool and combined tool. Search articles and tags in one submission with separate tabs and independent limits. Verify one history entry, tab switching without another query, partial failures in both directions, empty results, separate combined-tool limits and exact citations. Regression-test the article endpoint and tool. Verify access to historical single-resource searches.

## 14.5 Verify and deploy to EC2

After tag functionality passes locally, run the full regression suite and Compose integration checks. Rehearse the upgrade, update operating commands and review the [deployment runbook](../deployment.md). Release Steps 13 and 14 together using the manual deployment workflow. Back up production, preserve PostgreSQL data and use reviewed migrations. Leave ingestion under operator control.

Verify existing article URLs and retrieval, protected routes, tag ingestion and search, direct MCP discovery, Arabic answers and links to used passages on the permanent host. Confirm one history entry per request and check isolation of jobs and resets on disposable data. Record release evidence and outstanding findings before closing the step.
