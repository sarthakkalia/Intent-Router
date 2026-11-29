"""Paisabazaar multi-product intent classifier & parameter extractor.
 How to use this script:
    python route_intent.py                 # run mock queries A, B, C via LLM
    python route_intent.py "your query"    # single query via LLM
    python route_intent.py --offline       # rule-based only (no API key needed)
"""

import json
import logging
import os
import re
import sys
import time
from typing import Literal, Optional

from pydantic import BaseModel, field_validator

import config

PRODUCTS = ["PERSONAL_LOAN", "CREDIT_CARD", "CREDIT_SCORE", "OTHER"]
URGENCY = ["HIGH", "MEDIUM", "LOW"]

MOCK_QUERIES = {
    "A": "I need 5 lakhs urgently for a medical emergency. CIBIL score is around 760, salary 60k.",
    "B": "Looking for a lifetime free credit card with lounge access. Don't want any personal loan.",
    "C": "How can I check my credit score for free without affecting it?",
}

# Compact prompt = fewer input tokens. Rules target normalization + negation.
SYSTEM_PROMPT = (
    "Extract intent from Indian fintech queries. "
    "primary_product=product user WANTS; ignore negated ones (\"don't want X\"). "
    "Credit score check/report=CREDIT_SCORE. "
    "Amounts as INR integers: lakh/lac/L=100000, crore/cr=10000000, k=1000. "
    "Income is monthly; annual/LPA divide by 12. Missing=null. "
    "urgency: HIGH=urgent/emergency/asap/today; MEDIUM=soon/this week; else LOW."
)


def _int_or_none(v):
    """Coerce '500000' / 500000.0 -> int; junk -> None."""
    try:
        return None if v is None else int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return None


class IntentResult(BaseModel):
    """Single source of truth: validates LLM output AND generates the tool schema."""
    primary_product: Literal["PERSONAL_LOAN", "CREDIT_CARD", "CREDIT_SCORE", "OTHER"]
    requested_amount: Optional[int] = None
    credit_score_mentioned: Optional[int] = None
    monthly_income_mentioned: Optional[int] = None
    urgency_level: Literal["HIGH", "MEDIUM", "LOW"]

    @field_validator("primary_product", mode="before")
    @classmethod
    def _product(cls, v):
        return v if v in PRODUCTS else "OTHER"

    @field_validator("urgency_level", mode="before")
    @classmethod
    def _urgency(cls, v):
        return v if v in URGENCY else "LOW"

    @field_validator("requested_amount", "credit_score_mentioned", "monthly_income_mentioned", mode="before")
    @classmethod
    def _coerce(cls, v):
        return _int_or_none(v)

    @field_validator("requested_amount", "monthly_income_mentioned")
    @classmethod
    def _positive(cls, v):
        return v if v is None or v > 0 else None

    @field_validator("credit_score_mentioned")
    @classmethod
    def _score_range(cls, v):
        return v if v is None or 300 <= v <= 900 else None


def _strip_titles(o):
    if isinstance(o, dict):
        return {k: _strip_titles(v) for k, v in o.items() if k not in ("title", "description", "default")}
    return [_strip_titles(x) for x in o] if isinstance(o, list) else o


_schema = _strip_titles(IntentResult.model_json_schema())
_schema["required"] = list(_schema["properties"])  # force the model to emit every field (null if unknown)
TOOL = {"type": "function", "function": {"name": "route", "parameters": _schema}}


