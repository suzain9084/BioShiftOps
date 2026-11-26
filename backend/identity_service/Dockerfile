FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY identity_service ./identity_service
COPY shared ./shared

ENV PYTHONPATH=/app
ENV IDENTITY_SERVICE_PORT=8001
EXPOSE 8001

CMD ["python", "-m", "flask", "--app", "identity_service.app:app", "run", "--host", "0.0.0.0", "--port", "8001"]
