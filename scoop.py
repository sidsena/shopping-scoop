"""
The Scoop — daily premium shopping & luxe things-to-do digest for Bengaluru
(Sarjapur Road first).

Flow:
  1. Ask Claude (with web search) for today's worthwhile picks, as JSON.
  2. Render a mobile-friendly page in docs/ (served by GitHub Pages).
  3. Write docs/message.txt — a WhatsApp-ready message that a phone automation
     (MacroDroid) fetches each morning and sends from your own WhatsApp.
"""

import datetime as dt
import html
import json
import os
import re
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TODAY = dt.datetime.now(IST).date()
DOCS = Path(__file__).parent / "docs"
HISTORY = DOCS / "history.json"
LATEST = DOCS / "latest.json"

MODEL = os.environ.get("SCOOP_MODEL", "claude-sonnet-5-5")

# Sections, in the order they appear. key -> (emoji, heading)
SECTIONS = {
    "exhibition": ("🎪", "Exhibitions & markets"),
    "store": ("🛍️", "New in store"),
    "dining": ("🍷", "Eat & drink"),
    "art": ("🎨", "Art & culture"),
    "experience": ("✨", "Experiences & wellness"),
    "online": ("📱", "Online"),
}

SYSTEM_PROMPT = """You write a daily luxe-living digest for one reader: a woman living on \
Sarjapur Road, Bengaluru, with premium taste. She LOVES exhibitions, pop-ups and curated \
markets, and enjoys good shopping, dining and stylish things to do.

TODAY is {today} ({weekday}). Search the web for what is genuinely new, live or happening \
TODAY or in the next ~7 days in Bengaluru.

SECTIONS (use these exact keys)
- "exhibition": designer/handloom/craft/jewellery expos, curated flea markets and pop-ups \
  (Sunday Soul Sante, Kynkyny, Gocoop, Dastkari Haat, Kalakriti, hotel exhibitions at Taj, \
  ITC, JW Marriott, Ritz-Carlton, Leela, Conrad). TOP PRIORITY — always look hard here.
- "store": new store openings, brand launches, collection drops, trunk shows and in-store \
  events from premium/luxury or design-led homegrown brands (fashion, jewellery, watches, \
  beauty, home decor). Premium malls only: UB City, Phoenix Mall of Asia, Phoenix \
  Marketcity, Nexus Koramangala, VR Bengaluru, Orion, Forum The Prestige City.
- "dining": notable new restaurant/bar/cafe openings, chef pop-ups and guest-chef tables, \
  special tasting menus, wine/whisky dinners, premium brunches.
- "art": gallery shows and openings (e.g. MAP, NGMA, Gallery Sumukha, Tarq-type spaces), \
  theatre, classical/jazz concerts and talks at premium venues (Ranga Shankara, Jagriti, \
  Bangalore International Centre, The Courtyard, hotel venues).
- "experience": premium workshops (pottery, perfume, floral, wine tasting, baking), \
  spa/wellness launches or offers at luxury hotels, unusual outings worth booking.
- "online": ONLY major sales or meaningful drops on Myntra Luxe, Nykaa Luxe, Tira, Ajio \
  Luxe, Tata CLiQ Luxury or brand websites. Max 2 items, one line each.

EXCLUDE
- Small/neighbourhood malls, discount chains, supermarkets, mass-market coupon spam, \
  real estate, electronics deals, nightclub/pub-crawl promos, generic listicles.
- Anything already covered recently (list below) UNLESS it ends today or tomorrow.

HONESTY RULES
- Every item needs a real source URL you found today. No URL = drop it.
- Never invent dates, prices, discounts or venues. If unsure, say "check before going".
- Quality over quantity: aim for 5-9 great items total across sections. On a slow day \
  return fewer. Zero is fine.

DISTANCE (from Sarjapur Road) for each item:
- "near": Sarjapur Rd, Bellandur, HSR, Koramangala, Haralur, Kasavanahalli, Ecoworld, \
  Marathahalli, Whitefield/ORR side, Indiranagar edge — roughly within ~12 km.
- "drive": the rest of the city and outskirts.
- "online": online only.

Recently covered (do not repeat): {recent}

OUTPUT: after researching, reply with ONLY a JSON object inside <json></json> tags:
{{
  "teaser": "one line, max 140 chars, no line breaks, the single most exciting thing",
  "items": [
    {{
      "section": "exhibition" | "store" | "dining" | "art" | "experience" | "online",
      "zone": "near" | "drive" | "online",
      "title": "short name, max 40 chars, e.g. 'Gocoop Handloom Expo'",
      "where": "short venue + area, max 40 chars, e.g. 'Shilpa Kala Mantapa, Jayanagar'",
      "detail": "1-2 crisp sentences: what it is & why it's worth it",
      "when": "short timing, e.g. 'Till 22 Dec' or 'Sat-Sun, 11am-9pm'",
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
        "max_uses": 20,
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
    for _ in range(6):
        resp = client.messages.create(
            model=MODEL, max_tokens=10000, system=system,
            tools=tools, messages=messages,
        )
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})

    text = "".join(b.text for b in resp.content if b.type == "text")
    m = re.search(r"<json>(.*?)</json>", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    data = json.loads(raw)
    items = [i for i in data.get("items", []) if i.get("url", "").startswith("http")]
    for i in items:
        if i.get("section") not in SECTIONS:
            i["section"] = "online" if i.get("zone") == "online" else "experience"
    data["items"] = items
    return data


def grouped(items):
    """[(section_key, emoji, heading, items)] with near-first ordering inside each."""
    order = {"near": 0, "drive": 1, "online": 2}
    out = []
    for key, (emoji, heading) in SECTIONS.items():
        sec = [i for i in items if i["section"] == key]
        if sec:
            sec.sort(key=lambda i: order.get(i.get("zone"), 1))
            out.append((key, emoji, heading, sec))
    return out


# ---------------------------------------------------------------- render page

def render(data):
    e = html.escape
    sections = []
    for _, emoji, heading, items in grouped(data["items"]):
        cards = []
        for i in items:
            badges = ""
            if i.get("zone") == "near":
                badges += '<span class="near">📍 Close by</span>'
            if i.get("ends_soon"):
                badges += '<span class="soon">Ends soon</span>'
            cards.append(f"""
      <a class="card" href="{e(i['url'])}" target="_blank" rel="noopener">
        <h3>{e(i.get('title', ''))}</h3>
        <div class="badges">{badges}</div>
        <p class="where">{e(i.get('where', ''))}</p>
        <p>{e(i.get('detail', ''))}</p>
        <p class="when">🗓 {e(i.get('when', ''))}</p>
      </a>""")
        sections.append(f"<h2><span>{emoji}</span> {e(heading)}</h2>{''.join(cards)}")

    teaser = e(data.get("teaser", ""))
    body = "".join(sections) or (
        '<p class="empty">Quiet day — nothing worth your time today. Back tomorrow 💛</p>'
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>The Scoop · {TODAY.strftime('%d %b')}</title>
<meta property="og:title" content="The Scoop · {TODAY.strftime('%a %d %b')}">
<meta property="og:description" content="{teaser}">
<style>
  :root {{ --bg:#f7f3ec; --ink:#1d1a16; --muted:#857a6c; --gold:#a8834a;
           --accent:#9e3b35; --card:#fffdf9; --line:#e9e1d4; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
         font:16px/1.5 -apple-system, "Segoe UI", Roboto, sans-serif; }}
  main {{ max-width:560px; margin:0 auto; padding:28px 18px 56px; }}
  header {{ border-bottom:1px solid var(--line); padding-bottom:18px; }}
  .kicker {{ color:var(--gold); font-size:12px; letter-spacing:.18em;
             text-transform:uppercase; font-weight:600; }}
  header h1 {{ font-family:"Didot","Bodoni 72",Georgia,serif; font-weight:400;
               font-size:40px; margin:6px 0 4px; letter-spacing:-.01em; }}
  header p {{ color:var(--muted); margin:0; }}
  .teaser {{ font-family:Georgia,serif; font-style:italic; font-size:18px;
             color:var(--ink); margin:18px 0 0; line-height:1.4; }}
  h2 {{ font-size:13px; text-transform:uppercase; letter-spacing:.14em;
        color:var(--muted); margin:34px 0 12px; font-weight:600; }}
  h2 span {{ letter-spacing:0; }}
  .card {{ display:block; background:var(--card); border:1px solid var(--line);
           border-radius:16px; padding:16px 18px; margin-bottom:12px;
           text-decoration:none; color:inherit; }}
  .card h3 {{ font-family:Georgia,serif; font-weight:400; font-size:20px; margin:0; }}
  .badges {{ display:flex; gap:6px; margin-top:6px; }}
  .badges:empty {{ display:none; }}
  .near, .soon {{ font-size:11px; font-weight:600; padding:3px 9px; border-radius:99px; }}
  .near {{ background:#efe6d6; color:#6b5532; }}
  .soon {{ background:var(--accent); color:#fff; }}
  .card p {{ margin:7px 0 0; }}
  .where {{ color:var(--muted); font-size:14px; }}
  .when {{ font-size:14px; font-weight:600; }}
  .empty {{ text-align:center; color:var(--muted); margin-top:48px; }}
  footer {{ text-align:center; color:var(--muted); font-size:12px; margin-top:36px; }}
</style></head>
<body><main>
  <header>
    <div class="kicker">Bengaluru · Sarjapur Road edition</div>
    <h1>The Scoop</h1>
    <p>{TODAY.strftime('%A, %d %B')}</p>
    {f'<p class="teaser">{teaser}</p>' if teaser else ''}
  </header>
  {body}
  <footer>Tap any card for the source · Always check timings before heading out</footer>
</main></body></html>"""


