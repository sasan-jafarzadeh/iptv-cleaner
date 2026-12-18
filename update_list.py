import requests
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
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
    "https://raw.githubusercontent.com/nexonic-technologies/nexonic-iptv/main/playlists/countries/tr.m3u",   # ترکیه، فقط کانال‌های تأییدشده (99 کانال)
    # OneElevate TV channel index (2026-12-11): JSON, converted in fetch_playlist
    "https://cdnw-onetv.github.io/geoindex.json",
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
UNTRANSLITERATED_FILE = "untransliterated.txt"
SOURCES_HEALTH_FILE = "sources_health.txt"
# Publish guard: refuse to publish if the new list is smaller than this
# fraction of the previous live_list.m3u (e.g. a mass source outage).
PUBLISH_GUARD_MIN_RATIO = 0.70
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
# - یک استریم فقط یک ردیف دارد، هرچند با چند اسم آمده باشد؛ اسم نمایشی از
#   نو ساخته می‌شود: کوتاه‌ترین اسم پایه + کیفیتِ تأییدشده (به پله‌ی
#   استاندارد گرد می‌شود؛ 1082←1080) + « [?]» اگر کانال نامشخص است.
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
            if r.status_code == 200 and url.endswith("geoindex.json"):
                return onetv_to_m3u(r.json())
            if r.status_code == 200 and "#EXTM3U" in r.text:
                return r.text
        except Exception:
            pass
    return None

def onetv_to_m3u(data):
    """OneElevate TV geoindex.json -> M3U text (main + backup URLs)."""
    cats = ["persian_tv", "kurdish_tv", "turkish_tv", "arabic_tv",
             "irib_sepehr_tv", "english_tv", "afghan_tv", "others_tv"]
    lines = ["#EXTM3U"]
    for cat in cats:
        for row in data.get(cat, []):
            title = (row.get("title") or "").strip()
            # Distinct names so other apps do not dedupe servers
            # of one channel into a single row (user 2026-12-13).
            title = re.sub(r"\(\s*(Server|Backup)\s*(\d*)\s*\)",
                           lambda m: ("- " + m.group(1) + " " + m.group(2)).strip(), title).strip()
            if not title:
                continue
            logo = row.get("remoteImageResource") or ""
            group = (row.get("description") or "").strip()
            for key in ("url", "backupUrl", "backupUrl1", "backupUrl2", "url2"):
                u = (row.get(key) or "").strip()
                if not u.startswith("http") or ".m3u8" not in u:
                    continue
                if "youtube" in u:
                    continue
                lines.append(f'#EXTINF:-1 tvg-logo="{logo}" group-title="{group}",{title}')
                ref = (row.get("streamingUrlReferer") or "").strip()
                if ref:
                    lines.append(f"#EXTVLCOPT:http-referrer={ref}")
                lines.append(u)
    return "\n".join(lines)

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
    """(بیشترین ارتفاع، بیشترین bitrate، HEVC؟) از روی master playlist."""
    heights = [int(h) for _, h in RESOLUTION_RE.findall(content or "")]
    bws = [int(b) for b in BANDWIDTH_RE.findall(content or "")]
    hevc = bool(re.search(r'CODECS="[^"]*(hvc1|hev1)', content or ""))
    return (max(heights) if heights else 0, max(bws) if bws else 0, hevc)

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
    """یک بار چک. نتیجه: (status, reason, master_height, bandwidth, hevc)."""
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
                        mh, bw, hevc = quality_from_head(content)
                        return "live", f"HTTP {r.status_code}", mh, bw, hevc
                    ct = r.headers.get("content-type", "")
                    if "mpegurl" in ct or "m3u" in ct:
                        return "live", f"HTTP {r.status_code} ({ct})", 0, 0, False
                    return "invalid", f"HTTP {r.status_code} ولی محتوا پلی‌لیست نیست", 0, 0, False
                if r.status_code in DEAD_STATUSES:
                    return "dead", f"HTTP {r.status_code}", 0, 0, False
                return "unknown", f"HTTP {r.status_code}", 0, 0, False
            finally:
                r.close()
        # غیر HLS (رادیو و ...): اول HEAD، اگر نشد GET
        try:
            r = SESSION.head(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), allow_redirects=True)
            if r.status_code in (200, 206):
                return "live", f"HTTP {r.status_code} (HEAD)", 0, 0, False
            if r.status_code in DEAD_STATUSES:
                return "dead", f"HTTP {r.status_code} (HEAD)", 0, 0, False
        except Exception:
            pass  # بعضی سرورها HEAD را قبول نمی‌کنند؛ با GET ادامه بده
        r = SESSION.get(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), stream=True, allow_redirects=True)
        try:
            if r.status_code in (200, 206):
                return "live", f"HTTP {r.status_code}", 0, 0, False
            if r.status_code in DEAD_STATUSES:
                return "dead", f"HTTP {r.status_code}", 0, 0, False
            return "unknown", f"HTTP {r.status_code}", 0, 0, False
        finally:
            r.close()
    except requests.exceptions.Timeout:
        return "unknown", "timeout", 0, 0, False
    except requests.exceptions.RequestException as e:
        return "unknown", f"خطای شبکه: {type(e).__name__}", 0, 0, False
    except Exception as e:
        return "unknown", f"خطا: {type(e).__name__}", 0, 0, False

def check_url(url):
    """با تلاش مجدد و مکث بین تلاش‌ها. فقط مرگ قطعی dead است."""
    last = ("unknown", "بدون تلاش", 0, 0, False)
    for attempt in range(CHECK_ATTEMPTS):
        status, reason, mh, bw, hevc = _check_once(url)
        if status == "live":
            return status, reason, mh, bw, hevc
        if status == "dead":
            return status, reason, mh, bw, hevc
        # "invalid" و "unknown" ممکن است لحظه‌ای باشند؛ دوباره امتحان کن
        # (بدون مکث: تلاش بعدی فوراً شروع می‌شود).
        last = (status, reason, mh, bw, hevc)
    # محتوای غیرپلی‌لیست بعد از همه‌ی تلاش‌ها = مرده؛ بقیه = نامعلوم (می‌ماند).
    if last[0] == "invalid":
        return ("dead",) + last[1:]
    return last

# ==============================
# FINGLISH NAMES
# ==============================
# تلویزیون Roku فونت فارسی ندارد؛ همه‌ی اسم‌ها باید لاتین (فینگلیش) باشند
# تا روی TV خوانده شوند. ترجمه کلمه‌به‌کلمه با دیکشنری است، نه حرف‌به‌حرف —
# چون فارسی مصوت کوتاه نمی‌نویسد، حرف‌به‌حرف «ورزش» را «vrzsh» می‌کند.
# کلمه‌ای که در دیکشنری نباشد با جدول حرفی برگردانده می‌شود و در
# untransliterated.txt ثبت می‌شود تا به دیکشنری اضافه شود.
# حروف ترکی/لاتین با اعراب هم به لاتین ساده برمی‌گردند (ş→s ،ğ→g ،ü→u ...).

FA_RE = re.compile(r"[\u0600-\u06FF]")
FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")

FA_PHRASES = {
    "بیبیسی": "BBC",
    "تیوی": "TV",
    "جهانبین": "Jahanbin",
    "آی فیلم": "iFilm",
}

FA_WORDS = {
    "شبکه": "Shabake", "رادیو": "Radio", "فیلم": "Film", "ایران": "Iran",
    "و": "va", "موسیقی": "Musighi", "فارس": "Fars", "خبر": "Khabar",
    "خراسان": "Khorasan", "لرستان": "Lorestan", "سلامت": "Salamat",
    "فردا": "Farda", "یک": "Yek", "آذربایجان": "Azarbayjan",
    "قرآن": "Quran", "ورزش": "Varzesh", "تلوبیون": "Telewebion",
    "اسپرت": "Sport", "نمایش": "Namayesh", "جهان": "Jahan",
    "اصفهان": "Esfahan", "تهران": "Tehran", "فارسی": "Farsi",
    "رضوی": "Razavi", "آی": "i", "امید": "Omid", "ایلام": "Ilam",
    "قزوین": "Qazvin", "نسیم": "Nasim", "آموزش": "Amuzesh",
    "نوین": "Novin", "مستند": "Mostanad", "خاوران": "Khavaran",
    "باران": "Baran", "خلیج": "Khalij", "پویا": "Puya", "کیش": "Kish",
    "سمنان": "Semnan", "همدان": "Hamedan", "آفتاب": "Aftab",
    "سهند": "Sahand", "اینترنشنال": "International", "پرس": "Press",
    "ملی": "Melli", "بوشهر": "Bushehr", "پارس": "Pars", "نصف": "Nesf",
    "افق": "Ofogh", "غربی": "Gharbi", "زاگرس": "Zagros",
    "خوزستان": "Khuzestan", "اشراق": "Eshragh", "دنا": "Dena",
    "جوان": "Javan", "کردستان": "Kordestan", "کانال": "Kanal",
    "یزد": "Yazd", "میهن": "Mihan", "رویا": "Roya", "تپش": "Tapesh",
    "هامون": "Hamun", "آبادان": "Abadan", "بی": "Bi",
    "مهاباد": "Mahabad", "انگلیسی": "Englisi", "سبلان": "Sabalan",
    "البرز": "Alborz", "کرمان": "Kerman", "اترک": "Atrak",
    "افلاک": "Aflak", "دژ": "Dezh", "خبربین": "Khabarbin",
    "کنگره": "Kongere", "ایرانیان": "Iranian", "فلسطین": "Falastin",
    "دیدگاه": "Didgah", "شما": "Shoma", "دو": "Do", "سنتی": "Sonati",
    "سینا": "Sina", "جهانبین": "Jahanbin", "حبیب": "Habib",
    "آوا": "Ava", "اقتصاد": "Eghtesad", "بامداد": "Bamdad",
    "ترتیل": "Tartil", "زیارت": "Ziarat", "شادی": "Shadi",
    "شمرون": "Shemrun", "صبا": "Saba", "فرهنگ": "Farhang",
    "لندن": "London", "معارف": "Maaref", "همراه": "Hamrah",
    "پیام": "Payam", "گفتگو": "Goftogu", "یار": "Yar", "زن": "Zan",
    "سان": "Sun", "موزیک": "Music", "آرا": "Ara",
    "چهارمحال": "Chaharmahal", "مرکزی": "Markazi", "شمالی": "Shomali",
    "زنجان": "Zanjan", "گیلان": "Gilan", "بین": "Bin",
    "جنوبی": "Jonubi", "هرمزگان": "Hormozgan",
    "کهگیلویه": "Kohgiluyeh", "سبزوار": "Sabzevar", "اردبیل": "Ardabil",
    "سه": "Se", "شرقی": "Sharghi", "سپهر": "Sepehr", "فراتر": "Faratar",
    "مازندران": "Mazandaran", "طبرستان": "Tabarestan",
    "سیستان": "Sistan", "پنج": "Panj", "چهار": "Chahar",
    "کارون": "Karun", "تابان": "Taban", "صدای": "Sedaye",
    "آمریکا": "Amrika", "لبیک": "Labayk", "مثبت": "Mosbat",
    "گرا": "Gara", "منوتو": "Manoto", "نت": "Net",
    "نواهنگ": "Navahang", "نور": "Nur", "ولایت": "Velayat",
    "تی": "Ti", "وی": "Vi", "جدید": "Jadid", "گلخانه": "Golkhaneh",
    "گلستان": "Golestan", "سی": "Si",
    "آریایی": "Aryayi", "آوانگ": "Avang", "آیفیلم": "iFilm",
    "اسرائیل": "Esrail", "الجزیره": "Aljazeera", "العالم": "Alalam",
    "الکوثر": "Alkowsar", "انرژی": "Energy", "تبرستان": "Tabarestan",
    "تماشا": "Tamasha", "مستقل": "Mostaghel",
}

# فقط برای کلمه‌هایی که در دیکشنری نیستند (آخرین راه‌حل).
FA_CHARMAP = {
    "ا": "a", "آ": "a", "ب": "b", "پ": "p", "ت": "t", "ث": "s",
    "ج": "j", "چ": "ch", "ح": "h", "خ": "kh", "د": "d", "ذ": "z",
    "ر": "r", "ز": "z", "ژ": "zh", "س": "s", "ش": "sh", "ص": "s",
    "ض": "z", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f",
    "ق": "gh", "ک": "k", "گ": "g", "ل": "l", "م": "m", "ن": "n",
    "و": "v", "ه": "h", "ی": "y", "ء": "", "ؤ": "o", "ئ": "y",
    "ة": "h",
}

_UNMAPPED = set()  # کلمه‌هایی که با جدول حرفی برگردانده شدند

def _fold_ascii(text):
    """حروف لاتین با اعراب را به لاتین ساده برمی‌گرداند (ş→s ،ü→u ...)."""
    text = (text.replace("ı", "i").replace("İ", "I")
                .replace("ø", "o").replace("æ", "ae").replace("œ", "oe")
                .replace("ß", "ss").replace("đ", "d").replace("ł", "l"))
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    return folded.encode("ascii", "ignore").decode("ascii")

def _charmap_word(word):
    return "".join(FA_CHARMAP.get(ch, ch) for ch in word)

def _transliterate_token(token):
    if token in FA_WORDS:
        return FA_WORDS[token]
    _UNMAPPED.add(token)
    return _charmap_word(token)

