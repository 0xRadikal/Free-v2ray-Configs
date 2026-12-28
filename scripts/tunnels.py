#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
تونل‌ها — سرورهایی که ورودی‌شان داخلِ یک کشورِ فیلترشده است و خروجی‌شان بیرون از آن.

کاربر به نشانی‌ای در کشورِ خودش وصل می‌شود و سرور ترافیک را از راهِ خودش بیرون می‌برد، پس
از دروازهٔ بین‌المللیِ فیلترشده با VPN رد نمی‌شود. چنین سروری دو بار بد دیده می‌شد
(گزارشِ مالک، ۲۰۲۶-۱۲-۲۴): نامش کشورِ ورودی بود، پس کسی که «Iran» برمی‌داشت در آلمان
بیرون می‌آمد؛ و آزمونِ ما که از آمریکا می‌آید آن را ناعادلانه می‌سنجید.

سنجش‌های همان روز
─────────────────
  • ۴۷۵ سرورِ `all/` نشانیِ ایران داشتند. از داخلِ ایران ۲۵۶ تا باز بودند، ۲۴۶ تای آن‌ها از
    بیرون هم؛ ۱۰ تا فقط برای ایران بازند و از این‌جا آزمودنی نیستند.
  • باز بودن یعنی کارکردن نیست: ۲۶ از ۲۷ سرورِ WebSocketِ زنده کاربرِ همین لینک را در حدودِ
    یک ثانیه رد کردند (حسابِ تمام‌شده). در ۳٫۶ میلیون خط از ۱٬۶۷۴ فهرستِ عمومی ۳٬۱۰۷ اتصالِ
    ایرانی با درگاهِ باز بود و فقط ۲ تونلِ واقعی کار می‌کرد؛ برای روسیه ۴۱.
  • مهلتِ ۵ ثانیه‌ایِ L3 یکی از آن دو را حذف می‌کرد (۲٫۵ تا ۶٫۴ ثانیه). آن دیرکرد مالِ راهِ
    ماست: آمریکا ← ایران ← ترکیه. کاربرِ داخلِ ایران آن را ندارد.
  • ثبتِ نشانی گواه نیست: از سه سرورِ کارکنی که پایگاهِ داده «IR» می‌دانست، یکی در آلمان
    ایستاده بود (۱ میلی‌ثانیه از آن‌جا) و یکی نشانیِ مشترکِ جهانی بود.

قاعده‌ها
────────
۱) تونل یعنی دو سنجش: سرور **در آن کشور ایستاده است** (`stands_in`) و ترافیکش **جای دیگری
   بیرون می‌آید** (`exits.country`). بی هر کدام منتشر نمی‌شود.
۲) جای سرور از زمانِ اتصال معلوم می‌شود: دو نقطه در همان کشور در برابرِ یکی در آلمان. تونلی که
   بسته را دست‌نخورده رد می‌کند از ایران ۸۰ و از آلمان ۱۶۰ میلی‌ثانیه است، پس ملاک
   **اختلاف** است نه خودِ عدد.
۳) آزمون: دست‌کم دو درخواستِ موفق در همین به‌روزرسانی، هر کدام در `PATIENCE_MS`. آنچه در
   `verified/` است سه بار در ۵ ثانیه گذشته و دوباره آزموده نمی‌شود.
۴) از منابعِ `TUNNEL_SOURCES` فقط خط‌هایی خوانده می‌شود که نشانی‌شان در این کشورهاست، و به
   هیچ فهرستِ دیگری نمی‌رسند. آن فایل‌ها پر از خطِ مرده‌اند ولی ۱۶ تونل داشتند که ۱۳ منبعِ
   اصلی نداشتند.
۵) نوبت: هر دور آن‌ها که در ۲۴ ساعتِ گذشته کار کرده‌اند، و بعد ندیده‌ها و کهنه‌ها تا سقف.

