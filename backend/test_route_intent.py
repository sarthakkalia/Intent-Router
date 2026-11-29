"""pytest -q                 -> rule-based fallback + Pydantic validation (no API key)
   pytest -q --llm           -> also runs the same cases against the live LLM
"""
import pytest

import route_intent as r

CASES = [
    # query, expected subset
    (r.MOCK_QUERIES["A"], dict(primary_product="PERSONAL_LOAN", requested_amount=500000,
                               credit_score_mentioned=760, monthly_income_mentioned=60000,
                               urgency_level="HIGH")),
    (r.MOCK_QUERIES["B"], dict(primary_product="CREDIT_CARD")),
    (r.MOCK_QUERIES["C"], dict(primary_product="CREDIT_SCORE")),
    ("Need a loan of 2.5 lakh, salary 45k", dict(primary_product="PERSONAL_LOAN",
                                                requested_amount=250000, monthly_income_mentioned=45000)),
    ("I want a personal loan, not a credit card", dict(primary_product="PERSONAL_LOAN")),
    ("loan of 1 crore needed asap", dict(requested_amount=10_000_000, urgency_level="HIGH")),
]




@pytest.mark.parametrize("query,expected", CASES)
def test_rules(query, expected):
    out = r.route_intent(query, offline=True)
    for k, v in expected.items():
        assert out[k] == v, (k, out)


@pytest.mark.parametrize("query,expected", CASES)
def test_llm(query, expected, request):
    if not request.config.getoption("--llm", default=False):
        pytest.skip("pass --llm to hit the API")
    out = r.route_intent(query)
    assert r.last_meta["source"] == "llm"
    for k, v in expected.items():
        assert out[k] == v, (k, out)


def test_to_inr():
    assert r.to_inr("5", "lakhs") == 500000
    assert r.to_inr("60", "k") == 60000
    assert r.to_inr("1.5", "crore") == 15_000_000


def test_validation_guards():
    out = r.validate({"primary_product": "bogus", "requested_amount": "5,00,000",
                      "credit_score_mentioned": 99, "monthly_income_mentioned": -1,
                      "urgency_level": None})
    assert out == {"primary_product": "OTHER", "requested_amount": 500000,
                   "credit_score_mentioned": None, "monthly_income_mentioned": None,
                   "urgency_level": "LOW"}
