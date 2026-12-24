#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
از ایران باز است؟ — رأیِ شبکه‌های داخلِ ایران دربارهٔ هر سرورِ `verified/`.

مسئله (گزارشِ مالک، ۲۰۲۶-۱۲-۲۴: «Verified کانفیگِ بدردنخور می‌دهد»)
────────────────────────────────────────────────────────────────────
آزمونِ L3 از رانرِ GitHub در آمریکا اجرا می‌شود. کانفیگی که آن‌جا سه بار کار می‌کند
می‌تواند در ایران کاملاً بسته باشد. سنجشِ همان انتشار، با دو سرویسِ عمومیِ مستقل که
نقطهٔ سنجش در ایران دارند (check-host.net: ۷ نقطه در ۴ شهر؛ Globalping: ۶ اینترنتِ
خانگی و همراه):

  • از ۷۲۴ محدودهٔ نشانیِ `verified/`، ۶۱۰ تا از ایران بسته بودند؛ یعنی ۹۰٪ خط‌ها.
    گرداننده‌ای که به‌تنهایی ۸۰٪ فهرست بود ۹۹٪ بسته است.
  • همان سرورها از آلمان و آمریکا بی‌درنگ باز می‌شدند، و از همان نقطه‌های ایرانی
    گوگل، GitHub و Cloudflare باز بودند. پس نه سرور خراب بود نه نقطهٔ سنجش.
  • رأی دوقطبی است: از ۷ نقطه یا ۰ و ۱ تا وصل می‌شوند یا ۶ و ۷ تا. (یک نقطه، قم،
    کمتر از بقیه فیلتر دارد؛ رأیِ تنهای آن «باز» نیست.)

قاعده‌ها
────────
۱) بسته بودن خاصیتِ محدوده است: در ۸۰ محدودهٔ بسته نشانیِ دومی آزموده شد و ۰ تا باز
   بود. پس یک نشانی از هر /24 بس است. باز بودن این‌طور نیست: در ۵ از ۲۳ محدودهٔ باز،
   نشانی‌ها فرق داشتند؛ پس آن‌جا هر سرور جدا سنجیده می‌شود.
۲) باز بودنِ TCP بس نیست. دو سرور که از هر ۷ نقطه وصل می‌شدند، با SNIِ خودشان در ۳ از
   ۳ و ۲ از ۳ شبکهٔ خانگی دست‌دادنِ TLS را رد می‌کردند (از آلمان ۳ از ۳ سالم). پس از
   شبکه‌های خانگی همان چیزی پرسیده می‌شود که فیلتر می‌بیند: برای TLS و REALITY
   دست‌دادنِ کامل با همان SNI، برای وبِ بی‌TLS یک درخواست با همان Host، و برای بقیه
   اتصالِ TCP.
۳) نامِ سرور همان‌طور که در لینک است پرسیده می‌شود، نه IPش: DNSِ بعضی اپراتورها برای
   نامِ فیلترشده نشانیِ ساختگی می‌دهد.
۴) رأی میانِ اجراها می‌ماند (cacheِ Actions): باز ۲۴ ساعت، بسته ۴۸ ساعت. هر دور فقط
   تازه‌ها و کهنه‌ها پرسیده می‌شوند. آنچه رأی ندارد «نامعلوم» است، نه بسته و نه باز.
۵) «بسته» فقط وقتی پذیرفته می‌شود که همان نقطه‌ها، پیش و پس از پرسش، به یک سایتِ
   شناخته‌شده برسند (`CONTROLS`). وگرنه یک قطعیِ اینترنتِ ایران همه را بسته نشان می‌داد.
۶) هیچ رمز یا شناسه‌ای بیرون نمی‌رود: فقط نشانی، پورت و SNI، که همه در همین مخزن
   عمومی‌اند.

سقفِ مصرف
─────────
Globalping بی‌حساب ۲۵۰ آزمون در ساعت می‌دهد و دور زدنش با IPهای دیگر را ممنوع کرده
است (Terms of Use، بندهای ۵ و ۶). هر رانرِ GitHub یک IPِ تازه دارد، پس سقفِ خودِ سرویس
جلوی ما را نمی‌گیرد و خودمان باید بشماریم: مصرفِ یک ساعتِ گذشته در دفتر می‌ماند و جمعِ
همهٔ اجراها از `GP_PER_HOUR` بیشتر نمی‌شود (۱۲۰ برای این‌جا و ۱۲۰ برای `tunnels.py`، که
دفترِ خودش را دارد و هم‌زمان می‌رود). check-host سقفی اعلام نکرده؛ آرام و با
فاصله پرسیده می‌شود.

هیچ شکستی انتشار را نمی‌گیرد: سرویسِ خاموش یعنی دفترِ کهنه‌تر، و دفترِ تهی یعنی
`top100.txt` از سرورهای «نامعلوم» ساخته می‌شود و `iran/` نسخهٔ قبلی‌اش می‌ماند.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Deque, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import converters  # noqa: E402
import identity  # noqa: E402
import lkg  # noqa: E402
import reachability  # noqa: E402