# logging setup
os.makedirs(os.path.dirname(config.LOG_FILE) or ".", exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[logging.FileHandler(config.LOG_FILE), logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("route_intent")


# normalization / fallback
_MULT = {"lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000, "l": 100_000,
         "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000,
         "k": 1_000, "thousand": 1_000, "lpa": 100_000}
_NUM = r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|lpa|l|crores?|cr|k|thousand)?\b"


def to_inr(num: str, unit: str | None) -> int:
    return int(round(float(num) * _MULT.get((unit or "").lower(), 1)))


def rule_based(query: str) -> dict:
    q = query.lower()
    # strip negated clauses before product detection
    pos = re.sub(r"(don'?t|do not|no|not|without)\s+(want|need)?\s*(any|a)?\s*[a-z ]{0,20}?"
                 r"(personal loan|loan|credit card|card)", " ", q)

    if re.search(r"credit score|cibil score|credit report", pos) and re.search(r"check|know|free|report", pos) \
            and not re.search(r"\bloan\b|\bcard\b", pos):
        product = "CREDIT_SCORE"
    elif re.search(r"credit card|\bcard\b", pos):
        product = "CREDIT_CARD"
    elif re.search(r"loan|need \d|lakh|lac|crore", pos):
        product = "PERSONAL_LOAN"
    else:
        product = "OTHER"

    score = re.search(r"(?:cibil|credit score|score)[^\d]{0,20}(\d{3})", q)
    score = int(score.group(1)) if score and 300 <= int(score.group(1)) <= 900 else None

    income = re.search(r"(?:salary|income|earn\w*)[^\d]{0,15}" + _NUM, q)
    income_val = to_inr(income.group(1), income.group(2)) if income else None
    if income_val and re.search(r"lpa|per annum|annual|yearly", q):
        income_val //= 12

    amount = None
    for m in re.finditer(_NUM, q):
        if m.group(2) and m.group(2).lower() != "lpa" and not (income and m.start() == income.start(1)):
            amount = to_inr(m.group(1), m.group(2))
            break

    if re.search(r"urgent|emergency|asap|immediately|today", q):
        urgency = "HIGH"
    elif re.search(r"soon|this week|quick", q):
        urgency = "MEDIUM"
    else:
        urgency = "LOW"

    return {"primary_product": product, "requested_amount": amount,
            "credit_score_mentioned": score, "monthly_income_mentioned": income_val,
            "urgency_level": urgency}


def validate(out: dict) -> dict:
    """Validate/normalise with Pydantic; invalid values degrade to safe defaults."""
    return IntentResult.model_validate(out).model_dump()


# ---------------------------------------------------------------- LLM routing
_client = None
last_meta: dict = {}  # source/latency/tokens of the most recent route_intent() call


def client():
    global _client
    if _client is None:  # reuse HTTP connection across requests (lower latency)
        from groq import Groq
        _client = Groq(api_key=config.GROQ_API_KEY, timeout=config.TIMEOUT_S, max_retries=0)
    return _client


def route_intent(query: str, offline: bool = False) -> dict:
    t0 = time.perf_counter()
    tokens_in = tokens_out = 0
    source = "rules"
    try:
        if offline:
            raise RuntimeError("offline mode")
        resp = client().chat.completions.create(
            model=config.MODEL,
            messages=[{"role": "system", "content": SYSTEM_PROMPT},
                      {"role": "user", "content": query}],
            tools=[TOOL],
            tool_choice={"type": "function", "function": {"name": "route"}},
            temperature=0,
            max_completion_tokens=config.MAX_TOKENS,  # includes reasoning tokens
            reasoning_effort=config.REASONING_EFFORT,
        )
        result = validate(json.loads(resp.choices[0].message.tool_calls[0].function.arguments))
        tokens_in, tokens_out = resp.usage.prompt_tokens, resp.usage.completion_tokens
        source = "llm"
    except Exception as e:
        if not offline:
            log.warning("LLM failed (%s), falling back to rules", e)
        result = rule_based(query)

    ms = (time.perf_counter() - t0) * 1000
    status = "OK" if ms < config.LATENCY_TARGET_MS else "SLOW"
    log.info("source=%s latency_ms=%.1f [%s] tokens_in=%d tokens_out=%d query=%r",
             source, ms, status, tokens_in, tokens_out, query)
    log.info("output=%s", json.dumps(result))
    last_meta.update(source=source, latency_ms=round(ms, 1), tokens_in=tokens_in,
                     tokens_out=tokens_out, status=status)
    return result


def main():
    args = sys.argv[1:]
    offline = "--offline" in args
    args = [a for a in args if a != "--offline"]
    queries = {"custom": " ".join(args)} if args else MOCK_QUERIES

    if not offline:  # warm-up: TLS handshake not counted in per-request latency
        try:
            client().models.retrieve(config.MODEL)
        except Exception:
            pass

    for name, q in queries.items():
        print(f"\n--- Query {name} ---")
        print(json.dumps(route_intent(q, offline=offline), indent=2))


if __name__ == "__main__":
    main()