`test` در پس‌زمینه و کنارِ گامِ گوگل می‌رود و فقط در `.cache/tunnels` می‌نویسد؛ `finish`
پوشهٔ `Tunnels/` و index.json و health.json را می‌سازد. شکستِ هر کدام یعنی نسخهٔ قبلی می‌ماند.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import sys
import time
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, NamedTuple, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core  # noqa: E402
import countries  # noqa: E402
import exits  # noqa: E402
import geo  # noqa: E402
import identity  # noqa: E402
import iranready  # noqa: E402
import lkg  # noqa: E402
import reachability  # noqa: E402
import realtest  # noqa: E402
import sources  # noqa: E402

TUNNELS_DIR = "Tunnels"
CACHE_DIR = os.path.join(".cache", "tunnels")
BOOK_NAME = "book.json"
RESULT_NAME = "result.json"
SCHEMA = 1
HOUR = 3600

#: کشورهایی که کاربرشان از پشتِ فیلترِ سراسری وصل می‌شود، پس ورودیِ داخلی به کارش می‌آید.
ENTRY: FrozenSet[str] = frozenset(
    "IR RU CN BY TM KZ UZ TR AE PK VN MM AZ EG OM SA IQ VE".split())

PATIENCE_MS = int(os.environ.get("TUNNEL_PATIENCE_MS", "15000"))
NEED = 2                       #: از سه درخواستِ پشتِ‌سرِ‌هم این تعداد باید جواب بگیرد
THREADS = 150
EXTRA_LINES = 20_000           #: از هر منبعِ ویژه؛ بزرگ‌ترینشان ۲٬۶۰۰ خط داشت
DIALS = int(os.environ.get("TUNNEL_DIALS", "1500"))      #: سقفِ خط‌هایی که درگاهشان امتحان می‌شود
TESTS = int(os.environ.get("TUNNEL_TESTS", "220"))       #: سقفِ خط‌هایی که واقعاً آزموده می‌شوند
TEST_SECONDS = 210.0           #: یک دور؛ گامِ گوگل که کنارش می‌رود ۲۰۰ تا ۳۷۰ ثانیه است
KNOWN_SECONDS = 24 * HOUR      #: آنچه در این مدت کار کرده هر دور آزموده می‌شود
FORGET_SECONDS = 7 * 24 * HOUR #: عمرِ یک سطرِ دفتر
MEMORY = 0.9                   #: مثلِ `iranready.MEMORY`

STANDS_SECONDS = 7 * 24 * HOUR #: سرور جابه‌جا نمی‌شود؛ هفته‌ای یک بار پرسیدن بس است
NOT_HERE_SECONDS = 24 * HOUR   #: عمرِ «آن‌جا نیست»؛ کوتاه‌تر، چون اشتباهش یک تونلِ واقعی را پنهان می‌کند
ASK_AGAIN_SECONDS = 2 * HOUR   #: وقتی پاسخ روشن نبود
MARGIN_MS = 15                 #: کمترین اختلافِ سنجیده برای یک تونلِ واقعی ۳۵ بود، برای بقیه ۱۰
NEAR_MS = 40                   #: از آلمان نزدیک‌تر از این ⇒ سرور در اروپاست (یا نشانیِ مشترکِ جهانی)
#: سهمِ این ماژول از ۲۵۰ آزمونِ ساعتیِ Globalping؛ بقیه مالِ `iranready.GP_PER_HOUR` است.
GP_PER_RUN = int(os.environ.get("TUNNEL_GP_PER_RUN", "30"))
GP_PER_HOUR = int(os.environ.get("TUNNEL_GP_PER_HOUR", "120"))
GP_TESTS = 3                   #: دو نقطه در کشورِ سرور و یکی در آلمان

Book = Dict[str, Any]
Clock = Callable[[], float]
#: `probe(lines)` ⇒ نتیجهٔ `realtest.test_on_pages`
Probe = Callable[[Sequence[str]], Dict[str, Any]]


class Tunnel(NamedTuple):
    line: str
    entry: str                 #: کشورِ ورودی، سنجیده
    exit: str                  #: کشورِ خروجی، سنجیده
    ms: int                    #: میانهٔ تأخیر؛ برای `verified` رتبه‌اش در همان فهرست
    steady: float              #: سهمِ آزمون‌های اخیر که کار کرد
    verified: bool             #: در `verified/`ِ همین دور هم هست