CACHE_DIR = os.path.join(".cache", "iranready")
BOOK_NAME = "reach.json"
SERVERS_NAME = "servers.json"
REPORT_NAME = "report.json"
SCHEMA = 1

HOUR = 3600
OPEN_SECONDS = 24 * HOUR       #: عمرِ یک رأیِ «وصل شد»
BLOCKED_SECONDS = 48 * HOUR    #: عمرِ یک رأیِ «وصل نشد»
#: سرورِ باز پس از این مدت دوباره پرسیده می‌شود. سنجش (۲۰۲۶-۱۲-۲۴): از ۶۰ سرورِ باز، ۲ تا
#: ۳ ساعت بعد ۵ تا بسته بودند، و از ۱۰ سرورِ بسته هیچ‌کدام باز نشده بود. برای ۲۹۰ سرورِ باز
#: یعنی حدودِ ۲۴ سنجش در هر دور.
REFRESH_SECONDS = 3 * HOUR
HOME_REFRESH_SECONDS = 6 * HOUR   #: همان، برای خانه‌ها (سقفِ ساعتیِ آن‌ها کوچک‌تر است)

CH_URL = "https://check-host.net"
#: سقفِ سنجش در هر دور. هر کدام دو درخواست است ⇒ حدودِ ۴ دقیقه، هم‌زمان با گامِ گوگل.
CH_CHECKS = int(os.environ.get("IRAN_CH_CHECKS", "75"))
#: فاصلهٔ دو درخواست (ثانیه). سنجشِ ۲۰۲۶-۱۲-۲۴ از رانرِ GitHub: با فاصلهٔ ۱ ثانیه ۲ تا از
#: ۱۲ درخواست ۴۲۹ گرفت؛ با همین فاصله ۱۵۱ درخواست و هیچ ۴۲۹، هر ۷۵ سنجش هم جواب داشت.
CH_GAP = 1.6
CH_BACKOFF = 10.0              #: صبر پس از ۴۲۹
#: مهلتِ هر درخواست. ۱۹۶ درخواست از دو رانرِ بی‌کار همه زیرِ یک ثانیه جواب گرفتند؛ ولی
#: در یک تمرین، کنارِ گام‌های گوگل و Meta، در همان زمان فقط نیمی از پرسش‌ها جا شد و ۵ پاسخ
#: نرسید. مهلتِ کوتاه و یک بارِ دیگر نمی‌گذارد چند بی‌پاسخ یک دور را بخورند؛ `lost` و
#: `longest_ms` در گزارش می‌گویند چه شد.
CH_TIMEOUT = 8.0
#: این خطا با کدِ ۲۰۰ می‌آید و دربارهٔ نشانی نیست: سقفی است برای هر مقصد، مشترک میانِ
#: همهٔ کاربرانِ سرویس. (نشانیِ بد `invalid_url` می‌گیرد.)
CH_LATER = "limit_exceeded"
CH_WAIT = 9.0                  #: ثانیه تا نتیجه آماده شود
CH_CHECKPOINT = 10             #: پس از این تعداد پاسخ دفتر نوشته می‌شود
#: شاهد: سایت‌هایی که هر هفت نقطه به آن‌ها وصل می‌شوند (سنجشِ ۲۰۲۶-۱۲-۲۴)، پیش و پس از
#: پرسش‌های هر دور. وقتی ایران از اینترنتِ جهانی جداست همه‌چیز «بسته» دیده می‌شود، و آن
#: رأیِ نادرست ۴۸ ساعت می‌ماند و به همهٔ همسایه‌های هر نشانی می‌رسید. `www.google.com`
#: این‌جا نیست، چون همه آن را می‌آزمایند و بیشترِ وقت‌ها `CH_LATER` می‌گیرد.
CONTROLS = ("github.com", "www.microsoft.com", "www.apple.com", "www.cloudflare.com")
CONTROLS_ENOUGH = 2            #: بقیه فقط وقتی پرسیده می‌شوند که یکی پذیرفته نشود

GP_URL = "https://api.globalping.io/v1/measurements"
GP_PROBES = 3                  #: چند شبکهٔ خانگی برای هر سرور
GP_PER_RUN = int(os.environ.get("IRAN_GP_PER_RUN", "30"))     # ۴۰ سرور در ساعت: ۲۴۰ تا در ۶ ساعت
GP_PER_HOUR = int(os.environ.get("IRAN_GP_PER_HOUR", "120"))
GP_SECONDS = 60.0              #: وقتی که یک دور پرسیدن از خانه‌ها می‌خواهد

#: کلِ یک دور. گام‌های گوگل و Meta، که این آزمون کنارشان می‌رود، در ۱۲ به‌روزرسانیِ
#: پشتِ‌سرِ‌هم (۲۰۲۶-۱۲-۲۴) ۲۳۱ تا ۳۵۹ ثانیه گرفتند؛ گامِ جمع‌آوری ۹۰ ثانیهٔ دیگر صبر می‌کند.
ROUND_SECONDS = 300.0

