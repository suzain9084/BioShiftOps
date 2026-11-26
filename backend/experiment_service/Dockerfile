FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY experiment_service ./experiment_service

ENV PYTHONPATH=/app
ENV EXPERIMENT_SERVICE_PORT=8004
ENV BIOSHIFT_DATA_DIR=/data
ENV EXPERIMENT_WORKER=1
EXPOSE 8004

CMD ["python", "-m", "flask", "--app", "experiment_service.app:app", "run", "--host", "0.0.0.0", "--port", "8004"]
