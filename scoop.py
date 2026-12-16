"""
Shopping Scoop — daily premium shopping digest for Bangalore (Sarjapur Road first).

Flow:
  1. Ask Claude (with web search) for today's worthwhile shopping news, as JSON.
  2. Render it as a mobile-friendly page in docs/ (served by GitHub Pages).
  3. Write docs/message.txt — a WhatsApp-ready message that a phone automation
     (MacroDroid) fetches each morning and sends from your own WhatsApp.
"""

import datetime as dt
import html
import json
import os
import re
from pathlib import Path
from urllib.parse import quote


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TODAY = dt.datetime.now(IST).date()
DOCS = Path(__file__).parent / "docs"
HISTORY = DOCS / "history.json"
LATEST = DOCS / "latest.json"

MODEL = os.environ.get("SCOOP_MODEL", "claude-sonnet-5-5")

SYSTEM_PROMPT = """You write a daily shopping digest for one reader: a woman living on \
Sarjapur Road, Bengaluru, who enjoys premium shopping and LOVES exhibitions, pop-ups and \
curated flea markets.

TODAY is {today} ({weekday}). Search the web for what is genuinely new or live TODAY or in \
the next few days.

WHAT COUNTS
- New store openings and brand launches in Bengaluru (premium / well-known / design-led \
  homegrown labels only).
- Store or mall offers and festive events at premium malls (e.g. Phoenix Marketcity, \
  Phoenix Mall of Asia, UB City, Nexus Koramangala, VR Bengaluru, Orion).
- Exhibitions, pop-ups, designer/handloom/craft expos, curated flea markets (e.g. Sunday \
  Soul Sante, Kynkyny, Gocoop, Dastkari Haat, designer exhibitions at hotels like Taj, \
  ITC, JW Marriott, Ritz-Carlton). Include ones happening this week/weekend.
- Online: only major sales or meaningful drops on Myntra, Nykaa, Tira, Ajio Luxe, Tata CLiQ \
  Luxury, Amazon, Flipkart, brand websites. One line each.

EXCLUDE
- Small/neighbourhood malls, discount chains, supermarkets, generic "up to 80% off" coupon \
  spam, real estate, electronics deals unless huge, anything you cannot date.
- Anything already covered recently (list below) UNLESS it ends today or tomorrow.

HONESTY RULES
- Every item needs a real source URL you found today. No URL = drop it.
- Never invent dates, discounts or venues. If unsure, say "check before going".
- If it's a slow day, return FEWER items. 2 great items beat 8 padded ones. Zero is fine.
- Label estimates as estimates.

DISTANCE (from Sarjapur Road)
- "near": Sarjapur Rd, Bellandur, HSR, Koramangala, Haralur, Kasavanahalli, Ecoworld, \
  Marathahalli, Whitefield-ORR side within ~12 km.
- "drive": the rest of the city.
- "online": online only.

Recently covered (do not repeat): {recent}

OUTPUT: after researching, reply with ONLY a JSON object inside <json></json> tags:
{{
  "teaser": "one line, max 150 chars, no line breaks, the single best thing today",
  "items": [
    {{
      "zone": "near" | "drive" | "online",
      "kind": "opening" | "offer" | "exhibition" | "launch" | "sale",
      "title": "short name, e.g. 'Gocoop Handloom Expo'",
      "where": "venue + area (or site name)",
      "detail": "1-2 crisp sentences: what & why worth it",
      "when": "dates/timing, e.g. 'Till 2 Nov' or 'Sat-Sun, 11am-9pm'",
      "ends_soon": true | false,
      "url": "https://..."
    }}
  ]
}}
"""


# ---------------------------------------------------------------- research

