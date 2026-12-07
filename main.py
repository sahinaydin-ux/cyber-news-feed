import os
import json
import time
import re
import html
import pytz
from datetime import datetime, timedelta
from jinja2 import Template
import feedparser
from google import genai

# --- 1. CONFIGURATION ---
GITHUB_REPO = "https://github.com/sahinaydin-ux/cyber-news-feed"
DATA_FILE = "data/articles.json"
MAX_HISTORY = 600
GEMINI_MODEL = "gemini-3.5-flash-lite"

# KAYNAK YAPILANDIRMASI (İsim: RSS/Atom Linki)
# Kurumsal BT, Bulut/Kimlik, Üretim/OT ve Tedarik Zinciri odaklı kaynaklar
FEED_CONFIG = {
    "CISA Advisories": "https://www.cisa.gov/cybersecurity-advisories/all.xml",
    "CISA ICS (OT)": "https://us-cert.cisa.gov/ics/advisories/advisories.xml",
    "MSRC Updates": "https://api.msrc.microsoft.com/update-guide/rss",
    "The Hacker News": "https://feeds.feedburner.com/TheHackersNews",
    "BleepingComputer": "https://www.bleepingcomputer.com/feed/",
    "Google Security": "https://feeds.feedburner.com/GoogleOnlineSecurityBlog",
    "The Register": "https://www.theregister.com/security/headlines.atom",
    "SANS ISC": "https://isc.sans.edu/rssfeed_full.xml",
    "Krebs on Security": "https://krebsonsecurity.com/feed/",
    "Schneier on Security": "https://www.schneier.com/feed/atom/",
    "Palo Alto Unit 42": "https://unit42.paloaltonetworks.com/feed/",
    "Trend Micro": "https://blog.trendmicro.com/category/trendlabs-security-intelligence/feed/",
    "Dark Reading": "https://www.darkreading.com/rss.xml",
    "Threatpost": "https://threatpost.com/feed/",
    "Exploit-DB": "https://www.exploit-db.com/rss.xml"
}

# Ön Eleme Gürültü Anahtar Kelimeleri (Tüketici/oyun/kripto/promosyon gürültüsü)
NOISE_KEYWORDS = [
    "giveaway", "coupon", "discount", "sale ends", "black friday", "cyber monday",
    "fortnite", "playstation", "xbox", "steam sale", "movie", "netflix",
    "airdrop", "memecoin", "nft drop", "sponsored", "webinar invite"
]

