FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY dataset_service ./dataset_service

ENV PYTHONPATH=/app
ENV DATASET_SERVICE_PORT=8002
ENV BIOSHIFT_DATA_DIR=/data
EXPOSE 8002

CMD ["python", "-m", "flask", "--app", "dataset_service.app:app", "run", "--host", "0.0.0.0", "--port", "8002"]
