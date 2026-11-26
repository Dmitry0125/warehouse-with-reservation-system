FROM python:3.11-slim

WORKDIR /app

# Отключаем буферизацию вывода, чтобы логи print() от воркера сразу появлялись в консоли Docker
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ./backend ./backend

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
