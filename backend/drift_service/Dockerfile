FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY drift_service ./drift_service

ENV PYTHONPATH=/app
ENV DRIFT_SERVICE_PORT=8005
ENV BIOSHIFT_DATA_DIR=/data
EXPOSE 8005

CMD ["python", "-m", "flask", "--app", "drift_service.app:app", "run", "--host", "0.0.0.0", "--port", "8005"]