def _split_punct(token):
    """پیشوند/پسوند نگارشی (پرانتز و ...) را از هسته‌ی کلمه جدا کن."""
    i = 0
    while i < len(token) and not token[i].isalnum():
        i += 1
    j = len(token)
    while j > i and not token[j - 1].isalnum():
        j -= 1
    return token[:i], token[i:j], token[j:]

def _extinf_split(line):
    """خط EXTINF را از اولین کاما بیرون از گیومه جدا کن: (head, display_name)."""
    in_q = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_q = not in_q
        elif ch == "," and not in_q:
            return line[:i], line[i + 1:]
    return line, ""

def to_finglish(name):
    """اسم کانال را به فینگلیش (لاتین ساده) برمی‌گرداند."""
    if not name:
        return name
    text = name.translate(FA_DIGITS)
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = text.replace("‌", "")  # نیم‌فاصله را حذف کن («جهان‌بین» ← «جهانبین»)
    for ph, rep in FA_PHRASES.items():
        text = text.replace(ph, rep)
    if not FA_RE.search(text):
        return _fold_ascii(text)
    out = []
    for token in text.split(" "):
        if not token:
            continue
        pre, core, post = _split_punct(token)
        if core and FA_RE.search(core):
            out.append(pre + _transliterate_token(core) + post)
        elif core:
            out.append(pre + _fold_ascii(core) + post)
        else:
            out.append(token)
    return _fold_ascii(" ".join(out))

# ==============================
# GROUPING (two-level, uniform)
# ==============================
# The user asked (2026-12-01) for channel groups that are transparent and
# useful. Raw group-title comes from 22 sources, each with its own names —
# "General", "News", "Haber", "خبر" for one topic, and "General" alone
# holding ~500 channels. So the cleaner rewrites group-title to a fixed
# two-level value: "Country | Topic", e.g. "Turkey | Sports".
# Level 1 — country/region, from tvg-id, name and source (in that order):
#   Iran | Turkey | Persian (Persian-language, outside Iran) | Azerbaijan | Other
# Level 2 — topic, from group-title first, then channel-name keywords.
# Override (2026-12-01): CHANNEL_GROUPS below holds groups verified from
# each channel's own official website — it takes precedence over inference.
# A channel listed there gets exactly the group its site confirms; anything
# not listed keeps the inferred group above.
# Country is inferred, not authoritative: a channel whose tvg-id/name give
# no signal lands in "Other" / "Persian" only on a clear Persian signal.
# The web player and IPTVnator read group-title verbatim as filter chips,
# so this one change fixes grouping there too; the Roku app keeps its own
# country-first logic and is untouched.

