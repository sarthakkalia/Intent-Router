const API = location.protocol === "file:" || location.port !== "8000"
  ? "http://localhost:8000/api/route" : "/api/route";

const SAMPLES = {
  A: "I need 5 lakhs urgently for a medical emergency. CIBIL score is around 760, salary 60k.",
  B: "Looking for a lifetime free credit card with lounge access. Don't want any personal loan.",
  C: "How can I check my credit score for free without affecting it?",
};

const $ = (id) => document.getElementById(id);
const inr = (n) => (n == null ? null : "₹" + Number(n).toLocaleString("en-IN"));

for (const [k, q] of Object.entries(SAMPLES)) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = "Query " + k;
  b.title = q;
  b.onclick = () => { $("query").value = q; $("form").requestSubmit(); };
  $("samples").appendChild(b);
}

function setVal(id, text) {
  const el = $(id);
  el.textContent = text ?? "—";
  el.classList.toggle("na", text == null);
}

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const query = $("query").value.trim();
  if (!query) return;
  $("go").disabled = true;
  $("error").hidden = true;
  const t0 = performance.now();
  try {
    const res = await fetch(API, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, offline: $("offline").checked }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    const { result: r, meta: m } = data;

    $("product").textContent = r.primary_product.replace("_", " ");
    $("product").className = "badge p";
    $("urgency").textContent = r.urgency_level + " urgency";
    $("urgency").className = "badge " + r.urgency_level;
    setVal("amount", inr(r.requested_amount));
    setVal("score", r.credit_score_mentioned == null ? null : String(r.credit_score_mentioned));
    setVal("income", inr(r.monthly_income_mentioned));
    setVal("latency", m.latency_ms + " ms");
    $("latency").style.color = m.status === "OK" ? "var(--ok)" : "var(--warn)";
    $("meta").textContent = `Source: ${m.source === "llm" ? "LLM" : "rule-based"} · ` +
      `tokens in/out: ${m.tokens_in}/${m.tokens_out} · round trip ${Math.round(performance.now() - t0)} ms`;
    $("json").textContent = JSON.stringify(r, null, 2);
    $("out").hidden = false;
  } catch (err) {
    $("error").textContent = "Error: " + err.message +
      " (is the backend running? `python server.py` in /backend)";
    $("error").hidden = false;
  } finally {
    $("go").disabled = false;
  }
});
