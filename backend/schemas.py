# Pydantic-схемы (валидация входящих/исходящих JSON)

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_serializer


class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    price: Decimal
    total_stock: int
    description: str | None = None
    image_url: str | None = None
    proteins: float = 0.0
    fats: float = 0.0
    carbs: float = 0.0

    @field_serializer("price")
    def serialize_price(self, value: Decimal) -> float:
        return float(value)


class OrderItemIn(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=10_000, description="Количество должно быть больше 0")


class OrderCreateIn(BaseModel):
    user_id: int = Field(gt=0)
    items: list[OrderItemIn] = Field(min_length=1, max_length=100)


class OrderReserveOut(BaseModel):
    status: str
    order_id: int
    expires_in_seconds: int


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


class CategoryOut(BaseModel):
    id: int
    name: str


class ZoneOut(BaseModel):
    id: int
    zone_name: str
    description: str | None = None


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
    revenue: Decimal

    @field_serializer("revenue")
    def serialize_revenue(self, value: Decimal) -> float:
        return float(value)
