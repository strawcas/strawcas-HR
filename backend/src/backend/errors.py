class Problem(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail


def missing() -> Problem:
    return Problem(404, "Record not found.")


def conflict(detail: str) -> Problem:
    return Problem(409, detail)
