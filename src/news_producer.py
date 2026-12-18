import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf
from kafka import KafkaProducer
from kafka.errors import KafkaError

from common import KAFKA_BOOTSTRAP_SERVERS, KAFKA_TOPIC, NEWS_COUNT, POLL_SECONDS

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")

BASE_DIR = Path(__file__).resolve().parent.parent
STOCKS_FILE = BASE_DIR / "config" / "stocks.json"


def load_stocks():
    with STOCKS_FILE.open("r", encoding="utf-8") as f:
        return json.load(f)["stocks"]


def first_value(*values):
    for value in values:
        if value not in (None, "", {}):
            return value
    return None


def get_quote(ticker):
    """Get a lightweight latest-price snapshot. News remains the event being streamed."""
    try:
        stock = yf.Ticker(ticker)
        fast = stock.fast_info
        last_price = first_value(
            getattr(fast, "last_price", None),
            fast.get("last_price") if hasattr(fast, "get") else None,
        )
        previous_close = first_value(
            getattr(fast, "previous_close", None),
            fast.get("previous_close") if hasattr(fast, "get") else None,
        )
        return {
            "last_price": float(last_price) if last_price is not None else None,
            "previous_close": float(previous_close) if previous_close is not None else None,
        }
    except Exception as exc:
        logging.warning("Quote fetch failed for %s: %s", ticker, exc)
        return {"last_price": None, "previous_close": None}


def normalize_news(item, ticker, company):
    """Handle current and older yfinance news shapes."""
    content = item.get("content") if isinstance(item, dict) else None
    content = content if isinstance(content, dict) else {}

    title = first_value(item.get("title"), content.get("title"))
    summary = first_value(
        item.get("summary"),
        item.get("description"),
        content.get("summary"),
        content.get("description"),
    )

    provider = item.get("publisher")
    if not provider:
        provider_obj = content.get("provider") or {}
        provider = provider_obj.get("displayName") if isinstance(provider_obj, dict) else provider_obj

    link = item.get("link")
    if not link:
        canonical = content.get("canonicalUrl") or {}
        if isinstance(canonical, dict):
            link = canonical.get("url")

    published = first_value(
        item.get("providerPublishTime"),
        content.get("pubDate"),
    )

    # yfinance can return epoch seconds for older response formats.
    if isinstance(published, (int, float)):
        published_iso = datetime.fromtimestamp(published, tz=timezone.utc).isoformat()
    else:
        published_iso = published

    if not title:
        return None

    return {
        "event_type": "market_news",
        "source": "Yahoo Finance via yfinance",
        "ticker": ticker,
        "company": company,
        "title": title,
        "summary": summary or "",
        "publisher": provider or "Unknown",
        "url": link or "",
        "published_at": published_iso,
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "quote": get_quote(ticker),
    }


def create_producer():
    while True:
        try:
            producer = KafkaProducer(
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                value_serializer=lambda value: json.dumps(value).encode("utf-8"),
                acks="all",
                retries=5,
            )
            logging.info("Connected to Kafka at %s", KAFKA_BOOTSTRAP_SERVERS)
            return producer
        except Exception as exc:
            logging.error("Kafka connection failed: %s", exc)
            time.sleep(5)


def run():
    producer = create_producer()
    stocks = load_stocks()
    seen_urls = set()

    logging.info("Streaming Yahoo Finance news for: %s", ", ".join(s["ticker"] for s in stocks))
    logging.info("Polling every %s seconds", POLL_SECONDS)

    
    while True:
        cycle_start = datetime.now(timezone.utc)
        logging.info("Starting new news polling cycle")

        total_fetched = 0
        total_published = 0
        total_skipped = 0

        for stock_cfg in stocks:
            ticker = stock_cfg["ticker"].upper()
            company = stock_cfg["company"]

            try:
                articles = yf.Search(ticker, news_count=NEWS_COUNT).news or []
                total_fetched += len(articles)

                logging.info(
                    "FETCHED | %s | %s articles",
                    ticker,
                    len(articles)
                )

                for article in articles:
                    event = normalize_news(article, ticker, company)

                    if not event:
                        continue

                    unique_id = (
                        event["url"]
                        or f'{ticker}:{event["title"]}:{event["published_at"]}'
                    )

                    if unique_id in seen_urls:
                        total_skipped += 1
                        continue

                    future = producer.send(
                        KAFKA_TOPIC,
                        key=ticker.encode("utf-8"),
                        value=event
                    )

                    metadata = future.get(timeout=15)
                    seen_urls.add(unique_id)
                    total_published += 1

                    logging.info(
                        "PRODUCED | %s | offset=%s | %s",
                        ticker,
                        metadata.offset,
                        event["title"]
                    )

            except Exception:
                logging.exception("News fetch failed for %s", ticker)

        producer.flush()

        logging.info(
            "POLL SUMMARY | Fetched: %s | Published: %s | Already seen: %s",
            total_fetched,
            total_published,
            total_skipped
        )

        logging.info("Next polling cycle in %s seconds", POLL_SECONDS)
        for remaining in range(POLL_SECONDS, 0, -1):
            if remaining % 10 == 0 or remaining <= 5:
                logging.info("Next polling cycle starts in %s seconds", remaining)
            time.sleep(1)
if __name__ == "__main__":
    run()