# ==============================
# CHANNEL_GROUPS — verified overrides (2026-12-01)
# ==============================
# Groups verified from each channel's OWN official website, not guessed:
# TRT's corporate TV page, tv8.com.tr ("Turkiye'nin Eglence Kanali"),
# tv1.ir / tv3.ir / tvnasim.ir / varzeshtv.ir / qurantv.ir, iranintl.com,
# bbc.com/persian, manototv.com, gemtv.co, aztv.az, and the other
# broadcasters' own sites. This table takes precedence over the
# keyword/tvg-id inference in normalize_country/normalize_topic: a
# channel listed here gets exactly the group its official site confirms.
# Anything not listed keeps the inferred group. Keys are Finglish names
# as they appear in the playlist; the lookup is case-insensitive and
# also tries the "base" name (quality suffixes like " (1080p)", " HD",
# " S" stripped), so one row covers all variants of a channel.
# Base names are included as keys too, so a bare name ("TRT 1") hits
# even when the playlist only ever carried suffixed variants.
# Sources per row: ~/workspace/grouping-{trt,turkey-commercial,iran,
# iran-nationals,persian-azeri}.txt. Rows whose source is Wikipedia
# (official site dead/absent) are the only non-official ones; rows the
# researcher could not open are still the channel's own stated identity.
CHANNEL_GROUPS = {
    '24 TV': ('Turkey', 'News'),
    '247 Box TV': ('Iran', 'Entertainment'),
    '360': ('Turkey', 'Entertainment'),
    '4U TV': ('Persian', 'Entertainment'),
    '4U TV (720p)': ('Persian', 'Entertainment'),
    'A Haber': ('Turkey', 'News'),
    'A Spor': ('Turkey', 'Sports'),
    'A2': ('Turkey', 'Series'),
    'A2TV': ('Turkey', 'Series'),
    'Abadan': ('Iran', 'General'),
    'Abadan TV': ('Iran', 'General'),
    'Abadan TV (1080p)': ('Iran', 'General'),
    'Aflak TV': ('Iran', 'General'),
    'Aflak TV (576p)': ('Iran', 'General'),
    'Afroturk TV': ('Turkey', 'General'),
    'Aftab': ('Iran', 'General'),
    'Aftab TV': ('Iran', 'General'),
    'Aftab TV (1080p)': ('Iran', 'General'),
    'AKIT TV': ('Turkey', 'News'),
    'Aksu TV': ('Turkey', 'General'),
    'Al Arabiya': ('Other', 'News'),
    'Al Jazeera': ('Other', 'News'),
    'Al Jazeera (1080p)': ('Other', 'News'),
    'Al Jazeera Arabic': ('Other', 'News'),
    'Al-Mahdi TV': ('Persian', 'Religious'),
    'Al-Mahdi TV (1080p)': ('Persian', 'Religious'),
    'Al-Rafidain TV': ('Other', 'News'),
    'Al-Rafidain TV (720p)': ('Other', 'News'),
    'Al-Rafidain TV (720p) [Not 24/7]': ('Other', 'News'),
    'Al-Zahra TV Turkic': ('Turkey', 'Religious'),
    'Alalam': ('Iran', 'News'),
    'Alanya Posta TV': ('Turkey', 'News'),
    'Alborz': ('Iran', 'General'),
    'Alborz TV': ('Iran', 'General'),
    'Alborz TV (1080p)': ('Iran', 'General'),
    'Aljazeera Englisi': ('Other', 'News'),
    'Alkowsar': ('Iran', 'Religious'),
    'Almahriah TV': ('Other', 'News'),
    'Altas TV': ('Turkey', 'General'),
    'Amuzesh': ('Iran', 'General'),
    'Anadolu Net TV': ('Turkey', 'General'),
    'AnewZ TV': ('Azerbaijan', 'News'),
    'APA Tv': ('Azerbaijan', 'News'),
    'Ara': ('Iran', 'General'),
    'Ara TV': ('Iran', 'General'),
    'Ara TV (720p)': ('Iran', 'General'),
    'ARB 24': ('Azerbaijan', 'News'),
    'AS TV': ('Turkey', 'General'),
    'Asil TV': ('Iran', 'General'),
    'Asil TV (576p)': ('Iran', 'General'),
    'Atrak': ('Iran', 'General'),
    'Atrak TV': ('Iran', 'General'),
    'Atrak TV (576p)': ('Iran', 'General'),
    'ATV': ('Turkey', 'General'),
    'ATV Alanya': ('Turkey', 'General'),
    'ATV Avrupa': ('Turkey', 'General'),
    'AVA Family': ('Iran', 'Entertainment'),
    'AVA Series': ('Iran', 'Series'),
    'Avang': ('Persian', 'Music'),
    'Avang TV': ('Persian', 'Music'),
    'Avang TV (1080p)': ('Persian', 'Music'),
    'Az Star TV': ('Azerbaijan', 'General'),
    'Az Star TV (1080p)': ('Azerbaijan', 'General'),
    'Az TV': ('Azerbaijan', 'General'),
    'Azad TV': ('Azerbaijan', 'General'),
    'Azarbayjan Gharbi': ('Iran', 'General'),
    'Baby TV': ('Turkey', 'Kids'),
    'BabyFirst': ('Other', 'Kids'),
    'BabyFirst (720p)': ('Other', 'Kids'),
    'Baku.TV': ('Azerbaijan', 'News'),
    'Baran': ('Iran', 'General'),
    'Baran TV': ('Iran', 'General'),
    'Baran TV (1080p)': ('Iran', 'General'),
    'BBC Earth': ('Other', 'Documentary'),
    'BBC Earth (1080p)': ('Other', 'Documentary'),
    'BBC Farsi': ('Persian', 'News'),
    'BBC First Turkiye': ('Turkey', 'Series'),
    'BBC News': ('Other', 'News'),
    'BBC News (720p)': ('Other', 'News'),
    'BBC One': ('Other', 'General'),
    'BBC One (720p)': ('Other', 'General'),
    'BBC Persian': ('Persian', 'News'),
    'BBC Persian (1080p)': ('Persian', 'News'),
    'BBC Persian (720p)': ('Persian', 'News'),
    'beIN Sports 1': ('Turkey', 'Sports'),
    'beIN SPORTS XTRA': ('Other', 'Sports'),
    'beIN SPORTS XTRA (1080p)': ('Other', 'Sports'),
    'Belarus-5': ('Other', 'Sports'),
    'Belarus-5 (1080p)': ('Other', 'Sports'),
    'Benguturk TV': ('Turkey', 'News'),
    'Beyaz TV': ('Turkey', 'Entertainment'),
    'Bi Kanal': ('Turkey', 'Sports'),
    'Bloomberg': ('Other', 'News'),
    'Bloomberg HT': ('Turkey', 'News'),
    'Boushehr TV': ('Iran', 'General'),
    'Boushehr TV (576p)': ('Iran', 'General'),
    'Bric ve Satranc TV': ('Turkey', 'Sports'),
    'BRTV': ('Turkey', 'General'),
    'Bursa TV': ('Turkey', 'News'),
    'Bushehr': ('Iran', 'General'),
    'Cafe Trade TV': ('Iran', 'General'),
    'Carousel': ('Other', 'Kids'),
    'Carousel (720p)': ('Other', 'Kids'),
    'Cartoon Network': ('Turkey', 'Kids'),
    'Cay TV': ('Turkey', 'News'),
    'CBC Sport': ('Azerbaijan', 'Sports'),
    'CBC Sport (1080p)': ('Azerbaijan', 'Sports'),
    'CBS News': ('Other', 'News'),
    'CGTN Documentary': ('Other', 'Documentary'),
    'CGTN Documentary (1080p)': ('Other', 'Documentary'),
    'CGTN English': ('Other', 'News'),
    'Channel One': ('Other', 'News'),
    'Channel One (576p)': ('Other', 'General'),
    'Channel One (United States)': ('Other', 'News'),
    'Che!': ('Other', 'Entertainment'),
    'Che! (576p)': ('Other', 'Entertainment'),
    'Ciftci TV': ('Turkey', 'Documentary'),
    'Cine 1': ('Turkey', 'General'),
    'Cinema': ('Persian', 'Movies'),
    'CNA Originals': ('Other', 'Documentary'),
    'CNA Originals (1080p)': ('Other', 'Documentary'),
    'CNBC-e': ('Turkey', 'News'),
    'CNN International': ('Other', 'News'),
    'CNN International (1080p)': ('Other', 'News'),
    'CNN Turk': ('Turkey', 'News'),
    'Comedy': ('Persian', 'Entertainment'),
    'Dena': ('Iran', 'General'),
    'Dena TV': ('Iran', 'General'),
    'Dena TV (576p)': ('Iran', 'General'),
    'Deniz Postasi TV': ('Turkey', 'General'),
    'DHA': ('Turkey', 'News'),
    'Didgah': ('Persian', 'News'),
    'Didgah TV': ('Persian', 'News'),
    'Didgah TV (480p)': ('Persian', 'News'),
    'Didgah TV (576p)': ('Persian', 'News'),
    'Disney Jr.': ('Turkey', 'Kids'),
    'Diyanet TV': ('Turkey', 'Religious'),
    'DMAX': ('Turkey', 'Documentary'),
    'Docs': ('Persian', 'Documentary'),
    'Documentary+': ('Other', 'Documentary'),
    'Documentary+ (1080p)': ('Other', 'Documentary'),
    'Dream Turk': ('Turkey', 'Music'),
    'DW': ('Other', 'News'),
    'DW (1080p)': ('Other', 'News'),
    'DW News': ('Other', 'News'),
    'Edessa TV': ('Turkey', 'General'),
    'Ekol Sports': ('Turkey', 'Sports'),
    'Ekol TV': ('Turkey', 'News'),
    'Ekoturk': ('Turkey', 'News'),
    'Elsharq TV': ('Other', 'News'),
    'English Club TV': ('Persian', 'General'),
    'Erfan Halgheh TV': ('Persian', 'Religious'),
    'Erfan Halgheh TV (720p)': ('Persian', 'Religious'),
    'ERTV': ('Turkey', 'General'),
    'ES TV': ('Turkey', 'General'),
    'Esfahan': ('Iran', 'General'),
    'Eshragh': ('Iran', 'General'),
    'Eshragh Network': ('Iran', 'General'),
    'Eshragh Network (1080p)': ('Iran', 'General'),
    'ETV Kayseri': ('Turkey', 'General'),
    'ETV Manisa': ('Turkey', 'General'),
    'Euro D': ('Turkey', 'Entertainment'),
    'Euronews English': ('Other', 'News'),
    'Euronews English (720p)': ('Other', 'News'),
    'Euronews russian': ('Other', 'News'),
    'Euronews russian (720p)': ('Other', 'News'),
    'Eurosport 1 Turkiye': ('Turkey', 'Sports'),
    'Eurosport 2 Turkiye': ('Turkey', 'Sports'),
    'Family': ('Persian', 'Movies'),
    'Fars': ('Iran', 'General'),
    'Fars TV': ('Iran', 'General'),
    'Fars TV (1080p)': ('Iran', 'General'),
    'Fashion TV': ('Other', 'Entertainment'),
    'FB TV': ('Turkey', 'Sports'),
    'FIFA+': ('Other', 'Sports'),
    'FIFA+ (720p)': ('Other', 'Sports'),
    'FIFA+ Women': ('Other', 'Sports'),
    'FIFA+ Women (720p)': ('Other', 'Sports'),
    'Fight': ('Persian', 'Sports'),
    'Film Screen': ('Turkey', 'Movies'),
    'Film Screen HD': ('Turkey', 'Movies'),
    'Finans Turk TV': ('Turkey', 'News'),
    'Flash Haber': ('Turkey', 'News'),
    'FloHockey': ('Other', 'Sports'),
    'FloHockey (1080p)': ('Other', 'Sports'),
    'Fortuna TV': ('Turkey', 'Entertainment'),
    'France 24': ('Other', 'News'),
    'France 24 (1080p)': ('Other', 'News'),
    'France 24 EN': ('Other', 'News'),
    'FREEDOM': ('Other', 'News'),
    'FREEDOM (1080p)': ('Other', 'News'),
    'Fubo Sports Network': ('Other', 'Sports'),
    'Fubo Sports Network (1080p)': ('Other', 'Sports'),
    'FUEL TV': ('Other', 'Sports'),
    'FUEL TV (1080p)': ('Other', 'Sports'),
    'FX': ('Turkey', 'Series'),
    'FX 1': ('Iran', 'Entertainment'),
    'FX 2': ('Iran', 'Entertainment'),
    'FX TV 1': ('Iran', 'Entertainment'),
    'FX TV 2': ('Iran', 'Entertainment'),
    'Ganj e Hozour TV': ('Persian', 'Religious'),
    'Ganj e Hozour TV (1080p)': ('Persian', 'Religious'),
    'Gaziantep GRT TV': ('Turkey', 'News'),
    'GEM 24B': ('Persian', 'Music'),
    'GEM Bollywood': ('Persian', 'Movies'),
    'GEM Classic': ('Persian', 'Movies'),
    'GEM Comedy': ('Persian', 'Entertainment'),
    'GEM Drama': ('Persian', 'Series'),
    'GEM Drama +': ('Persian', 'Series'),
    'GEM Drama Plus': ('Persian', 'Series'),
    'GEM Entertainment': ('Persian', 'Entertainment'),
    'GEM Film': ('Persian', 'Movies'),
    'GEM Fit': ('Persian', 'Sports'),
    'GEM Food': ('Persian', 'Entertainment'),
    'GEM Junior': ('Persian', 'Kids'),
    'GEM Kids': ('Persian', 'Kids'),
    'GEM Life': ('Persian', 'Entertainment'),
    'GEM Mifa': ('Persian', 'Music'),
    'GEM Mifa +': ('Persian', 'Music'),
    'GEM Mifa Plus': ('Persian', 'Music'),
    'GEM Nature': ('Persian', 'Documentary'),
    'GEM Onyx': ('Persian', 'Movies'),
    'GEM Pixel': ('Persian', 'Movies'),
    'GEM River': ('Persian', 'Entertainment'),
    'GEM River +': ('Persian', 'Entertainment'),
    'GEM River Plus': ('Persian', 'Entertainment'),
    'GEM Rubix': ('Persian', 'Movies'),
    'GEM Rubix +': ('Persian', 'Movies'),
    'GEM Rubix Plus': ('Persian', 'Movies'),
    'GEM Series': ('Persian', 'Series'),
    'GEM Series +': ('Persian', 'Series'),
    'GEM Series Plus': ('Persian', 'Series'),
    'GEM TV': ('Persian', 'Entertainment'),
    'GEM TV +': ('Persian', 'Entertainment'),
    'Get.factual': ('Other', 'Documentary'),
    'Get.factual (720p)': ('Other', 'Documentary'),
    'Golazo Network': ('Other', 'Sports'),
    'Golazo Network (720p)': ('Other', 'Sports'),
    'Golestan': ('Iran', 'General'),
    'GunAz TV': ('Azerbaijan', 'General'),
    'Guneydogu TV': ('Turkey', 'News'),
    'GZT': ('Turkey', 'News'),
    'Haber Global': ('Turkey', 'News'),
    'Haber61 TV': ('Turkey', 'News'),
    'Haberturk TV': ('Turkey', 'News'),
    'Habib': ('Iran', 'Religious'),
    'Habib TV': ('Iran', 'Religious'),
    'Habib TV (720p)': ('Iran', 'Religious'),
    'Halk TV': ('Turkey', 'News'),
    'Hamedan': ('Iran', 'General'),
    'Hamedan TV': ('Iran', 'General'),
    'Hamedan TV (1080p)': ('Iran', 'General'),
    'Hamedan TV (576p)': ('Iran', 'General'),
    'Hamoon': ('Iran', 'General'),
    'Hamoon TV': ('Iran', 'General'),
    'Hamoon TV (1080p)': ('Iran', 'General'),
    'Hamoon TV (576p)': ('Iran', 'General'),
    'Hamun': ('Iran', 'General'),
    'High Vision': ('Persian', 'Entertainment'),
    'High Vision (1080p)': ('Persian', 'Entertainment'),
    'High Vision TV': ('Persian', 'Entertainment'),
    'High Vision TV (1080p) [Not 24/7]': ('Persian', 'Entertainment'),
    'High Vision TV (576p)': ('Persian', 'Entertainment'),
    'Hispan TV': ('Iran', 'News'),
    'HodHod Farsi TV': ('Iran', 'Kids'),
    'HodHod Farsi TV (1080p)': ('Iran', 'Kids'),
    'HT Spor': ('Turkey', 'Sports'),
    'Hunat TV': ('Turkey', 'News'),
    'Icel TV': ('Turkey', 'News'),
    'ICnet 1': ('Persian', 'Religious'),
    'ICnet 2': ('Persian', 'Religious'),
    'icnet 3': ('Persian', 'Religious'),
    'Ictimai TV': ('Azerbaijan', 'General'),
    'IFilm': ('Iran', 'Movies'),
    'iFilm 2': ('Iran', 'Movies'),
    'iFilm 2 group-title="fylm va Musighi"': ('Iran', 'Movies'),
    'iFilm 2 S': ('Iran', 'Movies'),
    'iFilm Arabic': ('Iran', 'Movies'),
    'iFilm Arabic group-title="fylm va Musighi"': ('Iran', 'Movies'),
    'iFilm Arabic S': ('Iran', 'Movies'),
    'iFilm English': ('Iran', 'Movies'),
    'iFilm English S': ('Iran', 'Movies'),
    'iFilm Englisi': ('Iran', 'Movies'),
    'iFilm Farsi': ('Iran', 'Movies'),
    'iFilm Persian': ('Iran', 'Movies'),
    'iFilm Persian (1080p)': ('Iran', 'Movies'),
    'Ilam': ('Iran', 'General'),
    'Ilam TV': ('Iran', 'General'),
    'Ilam TV (576p)': ('Iran', 'General'),
    'Ilke TV': ('Turkey', 'News'),
    'Imam Hussein TV 1': ('Persian', 'Religious'),
    'Imam Hussein TV 1 (1080p)': ('Persian', 'Religious'),
    'Imam Hussein TV 1 (1080p) [Not 24/7]': ('Persian', 'Religious'),
    'Imam Hussein TV 6': ('Persian', 'Religious'),
    'Imam Hussein TV 6 (1080p)': ('Persian', 'Religious'),
    'InTrouble': ('Other', 'Sports'),
    'InTrouble (1080p)': ('Other', 'Sports'),
    'Iran Aryayi': ('Persian', 'Entertainment'),
    'Iran Farda': ('Persian', 'News'),
    'Iran International': ('Persian', 'News'),
    'Iran International (1080p)': ('Persian', 'News'),
    'Iran International 1080p': ('Persian', 'News'),
    'Iran International1': ('Persian', 'News'),
    'Iran International1 HD': ('Persian', 'News'),
    'Iran Jewish TV': ('Iran', 'Religious'),
    'Iran Jewish TV (720p)': ('Iran', 'Religious'),
    'Iran National Revolution TV': ('Persian', 'News'),
    'Iran Press': ('Iran', 'News'),
    'IraneFarda TV': ('Persian', 'News'),
    'IraneFarda TV (720p)': ('Persian', 'News'),
    'Iranian': ('Persian', 'Movies'),
    'IRIB': ('Iran', 'General'),
    'IRIB 1': ('Iran', 'General'),
    'IRIB 1 (1080p)': ('Iran', 'General'),
    'IRIB 2': ('Iran', 'General'),
    'IRIB 2 (1080p)': ('Iran', 'General'),
    'IRIB 3': ('Iran', 'Sports'),
    'IRIB 3 (1080p)': ('Iran', 'Sports'),
    'IRIB 3 (1082p)': ('Iran', 'Sports'),
    'IRIB 4': ('Iran', 'Documentary'),
    'IRIB 4 (576p)': ('Iran', 'Documentary'),
    'IRIB Amoozesh': ('Iran', 'General'),
    'IRIB Amoozesh S': ('Iran', 'General'),
    'IRIB Mostanad': ('Iran', 'Documentary'),
    'IRIB Namayesh': ('Iran', 'Movies'),
    'IRIB Nasim': ('Iran', 'Entertainment'),
    'IRIB Ofogh': ('Iran', 'Documentary'),
    'IRIB Omid': ('Iran', 'Kids'),
    'IRIB Omid (1080p)': ('Iran', 'Kids'),
    'IRIB Omid S': ('Iran', 'Kids'),
    'IRIB Pooya & Nahal': ('Iran', 'Kids'),
    'IRIB Quran': ('Iran', 'Religious'),
    'IRIB Salamat': ('Iran', 'General'),
    'IRIB Salamat S': ('Iran', 'General'),
    'IRIB Tamasha': ('Iran', 'Series'),
    'IRIB TV1': ('Iran', 'General'),
    'IRIB TV2': ('Iran', 'General'),
    'IRIB TV3': ('Iran', 'Sports'),
    'IRIB TV4': ('Iran', 'Documentary'),
    'IRIB TV4 S': ('Iran', 'Documentary'),
    'IRIB TV5/Tehran TV': ('Iran', 'General'),
    'IRIB TV5/Tehran TV S': ('Iran', 'General'),
    'IRIB UHD (2160p)': ('Iran', 'General'),
    'IRIB UHD-HDR': ('Iran', 'General'),
    'IRIB Varzesh': ('Iran', 'Sports'),
    'IRINN': ('Iran', 'News'),
    'IRINN (1080p)': ('Iran', 'News'),
    'IRINN 2': ('Iran', 'News'),
    'IRINN 2 (1080p)': ('Iran', 'News'),
    'Isfahan TV': ('Iran', 'General'),
    'Isfahan TV (576p)': ('Iran', 'General'),
    'Jahanbin': ('Iran', 'General'),
    'Jahanbin TV': ('Iran', 'General'),
    'Jahanbin TV (576p)': ('Iran', 'General'),
    'Junior': ('Persian', 'Kids'),
    'Kalemeh TV': ('Persian', 'Religious'),
    'Kan 11': ('Other', 'General'),
    'Kanal': ('Azerbaijan', 'General'),
    'Kanal 12': ('Turkey', 'Religious'),
    'Kanal 15': ('Turkey', 'General'),
    'Kanal 23': ('Turkey', 'News'),
    'Kanal 26': ('Turkey', 'General'),
    'Kanal 32': ('Turkey', 'News'),
    'Kanal 33': ('Turkey', 'News'),
    'Kanal 34': ('Turkey', 'General'),
    'Kanal 58': ('Turkey', 'General'),
    'Kanal 7': ('Turkey', 'Entertainment'),
    'Kanal 7 Avrupa': ('Turkey', 'Entertainment'),
    'Kanal B': ('Turkey', 'News'),
    'Kanal D': ('Turkey', 'Entertainment'),
    'Kanal D Drama': ('Turkey', 'Series'),
    'Kanal Firat': ('Turkey', 'General'),
    'Kanal Hayat': ('Turkey', 'Religious'),
    'Kanal Jadid': ('Persian', 'General'),
    'Kanal S': ('Azerbaijan', 'General'),
    'Kanal V': ('Turkey', 'General'),
    'Kanal Yek': ('Persian', 'General'),
    'Karoon TV': ('Iran', 'General'),
    'Kay TV': ('Turkey', 'General'),
    'Kayi TV': ('Turkey', 'General'),
    'Kent Turk': ('Turkey', 'General'),
    'Kerman': ('Iran', 'General'),
    'Kerman TV': ('Iran', 'General'),
    'Kerman TV (1080p)': ('Iran', 'General'),
    'Khabar': ('Iran', 'News'),
    'Khabar 2': ('Iran', 'News'),
    'Khabarbin': ('Persian', 'News'),
    'Khalij Fars': ('Iran', 'General'),
    'Khalij TV': ('Iran', 'General'),
    'Khalij-e Fars': ('Iran', 'General'),
    'Khalij-e Fars TV': ('Iran', 'General'),
    'Khalij-e Fars TV (576p)': ('Iran', 'General'),
    'Khavaran': ('Iran', 'General'),
    'Khavaran TV': ('Iran', 'General'),
    'Khavaran TV (576p)': ('Iran', 'General'),
    'Khorasan Razavi': ('Iran', 'General'),
    'Khorasan Razavi TV': ('Iran', 'General'),
    'Khorasan Razavi TV (1080p)': ('Iran', 'General'),
    'Khozestan TV': ('Iran', 'General'),
    'Khozestan TV (1080p)': ('Iran', 'General'),
    'Khozestan TV (576p)': ('Iran', 'General'),
    'Khuzestan': ('Iran', 'General'),
    'KIRN 670': ('Persian', 'News'),
    'Kish': ('Iran', 'General'),
    'Kish TV': ('Iran', 'General'),
    'Kish TV (576p)': ('Iran', 'General'),
    'KN Music TV': ('Azerbaijan', 'Music'),
    'KN Music TV (1080p)': ('Azerbaijan', 'Music'),
    'Kocaeli TV': ('Turkey', 'News'),
    'KON TV': ('Turkey', 'General'),
    'Kongere Iranian': ('Persian', 'News'),
    'Konya Olay TV': ('Turkey', 'General'),
    'Kordestan': ('Iran', 'General'),
    'Kordestan TV': ('Iran', 'General'),
    'Kordestan TV (576p)': ('Iran', 'General'),
    'Korea': ('Persian', 'Series'),
    'Kral Pop TV': ('Turkey', 'Music'),
    'KRT': ('Turkey', 'News'),
    'KTV Konya': ('Turkey', 'General'),
    'KTV Sport': ('Other', 'Sports'),
    'KTV Sport (1080p)': ('Other', 'Sports'),
    'Kurdistan TV': ('Other', 'General'),
    'Kurdistan TV (720p) [Not 24/7]': ('Other', 'General'),
    "L'Equipe": ('Other', 'Sports'),
    "L'Equipe (1080p)": ('Other', 'Sports'),
    'Lalegul TV': ('Turkey', 'Religious'),
    'Life TV': ('Turkey', 'News'),
    'Line TV': ('Turkey', 'General'),
    'Lorestan': ('Iran', 'General'),
    'Love Nature': ('Other', 'Documentary'),
    'Love Nature (2160p)': ('Other', 'Documentary'),
    'Love Nature HD (1080p)': ('Other', 'Documentary'),
    'LoveWorld Persia': ('Persian', 'Religious'),
    'LoveWorld Persia (1080p)': ('Persian', 'Religious'),
    'LoveWorld Persia (720p)': ('Persian', 'Religious'),
    'Luys TV': ('Turkey', 'General'),
    'M4 Sport': ('Other', 'Sports'),
    'M4 Sport (1080p)': ('Other', 'Sports'),
    'Maah TV': ('Persian', 'Movies'),
    'Maah TV (720p)': ('Persian', 'Movies'),
    'Mahabad': ('Iran', 'General'),
    'Mahabad TV': ('Iran', 'General'),
    'Mahabad TV (576p)': ('Iran', 'General'),
    'Manoto': ('Persian', 'Entertainment'),
    'Manoto TV': ('Persian', 'Entertainment'),
    'Marjaeyat TV Persian': ('Persian', 'Religious'),
    'Marjaeyat TV Persian (1080p)': ('Persian', 'Religious'),
    'Marjaeyat TV Persian (240p) [Not 24/7]': ('Persian', 'Religious'),
    'MaviKaradeniz TV': ('Turkey', 'News'),
    'MBC Persia': ('Persian', 'Entertainment'),
    'MBC Persia (1080p)': ('Persian', 'Entertainment'),
    'Med Muzik': ('Turkey', 'Music'),
    'Medical': ('Persian', 'General'),
    'Mekameleen TV': ('Other', 'News'),
    'Mekameleen TV (1080p)': ('Other', 'News'),
    'Meltem TV': ('Turkey', 'News'),
    'Mercan TV': ('Turkey', 'General'),
    'Meta Film TV': ('Iran', 'Movies'),
    'Metropol TV': ('Turkey', 'General'),
    'Mihan': ('Persian', 'News'),
    'Mihan TV': ('Persian', 'News'),
    'Mihan TV (1080p)': ('Persian', 'News'),
    'Minika Cocuk': ('Turkey', 'Kids'),
    'Minika Go': ('Turkey', 'Kids'),
    'Mohabat TV': ('Persian', 'Religious'),
    'Mohabat TV (540p)': ('Persian', 'Religious'),
    'Mohabat TV (Iran) (540p)': ('Persian', 'Religious'),
    'Mohabat TV (United States) (540p)': ('Persian', 'Religious'),
    'Moj TV': ('Turkey', 'General'),
    'Monster Jam': ('Other', 'Sports'),
    'Monster Jam (720p)': ('Other', 'Sports'),
    'Mostanad': ('Iran', 'Documentary'),
    'MTurk TV': ('Turkey', 'News'),
    'Music': ('Persian', 'Music'),
    'MyZen TV': ('Other', 'Entertainment'),
    'MyZen TV (720p)': ('Other', 'Entertainment'),
    'Namayesh': ('Iran', 'Movies'),
    'Namayesh TV': ('Iran', 'Movies'),
    'Namayesh TV (1080p)': ('Iran', 'Movies'),
    'Nasim': ('Iran', 'Entertainment'),
    'Nasim (1080p)': ('Iran', 'Entertainment'),
    'National Geographic Wild': ('Turkey', 'Documentary'),
    'National Iranian Congress TV': ('Persian', 'News'),
    'Natural TV': ('Turkey', 'General'),
    'NatureTime': ('Other', 'Documentary'),
    'NatureTime (1080p)': ('Other', 'Documentary'),
    'Navahang': ('Persian', 'Music'),
    'Navahang TV': ('Persian', 'Music'),
    'Navahang TV (720p)': ('Persian', 'Music'),
    'Nesf Jahan': ('Iran', 'General'),
    'Newsmax': ('Other', 'News'),
    'NHK World': ('Other', 'News'),
    'NHK World-Japan': ('Other', 'News'),
    'NHK World-Japan (1080p)': ('Other', 'News'),
    'NHL Network': ('Other', 'Sports'),
    'NHL Network (1080p)': ('Other', 'Sports'),
    'Noor': ('Iran', 'General'),
    'Noor TV': ('Iran', 'General'),
    'Noor TV (576p)': ('Iran', 'General'),
    'Noor TV (Iran) (576p)': ('Iran', 'General'),
    'NOW': ('Turkey', 'Entertainment'),
    'NTV': ('Turkey', 'News'),
    'NTV (1080p)': ('Other', 'General'),
    'Number 1 Ask': ('Turkey', 'Music'),
    'Number 1 Damar': ('Turkey', 'Music'),
    'Number 1 Dance': ('Turkey', 'Music'),
    'Number 1 Fashion One': ('Turkey', 'Music'),
    'Number 1 Turk': ('Turkey', 'Music'),
    'Number 1 TV': ('Turkey', 'Music'),
    'Nur': ('Iran', 'General'),
    'Ofogh': ('Iran', 'Documentary'),
    'Ofogh TV': ('Iran', 'Documentary'),
    'Ofogh TV (1080p)': ('Iran', 'Documentary'),
    'OlayTurk TV': ('Turkey', 'News'),
    'Omid': ('Iran', 'Kids'),
    'Omid e Iran TV': ('Persian', 'Entertainment'),
    'Omide Iran': ('Persian', 'Entertainment'),
    'On4 TV': ('Turkey', 'Religious'),
    'ORF 1': ('Other', 'General'),
    'OXIR TV': ('Iran', 'Entertainment'),
    'Parnian TV': ('Persian', 'General'),
    'Parnian TV (720p)': ('Persian', 'General'),
    'Pars': ('Persian', 'General'),
    'Pars TV': ('Persian', 'General'),
    'Pati TV': ('Turkey', 'Documentary'),
    'Payam Javan TV': ('Persian', 'General'),
    'Payam Javan TV (720p)': ('Persian', 'General'),
    'Payam Javan TV (720p) [Not 24/7]': ('Persian', 'General'),
    'Payame Aramesh TV': ('Persian', 'Religious'),
    'Payame Aramesh TV (720p)': ('Persian', 'Religious'),
    'PBC Tapesh TV': ('Persian', 'Entertainment'),
    'PBC Tapesh TV (1080p)': ('Persian', 'Entertainment'),
    'PBC Tapesh TV (720p)': ('Persian', 'Entertainment'),
    'Pershyi': ('Other', 'General'),
    'Pershyi (1080p)': ('Other', 'General'),
    'Persiana Cinema': ('Persian', 'Movies'),
    'Persiana Comedy': ('Persian', 'Entertainment'),
    'Persiana Docs': ('Persian', 'Documentary'),
    'Persiana Emirates': ('Persian', 'Series'),
    'Persiana Family': ('Persian', 'Movies'),
    'Persiana Fight': ('Persian', 'Sports'),
    'Persiana Folk': ('Persian', 'Music'),
    'Persiana Iranian': ('Persian', 'Movies'),
    'Persiana Junior': ('Persian', 'Kids'),
    'Persiana Korea': ('Persian', 'Series'),
    'Persiana Latino': ('Persian', 'Movies'),
    'Persiana Medical': ('Persian', 'General'),
    'Persiana Music': ('Persian', 'Music'),
    'Persiana Nostalgia': ('Persian', 'Music'),
    'Persiana Plus': ('Persian', 'Movies'),
    'Persiana Plus One': ('Persian', 'Movies'),
    'Persiana Reality': ('Persian', 'Entertainment'),
    'Persiana Series': ('Persian', 'Series'),
    'Persiana Sport': ('Persian', 'Sports'),
    'Persiana Teen': ('Persian', 'Kids'),
    'Persiana Travel': ('Persian', 'Documentary'),
    'Persiana Turkiye': ('Persian', 'Entertainment'),
    'Persiana Vibe': ('Persian', 'Music'),
    'Persiana+': ('Persian', 'Movies'),
    'Pluto TV Competition': ('Other', 'Sports'),
    'Pluto TV Nature': ('Other', 'Documentary'),
    'Pluto TV Sport': ('Other', 'Sports'),
    'PMC': ('Persian', 'Music'),
    'PMC Royale': ('Persian', 'Music'),
    'PMC Royale (1080p)': ('Persian', 'Music'),
    'PMC Select': ('Persian', 'Music'),
    'Pooya TV': ('Iran', 'Kids'),
    'Pooya TV (1080p)': ('Iran', 'Kids'),
    'Pooya TV Plus': ('Iran', 'Kids'),
    'Pooya TV Plus (576p)': ('Iran', 'Kids'),
    'Power Dance': ('Turkey', 'Music'),
    'Power Love': ('Turkey', 'Music'),
    'Power TV': ('Turkey', 'Music'),
    'PowerTurk Akustik': ('Turkey', 'Music'),
    'PowerTurk Slow': ('Turkey', 'Music'),
    'PowerTurk Taptaze': ('Turkey', 'Music'),
    'PowerTurk TV': ('Turkey', 'Music'),
    'Press TV': ('Iran', 'News'),
    'Press TV (720p)': ('Iran', 'News'),
    'Press TV French': ('Iran', 'News'),
    'Press TV French (1080p)': ('Iran', 'News'),
    'QazSport': ('Other', 'Sports'),
    'QazSport (480p)': ('Other', 'Sports'),
    'Qazvin': ('Iran', 'General'),
    'Qazvin TV': ('Iran', 'General'),
    'Qazvin TV (576p)': ('Iran', 'General'),
    'Quran': ('Iran', 'Religious'),
    'Quran TV': ('Iran', 'Religious'),
    'Quran TV (1080p)': ('Iran', 'Religious'),
    'Quran TV (Iran) (1080p)': ('Iran', 'Religious'),
    'Radio Ava': ('Iran', 'Music'),
    'Radio Bamdad': ('Persian', 'General'),
    'Radio Eghtesad': ('Iran', 'News'),
    'Radio Farda': ('Persian', 'News'),
    'Radio Farda TV': ('Persian', 'News'),
    'Radio Farhang': ('Iran', 'Entertainment'),
    'Radio Goftogu': ('Iran', 'General'),
    'Radio Hamrah': ('Persian', 'News'),
    'Radio Iran': ('Iran', 'General'),
    'Radio Iran International': ('Persian', 'News'),
    'Radio Javan': ('Iran', 'Entertainment'),
    'Radio London LPR': ('Persian', 'General'),
    'Radio Maaref': ('Iran', 'Religious'),
    'Radio Mihan': ('Persian', 'News'),
    'Radio Namayesh': ('Iran', 'Entertainment'),
    'Radio Payam': ('Iran', 'Entertainment'),
    'Radio Quran': ('Iran', 'Religious'),
    'Radio Saba': ('Iran', 'Entertainment'),
    'Radio Salamat': ('Iran', 'General'),
    'Radio Shadi': ('Persian', 'Entertainment'),
    'Radio Tartil': ('Iran', 'Religious'),
    'Radio Tehran': ('Iran', 'General'),
    'Radio Varzesh': ('Iran', 'Sports'),
    'Radio Ziarat': ('Iran', 'Religious'),
    'Reality': ('Persian', 'Entertainment'),
    'Red Bull TV': ('Other', 'Sports'),
    'Red Bull TV (1080p)': ('Other', 'Sports'),
    'REN TV': ('Other', 'Entertainment'),
    'REN TV (576p)': ('Other', 'Entertainment'),
    "REV'N Action": ('Other', 'Sports'),
    "REV'N Action (720p)": ('Other', 'Sports'),
    'RFI Farsi': ('Persian', 'News'),
    'RTG int.': ('Other', 'Documentary'),
    'RTG TV': ('Other', 'Documentary'),
    'RTG TV (720p)': ('Other', 'Documentary'),
    'russia 1': ('Other', 'General'),
    'russia 1 (1080p)': ('Other', 'General'),
    'S Sport 2': ('Turkey', 'Sports'),
    'Sabalan': ('Iran', 'General'),
    'Sabalan TV': ('Iran', 'General'),
    'Sabalan TV (576p)': ('Iran', 'General'),
    'Sabz': ('Iran', 'General'),
    'Sabz TV': ('Iran', 'General'),
    'Sabz TV (576p)': ('Iran', 'General'),
    'Sahand': ('Iran', 'General'),
    'Sahand TV': ('Iran', 'General'),
    'Sahand TV (1080p)': ('Iran', 'General'),
    'Sahand TV (576p)': ('Iran', 'General'),
    'Salamat': ('Iran', 'General'),
    'Salamat TV': ('Iran', 'General'),
    'Salamat TV (576p)': ('Iran', 'General'),
    'Sarbedaran': ('Iran', 'General'),
    'Sarbedaran TV': ('Iran', 'General'),
    'Sarbedaran TV (720p)': ('Iran', 'General'),
    'Sat 7 Pars': ('Persian', 'Religious'),
    'Science & Vie TV': ('Other', 'Documentary'),
    'Science & Vie TV (720p)': ('Other', 'Documentary'),
    'Sedaye Amrika': ('Persian', 'News'),
    'Semnan': ('Iran', 'General'),
    'Semnan TV': ('Iran', 'General'),
    'Semnan TV (576p)': ('Iran', 'General'),
    'Sercem TV': ('Turkey', 'Religious'),
    'Series': ('Persian', 'Series'),
    'Setareh TV': ('Persian', 'Entertainment'),
    'SetMix': ('Persian', 'Music'),
    'Shabake 1': ('Iran', 'General'),
    'Shabake 2': ('Iran', 'General'),
    'Shabake 3': ('Iran', 'Sports'),
    'Shabake 4': ('Iran', 'Documentary'),
    'Shabake Abadan': ('Iran', 'General'),
    'Shabake Aflak': ('Iran', 'General'),
    'Shabake Aflak (Lorestan)': ('Iran', 'General'),
    'Shabake Aftab': ('Iran', 'General'),
    'Shabake Aftab (Markazi)': ('Iran', 'General'),
    'Shabake Alborz': ('Iran', 'General'),
    'Shabake Amuzesh': ('Iran', 'General'),
    'Shabake Ara': ('Iran', 'General'),
    'Shabake Ara (Chaharmahal)': ('Iran', 'General'),
    'Shabake Atrak': ('Iran', 'General'),
    'Shabake Atrak (Khorasan Shomali)': ('Iran', 'General'),
    'Shabake Azarbayjan Gharbi': ('Iran', 'General'),
    'Shabake Baran': ('Iran', 'General'),
    'Shabake Baran (Gilan)': ('Iran', 'General'),
    'Shabake Bushehr': ('Iran', 'General'),
    'Shabake Chahar': ('Iran', 'Documentary'),
    'Shabake Dena': ('Iran', 'General'),
    'Shabake Dena (Kohgiluyeh)': ('Iran', 'General'),
    'Shabake Do': ('Iran', 'General'),
    'Shabake Esfahan': ('Iran', 'General'),
    'Shabake Eshragh': ('Iran', 'General'),
    'Shabake Eshragh (Zanjan)': ('Iran', 'General'),
    'Shabake Faratar': ('Iran', 'General'),
    'Shabake Faratar (UHD)': ('Iran', 'General'),
    'Shabake Fars': ('Iran', 'General'),
    'Shabake Hamedan': ('Iran', 'General'),
    'Shabake Hamedan (Sina)': ('Iran', 'General'),
    'Shabake Hamun': ('Iran', 'General'),
    'Shabake Hamun (Sistan)': ('Iran', 'General'),
    'Shabake Ilam': ('Iran', 'General'),
    'Shabake Jahanbin': ('Iran', 'General'),
    'Shabake Karun': ('Iran', 'General'),
    'Shabake Kerman': ('Iran', 'General'),
    'Shabake Khabar': ('Iran', 'News'),
    'Shabake Khabar 2': ('Iran', 'News'),
    'Shabake Khalij Fars': ('Iran', 'General'),
    'Shabake Khalij Fars (Hormozgan)': ('Iran', 'General'),
    'Shabake Khavaran': ('Iran', 'General'),
    'Shabake Khavaran (Khorasan Jonubi)': ('Iran', 'General'),
    'Shabake Khorasan Razavi': ('Iran', 'General'),
    'Shabake Khuzestan': ('Iran', 'General'),
    'Shabake Kish': ('Iran', 'General'),
    'Shabake Kordestan': ('Iran', 'General'),
    'Shabake Mahabad': ('Iran', 'General'),
    'Shabake Mazandaran': ('Iran', 'General'),
    'Shabake Mazandaran (Tabarestan)': ('Iran', 'General'),
    'Shabake Mostanad': ('Iran', 'Documentary'),
    'Shabake Namayesh': ('Iran', 'Movies'),
    'Shabake Nasim': ('Iran', 'Entertainment'),
    'Shabake Nesf Jahan': ('Iran', 'General'),
    'Shabake Nesf Jahan (Esfahan)': ('Iran', 'General'),
    'Shabake Ofogh': ('Iran', 'Documentary'),
    'Shabake Omid': ('Iran', 'Kids'),
    'Shabake Panj': ('Iran', 'General'),
    'Shabake Panj (Tehran)': ('Iran', 'General'),
    'Shabake Qazvin': ('Iran', 'General'),
    'Shabake Quran': ('Iran', 'Religious'),
    'Shabake Sabalan': ('Iran', 'General'),
    'Shabake Sabalan (Ardabil)': ('Iran', 'General'),
    'Shabake Sabzevar': ('Iran', 'General'),
    'Shabake Sahand': ('Iran', 'General'),
    'Shabake Sahand (Azarbayjan Sharghi)': ('Iran', 'General'),
    'Shabake Salamat': ('Iran', 'General'),
    'Shabake Se': ('Iran', 'Sports'),
    'Shabake Semnan': ('Iran', 'General'),
    'Shabake Tehran': ('Iran', 'General'),
    'Shabake Varzesh': ('Iran', 'Sports'),
    'Shabake Yazd': ('Iran', 'General'),
    'Shabake Yazd (Taban)': ('Iran', 'General'),
    'Shabake Yek': ('Iran', 'General'),
    'Shabake Zagros': ('Iran', 'General'),
    'Shabake Zagros (Lorestan)': ('Iran', 'General'),
    'Shabakeh 7': ('Persian', 'Religious'),
    'Show Turk': ('Turkey', 'Entertainment'),
    'Show TV': ('Turkey', 'Entertainment'),
    'Simaye Azadi': ('Persian', 'News'),
    'Simaye Azadi (1080p)': ('Persian', 'News'),
    'SiNEMA 1': ('Turkey', 'Movies'),
    'SiNEMA Aile': ('Turkey', 'Movies'),
    'SiNEMA Aksiyon': ('Turkey', 'Movies'),
    'SiNEMA TV': ('Turkey', 'Movies'),
    'Sky News': ('Other', 'News'),
    'Sky News (1080p)': ('Other', 'News'),
    'Smithsonian Channel Selects': ('Other', 'Documentary'),
    'Sonati': ('Persian', 'Music'),
    'Sozcu TV': ('Turkey', 'News'),
    'Space TV': ('Azerbaijan', 'General'),
    'Spacetoon Turkey': ('Turkey', 'Kids'),
    'Sport1': ('Other', 'Sports'),
    'Sport1 (540p)': ('Other', 'Sports'),
    'Sportitalia': ('Other', 'Sports'),
    'Sportitalia (1080p)': ('Other', 'Sports'),
    'Star TV': ('Turkey', 'Entertainment'),
    'STS': ('Other', 'Entertainment'),
    'STS (576p)': ('Other', 'Entertainment'),
    'Sun Music': ('Persian', 'Music'),
    'Sun RTV': ('Turkey', 'General'),
    'T2': ('Persian', 'Music'),
    'T2 Movies': ('Persian', 'Movies'),
    'T2 TV': ('Persian', 'Music'),
    'Tabarestan': ('Iran', 'General'),
    'Tabarestan TV': ('Iran', 'General'),
    'Tabarestan TV (576p)': ('Iran', 'General'),
    'Tabii': ('Turkey', 'Series'),
    'TAGESSCHAU 24': ('Other', 'News'),
    'Tamasha': ('Iran', 'Series'),
    'Tamasha (1080p)': ('Iran', 'Series'),
    'Tapesh': ('Persian', 'Entertainment'),
    'Tapesh 2': ('Persian', 'Entertainment'),
    'Tapesh Iran': ('Persian', 'Entertainment'),
    'TBMM TV': ('Turkey', 'News'),
    'TBN Nejat TV': ('Persian', 'Religious'),
    'Tehran TV': ('Iran', 'General'),
    'Tehran TV (1080p)': ('Iran', 'General'),
    'Tele1': ('Turkey', 'News'),
    'Telewebion Sport 1': ('Iran', 'Sports'),
    'Telewebion Sport 2': ('Iran', 'Sports'),
    'Telewebion Sport 3': ('Iran', 'Sports'),
    'Tempo TV': ('Turkey', 'General'),
    'Teve2': ('Turkey', 'Entertainment'),
    'TGRT Belgesel': ('Turkey', 'Documentary'),
    'TGRT Haber': ('Turkey', 'News'),
    'TH Turk Haber TV': ('Turkey', 'News'),
    'Tin TV': ('Persian', 'Entertainment'),
    'Tin TV (720p)': ('Persian', 'Entertainment'),
    'Tivi 6': ('Turkey', 'General'),
    'TJK TV': ('Turkey', 'Sports'),
    'TJK TV 2': ('Turkey', 'Sports'),
    'TLC': ('Turkey', 'Entertainment'),
    'TM TV': ('Persian', 'General'),
    'TM TV (720p)': ('Persian', 'General'),
    'TM TV (United States) (720p)': ('Persian', 'General'),
    'Ton TV': ('Turkey', 'General'),
    'Trace Sport Stars': ('Other', 'Sports'),
    'Trace Sport Stars (1080p)': ('Other', 'Sports'),
    'Travel': ('Persian', 'Documentary'),
    'Travelxp': ('Other', 'Documentary'),
    'TRT': ('Turkey', 'General'),
    'TRT 1': ('Turkey', 'Entertainment'),
    'TRT 1 (1080p)': ('Turkey', 'Entertainment'),
    'TRT 1 (1440p)': ('Turkey', 'Entertainment'),
    'TRT 1 FHD': ('Turkey', 'Entertainment'),
    'TRT 2': ('Turkey', 'Documentary'),
    'TRT 2 (1440p)': ('Turkey', 'Documentary'),
    'TRT 2 (1440p) [Geo-blocked]': ('Turkey', 'Documentary'),
    'TRT 2 (Kultur & Belgesel)': ('Turkey', 'Documentary'),
    'TRT 2 G': ('Turkey', 'Documentary'),
    'TRT 3': ('Turkey', 'Sports'),
    'TRT 3 (1080p)': ('Turkey', 'Sports'),
    'TRT 3 (720p)': ('Turkey', 'Sports'),
    'TRT 3 / TBMM TV': ('Turkey', 'Sports'),
    'TRT 3 Spor / TBMM TV': ('Turkey', 'Sports'),
    'TRT 4K': ('Turkey', 'General'),
    'TRT ARABI': ('Turkey', 'News'),
    'TRT Arabi (1080p) [Not 24/7]': ('Turkey', 'News'),
    'TRT Arabi (1440p)': ('Turkey', 'News'),
    'TRT ARABI HD': ('Turkey', 'News'),
    'TRT AVAZ': ('Turkey', 'General'),
    'TRT Avaz (1440p)': ('Turkey', 'General'),
    'TRT Avaz (720p)': ('Turkey', 'General'),
    'TRT AVAZ HD': ('Turkey', 'General'),
    'TRT Belgesel': ('Turkey', 'Documentary'),
    'TRT Belgesel (720p)': ('Turkey', 'Documentary'),
    'TRT COCUK': ('Turkey', 'Kids'),
    'TRT Cocuk (1440p)': ('Turkey', 'Kids'),
    'TRT COCUK DIYANET': ('Turkey', 'Kids'),
    'TRT COCUK DIYANET HD': ('Turkey', 'Kids'),
    'TRT COCUK HD': ('Turkey', 'Kids'),
    'TRT DIYANET COCUK': ('Turkey', 'Kids'),
    'TRT Diyanet Cocuk (1440p)': ('Turkey', 'Kids'),
    'TRT Diyanet Cocuk (720p)': ('Turkey', 'Kids'),
    'TRT EBA': ('Turkey', 'General'),
    'TRT EBA (720p)': ('Turkey', 'General'),
    'TRT EBA Ilkokul': ('Turkey', 'Kids'),
    'TRT EBA Ilkokul (720p)': ('Turkey', 'Kids'),
    'TRT EBA Lise': ('Turkey', 'General'),
    'TRT EBA Lise (720p)': ('Turkey', 'General'),
    'TRT EBA ORTAKUL': ('Turkey', 'Kids'),
    'TRT EBA Ortaokul': ('Turkey', 'Kids'),
    'TRT EBA ORTAOKUL HD': ('Turkey', 'Kids'),
    'TRT Genc': ('Turkey', 'General'),
    'TRT Genc (1440p)': ('Turkey', 'General'),
    'TRT Genc (1440p) [Geo-blocked]': ('Turkey', 'General'),
    'TRT HABER': ('Turkey', 'News'),
    'TRT Haber (1440p)': ('Turkey', 'News'),
    'TRT Haber (720p)': ('Turkey', 'News'),
    'TRT HABER FHD': ('Turkey', 'News'),
    'TRT HABER HD': ('Turkey', 'News'),
    'TRT KURDI': ('Turkey', 'General'),
    'TRT Kurdi (1440p)': ('Turkey', 'General'),
    'TRT Kurdi (720p)': ('Turkey', 'General'),
    'TRT KURDI HD': ('Turkey', 'General'),
    'TRT MUZIK': ('Turkey', 'Music'),
    'TRT Muzik (1080p)': ('Turkey', 'Music'),
    'TRT Muzik (720p)': ('Turkey', 'Music'),
    'TRT SPOR': ('Turkey', 'Sports'),
    'TRT Spor (720p)': ('Turkey', 'Sports'),
    'TRT Spor 2 G': ('Turkey', 'Sports'),
    'TRT Spor G': ('Turkey', 'Sports'),
    'TRT SPOR YILDIZ': ('Turkey', 'Sports'),
    'TRT Spor Yildiz (1440p)': ('Turkey', 'Sports'),
    'TRT Spor Yildiz (1440p) [Geo-blocked]': ('Turkey', 'Sports'),
    'TRT TURK': ('Turkey', 'General'),
    'TRT Turk (1440p)': ('Turkey', 'General'),
    'TRT Turk (720p)': ('Turkey', 'General'),
    'TRT TURK HD': ('Turkey', 'General'),
    'TRT WORLD': ('Turkey', 'News'),
    'TRT World (1080p)': ('Turkey', 'News'),
    'TRT WORLD HD': ('Turkey', 'News'),
    'TRT1': ('Turkey', 'Entertainment'),
    'TRT1 HD': ('Turkey', 'Entertainment'),
    'TRT2': ('Turkey', 'Documentary'),
    'TRT2 HD': ('Turkey', 'Documentary'),
    'TurkHaber TV': ('Turkey', 'News'),
    'Turkiye': ('Persian', 'Entertainment'),
    'TV 1': ('Turkey', 'General'),
    'TV 264': ('Turkey', 'News'),
    'TV 4': ('Turkey', 'Entertainment'),
    'TV 41': ('Turkey', 'General'),
    'TV 42': ('Turkey', 'General'),
    'TV 52': ('Turkey', 'General'),
    'TV Den': ('Turkey', 'General'),
    'TV100': ('Turkey', 'News'),
    'TV8': ('Turkey', 'Entertainment'),
    'TV8.5': ('Turkey', 'Entertainment'),
    'TV 8': ('Turkey', 'Entertainment'),
    'TV 8.5': ('Turkey', 'Entertainment'),
    'TV 8bucuk': ('Turkey', 'Entertainment'),
    'TVNET': ('Turkey', 'News'),
    'TVP Sport': ('Other', 'Sports'),
    'TVP Sport (1080p)': ('Other', 'Sports'),
    'Ulke TV': ('Turkey', 'News'),
    'Urfa Natik TV': ('Turkey', 'General'),
    'Van 65 TV': ('Turkey', 'General'),
    'Varzesh': ('Iran', 'Sports'),
    'Varzesh TV': ('Iran', 'Sports'),
    'Varzesh TV (1080p)': ('Iran', 'Sports'),
    'Varzesh TV (1082p)': ('Iran', 'Sports'),
    'Vav TV': ('Turkey', 'Religious'),
    'Velayat': ('Iran', 'Religious'),
    'Velayat TV': ('Iran', 'Religious'),
    'Velayat TV (720p)': ('Iran', 'Religious'),
    'VOA Persian': ('Persian', 'News'),
    'VoA TV Persian': ('Persian', 'News'),
    'VoA TV Persian (1080p)': ('Persian', 'News'),
    'West Azerbaijan TV': ('Iran', 'General'),
    'West Azerbaijan TV (576p)': ('Iran', 'General'),
    'Willow Sports': ('Other', 'Sports'),
    'Willow Sports (1080p)': ('Other', 'Sports'),
    'Xezer TV': ('Azerbaijan', 'General'),
    'Xezer TV (1080p)': ('Azerbaijan', 'General'),
    'Yazd': ('Iran', 'General'),
    'Yazd TV': ('Iran', 'General'),
    'Yazd TV (576p)': ('Iran', 'General'),
    'YourTime TV': ('Iran', 'Entertainment'),
    'Zagros': ('Iran', 'General'),
    'Zagros TV': ('Iran', 'General'),
    'Zagros TV (576p)': ('Iran', 'General'),
    'Zagros TV (Iran) (576p)': ('Iran', 'General'),
    'Zan TV': ('Persian', 'General'),
    'Zarok TV': ('Turkey', 'Kids'),
    'Zed TV': ('Persian', 'General'),
}