# ──────────────────────────────────────────────────────────────────────────────
# دفتر: چه چیزی کِی آزموده شد، و هر سرور کجا ایستاده است
# ──────────────────────────────────────────────────────────────────────────────

def _empty() -> Book:
    return {"schema": SCHEMA, "lines": {}, "stands": {}, "spent": []}


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def load(path: str) -> Book:
    """دفتر، یا دفترِ تهی اگر نبود یا بدشکل بود."""
    doc = lkg._load(path) or {}
    book = _empty()
    if doc.get("schema") != SCHEMA:
        return book
    for key, row in (doc["lines"].items() if isinstance(doc.get("lines"), dict) else ()):
        if isinstance(row, list) and len(row) == 4 and all(map(_number, row)):
            book["lines"][str(key)] = [float(x) for x in row]
    for ip, row in (doc["stands"].items() if isinstance(doc.get("stands"), dict) else ()):
        if (isinstance(row, list) and len(row) == 3 and _number(row[0])
                and isinstance(row[1], str) and row[2] in (0, 1, None)):
            book["stands"][str(ip)] = row
    if isinstance(doc.get("spent"), list):
        book["spent"] = [[float(s[0]), int(s[1])] for s in doc["spent"]
                         if isinstance(s, list) and len(s) == 2 and all(map(_number, s))]
    return book


def save(path: str, book: Book, now: float) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    lkg._dump(path, {
        "schema": SCHEMA,
        "lines": {k: [int(r[0]), int(r[1]), round(r[2], 3), round(r[3], 3)]
                  for k, r in book["lines"].items() if now - r[0] <= FORGET_SECONDS},
        "stands": {ip: r for ip, r in book["stands"].items() if now - r[0] <= STANDS_SECONDS},
        "spent": [s for s in book["spent"] if now - s[0] <= HOUR]})


def line_key(line: str) -> Optional[str]:
    """همان اتصال، با هر نامی (`identity.connection_key`)."""
    key = identity.connection_key(line)
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:20] if key else None


def remember(book: Book, key: str, worked: bool, now: float) -> None:
    _, ok_at, good, total = book["lines"].get(key, [0.0, 0.0, 0.0, 0.0])
    book["lines"][key] = [now, now if worked else ok_at,
                          good * MEMORY + worked, total * MEMORY + 1]


def steadiness(book: Book, key: str) -> float:
    _, _, good, total = book["lines"].get(key, [0.0, 0.0, 0.0, 0.0])
    return (good + 1) / (total + 2)


def proven(out: str, now: Optional[float] = None) -> Dict[str, str]:
    """نشانی ⇒ کشوری که ثابت شده در آن ایستاده است؛ برای نامِ `verified/` و بقیه."""
    now = time.time() if now is None else now
    book = load(os.path.join(out, CACHE_DIR, BOOK_NAME))
    return {ip: cc for ip, (at, cc, yes) in book["stands"].items()
            if yes == 1 and now - at <= STANDS_SECONDS}


# ──────────────────────────────────────────────────────────────────────────────
# سرور واقعاً آن‌جا ایستاده است؟
# ──────────────────────────────────────────────────────────────────────────────

def stands_in(inside: Sequence[Optional[float]], far: Optional[float]) -> Optional[bool]:
    """
    حکم از زمانِ اتصال (میلی‌ثانیه): نقطه‌های همان کشور در برابرِ آلمان. `None` یعنی روشن نشد.

    سنجش‌ها: ایران ۱ در برابرِ ۷۷ و روسیه ۵۶ در برابرِ ۹۳ (هر دو تونل)؛ ۹۵ در برابرِ ۶ (ثبتِ
    ایران، ایستاده در اروپا)؛ ۱ در برابرِ ۱۱ (نشانیِ مشترکِ جهانی). «نه» فقط وقتی که سرور به
    آلمان نزدیک است: یک نقطهٔ ایران سرورِ ایرانی‌ای را ۷۴ میلی‌ثانیه دور می‌دید (آلمان هم ۷۴) که
    دو نقطهٔ دیگر ۲ میلی‌ثانیه‌ای می‌دیدند.
    """
    near = [x for x in inside if x is not None]
    if not near or far is None:
        return None
    if min(near) + MARGIN_MS <= far:
        return True
    return False if far <= NEAR_MS else None


