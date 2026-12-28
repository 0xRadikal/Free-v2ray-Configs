#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
لایهٔ «Meta Ready» — سرویس‌های Meta و پیش از همه Muse، **پس از** آبشار.

ورودی: `verified/`ِ همین دور. خروجی: `meta/` با چهار فایلِ استاندارد، بلوکِ `meta`
در health.json و `cascade_categories.meta` در index.json. پایهٔ کار همان
`googleready.py` است (پنل، داوری، inboundِ محلی، نوشتنِ اتمیک)؛ این‌جا تنها آنچه
فرق دارد آمده است. همهٔ عددها سنجیده‌اند (۲۰۲۶-۱۲-۲۲ تا ۲۴)، نه برآورد.

۱) **پنل.** کنترل + `robots.txt`ِ پنج سرویس: muse.ai، meta.ai، facebook.com،
   instagram.com و web.whatsapp.com، در هر دو دور. سه‌تای میانی در فهرستِ CSPِ
   صفحهٔ خودِ Muse هم هستند. robots.txt تنها فایلی است که هر سایت برای برنامه‌های
   خودکار می‌گذارد، و پاسخِ واقعیِ همان سرویس است. از ۲٬۱۲۴ کانفیگِ با کنترلِ موفق،
   هر سرویس به ۹۷٫۷ تا ۹۸٫۵٪ پاسخ داد؛ همهٔ شکست‌ها خطای انتقال بود، نه ردِ سرویس.
   Threads عمداً نیست: `robots.txt`ِ آن به IPهای خروجیِ مشترک 429 می‌داد (۴۶
   کانفیگ)، پس خودِ سنجش نتیجه را خراب می‌کرد.

۲) **کشور، از دیدِ خودِ Meta.** Muse در هر کشوری نیست، ولی muse.ai این را پیش از
   ورود نشان نمی‌دهد: از ۲۸ کشور (حتی چین و ویتنام) همان صفحه با همان کد آمد. پس
   باید پرسید Meta این IP را اهلِ کجا می‌داند. صفحهٔ «تماس با ما»ی WhatsApp این را
   در تنظیماتش می‌نویسد (`ipCountry`). جانشین‌ها سنجیده و رد شدند: میانِ
   کانفیگ‌هایی که Meta بیرون از کشورهای Muse می‌بیند، Google ۲۳ تا، Cloudflare ۳۱ تا
   و برچسبِ کشورِ خودمان ۲۲ تا را به‌غلط مجاز می‌شمرد (از ۵۸۲ کانفیگ). نمونه:
   کانفیگی که Google، Cloudflare و برچسبِ ما هر سه CA می‌گفتند برای Meta «IR» بود.
   از همان ۵۸۲ تا ۹۳٫۶٪ در کشورهای Muse بودند؛ بقیه RU، CN، IR، UA، PH، ZA، IN، TH، VN.
   نامعلوم ⇒ منتشر نمی‌شود.

۳) **فهرستِ کشورها** ثابت و سفید است (`MUSE_COUNTRIES`، با منبع). هر کشوری که
   Meta اضافه کند باید همان‌جا اضافه شود؛ تا آن وقت فهرست فقط کوتاه‌تر است، نه
   نادرست.

۴) **دو خواندنِ موفق، حداکثر سه تلاش.** از ۶۰۰ کانفیگ، ۷۲ تا یکی از دو خواندن را
   از دست دادند، ولی دو خواندنِ موفق هرگز اختلاف نداشتند (۰ از ۵۱۰). خواندن از
   دو رانرِ جدا هم یکی بود: ۰ اختلاف در ۱٬۷۴۴ کانفیگ.

۵) **دفترِ کشورها** (`regionbook.py`، مشترک با گوگل). خواندنِ کشورِ همه در هر دور
   حدودِ ۵۸۰ ثانیه می‌خواست و بیهوده بود: ۳۲ ساعت بعد، کشورِ ۰ از ۳۵۳ کانفیگ عوض شده
   بود. فهرست پس از راه‌اندازی (یا گم‌شدنِ cache) طیِ دو سه دور پر می‌شود؛ تندترین‌ها
   جلوترند.

۶) **کنارِ گامِ گوگل، نه پس از آن.** هر دور ۹۰۰ ثانیه وقت دارد و دو لایه پشتِ‌سرِ‌هم
   در آن جا نمی‌شوند. `test` در پس‌زمینه با کمترین اولویت اجرا می‌شود و فقط در
   `.cache/metaready` می‌نویسد؛ `finish` پس از گوگل منتشر می‌کند. اثرش بر گامِ
   گوگل سنجیده شد (کامنتِ گامِ `meta_test` در aggregate.yml).