#: صفحه‌ای که فیلترِ ایران به‌جای پاسخِ سایت می‌گذارد به این نشانی‌ها می‌رود.
FILTER_PAGE = "10.10.34."

USER_AGENT = "iran-reachability-check/1.0"
GIVE_UP_AFTER = 5              #: این تعداد شکستِ پیاپی ⇒ سرویس این دور کنار می‌رود

#: ضریبِ فراموشیِ پایداری در هر دور؛ ۰٫۹ یعنی حدودِ ۱۰ دورِ آخر (۲٫۵ ساعت) وزن دارند.
MEMORY = 0.9

OPEN, UNKNOWN, BLOCKED = "open", "unknown", "blocked"
_ORDER = {OPEN: 0, UNKNOWN: 1, BLOCKED: 2}

Book = Dict[str, Any]
Clock = Callable[[], float]


class Target(NamedTuple):
    """آنچه از ایران پرسیده می‌شود."""
    host: str
    port: int
    mode: str         #: `tls`، `http` یا `tcp` (قاعدهٔ ۲)
    name: str         #: SNI یا Hostی که فیلتر می‌بیند؛ برای `tcp` تهی
    network: str      #: محدوده‌ای که بسته بودنش به همهٔ نشانی‌هایش می‌رسد


class Reach(NamedTuple):
    state: str
    score: float      #: سهمِ شبکه‌های ایران که وصل شدند (۰ تا ۱)
    ms: int           #: میانهٔ زمانِ اتصال از ایران


# ──────────────────────────────────────────────────────────────────────────────
# هدف‌ها
# ──────────────────────────────────────────────────────────────────────────────

def place_key(server: identity.Server) -> str:
    return "|".join(str(x) for x in server.place)


def target_of(line: str, server: Optional[identity.Server]) -> Optional[Target]:
    """هدفِ یک خط، یا `None` برای UDP (نه TCP دارد نه TLSِ پرسیدنی)."""
    if server is None or line.split("://", 1)[0].lower() in reachability.UDP_SCHEMES:
        return None
    p = converters.parse_proxy(line) or {}
    web = p.get("http_header") or p.get("network") in ("ws", "httpupgrade", "xhttp", "splithttp")
    mode, name = "tcp", ""
    if p.get("tls"):
        mode, name = "tls", str(p.get("sni") or server.address)
    elif web:
        mode, name = "http", str(p.get("http_hosts") or p.get("host") or server.address)
    name = name.split(",", 1)[0].rstrip(".").lower()
    if not name or identity._ip(name) is not None:   # SNI و Hostِ پرسیدنی نام‌اند، نه IP
        mode, name = "tcp", ""
    where = str(server.place[0])
    network = identity.network_of(where) if identity._ip(where) is not None else where
    return Target(server.address, server.port, mode, name, network)


def _tcp_key(t: Target) -> str:
    return f"{t.host}|{t.port}"


def _home_key(t: Target) -> str:
    return f"{t.host}|{t.port}|{t.mode}|{t.name}"


# ──────────────────────────────────────────────────────────────────────────────
# دفتر
# ──────────────────────────────────────────────────────────────────────────────

def _empty() -> Book:
    return {"schema": SCHEMA, "tcp": {}, "home": {}, "skip": {}, "seen": {}, "spent": []}


def _votes(raw: Any) -> Dict[str, List[int]]:
    """`{شبکه: [زمان، میلی‌ثانیه یا -1]}`، بی هر چیزِ بدشکل."""
    if not isinstance(raw, dict):
        return {}
    return {str(k): [int(v[0]), int(v[1])] for k, v in raw.items()
            if isinstance(v, list) and len(v) == 2
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)}


def load(path: str) -> Book:
    """دفتر، یا دفترِ تهی اگر نبود، خراب بود یا شِمای دیگری داشت."""
    doc = lkg._load(path) or {}
    book = _empty()
    if doc.get("schema") != SCHEMA:
        return book
    for part in ("tcp", "home"):
        rows = doc.get(part)
        if isinstance(rows, dict):
            book[part] = {str(k): votes for k, v in rows.items() if (votes := _votes(v))}
    seen = doc.get("seen")
    if isinstance(seen, dict):
        book["seen"] = {str(k): [float(v[0]), float(v[1])] for k, v in seen.items()
                        if isinstance(v, list) and len(v) == 2
                        and all(isinstance(x, (int, float)) for x in v) and v[1] > 0}
    if isinstance(doc.get("skip"), dict):
        book["skip"] = {str(k): float(v) for k, v in doc["skip"].items()
                        if isinstance(v, (int, float))}
    if isinstance(doc.get("spent"), list):
        book["spent"] = [[float(s[0]), int(s[1])] for s in doc["spent"]
                         if isinstance(s, list) and len(s) == 2
                         and all(isinstance(x, (int, float)) for x in s)]
    return book


def _alive(vote: Sequence[int], now: float) -> bool:
    age = now - vote[0]
    return -HOUR <= age <= (OPEN_SECONDS if vote[1] >= 0 else BLOCKED_SECONDS)


