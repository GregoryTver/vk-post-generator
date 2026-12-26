FROM python:3.12-slim

WORKDIR /app

# Сначала зависимости: этот слой кэшируется, пока requirements.txt не меняется
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Затем код приложения
COPY . .

# Внутри контейнера сервер слушает все интерфейсы на порту 5001
ENV HOST=0.0.0.0
ENV PORT=5001

EXPOSE 5001

CMD ["python", "app.py"]