_CHANNEL_GROUPS_LC = {k.lower(): v for k, v in CHANNEL_GROUPS.items()}

def _group_base_key(name):
    """Strip trailing quality/flag suffixes so variants share one key:
    "TV8 (1080p)" -> "TV8", "TRT 1 FHD" -> "TRT 1", "IRIB TV4 S" -> "IRIB TV4"."""
    key = (name or "").strip()
    while True:
        m = re.search(r"\s*\([^)]*\)\s*$", key)  # trailing " (...)"
        if m:
            key = key[:m.start()].strip()
            continue
        m = re.search(r"\s+(HD|FHD|UHD|4K|S|\u24c8)$", key, re.IGNORECASE)
        if m:
            key = key[:m.start()].strip()
            continue
        m = re.search(r"\s+\[[^\]]*\]$", key)  # trailing " [flag]"
        if m:
            key = key[:m.start()].strip()
            continue
        m = re.search(r"\s+-\s+(Server|Backup)\s*\d*$", key, re.IGNORECASE)
        if m:  # "IRIB 3 - Server 2" -> "IRIB 3" (distinct name, same group)
            key = key[:m.start()].strip()
            continue
        break
    return key

def verified_group(finglish_name):
    """(country, topic) from the official-site table, or None if the
    channel is not listed (then inference applies)."""
    if not finglish_name:
        return None
    hit = _CHANNEL_GROUPS_LC.get(finglish_name.strip().lower())
    if hit:
        return hit
    base = _group_base_key(finglish_name)
    if base != finglish_name.strip():
        return _CHANNEL_GROUPS_LC.get(base.lower())
    return None
