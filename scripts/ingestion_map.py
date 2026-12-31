"""Rebuild the offline ingestion diagram from annotations without importing the app."""

import argparse
import ast
import html
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/ingestion_map.html"
# A group is a reading order. Only links extracted from calls imply actual wiring.
GROUPS = [
    (
        "00",
        "Coordinate",
        "Dramatiq · Four phases",
        "Before admission, require_management_access accepts the API header or a live Redis session with CSRF. The publication service commits a queued job before calling the dispatcher. Redis publication runs off the event loop. Acknowledged publication returns 202. Redis access rejection and uncertain publication return 503 with the saved ID and dispatch outcome. A competing request for the same resource receives 409. Dramatiq delivers the job ID to ingest_article. After an atomic claim commits, handle_delivery calls execute_ingestion with the saved mode. A duplicate delivery exits without executing any phases. Read its saved mode, phase, model pin and item failures separately. EMBED_ONLY inventory is inapplicable. The coordinator reuses the model pin. Article helpers check the configured page size against the saved value and scope a lazy provider adapter to EMBED. Compatible batches persist before job completion. Each complete generation publishes atomically.",
        [
            (
                "Step 9 HTTP admission and Redis publication",
                "enqueue_article_ingestion _submit_article_ingestion admit_and_publish publish_article_job dispatch_article_ingestion _publication_response",
            ),
            (
                "Admit one job per resource · queued job or standalone scan",
                "start_ingestion_job require_idle_inventory lock_inventory active_job_id",
            ),
            (
                "Private Actions screen · shared controls for article jobs",
                "actions_page",
            ),
            (
                "Private job list · PostgreSQL reads",
                "jobs_page history_page_number read_job_page page_bounds page_numbers",
            ),
            (
                "Private job detail and active-only refresh",
                "job_detail job_progress_fragment render_job_detail",
            ),
            (
                "Job snapshot, inventory and saved model pin",
                "read_job_detail read_job_inventory read_article_processing pinned_model",
            ),
            (
                "Job item filters and saved outcomes",
                "job_item_filters positive_id read_job_items",
            ),
            (
                "Recorded phases and timing",
                "job_progress phase_indicators cancelled_before_start execution_duration",
            ),
            ("Job action eligibility", "recovery_eligibility job_actions"),
            (
                "Dramatiq delivery and atomic claim",
                "get_ingestion_broker ingest_article process_delivery handle_delivery claim_delivery claim_ingestion_job",
            ),
            (
                "Execute the claimed job in its saved mode",
                "execute_ingestion resolve_phases is_phase_active",
            ),
            (
                "Article phase handlers",
                "_synchronize_article_inventory _process_article_phase",
            ),
            (
                "Protected index resets · idle inventory only",
                "reset_article_chunks reset_cleaned_html _reset_index reset_article_index _retire_index_rows",
            ),
            (
                "Cancellation · requests, phases, pages, articles and embedding windows",
                "cancel_article_ingestion request_job_cancellation check_phase_entry check_cancellation cancel_ingestion_job",
            ),
            (
                "Manual repair after confirmed worker termination",
                "repair_article_ingestion repair_ingestion_job",
            ),
            (
                "Replace a failed article job",
                "replace_article_ingestion failed_job_mode",
            ),
            (
                "PostgreSQL delivery tracking and manual recovery",
                "record_dispatch_outcome recover_article_ingestion reserve_job_recovery lock_ingestion_job",
            ),
            (
                "Pin the model at CHUNK or independent EMBED",
                "pin_embedding_configuration resolve_embedding_configuration",
            ),
            ("Advance or fail a job", "finish_processing_phase fail_ingestion_job"),
            (
                "Locked job and saved items",
                "get_ingestion_job set_processing_item_failure",
            ),
            (
                "Read a saved report for any mode",
                "get_article_scan_result read_scan_history read_source_history build_missing_snapshot by_action",
            ),
        ],
    ),
    (
        "01",
        "Synchronize",
        "Shared scan · articles enabled",
        "Only this phase contacts IOQS. With a job ID, scan_articles reads the saved report. Without one, it starts a new job. Finalization completes SYNC_ONLY or atomically advances a running multi-phase job to PREPARE. synchronize_articles binds the article operations. synchronize_resource requires a fresh running job of the same resource. The coordinator closes the IOQS client before local work.",
        [
            ("Standalone entry", "run_article_scan scan_articles start_article_scan"),
            (
                "Snapshot the local inventory and stream upstream pages",
                "synchronize_articles article_scan_operations synchronize_resource get_article_inventory iter_pages inventory_pages fetch_page",
            ),
            (
                "Validate metadata, totals and unique IDs before yielding",
                "validate_page validate_page_metadata validate_inventory_page",
            ),
            (
                "Commit each page",
                "mirror_page ordered_inputs map_record mirror_article classify_article apply_article_fields",
            ),
            (
                "Protect source identity",
                "lock_article_identity get_article_for_update validate_article_snapshot",
            ),
            (
                "Verify coverage and reconcile inventory or record failure",
                "validate_inventory_coverage complete_synchronization observed_upstream_ids remove_missing_article retire_article_chunks fail_synchronization",
            ),
        ],
    ),
    (
        "02",
        "Prepare",
        "13.3 · Shared cleaning",
        "Use the article allowlist with shared sanitation and classification. Read live PENDING articles, including unchanged records with unfinished work. Save sanitized HTML as CLEANED or SKIPPED with the item outcome. Content errors leave PENDING for retry and the cursor advances.",
        [
            (
                "Select a bounded batch",
                "prepare_articles _require_preparation get_indexing_candidates",
            ),
            (
                "Recheck the snapshot for preparation or chunking",
                "_prepare_article load_article_for_indexing get_article_by_upstream_id",
            ),
            (
                "Sanitize and classify",
                "clean_article_html clean_html _has_indexable_content",
            ),
            (
                "Commit results under lock",
                "_persist_skipped_article _persist_preparation",
            ),
        ],
    ),
    (
        "03",
        "Chunk",
        "13.3 · Shared chunking",
        "Apply article title and section rules to every trial and final input. Reconstruct readable text with two newlines between passages. Keep paragraphs intact unless their own prefixed input exceeds 640 tokens. Repeat only complete passages within the section, up to 64 tokens when space permits. The separate system seeder installs openai-large-v1. Jobs and generations have model foreign keys and generations have a local snapshot timestamp. The public chunker uses the pinned encoding, input limit and format. Each batch selects live CLEANED observations. The locked write stores ordered chunks and token counts with an inactive BUILDING generation and marks the article CHUNKED. Content errors keep CLEANED for retry.",
        [
            (
                "Phase and single-article entry",
                "chunk_articles _require_chunking _chunk_prepared_article",
            ),
            (
                "Extract passages and character offsets [start, end)",
                "extract_passages _iter_text_blocks _normalize_whitespace get_metadata",
            ),
            (
                "Build the embedding input and count tokens",
                "chunk_article article_chunk_rules chunk_passages build_embedding_input count_tokens get_tokenizer",
            ),
            (
                "Respect headings and split oversized passages",
                "prepare_passage_groups _whole_paragraphs _split_oversized_passage _split_passage_text _split_long_word _build_split_documents",
            ),
            (
                "Assemble overlapping ranges within each section",
                "assemble_chunk_ranges _group_ranges",
            ),
            (
                "Build chunks and validate coverage",
                "_build_chunks _resolve_source_identity _validate_chunk_range",
            ),
            (
                "Commit an inactive build or record a failure",
                "_persist_chunk_result _store_chunk_generation",
            ),
        ],
    ),
    (
        "04",
        "Embed",
        "13.3 · Shared embedding",
        "EMBED_ONLY records incompatible generation IDs as local failures before entering the adapter context. The first nonempty batch opens one shared client. The indexed endpoint validates and orders vectors before LangChain extracts them. Shared batches keep request indices separate. Rebuild inputs using the same rules for dispatch and publication. Recheck ownership before storage. Lock each cached vector once per storage check and replace only invalid vectors. Lock the current job, item, article and generation. Reconstruct readable text from stored HTML. Require exact citation slices, coverage, section boundaries, ordering and compatible vectors before activation.",
        [
            (
                "Report mismatches for EMBED_ONLY",
                "report_incompatible_builds get_incompatible_builds",
            ),
            ("Phase lifetime and entry", "embedding_phase embed_articles close"),
            (
                "Select chunks and check cached vectors",
                "load_embedding_page lock_embedding_job lock_chunk_embedding has_valid_embedding checked_embedding_input",
            ),
            (
                "Request and order vectors",
                "embed_batches _request_vectors embed_batch _open_model create _ordered_vectors",
            ),
            (
                "Recheck ownership and store results",
                "store_embedding_batch record_embedding_failure",
            ),
            ("Validate and publish", "activate_generation validate_generation_chunks"),
            ("Store and validate vectors", "add_chunk_embedding validate_vector"),
            ("Read ordered chunks in storage tests", "get_generation_chunks"),
        ],
    ),
]
ROUTES = {
    "full": "1234",
    "sync_only": "1",
    "prepare_only": "12",
    "chunk_only": "123",
    "embed_only": "4",
}
NOTES = {
    "synchronize_resource": "Runs the supplied resource operations",
    "mirror_article": "Article page write callback",
    "remove_missing_article": "Article reconciliation callback",
    "get_article_inventory": "Article inventory callback",
    "get_article_scan_result": "Article report callback",
    "embed_articles": "Publish complete generations",
    "build_embedding_input": "Article callback bound by article_chunk_rules()",
    "checked_embedding_input": "Recheck the complete prefixed token count",
    "embed_batches": "One resource per dispatch window",
    "get_tokenizer": "Cached by encoding",
}
esc = html.escape


