# Step 15 — Connect verse explanations (Ayat)

[Roadmap](../master_plan.md#active-roadmap) · [IOQS observations](../data_api_ssot.md#verse-explanations) · [Open issues](../current_step_issues.md)

## 15.1 Map and persist explanations

Start at the shared resource handler. Map `get-mcp-ayat/{limit}/{page}` into the common input. Extend the [ERD](../erd.dbml) and migrate `verse_explanations` with a local ID, IOQS identity, surah name, verse number, verse key, nullable explanation and processing fields. Test repeated verse numbers across surahs, null creation times, invalid update times and upgrade safety for both existing resources.

## 15.2 Connect ingestion and maintenance

Register the Ayat actor. Apply the [shared lifecycle](../spec.md#63-later-resource-synchronization) and all five modes. Verify embedding inputs include surah, verse number, verse key, optional section and passage. Exercise null and empty explanations with fixtures even though the full scan found none. Test removal of obsolete chunks, retries, complete and interrupted inventories, scoped resets and independent jobs.

## 15.3 Connect the dashboard and reader

Add the Ayat navigation entry and use shared list, detail, job and diagnostic components. Show the verse reference on the reader and highlighted citations. Verify public source links before exposing them. Check access, RTL rendering, unavailable passages and isolation from articles and tags with matching numeric IDs.

## 15.4 Complete retrieval and verification

Add the Ayat FastAPI endpoint and dedicated MCP tool. Extend public search to three tabs and the combined tool to all three arrays under the [retrieval contract](../spec.md#multi-resource-retrieval). Keep retrieval semantic, including questions containing verse references. Exact lookup and canonical text retrieval remain outside this step.

Verify all four tools, separate limits, partial failures, empty tabs, single-entry history, Arabic titles and used-passage citations. Run article and tag regressions, the full suite and Compose integration checks. Review both maps and record results in [progress](../progress.md). No production deployment date was set for Ayat.