GROUP_TITLE_RE = re.compile(r'group-title="([^"]*)"')

# topic keyword -> topic, checked in this order (first match wins).
_TOPIC_KEYWORDS = [
    ("News", ["news", "haber", "khabar", "ajans", "press", "khabarbin"]),
    ("Sports", ["sport", "spor", "varzesh", "futbol", "football", "basketbol"]),
    ("Movies", ["movie", "film", "sinema", "cinema", "filmler", "filim"]),
    ("Series", ["series", "dizi", "serial", "diziler"]),
    ("Kids", ["kids", "cocuk", "çocuk", "child", "cartoon", "anime"]),
    ("Music", ["music", "muzik", "müzik", "musighi", "musique", "muzik"]),
    ("Documentary", ["documentary", "belgesel", "mostanad", "belgeseller"]),
    ("Religious", ["religious", "dini", "islamic", "quran", "qoran", "ilahiler"]),
    ("Entertainment", ["entertainment", "eglence", "eğlence", "show", "magazin", "talk"]),
]

_TURKISH_NAME_WORDS = ("trt", "kanal", "tv8", "atv", "show", "star tv", "now tv",
                        "a2", "a spor", "bein", "tgrt", "kral", "dream tv",
                        # Turkish topic words in a name also signal Turkey,
                        # so country does not depend on the source alone
                        # (e.g. "A Haber" arriving via a Persian list).
                        "haber", "dizi", "belgesel", "cocuk", "çocuk",
                        "muzik", "müzik")
