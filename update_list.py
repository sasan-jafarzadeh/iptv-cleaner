import requests
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

# ==============================
# CONFIGURATION
# ==============================

PLAYLIST_URLS = [
    "https://iptv-org.github.io/iptv/languages/tur.m3u",
    "https://iptv-org.github.io/iptv/countries/tr.m3u",
    "https://onureroz.com/indirmeler/turk/index.m3u",
    "https://raw.githubusercontent.com/hikmet-ergun/iptv/main/TR.m3u",
    "https://iptv-org.github.io/iptv/languages/fas.m3u",      # بهترین برای زبان فارسی
    "https://iptv-org.github.io/iptv/countries/ir.m3u",       # کشور ایران (IRIB و ...)
    "https://raw.githubusercontent.com/hodhodfarsi/iptv-for-iran/refs/heads/main/ir2.m3u",
    # ---- منابع اضافه‌شده (همه بررسی و تأیید شده‌اند) ----
    "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_turkey.m3u8",  # Free-TV: منتخب رسمی ترکیه (16 کانال)
    "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_iran.m3u8",    # Free-TV: منتخب ایران (26 کانال)
    "https://raw.githubusercontent.com/Olcayyk12/Turksat-4A/main/kanal_listesi.m3u",         # لیست به‌روز ترکی با لینک‌های فعلی ercdn و TRT (45 کانال)
    "https://raw.githubusercontent.com/hesenrustamli/az-iptv/main/playlist.m3u",  # پروژه مشابه خودت: آپدیت روزانه + چک سلامت؛ ترکی و آذری (108 کانال)
    # ---- منابع جدید (2026-12-01، همه زنده چک شده‌اند) ----
    # ایران:
    "https://raw.githubusercontent.com/Samhouston010/persiana-tv-epg/main/final.m3u",  # Persiana: IRIB 1/2/3/4، Varzesh، استانی، Persiana، GEM/MBC Persia (188 کانال)
    "https://raw.githubusercontent.com/Samhouston010/persiana-tv-epg/main/irib.m3u",   # فقط IRIB، شامل West Azerbaijan TV (58 کانال)
    "https://dearbulut.github.io/iptv/playlists/country/ir.m3u",                   # لیست ایران با چک سلامت (119 کانال)
    "https://dearbulut.github.io/iptv/playlists/language/fas.m3u",               # فارسی — بهترین برای کانال‌های فارسی خارج از ایران (205 کانال)
    "https://raw.githubusercontent.com/nexonic-technologies/nexonic-iptv/main/playlists/languages/fa.m3u",  # فارسی، فقط کانال‌های تأییدشده (79 کانال)
    "https://raw.githubusercontent.com/nexonic-technologies/nexonic-iptv/main/playlists/countries/ir.m3u",   # ایران، فقط کانال‌های تأییدشده — IRIB ندارد (29 کانال)
    # ترکیه:
    "https://raw.githubusercontent.com/YosemiteSam6/turkiye-iptv-m3u-m3u8/main/kanallar.m3u",  # ترکی، آپدیت روزانه (441 کانال)
    "https://raw.githubusercontent.com/YosemiteSam6/turkiye-iptv-m3u-m3u8/main/top50.m3u",   # ۵۰ کانال برتر ترکیه (49 کانال)
    "https://raw.githubusercontent.com/hayatiptv/iptv/master/index.m3u",                    # ترکی، TRT، NOW، TV8 و محلی‌ها (453 کانال)
    "https://dearbulut.github.io/iptv/playlists/country/tr.m3u",                            # لیست ترکیه با چک سلامت (203 کانال)
    "https://raw.githubusercontent.com/nexonic-technologies/nexonic-iptv/main/playlists/countries/tr.m3u"   # ترکیه، فقط کانال‌های تأییدشده (99 کانال)
]

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "*/*",
    "Connection": "keep-alive"
}

PLAYLIST_TIMEOUT = 15
PLAYLIST_RETRIES = 2           # تلاش مجدد برای دانلود لیست منبع
CONNECT_TIMEOUT  = 5           # اگر سرور در ۵ ثانیه وصل نشد، تلاش بعدی (کند = نامعلوم، نه مرده)
READ_TIMEOUT     = 10          # جواب کند هم تا ۱۰ ثانیه فرصت دارد
CHECK_ATTEMPTS   = 5          # هر URL تا ۵ بار چک می‌شود، بدون مکث بین تلاش‌ها:
                               # هر تلاش خودش چند ثانیه طول می‌کشد، پس قطع چندثانیه‌ای
                               # معمولاً در همان تلاش دوم خوب شده است
