from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import posixpath
import re
import random
from shlex import quote
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlsplit
from urllib.request import Request, urlopen
import base64
try:
    import markdown
    MARKDOWN_AVAILABLE = True
except ModuleNotFoundError:
    markdown = None
    MARKDOWN_AVAILABLE = False

try:
    from site_map import MAP_FILE, SiteMap
except ModuleNotFoundError as e:
    if e.name != "site_map":
        raise

    MAP_FILE = "site-map.toml"

    class SiteMap:
        """Fallback: serve a single folder as site root"""

        config_file = None

        def __init__(self, base: Path):
            self.base = base.resolve()

        @classmethod
        def load(cls, base: Path):
            return cls(base)

        def resolve(self, site_path: str):
            rel = posixpath.normpath("/" + site_path.lstrip("/")).lstrip("/")

            try:
                path = (self.base / rel).resolve()
            except (OSError, ValueError):
                return None

            if path != self.base and self.base not in path.parents:
                return None

            return path if path.exists() else None

        def to_site(self, path: Path):
            try:
                return "/" + path.resolve().relative_to(self.base).as_posix()
            except ValueError:
                return None

        def files(self):
            for p in self.base.rglob("*"):
                if p.is_file():
                    yield p, None

        def missing(self):
            return []

SITE = None

# Environment variable for domain, defaulting to "hoshiai.space" (my site lmao)
DOMAIN = "hoshiai.space"
DOMAIN = os.getenv("NEKOWEB_DOMAIN", DOMAIN).strip()

API_BASE_URL = "https://nekoweb.org/api"
CACHE_TTL = 30 * 60  # 30 minutes
API_TIMEOUT = 5

layout_pattern = re.compile(
    r'<!--\s*#\s*layout\s+file\s*=\s*"([^"]+)"\s*-->',
    re.IGNORECASE
)

block_pattern = re.compile(
    r'<!--\s*#\s*block\s+name\s*=\s*"([^"]+)"\s*-->\s*(.*?)\s*<!--\s*#\s*endblock\s*-->',
    re.DOTALL | re.IGNORECASE
)

include_pattern = re.compile(
    r'<!--\s*#\s*include\s+file\s*=\s*"([^"]+)"\s*-->',
    re.IGNORECASE
)

stats_pattern = re.compile(
    r'<!--\s*#\s*(views|updates|followers)\s*-->',
    re.IGNORECASE
)

echo_pattern = re.compile(
    r'<!--\s*#\s*echo\s+var\s*=\s*"([^"]+)"\s*(?:default\s*="([^"]+)")?\s*-->',
    re.IGNORECASE
)

render_pattern = re.compile(
    r'<!--\s*#\s*render\s+file\s*=\s*"([^"]+)"\s*(?:notfound\s*="([^"]+)")?\s*-->',
    re.IGNORECASE
)

list_pattern = re.compile(
    r'<!--\s*#\s*list\s+dir\s*=\s*"([^"]+)"\s*-->',
    re.IGNORECASE
)

variables_pattern = re.compile(
    r'\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}',
    re.IGNORECASE
)

RELOAD_SCRIPT = """
<script>
const es = new EventSource("/__events__");

es.onmessage = () => {
    location.reload();
};
</script>
"""

DEVENV_SCRIPT = """
<meta name="environment" content="development">
<script>
window.__DEV_SERVER__ = true;
document.documentElement.classList.add("dev-server");
document.documentElement.setAttribute("dev-server", "true");
</script>
"""

clients = []
clients_lock = threading.Lock()
_last_mtime = 0

stats_lock = threading.Lock()
stats_cache = {}