۷) **شبکهٔ خروجی.** کشورِ درست کافی نبود: Muse حسابِ تازه را از ۵۴٪ِ خروجی‌های همین
   فهرست به لیستِ انتظار می‌فرستاد (سنجشِ ۲۰۲۶-۱۲-۲۸). پس از کشور، `musebook.py` تنها
   خروجی‌هایی را نگه می‌دارد که شبکه‌شان در آن سنجش حسابِ تازه را از آن گذرانده بود.
   آن سنجش تنها خروجی‌هایی را داشت که صفحهٔ کنترل (Cloudflare) می‌پذیرفتشان؛ دربارهٔ
   ردشده‌ها چیزی نمی‌دانیم، پس تا سنجشِ تازه بیرون می‌مانند (`refused_by_control`).

حدِ ادعا (در سرآیندِ فایل هم هست): در زمانِ آزمون، از محلِ رانر، این پنج سرویس از
راهِ کانفیگ پاسخ دادند، Meta خروجی را در کشورِ Muse می‌دید و شبکهٔ خروجی در روزِ
سنجش حسابِ تازه را از لیستِ انتظار می‌گذراند. Meta نگفته است این رأی را چگونه می‌دهد. ورود به حساب،
پیام و ویدئو سنجیده نمی‌شود، و Muse برای بالای ۱۸ سال است.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import secrets
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core  # noqa: E402
import googleready as gr  # noqa: E402
import lkg  # noqa: E402
import musebook  # noqa: E402
import realtest  # noqa: E402
import regionbook  # noqa: E402

# ──────────────────────────────────────────────────────────────────────────────
# ثابت‌ها
# ──────────────────────────────────────────────────────────────────────────────

CATEGORY = "meta"
SOURCE_CATEGORY = gr.SOURCE_CATEGORY

#: (نام، نشانی، کدِ لازم). هر نشانی `robots.txt`ِ خودِ همان سرویس است: تنها
#: فایلی که هر سایت برای برنامه‌های خودکار می‌گذارد، ۱۰۲ تا ۴٬۰۸۰ بایت با gzip.
SERVICES: gr.Panel = (
    ("muse", "https://muse.ai/robots.txt", 200),
    ("meta_ai", "https://www.meta.ai/robots.txt", 200),
    ("facebook", "https://www.facebook.com/robots.txt", 200),
    ("instagram", "https://www.instagram.com/robots.txt", 200),
    ("whatsapp", "https://web.whatsapp.com/robots.txt", 200),
)
PANEL: gr.Panel = (gr.CONTROL,) + SERVICES
assert len({gr.xk_label(u) for _, u, _ in PANEL}) == len(PANEL), "ambiguous labels"

ROUNDS = int(os.environ.get("MR_ROUNDS", "2"))

#: اگر کنترل برای سهمی بیش از این شکست بخورد، دور داوری نمی‌شود. این کانفیگ‌ها
#: دقایقی پیش در آبشار سه بار از همین کنترل گذشته‌اند و روی رانر فقط ۲ تا ۳٪شان
#: نامعلوم می‌ماند؛ روی یک ماشینِ دوهسته‌ایِ زیرِ بار ۴۰٪ و یک بار ۱۰۰٪ شد. یعنی
#: ماشین نرسیده (این آزمون کمترین اولویت را دارد)، و فهرستِ سالمِ قبلی از فهرستِ
#: آب‌رفته بهتر است.
MAX_UNKNOWN_SHARE = 0.25

# ── کشور از دیدِ خودِ Meta ─────────────────────────────────────────────────────

#: صفحهٔ عمومیِ «تماس با ما»ی WhatsApp. در تنظیماتِ آن `ipCountry:"XX"` کشورِ IPِ
#: بازدیدکننده است. `robots.txt`ِ همان سایت این مسیر را برای هیچ‌کس نبسته، ولی بالای
#: آن آمده که گردآوریِ خودکارِ داده اجازهٔ کتبیِ Meta را می‌خواهد. این‌جا دادهٔ هیچ‌کس
#: گردآوری نمی‌شود: تنها همان یک کدِ کشورِ خودمان، و به‌لطفِ دفتر برای هر کانفیگ
#: حدودِ دو بار در روز.
REGION_URL = "https://www.whatsapp.com/contact"
_REGION_RE = re.compile(rb'\bipCountry"?\s*:\s*"([A-Z]{2})"')