OUTPUT_FILE      = "live_list.m3u"
OUTPUT_JSON      = "live_channels.json"
DROPPED_FILE     = "dropped_channels.txt"
SUSPECT_FILE     = "suspect_channels.txt"
MAX_THREADS      = 30

# EPG (راهنمای برنامه): فقط منبعی که واقعاً فایل آماده دارد.
# Persiana یک all.xml آماده دارد (برنامه‌ی کانال‌های خودش: Persiana ،GEM و ...).
# iptv-org دیگر فایل آماده هاست نمی‌کند — guides/ir.xml ،tr.xml و all.xml
# همه 404 هستند؛ epg آن فقط یک ابزار است که باید خودت اجراش کنی.
EPG_SOURCES = [
    ("Persiana", "https://raw.githubusercontent.com/Samhouston010/persiana-tv-epg/main/all.xml"),
]

# یک Session مشترک: اتصال‌ها دوباره استفاده می‌شوند (هزاران TLS handshake
# کمتر) و چک‌ها خیلی سریع‌تر تمام می‌شوند. رفتار/خروجی عوض نمی‌شود.
SESSION = requests.Session()
SESSION.headers.update(HEADERS)

# فلسفه این لیست:
# - هر کانال فقط یک بار در خروجی می‌آید: بهترین کیفیتی که واقعاً پخش می‌شود.
#   «بهترین» یعنی اول live بودن، بعد بیشترین کیفیت، بعد بیشترین bitrate.
#   کیفیت واقعی از روی master playlist خوانده می‌شود (RESOLUTION/BANDWIDTH)،
#   نه از روی اسم — اسم‌ها گاهی دروغ می‌گویند (مثلاً «1080p» در اسم ولی
#   master فقط تا 576p دارد). اگر master نبود، از روی عدد داخل آدرس/اسم
#   (1080p ،720p ،1080p50 ...) استفاده می‌شود.
# - کانال به‌خاطر چند ثانیه تأخیر یا قطعی لحظه‌ای حذف نمی‌شود. چک سه حالت دارد:
#   live    — پلی‌لیست سالم برگشت.
#   dead    — مرده‌ی قطعی: 404/410، یا محتوایی که بعد از چند تلاش هنوز پلی‌لیست نیست.
#   unknown — معلوم نیست: تایم‌اوت، 403 (جیوبلاک؟)، 500، خطای شبکه.
#   فقط وقتی همه‌ی لینک‌های یک اسم dead باشند آن اسم حذف می‌شود؛ در غیر این
#   صورت بهترین live (یا اگر live نبود، بهترین unknown) نگه داشته می‌شود و
#   دلیلش در suspect_channels.txt نوشته می‌شود. چکی که از یک کشور/شبکه دیگر
#   انجام شود نمی‌تواند «مرده» را از «برای من بسته است» تشخیص دهد، پس کانالی
#   به خاطر سگمنت یا جیوبلاک حذف نمی‌شود.
# - «TV 8» و «TV8» یک کانال‌اند (فاصله/نقطه/خط‌تیره در اسم نادیده گرفته می‌شود).

# ==============================
# FETCH PLAYLIST
# ==============================

def fetch_playlist(url):
    for _ in range(PLAYLIST_RETRIES + 1):
        try:
            r = SESSION.get(url, timeout=(5, PLAYLIST_TIMEOUT), allow_redirects=True)
            if r.status_code == 200 and "#EXTM3U" in r.text:
                return r.text
        except Exception:
            pass
    return None

# ==============================
# CHECK STREAM (HLS-aware, lenient)
# ==============================
# برای HLS فقط چند کیلوبایت اول خوانده می‌شود (قبلاً کل بدنه دانلود می‌شد؛
# پلی‌لیست Telewebion به‌تنهایی ~۶۰۰KB است و هر بار برای هر کانال کامل
# دانلود می‌شد).

DEAD_STATUSES = (404, 410)

QUALITY_NUM_RE = re.compile(r"(\d{3,4})\s*p", re.IGNORECASE)
RESOLUTION_RE = re.compile(r"RESOLUTION=(\d+)x(\d+)", re.IGNORECASE)
BANDWIDTH_RE = re.compile(r"BANDWIDTH=(\d+)", re.IGNORECASE)