_PERSIAN_OUTSIDE_WORDS = ("iran international", "manoto", "bbc persian", "gem ",
                           "gem tv", "persiana", "mbc persia", "tapesh", "mihan",
                           "didgah", "avang", "navahang")

def _topic_from_text(text):
    """First topic whose keyword appears in the (lowercased) text, else None."""
    low = (text or "").lower()
    for topic, words in _TOPIC_KEYWORDS:
        for w in words:
            if w and w in low:
                return topic
    return None

def normalize_topic(raw_group, finglish_name, original_name=""):
    topic = _topic_from_text(raw_group)
    if topic:
        return topic
    topic = _topic_from_text(finglish_name)
    if topic:
        return topic
    topic = _topic_from_text(original_name)
    if topic:
        return topic
    return "General"

def _source_country_hint(source_url):
    """Clear-cut source-level hint only; mixed sources (Persiana, Free-TV)
    return None and let tvg-id / name decide per channel."""
    u = (source_url or "").lower()
    if "/countries/ir" in u or "/country/ir" in u or "irib" in u:
        return "Iran"
    if "/countries/tr" in u or "/country/tr" in u or "turkey" in u or "/tur" in u:
        return "Turkey"
    if "az-iptv" in u or "/countries/az" in u:
        return "Azerbaijan"
    if "/languages/fas" in u or "/language/fas" in u or "/languages/fa" in u or "/fa.m3u" in u:
        return "Persian"
    return None

def normalize_country(tvg_id, finglish_name, original_name="", source_url=None):
    name_low = (finglish_name or "").lower()
    orig_low = (original_name or "").lower()
    tvg_low = (tvg_id or "").lower()
    # Iran first: IRIB / .ir tvg-id, Shabake (domestic network) names.
    if "irib" in tvg_low or tvg_low.endswith(".ir") or name_low.startswith("shabake"):
        return "Iran"
    if tvg_low.endswith(".tr") or tvg_low.startswith("tr."):
        return "Turkey"
    if tvg_low.endswith(".az") or tvg_low.startswith("az."):
        return "Azerbaijan"
    if any(w in name_low for w in _PERSIAN_OUTSIDE_WORDS):
        return "Persian"
    if any(w in name_low for w in _TURKISH_NAME_WORDS):
        return "Turkey"
    hint = _source_country_hint(source_url)
    if hint:
        return hint
    # Persian script in the original name, with no Iran signal above, means
    # a Persian-language channel outside Iran (domestic ones carry IRIB/.ir).
    if original_name and FA_RE.search(original_name):
        return "Persian"
    return "Other"

def normalize_group(extinf, finglish_name, original_name="", source_url=None):
    """Return (new_extinf, country, topic) with group-title rewritten to
    "Country | Topic". Other EXTINF attributes are left untouched."""
    tvg_id = ""
    m = re.search(r'tvg-id="([^"]*)"', extinf or "")
    if m:
        tvg_id = m.group(1)
    raw_group = ""
    gm = GROUP_TITLE_RE.search(extinf or "")
    if gm:
        raw_group = gm.group(1)
    override = verified_group(finglish_name)
    if override is not None:
        # Verified from the channel's own official site — takes precedence
        # over the keyword/tvg-id inference below.
        country, topic = override
    else:
        country = normalize_country(tvg_id, finglish_name, original_name, source_url)
        topic = normalize_topic(raw_group, finglish_name, original_name)
    value = f"{country} | {topic}"
    if gm:
        new_extinf = GROUP_TITLE_RE.sub(f'group-title="{value}"', extinf, count=1)
    else:
        new_extinf = (extinf or "").replace("#EXTINF:-1", f'#EXTINF:-1 group-title="{value}"', 1)
    return new_extinf, country, topic

# ==============================
# PARSE M3U
# ==============================
# خطوط #EXTVLCOPT و #KODIPROP بین EXTINF و URL هم تحمل و هم در خروجی
# حفظ می‌شوند (نسخه قبلی این کانال‌ها را بی‌صدا حذف می‌کرد).
# لینک‌های جایگزین (Yedek, Yedek2, ...) داخل خط EXTINF هم خوانده می‌شوند:
# آن‌ها هم کاندید همان کانال‌اند و در انتخاب بهترین کیفیت شرکت می‌کنند.

YEDEK_RE = re.compile(r'Yedek\d*="([^"]+)"')
TVG_ID_RE = re.compile(r'tvg-id="([^"@]+)(?:@[^"]*)?"')

_LEAKED_ATTR_RE = re.compile(r'[A-Za-z][\w-]*="[^"]*"')

def _repair_leaked_attrs(head, disp):
    """A malformed source line can leak attributes past the display-name
    comma into the name part, e.g.
      #EXTINF:-1 tvg-id="iFilm2.ir",iFilm 2 group-title="Iran | Movies"
      #EXTINF:-1 tvg-id="Ahaber.tr" ...,group-title="TURKSAT 6A", A HABER (720p)
    Move every key="value" fragment back into the EXTINF head as a real
    attribute and return the cleaned display name. Without this, the
    fragment is transliterated into the name, the group is read from the
    wrong place, and the later dedup rewrite chops the rewritten
    group-title off entirely (it sits after the first comma)."""
    frags = _LEAKED_ATTR_RE.findall(disp or "")
    if not frags:
        return head, disp
    name = disp
    for frag in frags:
        name = name.replace(frag, "", 1)
    # stray commas/spaces left behind by the removed fragments
    name = re.sub(r"\s*,\s*", " ", name)
    name = re.sub(r"\s+", " ", name).strip(" ,")
    head = (head or "").rstrip() + " " + " ".join(frags)
    return head, name