def save(path: str, book: Book, now: float) -> None:
    out = _empty()
    for part in ("tcp", "home"):
        for key, votes in book[part].items():
            live = {n: v for n, v in votes.items() if _alive(v, now)}
            if live:
                out[part][key] = live
    out["seen"] = {k: [round(v[0], 3), round(v[1], 3)] for k, v in book["seen"].items()
                   if v[0] >= 0.05}
    out["skip"] = {k: at for k, at in book["skip"].items() if now - at <= OPEN_SECONDS}
    out["spent"] = [s for s in book["spent"] if now - s[0] <= HOUR]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    lkg._dump(path, out)


# ──────────────────────────────────────────────────────────────────────────────
# داوری
# ──────────────────────────────────────────────────────────────────────────────

def _share(votes: Optional[Dict[str, List[int]]], now: float) -> Tuple[float, int, List[int]]:
    live = [v for v in (votes or {}).values() if _alive(v, now)]
    good = [v[1] for v in live if v[1] >= 0]
    return (len(good) / len(live) if live else 0.0), len(live), good


def blocked_networks(book: Book, targets: Sequence[Target], now: float) -> Dict[str, float]:
    """محدوده‌هایی که نشانیِ آزموده‌شده‌شان بسته بود و هیچ نشانیِ بازی ندارند ⇒ زمانِ رأی."""
    where = {_tcp_key(t): t.network for t in targets}
    shut: Dict[str, float] = {}
    open_: set = set()
    for key, votes in book["tcp"].items():
        host = key.rsplit("|", 1)[0]
        network = where.get(key) or identity.network_of(host)
        share, count, _ = _share(votes, now)
        if count < 3:
            continue
        if share >= 0.5:
            open_.add(network)
        else:
            shut[network] = max(shut.get(network, 0.0), max(v[0] for v in votes.values()))
    return {n: at for n, at in shut.items() if n not in open_}