def get_echo_var(name: str, filepath: Path, handler, default=None) -> str:
    """Resolve SSI echo variables according to the specification."""
    name = name.strip()
    fallback = default if default is not None else ""

    if name == "filename":
        return Path(unquote(urlsplit(handler.path).path)).stem

    if name.startswith("query."):
        key = name.removeprefix("query.")
        query = parse_qs(urlsplit(handler.path).query, keep_blank_values=True)
        return query.get(key, [fallback])[0]

    if name.startswith("cookie."):
        key = name.removeprefix("cookie.")
        cookies = SimpleCookie()

        try:
            cookies.load(handler.headers.get("Cookie", ""))
        except Exception:
            return fallback

        cookie = cookies.get(key)
        return cookie.value if cookie else fallback

    return fallback

def fetch_site_stats():
    """Fetch Nekoweb stats, caching them to avoid a lot of requests"""
    if not DOMAIN:
        return None

    now = time.time()

    with stats_lock:
        cached = stats_cache.get(DOMAIN)

        if cached and now - cached["timestamp"] < CACHE_TTL:
            return cached["data"]

        api_url = f"{API_BASE_URL}/site/info/{DOMAIN}"

        try:
            request = Request(api_url, headers={"Accept": "application/json", "User-Agent": "NekowebDevServer/1.0"})

            with urlopen(request, timeout=API_TIMEOUT) as response:
                result = json.loads(response.read().decode("utf-8"))

            if not isinstance(result, dict):
                raise ValueError("Invalid API response")

            stats = {
                name: result[name]
                for name in ("views", "updates", "followers")
                    if isinstance(result.get(name), (int, float)) and not isinstance(result.get(name), bool)
            }

            if not stats:
                raise ValueError("No valid stats in API response")

            stats_cache[DOMAIN] = {
                "timestamp": now,
                "data": stats
            }

            print(f"Updated stats for {DOMAIN}")

            return stats

        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as e:
            print(f"Nekoweb API unavailable: {e}")

            if cached:
                print(f"Using cached stats for {DOMAIN}")
                return cached["data"]

            return None

def get_site_stat(name: str) -> str:
    """Return real stats if available, otherwise a random number"""
    name = name.lower()

    if DOMAIN:
        stats = fetch_site_stats()

        if stats and name in stats:
            return str(stats[name])

    # Random stats when no domain is set or API is unavailable
    return str(random.randint(0, 1_000))

def scan_mtime():
    latest = 0
    for p, _ in SITE.files():
        try:
            latest = max(latest, p.stat().st_mtime)
        except OSError:
            pass
    return latest

def watcher():
    global _last_mtime

    _last_mtime = scan_mtime()

    while True:
        time.sleep(0.5)

        current = scan_mtime()

        if current > _last_mtime:
            _last_mtime = current

            with clients_lock:
                dead = []

                for wfile in clients:
                    try:
                        wfile.write(b"data: reload\n\n")
                        wfile.flush()
                    except Exception:
                        dead.append(wfile)

                for d in dead:
                    clients.remove(d)

def resolve_path(current_file: Path, relative: str) -> Path:
    """
    Resolve SSI paths.

    ~/file.html -> project root
    ./file.html or ../file.html -> relative to current file
    """

    if relative.startswith("~/"):
        site_path = "/" + relative[2:]
    else:
        current_site_path = SITE.to_site(current_file)

        if (current_site_path is None):
            raise ValueError(f"Current file {current_file} is not in the site map")

        site_path = posixpath.join(posixpath.dirname(current_site_path), relative)

    resolved = SITE.resolve(site_path)

    if resolved is None:
        raise FileNotFoundError(f"File not found: {site_path}")

    return resolved

def render_markdown(filepath: Path) -> str:
    """render md file into html; need to verify against nekoweb"""
    content = filepath.read_text(encoding="utf-8")

    if not MARKDOWN_AVAILABLE:
        return content

    return markdown.markdown(
        content,
        extensions=[
            "extra",
            "sane_lists",
            "toc"
        ]
    )

