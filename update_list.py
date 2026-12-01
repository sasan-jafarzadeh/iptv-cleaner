import requests
import json
import re
import time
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
STREAM_TIMEOUT   = 12          # بیشتر از قبل: سرور کند هم فرصت جواب دارد
CHECK_ATTEMPTS   = 3           # هر URL تا ۳ بار چک می‌شود
BACKOFF_SECONDS  = [1, 2]      # مکث بین تلاش‌ها (ثانیه) — قطع چندثانیه‌ای خودش خوب می‌شود
OUTPUT_FILE      = "live_list.m3u"
OUTPUT_JSON      = "live_channels.json"
DROPPED_FILE     = "dropped_channels.txt"
SUSPECT_FILE     = "suspect_channels.txt"
MAX_THREADS      = 30

# یک Session مشترک: اتصال‌ها دوباره استفاده می‌شوند (هزاران TLS handshake
# کمتر) و چک‌ها خیلی سریع‌تر تمام می‌شوند. رفتار/خروجی عوض نمی‌شود.
SESSION = requests.Session()
SESSION.headers.update(HEADERS)

# فلسفه این لیست: کانال به‌خاطر چند ثانیه تأخیر یا قطعی لحظه‌ای حذف نمی‌شود.
# چک سه حالت دارد:
#   live    — پلی‌لیست سالم برگشت.
#   dead    — مرده‌ی قطعی: 404/410، یا محتوایی که بعد از چند تلاش هنوز پلی‌لیست نیست.
#   unknown — معلوم نیست: تایم‌اوت، 403 (جیوبلاک؟)، 500، خطای شبکه.
# فقط dead حذف می‌شود؛ unknown در لیست می‌ماند و دلیلش در
# suspect_channels.txt نوشته می‌شود تا بعداً بررسی شود. چکی که از یک
# کشور/شبکه دیگر انجام شود نمی‌تواند «مرده» را از «برای من بسته است»
# تشخیص دهد، پس کانالی به خاطر سگمنت یا جیوبلاک حذف نمی‌شود.
# وقتی یک کانال از چند منبع با لینک‌های متفاوت می‌آید، همه نگه داشته
# می‌شوند تا برای هر کانال چند راه پخش وجود داشته باشد. فقط کپی‌های
# کاملاً یکسان (اسم + لینک یکسان) حذف می‌شوند.
# اگر رفتار قبلی (یک لینک برای هر اسم) را خواستی، این را False کن:
KEEP_NAME_DUPLICATES = True

# ==============================
# FETCH PLAYLIST
# ==============================

def fetch_playlist(url):
    for _ in range(PLAYLIST_RETRIES + 1):
        try:
            r = SESSION.get(url, timeout=PLAYLIST_TIMEOUT, allow_redirects=True)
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
    """یک بار چک. نتیجه: ("live" | "dead" | "invalid" | "unknown", دلیل)."""
    url_lower = url.lower()
    is_hls = (
        ".m3u8" in url_lower or
        "/stream?" in url_lower or
        "playlist.m3u" in url_lower or
        "/segment?" in url_lower
    )
    try:
        if is_hls:
            r = SESSION.get(url, timeout=STREAM_TIMEOUT, allow_redirects=True, stream=True)
            try:
                if r.status_code in (200, 206):
                    content = _read_playlist_head(r)
                    if "#EXTM3U" in content or "#EXT-X-" in content or "#EXTINF" in content:
                        return "live", f"HTTP {r.status_code}"
                    ct = r.headers.get("content-type", "")
                    if "mpegurl" in ct or "m3u" in ct:
                        return "live", f"HTTP {r.status_code} ({ct})"
                    return "invalid", f"HTTP {r.status_code} ولی محتوا پلی‌لیست نیست"
                if r.status_code in DEAD_STATUSES:
                    return "dead", f"HTTP {r.status_code}"
                return "unknown", f"HTTP {r.status_code}"
            finally:
                r.close()
        # غیر HLS (رادیو و ...): اول HEAD، اگر نشد GET
        try:
            r = SESSION.head(url, timeout=STREAM_TIMEOUT, allow_redirects=True)
            if r.status_code in (200, 206):
                return "live", f"HTTP {r.status_code} (HEAD)"
            if r.status_code in DEAD_STATUSES:
                return "dead", f"HTTP {r.status_code} (HEAD)"
        except Exception:
            pass  # بعضی سرورها HEAD را قبول نمی‌کنند؛ با GET ادامه بده
        r = SESSION.get(url, timeout=STREAM_TIMEOUT, stream=True, allow_redirects=True)
        try:
            if r.status_code in (200, 206):
                return "live", f"HTTP {r.status_code}"
            if r.status_code in DEAD_STATUSES:
                return "dead", f"HTTP {r.status_code}"
            return "unknown", f"HTTP {r.status_code}"
        finally:
            r.close()
    except requests.exceptions.Timeout:
        return "unknown", "timeout"
    except requests.exceptions.RequestException as e:
        return "unknown", f"خطای شبکه: {type(e).__name__}"
    except Exception as e:
        return "unknown", f"خطا: {type(e).__name__}"