#: کشورهایی که Muse در آن‌ها روی وب، اندروید و iOS ارائه می‌شود (۲۰۲۶-۱۲-۲۳).
#: ۴۹ مورد: business.meta.com/news/more-ways-to-grow-your-small-business-with-muse
#: (صفحهٔ رسمیِ Meta، ۲۰۲۶-۱۲-۱۰: US، CA، ۲۷ کشورِ EU و ۲۰ نامِ دیگر).
#: IL: از ۲۰۲۶-۱۲-۱۷ (calcalistech.com/ctechnews/article/rjcfqzwb7g).
#: IN عمداً نیست: Meta آن‌جا Muse را فقط روی iOS و WhatsApp باز کرده
#: (about.fb.com، ۲۰۲۶-۱۲-۱۶: «coming soon on Android»).
#: فهرستِ سفید است: کشوری که بعداً اضافه شود تا به‌روزرسانیِ این‌جا **حذف**
#: می‌شود (سمتِ امن)، نه برعکس.
MUSE_COUNTRIES = frozenset("""
    US CA MX BR GB CH NO IS LI AU NZ JP KR SG HK TW AE SA QA KW OM BH IL
    AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE
""".split())
assert len(MUSE_COUNTRIES) == 50, len(MUSE_COUNTRIES)

REGION_WORKERS = int(os.environ.get("MR_REGION_WORKERS", "8"))
REGION_RETRY_WORKERS = int(os.environ.get("MR_REGION_RETRY_WORKERS", "4"))
#: جدا از درگاه‌های گوگل (۲۳۰۰۰ به بعد)، چون دو گام هم‌زمان اجرا می‌شوند.
REGION_PORT_BASE = int(os.environ.get("MR_REGION_PORT_BASE", "24000"))

#: در هر دور این تعداد از کهنه‌ترین رأی‌ها دوباره خوانده می‌شوند (حدودِ ۲۰ ثانیه)؛ با
#: ۳٬۵۰۰ کانفیگ یعنی هر کدام حدودِ دو بار در روز. کم است، چون این آزمون بلندترین
#: بخشِ پس از آبشار است و هر ثانیه‌اش به طولِ همهٔ دور افزوده می‌شود.
REGION_REFRESH = int(os.environ.get("MR_REGION_REFRESH", "75"))

#: پوشهٔ کارِ گامِ پس‌زمینه. تا `finish` هیچ فایلِ خروجی دست نمی‌خورد.
WORK_DIR = os.path.join(".cache", "metaready")
BOOK_NAME = "regions.json"
RESULT_NAME = "result.json"
PID_NAME = "pid"                              # ورک‌فلو می‌نویسد، همراهِ آغازِ `test`


# ──────────────────────────────────────────────────────────────────────────────
# کشورِ دیدِ Meta
# ──────────────────────────────────────────────────────────────────────────────

def parse_region(body: bytes) -> Optional[str]:
    """کدِ کشور از صفحهٔ WhatsApp؛ نبود یا دو مقدارِ ناهم‌خوان ⇒ None."""
    found = set(_REGION_RE.findall(body))
    return found.pop().decode("ascii") if len(found) == 1 else None


def _fetch_region(proxy_url: str, url: str, timeout: int) -> Optional[bytes]:
    """فشرده: ۳۴ کیلوبایت به‌جای ۱۹۰. `proxy_url`ِ تهی یعنی مستقیم."""
    return gr._curl_fetch(proxy_url, url, timeout,
                          extra=("--compressed", "--max-filesize", "1000000"))


def read_regions(links: Sequence[str], deadline_epoch: float,
                 clock: Callable[[], float]) -> Dict[str, Dict[str, Any]]:
    """کشورِ دیدِ Meta از راهِ هر کانفیگ — همان inbound و استخرِ `geo_phase`."""
    binary = realtest.resolve_binary()
    password = secrets.token_hex(12)

    def probe(link: str, port: int) -> Tuple[Optional[str], str]:
        return gr.geo_probe(link, port, binary=binary, password=password,
                            fetch=_fetch_region, url=REGION_URL, parse=parse_region,
                            allowed=MUSE_COUNTRIES, enough=gr.GEO_MIN_READABLE)

    return gr.geo_phase(links, deadline_epoch=deadline_epoch, clock=clock, probe=probe,
                        workers=REGION_WORKERS, retry_workers=REGION_RETRY_WORKERS,
                        port_base=REGION_PORT_BASE)


