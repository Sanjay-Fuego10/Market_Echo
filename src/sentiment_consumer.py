import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit, urlunsplit

from kafka import KafkaConsumer
from kafka.errors import NoBrokersAvailable
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from common import KAFKA_BOOTSTRAP_SERVERS, KAFKA_GROUP_ID, KAFKA_TOPIC

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RESULTS_FILE = DATA_DIR / "sentiment_results.json"
FILE_LOCK = Lock()


def article_key(article):
    """Build a stable key so the same article is saved only once."""
    url = (article.get("url") or "").strip()
    if url:
        parts = urlsplit(url)
        # Ignore URL fragments and normalize the host/trailing slash.
        path = parts.path.rstrip("/")
        return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))

    # Fallback for articles without a URL.
    return "|".join(
        str(article.get(field) or "").strip().casefold()
        for field in ("ticker", "title", "published_at")
    )


def load_existing_article_keys():
    """Load keys from the current JSON file so deduplication survives restarts."""
    if not RESULTS_FILE.exists():
        return set()

    try:
        with RESULTS_FILE.open("r", encoding="utf-8") as file:
            existing = json.load(file)
        if not isinstance(existing, list):
            logging.warning("Results file is not a JSON list; starting with an empty deduplication index.")
            return set()
        return {article_key(item) for item in existing if isinstance(item, dict)}
    except (json.JSONDecodeError, OSError) as exc:
        logging.error("Could not read existing results for duplicate detection: %s", exc)
        raise


SEEN_ARTICLE_KEYS = load_existing_article_keys()


def save_result(result):
    """Save a new article; return False when it has already been saved."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    key = article_key(result)

    with FILE_LOCK:
        if key in SEEN_ARTICLE_KEYS:
            return False

        results = []
        if RESULTS_FILE.exists():
            try:
                with RESULTS_FILE.open("r", encoding="utf-8") as file:
                    results = json.load(file)
                if not isinstance(results, list):
                    results = []
            except (json.JSONDecodeError, OSError) as exc:
                logging.error("Could not read results file before saving: %s", exc)
                raise

        results.append(result)

        # Keep the latest 1,000 articles to limit memory and file size.
        results = results[-1000:]

        with RESULTS_FILE.open("w", encoding="utf-8") as file:
            json.dump(results, file, indent=2, ensure_ascii=False)

        # Add the key only after the file write succeeds.
        SEEN_ARTICLE_KEYS.add(key)
        return True


def classify(compound):
    # VADER's standard rule of thumb: >= 0.05 positive, <= -0.05 negative.
    if compound >= 0.05:
        return "positive"
    if compound <= -0.05:
        return "negative"
    return "neutral"


def create_consumer():
    while True:
        try:
            consumer = KafkaConsumer(
                KAFKA_TOPIC,
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                group_id=KAFKA_GROUP_ID,
                auto_offset_reset="earliest",
                enable_auto_commit=False,
                value_deserializer=lambda value: json.loads(value.decode("utf-8")),
                key_deserializer=lambda key: key.decode("utf-8") if key else None,
            )
            logging.info("Connected to Kafka topic '%s'", KAFKA_TOPIC)
            return consumer
        except NoBrokersAvailable:
            logging.error("Kafka broker is not available at %s", KAFKA_BOOTSTRAP_SERVERS)
            raise


def run():
    analyzer = SentimentIntensityAnalyzer()
    consumer = create_consumer()

    logging.info("Waiting for market news events...")

    for message in consumer:
        event = message.value
        text = f'{event.get("title", "")} {event.get("summary", "")}'.strip()
        scores = analyzer.polarity_scores(text)
        label = classify(scores["compound"])

        result = {
            "event_type": "market_news_sentiment",
            "ticker": event.get("ticker"),
            "company": event.get("company"),
            "title": event.get("title"),
            "publisher": event.get("publisher"),
            "url": event.get("url"),
            "published_at": event.get("published_at"),
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
            "sentiment": {
                "label": label,
                "compound": scores["compound"],
                "positive": scores["pos"],
                "neutral": scores["neu"],
                "negative": scores["neg"],
            },
            "quote": event.get("quote", {}),
        }
        saved = save_result(result)
        # Commit only after saving or identifying a duplicate.
        consumer.commit()

        if not saved:
            logging.info("DUPLICATE SKIPPED | %s | %s", result["ticker"], result["url"] or result["title"])
            continue
        print("\n" + "=" * 90)
        print(f'{result["ticker"]} | {result["company"]}')
        print(f'Title     : {result["title"]}')
        print(f'Source    : {result["publisher"]}')
        print(f'Sentiment : {label.upper()}')
        print(f'Compound  : {scores["compound"]:+.4f}')
        print(f'Positive  : {scores["pos"]:.3f}')
        print(f'Neutral   : {scores["neu"]:.3f}')
        print(f'Negative  : {scores["neg"]:.3f}')
        print(f'Price     : {result["quote"].get("last_price")}')
        print(f'URL       : {result["url"]}')
        print("=" * 90)


if __name__ == "__main__":
    run()