def ask_where(ip: str, port: int, cc: str, *, sleep: Callable[[float], None] = time.sleep,
              http: Callable[..., Tuple[int, Any]] = iranready._http
              ) -> Tuple[Optional[int], Optional[bool]]:
    """
    یک پرسش از Globalping ⇒ (چند آزمون خرج شد، حکم). فقط نشانی و پورت می‌رود.
    خرجِ `None` یعنی خودِ سرویس جواب نداد یا سقف پر است؛ دربارهٔ سرور چیزی نمی‌گوید.
    """
    code, doc = http(iranready.GP_URL, {
        "type": "ping", "target": ip,
        "measurementOptions": {"protocol": "TCP", "port": port, "packets": 3},
        "locations": [{"country": cc, "limit": GP_TESTS - 1}, {"country": "DE", "limit": 1}]})
    if code in (400, 422):                     # نشانی را نپذیرفت، یا نقطه‌ای در آن کشور نیست
        return 0, None
    if code != 202 or not isinstance(doc, dict) or not doc.get("id"):
        return None, None
    spent = doc.get("probesCount") if isinstance(doc.get("probesCount"), int) else GP_TESTS
    request = str(doc["id"])
    for _ in range(20):
        sleep(1.5)
        _, doc = http(f"{iranready.GP_URL}/{request}")
        if not isinstance(doc, dict) or doc.get("status") != "in-progress":
            break
    inside: List[Optional[float]] = []
    far: Optional[float] = None
    for row in ((doc or {}).get("results") or ()) if isinstance(doc, dict) else ():
        probe, result = (row or {}).get("probe") or {}, (row or {}).get("result") or {}
        stats = result.get("stats") if isinstance(result.get("stats"), dict) else {}
        ms = float(stats["min"]) if _number(stats.get("min")) else None
        if probe.get("country") == cc:
            inside.append(ms)
        elif probe.get("country") == "DE":
            far = ms
    return spent, stands_in(inside, far)


def locate(book: Book, wanted: Sequence[Tuple[str, int, str]], *, deadline: float, clock: Clock,
           sleep: Callable[[float], None] = time.sleep,
           http: Callable[..., Tuple[int, Any]] = iranready._http) -> int:
    """جای سرورهای تازه را می‌پرسد، تا سقفِ ساعتی؛ تعدادِ پرسیده‌شده‌ها را برمی‌گرداند."""
    lasts = {1: STANDS_SECONDS, 0: NOT_HERE_SECONDS, None: ASK_AGAIN_SECONDS}
    asked = spent = 0
    used = sum(n for at, n in book["spent"] if clock() - at <= HOUR)
    for ip, port, cc in wanted:
        row = book["stands"].get(ip)
        if row and clock() - row[0] <= lasts[row[2]]:
            continue
        if (spent + GP_TESTS > min(GP_PER_RUN, GP_PER_HOUR - used) or clock() + 35 > deadline):
            break
        cost, yes = ask_where(ip, port, cc, sleep=sleep, http=http)
        if cost is None:
            break
        spent += cost
        asked += 1
        book["stands"][ip] = [int(clock()), cc, None if yes is None else int(yes)]
    if spent:
        book["spent"].append([clock(), spent])
    return asked


# ──────────────────────────────────────────────────────────────────────────────
# نامزدها و آزمون
# ──────────────────────────────────────────────────────────────────────────────

