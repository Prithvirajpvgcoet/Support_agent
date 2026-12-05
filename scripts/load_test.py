"""Small standard-library smoke/load probe for a running local server."""
import concurrent.futures
import sys
import time
import urllib.request

url = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8000/healthz'
count = int(sys.argv[2]) if len(sys.argv) > 2 else 50
started = time.perf_counter()
def probe(_):
    with urllib.request.urlopen(url, timeout=5) as response:
        return response.status
with concurrent.futures.ThreadPoolExecutor(max_workers=min(20, count)) as pool:
    statuses = list(pool.map(probe, range(count)))
elapsed = time.perf_counter() - started
print({'requests': count, 'successes': statuses.count(200), 'seconds': round(elapsed, 3),
       'requests_per_second': round(count / elapsed, 2) if elapsed else count})