def parse_m3u(text, source_url=None):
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
                _head, _disp = _extinf_split(line)
                # A malformed source line may have leaked attributes into
                # the display name — move them back to the head first.
                _rhead, _rdisp = _repair_leaked_attrs(_head, _disp)
                if (_rhead, _rdisp) != (_head, _disp):
                    _head, _disp = _rhead, _rdisp
                    line = _head + "," + _disp
                orig_name = _disp.strip() or "Unknown"
                name = to_finglish(orig_name)
                if name != orig_name:
                    # اسم فینگلیش را داخل همان خط EXTINF هم بنویس
                    line = _extinf_split(line)[0] + "," + name
                entry = {
                    "name":   name,
                    "extinf": line,
                    "opts":   opts,
                    "url":    url,
                    "backups": backups,
                    "source": source_url,
                }
                if name != orig_name:
                    entry["original_name"] = orig_name
                channels.append(entry)
                i = j
        i += 1
    return channels

# ==============================
# BEST-QUALITY SELECTION
# ==============================

_COUNTRY_TAG_RE = re.compile(
    r"\s*\((turkiye|turkey|iran|persian|azerbaijan|azerbaycan)\)\s*$",
    re.IGNORECASE)

# اسم‌هایی که پرانتز کیفیتشان تنها تفاوت دو کانال متفاوت است؛ این‌ها
# جدا می‌مانند (Channel One آمریکایی در برابر روسی، NTV ترکیه در برابر روسی).
_PROTECTED_KEYS = {"channel one (576p)", "ntv (1080p)"}

def group_key(name):
    """کلید گروه: اسم بدون فاصله/نقطه/خط‌تیره — «TV 8» و «TV8» یک کانال‌اند.
    پسوند کیفیت («HD»، «(1080p)») و برچسب کشور («(Turkiye)») جزو هویت
    کانال نیستند: «TV8 (1080p)» = «TV8 (Turkiye) (1080p)» = «TV8».
    پرانتزهای دیگر دست نمی‌خورند."""
    base = (name or "").strip()
    if base.lower() in _PROTECTED_KEYS:
        return re.sub(r"[\s.\-_]+", "", base.lower())
    while True:
        new = _QUALITY_WORD_RE.sub("", base).strip()
        new = _COUNTRY_TAG_RE.sub("", new).strip()
        new = _QUALITY_PAREN_RE.sub("", new).strip()
        new = _BARE_QUALITY_RE.sub("", new).strip()
        if new == base:
            break
        base = new
    key = re.sub(r"[\s.\-_]+", "", base.lower())
    return key.replace("bucuk", "5")  # TV8bucuk = TV8.5

def candidate_quality(cand, verdicts):
    """(ارتفاع، bitrate) واقعی یک کاندید: اول master، بعد اسم/آدرس."""
    _status, _reason, mh, bw, _hevc = verdicts.get(cand["url"], ("unknown", "", 0, 0, False))
    height = mh or quality_from_token(cand["url"]) or quality_from_token(cand["entry"]["name"])
    return height, bw

def _rank_key(cand, verdicts):
    """رتبه‌ی کیفیتِ قابل‌پخش: بالای 1080 روی تلویزیون 1080p فرقی ندارد
    و HEVC را بعضی پلیرها باز نمی‌کنند (فقط صدا می‌آید، مثل TV8 روی
    2160p)، پس کیفیت مؤثر سقف 1080 دارد و HEVC نصف حساب می‌شود."""
    h, bw = candidate_quality(cand, verdicts)
    verdict = verdicts.get(cand["url"], ("unknown", "", 0, 0, False))
    eff = min(h, 1080)
    if len(verdict) > 4 and verdict[4]:
        eff //= 2
    return (eff, bw, -cand["order"])

def _finalist_pool(cands, verdicts):
    """کاندیدهایی که برای برنده‌شدن رقابت می‌کنند: اول liveها، وگرنه unknownها."""
    live = [c for c in cands if verdicts.get(c["url"], ("unknown", "", 0, 0, False))[0] == "live"]
    return live or [c for c in cands
                    if verdicts.get(c["url"], ("unknown", "", 0, 0, False))[0] == "unknown"]

def _finalists(pool, verdicts):
    """تا ۵ فینالیست برای تست سگمنت، از بین ۱۲ کاندید اولِ رتبه‌بندی،
    با حداکثر ۲ تا از هر هاست — تا لینک‌های یک هاستِ قفل‌شده (مثل
    daioncdn) جای لینک سالمِ هاست دیگر را نگیرند."""
    ranked = sorted(pool, key=lambda c: _rank_key(c, verdicts), reverse=True)
    picked, per_host = [], {}
    for cand in ranked[:12]:
        host = re.sub(r"https?://([^/]+)/.*", r"\1", cand["url"])
        if per_host.get(host, 0) >= 2:
            continue
        per_host[host] = per_host.get(host, 0) + 1
        picked.append(cand)
        if len(picked) >= 5:
            break
    return picked

def probe_segment(url, _depth=0):
    """آیا این لینک سگمنت واقعی تحویل می‌دهد؟ فقط سیگنال مثبت است:
    True یعنی حتماً پخش می‌شود؛ False یعنی «ثابت نشد» (ممکن است geo-block
    باشد، مثل Telewebion از دیتاسنتر) و هرگز باعث حذف یا تنزل نمی‌شود.
    نمونه: TV8 روی daioncdn پلی‌لیستش 200 است ولی سگمنتش 401 (قفل توکن)."""
    if _depth > 2:
        return False
    url_lower = url.lower()
    if not (".m3u8" in url_lower or "/stream?" in url_lower
            or "playlist.m3u" in url_lower or "/segment?" in url_lower):
        return False
    try:
        from urllib.parse import urljoin
        r = SESSION.get(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                        stream=True, allow_redirects=True)
        try:
            if r.status_code not in (200, 206):
                return False
            body = b""
            for chunk in r.iter_content(65536):
                if chunk:
                    body += chunk
                if len(body) > 512_000:
                    break
            final_url = r.url
        finally:
            r.close()
        text = body.decode("utf-8", "ignore")
        if "#EXTM3U" not in text and "#EXT-X-" not in text:
            return False
        variants = re.findall(r"#EXT-X-STREAM-INF:([^\n]*)\n([^\n]+)", text)
        if variants:
            def _bw(v):
                m = re.search(r"BANDWIDTH=(\d+)", v[0])
                return int(m.group(1)) if m else 0
            vurl = urljoin(final_url, max(variants, key=_bw)[1].strip())
            return probe_segment(vurl, _depth + 1)
        segs = [s.strip() for s in text.splitlines()
                if s.strip() and not s.startswith("#")]
        if not segs:
            return False
        surl = urljoin(final_url, segs[-1])
        r = SESSION.get(surl, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                        stream=True, allow_redirects=True,
                        headers={"Range": "bytes=0-1023"})
        try:
            if r.status_code not in (200, 206):
                return False
            head = next(r.iter_content(1024), b"")
        finally:
            r.close()
        # TS sync byte, fMP4 box, or MP3 tag = real media, not an error page
        return head[:1] == b"\x47" or b"ftyp" in head[:12] or head[:3] == b"ID3"
    except Exception:
        return False

def select_winner(cands, verdicts, verified=None):
    """بهترین کاندید یک اسم: اول liveها، بعد unknownها؛ در هر دسته
    بیشترین کیفیت، بعد بیشترین bitrate، بعد اولین در ترتیب منابع.
    اگر بین فینالیست‌ها یکی سگمنتِ تأییدشده داشته باشد (verified)،
    همان برنده است — حتی اگر کیفیتش کمتر باشد؛ لینکی که واقعاً پخش
    می‌شود از لینک باکیفیتِ قفل‌شده بهتر است. برمی‌گرداند
    (winner, status) یا (None, "dead")."""
    pool = _finalist_pool(cands, verdicts)
    if not pool:
        return None, "dead"
    ranked = sorted(pool, key=lambda c: _rank_key(c, verdicts), reverse=True)
    winner = ranked[0]
    if verified:
        for cand in ranked[:12]:
            if cand["url"] in verified:
                winner = cand
                break
        if winner["url"] in verified:
            return winner, "live"
    status = verdicts.get(winner["url"], ("unknown", "", 0, 0, False))[0]
    return winner, ("live" if status == "live" else "kept-unknown")

# ==============================
# URL-BASED DEDUP + DISPLAY NAMES
# ==============================
# یک استریم گاهی با چند اسم در منابع آمده (مثلاً «A2 HD» / «A2TV» /
# «A2TV (1080p)» هر سه یک لینک‌اند). خروجی فقط یک ردیف برای هر URL دارد،
# و اسم نمایشی آن از نو ساخته می‌شود: کوتاه‌ترین اسم پایه + کیفیتِ
# تأییدشده + « [?]» اگر کانال نامشخص است.

STANDARD_HEIGHTS = (2160, 1440, 1080, 720, 576, 480, 360, 240)

_QUALITY_PAREN_RE = re.compile(r"\s*\(\s*\d{3,4}\s*p\d*\s*\)\s*$", re.IGNORECASE)
_BARE_QUALITY_RE = re.compile(r"\s*\d{3,4}\s*p\s*$", re.IGNORECASE)
_QUALITY_WORD_RE = re.compile(r"\s+(HD|FHD|UHD|4K|SD)\s*$", re.IGNORECASE)
_FLAG_BRACKET_RE = re.compile(r"\s*\[[^\]]*\]\s*$")

# اسم‌های درست برای ردیف‌هایی که قانون کوتاه‌ترین اسم، اسم اشتباهی می‌دهد.
# کلید: tvg-id (بدون پسوند @...)؛ مقدار: اسم نمایشیِ درست.
# نمونه: لینک GEM Entertainment تو یک سورس با اسم «TV 5» هم آمده، پس
# قانون کوتاه‌ترین اسم «TV 5» را برمی‌گزید؛ این جدول اسم درست را برمی‌گرداند.
CHANNEL_NAMES = {
    "GEMEntertainment.tr": "GEM Entertainment",
}

def verified_name(extinf):
    """tvg-id ردیف را در جدول اسم‌های تأییدشده بگرد؛ اگر بود اسم درست را برگردان."""
    m = TVG_ID_RE.search(extinf or "")
    if not m:
        return None
    return CHANNEL_NAMES.get(m.group(1))

def strip_quality_tokens(name):
    """اسم پایه: پسوندهای کیفیت («(1080p)»، «(1080p50)»، « HD»، « FHD»...)
    و برچسب‌های [...] از انتهای اسم حذف می‌شوند. پرانتزهای غیرکیفیتی
    (مثل «(Azarbayjan Sharghi)») دست نمی‌خورند."""
    key = (name or "").strip()
    while True:
        for rx in (_QUALITY_PAREN_RE, _BARE_QUALITY_RE,
                   _QUALITY_WORD_RE, _FLAG_BRACKET_RE):
            m = rx.search(key)
            if m:
                key = key[:m.start()].strip()
                break
        else:
            break
    if not key:
        return (name or "").strip()
    return key

def snap_height(height):
    """ارتفاع را به نزدیک‌ترین پله‌ی استاندارد به سمت پایین ببر
    (1082 ← 1080، 900 ← 720). زیر 240 پله‌ای نیست ← 0 (بدون پسوند)."""
    if not height:
        return 0
    for rung in STANDARD_HEIGHTS:
        if height >= rung:
            return rung
    return 0

def _pick_canonical(bases):
    """bases: لیست (اسم پایه، ترتیب در منابع، اسم اصلی). کوتاه‌ترین اسم پایه
    برنده است؛ مساوی ← اولین در ترتیب منابع. اگر کوتاه‌ترین اسم، پیشوندِ
    کاملِ اسم بلندتر دیگری باشد و خودش به‌تنهایی اسم هیچ ردیفی نباشد
    (مثل «A2» از «A2 HD» در برابر «A2TV»)، اثر جانبیِ حذف پسوند است و
    کنار گذاشته می‌شود — وگرنه مثال A2 به‌جای «A2TV» به «A2» ختم می‌شد.
    اما اگر اسم کوتاه به‌تنهایی هم آمده باشد (مثل «AS TV» در برابر
    «AS TV (Turkiye)»)، اسم واقعی است و می‌ماند."""
    uniq = {}
    for base, order, _orig in bases:
        key = base.lower()
        if key not in uniq or order < uniq[key][1]:
            uniq[key] = (base, order)
    cands = list(uniq.values())
    originals = {o.lower() for _b, _o, o in bases}
    def _is_prefix(a, b):
        return len(a) < len(b) and b.lower().startswith(a.lower())
    kept = [c for c in cands
            if c[0].lower() in originals
            or not any(_is_prefix(c[0], o[0]) for o in cands if o is not c)]
    pool = kept if kept else cands
    return min(pool, key=lambda c: (len(c[0]), c[1]))[0]

def build_display_name(base, row, verdicts):
    """اسم نمایشی خروجی: اسم پایه + کیفیتِ تأییدشده + علامت نامشخص.
    ارتفاع: اول master (تأییدشده)، اگر نبود عددِ پسوندِ اسمِ برنده؛ بعد
    به پله‌ی استاندارد گرد می‌شود. کانال نامشخص « [?]» می‌گیرد."""
    master_h = verdicts.get(row["url"], ("unknown", "", 0, 0, False))[2]
    height = master_h or quality_from_token(row.get("name", ""))
    height = snap_height(height)
    name = base
    if height:
        name += f" ({height}p)"
    if row.get("status") == "kept-unknown":
        name += " [?]"
    return name

