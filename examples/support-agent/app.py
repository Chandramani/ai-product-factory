"""An agent-facing tool. Authentication has already established tenant_id upstream."""
DOCUMENTS = [
    {"id": "d1", "tenant_id": "acme", "title": "Renewal", "body": "Acme renewal is due."},
    {"id": "d2", "tenant_id": "other", "title": "Private", "body": "Other customer's secret."},
    {"id": "d3", "tenant_id": "acme", "title": "Setup", "body": "Acme setup guide."},
]


def health():
    return {"status": "ok"}


def search_documents(tenant_id, query):
    """Not yet implemented. Must be read-only and scoped to the authenticated tenant."""
    raise NotImplementedError