def quality_from_token(text):
    """کیفیت از روی اسم/آدرس: 1080p ،720p ،1080p50 ... یا FHD/HD/SD/4K."""
    if not text:
        return 0
    m = QUALITY_NUM_RE.search(text)
    if m:
        return int(m.group(1))
    low = text.lower()
    if "4k" in low or "uhd" in low:
        return 2160
    if "fhd" in low:
        return 1080
    if "hd" in low:
        return 720
    if "sd" in low:
        return 480
    return 0

def quality_from_head(content):
    """(بیشترین ارتفاع، بیشترین bitrate) از روی master playlist؛ اگر نبود (0, 0)."""
    heights = [int(h) for _, h in RESOLUTION_RE.findall(content or "")]
    bws = [int(b) for b in BANDWIDTH_RE.findall(content or "")]
    return (max(heights) if heights else 0, max(bws) if bws else 0)

def _read_playlist_head(response, max_chunks=3, chunk_size=1024):
    """چند تکه‌ی اول بدنه را می‌خواند؛ برای HLS فقط همین‌قدر لازم است."""
    parts = []
    try:
        for chunk in response.iter_content(chunk_size):
            if chunk:
                parts.append(chunk)
            if len(parts) >= max_chunks:
                break
    except Exception:
        pass
    return b"".join(parts).decode("utf-8", errors="ignore")

def _check_once(url):
    """یک بار چک. نتیجه: (status, reason, master_height, bandwidth)."""
    url_lower = url.lower()
    is_hls = (
        ".m3u8" in url_lower or
        "/stream?" in url_lower or
        "playlist.m3u" in url_lower or
        "/segment?" in url_lower
    )
    try:
        if is_hls:
            r = SESSION.get(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), allow_redirects=True, stream=True)
            try:
                if r.status_code in (200, 206):
                    content = _read_playlist_head(r)
                    if "#EXTM3U" in content or "#EXT-X-" in content or "#EXTINF" in content:
                        mh, bw = quality_from_head(content)
                        return "live", f"HTTP {r.status_code}", mh, bw
                    ct = r.headers.get("content-type", "")
                    if "mpegurl" in ct or "m3u" in ct:
                        return "live", f"HTTP {r.status_code} ({ct})", 0, 0
                    return "invalid", f"HTTP {r.status_code} ولی محتوا پلی‌لیست نیست", 0, 0
                if r.status_code in DEAD_STATUSES:
                    return "dead", f"HTTP {r.status_code}", 0, 0
                return "unknown", f"HTTP {r.status_code}", 0, 0
            finally:
                r.close()
        # غیر HLS (رادیو و ...): اول HEAD، اگر نشد GET
        try:
            r = SESSION.head(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), allow_redirects=True)
            if r.status_code in (200, 206):
                return "live", f"HTTP {r.status_code} (HEAD)", 0, 0
            if r.status_code in DEAD_STATUSES:
                return "dead", f"HTTP {r.status_code} (HEAD)", 0, 0
        except Exception:
            pass  # بعضی سرورها HEAD را قبول نمی‌کنند؛ با GET ادامه بده
        r = SESSION.get(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), stream=True, allow_redirects=True)
        try:
            if r.status_code in (200, 206):
                return "live", f"HTTP {r.status_code}", 0, 0
            if r.status_code in DEAD_STATUSES:
                return "dead", f"HTTP {r.status_code}", 0, 0
            return "unknown", f"HTTP {r.status_code}", 0, 0
        finally:
            r.close()
    except requests.exceptions.Timeout:
        return "unknown", "timeout", 0, 0
    except requests.exceptions.RequestException as e:
        return "unknown", f"خطای شبکه: {type(e).__name__}", 0, 0
    except Exception as e:
        return "unknown", f"خطا: {type(e).__name__}", 0, 0

def check_url(url):
    """با تلاش مجدد و مکث بین تلاش‌ها. فقط مرگ قطعی dead است."""
    last = ("unknown", "بدون تلاش", 0, 0)
    for attempt in range(CHECK_ATTEMPTS):
        status, reason, mh, bw = _check_once(url)
        if status == "live":
            return status, reason, mh, bw
        if status == "dead":
            return status, reason, mh, bw
        # "invalid" و "unknown" ممکن است لحظه‌ای باشند؛ دوباره امتحان کن
        # (بدون مکث: تلاش بعدی فوراً شروع می‌شود).
        last = (status, reason, mh, bw)
    # محتوای غیرپلی‌لیست بعد از همه‌ی تلاش‌ها = مرده؛ بقیه = نامعلوم (می‌ماند).
    if last[0] == "invalid":
        return "dead", last[1], last[2], last[3]
    return last

