"""
Транспортный слой модуля доставки.
Сборка слоёв, вызов сервиса и перевод исключений в HTTP-статусы.
"""
from anyio import CancelScope
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path
from fastapi.responses import StreamingResponse
import grpc
from app.core.dependencies import get_current_user, require_role
from app.core.config import settings
from app.exceptions import NotFoundError, ForbiddenError, AccessDeniedError
from app.schemas import DeliveryAssign, DeliveryResponse
from app.modules.delivery.grpc_client import DeliveryGrpcClient, log_delivery_statuses
from app.modules.delivery.repository import InMemoryDeliveryRepository
from app.modules.delivery.service import DeliveryService

router = APIRouter()


def get_delivery_service():
    # Тесты используют хранилище в памяти и работают в одном процессе.
    if settings.REPOSITORY == "memory":
        yield DeliveryService(InMemoryDeliveryRepository())
        return

    with grpc.insecure_channel(settings.DELIVERY_GRPC_TARGET) as channel:
        yield DeliveryGrpcClient(channel)


@router.post("/assign", summary="Назначить курьера")
def assign_courier(
    payload: DeliveryAssign,
    background_tasks: BackgroundTasks,
    # Курьера на заказ назначает администратор.
    current_user=Depends(require_role("admin")),
    service: DeliveryGrpcClient | DeliveryService = Depends(get_delivery_service),
):
    try:
        delivery_id = service.assign_courier(
            order_id=payload.order_id,
            courier_id=payload.courier_id,
        )
    except ConnectionError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except TimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e))
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ForbiddenError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if settings.REPOSITORY != "memory":
        background_tasks.add_task(log_delivery_statuses, delivery_id, payload.courier_id)

    return {"status": "success", "delivery_id": delivery_id}


@router.get("/{delivery_id}", response_model=DeliveryResponse, summary="Получить доставку")
def get_delivery(
    delivery_id: int,
    current_user=Depends(get_current_user),
    service: DeliveryGrpcClient | DeliveryService = Depends(get_delivery_service),
):
    try:
        return service.get_delivery(delivery_id, current_user)
    except ConnectionError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except TimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e))
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except (AccessDeniedError, ForbiddenError) as e:
        raise HTTPException(status_code=403, detail=str(e))


@router.get(
    "/{delivery_id}/track",
    summary="Отследить доставку в реальном времени",
    operation_id="track_delivery",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "Поток демонстрационных статусов, по одному на строку",
            "content": {"text/plain": {"schema": {"type": "string"}}},
        },
        401: {"description": "Требуется действующий токен"},
        403: {"description": "Нет доступа к доставке"},
        404: {"description": "Доставка не найдена"},
        502: {"description": "Ошибка сервиса доставки"},
        503: {"description": "Сервис доставки недоступен"},
        504: {"description": "Истёк дедлайн трекинга"},
    },
)
async def track_delivery(
    delivery_id: int = Path(gt=0, le=2147483647, description="ID доставки"),
    current_user=Depends(get_current_user),
):
    """Введи ID доставки и нажми Execute. Первый статус появится сразу, остальные — через 2 и 4 секунды."""
    channel = grpc.aio.insecure_channel(settings.DELIVERY_GRPC_TARGET)
    try:
        stream = DeliveryGrpcClient(channel).track_delivery(delivery_id, current_user.id)
        # Дождаться первого сообщения, чтобы вернуть HTTP-ошибку до начала потока.
        first = await stream.read()
    except grpc.RpcError as error:
        await channel.close()
        code = error.code()
        status, detail = {
            grpc.StatusCode.PERMISSION_DENIED: (403, "Нет доступа к этой доставке"),
            grpc.StatusCode.NOT_FOUND: (404, "Доставка не найдена"),
            grpc.StatusCode.UNAVAILABLE: (503, "Сервис доставки недоступен"),
            grpc.StatusCode.DEADLINE_EXCEEDED: (504, "Истёк дедлайн трекинга"),
        }.get(code, (502, "Ошибка сервиса доставки"))
        raise HTTPException(status, detail) from error
    except BaseException:
        with CancelScope(shield=True):
            await channel.close()
        raise

    async def statuses():
        try:
            message = first
            while message is not grpc.aio.EOF:
                yield f"{message.status}\n"
                message = await stream.read()
        except grpc.RpcError as error:
            yield f"Ошибка потока доставки ({error.code().name})\n"
        finally:
            with CancelScope(shield=True):
                await channel.close()

    return StreamingResponse(statuses(), media_type="text/plain", headers={"Cache-Control": "no-store"})


@router.patch("/{delivery_id}/complete", summary="Завершить доставку")
def complete_delivery(
    delivery_id: int,
    current_user=Depends(require_role("courier")),
    service: DeliveryGrpcClient | DeliveryService = Depends(get_delivery_service),
):
    try:
        service.complete_delivery(delivery_id, current_user)
    except ConnectionError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except TimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e))
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except (AccessDeniedError, ForbiddenError) as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {"status": "success"}
