"""
Транспортный слой модуля заказов.
Принимает HTTP-запрос, проверяет токен и роль, делает техническую проверку,
собирает слои, вызывает сервис и переводит исключения в HTTP-статусы.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.dependencies import get_current_user, require_role
from app.database import get_db
from app.exceptions import NotFoundError, AccessDeniedError
from app.schemas import OrderCreate, OrderResponse
from app.modules.orders.repository import get_order_repository
from app.modules.orders.service import OrderService

router = APIRouter()


@router.post("/create", summary="Создать заказ")
def create_order(
    payload: OrderCreate,
    # Заказ может сделать только студент (повар и курьер - нет).
    current_user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """Принять запрос студента на создание ещё неоплаченного заказа.

    Проверка роли выполняется Depends(require_role). Сервис получает user_id
    из JWT, создаёт processing и возвращает ID для следующего запроса оплаты.
    """
    # Техническая валидация параметров запроса.
    if payload.quantity <= 0:
        raise HTTPException(
            status_code=400,
            detail="Количество должно быть больше нуля",
        )

    # Сборка слоёв: репозиторий передаётся в сервис.
    service = OrderService(get_order_repository(db))

    # Сам сценарий выполняет сервис, роутер только переводит ошибки в HTTP.
    try:
        order_id = service.create_order(
            # user_id берём из токена, а не из тела запроса.
            user_id=current_user.id,
            item_id=payload.item_id,
            quantity=payload.quantity,
        )
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {"status": "success", "order_id": order_id}


@router.get("/kitchen/orders", response_model=list[OrderResponse], summary="Показать заказы кухни")
def kitchen_orders(
    current_user=Depends(require_role("cook")),
    db: Session = Depends(get_db),
):
    """Показать повару оплаченные заказы; чтение само не обрабатывает события."""
    service = OrderService(get_order_repository(db))
    return service.get_kitchen_orders()


@router.post("/{order_id}/cancel", summary="Отменить заказ")
def cancel_order(
    order_id: int,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Отменить собственный неоплаченный заказ через бизнес-сервис.

    Исключения сервиса переводятся в HTTP-ответы: 404 — нет заказа,
    403 — чужой заказ, 400 — недопустимое состояние.
    """
    service = OrderService(get_order_repository(db))
    try:
        service.cancel_order(order_id, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except AccessDeniedError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"status": "success"}


@router.post("/{order_id}/pay", response_model=OrderResponse, summary="Оплатить заказ")
def pay_order(
    order_id: int,
    current_user=Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """Оплатить свой заказ: списать баланс, сохранить paid и событие в outbox.

    Успешный ответ подтверждает транзакцию PostgreSQL. Обработку кухни и
    доставки показывают их логи: она запускается через RabbitMQ после оплаты.
    """
    service = OrderService(get_order_repository(db))
    try:
        return service.pay_order(order_id, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except AccessDeniedError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