def check_url(url):
    """با تلاش مجدد و مکث بین تلاش‌ها. فقط مرگ قطعی dead است."""
    last = ("unknown", "بدون تلاش")
    for attempt in range(CHECK_ATTEMPTS):
        status, reason = _check_once(url)
        if status == "live":
            return status, reason
        if status == "dead":
            return status, reason
        # "invalid" و "unknown" ممکن است لحظه‌ای باشند؛ دوباره امتحان کن.
        last = (status, reason)
        if attempt < CHECK_ATTEMPTS - 1:
            time.sleep(BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)])
    # محتوای غیرپلی‌لیست بعد از همه‌ی تلاش‌ها = مرده؛ بقیه = نامعلوم (می‌ماند).
    if last[0] == "invalid":
        return "dead", last[1]
    return last

# ==============================
# PARSE M3U
# ==============================
# خطوط #EXTVLCOPT و #KODIPROP بین EXTINF و URL هم تحمل و هم در خروجی
# حفظ می‌شوند (نسخه قبلی این کانال‌ها را بی‌صدا حذف می‌کرد).
# لینک‌های جایگزین (Yedek, Yedek2, ...) داخل خط EXTINF هم خوانده می‌شوند:
# اگر لینک اصلی مرده باشد ولی یک Yedek زنده باشد، Yedek جایگزین می‌شود.

YEDEK_RE = re.compile(r'Yedek\d*="([^"]+)"')

def parse_m3u(text):
    channels = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("#EXTINF"):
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
# NORMALIZE NAME
# ==============================

def normalize_name(name):
    return " ".join(name.strip().lower().split())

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

    print(f"\nTotal channels to check: {len(all_channels)}")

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

    live_channels = []
    dropped = []
    suspect = []
    seen_exact = set()
    seen_names = set()

    for ch in all_channels:
        main_status, main_reason = verdicts.get(ch["url"], ("unknown", "چک نشد"))
        final_url = ch["url"]
        status = None
        reason = main_reason

        if main_status == "live":
            status = "live"
        else:
            # اول یک Yedek زنده را امتحان کن
            swapped = False
            for b in ch.get("backups", []):
                b_status, _b_reason = verdicts.get(b, ("unknown", "چک نشد"))
                if b_status == "live":
                    final_url = b
                    status = "backup"
                    reason = f"لینک اصلی {main_status} ({main_reason})؛ Yedek زنده جایگزین شد"
                    swapped = True
                    break
            if not swapped:
                if main_status == "unknown":
                    # نامعلوم = می‌ماند (تأخیر، قطعی لحظه‌ای، جیوبلاک؟)
                    status = "kept-unknown"
                else:
                    # لینک اصلی مرده است؛ اگر Yedek نامعلوم هست، آن را نگه دار
                    unk = None
                    for b in ch.get("backups", []):
                        if verdicts.get(b, ("unknown", ""))[0] == "unknown":
                            unk = b
                            break
                    if unk is not None:
                        final_url = unk
                        status = "kept-unknown"
                        reason = f"لینک اصلی مرده ({main_reason})؛ Yedek نامعلوم نگه داشته شد"
                    else:
                        # همه‌ی راه‌ها مرده‌اند — فقط این یکی حذف می‌شود
                        dropped.append({
                            "name": ch["name"],
                            "url": ch["url"],
                            "reason": main_reason,
                            "backups": ch.get("backups", []),
                        })
                        continue

        name_norm = normalize_name(ch["name"])
        exact_key = (name_norm, final_url)
        if exact_key in seen_exact:
            continue  # کپی کاملاً یکسان؛ کانال حذف نشده، کپی‌اش حذف شده
        seen_exact.add(exact_key)
        if not KEEP_NAME_DUPLICATES:
            if name_norm in seen_names:
                continue
            seen_names.add(name_norm)

        if status == "kept-unknown":
            suspect.append({"name": ch["name"], "url": final_url, "reason": reason})

        out = dict(ch)
        out["url"] = final_url
        out["status"] = status
        out["reason"] = reason
        if final_url != ch["url"]:
            out["original_url"] = ch["url"]
        live_channels.append(out)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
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
    print(f"\nTotal in list: {len(live_channels)} (live: {n_live}, backup Yedek: {n_backup}, kept-unknown: {len(suspect)})")
    print(f"Dropped (proven dead only): {len(dropped)} (see {DROPPED_FILE})")
    print(f"Kept but inconclusive: {len(suspect)} (see {SUSPECT_FILE})")
    print("Script completed successfully.")

if __name__ == "__main__":
    main()
