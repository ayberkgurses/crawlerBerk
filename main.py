import asyncio
import sqlite3
from contextlib import asynccontextmanager
from fastapi import FastAPI, BackgroundTasks, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import httpx
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

# --- Database Setup ---
DB_NAME = "crawler.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    # Enable Write-Ahead Logging for concurrent read/writes
    conn.execute('PRAGMA journal_mode=WAL;')
    cursor = conn.cursor()
    
    # Standard table to track crawl status and prevent duplicates
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pages (
            url TEXT PRIMARY KEY,
            origin_url TEXT,
            depth INTEGER,
            status TEXT
        )
    ''')
    
    # Full-Text Search virtual table for extremely fast querying
    cursor.execute('''
        CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(
            url, 
            origin_url, 
            depth, 
            title, 
            content
        )
    ''')
    conn.commit()
    conn.close()

# --- FastAPI App Lifecycle ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Run on startup
    init_db()
    yield
    # Run on shutdown (cleanup if needed)

app = FastAPI(lifespan=lifespan)

# --- Models ---
class CrawlRequest(BaseModel):
    origin: str
    k: int

class SearchResponse(BaseModel):
    relevant_url: str
    origin_url: str
    depth: int

# --- Global Crawler State ---
# Using a semaphore to act as backpressure (max 10 concurrent requests)
semaphore = asyncio.Semaphore(10)
active_crawlers = 0
queue_depth = 0

# --- Core Crawler Logic (Stubbed for expansion) ---
async def fetch_and_index(url: str, origin_url: str, depth: int, max_depth: int):
    global active_crawlers, queue_depth
    if depth > max_depth:
        return

    async with semaphore:
        active_crawlers += 1
        # In a full implementation, you'd add:
        # 1. DB check to ensure URL isn't already crawled
        # 2. httpx request to fetch HTML
        # 3. BeautifulSoup parsing to extract title, text, and new links
        # 4. DB insertion into `pages` and `search_index`
        # 5. Adding new links to an asyncio.Queue for further processing
        
        # Simulating work for the boilerplate
        await asyncio.sleep(1) 
        
        active_crawlers -= 1
        queue_depth = max(0, queue_depth - 1)

async def start_crawler(origin: str, k: int):
    global queue_depth
    queue_depth += 1
    # Kick off the recursive crawl
    await fetch_and_index(origin, origin, 0, k)

# --- API Endpoints ---
@app.post("/api/crawl")
async def crawl(req: CrawlRequest, background_tasks: BackgroundTasks):
    background_tasks.add_task(start_crawler, req.origin, req.k)
    return {"message": f"Crawling initiated for {req.origin} up to depth {req.k}"}

@app.get("/api/search")
async def search(query: str):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    # Search the FTS5 table, order by built-in bm25 relevancy score
    cursor.execute('''
        SELECT url, origin_url, depth 
        FROM search_index 
        WHERE search_index MATCH ? 
        ORDER BY rank 
        LIMIT 50
    ''', (query,))
    
    results = cursor.fetchall()
    conn.close()
    
    return [
        {"relevant_url": row[0], "origin_url": row[1], "depth": row[2]} 
        for row in results
    ]

@app.get("/api/status")
async def status():
    return {
        "active_workers": active_crawlers,
        "queue_depth": queue_depth,
        "backpressure_limit": semaphore._value
    }

# --- Simple UI Frontend ---
@app.get("/", response_class=HTMLResponse)
async def get_ui():
    html_content = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Brightwave Crawler & Search</title>
        <style>
            body { font-family: sans-serif; max-width: 800px; margin: 40px auto; }
            .panel { border: 1px solid #ccc; padding: 20px; margin-bottom: 20px; border-radius: 8px; }
            input, button { padding: 8px; margin: 5px 0; }
        </style>
    </head>
    <body>
        <h1>Crawler & Search Dashboard</h1>
        
        <div class="panel">
            <h2>1. Indexing (Crawler)</h2>
            <input type="text" id="origin" placeholder="Origin URL (e.g. https://example.com)" style="width: 300px;">
            <input type="number" id="depth" placeholder="Depth (k)" style="width: 100px;">
            <button onclick="startCrawl()">Start Crawl</button>
            <p id="crawlMsg"></p>
        </div>

        <div class="panel">
            <h2>2. System Status</h2>
            <p>Active Workers: <span id="workers">0</span></p>
            <p>Queue Depth: <span id="queue">0</span></p>
            <button onclick="updateStatus()">Refresh Status</button>
        </div>

        <div class="panel">
            <h2>3. Search</h2>
            <input type="text" id="query" placeholder="Search keywords..." style="width: 300px;">
            <button onclick="performSearch()">Search</button>
            <ul id="searchResults"></ul>
        </div>

        <script>
            async function startCrawl() {
                const origin = document.getElementById('origin').value;
                const k = document.getElementById('depth').value;
                const res = await fetch('/api/crawl', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({origin: origin, k: parseInt(k)})
                });
                const data = await res.json();
                document.getElementById('crawlMsg').innerText = data.message;
            }

            async function updateStatus() {
                const res = await fetch('/api/status');
                const data = await res.json();
                document.getElementById('workers').innerText = data.active_workers;
                document.getElementById('queue').innerText = data.queue_depth;
            }

            async function performSearch() {
                const query = document.getElementById('query').value;
                const res = await fetch(`/api/search?query=${query}`);
                const data = await res.json();
                const list = document.getElementById('searchResults');
                list.innerHTML = '';
                if (data.length === 0) { list.innerHTML = '<li>No results found.</li>'; return; }
                data.forEach(item => {
                    let li = document.createElement('li');
                    li.innerText = `[Depth ${item.depth}] ${item.relevant_url} (Found via ${item.origin_url})`;
                    list.appendChild(li);
                });
            }
            
            // Auto-refresh status every 2 seconds
            setInterval(updateStatus, 2000);
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)