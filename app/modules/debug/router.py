"""Контролируемая ошибка для проверки 5xx, Sentry и расследования."""

from fastapi import APIRouter, Depends, Request
from app.core.dependencies import require_role

router = APIRouter()


@router.get("/debug/error", summary="Вызвать учебную ошибку 500 для наблюдения")
def demonstration_error(request: Request, user=Depends(require_role("admin"))):
    """Только администратор и только подключённый при DEBUG маршрут вызывает ошибку."""
    from app.core.tracing import trace_fields

    request.scope["state"].update(trace_fields())
    request.state.user_id = user.id
    raise RuntimeError("Учебная ошибка observability: проверка Sentry и метрики 5xx")