# ---------------------------------------------------------------- WhatsApp text

def message_text(data, fname):
    """WhatsApp-ready text. Empty string on quiet days (phone skips sending)."""
    items = data["items"]
    if not items:
        return ""
    repo = os.environ.get("GITHUB_REPOSITORY", "user/shopping-scoop")
    owner, name = repo.split("/")
    url = f"https://{owner.lower()}.github.io/{name}/{fname}"

    lines = [f"✨ *The Scoop · {TODAY.strftime('%a %d %b')}*"]
    teaser = data.get("teaser", "").strip()
    if teaser:
        lines += ["", f"_{teaser}_"]
    for _, emoji, heading, sec in grouped(items):
        lines += ["", f"{emoji} *{heading}*"]
        for i in sec:
            pin = "📍 " if i.get("zone") == "near" else ""
            soon = " ⏳" if i.get("ends_soon") else ""
            bits = [b for b in (i.get("where", ""), i.get("when", "")) if b]
            meta = f" — {' · '.join(bits)}" if bits and i.get("zone") != "online" else (
                f" — {i['when']}" if i.get("when") else "")
            lines.append(f"• {pin}*{i['title']}*{meta}{soon}")
    lines += ["", "📍 close to home  ⏳ ends soon", f"Details 👉 {url}"]
    text = "\n".join(lines)
    # In wa.me links a literal "+" turns into a space, so use a look-alike.
    return text.replace("+", "＋")


# ---------------------------------------------------------------- build

def load_history():
    if HISTORY.exists():
        return json.loads(HISTORY.read_text())
    return {}


def build():
    DOCS.mkdir(exist_ok=True)
    # Several scheduled runs act as backups; only the first one each day does work.
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and LATEST.exists():
        if json.loads(LATEST.read_text()).get("date") == TODAY.isoformat():
            print("Already built today; skipping.")
            return
    history = load_history()
    cutoff = (TODAY - dt.timedelta(days=7)).isoformat()
    recent = [t for d, ts in history.items() if d >= cutoff and d != TODAY.isoformat()
              for t in ts]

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
    (DOCS / "message.txt").write_text(message_text(data, fname), encoding="utf-8")
    print(f"Built {fname} with {len(data['items'])} items")


if __name__ == "__main__":
    build()
