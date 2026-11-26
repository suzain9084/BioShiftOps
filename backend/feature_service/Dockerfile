FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY feature_service ./feature_service

ENV PYTHONPATH=/app
ENV FEATURE_SERVICE_PORT=8003
ENV BIOSHIFT_DATA_DIR=/data
EXPOSE 8003

CMD ["python", "-m", "flask", "--app", "feature_service.app:app", "run", "--host", "0.0.0.0", "--port", "8003"]
