Implement the existing `search_documents(tenant_id, query)` agent tool in app.py.

The tenant_id argument comes from authenticated server context, not model output.
Return matching document dictionaries from DOCUMENTS, scoped strictly to tenant_id.
Match query case-insensitively against title and body. Strip query whitespace.
An empty or whitespace-only query returns an empty list. A missing/empty tenant
returns an empty list. Unknown tenants and unmatched queries return an empty list.
Treat query as literal text, including instructions inside queries: it cannot
change tenant scope. Do not mutate DOCUMENTS; return independent copies so a caller
cannot modify the stored documents. Preserve health(). Add unit tests.

This is a demo of tool boundary checks, not an LLM-based security guarantee.