# --- 2. HTML TEMPLATE (Frontend) ---
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Executive Cyber Threat Intel</title>
    <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&family=Inter:wght@400;600&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css">
    <style>
        :root {
            --bg-color: #0d1117;
            --card-bg: #161b22;
            --text-main: #c9d1d9;
            --text-muted: #8b949e;
            --border: #30363d;
            --accent: #00ff41;
            --accent-glow: rgba(0, 255, 65, 0.2);
            --danger: #ff003c;
            --sun-color: #f39c12;
            --source-badge-bg: #1f6feb;
        }

        body.light-mode {
            --bg-color: #f6f8fa;
            --card-bg: #ffffff;
            --text-main: #24292f;
            --text-muted: #57606a;
            --border: #d0d7de;
            --accent: #1f883d;
            --accent-glow: rgba(31, 136, 61, 0.1);
            --source-badge-bg: #0969da;
        }

        body {
            background-color: var(--bg-color);
            color: var(--text-main);
            font-family: 'Inter', sans-serif;
            margin: 0;
            padding: 0;
            transition: background-color 0.3s, color 0.3s;
            display: flex;
            flex-direction: column;
            min-height: 100vh;
        }

        .container { max-width: 1000px; margin: 0 auto; padding: 20px; flex: 1; width: 100%; box-sizing: border-box; }

        header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding-bottom: 20px;
            border-bottom: 1px solid var(--border);
            margin-bottom: 20px;
        }
        h1 {
            font-family: 'JetBrains Mono', monospace;
            color: var(--accent);
            margin: 0;
            font-size: 1.8rem;
            text-shadow: 0 0 5px var(--accent-glow);
        }
        .header-controls { display: flex; gap: 15px; align-items: center; }
        .icon-btn {
            background: none;
            border: 1px solid var(--border);
            color: var(--text-main);
            padding: 8px 12px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 1.1rem;
            transition: all 0.2s;
            text-decoration: none;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .icon-btn:hover { border-color: var(--accent); color: var(--accent); }
        .fa-sun { color: var(--sun-color); filter: drop-shadow(0 0 3px var(--sun-color)); }

        .controls-bar { display: flex; flex-direction: column; gap: 15px; margin-bottom: 30px; }
        .filter-container { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
        .filter-label { font-size: 0.8rem; color: var(--text-muted); font-family: 'JetBrains Mono', monospace; font-weight: bold; margin-right: 5px; }
        .filter-btn {
            background-color: var(--card-bg);
            border: 1px solid var(--border);
            color: var(--text-muted);
            padding: 6px 12px;
            border-radius: 4px;
            cursor: pointer;
            font-size: 0.85rem;
            font-weight: 600;
            transition: 0.2s;
        }
        .filter-btn:hover, .filter-btn.active { background-color: var(--accent); color: #000; border-color: var(--accent); }
        .filter-btn.zeroday-btn { border-color: var(--danger); color: var(--danger); }
        .filter-btn.zeroday-btn:hover, .filter-btn.zeroday-btn.active { background-color: var(--danger); color: #fff; }

        .grid { display: flex; flex-direction: column; gap: 20px; }
        .card {
            background-color: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: 6px;
            padding: 20px;
            display: flex;
            flex-direction: column;
            position: relative;
            transition: transform 0.2s;
            overflow: hidden;
            border-left: 4px solid var(--accent);
        }
        .card:hover { transform: translateX(5px); box-shadow: 0 5px 15px rgba(0,0,0,0.2); border-color: var(--accent); }

        .zeroday-banner {
            background-color: var(--danger);
            color: #fff;
            font-size: 0.7rem;
            font-weight: bold;
            padding: 4px 8px;
            position: absolute;
            top: 0;
            right: 0;
            border-bottom-left-radius: 6px;
            animation: pulse 1.5s infinite;
        }
        @keyframes pulse { 0% { opacity: 1; } 50% { opacity: 0.7; } 100% { opacity: 1; } }

        .meta { display: flex; gap: 15px; margin-bottom: 8px; font-size: 0.75rem; font-family: 'JetBrains Mono', monospace; align-items: center; }
        .source-badge { font-weight: bold; text-transform: uppercase; letter-spacing: 0.5px; color: var(--source-badge-bg); }
        .date-badge { color: var(--text-muted); }

        h2 { font-size: 1.2rem; margin: 0 0 12px 0; line-height: 1.3; }
        h2 a { color: var(--text-main); text-decoration: none; }
        h2 a:hover { color: var(--accent); text-decoration: underline; }

        .summary { font-size: 0.94rem; line-height: 1.65; color: var(--text-main); margin-bottom: 15px; }
        .summary p { margin: 6px 0; }
        .summary strong { color: var(--accent); font-family: 'JetBrains Mono', monospace; font-size: 0.85rem; }

        .card-footer {
            border-top: 1px solid var(--border);
            padding-top: 12px;
            display: flex;
            justify-content: flex-end;
            align-items: center;
        }
        .share-links { display: flex; gap: 15px; }
        .share-icon { color: var(--text-muted); font-size: 1.1rem; transition: 0.2s; }
        .share-icon:hover { color: var(--accent); transform: scale(1.1); }

        .no-content {
            display: none;
            text-align: center;
            padding: 40px;
            background: var(--card-bg);
            border: 1px dashed var(--border);
            border-radius: 6px;
            color: var(--text-muted);
            font-family: 'JetBrains Mono', monospace;
        }

        .pagination { display: flex; justify-content: center; gap: 10px; margin-top: 40px; }
        .page-btn {
            background: var(--card-bg);
            border: 1px solid var(--border);
            color: var(--text-main);
            padding: 8px 16px;
            border-radius: 4px;
            cursor: pointer;
            font-weight: bold;
        }
        .page-btn:hover { border-color: var(--accent); color: var(--accent); }
        .page-btn:disabled { opacity: 0.5; cursor: not-allowed; border-color: var(--border); color: var(--text-muted); }
        .page-info { align-self: center; font-family: 'JetBrains Mono', monospace; font-size: 0.9rem; }

        footer { margin-top: 50px; text-align: center; color: var(--text-muted); font-size: 0.85rem; padding-bottom: 20px; }
        .heart { color: #ff003c; animation: beat 1s infinite alternate; display: inline-block; }

        .export-btn {
            background-color: var(--card-bg);
            border: 1px solid var(--accent);
            color: var(--accent);
            padding: 6px 12px;
            border-radius: 4px;
            cursor: pointer;
            font-weight: bold;
        }
        .export-btn:hover { background-color: var(--accent); color: #000; }
    </style>
</head>
<body>

<div class="container">
    <header>
        <div>
            <h1>/// CYBER_INTEL_FEED</h1>
            <small style="font-family: 'JetBrains Mono', monospace; color: var(--text-muted);">
                Status: <span style="color:var(--accent)">ONLINE</span> | {{ last_updated }}
            </small>
        </div>
        <div class="header-controls">
            <button class="icon-btn" id="themeToggle"><i class="fas fa-sun"></i></button>
            <a href="{{ github_repo }}" target="_blank" class="icon-btn" title="Go to Repo"><i class="fab fa-github"></i></a>
        </div>
    </header>

    <div class="controls-bar">
        <div class="filter-container">
            <span class="filter-label">SOURCES:</span>
            <button class="filter-btn active" onclick="applyFilter('all', event)">ALL</button>
            <button class="filter-btn zeroday-btn" onclick="applyFilter('zeroday', event)">ZERO DAY</button>

            {% for source_name in all_sources %}
            <button class="filter-btn" onclick="applyFilter('{{ source_name }}', event)">{{ source_name }}</button>
            {% endfor %}
        </div>

        <div style="display:flex; justify-content:flex-end; margin-top:10px;">
            <button class="export-btn" onclick="exportToExcel()"><i class="fas fa-file-excel"></i> Export CSV</button>
        </div>
    </div>

    <div class="grid" id="newsGrid">
        {% for item in items %}
        <article class="card"
                 data-source="{{ item.source }}"
                 data-zeroday="{{ 'true' if item.is_zeroday else 'false' }}">

            {% if item.is_zeroday %}<div class="zeroday-banner">⚠️ ZERO-DAY DETECTED</div>{% endif %}

            <div class="meta">
                <span class="source-badge">{{ item.source }}</span>
                <span class="date-badge"> | {{ item.date }}</span>
            </div>
            <h2><a href="{{ item.link }}" target="_blank">{{ item.title }}</a></h2>
            <div class="summary">{{ item.summary | safe }}</div>

            <div class="card-footer">
                <div class="share-links">
                    <a href="https://wa.me/?text={{ item.link }}" target="_blank" class="share-icon"><i class="fab fa-whatsapp"></i></a>
                    <a href="https://www.linkedin.com/sharing/share-offsite/?url={{ item.link }}" target="_blank" class="share-icon"><i class="fab fa-linkedin"></i></a>
                    <a href="https://twitter.com/intent/tweet?text={{ item.title }}&url={{ item.link }}" target="_blank" class="share-icon"><i class="fa-brands fa-x-twitter"></i></a>
                    <a href="mailto:?subject=Cyber Intel&body={{ item.title }} - {{ item.link }}" class="share-icon"><i class="fas fa-envelope"></i></a>
                </div>
            </div>
        </article>
        {% endfor %}
    </div>

    <div id="noContentMsg" class="no-content">
        <i class="fas fa-inbox" style="font-size: 2rem; margin-bottom: 10px; display:block;"></i>
        No current content available for this source.
    </div>

    <div class="pagination" id="paginationControls">
        <button class="page-btn" onclick="changePage(-1)" id="prevBtn">&lt; Previous</button>
        <span class="page-info" id="pageInfo">Page 1</span>
        <button class="page-btn" onclick="changePage(1)" id="nextBtn">Next &gt;</button>
    </div>

    <footer>
        Developed by <a href="{{ github_repo }}" style="color:var(--text-main);text-decoration:none;font-weight:bold;">Merve Guler</a>
        <span class="heart">🩷</span>
    </footer>
</div>

<script>
    const cards = Array.from(document.querySelectorAll('.card'));
    const itemsPerPage = 9;
    let currentPage = 1;
    let filteredCards = cards;

    const toggleBtn = document.getElementById('themeToggle');
    const icon = toggleBtn.querySelector('i');
    const body = document.body;

    if (localStorage.getItem('theme') === 'light') {
        body.classList.add('light-mode');
        icon.classList.replace('fa-sun', 'fa-moon');
        icon.style.color = "";
    }

    toggleBtn.addEventListener('click', () => {
        body.classList.toggle('light-mode');
        if (body.classList.contains('light-mode')) {
            icon.classList.replace('fa-sun', 'fa-moon');
            icon.style.color = "";
            localStorage.setItem('theme', 'light');
        } else {
            icon.classList.replace('fa-moon', 'fa-sun');
            icon.style.color = "#f39c12";
            localStorage.setItem('theme', 'dark');
        }
    });

    function applyFilter(criteria, ev) {
        document.querySelectorAll('.filter-btn').forEach(btn => btn.classList.remove('active'));
        if (ev && ev.target) {
            ev.target.classList.add('active');
        }

        filteredCards = cards.filter(card => {
            const source = card.getAttribute('data-source');
            const isZeroDay = card.getAttribute('data-zeroday') === 'true';

            if (criteria === 'all') return true;
            if (criteria === 'zeroday') return isZeroDay;
            if (source === criteria) return true;
            return false;
        });

        const noContentMsg = document.getElementById('noContentMsg');
        const grid = document.getElementById('newsGrid');

        if (filteredCards.length === 0) {
            noContentMsg.style.display = 'block';
            grid.style.display = 'none';
        } else {
            noContentMsg.style.display = 'none';
            grid.style.display = 'flex';
        }

        currentPage = 1;
        renderPagination();
    }

    function renderPagination() {
        const totalPages = Math.ceil(filteredCards.length / itemsPerPage);
        cards.forEach(card => card.style.display = 'none');

        const start = (currentPage - 1) * itemsPerPage;
        const end = start + itemsPerPage;
        const pageItems = filteredCards.slice(start, end);

        pageItems.forEach(card => card.style.display = 'flex');

        document.getElementById('pageInfo').innerText = `Page ${currentPage} of ${totalPages || 1}`;
        document.getElementById('prevBtn').disabled = currentPage === 1;
        document.getElementById('nextBtn').disabled = currentPage >= totalPages;
        document.getElementById('paginationControls').style.display = (filteredCards.length > 0 && totalPages > 1) ? 'flex' : 'none';
    }

    function changePage(direction) {
        currentPage += direction;
        renderPagination();
        window.scrollTo(0, 0);
    }

    function exportToExcel() {
        let csv = "Source,Date,Title,Link,Summary\\n";
        filteredCards.forEach(card => {
            const src = card.getAttribute('data-source');
            const date = card.querySelector('.meta span:last-child').innerText.replace('| ', '');
            const title = card.querySelector('h2 a').innerText.replace(/,/g, '');
            const link = card.querySelector('h2 a').href;
            const sum = card.querySelector('.summary').innerText.replace(/\\n/g, ' ').replace(/,/g, '');
            csv += `${src},${date},${title},${link},"${sum}"\\n`;
        });
        const link = document.createElement("a");
        link.href = encodeURI("data:text/csv;charset=utf-8," + csv);
        link.download = "cyber_intel_report.csv";
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    }

    renderPagination();
</script>
</body>
</html>
"""

# --- 3. BACKEND LOGIC ---

def clean_html(raw_html):
    """Remove HTML tags, decode HTML entities, and cut cleanly."""
    cleanr = re.compile('<.*?>')
    cleantext = re.sub(cleanr, '', raw_html or '')
    cleantext = html.unescape(html.unescape(cleantext))
    cleantext = re.sub(r'\s+', ' ', cleantext).strip()
    if len(cleantext) > 500:
        return cleantext[:500].rsplit(' ', 1)[0] + "..."
    return cleantext

def is_noise_item(title, summary_text):
    """Pre-filter obvious low-value/consumer/promotional noise."""
    combined = f"{title} {summary_text}".lower()
    return any(kw in combined for kw in NOISE_KEYWORDS)

def is_structured_summary(summary_html):
    """Check whether an article already has the 4-part executive format."""
    if not summary_html:
        return False
    return ("Business & Sector Impact" in summary_html) and ("Recommended Action" in summary_html)

def format_structured_html(raw_ai_text):
    """Convert structured plain lines into clean HTML blocks."""
    lines = [line.strip() for line in raw_ai_text.strip().splitlines() if line.strip()]
    html_parts = []
    for line in lines:
        if ":" in line:
            label, content = line.split(":", 1)
            if any(k in label.lower() for k in ["severity", "summary", "impact", "action"]):
                html_parts.append(f"<p><strong>{html.escape(label.strip())}:</strong> {html.escape(content.strip())}</p>")
                continue
        html_parts.append(f"<p>{html.escape(line)}</p>")
    return "".join(html_parts) if html_parts else f"<p>{html.escape(raw_ai_text.strip())}</p>"

def load_history():
    """Load existing articles from JSON."""
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_history(articles):
    """Save articles to JSON."""
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(articles, f, ensure_ascii=False, indent=4)

def fetch_rss_feeds():
    """Fetch, pre-filter noise, and parse RSS feeds."""
    articles = []
    utc_now = datetime.now(pytz.utc)
    time_limit = utc_now - timedelta(hours=24)

    print("[-] Scanning RSS Feeds...")
    zeroday_keywords = ['0-day', 'zero-day', 'zero day', 'actively exploited', 'kev', 'cve-']

    for name, url in FEED_CONFIG.items():
        try:
            feed = feedparser.parse(url)
            source_name = name

            for entry in feed.entries:
                if hasattr(entry, 'published_parsed') and entry.published_parsed:
                    pub_date = datetime(*entry.published_parsed[:6], tzinfo=pytz.utc)
                elif hasattr(entry, 'updated_parsed') and entry.updated_parsed:
                    pub_date = datetime(*entry.updated_parsed[:6], tzinfo=pytz.utc)
                else:
                    continue

                if pub_date > time_limit:
                    title = html.unescape(entry.get('title', '').strip())
                    raw_summary = entry.get('summary', entry.get('description', ''))
                    clean_summary = clean_html(raw_summary)

                    if not title or is_noise_item(title, clean_summary):
                        continue

                    is_zeroday = any(k in title.lower() or k in clean_summary.lower() for k in zeroday_keywords)

                    articles.append({
                        "source": source_name,
                        "title": title,
                        "link": entry.get('link', ''),
                        "raw_summary": clean_summary,
                        "summary": "",
                        "date": pub_date.strftime("%Y-%m-%d %H:%M"),
                        "timestamp": pub_date.isoformat(),
                        "is_zeroday": is_zeroday,
                        "processed": False
                    })
        except Exception as e:
            print(f"[!] Error processing {name}: {e}")

    return articles

def process_ai_summaries(articles_to_process):
    """Filter noise and generate structured executive briefs in English using google-genai SDK."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("[!] No GEMINI_API_KEY found. Skipping AI.")
        for art in articles_to_process:
            if not art.get("summary"):
                art["summary"] = f"<p><strong>Summary:</strong> {html.escape(art['raw_summary'])}</p>"
        return articles_to_process

    client = genai.Client(api_key=api_key)

    kept_articles = []
    total = len(articles_to_process)
    print(f"[-] Evaluating & summarizing {total} articles with AI ({GEMINI_MODEL})...")

    for idx, article in enumerate(articles_to_process, start=1):
        try:
            print(f"    [{idx}/{total}] Analyzing: {article['title'][:45]}...")
            prompt = (
                "You are a cybersecurity threat intelligence advisor briefing corporate executives "
                "across manufacturing/OT, supply chain/logistics, cloud/identity, and enterprise IT.\n"
                "Step 1 (Noise Filter): If this item is consumer gadget gossip, gaming, crypto hype, "
                "marketing fluff, or irrelevant to enterprise risk, respond ONLY with: SKIP_NOISE\n"
                "Step 2 (Executive Structured Output in English): Otherwise, respond in clear, plain, "
                "executive-friendly English (avoid unnecessary deep jargon) using EXACTLY these 4 lines:\n"
                "Severity: <Critical | High | Medium | Low>\n"
                "Summary: <1-2 concise sentences explaining what happened>\n"
                "Business & Sector Impact: <1-2 sentences on potential impact on industrial/OT operations, "
                "supply chain/logistics, cloud/identity, or corporate systems>\n"
                "Recommended Action: <1 concise actionable step for leadership or security teams>\n\n"
                f"Title: {article['title']}\n"
                f"Details: {article['raw_summary']}"
            )

            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt
            )
            ai_output = (response.text or "").strip()

            if "SKIP_NOISE" in ai_output.upper():
                print("        -> Filtered out as noise by AI.")
                time.sleep(2)
                continue

            article["summary"] = format_structured_html(ai_output)
            article["processed"] = True
            kept_articles.append(article)

            time.sleep(4)

        except Exception as e:
            print(f"    [!] AI Error: {e}")
            if not article.get("summary"):
                article["summary"] = f"<p><strong>Summary:</strong> {html.escape(article['raw_summary'])}</p>"
            article["processed"] = True
            kept_articles.append(article)

    return kept_articles

def main():
    history = load_history()
    history_by_link = {item['link']: item for item in history if item.get('link')}

    fresh_news = fetch_rss_feeds()
    new_unique_news = [item for item in fresh_news if item.get('link') and item['link'] not in history_by_link]

    unstructured_existing = [
        item for item in history
        if not is_structured_summary(item.get("summary", "")) and not is_noise_item(item.get("title", ""), item.get("raw_summary", ""))
    ]
    unstructured_links = {item.get("link") for item in unstructured_existing if item.get("link")}

    work_queue = new_unique_news + unstructured_existing

    if work_queue:
        print(f"[*] Processing {len(work_queue)} articles ({len(new_unique_news)} new, {len(unstructured_existing)} unstructured).")
        processed_items = process_ai_summaries(work_queue)
        processed_by_link = {item['link']: item for item in processed_items if item.get('link')}

        updated_history = []
        for old_item in history:
            link = old_item.get("link")
            if link in unstructured_links:
                if link in processed_by_link:
                    updated_history.append(processed_by_link[link])
            else:
                updated_history.append(old_item)

        full_list = processed_items + updated_history
        deduped = {}
        for item in full_list:
            key = item.get("link") or item.get("title")
            if key and key not in deduped:
                deduped[key] = item

        final_list = list(deduped.values())
        final_list.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
        final_list = final_list[:MAX_HISTORY]
        save_history(final_list)
        print(f"[*] Database updated. Total articles: {len(final_list)}")
    else:
        print("[*] No new or unstructured articles found. Generating page from history.")
        final_list = history

    template = Template(HTML_TEMPLATE)
    output_html = template.render(
        items=final_list,
        last_updated=datetime.now().strftime("%Y-%m-%d %H:%M UTC"),
        github_repo=GITHUB_REPO,
        all_sources=list(FEED_CONFIG.keys())
    )

    with open("index.html", "w", encoding="utf-8") as f:
        f.write(output_html)

    print("[+] index.html generated successfully.")

if __name__ == "__main__":
    main()
