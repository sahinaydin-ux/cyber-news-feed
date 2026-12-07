import os
import json
import time
import re
import pytz
from datetime import datetime, timedelta
from jinja2 import Template
import feedparser
from google import genai

# --- 1. CONFIGURATION ---
GITHUB_REPO = "https://github.com/sahinaydin-ux/cyber-news-feed"
DATA_FILE = "data/articles.json"
MAX_HISTORY = 600
GEMINI_MODEL = "gemini-2.5-flash"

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
HTML_TEMPLATE = """
<!DOCTYPE html>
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
            display: flex; flex-direction: column; min-height: 100vh;
        }

        .container { max-width: 1000px; margin: 0 auto; padding: 20px; flex: 1; width: 100%; }

        header {
            display: flex; justify-content: space-between; align-items: center;
            padding-bottom: 20px; border-bottom: 1px solid var(--border); margin-bottom: 20px;
        }
        h1 {
            font-family: 'JetBrains Mono', monospace; color: var(--accent); margin: 0;
            font-size: 1.8rem; text-shadow: 0 0 5px var(--accent-glow);
        }
        .header-controls { display: flex; gap: 15px; align-items: center; }
        .icon-btn {
            background: none; border: 1px solid var(--border); color: var(--text-main);
            padding: 8px 12px; border-radius: 6px; cursor: pointer; font-size: 1.1rem; transition: all 0.2s;
            text-decoration: none; display: flex; align-items: center; justify-content: center;
        }
        .icon-btn:hover { border-color: var(--accent); color: var(--accent); }
        .fa-sun { color: var(--sun-color); filter: drop-shadow(0 0 3px var(--sun-color)); }

        .controls-bar { display: flex; flex-direction: column; gap: 15px; margin-bottom: 30px; }
        .filter-container { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
        .filter-label { font-size: 0.8rem; color: var(--text-muted); font-family: 'JetBrains Mono', monospace; font-weight: bold; margin-right: 5px; }
        .filter-btn {
            background-color: var(--card-bg); border: 1px solid var(--border); color: var(--text-muted);
            padding: 6px 12px; border-radius: 4px; cursor: pointer; font-size: 0.85rem; font-weight: 600; transition: 0.2s;
        }
        .filter-btn:hover, .filter-btn.active { background-color: var(--accent); color: #000; border-color: var(--accent); }
        .filter-btn.zeroday-btn { border-color: var(--danger); color: var(--danger); }
        .filter-btn.zeroday-btn:hover, .filter-btn.zeroday-btn.active { background-color: var(--danger); color: #fff; }

        .grid { display: flex; flex-direction: column; gap: 20px; }
        .card {
            background-color: var(--card-bg); border: 1px solid var(--border); border-radius: 6px;
            padding: 20px; display: flex; flex-direction: column; position: relative;
            transition: transform 0.2s; overflow: hidden; border-left: 4px solid var(--accent);
        }
        .card:hover { transform: translateX(5px); box-shadow: 0 5px 15px rgba(0,0,0,0.2); border-color: var(--accent); }
        
        .zeroday-banner {
            background-color: var(--danger); color: #fff; font-size: 0.7rem; font-weight: bold;
            padding: 4px 8px; position: absolute; top: 0; right: 0;
            border-bottom-left-radius: 6px; animation: pulse 1.5s infinite;
        }
        @keyframes pulse { 0% { opacity: 1; } 50% { opacity: 0.7; } 100% { opacity: 1; } }

        .meta { display: flex; gap: 15px; margin-bottom: 8px; font-size: 0.75rem; font-family: 'JetBrains Mono'; align-items: center;}
        .source-badge { font-weight: bold; text-transform: uppercase; letter-spacing: 0.5px; color: var(--source-badge-bg); }
        .date-badge { color: var(--text-muted); }
        
        h2 { font-size: 1.2rem; margin: 0 0 12px 0; line-height: 1.3; }
        h2 a { color: var(--text-main); text-decoration: none; }
        h2 a:hover { color: var(--accent); text-decoration: underline; }
        
        .summary { font-size: 0.94rem; line-height: 1.65; color: var(--text-main); margin-bottom: 15px; }
        .summary p { margin: 6px 0; }
        .summary strong { color: var(--accent); font-family: 'JetBrains Mono', monospace; font-size: 0.85rem; }

        .card-footer {
            border-top: 1px solid var(--border); padding-top: 12px;
            display: flex; justify-content: flex-end; align-items: center;
        }
        .share-links { display: flex; gap: 15px; }
        .share-icon { color: var(--text-muted); font-size: 1.1rem; transition: 0.2s; }
        .share-icon:hover { color: var(--accent); transform: scale(1.1); }
        
        .no-content {
            display: none; text-align: center; padding: 40px;
            background: var(--card-bg); border: 1px dashed var(--border);
            border-radius: 6px; color: var(--text-muted); font-family: 'JetBrains Mono';
        }

        .pagination { display: flex; justify-content: center; gap: 10px; margin-top: 40px; }
        .page-btn {
            background: var(--card-bg); border: 1px solid var(--border); color: var(--text-main);
            padding: 8px 16px; border-radius: 4px; cursor: pointer; font-weight: bold;
        }
        .page-btn:hover { border-color: var(--accent); color: var(--accent); }
        .page-btn:disabled { opacity: 0.5; cursor: not-allowed; border-color: var(--border); color: var(--text-muted); }
        .page-info { align-self: center; font-family: 'JetBrains Mono'; font-size: 0.9rem; }

        footer { margin-top: 50px; text-align: center; color: var(--text-muted); font-size: 0.85rem; padding-bottom: 20px; }
        .heart { color: #ff003c; animation: beat 1s infinite alternate; display: inline-block; }
        
        .export-btn {
            background-color: var(--card-bg); border: 1px solid var(--accent); color: var(--accent);
            padding: 6px 12px; border-radius: 4px; cursor: pointer; font-weight: bold;
        }
        .export-btn:hover { background-color: var(--accent); color: #000; }
    </style>
</head>
<body>

<div class="container">
    <header>
        <div>
            <h1>/// CYBER_INTEL_FEED</h1>
            <small style="font-family: 'JetBrains Mono'; color: var(--text-muted);">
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
            <button class="filter-btn active" onclick="applyFilter('all')">ALL</button>
            <button class="filter-btn zeroday-btn" onclick="applyFilter('zeroday')">ZERO DAY</button>
            
            {% for source_name in all_sources %}
            <button class="filter-btn" onclick="applyFilter('{{ source_name }}')">{{ source_name }}</button>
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
        <button class="page-btn" onclick="changePage(-1)" id="prevBtn">< Previous</button>
        <span class="page-info" id="pageInfo">Page 1</span>
        <button class="page-btn" onclick="changePage(1)" id="nextBtn">Next ></button>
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
        body.classList.