def _payload(path: str) -> List[str]:
    try:
        with open(path, encoding="utf-8") as fh:
            return [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
    except OSError:
        return []


def more_lines(urls: Sequence[str]) -> List[str]:
    """خط‌های پاک و نام‌خوردهٔ منابعِ ویژهٔ تونل (همان راهِ `aggregate.py`)."""
    import aggregate
    if not urls:
        return []
    got = {url: lines[:EXTRA_LINES] for url, lines in aggregate.fetch_all(list(urls)).items()}
    return aggregate.process_category(got, list(urls)).unique


def candidates(lines: Sequence[str]) -> Dict[str, Tuple[str, str]]:
    """کلید ⇒ (خط، کشورِ نشانیِ سرور)، برای خط‌هایی که نشانی‌شان در `ENTRY` است.

    نامِ خط‌های `all/` همان کشورِ نشانی را دارد (`core.brand_remark`).
    """
    found: Dict[str, Tuple[str, str]] = {}
    for line in lines:
        cc = countries.country_code_of(line)
        if cc in ENTRY and (key := line_key(line)):
            found.setdefault(key, (line, cc))
    return found


def plan(keys: Sequence[str], book: Book, now: float) -> List[str]:
    """ترتیبِ آزمون: آن‌ها که تازگی کار کرده‌اند، بعد ندیده‌ها، بعد کهنه‌ترین‌ها."""
    def order(key: str) -> Tuple[int, float, str]:
        row = book["lines"].get(key)
        if row is None:
            return 1, 0.0, key
        return (0, -row[1], key) if now - row[1] <= KNOWN_SECONDS else (2, row[0], key)
    return sorted(keys, key=order)


def default_probe(lines: Sequence[str]) -> Dict[str, Any]:
    return realtest.test_on_pages(lines, threads=THREADS, mdelay_ms=PATIENCE_MS,
                                  timeout_ms=PATIENCE_MS)


def works(lines: Sequence[str], again: FrozenSet[str], probe: Probe, *, deadline: float,
          clock: Clock) -> Dict[str, Tuple[List[int], List[str]]]:
    """
    خط ⇒ (تأخیرها، IPهای خروجی) برای آن‌ها که `NEED` بار جواب دادند.

    دورِ دوم مالِ قبول‌شده‌ها و `again` است (آن‌ها که تازگی کار کرده‌اند و یک بارِ بد حذفشان
    نمی‌کند)، و دورِ سوم فقط مالِ آن‌ها که یک قبول و یک رد دارند.
    """
    hits: Dict[str, Tuple[List[int], List[str]]] = {}
    todo = list(lines)
    for turn in range(3):
        if not todo or clock() + PATIENCE_MS / 1000 + 5 > deadline:
            break
        result = probe(todo)
        for line in set(result["ok"]) & set(todo):
            row = result["rows"].get(line) or {}
            delays, ips = hits.setdefault(line, ([], []))
            delays.append(realtest.row_delay_ms(row) or PATIENCE_MS)
            ip = (row.get("ip") or "").strip()
            if ip and ip != realtest.NULL_TOKEN:
                ips.append(ip)
        if turn == 0:
            todo = [ln for ln in todo if ln in hits or ln in again]
        else:
            todo = [ln for ln in todo if len(hits.get(ln, ([], []))[0]) == 1]
    return {ln: v for ln, v in hits.items() if len(v[0]) >= NEED}


def _entry_ip(line: str, addrs: Mapping[str, Sequence[str]]) -> Optional[Tuple[str, int]]:
    server = identity.describe(line, addrs)
    if server is None:
        return None
    ip = str(server.place[0])
    if identity._ip(ip) is None:
        ip = next(iter(addrs.get(server.address) or ()), "")
    return (ip, server.port) if ip else None


def test(out: str, *, deadline: float = 0.0, clock: Clock = time.time,
         sleep: Callable[[float], None] = time.sleep, probe: Probe = default_probe,
         http: Callable[..., Tuple[int, Any]] = iranready._http,
         extra: Callable[[Sequence[str]], List[str]] = more_lines,
         dial: Callable[[Sequence[str]], Dict[str, Any]] = reachability.check_lines
         ) -> Dict[str, Any]:
    """یک دور: نامزدها، آزمونِ صبورانه، جای سرور. تنها در `.cache/tunnels` می‌نویسد."""
    start = clock()
    until = min(deadline or float("inf"), start + TEST_SECONDS)
    path = os.path.join(out, CACHE_DIR, BOOK_NAME)
    book = load(path)

    own = _payload(os.path.join(out, "all", "configs.txt"))
    try:
        others = extra(sources.TUNNEL_SOURCES)
    except Exception as exc:  # noqa: BLE001 — منبعِ اضافه هرگز دور را نمی‌اندازد
        print(f"⚠️ {TUNNELS_DIR}/: extra sources skipped: {exc}", file=sys.stderr)
        others = []
    pool = candidates(own + others)
    passed = {key: ln for ln in _payload(os.path.join(out, "verified", "configs.txt"))
              if (key := line_key(ln)) in pool}
    rank = {key: i for i, key in enumerate(passed)}

    # ── آزمون: هرچه در verified/ نیست ──
    order = plan([k for k in pool if k not in passed], book, start)[:DIALS]
    known = frozenset(pool[k][0] for k in order
                      if k in book["lines"] and start - book["lines"][k][1] <= KNOWN_SECONDS)
    lines = [pool[k][0] for k in order]
    dialled = dial(lines) if lines else {"kept_open": [], "addrs": {}}
    is_open = set(dialled["kept_open"])
    chosen = [ln for ln in lines if ln in is_open][:TESTS]
    good = works(chosen, known, probe, deadline=until, clock=clock) if chosen else {}
    now = clock()
    asked = set(chosen)
    for key in order:
        line = pool[key][0]
        if line in asked or line not in is_open:     # باز بود و نوبتش نشد ⇒ هنوز ندیده
            remember(book, key, line in good, now)
    for key in passed:
        remember(book, key, True, now)
    save(path, book, now)

    # ── کدام‌ها بیرون می‌آیند، و واقعاً کجا ایستاده‌اند؟ ──
    addrs: Dict[str, Sequence[str]] = dict(dialled.get("addrs") or {})
    names = {s.address for ln in passed.values() if (s := identity.describe(ln, None))
             and identity._ip(s.address) is None} - set(addrs)
    if names:
        addrs.update(reachability.resolve_hosts(names)[0])
    found: List[Tuple[str, str, str, int, bool]] = []     # کلید، خط، خروجی، تأخیر، verified؟
    for key, line in passed.items():
        found.append((key, line, countries.country_code_of(line) or "", rank[key], True))
    for key in order:
        line = pool[key][0]
        if line in good and (cc := exits.country(good[line][1])):
            found.append((key, line, cc, sorted(good[line][0])[len(good[line][0]) // 2], False))
    found = [f for f in found if f[2] and f[2] != countries.GLOBAL_CODE and f[2] != pool[f[0]][1]]
    where = {f[0]: _entry_ip(f[1], addrs) for f in found}
    asked_where = locate(book, [(*where[f[0]], pool[f[0]][1]) for f in found if where[f[0]]],
                         deadline=until + 40, clock=clock, sleep=sleep, http=http)
    save(path, book, clock())

    tunnels: List[Tunnel] = []
    waiting = elsewhere = 0
    for key, line, code, ms, is_verified in found:
        row = book["stands"].get(where[key][0]) if where[key] else None
        entry = pool[key][1]
        if row and row[1] == entry and row[2] == 1:
            tunnels.append(Tunnel(core.rename(line, code, entry), entry, code, ms,
                                  round(steadiness(book, key), 3), is_verified))
        elif row and row[2] == 0:
            elsewhere += 1
        else:
            waiting += 1
    tunnels.sort(key=lambda t: (-round(t.steady, 1), not t.verified, t.ms, t.line))
    kept = set(identity.one_per_server([t.line for t in tunnels], addrs))
    tunnels = [t for t in tunnels if t.line in kept]
    pools = collections.Counter(cc for _, cc in pool.values())
    result = {
        "tested_at": lkg.stamp(lkg.utc_now()), "epoch": int(clock()),
        "tunnels": [t._asdict() for t in tunnels],
        "stats": {
            "candidates": dict(sorted(pools.items(), key=lambda x: (-x[1], x[0]))),
            "never_tested": sum(1 for k in pool if k not in book["lines"]),
            "dialled": len(lines), "open": len(is_open), "tested": len(chosen),
            "worked": len(good), "in_verified": len(passed), "come_out_abroad": len(found),
            "stand_elsewhere": elsewhere, "location_unknown": waiting, "located_now": asked_where,
            "seconds": round(clock() - start, 1)}}
    lkg._dump(os.path.join(out, CACHE_DIR, RESULT_NAME), result)
    return result


# ──────────────────────────────────────────────────────────────────────────────
# انتشار
# ──────────────────────────────────────────────────────────────────────────────

CRITERION = ("the server stands inside the named country and the traffic comes out in another "
             "one, both measured; at least two real proxied requests in this update succeeded")


def header(name: str, code: str, count: int, tested: str) -> str:
    place = f"{name.replace('_', ' ')} ({code})" if name != code else code
    return (core.hiddify_profile_header(f"TUNNELS {place.upper()}")
            + f"# {core.BRAND_CHANNEL} — TUNNELS FROM {place.upper()} — {count} configs\n"
            f"# tested: {tested}\n"
            f"# entry: the server stands in {place}, measured from there and from Germany\n"
            f"# exit: another country, the first code in each name; websites see THAT country\n"
            f"# test: at least 2 real requests succeeded, each within {PATIENCE_MS // 1000} s\n")


def finish(out: str, *, max_age: float = 40 * 60, clock: Clock = time.time) -> Optional[Dict[str, Any]]:
    """`Tunnels/` از نتیجهٔ `test`؛ `None` اگر نتیجهٔ تازه‌ای نیست (نسخهٔ قبلی می‌ماند)."""
    doc = lkg._load(os.path.join(out, CACHE_DIR, RESULT_NAME)) or {}
    rows = doc.get("tunnels")
    if not isinstance(rows, list) or not 0 <= clock() - (doc.get("epoch") or 0) <= max_age:
        path = os.path.join(out, "health.json")
        if (health := lkg._load(path)) is not None:          # سکوت باید دیده شود
            lkg._dump(path, dict(health, tunnels={"status": "no fresh result this round"}))
        return None
    by_line = {t.line: t for t in (Tunnel(**r) for r in rows)}
    groups: Dict[str, List[str]] = {}
    for t in by_line.values():                 # به همان ترتیبی که `test` چیده است
        groups.setdefault(t.entry, []).append(t.line)

    def more(code: str, lines: Sequence[str]) -> Dict[str, Any]:
        ways = collections.Counter(by_line[ln].exit for ln in lines)
        return {"exits": dict(sorted(ways.items(), key=lambda x: (-x[1], x[0])))}
    tested = str(doc.get("tested_at"))
    stats = countries.write_folder(out, TUNNELS_DIR, groups, more=more, header=(
        lambda name, code, count: header(name, code, count, tested)), meta={
        "source": "tunnels", "criterion": CRITERION,
        "location_method": "connection time from inside the country against Germany (Globalping); "
                           "exit: DB-IP Country Lite on the exit address seen during the test"})
    _merge(out, stats, dict(doc.get("stats") or {}, tested_at=tested,
                            published={cc: len(v) for cc, v in sorted(groups.items())}))
    return stats


def _merge(out: str, stats: Dict[str, Any], report: Dict[str, Any]) -> None:
    path = os.path.join(out, "health.json")
    if (health := lkg._load(path)) is not None:
        health["tunnels"] = report
        lkg._dump(path, health)
    path = os.path.join(out, "index.json")
    if (index := lkg._load(path)) is None:
        return
    if stats["countries"]:
        rel = f"{TUNNELS_DIR}/{countries.INDEX_NAME}"
        block = {"count": stats["countries"], "configs": stats["configs"],
                 "criterion": CRITERION, "index": f"{index.get('primary_base', '')}/{rel}"}
        if index.get("mirror_base"):
            block["index_mirror"] = f"{index['mirror_base']}/{rel}"
        index["tunnels"] = block
    else:
        index.pop("tunnels", None)
    lkg._dump(path, index)


def _main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="tunnels: entry inside a filtered country, exit abroad")
    ap.add_argument("action", choices=("test", "finish"))
    ap.add_argument("--out", default=".")
    ap.add_argument("--deadline-epoch", type=float, default=0.0)
    args = ap.parse_args(argv)
    if args.action == "test":
        res = test(args.out, deadline=args.deadline_epoch)
        print(f"→ tunnels: {len(res['tunnels'])} proven; {json.dumps(res['stats'])}")
        return 0
    stats = finish(args.out)
    print("→ Tunnels/: " + ("no fresh result, the previous version stays" if stats is None
                            else f"{stats['configs']} configs from {stats['countries']} countries"))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
