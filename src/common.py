import os
from dotenv import load_dotenv

load_dotenv()

KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "stock-news")
KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "market-echo-sentiment")
POLL_SECONDS = int(os.getenv("POLL_SECONDS", "60"))
NEWS_COUNT = int(os.getenv("NEWS_COUNT", "10"))