# ──────────────────────────────────────────────────────────────────────────────
# دروازهٔ مرجع
# ──────────────────────────────────────────────────────────────────────────────

def reference_check(fetch: Callable[[str, float], Tuple[int, bytes]] = gr._fetch,
                    region: Callable[[str, str, int], Optional[bytes]] = _fetch_region,
                    attempts: int = gr.REFERENCE_ATTEMPTS) -> Dict[str, Any]:
    """
    خودِ رانر، **بی پروکسی**: اگر سرویسی یا صفحهٔ کشور این‌جا هم جواب ندهد،
    شکستش در پروکسی‌ها نشانهٔ محیط است ⇒ این دور داوری نمی‌شود.
    """
    results: Dict[str, Any] = {}
    for name, url, expect in PANEL:
        last = "not attempted"
        good = False
        for _ in range(max(1, attempts)):
            try:
                code, body = fetch(url, gr.REFERENCE_TIMEOUT)
            except Exception as exc:  # noqa: BLE001
                last = f"{type(exc).__name__}: {exc}"
                continue
            last = str(code)
            good = (gr.reached(f"status{code}") if name == "control"
                    else code == expect and b"user-agent:" in body.lower())
            if good:
                break
            if code == expect:
                last = f"{code} (unexpected body)"
        results[name] = {"ok": good, "result": last, "expect": expect}
    country: Optional[str] = None
    for _ in range(max(1, attempts)):
        country = parse_region(region("", REGION_URL, gr.GEO_FETCH_TIMEOUT) or b"")
        if country:
            break
    results["region"] = {"ok": country is not None, "result": f"country={country}",
                         "expect": "a 2-letter country"}
    return {"ok": all(r["ok"] for r in results.values()), "endpoints": results}


# ──────────────────────────────────────────────────────────────────────────────
# آزمون (پس‌زمینه) — هیچ فایلِ خروجی‌ای را دست نمی‌زند
# ──────────────────────────────────────────────────────────────────────────────

CRITERION = ("verified AND, in all rounds, a real proxied request succeeded to the "
             "robots.txt of muse.ai, meta.ai, facebook.com, instagram.com and "
             "web.whatsapp.com (2xx) AND Meta itself places the exit IP in a country "
             "where Muse is offered AND the exit belongs to a network from which a new "
             "Muse account got past the waitlist when it was measured (exits that Cloudflare "
             "turns away were not measured and are left out); tested from the CI runner")


def default_round(lines: Sequence[str], hard_timeout: int) -> Dict[str, Dict[str, str]]:
    return gr.default_round(lines, hard_timeout, panel=PANEL)


