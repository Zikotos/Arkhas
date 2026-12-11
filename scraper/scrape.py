"""Arkhas scraper: writes products.json (name, photo, price in every store).

Source: Primini.tn category pages and product pages.
Local test:   pip install requests beautifulsoup4
              python scraper/scrape.py            (full run)
              python scraper/scrape.py --test     (1 page, 3 products per category)
Runs every day on GitHub Actions (.github/workflows/update.yml).
It identifies itself, waits between requests and stops if the site blocks it.
"""
import json, re, sys, time, datetime
import requests
from bs4 import BeautifulSoup

BASE = "https://primini.tn"
UA = "ArkhasBot/1.0 (price comparison for Tunisia)"
DELAY = 1.2
PAGES_PER_CATEGORY = 3          # about 24 products per page
MAX_OFFERS = 20
TEST = "--test" in sys.argv

# list-page slug -> name shown on the site
CATEGORIES = {
    "claviers": "Keyboards",
    "souris": "Mouse",
    "barrettes-memoires": "RAM",
    "cartes-mere": "Motherboards",
    "cartes-graphiques": "Graphics cards",
    "processeurs": "Processors",
    "ordinateurs-portables": "Laptops",
    "disques-ssd": "SSD drives",
    "moniteurs": "Monitors",
    "casques": "Headsets",
}

S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "fr,en;q=0.8"})
blocked = 0


class Blocked(Exception):
    pass


def get(url):
    global blocked
    time.sleep(DELAY)
    r = S.get(url, timeout=30)
    if r.status_code in (403, 429, 503) or "Just a moment" in r.text[:2000]:
        blocked += 1
        if blocked >= 3:
            raise Blocked(f"The site blocked us (HTTP {r.status_code}). Stop and see the guide.")
        raise requests.HTTPError(f"blocked {r.status_code}")
    blocked = 0
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def price(text):
    """'25,900 DT' -> 25.9 ; '39 DT' -> 39.0 ; '1 799 DT' -> 1799.0"""
    m = re.search(r"(\d[\d\s\u00a0\u202f.]*(?:,\d+)?)\s*DT", text)
    if not m:
        return None
    n = re.sub(r"[\s\u00a0\u202f]", "", m.group(1)).replace(",", ".")
    try:
        return float(n)
    except ValueError:
        return None


def list_products(slug):
    seen = {}
    for page in range(1, (1 if TEST else PAGES_PER_CATEGORY) + 1):
        url = f"{BASE}/liste-produit/{slug}" + (f"?page={page}" if page > 1 else "")
        try:
            soup = get(url)
        except Blocked:
            raise
        except Exception as e:
            print("  list failed:", url, e, file=sys.stderr)
            break
        found = 0
        for a in soup.select('a[href*="/prix/"]'):
            m = re.search(r"/prix/(\d+)/", a.get("href", ""))
            if m and m.group(1) not in seen:
                seen[m.group(1)] = a["href"] if a["href"].startswith("http") else BASE + a["href"]
                found += 1
        if not found:
            break
    items = list(seen.items())
    return items[:3] if TEST else items


def product(pid, url, cat):
    soup = get(url)
    title = soup.find("h1")
    og = soup.find("meta", property="og:image")
    name = title.get_text(" ", strip=True) if title else None
    if not name:
        return None
    offers, cur = [], None
    for el in soup.find_all(["img", "a"]):
        if el.name == "img" and (el.get("alt") or "").startswith("Logo "):
            cur = el["alt"][5:].strip()
            continue
        href = el.get("href", "")
        if el.name == "a" and "/gotostore/" in href and cur:
            p = price(el.get_text(" ", strip=True))
            if p is None:
                continue
            checked = ""
            for sib in el.find_all_next(string=re.compile(r"Maj\. Prix")):
                m = re.search(r"(\d{2})/(\d{2})/(\d{4})", sib)
                if m:
                    checked = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
                break
            offers.append({"store": cur, "price": p, "checked": checked,
                           "url": href if href.startswith("http") else BASE + href})
            cur = None
            if len(offers) >= MAX_OFFERS:
                break
    if not offers:
        return None
    offers.sort(key=lambda o: o["price"])
    return {"id": pid, "name": name, "cat": cat, "emoji": "",
            "img": og["content"] if og and og.get("content") else "", "offers": offers}


def main():
    out = []
    try:
        for slug, cat in CATEGORIES.items():
            items = list_products(slug)
            print(f"{cat}: {len(items)} products found", flush=True)
            for pid, url in items:
                try:
                    p = product(pid, url, cat)
                except Blocked:
                    raise
                except Exception as e:
                    print("  product failed:", url, e, file=sys.stderr)
                    continue
                if p:
                    out.append(p)
    except Blocked as e:
        print("STOPPED:", e, file=sys.stderr)
    need = 5 if TEST else 20
    if len(out) < need:
        sys.exit(f"Only {len(out)} products scraped, so products.json was NOT changed.")
    data = {"updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "products": out}
    with open("products.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("wrote", len(out), "products to products.json")


if __name__ == "__main__":
    main()