def research(recent_titles):
    import anthropic

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"].strip())
    system = SYSTEM_PROMPT.format(
        today=TODAY.strftime("%d %b %Y"),
        weekday=TODAY.strftime("%A"),
        recent=", ".join(recent_titles) or "nothing yet",
    )
    tools = [{
        "type": "web_search_20250305",
        "name": "web_search",
        "max_uses": 15,
        "user_location": {
            "type": "approximate",
            "city": "Bengaluru",
            "region": "Karnataka",
            "country": "IN",
            "timezone": "Asia/Kolkata",
        },
    }]
    messages = [{"role": "user", "content": "Build today's digest."}]

    # Server-side search loop can pause on long turns; keep continuing.
    for _ in range(5):
        resp = client.messages.create(
            model=MODEL, max_tokens=8000, system=system,
            tools=tools, messages=messages,
        )
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})

    text = "".join(b.text for b in resp.content if b.type == "text")
    m = re.search(r"<json>(.*?)</json>", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    data = json.loads(raw)
    data["items"] = [i for i in data.get("items", []) if i.get("url", "").startswith("http")]
    return data


# ---------------------------------------------------------------- render

ZONES = [
    ("near", "📍 Close to home"),
    ("drive", "🚗 Worth the drive"),
    ("online", "📱 Online"),
]
KIND_EMOJI = {"opening": "✨", "launch": "🆕", "offer": "🏷️", "exhibition": "🎪", "sale": "💸"}


def render(data):
    e = html.escape
    sections = []
    for zone, label in ZONES:
        items = [i for i in data["items"] if i.get("zone") == zone]
        if not items:
            continue
        cards = []
        for i in items:
            badge = '<span class="soon">Ends soon</span>' if i.get("ends_soon") else ""
            cards.append(f"""
      <a class="card" href="{e(i['url'])}" target="_blank" rel="noopener">
        <div class="top"><span class="kind">{KIND_EMOJI.get(i.get('kind'), '•')}</span>
          <h3>{e(i.get('title', ''))}</h3>{badge}</div>
        <p class="where">{e(i.get('where', ''))}</p>
        <p>{e(i.get('detail', ''))}</p>
        <p class="when">🗓 {e(i.get('when', ''))}</p>
      </a>""")
        sections.append(f"<h2>{label}</h2>{''.join(cards)}")

    body = "".join(sections) or (
        '<p class="empty">Quiet day — nothing worth your time today. Back tomorrow 💛</p>'
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shopping Scoop · {TODAY.strftime('%d %b')}</title>
<style>
  :root {{ --bg:#faf7f2; --ink:#1f1b16; --muted:#7a6f63; --accent:#b0413e; --card:#fff; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
         font:16px/1.45 -apple-system, "Segoe UI", Roboto, sans-serif; }}
  main {{ max-width:560px; margin:0 auto; padding:24px 16px 48px; }}
  header h1 {{ font-family:Georgia, serif; font-size:30px; margin:0; }}
  header p {{ color:var(--muted); margin:4px 0 0; }}
  h2 {{ font-size:15px; text-transform:uppercase; letter-spacing:.08em;
        color:var(--muted); margin:28px 0 10px; }}
  .card {{ display:block; background:var(--card); border-radius:14px; padding:14px 16px;
           margin-bottom:12px; text-decoration:none; color:inherit;
           box-shadow:0 1px 3px rgba(0,0,0,.06); }}
  .top {{ display:flex; align-items:center; gap:8px; }}
  .top h3 {{ font-size:17px; margin:0; flex:1; }}
  .soon {{ background:var(--accent); color:#fff; font-size:11px; font-weight:600;
           padding:3px 8px; border-radius:99px; white-space:nowrap; }}
  .card p {{ margin:6px 0 0; }}
  .where {{ color:var(--muted); font-size:14px; }}
  .when {{ font-size:14px; font-weight:600; }}
  .empty {{ text-align:center; color:var(--muted); margin-top:48px; }}
  footer {{ text-align:center; color:var(--muted); font-size:12px; margin-top:32px; }}
</style></head>
<body><main>
  <header><h1>Shopping Scoop</h1><p>{TODAY.strftime('%A, %d %B')} · Sarjapur Road edition</p></header>
  {body}
  <footer>Tap any card for the source · Always check timings before heading out</footer>
</main></body></html>"""


# ---------------------------------------------------------------- build / send

def load_history():
    if HISTORY.exists():
        return json.loads(HISTORY.read_text())
    return {}


def build():
    DOCS.mkdir(exist_ok=True)
    history = load_history()
    cutoff = (TODAY - dt.timedelta(days=7)).isoformat()
    recent = [t for d, ts in history.items() if d >= cutoff for t in ts]

    data = research(recent)
    page = render(data)
    fname = f"{TODAY.isoformat()}.html"
    (DOCS / fname).write_text(page, encoding="utf-8")
    (DOCS / "index.html").write_text(page, encoding="utf-8")

    history[TODAY.isoformat()] = [i["title"] for i in data["items"]]
    history = {d: v for d, v in history.items() if d >= cutoff}
    HISTORY.write_text(json.dumps(history, indent=1))
    LATEST.write_text(json.dumps({"date": TODAY.isoformat(), "file": fname,
                                  "teaser": data.get("teaser", ""),
                                  "count": len(data["items"])}))
    msg = message_text(data, fname)
    (DOCS / "message.txt").write_text(msg, encoding="utf-8")
    # Same text, URL-encoded, so the phone can append it to a wa.me link as-is.
    (DOCS / "message_encoded.txt").write_text(quote(msg), encoding="utf-8")
    print(f"Built {fname} with {len(data['items'])} items")


def message_text(data, fname):
    """WhatsApp-ready text. Empty string on quiet days (phone skips sending)."""
    items = data["items"]
    if not items:
        return ""
    repo = os.environ.get("GITHUB_REPOSITORY", "user/shopping-scoop")
    owner, name = repo.split("/")
    url = f"https://{owner.lower()}.github.io/{name}/{fname}"
    lines = [f"🛍️ *Shopping Scoop · {TODAY.strftime('%a %d %b')}*", "", data.get("teaser", "").strip(), ""]
    for zone, label in ZONES:
        zitems = [i for i in items if i.get("zone") == zone]
        if zitems:
            names = ", ".join(i["title"] + (" ⏳" if i.get("ends_soon") else "") for i in zitems)
            lines.append(f"{label}: {names}")
    lines += ["", f"Full scoop 👉 {url}"]
    return "\n".join(lines)


if __name__ == "__main__":
    build()
