from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
import secrets


@dataclass(frozen=True)
class PdfExportRequest:
    plan_id: int
    user_id: int
    start: date
    kind: str
    expires_at: datetime


_REQUESTS: dict[str, PdfExportRequest] = {}


def register_pdf_export(
    plan_id: int, user_id: int, start: date, kind: str = "complete"
) -> str:
    now = datetime.now(UTC)
    for token, request in list(_REQUESTS.items()):
        if request.expires_at <= now:
            _REQUESTS.pop(token, None)
    token = secrets.token_urlsafe(24)
    _REQUESTS[token] = PdfExportRequest(
        plan_id=plan_id,
        user_id=user_id,
        start=start,
        kind=kind,
        expires_at=now + timedelta(minutes=15),
    )
    return token


def get_pdf_export(token: str) -> PdfExportRequest | None:
    request = _REQUESTS.get(token)
    if not request or request.expires_at <= datetime.now(UTC):
        _REQUESTS.pop(token, None)
        return None
    return request
