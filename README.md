# Market Echo — Phase 1

This phase implements only the part currently being built:

**Yahoo Finance company news → Kafka → VADER sentiment analysis**

It is intentionally limited to Phase 1. No prediction model, YouTube pipeline, document summarization, database, or dashboard is included yet.

## Architecture

```text
Yahoo Finance / yfinance
        |
        | company/ticker news
        v
+----------------------+
| Python News Producer |
+----------------------+
        |
        | JSON event
        v
+----------------------+
| Apache Kafka         |
| topic: market-news   |
+----------------------+
        |
        v
+---------------------------+
| Python Sentiment Consumer |
| VADER                     |
+---------------------------+
        |
        v
Positive / Neutral / Negative
+ compound, pos, neu, neg
```

## 1. Requirements

- Windows/macOS/Linux
- Python 3.10+ recommended
- Docker Desktop

Apache Kafka's current official Docker documentation provides the JVM-based Apache Kafka image; this project uses `apache/kafka:4.2.2` for local development.

## 2. Start Kafka

From this folder:

```bash
docker compose up -d
```

Check:

```bash
docker ps
```

You should see `market-echo-kafka` running and port `9092` exposed.

## 3. Create Python environment

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell blocks activation, run the Python commands without activation or use CMD:

```cmd
.venv\Scripts\activate
```

## 4. Configure stocks

Edit:

```text
config/stocks.json
```

Example:

```json
{
  "stocks": [
    {"ticker": "AAPL", "company": "Apple Inc."},
    {"ticker": "MSFT", "company": "Microsoft Corporation"},
    {"ticker": "TSLA", "company": "Tesla, Inc."}
  ]
}
```

You can replace these with the companies you want.

## 5. Start the producer

Terminal 1:

```bash
python src/news_producer.py
```

The producer polls Yahoo Finance news for each configured ticker and publishes new articles to Kafka topic `market-news`.

Example log:

```text
PRODUCED | AAPL | partition=0 offset=0 | Apple ...
```

## 6. Start the VADER consumer

Terminal 2:

```bash
python src/sentiment_consumer.py
```

Example:

```text
AAPL | Apple Inc.
Title     : ...
Source    : ...
Sentiment : POSITIVE
Compound  : +0.6249
Positive  : 0.215
Neutral   : 0.785
Negative  : 0.000
Price     : 123.45
```

## 7. What is happening internally?

### Producer

1. Reads the configured ticker.
2. Calls `yfinance.Ticker.get_news()`.
3. Normalizes the Yahoo Finance response into one JSON event.
4. Adds a lightweight price snapshot.
5. Sends the event to Kafka topic `market-news`.
6. Remembers already-sent article URLs so the same article is not published every polling cycle.

### Kafka

Kafka stores the market-news events in the topic. The consumer can process them independently from the producer.

### Consumer

1. Reads one news event from Kafka.
2. Combines title + summary.
3. Sends the text to VADER.
4. Gets `compound`, `pos`, `neu`, and `neg` scores.
5. Converts compound into a simple label:
   - `>= 0.05` → positive
   - `<= -0.05` → negative
   - otherwise → neutral
6. Prints the result.

## 8. Important project note

VADER is a lexicon/rule-based sentiment model. It is useful for this first implementation, but it is not a finance-specific model. In a later phase, we can compare it with a financial NLP model and decide whether the project should keep VADER or add a finance-specific model.

Also, yfinance is an open-source client for publicly available Yahoo Finance data and is not affiliated with or endorsed by Yahoo. Review Yahoo's terms for your intended use.

## 9. Stop Kafka

```bash
docker compose down
```