def get_list_data(dir: Path) -> str:
    entries = []

    text_exts = { ".txt", ".md", ".json", ".xml", ".html", ".css", ".js" }

    try:
        children = sorted(dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError:
        children = []

    for path in children:
        try:
            stat = path.stat()

            entry = {
                "name": path.name,
                "isDirectory": path.is_dir(),
                "created_time": int(getattr(stat, "st_birthtime", stat.st_ctime) * 1000),
                "modified_time": int(stat.st_mtime * 1000),
            }

            if path.is_file():
                entry["size"] = stat.st_size

                if path.suffix.lower() in text_exts:
                    with path.open("rb") as f:
                        preview = f.read(256)

                    entry["preview"] = base64.b64encode(preview).decode("ascii")

            entries.append(entry)
        except OSError:
            continue

    data = json.dumps(entries, ensure_ascii=False)

    return base64.b64encode(data.encode("utf-8")).decode("ascii")


def process_file(filepath: Path, visited=None, handler=None) -> str:
    filepath = filepath.resolve()

    if visited is None:
        visited = set()

    # prevent circular includes
    if filepath in visited:
        raise RuntimeError(
            f"Circular include detected:\n{filepath}"
        )

    visited.add(filepath)

    if not filepath.exists():
        raise FileNotFoundError(filepath)

    content = filepath.read_text(
        encoding="utf-8"
    )

    
    def replace_variables(match):
            return get_echo_var(match.group(1), filepath, handler)

    content = variables_pattern.sub(
        replace_variables,
        content
    )

    # handle layout
    layout_match = layout_pattern.search(content)

    if layout_match:
        layout_path = resolve_path(
            filepath,
            layout_match.group(1)
        )

        # remove layout directive
        content = layout_pattern.sub(
            "",
            content,
            count=1
        )

        # collect page blocks
        page_blocks = {
            name.strip(): body.strip()
            for name, body in block_pattern.findall(content)
        }

        # load layout RAW
        layout_content = process_file(
            layout_path,
            visited.copy(),
            handler
        )

        # replace layout blocks
        def replace_block(match):
            name = match.group(1).strip()
            default = match.group(2).strip()

            return page_blocks.get(
                name,
                default
            )

        content = block_pattern.sub(
            replace_block,
            layout_content
        )

    def replace_include(match):
        include_path = resolve_path(
            filepath,
            match.group(1)
        )

        return process_file(
            include_path,
            visited.copy(),
            handler
        )

    content = include_pattern.sub(
        replace_include,
        content
    )
    
    def replace_stats(match):
        stat_name = match.group(1)
        return get_site_stat(stat_name)

   

    content = stats_pattern.sub(
        replace_stats,
        content
    )

    def replace_echo(match):
        return get_echo_var(
            match.group(1),
            filepath,
            handler,
            match.group(2) if match.lastindex >= 2 else None
        )

    content = echo_pattern.sub(
        replace_echo,
        content
    )

    
    def replace_render(match):
        path = match.group(1)
        notfound = match.group(2)

        try:
            render_path = resolve_path(filepath, path)

            if render_path.suffix.lower() != ".md":
                raise ValueError(f"Render directive only supports .md files: {path}")

            if not render_path.is_file():
                raise FileNotFoundError(render_path)

            return render_markdown(render_path)

        except FileNotFoundError:
            if notfound is not None:
                if handler is not None:
                    handler.ssi_status = 404

                return notfound
            raise FileNotFoundError(f"Md file not found {path}")

    content = render_pattern.sub(
        replace_render,
        content
    )

    def replace_list(match):
        dir = resolve_path(filepath, match.group(1))

        if not dir.is_dir():
            raise ValueError(f"list directive path is not a dir: {dir}")

        return get_list_data(dir)

    content = list_pattern.sub(
        replace_list,
        content
    )

    return content


def find_file(site_path: str) -> Path | None:
    site_path = unquote(urlsplit(site_path).path)
    site_path = posixpath.normpath("/" + site_path.lstrip("/"))

    # try requewsted path
    found = SITE.resolve(site_path)

    if found is not None:
        if found.is_file():
            return found;
    
        if found.is_dir():
            index = SITE.resolve(posixpath.join(site_path, "index.html"))
            if index and index.is_file():
                return index

    # if url ends in html try matching folder
    if site_path.lower().endswith(".html"):
        folder_path = site_path[:-5]
        index = SITE.resolve(posixpath.join(folder_path, "index.html"))

        if index and index.is_file():
            return index

    # if url has no ext try .html
    if not posixpath.splitext(posixpath.basename(site_path))[1]:
        html_path = site_path + ".html"
        html_file = SITE.resolve(html_path)

        if html_file is not None and html_file.is_file():
            return html_file

    # if no html file exist try folder/index.html
    if not posixpath.splitext(posixpath.basename(site_path))[1]:
        index = SITE.resolve(posixpath.join(site_path, "index.html"))

        if index is not None and index.is_file():
            return index

    # try parent catchall
    parent = posixpath.dirname(site_path)
    catchall = SITE.resolve(posixpath.join(parent, "_catchall.html"))

    if catchall is not None and catchall.is_file():
        return catchall

    return None

class SSIHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        found = find_file(unquote(urlsplit(path).path))

        return str(found if found else SITE.base / ".not-found")

    def do_GET(self):
        if self.path == "/__events__":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()

            clients.append(self.wfile)

            try:
                while True:
                    time.sleep(3600)  # keep alive
            except Exception:
                if self.wfile in clients:
                    clients.remove(self.wfile)

            return

        full_path = find_file(unquote(urlsplit(self.path).path))

        if full_path is None:
            self.send_error(404, "File not found")
            return

        if full_path.suffix == ".html":
            try:
                self.ssi_status = 200

                content = process_file(full_path, handler=self)

                # inject variable for code to know if in dev server
                content = content.replace("</head>", DEVENV_SCRIPT + "\n</head>")

                # inject reload script before </body> if present, otherwise append to end
                if "</body>" in content:
                    content = content.replace("</body>", RELOAD_SCRIPT + "\n</body>")
                else:
                    content += RELOAD_SCRIPT

                self.send_response(self.ssi_status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()

                self.wfile.write(content.encode("utf-8"))

            except FileNotFoundError:
                self.send_error(
                    404,
                    "File not found"
                )

            except Exception as e:
                self.send_error(
                    500,
                    str(e)
                )

            return

        # normal static file serving
        super().do_GET()

def page_url(arg: str) -> str:
    arg = arg.replace("\\", "/")
    local = Path(arg)

    if local.is_file():
        site_path = SITE.to_site(local)

        if site_path is None:
            print(f"{arg} is not in the site map opening / instead")
            return "/"

        return site_path

    return "/" + arg.lstrip("/")

def main():
    if not MARKDOWN_AVAILABLE:
        print(
            "Warning: Markdown support is unavailable\n"
            "Install it with: python -m pip install Markdown\n"
            "Markdown files will be served as plain tex"
        )

    global SITE

    # default page to open
    open_page = "/"
    project_dir = Path.cwd()

    if len(sys.argv) > 2:
        project_dir = Path(sys.argv[2]).resolve()

    SITE = SiteMap.load(project_dir)

    if len(sys.argv) > 1:
        open_page = page_url(sys.argv[1])

    if (SITE.config_file):
        print(f"Using site map: {SITE.config_file}")
        print(SITE.describe())

        for path in SITE.missing():
            print(f"Warning: source path {path} does not exist")

    else:
        print(f"Warning: no {MAP_FILE} found in {project_dir}, using all files in the folder")

    if DOMAIN:
        print(f"Using domain: {DOMAIN}")
        print(f"Cache duration: {CACHE_TTL // 60} minutes")

    server = ThreadingHTTPServer(
        ("localhost", 8000),
        SSIHandler
    )

    url = f"http://localhost:8000{open_page}"

    print("Server running:")
    print(url)
    print("Press Ctrl+C to stop")

    try:
        threading.Thread(target=watcher, daemon=True).start()
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nStopping server...")

    finally:
        server.server_close()
        print("Server stopped")

if __name__ == "__main__":
    main()