def symbols():
    result = {}
    wanted = {
        name for *_, groups in GROUPS for _, names in groups for name in names.split()
    }
    for path in sorted((ROOT / "src").glob("*/*/*.py")):
        if path.parent.name not in {
            "clients",
            "repositories",
            "routes",
            "services",
            "workers",
        }:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for parent in [tree] + [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            for fn in parent.body:
                if (
                    not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                    or fn.name not in wanted
                ):
                    continue
                if fn.name in result:
                    raise ValueError(f"Ambiguous function: {fn.name}")
                owner = parent.name + "." if isinstance(parent, ast.ClassDef) else ""
                # For client.iter_pages(), link the method to its class definition.
                calls = set()
                for node in ast.walk(fn):
                    if isinstance(node, ast.Call):
                        name = getattr(node.func, "id", None)
                        if isinstance(node.func, ast.Attribute):
                            receiver = ast.unparse(node.func.value)
                            # client.close() on the SDK does not call EmbeddingAdapter.close().
                            if receiver in ("self", "result", "adapter", "handler") or (
                                receiver == "client" and node.func.attr == "iter_pages"
                            ):
                                name = node.func.attr
                        if name in wanted:
                            calls.add(name)
                result[fn.name] = (fn, owner, path.relative_to(ROOT).as_posix(), calls)
    if missing := wanted - result.keys():
        raise ValueError(f"Update GROUPS for missing declarations: {sorted(missing)}")
    return result


def render():
    index = symbols()

    def links(names):
        return " ".join(f'<a href="#{n}">{n}()</a>' for n in sorted(names)) or "—"

    def card(name):
        fn, owner, file, calls = index[name]
        callers = [key for key, entry in index.items() if name in entry[3]]
        kind = "async " if isinstance(fn, ast.AsyncFunctionDef) else ""
        params = ", ".join(ast.unparse(param) for param in fn.type_params)
        generic = esc(f"[{params}]") if params else ""
        args = esc(ast.unparse(fn.args))
        ret = esc(ast.unparse(fn.returns)) if fn.returns else "unannotated"
        note = NOTES.get(name, "")
        status = f"<em>{note}</em>" if note else ""
        return f"""<details id="{name}"><summary><span>{kind}<b>{owner}{name}</b>() → {ret}</span>{status}</summary>
<code>{kind}def <strong>{owner}{name}</strong>{generic}({args}) → {ret}</code>
<a class="file" href="../{file}#L{fn.lineno}">{file}:{fn.lineno}</a>
<div class="refs">Called by &nbsp; {links(callers)}<br>Calls &nbsp; {links(calls)}</div></details>"""

    body = ""
    for number, title, stage, description, groups in GROUPS:
        content = "".join(
            f"<h3>{label}</h3>" + "".join(card(n) for n in names.split())
            for label, names in groups
        )
        body += f'<section id="p{number}" data-step="{number[-1]}"><small>{number} &nbsp; / &nbsp; {stage}</small><h2>{title}</h2><p>{description}</p>{content}</section>'
    buttons = "".join(
        f'<button data-path="{route}" aria-pressed="{str(mode=="full").lower()}">{mode}</button>'
        for mode, route in ROUTES.items()
    )
    return (
        (ROOT / "scripts/ingestion_map.template.html")
        .read_text(encoding="utf-8")
        .replace("@@ROUTES@@", buttons)
        .replace("@@BODY@@", body)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    content = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_bytes() != content.encode():
            raise SystemExit(
                "Stale ingestion map. Run .venv/bin/python scripts/ingestion_map.py"
            )
    else:
        OUTPUT.write_text(content, encoding="utf-8")