def dedupe_by_url(rows, verdicts):
    """یک ردیف برای هر URL. رتبه‌بندی مثل select_winner است: اول liveها،
    بعد بیشترین کیفیت، بعد بیشترین bitrate، بعد اولین در ترتیب منابع.
    گروه (Country | Topic) از بهترینِ گروه‌بندی‌شده‌ی هم‌نام‌ها می‌آید:
    ردیفی که اسمش جدول تأییدشده (CHANNEL_GROUPS) را می‌زند؛ اگر هیچ‌کدام
    نزنند، گروهِ ردیفِ برنده می‌ماند. اسم نمایشی (JSON و EXTINF) از نو
    ساخته می‌شود. کلید dedup آدرس بدون fragment است: بعضی منابع همان
    استریم را با برچسب fragment تکرار می‌کنند («...a2tv.m3u8#all») و
    fragment به سرور نمی‌رسد، پس یک استریم‌اند؛ آدرس ردیف برنده همان‌طور
    که هست می‌ماند."""
    by_url = {}
    for ch in rows:
        by_url.setdefault(ch["url"].split("#")[0], []).append(ch)
    out_rows = []
    for url, group in by_url.items():
        def rank(ch):
            live_rank = 1 if ch.get("status") in ("live", "backup") else 0
            return (live_rank, ch.get("quality", 0),
                    ch.get("bandwidth", 0), -ch.get("_order", 0))
        kept = max(group, key=rank) if len(group) > 1 else group[0]
        # Group from the best-grouped sibling: the winner's name often
        # misses the official-site override while a sibling's name hits
        # it (e.g. "A2TV (1080p)" -> None, "A2 HD" -> Turkey | Series).
        # Among override-hitting entries, the winner-rank order decides;
        # if none hits, the winner's group stays.
        best_grouped = None
        for ch in sorted(group, key=rank, reverse=True):
            if verified_group(ch.get("name", "")) is not None:
                best_grouped = ch
                break
        if best_grouped is not None:
            # The override itself is the truth, not the sibling's stored
            # group (which inference may have set before the override hit).
            country, topic = verified_group(best_grouped.get("name", ""))
            if (kept.get("country"), kept.get("topic")) != (country, topic):
                kept["country"], kept["topic"] = country, topic
                value = f"{country} | {topic}"
                if GROUP_TITLE_RE.search(kept["extinf"] or ""):
                    kept["extinf"] = GROUP_TITLE_RE.sub(
                        f'group-title="{value}"', kept["extinf"], count=1)
                else:
                    kept["extinf"] = (kept["extinf"] or "").replace(
                        "#EXTINF:-1", f'#EXTINF:-1 group-title="{value}"', 1)
        bases = [(strip_quality_tokens(ch.get("name", "")), ch.get("_order", 0),
                  ch.get("name", "")) for ch in group]
        canonical = _pick_canonical(bases)
        # Name override: when the shortest-name rule picks a wrong label
        # (e.g. the GEM Entertainment stream is also listed as "TV 5",
        # so "TV 5" wins as shortest), a tvg-id-keyed override restores
        # the right name. First hit in winner-rank order, like best_grouped.
        override = None
        for ch in sorted(group, key=rank, reverse=True):
            override = verified_name(ch.get("extinf", ""))
            if override:
                break
        if override:
            canonical = override
        display = build_display_name(canonical, kept, verdicts)
        kept["name"] = display
        kept["extinf"] = _extinf_split(kept["extinf"])[0] + "," + display
        out_rows.append(kept)
    for ch in out_rows:
        ch.pop("_order", None)
    return out_rows


def place_server_variants(rows):
    """Move '- Server N' / '- Backup N' rows directly after their base
    channel, preserving every other row's order and the total count.
    Same group-title alone is not 'together': sources are appended in
    source order, so OneElevate servers landed near the end of the file,
    far from the main channel inside the same category. Variants whose
    base channel is absent stay where they are."""
    variant_re = re.compile(r"\s+-\s+(Server|Backup)\s*\d*\s*(\[\?\])?\s*$", re.IGNORECASE)
    variants = {}   # base key -> [rows in original order]
    rest = []
    for ch in rows:
        name = ch.get("name", "")
        if variant_re.search(name):
            variants.setdefault(_group_base_key(name).lower(), []).append(ch)
        else:
            rest.append(ch)
    if not variants:
        return rows
    out = []
    placed = set()
    for ch in rest:
        out.append(ch)
        key = _group_base_key(ch.get("name", "")).lower()
        if key in variants and key not in placed:
            out.extend(variants[key])
            placed.add(key)
    # Variants with no base channel: keep them, at their relative end.
    for key, group in variants.items():
        if key not in placed:
            out.extend(group)
    assert len(out) == len(rows)
    return out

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
# PUBLISH GUARD + SOURCE HEALTH
# ==============================

def _previous_channel_count(path=OUTPUT_FILE):
    """Distinct stream URLs in the previous live_list.m3u, or None if no
    previous file exists (then no guard applies). Row counts would lie:
    the same stream can appear under several names, and after URL dedup
    the new list has ~2/3 the rows of a pre-dedup list for the same
    streams."""
    try:
        with open(path, encoding="utf-8") as f:
            urls = set()
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    urls.add(line)
            return len(urls)
    except (FileNotFoundError, OSError):
        return None

def source_health(all_channels, verdicts):
    """Per-source fetched/live/unknown/dead counts, keyed by source URL.
    Each fetched entry is classified by the verdict of its main URL
    (the verdicts the checker already computed)."""
    stats = {url: {"fetched": 0, "live": 0, "unknown": 0, "dead": 0}
             for url in PLAYLIST_URLS}
    for ch in all_channels:
        src = ch.get("source")
        if src not in stats:
            stats[src] = {"fetched": 0, "live": 0, "unknown": 0, "dead": 0}
        stats[src]["fetched"] += 1
        status = verdicts.get(ch["url"], ("unknown", "", 0, 0, False))[0]
        if status in ("live", "unknown", "dead"):
            stats[src][status] += 1
        else:
            stats[src]["unknown"] += 1
    return stats

# ==============================
# MAIN
# ==============================

def pipe_referer_url(url, opts):
    """Append |Referer=<referer> pipe header when an EXTVLCOPT referrer
    is emitted, for players that ignore EXTVLCOPT but honour pipe
    headers (e.g. IRIB 3 Server 2/3 in third-party apps)."""
    if "|Referer=" in url or "|referer=" in url:
        return url
    for opt in opts or []:
        m = re.match(r"#EXTVLCOPT:http-referrer=(.+)$", opt.strip(), re.IGNORECASE)
        if m and m.group(1).strip():
            sep = "&" if "|" in url else "|"
            return f"{url}{sep}Referer={m.group(1).strip()}"
    return url

def main():
    all_channels = []

    for url in PLAYLIST_URLS:
        print(f"Fetching: {url}")
        text = fetch_playlist(url)
        if text:
            parsed = parse_m3u(text, url)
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

    # Segment-verify the finalists (positive-only): a candidate whose segment
    # really delivers media beats a higher-quality one that only opens its
    # playlist (e.g. TV8 on daioncdn: playlist 200, segment 401 token-lock).
    # A failed probe proves nothing (geo-block, e.g. Telewebion from a
    # datacenter) and never demotes or drops a channel.
    probe_targets = set()
    for cands in groups.values():
        pool = _finalist_pool(cands, verdicts)
        if len(pool) < 2:
            continue
        for cand in _finalists(pool, verdicts):
            probe_targets.add(cand["url"])
    verified = set()
    if probe_targets:
        with ThreadPoolExecutor(max_workers=MAX_THREADS) as executor:
            futures = {executor.submit(probe_segment, u): u for u in probe_targets}
            for future in as_completed(futures):
                if future.result():
                    verified.add(futures[future])
    print(f"Segment-verified finalists: {len(verified)}/{len(probe_targets)}")

    live_channels = []
    dropped = []
    suspect = []

    for _key, cands in groups.items():
        winner, status = select_winner(cands, verdicts, verified)
        if winner is None:
            dropped.append({
                "name": cands[0]["entry"]["name"],
                "url": cands[0]["url"],
                "reason": f"همه‌ی {len(cands)} لینک مرده‌اند",
            })
            continue
        entry = winner["entry"]
        final_url = winner["url"]
        _st, reason, _mh, _bw, _hevc = verdicts.get(final_url, ("unknown", "چک نشد", 0, 0, False))
        if winner["is_backup"]:
            reason = "Yedek: " + reason
            if status == "live":
                status = "backup"
        if status == "kept-unknown":
            suspect.append({"name": entry["name"], "url": final_url, "reason": reason})

        out = dict(entry)
        out["url"] = final_url
        # Uniform two-level grouping, applied to the winner's EXTINF line
        # (this is what the web player / IPTVnator read as group-title).
        new_extinf, country, topic = normalize_group(
            entry["extinf"], entry["name"], entry.get("original_name", ""),
            entry.get("source"))
        out["extinf"] = new_extinf
        out["country"] = country
        out["topic"] = topic
        out["status"] = status
        out["reason"] = reason
        out["quality"], out["bandwidth"] = candidate_quality(winner, verdicts)
        out["candidates"] = len(cands)
        out["_order"] = winner["order"]  # برای رتبه‌بندیِ dedup؛ قبل از نوشتن JSON حذف می‌شود
        if final_url != entry["url"]:
            out["original_url"] = entry["url"]
        live_channels.append(out)

    # URL-based dedup: the same stream under several names -> one row.
    # (The group comes from the best-grouped sibling entry, not
    # necessarily from the winner entry's name — see dedupe_by_url.)
    live_channels = dedupe_by_url(live_channels, verdicts)
    live_channels = place_server_variants(live_channels)

    # Publish guard: never replace a good list with a shrunken one
    # (e.g. a mass source outage). Refuse and exit 2, writing nothing.
    # Counts DISTINCT stream URLs, not rows: after URL dedup one row is
    # one URL, and a previous list built before dedup has many rows per URL.
    new_count = len({ch["url"] for ch in live_channels})
    prev_count = _previous_channel_count()
    if prev_count is not None and new_count < PUBLISH_GUARD_MIN_RATIO * prev_count:
        pct = 100.0 * new_count / prev_count if prev_count else 0.0
        print(f"REFUSING TO PUBLISH: new list {new_count} channels is {pct:.1f}% "
              f"of previous {prev_count} — keeping old list")
        return 2

    health = source_health(all_channels, verdicts)

    print("\nChecking EPG sources...")
    epg_urls = verify_epg_sources()

    build_stamp = datetime.now(timezone.utc).isoformat()
    n_sources = len(PLAYLIST_URLS)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        if epg_urls:
            f.write(f'#EXTM3U x-tvg-url="{",".join(epg_urls)}"\n')
        else:
            f.write("#EXTM3U\n")
        # "#" comment line: safe for M3U players, shows when this list was built.
        f.write(f"# Built: {build_stamp} | {len(live_channels)} channels | {n_sources} sources\n")
        for ch in live_channels:
            f.write(f"{ch['extinf']}\n")
            for opt in ch.get("opts", []):
                f.write(f"{opt}\n")
            f.write(f"{pipe_referer_url(ch['url'], ch.get('opts', []))}\n")

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(live_channels, f, indent=2, ensure_ascii=False)

    with open(SOURCES_HEALTH_FILE, "w", encoding="utf-8") as f:
        for url in PLAYLIST_URLS:
            s = health[url]
            f.write(f"{url} | fetched: {s['fetched']} | live: {s['live']} | "
                    f"unknown: {s['unknown']} | dead: {s['dead']}\n")

    with open(DROPPED_FILE, "w", encoding="utf-8") as f:
        for ch in dropped:
            f.write(f"{ch['name']} | {ch['url']} | {ch['reason']}\n")

    with open(SUSPECT_FILE, "w", encoding="utf-8") as f:
        for ch in suspect:
            f.write(f"{ch['name']} | {ch['url']} | {ch['reason']}\n")

    # Always written (even empty) so the workflow can safely git-add it.
    with open(UNTRANSLITERATED_FILE, "w", encoding="utf-8") as f:
        if _UNMAPPED:
            for w in sorted(_UNMAPPED):
                f.write(w + "\n")
        else:
            f.write("# no unmapped words\n")

    n_live = sum(1 for ch in live_channels if ch["status"] == "live")
    n_backup = sum(1 for ch in live_channels if ch["status"] == "backup")
    n_unknown = sum(1 for ch in live_channels if ch["status"] == "kept-unknown")
    print(f"\nUnique channels: {len(live_channels)} (live: {n_live}, backup Yedek: {n_backup}, kept-unknown: {n_unknown})")
    print(f"EPG sources live: {len(epg_urls)}")
    if _UNMAPPED:
        print(f"Untransliterated words (need dictionary entries): {len(_UNMAPPED)} (see {UNTRANSLITERATED_FILE})")
    print(f"Dropped names (all links dead): {len(dropped)} (see {DROPPED_FILE})")
    print(f"Kept but inconclusive: {len(suspect)} (see {SUSPECT_FILE})")
    print(f"Per-source health: see {SOURCES_HEALTH_FILE}")
    print("Script completed successfully.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
