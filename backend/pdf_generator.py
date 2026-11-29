import io
import os
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# Регистрируем кириллический шрифт
FONT_PATH = "/app/backend/DejaVuSans.ttf"
if os.path.exists(FONT_PATH):
    pdfmetrics.registerFont(TTFont("DejaVu", FONT_PATH))
    FONT_NAME = "DejaVu"
else:
    FONT_NAME = "Helvetica"


def build_receipt_pdf(receipt_data: dict) -> io.BytesIO:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    order = receipt_data["order"]
    items = receipt_data["items"]

    # Шапка чека
    c.setFont(FONT_NAME, 18)
    c.drawString(50, height - 50, f"ЭЛЕКТРОННЫЙ ЧЕК № {order['id']}")

    c.setFont(FONT_NAME, 11)
    c.drawString(50, height - 75, f"Покупатель: {order['username']} ({order['email']})")
    c.drawString(50, height - 92, f"Дата оформления: {order['created_at'].strftime('%d.%m.%Y %H:%M:%S')} UTC")
    c.drawString(50, height - 109, f"Статус заказа: {order['status'].upper()}")

    c.line(50, height - 125, width - 50, height - 125)

    # Таблица позиций с фотографиями
    y = height - 165
    total_sum = 0

    for item in items:
        if y < 100:  # Перенос на новую страницу, если товаров много
            c.showPage()
            y = height - 60

        # Пытаемся найти картинку в примонтированной папке /app/images
        img_filename = os.path.basename(item["image_url"] or "")
        img_path = f"/app/images/{img_filename}"
        fallback_path = "/app/images/no-photo.png"

        target_img = img_path if (img_filename and os.path.exists(img_path)) else fallback_path
        if os.path.exists(target_img):
            c.drawImage(target_img, 50, y - 15, width=40, height=40, preserveAspectRatio=True, mask='auto')

        c.setFont(FONT_NAME, 11)
        c.drawString(105, y + 8, f"{item['name']}")
        c.setFont(FONT_NAME, 10)
        c.drawString(105, y - 8, f"{item['quantity']} шт. x {item['price']} ₽")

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
