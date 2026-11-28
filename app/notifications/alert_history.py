class AlertHistory:
    def __init__(self, repository):
        self.repository = repository

    def entries(self, limit: int = 500) -> list[dict]:
        return self.repository.history(limit)

    def contains(self, kind: str, reference: str) -> bool:
        return self.repository.exists(kind, reference)
