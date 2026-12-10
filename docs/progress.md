# Articles RAG Progress

Track the [approved master plan](master_plan.md). Record completion dates as YYYY-MM-DD and link to test results or other verification where available. Use the notes below for divergences and decisions.

| Step | Phase | Work | Status | Completed | Verification or blocker |
| ---: | ---: | --- | --- | --- | --- |
| 1 | 1 | Implement the project runtime | In progress | — | Runtime handoff prepared. Awaiting manual application. |
| 2 | 1 | Test the project runtime | Pending | — | — |
| 3 | 1 | Implement async persistence and the article schema | Pending | — | — |
| 4 | 1 | Test migrations and storage | Pending | — | — |
| 5 | 2 | Implement the IOQS client and article mirroring | Pending | — | — |
| 6 | 2 | Test the IOQS client and mirroring | Pending | — | — |
| 7 | 2 | Implement cleaning, chunking, and indexing | Pending | — | — |
| 8 | 2 | Test cleaning, chunking, and indexing | Pending | — | — |
| 9 | 3 | Implement durable jobs and the local trigger | Pending | — | — |
| 10 | 3 | Test workers, recovery, and the local trigger | Pending | — | — |
| 11 | 4 | Implement the stateless article retrieval service | Pending | — | — |
| 12 | 4 | Test article retrieval and traceability | Pending | — | — |
| 13 | 4 | Implement the FastAPI retrieval and article citation endpoints | Pending | — | — |
| 14 | 4 | Test the FastAPI endpoints | Pending | — | — |
| 15 | 5 | Implement the MCP context tool | Pending | — | — |
| 16 | 5 | Test MCP and verify ChatGPT integration | Pending | — | — |
| 17 | 6 | Implement the production scan schedule | Pending | — | — |
| 18 | 6 | Test scheduling | Pending | — | — |
| 19 | 7 | Implement the selected retrieval improvement | Pending | — | — |
| 20 | 7 | Test the retrieval improvement | Pending | — | — |

## Notes

For each divergence or new decision, record the date, step number, what changed, why, and which later steps or specification requirements it affects.

- 2026-12-08, Step 1. The handoff replaces the workstation dependency export with direct runtime dependencies so the same manifest installs on macOS and in Linux containers. The proposed `/health` route checks API liveness. Step 2 will check service startup separately, and Step 3 will enable the `vector` extension through migrations.
