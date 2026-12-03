import io
import os
from datetime import timezone
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

BASE_DIR = Path(__file__).resolve().parent
FONT_PATH = BASE_DIR / "DejaVuSans.ttf"
if FONT_PATH.exists():
    pdfmetrics.registerFont(TTFont("DejaVu", str(FONT_PATH)))
    FONT_NAME = "DejaVu"
else:
    FONT_NAME = "Helvetica"

IMAGES_DIR = Path(os.getenv("IMAGES_DIR", "/app/images"))
if not IMAGES_DIR.exists():
    IMAGES_DIR = BASE_DIR.parent / "frontend" / "public" / "images"


def build_receipt_pdf(receipt_data: dict) -> io.BytesIO:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    order = receipt_data["order"]
    items = receipt_data["items"]

    created_at = order["created_at"]
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    created_at = created_at.astimezone(timezone.utc)

    # Шапка чека
    c.setFont(FONT_NAME, 18)
    c.drawString(50, height - 50, f"ЭЛЕКТРОННЫЙ ЧЕК № {order['id']}")

    c.setFont(FONT_NAME, 11)
    c.drawString(50, height - 75, f"Покупатель: {order['username']} ({order['email']})")
    c.drawString(50, height - 92, f"Дата оформления: {created_at.strftime('%d.%m.%Y %H:%M:%S')} UTC")
    c.drawString(50, height - 109, f"Статус заказа: {order['status'].upper()}")

    c.line(50, height - 125, width - 50, height - 125)

    # Таблица позиций с фотографиями
    y = height - 165
    total_sum = 0.0

    for item in items:
        if y < 100:  # Перенос на новую страницу, если товаров много
            c.showPage()
            c.setFont(FONT_NAME, 11)
            y = height - 60

        # Пытаемся найти картинку в примонтированной папке
        img_filename = os.path.basename(item["image_url"] or "")
        img_path = IMAGES_DIR / img_filename
        fallback_path = IMAGES_DIR / "no-photo.png"

        target_img = img_path if (img_filename and img_path.exists()) else fallback_path
        if target_img.exists():
            c.drawImage(
                str(target_img), 50, y - 15, width=40, height=40,
                preserveAspectRatio=True, mask="auto",
            )

        c.setFont(FONT_NAME, 11)
        c.drawString(105, y + 8, f"{item['name']}")
        c.setFont(FONT_NAME, 10)
        c.drawString(105, y - 8, f"{item['quantity']} шт. x {item['unit_price']} ₽")

        subtotal = float(item["subtotal"])
        total_sum += subtotal
        c.setFont(FONT_NAME, 11)
        c.drawRightString(width - 50, y, f"{subtotal:.2f} ₽")

        c.setStrokeColorRGB(0.9, 0.9, 0.9)
        c.line(50, y - 22, width - 50, y - 22)
        c.setStrokeColorRGB(0, 0, 0)
        y -= 55

    # Итоговая сумма
    c.setFont(FONT_NAME, 14)
    c.drawRightString(width - 50, y - 15, f"ИТОГО ОПЛАЧЕНО: {total_sum:.2f} ₽")

    c.save()
    buffer.seek(0)
    return buffer
