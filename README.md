# Paisabazaar Intent Classifier & Parameter Extractor

Routes a raw chat/search query to a product and extracts eligibility parameters, using
Groq function calling (`openai/gpt-oss-120b`) with a Pydantic-validated output.

## Run
```
cd backend
pip install -r requirements.txt
cp .env.example .env          # add your GROQ_API_KEY
python route_intent.py                 # mock queries A, B, C
python route_intent.py "your query"    # single query
python route_intent.py --offline       # rules only, no key needed
python server.py                       # web UI at http://localhost:8000
python -m pytest -q [--llm]            # tests (--llm hits the API)
```

## Design
- **Structured output:** forced tool call (`tool_choice`), schema generated from the
  `IntentResult` Pydantic model. The same model validates the response: enums fall back to
  `OTHER`/`LOW`, numeric strings are coerced, out-of-range scores/non-positive amounts become `null`.
- **Normalization:** prompt rules (lakh/lac/L, crore, k, LPA → monthly) + the same logic in the
  regex fallback (`to_inr`).
- **Negation:** prompt tells the model to ignore negated products; the fallback strips negated
  clauses before detecting the product. Query B → `CREDIT_CARD`.
- **Latency:** client + TLS warmed up before the first request, connection reused, `temperature=0`,
  `reasoning_effort=low`, tiny prompt and stripped schema (~300 input tokens), 5 s timeout then
  automatic rule-based fallback. Every request logs `latency_ms [OK|SLOW]` and token counts to
  stdout and `logs/route_intent.log`.

## Sample (warm, gpt-oss-120b)
| Query | Product | Latency | Tokens in/out |
|---|---|---|---|
| A | PERSONAL_LOAN, 500000, 760, 60000, HIGH | ~645 ms | 307/106 |
| B | CREDIT_CARD | ~546 ms | 299/86 |
| C | CREDIT_SCORE | ~481 ms | 295/82 |

Latency varies with the network and Groq load; the first request in a cold process is slower
(SDK import + TLS), hence the warm-up.