def judge(t: Optional[Target], book: Book, shut: Dict[str, float], now: float) -> Reach:
    """
    رأیِ یک سرور. `tcp` رأیِ نقطه‌های check-host است و `home` رأیِ شبکه‌های خانگی
    (قاعدهٔ ۲). اگر دو شبکهٔ خانگی یا بیشتر پرسیده شده
    باشند و هیچ‌کدام وصل نشده باشند، بسته است، هرچند TCP باز باشد.
    """
    if t is None:
        return Reach(UNKNOWN, 0.0, 0)
    tcp, n_tcp, ms_tcp = _share(book["tcp"].get(_tcp_key(t)), now)
    home, n_home, ms_home = _share(book["home"].get(_home_key(t)), now)
    ms = sorted(ms_tcp + ms_home)
    middle = ms[len(ms) // 2] if ms else 0
    if n_home >= 2 and home == 0:
        return Reach(BLOCKED, 0.0, 0)
    if n_tcp >= 3:
        if tcp < 0.5:
            return Reach(BLOCKED, 0.0, 0)
        # بی رأیِ خانگی کمی پایین‌تر از سروری که خانگی‌ها هم تأییدش کرده‌اند.
        score = (tcp + 2 * home) / 3 if n_home >= 2 else 0.6 * tcp
        return Reach(OPEN, round(score, 3), middle)
    if n_home >= 2:
        return Reach(OPEN if home >= 0.5 else BLOCKED, round(home, 3), middle)
    if t.network in shut:
        return Reach(BLOCKED, 0.0, 0)
    return Reach(UNKNOWN, 0.0, 0)


def asked_at_home(t: Optional[Target], book: Book, now: float) -> bool:
    """خانه‌ها این سرور را آزموده‌اند؟ (سقفشان کوچک است؛ سرورِ تازه شاید هنوز نه.)"""
    return t is not None and _share(book["home"].get(_home_key(t)), now)[1] >= 2


def remember(book: Book, places: Sequence[str]) -> None:
    """یک دورِ دیگر: هر سرورِ `verified` یک امتیاز، بقیه فقط فراموشی."""
    now_ok = set(places)
    for key in set(book["seen"]) | now_ok:
        good, total = book["seen"].get(key, [0.0, 0.0])
        book["seen"][key] = [good * MEMORY + (key in now_ok), total * MEMORY + 1]


def steadiness(book: Book, place: str) -> float:
    """
    سهمِ دورهای اخیر که سرور در `verified` بود، با تردید برای تازه‌واردها: یک دورِ
    موفق ۰٫۶۷، ده دورِ پیاپی ۰٫۸۸ (و هرگز بیش از ۰٫۹۲)، و سروری که یک‌درمیان می‌آید ۰٫۵.
    """
    good, total = book["seen"].get(place, [0.0, 0.0])
    return (good + 1) / (total + 2)


def rank(reach: Reach, steady: float, delay: int) -> Tuple[Any, ...]:
    """کلیدِ مرتب‌سازی: باز، نامعلوم، بسته؛ درونِ «باز»: شبکهٔ بیشتر × پایداری، بعد زمان."""
    if reach.state == OPEN:
        return (0, -round(reach.score * steady, 2), reach.ms)
    return (_ORDER[reach.state], -round(steady, 1), delay)


# ──────────────────────────────────────────────────────────────────────────────
# برنامهٔ پرسیدن
# ──────────────────────────────────────────────────────────────────────────────

def _age(votes: Optional[Dict[str, List[int]]], now: float) -> float:
    live = [v[0] for v in (votes or {}).values() if _alive(v, now)]
    return now - max(live) if live else float("inf")


def _skipped(book: Book, key: str, now: float) -> bool:
    """سرویس خودِ این نشانی را نپذیرفته بود (مثلاً نامِ نامعتبر)؛ فردا دوباره."""
    return now - book["skip"].get(key, float("-inf")) <= OPEN_SECONDS


def plan_tcp(targets: Sequence[Target], book: Book, now: float) -> List[Target]:
    """
    چه چیزی از check-host پرسیده شود، به ترتیبِ اهمیت (`targets` از پیش متنوع مرتب
    شده است): همسایه‌های یک سرورِ باز (بیشترشان بازند)، سپس سرورهای بازی که رأیشان کهنه
    شده، سپس یک نشانی از هر محدودهٔ ندیده. محدودهٔ بسته تا پایانِ عمرِ رأیش پرسیده
    نمی‌شود. شبیه‌سازی با رأی‌های واقعیِ ۸۸۹ محدوده: از دفترِ تهی، اگر همسایه‌ها اول باشند
    پس از ۲ ساعت ۲۴۸ سرورِ باز شناخته می‌شود، وگرنه ۱۸۸ تا؛ و اگر کهنه‌ها پیش از
    ندیده‌ها باشند هیچ رأیِ بازی از ۳ ساعت پیرتر نمی‌شود، وگرنه تا ۵٫۵ ساعت (وقتی رأی‌های
    بسته با هم منقضی می‌شوند).
    """
    shut = blocked_networks(book, targets, now)
    open_nets = {t.network for t in targets
                 if _share(book["tcp"].get(_tcp_key(t)), now)[1] >= 3} - set(shut)
    first: List[Target] = []
    siblings: List[Target] = []
    later: List[Target] = []
    stale: List[Tuple[float, int, Target]] = []
    asked: set = set()
    started: set = set()
    for pos, t in enumerate(targets):
        key = _tcp_key(t)
        if t.network in shut or key in asked or _skipped(book, key, now):
            continue
        asked.add(key)
        age = _age(book["tcp"].get(key), now)
        if age == float("inf"):
            if t.network in open_nets:
                siblings.append(t)
            elif t.network in started:
                later.append(t)
            else:
                started.add(t.network)
                first.append(t)
        elif age > REFRESH_SECONDS:
            stale.append((-age, pos, t))
    return siblings + [t for _, _, t in sorted(stale, key=lambda x: x[:2])] + first + later


def plan_home(targets: Sequence[Target], book: Book, now: float) -> List[Target]:
    """سرورهایی که TCPشان باز است: نخست بی‌رأیِ خانگی‌ها، بعد کهنه‌ترین رأی‌ها."""
    fresh: List[Target] = []
    stale: List[Tuple[float, int, Target]] = []
    seen: set = set()
    for pos, t in enumerate(targets):
        key = _home_key(t)
        if key in seen or _skipped(book, key, now):
            continue
        seen.add(key)
        share, count, _ = _share(book["tcp"].get(_tcp_key(t)), now)
        if count < 3 or share < 0.5:
            continue
        age = _age(book["home"].get(key), now)
        if age == float("inf") or _share(book["home"].get(key), now)[1] < 2:
            fresh.append(t)
        elif age > HOME_REFRESH_SECONDS:
            stale.append((-age, pos, t))
    return fresh + [t for _, _, t in sorted(stale, key=lambda x: x[:2])]


# ──────────────────────────────────────────────────────────────────────────────
# پرسیدن
# ──────────────────────────────────────────────────────────────────────────────

def _http(url: str, payload: Optional[Dict[str, Any]] = None,
          timeout: float = 20.0) -> Tuple[int, Any]:
    """درخواستِ JSON ⇒ (کد، بدنه). خطای شبکه ⇒ (۰، None). هرگز استثنا نمی‌دهد."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers),
                                    timeout=timeout) as resp:
            return resp.status, json.loads(resp.read(2_000_000).decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception:  # noqa: BLE001
        return 0, None


def _host_text(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def ch_nodes(http: Callable[..., Tuple[int, Any]]) -> Dict[str, str]:
    """نقطه‌های ایرانیِ check-host ⇒ شمارهٔ شبکه‌شان. (فهرستشان گاهی عوض می‌شود.)"""
    _, doc = http(f"{CH_URL}/nodes/hosts")
    out: Dict[str, str] = {}
    nodes = doc.get("nodes") if isinstance(doc, dict) else None
    for name, info in (nodes.items() if isinstance(nodes, dict) else ()):
        place = info.get("location") if isinstance(info, dict) else None
        if isinstance(place, list) and place and str(place[0]).lower() == "ir":
            out[str(name)] = str(info.get("asn") or name)
    return out


def ask_tcp(targets: Sequence[Target], book: Book, *, deadline: float, clock: Clock,
            sleep: Callable[[float], None] = time.sleep,
            http: Callable[..., Tuple[int, Any]] = _http,
            checkpoint: Callable[[], None] = lambda: None) -> Dict[str, int]:
    """
    اتصالِ TCP از نقطه‌های ایرانیِ check-host؛ نتیجه مستقیم در دفتر می‌نشیند.

    یک صفِ تک‌نفره: هر سنجش دو درخواست دارد (آغاز و خواندنِ نتیجه) و همه با فاصلهٔ
    `CH_GAP` می‌روند. نسخهٔ اول نتیجه‌ها را هم‌زمان می‌خواند و از رانرِ GitHub بیشترشان
    ۴۲۹ می‌شد: سرویس بیش از حدودِ یک درخواست در ثانیه را نمی‌پذیرد.

    سرورِ باز همان لحظه نوشته می‌شود. سرورِ بسته تا پایانِ صف می‌ماند و فقط رأیِ
    نقطه‌هایی را می‌گیرد که پیش و پس از پرسش‌ها به یکی از `CONTROLS` رسیده‌اند.
    """
    stats = {"asked": 0, "answered": 0, "refused": 0, "limited": 0, "slowed": 0, "lost": 0,
             "longest_ms": 0, "unsure": 0, "down": 0}
    last = float("-inf")
    failures = 0

    def call(url: str) -> Tuple[int, Any]:
        """یک درخواست، با فاصله؛ ۴۲۹ تا سه بار (با صبر) و بی‌پاسخ یک بارِ دیگر."""
        nonlocal last, failures
        code, doc, tries = 0, None, 3
        while tries > 0:
            sleep(max(0.0, last + CH_GAP - clock()))
            last = clock()
            code, doc = http(url, timeout=CH_TIMEOUT)
            stats["longest_ms"] = max(stats["longest_ms"], int(1000 * (clock() - last)))
            if code not in (0, 429):
                break
            stats["slowed" if code else "lost"] += 1
            tries -= 1 if code else 2
            sleep(CH_BACKOFF if code else 0.0)
        failures = 0 if code == 200 else failures + 1
        return code, doc

    if not targets:
        return stats
    nodes = ch_nodes(call)
    if len(nodes) < 3:
        stats["down"] = 1
        return stats
    query = "&".join("node=" + urllib.parse.quote(n) for n in sorted(nodes))
    before: Set[str] = set()                   # نقطه‌هایی که به شاهد رسیدند: آغازِ دور
    after: Set[str] = set()                    # و پایانش
    controls = [Target(name, 443, "tcp", "", name) for name in CONTROLS]
    todo: Deque[Tuple[Target, Optional[Set[str]]]] = deque(
        [(t, before) for t in controls] + [(t, None) for t in targets]
        + [(t, after) for t in controls])
    waiting: Deque[Tuple[float, Target, Optional[Set[str]], str]] = deque()
    accepted = {id(before): 0, id(after): 0}   # چند شاهد پذیرفته شد
    shut: List[Tuple[Target, Dict[str, List[int]]]] = []
    while (todo or waiting) and failures < GIVE_UP_AFTER:
        if clock() + CH_GAP > deadline:
            break
        if waiting and (not todo or clock() - waiting[0][0] >= CH_WAIT):
            asked_at, t, control, request = waiting.popleft()
            sleep(max(0.0, asked_at + CH_WAIT - clock()))
            _, doc = call(f"{CH_URL}/check-result/{urllib.parse.quote(request)}")
            votes: Dict[str, List[int]] = {}
            for node, rows in (doc.items() if isinstance(doc, dict) else ()):
                row = rows[0] if isinstance(rows, list) and rows else None
                if node not in nodes or not isinstance(row, dict):
                    continue                   # این نقطه هنوز نتیجه نداده است
                took = row.get("time")
                good = isinstance(took, (int, float)) and not isinstance(took, bool)
                votes[nodes[node]] = [int(asked_at), int(took * 1000) if good else -1]
            if control is not None:
                control.update(n for n, v in votes.items() if v[1] >= 0)
                continue
            if len(before) < 3:                # ایران به هیچ‌جا نمی‌رسد، نه فقط به این سرور
                break
            votes = {n: v for n, v in votes.items() if n in before}
            if not votes:
                continue
            stats["answered"] += 1
            if 2 * sum(v[1] >= 0 for v in votes.values()) < len(votes):
                shut.append((t, votes))
            else:
                book["tcp"].setdefault(_tcp_key(t), {}).update(votes)
            if stats["answered"] % CH_CHECKPOINT == 0:
                checkpoint()
            continue
        t, control = todo[0]
        if control is not after and clock() + CH_WAIT + 13 * CH_GAP > deadline:
            # ۱۳ درخواست: همین یکی، تا ۶ نتیجهٔ در راه، و پرسیدن و خواندنِ شاهدِ پایانی.
            todo = deque(x for x in todo if x[1] is after and stats["asked"])
            continue
        todo.popleft()
        if control is not None and accepted[id(control)] >= CONTROLS_ENOUGH:
            continue
        where = urllib.parse.quote(f"{_host_text(t.host)}:{t.port}", safe=":[]")
        code, doc = call(f"{CH_URL}/check-tcp?host={where}&{query}")
        request = doc.get("request_id") if isinstance(doc, dict) and doc.get("ok") else None
        if request:
            waiting.append((clock(), t, control, str(request)))
        if control is not None:
            accepted[id(control)] += bool(request)
            continue
        stats["asked"] += 1
        if isinstance(doc, dict) and doc.get("error") == CH_LATER:
            stats["limited"] += 1              # دورِ بعد دوباره
        elif not request:
            stats["refused"] += 1
            if code == 200:                    # سرویس هست، این نشانی را نپذیرفت
                book["skip"][_tcp_key(t)] = clock()
    for t, votes in shut:
        sure = {n: v for n, v in votes.items() if n in after}
        if len(sure) >= 3:
            book["tcp"].setdefault(_tcp_key(t), {}).update(sure)
        else:
            stats["unsure"] += 1
    stats["down"] = int(failures >= GIVE_UP_AFTER or len(before) < 3)
    return stats


def _gp_request(t: Target) -> Dict[str, Any]:
    if t.mode != "tcp":
        # GET برای وبِ بی‌TLS: صفحهٔ فیلتر فقط از متنش پیداست (`_gp_vote`).
        kind = "http"
        options = {"protocol": "HTTPS" if t.mode == "tls" else "HTTP", "port": t.port,
                   "request": {"host": t.name, "path": "/",
                               "method": "HEAD" if t.mode == "tls" else "GET"}}
    else:
        kind, options = "ping", {"protocol": "TCP", "port": t.port, "packets": 2}
    return {"type": kind, "target": t.host, "limit": GP_PROBES, "measurementOptions": options,
            "locations": [{"country": "IR", "tags": ["eyeball-network"]}]}


def _gp_vote(result: Dict[str, Any], mode: str) -> Optional[int]:
    """میلی‌ثانیهٔ اتصال، `-1` برای وصل‌نشدن، `None` اگر آن نقطه نتیجه‌ای نداد."""
    if result.get("status") not in ("finished", "failed"):
        return None
    if mode != "tcp":
        if mode == "tls":
            # گواهی دیده شد ⇒ دست‌دادنِ TLS با همین SNI تا آخر رفت. کدِ HTTP مهم نیست.
            if not isinstance(result.get("tls"), dict):
                return -1
        elif not result.get("statusCode") or FILTER_PAGE in str(result.get("rawBody") or ""):
            return -1
        timing = result.get("timings") if isinstance(result.get("timings"), dict) else {}
        took = timing.get("tcp")
    else:
        stats = result.get("stats") if isinstance(result.get("stats"), dict) else {}
        if not stats.get("rcv"):
            return -1
        took = stats.get("avg")
    return int(took) if isinstance(took, (int, float)) and not isinstance(took, bool) else 0


def ask_home(targets: Sequence[Target], book: Book, *, deadline: float, clock: Clock,
             sleep: Callable[[float], None] = time.sleep,
             http: Callable[..., Tuple[int, Any]] = _http) -> Dict[str, int]:
    """اتصال از اینترنتِ خانگی و همراهِ ایران (Globalping)، با سقفِ ساعتیِ خودمان."""
    now = clock()
    spent = sum(n for at, n in book["spent"] if now - at <= HOUR)
    budget = min(GP_PER_RUN, GP_PER_HOUR - spent)
    stats = {"asked": 0, "answered": 0, "refused": 0, "tests": 0}
    todo = list(targets[:max(0, budget // GP_PROBES)])

    def read(t: Target, request: str) -> bool:
        doc: Any = None
        for _ in range(20):
            sleep(1.5)
            _, doc = http(f"{GP_URL}/{urllib.parse.quote(request)}")
            if not isinstance(doc, dict) or doc.get("status") != "in-progress":
                break
        votes: Dict[str, List[int]] = {}
        rows = doc.get("results") if isinstance(doc, dict) else None
        for row in (rows if isinstance(rows, list) else ()):
            probe, result = (row or {}).get("probe"), (row or {}).get("result")
            if not isinstance(probe, dict) or not isinstance(result, dict):
                continue
            vote = _gp_vote(result, t.mode)
            if vote is not None:
                votes[f"AS{probe.get('asn')}"] = [int(clock()), vote]
        if votes:
            book["home"].setdefault(_home_key(t), {}).update(votes)
        return bool(votes)

    bad_in_a_row = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        waiting = []
        for t in todo:
            if clock() + 35 > deadline or bad_in_a_row >= GIVE_UP_AFTER:
                break
            code, doc = http(GP_URL, _gp_request(t))
            stats["asked"] += 1
            if code == 202 and isinstance(doc, dict) and doc.get("id"):
                bad_in_a_row = 0
                probes = doc.get("probesCount")
                stats["tests"] += probes if isinstance(probes, int) else GP_PROBES
                waiting.append(pool.submit(read, t, str(doc["id"])))
            else:
                stats["refused"] += 1
                if code == 400:                  # این نشانی را نپذیرفت (۴۲۲: نقطه‌ای در ایران نیست)
                    book["skip"][_home_key(t)] = clock()
                else:
                    bad_in_a_row = GIVE_UP_AFTER if code == 429 else bad_in_a_row + 1
            sleep(0.3)
        stats["answered"] = sum(1 for w in waiting if w.result())
    if stats["tests"]:
        book["spent"].append([now, stats["tests"]])
    return stats


# ──────────────────────────────────────────────────────────────────────────────
# ورودیِ آزمون از آبشار، و خودِ آزمون
# ──────────────────────────────────────────────────────────────────────────────

def write_servers(out: str, targets: Sequence[Target]) -> None:
    """هدف‌های این دور برای گامِ پس‌زمینه؛ بی هیچ رمز یا شناسه."""
    os.makedirs(os.path.join(out, CACHE_DIR), exist_ok=True)
    lkg._dump(os.path.join(out, CACHE_DIR, SERVERS_NAME),
              {"targets": [list(t) for t in targets]})


def read_servers(out: str) -> List[Target]:
    doc = lkg._load(os.path.join(out, CACHE_DIR, SERVERS_NAME)) or {}
    rows = doc.get("targets")
    return [Target(str(r[0]), r[1], str(r[2]), str(r[3]), str(r[4]))
            for r in (rows if isinstance(rows, list) else ())
            if isinstance(r, list) and len(r) == 5 and isinstance(r[1], int)]


def check(out: str, *, deadline: float = 0.0, clock: Clock = time.time,
          sleep: Callable[[float], None] = time.sleep,
          http: Callable[..., Tuple[int, Any]] = _http) -> Dict[str, Any]:
    """یک دور پرسیدن. دفتر میانِ کار هم نوشته می‌شود تا کشته‌شدنِ گام چیزی را نبرد."""
    path = os.path.join(out, CACHE_DIR, BOOK_NAME)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    targets = read_servers(out)
    book = load(path)
    start = clock()
    until = min(deadline or float("inf"), start + ROUND_SECONDS)
    tcp = ask_tcp(plan_tcp(targets, book, clock())[:CH_CHECKS], book, deadline=until - GP_SECONDS,
                  clock=clock, sleep=sleep, http=http,
                  checkpoint=lambda: save(path, book, clock()))
    save(path, book, clock())
    # خانه‌ها پس از صفِ TCP، تا سرورهایی که همین حالا معلوم شد بازند هم پرسیده شوند.
    home = ask_home(plan_home(targets, book, clock()), book, deadline=until, clock=clock,
                    sleep=sleep, http=http)
    save(path, book, clock())
    now = clock()
    shut = blocked_networks(book, targets, now)
    states = [judge(t, book, shut, now).state for t in targets]
    res = {"checked_at": lkg.stamp(lkg.utc_now()), "servers": len(targets),
           "waiting": len(plan_tcp(targets, book, now)),
           "check_host": tcp, "globalping": home, "seconds": round(now - start, 1),
           **{s: states.count(s) for s in (OPEN, UNKNOWN, BLOCKED)}}
    lkg._dump(os.path.join(out, CACHE_DIR, REPORT_NAME), res)
    return res


def report(out: str) -> bool:
    """گزارشِ همین دور در `health.json`، تا خاموش‌شدنِ یک سرویس دیده شود نه پنهان بماند."""
    res = lkg._load(os.path.join(out, CACHE_DIR, REPORT_NAME))
    path = os.path.join(out, "health.json")
    health = lkg._load(path)
    if health is None:
        return False
    health["iran_check"] = res or {"status": "no report this round"}
    lkg._dump(path, health)
    return bool(res)


def _main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="which verified servers can be reached from Iran")
    ap.add_argument("action", nargs="?", choices=("check", "report"), default="check")
    ap.add_argument("--out", default=".")
    ap.add_argument("--deadline-epoch", type=float, default=0.0)
    args = ap.parse_args(argv)
    if args.action == "report":
        print("→ iran check: " + ("merged into health.json" if report(args.out) else "no report"))
        return 0
    res = check(args.out, deadline=args.deadline_epoch)
    print(f"→ iran reachability: {res['open']} open / {res['blocked']} blocked / "
          f"{res['unknown']} unknown of {res['servers']} servers; "
          f"check-host {res['check_host']}; globalping {res['globalping']}; "
          f"{res['waiting']} left for later; {res['seconds']}s")
    if res["servers"] and res["waiting"] and not res["check_host"]["answered"]:
        print("::warning title=Iran reachability::check-host.net gave no usable answer this round")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