# ==============================
# PARSE M3U
# ==============================
# خطوط #EXTVLCOPT و #KODIPROP بین EXTINF و URL هم تحمل و هم در خروجی
# حفظ می‌شوند (نسخه قبلی این کانال‌ها را بی‌صدا حذف می‌کرد).
# لینک‌های جایگزین (Yedek, Yedek2, ...) داخل خط EXTINF هم خوانده می‌شوند:
# آن‌ها هم کاندید همان کانال‌اند و در انتخاب بهترین کیفیت شرکت می‌کنند.

YEDEK_RE = re.compile(r'Yedek\d*="([^"]+)"')
TVG_ID_RE = re.compile(r'tvg-id="([^"@]+)(?:@[^"]*)?"')

def parse_m3u(text):
    channels = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("#EXTINF"):
            # tvg-id را برای EPG تمیز کن: «IRIB1.ir@SD» ← «IRIB1.ir»
            # (پسوند @... فقط کیفیت فید است؛ برنامه برای SD و HD یکی است)
            line = TVG_ID_RE.sub(r'tvg-id="\1"', line)
            opts = []
            url = None
            j = i + 1
            while j < len(lines) and j <= i + 4:
                nxt = lines[j].strip()
                if nxt.startswith("#"):
                    opts.append(nxt)
                    j += 1
                    continue
                if nxt.startswith("http"):
                    url = nxt
                break
            if url:
                backups = []
                for b in YEDEK_RE.findall(line):
                    b = b.strip()
                    if b.startswith("http") and b != url and b not in backups:
                        backups.append(b)
                channels.append({
                    "name":   line.split(",", 1)[-1].strip() if "," in line else "Unknown",
                    "extinf": line,
                    "opts":   opts,
                    "url":    url,
                    "backups": backups,
                })
                i = j
        i += 1
    return channels

# ==============================
# BEST-QUALITY SELECTION
# ==============================

def group_key(name):
    """کلید گروه: اسم بدون فاصله/نقطه/خط‌تیره — «TV 8» و «TV8» یک کانال‌اند."""
    return re.sub(r"[\s.\-_]+", "", name.strip().lower())

def candidate_quality(cand, verdicts):
    """(ارتفاع، bitrate) واقعی یک کاندید: اول master، بعد اسم/آدرس."""
    _status, _reason, mh, bw = verdicts.get(cand["url"], ("unknown", "", 0, 0))
    height = mh or quality_from_token(cand["url"]) or quality_from_token(cand["entry"]["name"])
    return height, bw

def select_winner(cands, verdicts):
    """بهترین کاندید یک اسم: اول liveها، بعد unknownها؛ در هر دسته
    بیشترین کیفیت، بعد بیشترین bitrate، بعد اولین در ترتیب منابع.
    برمی‌گرداند (winner, status) یا (None, "dead")."""
    def rank(c):
        h, bw = candidate_quality(c, verdicts)
        return (h, bw, -c["order"])
    live = [c for c in cands if verdicts.get(c["url"], ("unknown", "", 0, 0))[0] == "live"]
    pool = live or [c for c in cands if verdicts.get(c["url"], ("unknown", "", 0, 0))[0] == "unknown"]
    if not pool:
        return None, "dead"
    winner = max(pool, key=rank)
    status = verdicts.get(winner["url"], ("unknown", "", 0, 0))[0]
    return winner, ("live" if status == "live" else "kept-unknown")

# ==============================
# EPG
# ==============================

def verify_epg_sources():
    """کدام منبع EPG زنده است؟ فقط چند بایت اول خوانده می‌شود.
    برمی‌گرداند لیست URLهای زنده."""
    live = []
    for name, url in EPG_SOURCES:
        try:
            r = SESSION.get(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), stream=True, allow_redirects=True)
            try:
                if r.status_code != 200:
                    print(f"  EPG {name}: HTTP {r.status_code} — رد شد")
                    continue
                head = _read_playlist_head(r, max_chunks=2)
                if "<tv" in head or "<?xml" in head or "<programme" in head:
                    live.append(url)
                    print(f"  EPG {name}: OK")
                else:
                    print(f"  EPG {name}: محتوا XMLTV نیست — رد شد")
            finally:
                r.close()
        except Exception as e:
            print(f"  EPG {name}: {type(e).__name__} — رد شد")
    return live

