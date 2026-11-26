import json
import os

import pika
from dotenv import load_dotenv

load_dotenv()

RABBITMQ_URL = os.getenv("RABBITMQ_URL")
RABBITMQ_USER = os.getenv("RABBITMQ_USER")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD")
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST")
RABBITMQ_PORT = os.getenv("RABBITMQ_PORT")
RABBITMQ_VHOST = os.getenv("RABBITMQ_VHOST")
NOTIFICATION_QUEUE = os.getenv("NOTIFICATION_QUEUE") or "notifications"


def _connection_parameters():
    if RABBITMQ_URL:
        return pika.URLParameters(RABBITMQ_URL)

    credentials = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASSWORD)
    return pika.ConnectionParameters(
        host=RABBITMQ_HOST,
        port=int(RABBITMQ_PORT or 5672),
        virtual_host=RABBITMQ_VHOST or "/",
        credentials=credentials,
        heartbeat=600,
        blocked_connection_timeout=300,
    )


def publish_notification(user_id, title, message):
    if user_id is None:
        return False

    payload = {
        "user_id": int(user_id),
        "title": title,
        "message": message,
    }

    try:
        connection = pika.BlockingConnection(_connection_parameters())
        channel = connection.channel()
        channel.queue_declare(queue=NOTIFICATION_QUEUE, durable=True)
        channel.basic_publish(
            exchange="",
            routing_key=NOTIFICATION_QUEUE,
            body=json.dumps(payload),
            properties=pika.BasicProperties(
                delivery_mode=2,
                content_type="application/json",
            ),
        )
        connection.close()
        return True
    except Exception as error:
        print(f"Failed to publish notification: {error}")
        return False
