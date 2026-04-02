FROM python:3.11-slim

LABEL maintainer="Ducato Expert Bot"
LABEL description="Telegram bot for Fiat Ducato 250/250FL owners"

WORKDIR /app

# Зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Исходники
COPY bot.py .
COPY knowledge_base.json .

# Запуск
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

CMD ["python", "bot.py"]