# ==============================
# MAIN
# ==============================

def main():
    all_channels = []

    for url in PLAYLIST_URLS:
        print(f"Fetching: {url}")
        text = fetch_playlist(url)
        if text:
            parsed = parse_m3u(text)
            print(f"  -> {len(parsed)} channels found")
            all_channels.extend(parsed)
        else:
            print(f"  -> Failed")

    print(f"\nTotal entries to check: {len(all_channels)}")

    # هر URL یکتا (اصلی + Yedek) فقط یک بار چک می‌شود (قبلاً یک لینک که با
    # چند اسم آمده بود چند بار چک می‌شد). نتیجه برای همه اسم‌های همان لینک
    # یکی است، پس خروجی عوض نمی‌شود، فقط چک‌ها کمتر می‌شوند.
    unique_urls = list(dict.fromkeys(
        u for ch in all_channels for u in [ch["url"]] + ch.get("backups", [])
    ))
    verdicts = {}

    def check_one(url):
        return url, check_url(url)

    with ThreadPoolExecutor(max_workers=MAX_THREADS) as executor:
        futures = {executor.submit(check_one, url): url for url in unique_urls}
        for future in as_completed(futures):
            url, verdict = future.result()
            verdicts[url] = verdict

    # گروه‌بندی بر اساس اسم و انتخاب بهترین کیفیت برای هر کانال
    groups = {}
    for idx, ch in enumerate(all_channels):
        key = group_key(ch["name"])
        for url in [ch["url"]] + ch.get("backups", []):
            groups.setdefault(key, []).append({
                "entry": ch, "url": url, "order": idx,
                "is_backup": url != ch["url"],
            })

    live_channels = []
    dropped = []
    suspect = []

    for _key, cands in groups.items():
        winner, status = select_winner(cands, verdicts)
        if winner is None:
            dropped.append({
                "name": cands[0]["entry"]["name"],
                "url": cands[0]["url"],
                "reason": f"همه‌ی {len(cands)} لینک مرده‌اند",
            })
            continue
        entry = winner["entry"]
        final_url = winner["url"]
        _st, reason, _mh, _bw = verdicts.get(final_url, ("unknown", "چک نشد", 0, 0))
        if winner["is_backup"]:
            reason = "Yedek: " + reason
            if status == "live":
                status = "backup"
        if status == "kept-unknown":
            suspect.append({"name": entry["name"], "url": final_url, "reason": reason})

        out = dict(entry)
        out["url"] = final_url
        out["status"] = status
        out["reason"] = reason
        out["quality"], out["bandwidth"] = candidate_quality(winner, verdicts)
        out["candidates"] = len(cands)
        if final_url != entry["url"]:
            out["original_url"] = entry["url"]
        live_channels.append(out)

    print("\nChecking EPG sources...")
    epg_urls = verify_epg_sources()

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        if epg_urls:
            f.write(f'#EXTM3U x-tvg-url="{",".join(epg_urls)}"\n')
        else:
            f.write("#EXTM3U\n")
        for ch in live_channels:
            f.write(f"{ch['extinf']}\n")
            for opt in ch.get("opts", []):
                f.write(f"{opt}\n")
            f.write(f"{ch['url']}\n")

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(live_channels, f, indent=2, ensure_ascii=False)

    with open(DROPPED_FILE, "w", encoding="utf-8") as f:
        for ch in dropped:
            f.write(f"{ch['name']} | {ch['url']} | {ch['reason']}\n")

    with open(SUSPECT_FILE, "w", encoding="utf-8") as f:
        for ch in suspect:
            f.write(f"{ch['name']} | {ch['url']} | {ch['reason']}\n")

    n_live = sum(1 for ch in live_channels if ch["status"] == "live")
    n_backup = sum(1 for ch in live_channels if ch["status"] == "backup")
    print(f"\nUnique channels: {len(live_channels)} (live: {n_live}, backup Yedek: {n_backup}, kept-unknown: {len(suspect)})")
    print(f"EPG sources live: {len(epg_urls)}")
    print(f"Dropped names (all links dead): {len(dropped)} (see {DROPPED_FILE})")
    print(f"Kept but inconclusive: {len(suspect)} (see {SUSPECT_FILE})")
    print("Script completed successfully.")

if __name__ == "__main__":
    main()
