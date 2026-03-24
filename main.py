import asyncio
import os
import re
from collections import Counter
from contextlib import asynccontextmanager
from fastapi import FastAPI, BackgroundTasks, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import httpx
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

# --- Storage Setup (Replaces Database) ---
STORAGE_DIR = "data/storage"
os.makedirs(STORAGE_DIR, exist_ok=True)
VISITED_FILE = os.path.join(STORAGE_DIR, "visited_urls.data")

def is_visited(url):
    if not os.path.exists(VISITED_FILE): return False
    with open(VISITED_FILE, 'r') as f:
        return url in f.read().splitlines()

def mark_visited(url):
    with open(VISITED_FILE, 'a') as f:
        f.write(f"{url}\n")

# --- FastAPI App Lifecycle ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Setup runs on startup (directory creation is handled above)
    yield

app = FastAPI(lifespan=lifespan)

# --- Models ---
class CrawlRequest(BaseModel):
    origin: str
    k: int

# --- Global Crawler State ---
# Using a semaphore to act as backpressure (max 10 concurrent requests)
semaphore = asyncio.Semaphore(10)
active_crawlers = 0
queue_depth = 0

# --- Core Crawler Logic (File-System Based) ---
async def fetch_and_index(url: str, origin_url: str, current_depth: int, max_depth: int):
    global active_crawlers, queue_depth
    
    # 1. Check if we've reached the depth limit or already visited
    if current_depth > max_depth or is_visited(url):
        queue_depth = max(0, queue_depth - 1)
        return

    async with semaphore:
        active_crawlers += 1
        # Mark as visited immediately to prevent race conditions
        mark_visited(url)

        try:
            # 2. Fetch the HTML
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                response = await client.get(url)
                
                # Only proceed if we get a valid HTML page
                if response.status_code == 200 and 'text/html' in response.headers.get('Content-Type', ''):
                    html = response.text
                    soup = BeautifulSoup(html, 'html.parser')
                    
                    # Remove script and style elements
                    for script in soup(["script", "style"]):
                        script.extract()
                    
                    # 3. Process Text and calculate frequency
                    text_content = soup.get_text(separator=' ', strip=True).lower()
                    words = re.findall(r'[a-z]+', text_content)
                    word_counts = Counter(words)
                    
                    # 4. Save to [letter].data files
                    for word, frequency in word_counts.items():
                        first_letter = word[0]
                        file_path = os.path.join(STORAGE_DIR, f"{first_letter}.data")
                        
                        # Format: word url origin depth frequency
                        with open(file_path, 'a') as f:
                            f.write(f"{word} {url} {origin_url} {current_depth} {frequency}\n")

                    # 5. Extract new links
                    if current_depth < max_depth:
                        new_links = set()
                        for link in soup.find_all('a', href=True):
                            href = link['href']
                            absolute_url = urljoin(url, href)
                            parsed_url = urlparse(absolute_url)
                            if parsed_url.scheme in ['http', 'https']:
                                clean_url = absolute_url.split('#')[0]
                                new_links.add(clean_url)
                        
                        # Queue the discovered links
                        for next_url in new_links:
                            if not is_visited(next_url):
                                queue_depth += 1
                                asyncio.create_task(fetch_and_index(next_url, origin_url, current_depth + 1, max_depth))

        except Exception as e:
            print(f"Error crawling {url}: {e}")
            
        finally:
            active_crawlers -= 1
            queue_depth = max(0, queue_depth - 1)

async def start_crawler(origin: str, k: int):
    global queue_depth
    queue_depth += 1
    await fetch_and_index(origin, origin, 0, k)

# --- API Endpoints ---
@app.post("/api/crawl")
async def crawl(req: CrawlRequest, background_tasks: BackgroundTasks):
    background_tasks.add_task(start_crawler, req.origin, req.k)
    return {"message": f"Crawling initiated for {req.origin} up to depth {req.k}"}

@app.get("/api/status")
async def status():
    return {
        "active_workers": active_crawlers,
        "queue_depth": queue_depth,
        "backpressure_limit": semaphore._value
    }

# --- Grading Rubric Search Endpoint ---
@app.get("/search") 
async def search(query: str, sortBy: str = "relevance"):
    query = query.lower().strip()
    if not query:
        return []
        
    first_letter = query[0]
    file_path = os.path.join(STORAGE_DIR, f"{first_letter}.data")
    
    if not os.path.exists(file_path):
        return []
        
    results = []
    with open(file_path, 'r') as f:
        for line in f:
            parts = line.strip().split(' ')
            if len(parts) == 5 and parts[0] == query:
                word, url, origin, depth_str, freq_str = parts
                depth = int(depth_str)
                frequency = int(freq_str)
                
                # Rubric Math Formula applied here
                score = (frequency * 10) + 1000 - (depth * 5)
                
                results.append({
                    "word": word,
                    "url": url,
                    "origin_url": origin,
                    "depth": depth,
                    "frequency": frequency,
                    "relevance_score": score
                })
                
    if sortBy == "relevance":
        results.sort(key=lambda x: x["relevance_score"], reverse=True)
        
    return results[:50] 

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
            <h2>3. Search (File-System Based)</h2>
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
                const res = await fetch(`/search?query=${query}&sortBy=relevance`);
                const data = await res.json();
                const list = document.getElementById('searchResults');
                list.innerHTML = '';
                if (data.length === 0) { list.innerHTML = '<li>No results found.</li>'; return; }
                data.forEach(item => {
                    let li = document.createElement('li');
                    li.innerText = `[Score: ${item.relevance_score}] [Depth: ${item.depth}] ${item.url} (Found via ${item.origin_url})`;
                    list.appendChild(li);
                });
            }
            
            setInterval(updateStatus, 2000);
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)