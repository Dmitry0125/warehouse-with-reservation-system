# Pydantic-схемы (валидация входящих/исходящих JSON)

from pydantic import BaseModel, Field
from datetime import datetime

class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    price: float
    total_stock: int
    description: str | None = None
    image_url: str | None = None
    proteins: float = 0.0
    fats: float = 0.0
    carbs: float = 0.0

class OrderItemIn(BaseModel):
    product_id: int
    quantity: int = Field(gt=0, description="Количество должно быть больше 0")

class OrderCreateIn(BaseModel):
    user_id: int
    items: list[OrderItemIn]

class OrderReserveOut(BaseModel):
    status: str
    order_id: int

class OrderPayOut(BaseModel):
    status: str
    order_id: int

class RootHealthOut(BaseModel):
    message: str
    docs_url: str

class UserOut(BaseModel):
    id: int
    username: str
    email: str

class PaginatedProductsOut(BaseModel):
    items: list[ProductOut]
    total: int
    page: int
    limit: int
    pages: int

# --- Схемы для 3-х Отчетов ---
class DeficitReportOut(BaseModel):
    id: int
    sku: str
    name: str
    total_stock: int

class ActiveReservationReportOut(BaseModel):
    order_id: int
    username: str
    product_name: str
    total_reserved: int
    expires_at: datetime

class ZoneLoadReportOut(BaseModel):
    zone_name: str
    total_cells: int
    occupied_cells: int
    free_cells: int

class OrderHistoryOut(BaseModel):
    id: int
    username: str
    status: str
    created_at: datetime
    items_count: int


# --- Схема для 3-х Графиков (универсальная пара Ключ - Значение) ---
class ChartDataOut(BaseModel):
    label: str
    value: int

class TopProductChartOut(BaseModel):
    label: str
    value: int
    revenue: float
