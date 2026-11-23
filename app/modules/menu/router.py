"""
Транспортный слой модуля меню.
Техническая валидация, сборка слоёв и перевод исключений в HTTP-статусы.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.dependencies import require_role
from app.database import get_db
from app.exceptions import NotFoundError
from app.schemas import CategoryCreate, CategoryCreated, MenuItemCreate, MenuItemUpdate
from app.modules.menu.repository import get_menu_repository
from app.modules.menu.service import MenuService

router = APIRouter()


@router.get("/items", summary="Показать меню")
def get_menu_items(db: Session = Depends(get_db)):
    # Меню не секрет: смотреть его можно без токена.
    service = MenuService(get_menu_repository(db))
    return service.get_menu()


@router.get("/items/{item_id}", summary="Показать блюдо")
def get_menu_item(item_id: int, db: Session = Depends(get_db)):
    service = MenuService(get_menu_repository(db))
    try:
        return service.get_item(item_id)
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/categories/{category_id}", summary="Показать блюда категории")
def get_menu_category(category_id: int, db: Session = Depends(get_db)):
    # Категория с блюдами, тоже без токена.
    service = MenuService(get_menu_repository(db))
    try:
        return service.get_category(category_id)
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/categories", status_code=201, response_model=CategoryCreated,
             summary="Создать категорию меню")
def create_menu_category(
    payload: CategoryCreate,
    current_user=Depends(require_role("admin", "cook")),
    db: Session = Depends(get_db),
):
    service = MenuService(get_menu_repository(db))
    try:
        category_id = service.create_category(payload.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"status": "success", "category_id": category_id, "name": payload.name.strip()}


@router.post("/items", summary="Добавить блюдо")
def create_menu_item(
    payload: MenuItemCreate,
    # Менять меню могут только повар и администратор.
    current_user=Depends(require_role("admin", "cook")),
    db: Session = Depends(get_db),
):
    # Техническая валидация цены и названия.
    if payload.price <= 0:
        raise HTTPException(
            status_code=400,
            detail="Цена должна быть положительной",
        )

    if len(payload.name) < 2:
        raise HTTPException(
            status_code=400,
            detail="Название блюда слишком короткое",
        )

    service = MenuService(get_menu_repository(db))

    try:
        item_id = service.create_item(
            name=payload.name,
            price=payload.price,
            category_id=payload.category_id,
            description=payload.description,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))

    return {"status": "success", "item_id": item_id}


@router.patch("/items/{item_id}", summary="Изменить блюдо")
def update_menu_item(
    item_id: int,
    payload: MenuItemUpdate,
    current_user=Depends(require_role("admin", "cook")),
    db: Session = Depends(get_db),
):
    # Техническая валидация нового значения цены.
    if payload.price is not None and payload.price <= 0:
        raise HTTPException(
            status_code=400,
            detail="Цена должна быть положительной",
        )

    service = MenuService(get_menu_repository(db))

    try:
        item_id = service.update_item(
            item_id=item_id,
            name=payload.name,
            price=payload.price,
            is_available=payload.is_available,
            category_id=payload.category_id,
            description=("" if payload.description is None else payload.description) if "description" in payload.model_fields_set else None,
        )
    except NotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))

    return {"status": "success", "item_id": item_id}
