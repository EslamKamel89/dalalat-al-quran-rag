Step 13 audio review plan

Use the walk-unstaged speaking style for one lesson at a time. Aim for six to eight minutes. Cover checkpoints 13.1 through 13.5, including staged, unstaged and untracked production code since f285d7d. Teach the final Python flow once. Keep the review read-only. Exclude tests, documentation, fixtures and generated files.

Speak in short paragraphs without Markdown. Give the file path, function and verified line number so I can follow in VS Code. Read only decisive expressions aloud. Explain what each call returns and where execution resumes. End with one debugging tip and pause.

Follow job 42 throughout. It imports upstream article 64 as local article 17. Generation 73 contains chunk 91.

Lesson one. How does ingestion start?

Begin in src/ingestion/routes/articles.py at enqueue_article_ingestion, line 36. Follow FULL through the inventory lock and commit of job 42. Trace its ID through Redis to ingest_article in src/ingestion/workers/worker.py at line 39. Explain why only one delivery can claim the job. Follow the saved mode into execute_ingestion in src/ingestion/services/ingestion.py at line 75, then trace the first record into the article handler.

Lesson two. When is it safe to update or remove an article?

Start in src/ingestion/services/synchronization.py at synchronize_resource, line 26. Follow one page through validation, mirroring and commit. Compare a complete scan with cancellation after page one. Explain what recovery preserves and why an interrupted scan cannot establish deletion.

Lesson three. How does HTML become a chunk?

Start in src/articles/services/preparation.py at prepare_articles, line 31. Trace one Arabic paragraph through cleaning, passage extraction and token budgeting. Show how the title affects available space and why chunk 91 retains its exact source offsets.

Lesson four. When does a chunk become searchable?

Start in src/articles/services/embedding.py at embed_articles, line 20. Compare a cached vector with a provider request. Follow the write and explain what prevents generation 73 from becoming active if one vector is missing.

Lesson five. How does a question become ranked evidence?

Start in src/retrieval/services/context.py at retrieve_articles, line 23. Follow one question vector through candidate filtering, ranking and selection. Explain how one history entry distinguishes empty results from failure. Compare the article API response with the six MCP passage fields and the instruction to cite only used evidence.

Lesson six. How does a citation highlight the right words?

Start in src/articles/routes/citations.py at chunk_citation, line 77. Check ownership and generation status. Follow highlight_passage in src/public/services/citations.py at line 14 to see how offsets select the right occurrence of a repeated phrase. Contrast the full article reader. Spend the final minute on how shared HTML uses local IDs for dashboard links and upstream IDs for public links.