def test(out_dir: str, work_dir: str, *,
         rounds: Optional[int] = None,
         deadline_epoch: float = 0.0,
         cascade_outcome: str = "success",
         reference: Callable[[], Dict[str, Any]] = reference_check,
         round_fn: Callable[[Sequence[str], int], Dict[str, Dict[str, str]]] = default_round,
         region_fn: Callable[[Sequence[str], float, Callable[[], float]],
                             Dict[str, Dict[str, Any]]] = read_regions,
         muse: Optional[musebook.Book] = None,
         clock: Callable[[], float] = time.time) -> Dict[str, Any]:
    """
    کلِ آزمون. نتیجه (گزارش + فهرستِ آماده) فقط در `work_dir` نوشته می‌شود؛
    `finish` آن را پس از گامِ گوگل منتشر می‌کند.
    """
    rounds = ROUNDS if rounds is None else int(rounds)
    if rounds < 1:
        raise ValueError(f"rounds must be >= 1, got {rounds!r}")
    t0 = clock()
    os.makedirs(work_dir, exist_ok=True)
    result_path = os.path.join(work_dir, RESULT_NAME)
    if os.path.lexists(result_path):
        os.remove(result_path)                # نتیجهٔ یک اجرای پیشین نباید منتشر شود
    block: Dict[str, Any] = {
        "status": "skipped",
        "reason": "",
        "criterion": CRITERION,
        "rounds": rounds,
        "panel": {name: {"url": url, "expect": expect} for name, url, expect in PANEL},
    }

    def done(status: str, reason: str = "", ready: Sequence[str] = ()) -> Dict[str, Any]:
        block.update({"status": status, "reason": reason, "ready": len(ready),
                      "seconds": round(clock() - t0, 2)})
        gr._dump_json(result_path,
                      {"block": block, "ready": list(ready), "tested_epoch": clock()})
        print(f"→ meta test: {status}" + (f" ({reason})" if reason else "")
              + f" — {len(ready)} ready, {block['seconds']}s", flush=True)
        return block

    if cascade_outcome != "success":
        return done("skipped", f"cascade outcome is {cascade_outcome!r}")
    links = gr.read_source_lines(os.path.join(out_dir, SOURCE_CATEGORY, "configs.txt"))
    block["input"] = len(links)
    if not links:
        return done("skipped", "verified/configs.txt is missing or empty")
    block["reference"] = reference()
    if not block["reference"].get("ok"):
        return done("skipped", "reference check failed from the runner itself")

    # ── ۱) سرویس‌ها: در همهٔ دورها ──
    results: List[Dict[str, Dict[str, str]]] = []
    block["per_round_seconds"] = []
    for i in range(rounds):
        limit = int(realtest.HARD_TIMEOUT)
        if deadline_epoch:
            limit = min(limit, int(deadline_epoch - clock()))
            if limit < gr.MIN_ROUND_SECONDS:
                return done("skipped", f"time budget: {limit}s left before round {i + 1}, "
                                       f"need >= {gr.MIN_ROUND_SECONDS}s")
        t = clock()
        try:
            results.append(round_fn(links, limit))
        except Exception as exc:  # noqa: BLE001
            return done("failed", f"round {i + 1}: {type(exc).__name__}: {str(exc)[:300]}")
        block["per_round_seconds"].append(round(clock() - t, 2))
    verdict = gr.classify_rounds(links, results, panel=PANEL)
    refused = set(verdict["refused"])         # دفترِ Muse دربارهٔ این‌ها رأیی ندارد
    reachable = [link for link in verdict["ready"] if link not in refused]
    block.update({
        "panel_ready": len(reachable),
        "refused_by_control": len(refused),
        "fail": len(verdict["fail"]),
        "unknown": len(verdict["unknown"]),
        "judged": len(reachable) + len(verdict["fail"]),
        "per_service": verdict["per_service"],
    })
    if len(verdict["unknown"]) > MAX_UNKNOWN_SHARE * len(links):
        return done("skipped", f"the control failed for {len(verdict['unknown'])} of "
                               f"{len(links)} configs: a sign of the runner, not of them")
    if not reachable:
        return done("empty", "no config passed every endpoint in every round")

    # ── ۲) کشورِ دیدِ Meta: از دفتر، و خواندنِ تازه برای بقیه ──
    try:
        ready, block["geo"] = regionbook.resolve(
            reachable, results, path=os.path.join(work_dir, BOOK_NAME), source=REGION_URL,
            allowed=MUSE_COUNTRIES, refresh=REGION_REFRESH, read=region_fn,
            deadline_epoch=deadline_epoch, clock=clock)
    except Exception as exc:  # noqa: BLE001
        return done("failed", f"region phase: {type(exc).__name__}: {str(exc)[:300]}")
    if not ready:
        return done("empty", "no config passed the Muse region check")

    # ── ۳) شبکهٔ خروجی: از کجا حسابِ تازه به Muse راه پیدا می‌کند ──
    try:
        ready, block["muse_sign_up"] = musebook.select(
            ready, {link: regionbook.exit_ips(link, results) for link in ready},
            muse or musebook.load())
    except Exception as exc:  # noqa: BLE001
        return done("failed", f"muse networks: {type(exc).__name__}: {str(exc)[:300]}")
    if block["judged"]:
        block["ready_pct_of_judged"] = round(100.0 * len(ready) / block["judged"], 2)
    if not ready:
        return done("empty", "no config leaves through a network that gets past Muse's waitlist")
    return done("published", ready=ready)


# ──────────────────────────────────────────────────────────────────────────────
# انتشار (پس از گامِ گوگل، تا index.json/health.json تنها یک نویسنده داشته باشند)
# ──────────────────────────────────────────────────────────────────────────────

def _header(count: int, rounds: int, tested_epoch: float, networks_measured: str) -> str:
    services = ", ".join(f"{name} ({url})" for name, url, _ in SERVICES)
    tested = _dt.datetime.fromtimestamp(tested_epoch, _dt.timezone.utc)
    return (
        core.hiddify_profile_header("META READY") +
        f"# @Raydikalx — META READY — {count} configs\n" + lkg.tested_line(tested) +
        f"# criterion: verified AND, in ALL {rounds} runs of this round, a real\n"
        f"# proxied request succeeded to each of: {services}.\n"
        f"# Muse region: Meta itself places the exit IP in one of the\n"
        f"# {len(MUSE_COUNTRIES)} countries where Muse is offered (ipCountry on {REGION_URL},\n"
        f"# read through this same config within the last {regionbook.MAX_AGE_SECONDS // 3600} hours).\n"
        f"# Muse sign-up: Muse also judges the exit itself and puts new accounts from many\n"
        f"# networks on a waitlist. Only networks that let one past it are listed\n"
        f"# (measured {networks_measured}). The waitlist is not final: Muse asks again on every visit.\n"
        f"# Exits that Cloudflare turns away have not been measured yet and are left out.\n"
        f"# limits: measured from the CI runner at test time. This does NOT\n"
        f"# promise sign-in, messages or video. Muse is for adults (18+), and\n"
        f"# Meta may also look at the country of your account.\n")


def _alive(work_dir: str) -> bool:
    """پروسهٔ پس‌زمینه هنوز کار می‌کند؟"""
    try:
        with open(os.path.join(work_dir, PID_NAME), encoding="ascii") as fh:
            os.kill(int(fh.read()), 0)
        return True
    except (OSError, ValueError):
        return False


def finish(out_dir: str, work_dir: str, *,
           deadline_epoch: float = 0.0,
           clock: Callable[[], float] = time.time,
           sleep: Callable[[float], None] = time.sleep,
           alive: Callable[[str], bool] = _alive) -> Dict[str, Any]:
    """منتظرِ نتیجهٔ `test` می‌ماند و `meta/` را می‌نویسد؛ گزارش همیشه در health.json."""
    path = os.path.join(work_dir, RESULT_NAME)
    result: Optional[Dict[str, Any]] = None
    why = ""
    while True:
        running = alive(work_dir)             # پیش از نگاه به فایل: نتیجه آخرین کار است
        if os.path.isfile(path):
            result = gr._load_json(path)
            why = "" if result else "the test result could not be read"
            break
        if not running:
            why = "the background test ended without a result"
            break
        if deadline_epoch and clock() >= deadline_epoch:
            why = "the background test did not finish in time"
            break
        sleep(1.0)

    block: Dict[str, Any] = (result or {}).get("block") or {
        "status": "failed", "reason": why, "criterion": CRITERION}
    ready: List[str] = (result or {}).get("ready") or []
    gr.remove_outputs(out_dir, CATEGORY)
    if block["status"] == "published":
        try:
            head = _header(len(ready), block["rounds"], result["tested_epoch"],
                           block["muse_sign_up"]["measured_at"])
            gr.write_tier(out_dir, CATEGORY, head, ready)
        except Exception as exc:  # noqa: BLE001
            block.update({"status": "failed", "ready": 0, "reason":
                          f"writing {CATEGORY}/: {type(exc).__name__}: {str(exc)[:300]}"})
    published = block["status"] == "published"
    gr.merge_health(out_dir, block, CATEGORY)
    gr.merge_index(out_dir, len(ready) if published else 0, CATEGORY, CRITERION)
    print(f"→ meta: {block['status']}" + (f" ({block['reason']})" if block.get("reason") else ""))
    return block


def _main(argv: Sequence[str]) -> int:
    ap = argparse.ArgumentParser(description="Meta Ready layer (runs beside the Google step)")
    ap.add_argument("action", choices=("test", "finish"))
    ap.add_argument("--out", default=".", help="output directory (repo root)")
    ap.add_argument("--work", default=WORK_DIR, help="private directory of this layer")
    ap.add_argument("--rounds", type=int, default=None)
    ap.add_argument("--deadline-epoch", type=float, default=0.0,
                    help="unix time by which this action must be done (0 = no deadline)")
    ap.add_argument("--cascade-outcome", default="success",
                    help="outcome of the cascade step; anything but 'success' skips")
    args = ap.parse_args(argv)
    if args.action == "finish":
        return 1 if finish(args.out, args.work,
                           deadline_epoch=args.deadline_epoch)["status"] == "failed" else 0
    block = test(args.out, args.work, rounds=args.rounds, deadline_epoch=args.deadline_epoch,
                 cascade_outcome=args.cascade_outcome)
    print(json.dumps({k: v for k, v in block.items() if k not in ("criterion", "panel")},
                     ensure_ascii=False))
    return 1 if block["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
