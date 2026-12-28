#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
آبشارِ چهارلایه — هماهنگ‌کننده (بندهای B5/B6/B7/B8 فاز B).

این ماژول لایه‌های موجود را **می‌چیند**، نه آن‌که منطقشان را تکرار کند:

    L0/L1  filters.py       حذفِ ساختاریِ بی‌شبکه + یکتاسازیِ نقطهٔ پایانی
    L2     reachability.py  دست‌دادنِ TCP
    L3     realtest.py      آزمونِ واقعیِ پروکسی با xray-knife
    ↓      identity.py      از هر سرور یک خط
           iranready.py     رأیِ شبکه‌های ایران (از دورهای پیش، در cache)
    verified/ · fast/ · secure/ · iran/ · top100.txt

پنج تصمیمِ **سنجیده** که این فایل را شکل می‌دهند:

۱) «پایدار» = موفق در **همهٔ** اجراهای یک دور، با **۳** اجرا.
   سنجش (B4b، ۵ اجرای کامل، **در سندباکس**): موفق‌ها ۵۰۱/۴۷۳/۳۶۳/۴۴۲/۴۷۳ —
   میانگین ۴۵۰٫۴، انحرافِ معیار ۵۳٫۱، دامنه ۱۳۸ (۳۰٫۶٪). از ۶۲۶ کانفیگی که
   **دست‌کم یک بار** کار کرد، تنها ۲۲۴ **همیشه** کار کرد ⇒ ۶۴٫۲۲٪ لرزان.
   اعتبارسنجیِ leave-one-out (آموزش روی ۴ اجرا، آزمون روی پنجمی):
       ۱-از-۴ → ۶۱۱ کانفیگ · دقت ۷۱٫۳٪ · بازخوانی ۹۶٫۸٪
       ۲-از-۴ → ۵۲۰ کانفیگ · دقت ۷۷٫۸٪ · بازخوانی ۸۹٫۹٪
       ۳-از-۴ → ۴۱۶ کانفیگ · دقت ۸۳٫۷٪ · بازخوانی ۷۷٫۵٪
       ۴-از-۴ → ۲۵۵ کانفیگ · دقت ۸۸٫۵٪ · بازخوانی ۵۰٫۴٪
       یک اجرا (مبنا) → ۴۵۰ کانفیگ · دقت ۷۸٫۶٪

   ⚠️ **آن ۶۴٫۲۲٪ عددِ محیط است، نه ثابتِ قاعده.** همان کد روی یک سرورِ
   اختصاصی (۸۱۵۸ کانفیگِ یکسان، ۳ اجرا) سنجیده شد: موفق‌ها ۵۴۲/۵۳۱/۵۳۲
   (انحرافِ معیار ≈۶ در برابر ۵۳)، پایدار ۴۵۸ در برابر ۲۲۴، لرزان
   **۲۴٫۹۲٪** در برابر ۶۴٫۲۲٪. یعنی بخشِ بزرگی از آن لرزش، شبکهٔ سندباکس
   بود و نه کانفیگ‌ها. **قاعده** («موفق در همهٔ اجراها») از هر دو سنجش
   سالم بیرون آمد؛ فقط *درصد* را نباید مطلق خواند. هر خروجی درصدِ
   **همان اجرا** را در سرآیندِ خود می‌نویسد (`stats['flaky_pct']`).

   هزینه: سنجشِ اجراشده روی سرور ⇒ L3 سه اجرا **۱۰۶٫۹۲s** و کلِ آبشار
   (L0/L1 + L2 + سه اجرای L3) **۱۴۹٫۳۴s** از بودجهٔ ۹۰۰ ثانیه‌ایِ CI،
   کندترین اجرا ۳۶٫۲۱s ⇒ جا می‌شود. (ادعای پیشینِ «۳×۴۴s ≈ ۱۳۲s» در همین
   docstring **غلط** بود: آن ۴۴s از سریع‌ترین اجرای سندباکس برداشته شده
   بود، در حالی که فاصلهٔ واقعیِ اجراهای B4b ۵۴/۳۴۵/۶۱۵/۴۰۴ ثانیه بود.)
   روی اجراهای ۱–۳ سندباکس عدداً **۲۸۱** کانفیگ می‌داد و روی سرور ۴۵۸ —
   هر دو بیش از ۱۰۰ موردِ لازم برای `top100.txt`.

۲) پذیرشِ یک ردیف **چهار** شرط دارد، نه یکی. `success == total` تنها **سوراخ**
   است: برای همهٔ ۸۷ ردیفِ `broken` هم درست است (۰ == ۰). قاعده در
   `realtest.is_row_genuinely_ok` است و این‌جا **بازنویسی نمی‌شود**.

۳) `fast` با **میانهٔ چند اجرا** سنجیده می‌شود، نه یک اجرا. سنجش: میانهٔ هر
   اجرا ۷۶۱/۷۲۰/۷۶۸/۷۵۶/۷۶۵ms (میانگین ۷۵۴، انحرافِ معیار فقط ۲۰) — یعنی
   *توزیع* پایدار است. ولی **۷۷ کانفیگ (۳۴٫۴٪) خطِ ۸۰۰ms را بینِ اجراها رد و
   بدل می‌کنند** (میانهٔ دامنهٔ درون‌لینکی ۳۷۳ms = ۵۷٫۲٪). پس برچسبِ تک‌اجرا
   بی‌اعتبار است.

۴) `secure` = **محرمانگیِ پیشرو**، نه «هر رمزنگاری». مستندِ کاملِ استدلال و سه
   اثباتِ اجراشده در `PHASE_B_PLAN.md` بندِ B7؛ خلاصه در `has_forward_secrecy`.

۵) `top100` «کم‌ترین تأخیر» **نیست**. تأخیر از رانرِ آمریکا سنجیده می‌شود، پس
   نزدیک‌ترین سرورها به رانر بالا می‌آمدند: در انتشارِ ۲۰۲۶-۱۲-۲۴، ۹۹ از ۱۰۰ تا مالِ
   یک گرداننده در آمریکا بودند و از ۲۵ تای آزموده فقط یکی در ایران کاملاً باز بود.
   اکنون اول سرورهایی می‌آیند که از ایران باز و پایدارند، و از هر گرداننده و هر
   محدوده نوبتی برداشته می‌شود (`identity.spread`). سرورِ بسته در ایران هرگز به آن راه
   ندارد؛ جای خالی را سرورهای بی‌رأی پر می‌کنند.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set
from urllib.parse import unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import realtest  # noqa: E402
import reachability  # noqa: E402
import filters  # noqa: E402
import converters  # noqa: E402
import core  # noqa: E402
import countries  # noqa: E402
import exits  # noqa: E402
import identity  # noqa: E402
import iranready  # noqa: E402
import tunnels  # noqa: E402
import lkg  # noqa: E402

# ──────────────────────────────────────────────────────────────────────────────
# ثابت‌ها
# ──────────────────────────────────────────────────────────────────────────────

#: تعدادِ اجراهای L3 در هر دور. «پایدار» = موفق در *همهٔ* این اجراها.
#: سنجش (B4b): ۳ اجرا ⇒ ۲۸۱ کانفیگ روی اجراهای ۱–۳ و ~۱۳۲ ثانیه هزینه.
L3_ROUNDS = int(os.environ.get("L3_ROUNDS", "3"))

#: آستانهٔ `fast` بر پایهٔ **میانهٔ** چند اجرا (میلی‌ثانیه).
#: سنجش روی مجموعهٔ پایدار: ۳۰۰ms→۱۴ کانفیگ (۶٫۲٪، بی‌فایده) · ۵۰۰→۸۶ ·
#: ۶۰۰→۱۱۱ · **۸۰۰→۱۴۹ (۶۶٫۵٪)** · ۱۰۰۰→۱۶۸ · ۱۲۰۰→۱۸۲.
FAST_THRESHOLD_MS = int(os.environ.get("L3_FAST_MS", "800"))

#: سقفِ `top100.txt`. اگر کمتر از این تعداد پایدار بود، فایل با تعدادِ
#: **واقعی** منتشر می‌شود؛ پرکردنِ مصنوعی با کانفیگِ نیازموده ممنوع است.
TOP_N = int(os.environ.get("L3_TOP_N", "100"))

#: مقادیرِ `tls` که دست‌دادنِ (EC)DHE و در نتیجه محرمانگیِ پیشرو را می‌رسانند.
FS_TLS_VALUES = frozenset({"tls", "reality", "xtls"})

#: پروتکل‌هایی که روی QUIC سوارند ⇒ TLS 1.3 اجباری (RFC 9001 §4.2:
#: «Clients MUST NOT offer TLS versions older than 1.3»).
FS_SCHEMES = frozenset({"hysteria2", "hy2", "tuic"})

#: پارامترهایی که با آن‌ها خودِ لینک اعتبارسنجیِ گواهی را کنار می‌گذارد.
#: چنین لینکی هرچند TLS دارد، در برابرِ MITM محافظت ندارد.
INSECURE_KEYS = frozenset({
    "insecure", "allowinsecure", "allow_insecure",
    "skip-cert-verify", "skipcertverify", "allowinsecureciphers",
})
_TRUEISH = frozenset({"1", "true", "yes", "on"})

CATEGORIES = ("verified", "fast", "secure")

#: دسته‌ای که تنها وقتی ساخته می‌شود که رأیی از ایران هست.
IRAN = "iran"

#: آزمونِ «ترافیکِ واقعی» برای سرورهای بازِ ایران: یک صفحه از شبکهٔ گوگل و نیم‌مگابایت
#: دانلود، هر کدام در ۸ ثانیه. سنجش (۲۰۲۶-۱۲-۲۴): از ۱۹۱ سرورِ بازِ ایران که کمتر از یک
#: ساعت پیش از سه دورِ L3 گذشته بودند، ۲۶ تا یک مگابایت را در ۹ ثانیه نرساندند. بیشترِ
#: کسانی که یک بار رد و بارِ بعد قبول می‌شدند کُند نبودند (۰٫۶ تا ۲ ثانیه)، پس یک تلاشِ
#: دوباره دارند.
#:
#: Cloudflare بسیاری از خروجی‌ها را این‌جا هم رد می‌کند (سنجش ۲۰۲۶-۱۲-۲۸: ۱۰۵ از ۱۲۰
#: سرورِ سالم 403 گرفتند). ردشده‌ها همان آزمون را با فایلِ یک‌مگابایتیِ CacheFly می‌دهند
#: که برای همین کار گذاشته شده و ۱۱۷ تا از همان ۱۲۰ را پذیرفت (`realtest.test_on_pages`).
CARRY_BYTES = 500_000
CARRY_PAGES = tuple({"test_urls": ("https://www.gstatic.com/generate_204", url)} for url in (
    f"https://speed.cloudflare.com/__down?bytes={CARRY_BYTES}",
    "https://cachefly.cachefly.net/1mb.test"))
CARRY_MS = int(os.environ.get("IRAN_CARRY_MS", "8000"))


class StabilityError(RuntimeError):
    """دورِ آزمون نتوانست هیچ اجرای معتبری تولید کند — خطای محیط، نه داده."""


# ──────────────────────────────────────────────────────────────────────────────
# داوریِ امنیت
# ──────────────────────────────────────────────────────────────────────────────

def scheme_of(link: str) -> str:
    return link.split("://", 1)[0].strip().lower() if "://" in link else ""


def declares_insecure(link: str) -> bool:
    """
    آیا خودِ لینک اعتبارسنجیِ گواهی را غیرفعال می‌کند؟

    JSONِ vmess هم خوانده می‌شود: تا ۲۰۲۶-۱۲-۲۴ فقط queryِ لینک دیده می‌شد و ۳۰
    کانفیگِ vmess با `skip-cert-verify: true` در `secure/` منتشر می‌شدند.
    """
    q = identity.params(link)
    for key in INSECURE_KEYS:
        if unquote(q.get(key, "")).strip().lower() in _TRUEISH:
            return True
    return False


def has_forward_secrecy(link: str, tls_value: str) -> bool:
    """
    آیا کلیدِ نشست از (EC)DHE می‌آید؟

    چرا این معیار و نه «هر رمزنگاری»؟ چون این مخزن **عمومی** است. سه اثباتِ
    اجراشده (`/home/user/exp/b7_proof.py` و `b7_final.py`):

      * `ss` با رمزِ AEAD: `salt` روی سیم بازمتن است و کلیدِ اصلی از رمزِ
        داخلِ همان لینکِ منتشرشده مشتق می‌شود ⇒ ناظری که فقط لینک را دارد
        متنِ اصلی را باز کرد (۳/۳ رمز). SIP022 هم صریح است:
        «Shadowsocks 2022 does not provide forward secrecy».
      * `vmess` بی‌TLS: کلیدِ بخشِ فرمان `MD5(UUID ‖ ثابتِ عمومی)` است و آن
        بخش خودش کلیدِ دادهٔ نشست را دارد ⇒ با UUIDِ منتشرشده و ۶۱ بار MD5
        (پنجرهٔ ±۳۰ ثانیه) کلیدِ نشست بازیافت شد.
      * `vless` با `tls=none`: مشخصهٔ VLESS `encryption` را «تنها `none`»
        می‌پذیرد ⇒ واقعاً بی‌رمز.

    این کانفیگ‌ها «خراب» نیستند و در `verified/` می‌مانند؛ فقط برچسبِ «امن»
    برایشان در یک مخزنِ عمومی نادرست است.
    """
    if (tls_value or "").strip().lower() in FS_TLS_VALUES:
        return True
    return scheme_of(link) in FS_SCHEMES


def is_secure(link: str, tls_value: str) -> bool:
    return has_forward_secrecy(link, tls_value) and not declares_insecure(link)


# ──────────────────────────────────────────────────────────────────────────────
# دورِ چندباره‌ی L3
# ──────────────────────────────────────────────────────────────────────────────

def _median_int(values: Sequence[int]) -> int:
    return int(round(statistics.median(values)))


def _rows_of(result: Dict[str, Any]) -> List[Dict[str, str]]:
    """
    ردیف‌های یک اجرای L3 را برمی‌گرداند.

    `realtest.run_test` کلیدِ `rows` را **نقشهٔ لینک→ردیف** می‌دهد. اتکا به
    پیمایشِ مستقیمِ آن، کلیدهای رشته‌ای می‌دهد و در اجرای واقعی می‌شکند؛ این
    تابع قرارداد را در **یک نقطه** متمرکز می‌کند و شکلِ ناشناخته را خاموش رد
    نمی‌کند، بلکه بلند می‌شکند.
    """
    rows = result.get("rows")
    if isinstance(rows, dict):
        return list(rows.values())
    if isinstance(rows, list):
        return rows
    raise StabilityError(
        f"unexpected shape for the L3 'rows' field: {type(rows).__name__}")


def run_l3_round(lines: Sequence[str], rounds: Optional[int] = None,
                 **kwargs: Any) -> Dict[str, Any]:
    """
    L3 را `rounds` بار اجرا می‌کند و پایداری را می‌سنجد.

    هر دور فقط قبول‌شده‌های دورِ قبل را می‌آزماید: «پایدار» یعنی موفق در **همهٔ**
    دورها، پس خطی که یک بار رد شد دیگر نمی‌تواند پایدار شود. آزمودنِ دوباره‌اش فقط
    وقت می‌برد، و گران‌ترین‌ها همین‌ها بودند: از حدودِ ۷٬۵۰۰ خط ۴٬۰۰۰ تا مرده‌اند و هر
    کدام تا مهلتِ ۵ ثانیه‌ای معطل می‌کند.

    خروجی:
        rounds       : تعدادِ اجراهای انجام‌شده
        per_run_ok   : تعدادِ موفقِ هر اجرا (برای تلمتری و کشفِ رگرسیون)
        stable       : لینک‌هایی که در **همهٔ** اجراها پذیرفته شدند
        ever_ok      : لینک‌هایی که دورِ اول را گذراندند
        delays       : لینکِ پایدار → میانهٔ تأخیر در اجراها
        tls          : لینک → مقدارِ `tls` (ایستا؛ در ۰ از ۳٬۸۴۵ ردیف تغییر کرد)
        exits        : لینکِ پایدار → IPهای خروجی، یکی از هر دور (`exits.py`)
        pages        : دورِ اول: هر صفحهٔ آزمون چند خط را پذیرفت و چند تا را رد کرد
        flaky_pct    : درصدی از آن‌ها که در دورهای بعد افتادند
    """
    if rounds is None:
        rounds = L3_ROUNDS
    if rounds < 1:
        raise ValueError(f"rounds must be >= 1, got {rounds!r}")

    lines = [ln.strip() for ln in lines if (ln or "").strip()]
    if not lines:
        # همان درسِ لایهٔ L3: ورودیِ تهی باید **بلند** بشکند، نه خاموش.
        raise realtest.EmptyInput("no configs to test at L3")

    ok_sets: List[set] = []
    per_run_ok: List[int] = []
    delays: Dict[str, List[int]] = {}
    tls_of: Dict[str, str] = {}
    exit_ips: Dict[str, List[str]] = {}
    pages: List[Dict[str, Any]] = []

    current = lines
    for _ in range(rounds):
        if not current:
            ok_sets.append(set())
            per_run_ok.append(0)
            continue
        res = realtest.test_on_pages(current, **kwargs)
        pages = pages or res["stats"]["pages"]
        asked = set(current)
        # قرارداد سنجیده‌شده: `realtest` مقدارِ `rows` را **نقشهٔ لینک→ردیف**
        # می‌دهد (خطِ ۳۹۳: `"rows": by_link`). پیمایشِ مستقیمِ یک dict کلیدها را
        # می‌دهد که رشته‌اند، نه ردیف. این اشتباه در اجرای واقعی با
        # `'str' object has no attribute 'get'` شکست — در حالی که آزمون‌ها سبز
        # بودند، چون شیمِ آزمون شکلِ نادرستی می‌داد. `.values()` صریح است و
        # `_rows_of` هر دو شکل را می‌پذیرد تا قرارداد یک‌جا کنترل شود.
        ok_now = set()
        for row in _rows_of(res):
            link = (row.get("link") or "").strip()
            if link not in asked:
                continue
            tls_of.setdefault(link, realtest.row_tls(row))
            if realtest.is_row_genuinely_ok(row):
                ok_now.add(link)
                d = realtest.row_delay_ms(row)
                if d is not None:
                    delays.setdefault(link, []).append(d)
                ip = (row.get("ip") or "").strip()
                if ip and ip != realtest.NULL_TOKEN:
                    exit_ips.setdefault(link, []).append(ip)
        ok_sets.append(ok_now)
        per_run_ok.append(len(ok_now))
        current = [ln for ln in current if ln in ok_now]

    if not ok_sets:
        raise StabilityError("no L3 run produced a result set")

    stable = set.intersection(*ok_sets)
    ever_ok = set.union(*ok_sets)
    flaky_pct = (round(100.0 * (len(ever_ok) - len(stable)) / len(ever_ok), 2)
                 if ever_ok else 0.0)

    return {
        "rounds": rounds,
        "per_run_ok": per_run_ok,
        "stable": stable,
        "ever_ok": ever_ok,
        # تنها میانهٔ لینک‌های پایدار معنا دارد؛ بقیه نمونهٔ کامل ندارند.
        "delays": {L: _median_int(delays[L]) for L in stable if L in delays},
        "tls": tls_of,
        "exits": {L: exit_ips[L] for L in stable if L in exit_ips},
        "pages": pages,
        "flaky_pct": flaky_pct,
    }


def warn_refusals(pages: Sequence[Dict[str, Any]]) -> List[str]:
    """
    صفحهٔ آزمونی که ناگهان خروجی‌ها را رد می‌کند باید دیده شود: بارِ پیش (۲۰۲۶-۱۲-۲۷)
    بیش از یک روز تنها نشانه‌اش کوتاه‌شدنِ فهرست‌ها بود. کم‌تر از ۵۰ رد نویز است.
    """
    out = []
    for page in pages:
        answered = page["ok"] + page["refused"]
        if page["refused"] >= 50 and page["refused"] > 0.1 * answered:
            out.append(f"::warning title=A test page refuses servers::{page['url']} refused "
                       f"{page['refused']} of the {answered} servers that reached it")
    print("\n".join(out), end="\n" if out else "")
    return out


def build_buckets(round_result: Dict[str, Any],
                  fast_ms: Optional[int] = None,
                  top_n: Optional[int] = None,
                  addrs: Optional[Dict[str, Sequence[str]]] = None,
                  book: Optional[Dict[str, Any]] = None,
                  carries: Optional[Callable[[Sequence[str]], Optional[Set[str]]]] = None,
                  now: Optional[float] = None) -> Dict[str, Any]:
    """
    از نتیجهٔ دور، سه سبد + `iran` + `top100` را می‌سازد؛ از هر سرور یک خط.

    ترتیب همه‌جا: باز از ایران، بی‌رأی، بسته (`iranready.rank`)؛ در هر گروه پایداری و
    میانهٔ تأخیر، و برای تساوی خودِ لینک، تا خروجی **بازتولیدپذیر** باشد و در git
    تفاوتِ کاذب نسازد. بی دفتر (`book=None`) همه بی‌رأی‌اند ⇒ ترتیب همان تأخیر است.

    `carries` سرورهای باز را یک بار دیگر با ترافیکِ واقعی می‌آزماید؛ `None` برگرداند
    یعنی آزمون انجام نشد و کسی حذف نمی‌شود.
    """
    if fast_ms is None:
        fast_ms = FAST_THRESHOLD_MS
    if top_n is None:
        top_n = TOP_N
    now = time.time() if now is None else now
    book = iranready._empty() if book is None else book

    delays = round_result["delays"]
    tls_of = round_result["tls"]
    stable = round_result["stable"]

    servers = {L: identity.describe(L, addrs) for L in stable}
    targets = {L: iranready.target_of(L, servers[L]) for L in stable}
    shut = iranready.blocked_networks(book, [t for t in targets.values() if t], now)
    reach = {L: iranready.judge(targets[L], book, shut, now) for L in stable}

    # کانفیگِ پایدارِ بی‌تأخیر نداریم، ولی اگر پیش آمد نباید خاموش گم شود.
    def order(L: str) -> Any:
        place = iranready.place_key(servers[L]) if servers[L] else L
        return iranready.rank(reach[L], iranready.steadiness(book, place),
                              delays.get(L, 10 ** 9)) + (delays.get(L, 10 ** 9), L)

    unique = identity.one_per_server(
        sorted(stable), addrs, prefer=lambda L: (iranready._ORDER[reach[L].state], -reach[L].score))
    verified = sorted(unique, key=order)
    fast = [L for L in verified if delays.get(L, 10 ** 9) < fast_ms]
    secure = [L for L in verified if is_secure(L, tls_of.get(L, ""))]

    open_ = [L for L in verified if reach[L].state == iranready.OPEN]
    carried = carries(open_) if carries and open_ else None
    iran = [L for L in open_ if carried is None or L in carried]
    top = identity.spread(iran, servers, top_n)
    if len(top) < top_n:
        waiting = [L for L in verified if reach[L].state == iranready.UNKNOWN]
        top += identity.spread(waiting, servers, top_n - len(top))

    states = [reach[L].state for L in verified]
    return {
        "verified": verified,
        "fast": fast,
        "secure": secure,
        IRAN: iran,
        "top": top,
        "delays": delays,
        "servers": servers,
        "targets": targets,
        "stats": {
            "rounds": round_result["rounds"],
            "per_run_ok": round_result["per_run_ok"],
            "ever_ok": len(round_result["ever_ok"]),
            "stable": len(stable),
            "flaky_pct": round_result["flaky_pct"],
            "fast_threshold_ms": fast_ms,
            "verified": len(verified),
            "same_server": len(stable) - len(verified),
            "fast": len(fast),
            "secure": len(secure),
            "top": len(top),
            "top_short_by": max(0, top_n - len(top)),
            "top_operators": len({servers[L].operator for L in top if servers[L]}),
            "median_delay_ms": (_median_int(sorted(delays.values()))
                                if delays else None),
            IRAN: {
                "open": states.count(iranready.OPEN),
                "blocked": states.count(iranready.BLOCKED),
                "unknown": states.count(iranready.UNKNOWN),
                "carried_traffic": None if carried is None else len(iran),
                "published": len(iran),
                "home_tested": sum(iranready.asked_at_home(targets[L], book, now) for L in iran),
                "in_top": sum(1 for L in top if reach[L].state == iranready.OPEN),
            },
        },
    }


def carry_traffic(lines: Sequence[str], **kwargs: Any) -> Optional[Set[str]]:
    """
    کدام خط‌ها یک صفحه و نیم‌مگابایت را در `CARRY_MS` می‌رسانند. `None` اگر آزمون
    نشد، یا اگر بیش از نیمی رد شدند: آن‌وقت مقصد یا رانر مشکل دارد، نه سرورها.
    """
    try:
        # مهلتِ درخواست عمداً بزرگ‌تر از سقفِ تأخیر است: xray-knife خطای خواندنِ بدنه را
        # نادیده می‌گیرد و دانلودی را که سرِ مهلت بریده شده `ok` می‌نویسد (۵ مورد با
        # دقیقاً ۸۰۰۰ میلی‌ثانیه دیده شد)؛ این‌طور همان دانلود «کُند» و رد می‌شود.
        res = realtest.test_on_pages(lines, CARRY_PAGES, mdelay_ms=CARRY_MS,
                                     timeout_ms=CARRY_MS + 500, retries=1, **kwargs)
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️ {IRAN}/: traffic test skipped: {exc}", file=sys.stderr)
        return None
    good = set(res["ok"])
    if 2 * len(good) < len(lines):
        print(f"⚠️ {IRAN}/: only {len(good)} of {len(lines)} carried traffic; "
              f"test ignored", file=sys.stderr)
        return None
    return good


# ──────────────────────────────────────────────────────────────────────────────
# نوشتنِ خروجی
# ──────────────────────────────────────────────────────────────────────────────

def _write_lines(path: str, header: str, lines: Sequence[str]) -> None:
    # گاردِ خروجی: سرآیند و هر خط **جداگانه** بازبینی می‌شوند، نه با ساختنِ یک
    # رشتهٔ غول؛ اینجا فایل‌ها ده‌هزار خطی‌اند و ادغامِ آن‌ها در حافظه هزینهٔ
    # بی‌دلیل دارد. بازبینی پیش از باز کردنِ فایل انجام می‌شود تا فایلِ
    # نیمه‌نوشته باقی نماند.
    core.assert_no_control_bytes(path, header)
    for line in lines:
        core.assert_no_control_bytes(path, line)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(header)
        for line in lines:
            fh.write(line + "\n")


def write_buckets(out_dir: str, buckets: Dict[str, Any]) -> Dict[str, str]:
    """
    سه سبد + `top100.txt` را می‌نویسد و مسیرها را برمی‌گرداند.

    هر فایل سرآیندی دارد که **معیارِ سنجیده** را می‌گوید، نه شعار — تا کاربر
    بداند «امن» یا «سریع» بر چه پایه‌ای ادعا شده.
    """
    st = buckets["stats"]
    rounds = st["rounds"]
    written: Dict[str, str] = {}

    # سرآیندِ درون‌فایلیِ Hiddify — **پیش از** سرآیندِ توضیحیِ موجود می‌آید تا
    # قطعاً داخلِ پنجرهٔ ۲۹ خطیِ پویشگرِ Hiddify بماند. طولانی‌ترین سرآیندِ
    # توضیحیِ فعلی (secure) ۸ خط است ⇒ ۵+۸=۱۳ خط، با حاشیهٔ امن.
    # اندازه‌گیری شد که کلیدهای استخراج‌شده از سرآیندهای فعلی
    # (`criterion`/`note`/`measured`/…) با هیچ‌کدام از ۲۳ کلیدِ
    # `overridable:"true"`ِ Hiddify تلاقی ندارند ⇒ کاملاً بی‌اثرند.
    hh = {cat: core.hiddify_profile_header(cat.upper()) for cat in CATEGORIES}
    # زمانِ آزمون در خودِ فایل: اگر دورِ بعد آبشار شکست بخورد و `lkg.py` همین
    # خروجی را نگه دارد، کاربر سنِ واقعیِ فهرست را می‌بیند، نه «همین دور».
    tested = lkg.tested_line()

    heads = {
        "verified": (
            hh["verified"] +
            f"# @Raydikalx — VERIFIED — {st['verified']} configs\n" + tested +
            f"# criterion: a real proxied request succeeded in ALL {rounds} independent runs\n"
            f"# of this round: {realtest.TEST_URL}\n"
            + "".join(f"# or, if that page refuses the exit, {url}\n"
                      for url in realtest.TEST_URLS[1:]) +
            f"# measured: {st['flaky_pct']}% of everything that ever worked is "
            f"flaky, so a single run is not enough.\n"),
        "fast": (
            hh["fast"] +
            f"# @Raydikalx — FAST — {st['fast']} configs\n" + tested +
            f"# criterion: verified AND median delay across {rounds} runs "
            f"< {st['fast_threshold_ms']}ms.\n"
            f"# the median (not one sample) is used because configs cross this "
            f"line between runs: measured 34.4% of them in a 5-run experiment.\n"
            f"# that share depends on the network the test ran on, so treat it "
            f"as the reason for using a median, not as a constant.\n"),
        "secure": (
            hh["secure"] +
            f"# @Raydikalx — SECURE — {st['secure']} configs\n" + tested +
            f"# criterion: verified AND forward secrecy — the session key comes\n"
            f"# from an (EC)DHE handshake (TLS/REALITY, or QUIC which mandates\n"
            f"# TLS 1.3 per RFC 9001 §4.2) AND the link does not disable\n"
            f"# certificate validation.\n"
            f"# note: this repo is PUBLIC. A pre-shared-key protocol such as\n"
            f"# shadowsocks is decryptable by anyone who reads the link, so it\n"
            f"# is NOT listed here even though it is encrypted on the wire.\n"),
    }
    cats = CATEGORIES
    if buckets.get(IRAN):
        cats += (IRAN,)
        hh[IRAN] = core.hiddify_profile_header("IRAN READY")
        heads[IRAN] = (
            hh[IRAN] +
            f"# @Raydikalx — IRAN READY — {len(buckets[IRAN])} configs\n" + tested +
            f"# criterion: verified AND networks inside Iran could reach the server (TCP)\n"
            f"# AND it carried {CARRY_BYTES} bytes in {CARRY_MS / 1000:g}s.\n"
            f"# home networks in Iran then try it too, for TLS/REALITY with the full handshake\n"
            f"# and the same SNI; a server none of them can reach is removed. Tried so far: "
            f"{(buckets['stats'].get(IRAN) or {}).get('home_tested', 0)} of {len(buckets[IRAN])}.\n"
            f"# readings: check-host.net and globalping.io, at most 24 hours old.\n"
            f"# providers differ: a server open on one network can be closed on yours.\n")

    for cat in cats:
        path = os.path.join(out_dir, cat, "configs.txt")
        # سپرِ `#` — توضیحِ کامل در core.py، بخشِ «سپرِ `#`». عامدانه اینجا و نه
        # داخلِ `_write_lines`: آن تابع پایین‌تر برای بدنهٔ yaml/json هم به کار
        # می‌رود و آنجا مفهومِ «خطِ کانفیگ» وجود ندارد.
        _write_lines(path, heads[cat], core.shield_unsupported_runs(buckets[cat]))
        written[cat] = path
        # ── چرا سه فایلِ دیگر هم لازم است ────────────────────────────────
        # سنجیده شد، حدس نیست: `validate.py` هر دایرکتوریِ دسته را که
        # **وجود داشته باشد** با همان سختیِ دسته‌های اصلی می‌سنجد و
        # `singbox.json`/`clash.yaml`ِ نبوده را `missing` می‌شمارد. با تنها
        # `configs.txt` نتیجه اندازه‌گیری شد: ok=False، missing=2 ⇒ دروازهٔ
        # انتشار با `--strict` کدِ ۱ می‌داد و کلِ انتشار می‌شکست. پس یا باید
        # هر چهار فایل نوشته شود، یا دسته اصلاً ساخته نشود.
        # ⚠️ `singbox.json` عمداً سرآیندِ Hiddify نمی‌گیرد: JSONِ استاندارد با
        #    کامنت می‌شکند (اندازه‌گیری شد: `json.loads` ⇒ JSONDecodeError) و
        #    `validate.py::check_singbox` دقیقاً `json.load` می‌زند.
        #    `head=hh[cat]` با default-argument بسته می‌شود. صادقانه: **امروز
        #    لازم نیست** — این lambdaها در همین تکرارِ حلقه صدا زده می‌شوند، پس
        #    late-binding نمی‌تواند بروز کند (با mutation test سنجیده شد: نسخهٔ
        #    بدونِ default-argument هر ۳۳۵ آزمون را پاس می‌کند). نگه‌داشته
        #    می‌شود چون اگر روزی این lambdaها جمع و بعداً اجرا شوند، بی‌صدا
        #    سرآیندِ آخرین دسته به هر سه فایل می‌رود.
        for name, build in (
            ("configs_base64.txt",
             lambda L, head=hh[cat]: core.encode_base64_subscription(L, header=head)),
            ("clash.yaml",
             lambda L, head=hh[cat]: head + converters.build_clash_yaml(L)),
            ("singbox.json", lambda L: converters.build_singbox_json(L)),
        ):
            try:
                body = build(buckets[cat])
            except Exception as exc:  # noqa: BLE001
                # تبدیل‌کننده‌ها ممکن است روی یک لینکِ خاص بشکنند؛ آن نباید
                # کلِ آبشار را از بین ببرد، ولی **باید دیده شود**.
                print(f"⚠️ {cat}/{name}: {exc}", file=sys.stderr)
                continue
            sub = os.path.join(out_dir, cat, name)
            _write_lines(sub, "", [body.rstrip("\n")])
            written[f"{cat}/{name}"] = sub

    top_path = os.path.join(out_dir, "top100.txt")
    short = st["top_short_by"]
    top_head = (
        core.hiddify_profile_header(f"TOP {len(buckets['top'])}") +
        f"# @Raydikalx — TOP {len(buckets['top'])} — one line per server, "
        f"{st.get('top_operators', 0)} operators\n" + tested +
        f"# every entry passed a real proxied request in all {rounds} runs.\n"
        f"# {(st.get(IRAN) or {}).get('in_top', 0)} of them were reached from networks inside "
        f"Iran; servers known to be blocked there are left out.\n")
    if short:
        # اعلامِ صریح به‌جای پرکردنِ مصنوعی. کاربر باید بداند استخر کوچک بود.
        top_head += (f"# NOTE: only {len(buckets['top'])} configs met the bar "
                     f"this round ({short} short of {TOP_N}). The file is NOT "
                     f"padded with untested configs.\n")
    _write_lines(top_path, top_head, core.shield_unsupported_runs(buckets["top"]))
    written["top"] = top_path
    return written


#: از کجا کشورِ خروج پرسیده می‌شود. عمداً **همان میزبانی** است که خودِ آزمون
#: به آن وصل می‌شود (`realtest.TEST_URLS`)، پس نه دامنهٔ تازه‌ای اضافه می‌کند و
#: نه وابستگیِ تازه‌ای. سنجیده شد: از سندباکس `loc=US colo=IAD` و از سرورِ
#: آلمان `loc=DE colo=FRA` برمی‌گرداند.
TRACE_URL = "https://cp.cloudflare.com/cdn-cgi/trace"


def exit_country(timeout: float = 10.0) -> Optional[Dict[str, str]]:
    """
    کشورِ **خروجِ** ماشینی که آزمون را اجرا می‌کند.

    چرا لازم است: برچسبِ `verified` یعنی «از دیدگاهِ همین ماشین کار کرد».
    کاربرِ ایرانی که فهرست را از runnerِ آمریکایی می‌گیرد باید بداند این
    سنجش از کجا انجام شده. بدونِ این فیلد، عددها بی‌قید و در نتیجه
    گمراه‌کننده‌اند.

    «بهترین تلاش» است: هر خطایی → `None`. یک گزارشِ ناقصِ سلامت هرگز نباید
    انتشارِ کانفیگ‌ها را بشکند.
    """
    import urllib.request

    try:
        with urllib.request.urlopen(TRACE_URL, timeout=timeout) as resp:
            body = resp.read(4096).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return None

    out: Dict[str, str] = {}
    for row in body.splitlines():
        k, _, v = row.partition("=")
        if k in ("loc", "colo") and v:
            out[k] = v
    if not out:
        return None
    out["source"] = TRACE_URL
    return out


def merge_health(out_dir: str, cascade: Dict[str, Any]) -> Optional[str]:
    """
    بلوکِ `cascade` را به `health.json`ِ موجود **می‌افزاید**.

    چرا افزودن و نه ساختن: `aggregate.py` این فایل را می‌سازد و در ورک‌فلو
    **پیش از** آبشار اجرا می‌شود (آبشار به `all/configs.txt`ِ همان اجرا
    نیاز دارد). پس آمارِ لایه‌ها نمی‌تواند از `build_health_report` بیاید و
    باید بعداً ادغام شود.

    اگر فایل نباشد یا خراب باشد، بی‌صدا رد نمی‌شود — هشدار می‌دهد ولی
    استثنا پرتاب نمی‌کند، چون این فیلد **مانیتورینگ** است نه محصول.
    """
    path = os.path.join(out_dir, "health.json")
    if not os.path.exists(path):
        print(f"⚠️ {path} نیست؛ آمارِ لایه‌ها ادغام نشد", file=sys.stderr)
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️ {path} خوانده نشد ({exc}); آمارِ لایه‌ها ادغام نشد",
              file=sys.stderr)
        return None
    if not isinstance(doc, dict):
        print(f"⚠️ {path} یک شیء JSON نیست؛ ادغام نشد", file=sys.stderr)
        return None

    doc["cascade"] = cascade
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)  # اتمیک: یک health.jsonِ نیم‌نوشته بدتر از هیچ است
    return path


#: معیارِ کوتاهِ هر دستهٔ آبشاری — همان چیزی که در سرآیندِ فایل هم آمده، ولی
#: یک‌خطی و ماشین‌خوان. مصرف‌کنندهٔ index.json نباید مجبور شود فایلِ متنی را
#: دانلود و سرآیندش را parse کند تا بفهمد «سریع» یعنی چه.
CASCADE_CRITERIA = {
    "verified": ("a real proxied request succeeded in ALL rounds "
                 "of this run"),
    "fast": "verified AND median delay across all rounds is under the threshold",
    "secure": ("verified AND forward secrecy ((EC)DHE via TLS/REALITY/QUIC) "
               "AND certificate validation not disabled"),
    IRAN: ("verified AND reachable from networks inside Iran (TCP) AND a 500 kB download "
           "in 8 s; home networks in Iran then try the TLS handshake with the same SNI, "
           "and a server none of them can reach is removed"),
}


def merge_index(out_dir: str, buckets: Dict[str, Any]) -> Optional[str]:
    """دسته‌های آبشاری و `top100` را به `index.json`ِ موجود **می‌افزاید**.

    چرا افزودن و نه ساختن — دقیقاً به همان دلیلِ `merge_health`: `index.json`
    را `aggregate.py` می‌سازد و در ورک‌فلو **پیش از** آبشار اجرا می‌شود، پس
    وقتی `build_index` صدا زده می‌شود هنوز `verified/`، `fast/`، `secure/` و
    `top100.txt` وجود ندارند. نتیجه‌اش این بود که index.json این چهار خروجی را
    اصلاً تبلیغ نمی‌کرد.

    ⚠️ کلیدِ `categories` **دست‌نخورده** می‌ماند و دسته‌های آبشاری زیرِ کلیدِ
    جداگانهٔ `cascade_categories` می‌روند. این تزئین نیست، اجبار است:
      • `docs/index.html` روی `Object.entries(categories)` حلقه می‌زند و از
        هر بلوکِ `files` فهرستِ لینک می‌سازد؛
      • گامِ آبشار در ورک‌فلو `continue-on-error: true` است، پس ممکن است یک
        دور اصلاً اجرا نشود.
      ⇒ اگر این‌ها را داخلِ `categories` می‌گذاشتیم، صفحهٔ داکس لینک‌هایی را
        تبلیغ می‌کرد که می‌توانند ۴۰۴ بدهند. خلاصهٔ کارِ ورک‌فلو و تست‌ها هم
        روی همان سه‌تاییِ ثابتِ (all, heavy, light) حلقه می‌زنند و شکل‌شان
        نباید عوض شود.

    ریشهٔ URLها از **خودِ همین سند** خوانده می‌شود (`primary_base` /
    `mirror_base` که `aggregate.build_index` نوشته)، نه از ثابتی که اینجا
    دوباره تعریف شود — پس واگرایی از ریشه ممکن نیست.

    فقط فایل‌هایی تبلیغ می‌شوند که **واقعاً روی دیسک هستند** — همان قراردادی
    که `test_index_only_advertises_urls_whose_files_exist` برای
    `aggregate.build_index` برقرار کرده است. برای همین تابع، تستِ
    `test_zzz_idx_never_advertises_a_file_that_does_not_exist` آن را قفل می‌کند.

    مثلِ `merge_health`: اگر فایل نباشد یا خراب باشد هشدار می‌دهد و `None`
    برمی‌گرداند — استثنا پرتاب نمی‌کند، چون این فیلد **تبلیغ** است نه محصول و
    نباید کلِ آبشار را بشکند.
    """
    path = os.path.join(out_dir, "index.json")
    if not os.path.exists(path):
        print(f"⚠️ {path} نیست؛ دسته‌های آبشاری تبلیغ نشدند", file=sys.stderr)
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️ {path} خوانده نشد ({exc}); دسته‌های آبشاری تبلیغ نشدند",
              file=sys.stderr)
        return None
    if not isinstance(doc, dict):
        print(f"⚠️ {path} یک شیء JSON نیست؛ ادغام نشد", file=sys.stderr)
        return None

    primary = doc.get("primary_base")
    mirror = doc.get("mirror_base")
    if not isinstance(primary, str) or not primary:
        print(f"⚠️ {path} کلیدِ primary_base ندارد؛ ادغام نشد", file=sys.stderr)
        return None
    if not isinstance(mirror, str) or not mirror:
        # آینه اختیاری است؛ نبودش نباید کلِ ادغام را لغو کند.
        mirror = ""

    def _rel(*parts: str) -> str:
        return "/".join(parts)

    #: نگاشتِ نامِ فایل روی کلیدِ index — عمداً **همان کلیدهای**
    #: `aggregate.build_index.cat_block` تا مصرف‌کننده دو شکلِ متفاوت نبیند.
    file_keys = (
        ("configs.txt", "configs_txt"),
        ("configs_base64.txt", "configs_base64"),
        ("clash.yaml", "clash_yaml"),
        ("singbox.json", "singbox_json"),
    )

    cascade: Dict[str, Any] = {}
    for cat in CATEGORIES + (IRAN,):
        if cat == IRAN and not buckets.get(IRAN):
            continue                          # نسخهٔ قبلی را `lkg` تبلیغ می‌کند
        cat_dir = os.path.join(out_dir, cat)
        files: Dict[str, str] = {}
        for fname, key in file_keys:
            if not os.path.exists(os.path.join(cat_dir, fname)):
                continue
            files[key] = f"{primary}/{_rel(cat, fname)}"
            if mirror:
                files[f"{key}_mirror"] = f"{mirror}/{_rel(cat, fname)}"
        if not files:
            # دسته اصلاً نوشته نشد (مثلاً استخر تهی بود) ⇒ تبلیغش نکن.
            continue
        cascade[cat] = {
            "unique": len(buckets.get(cat, [])),
            "criterion": CASCADE_CRITERIA.get(cat, ""),
            "files": files,
        }
    if cascade:
        doc["cascade_categories"] = cascade

    top_name = "top100.txt"
    if os.path.exists(os.path.join(out_dir, top_name)):
        top_block: Dict[str, Any] = {
            "count": len(buckets.get("top", [])),
            "criterion": ("verified servers, one line each: reachable from Iran first, "
                          "operators and networks taken in turn; none known to be "
                          "blocked there, never padded with untested ones"),
            "url": f"{primary}/{top_name}",
        }
        if mirror:
            top_block["url_mirror"] = f"{mirror}/{top_name}"
        doc["top100"] = top_block

    # ── تبلیغِ `Countries/` ────────────────────────────────────────────────
    #
    # چرا یک کلیدِ **جدا** و نه یک عضو در `doc["categories"]`:
    # قراردادِ `categories` یک «جهانِ بسته» است و تستِ
    # `test_zzz_idx_merges_without_touching_aggregate_keys` صریحاً
    # `set(doc["categories"]) == {"all","heavy","light"}` را قید می‌کند.
    # `Countries/` هم ساختارِ آن دسته‌ها را ندارد (چهار فرمت در هر پوشه)
    # بلکه یک فایلِ txt به‌ازای هر کشور است. پس در کلیدِ خودش می‌آید.
    #
    # همان قراردادِ بقیهٔ این تابع: تنها چیزی تبلیغ می‌شود که **واقعاً روی
    # دیسک است**. `Countries/index.json` خودش سیاههٔ کامل را دارد، پس
    # این‌جا فقط به آن اشاره می‌کنیم و سیاهه را دو جا تکرار نمی‌کنیم —
    # وگرنه دو نسخه‌ای می‌شود که می‌توانند واگرا شوند.
    countries_index = os.path.join(out_dir, countries.COUNTRIES_DIR,
                                   countries.INDEX_NAME)
    if os.path.exists(countries_index):
        rel = _rel(countries.COUNTRIES_DIR, countries.INDEX_NAME)
        cstats = buckets.get("stats", {}).get("countries") or {}
        countries_block: Dict[str, Any] = {
            "count": cstats.get("countries", 0),
            "configs": cstats.get("configs", 0),
            "source": "verified",
            "criterion": ("verified configs grouped by the country their traffic comes "
                          "out in (measured); one .txt per country"),
            "index": f"{primary}/{rel}",
        }
        if mirror:
            countries_block["index_mirror"] = f"{mirror}/{rel}"
        doc["countries"] = countries_block
    else:
        # این دور هیچ فایلِ کشوری ساخته نشد ⇒ تبلیغِ دورِ قبل هم باید برود،
        # وگرنه `index.json` به فایلی اشاره می‌کند که همین حالا جارو شده
        # (۴۰۴ در دستِ کاربر). همان سیاستِ «تنها چیزی که روی دیسک است».
        doc.pop("countries", None)

    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)  # اتمیک: index.jsonِ نیم‌نوشته بدتر از هیچ است
    return path


def _pct(part: int, whole: int) -> float:
    """درصدِ `part` از `whole`؛ تقسیم بر صفر → صفر، نه استثنا.

    یک اجرای با ورودیِ تهی نباید گزارشِ سلامت را بشکند.
    """
    if not whole:
        return 0.0
    return round(100.0 * part / whole, 2)


def run_pipeline(lines: Iterable[str], out_dir: str,
                 rounds: Optional[int] = None, fast_ms: Optional[int] = None,
                 top_n: Optional[int] = None, **kwargs: Any) -> Dict[str, Any]:
    """آبشارِ کامل: L0/L1 → L2 → L3×n → سبدها → فایل‌ها → health.json."""
    lines = list(lines)
    t_all = time.time()

    # ── چرا L0/L1 دوباره صدا زده می‌شود ────────────────────────────────────
    # `check_lines` خودش `filters.filter_lines` را می‌زند ولی تنها *خلاصهٔ*
    # آن (`filter`) را بیرون می‌دهد؛ تفکیکِ **دلیلِ حذف** در کلیدِ `dropped`
    # می‌ماند و به بیرون نمی‌رسد. B13 همان تفکیک را می‌خواهد. دو راهِ دیگر
    # بدتر بودند: دست‌بردن در `filters.py`/`reachability.py` که هر دو
    # جهش‌آزمایی و commit شده‌اند، یا بازنویسیِ منطقِ لایه در همین فایل که
    # هدفِ «چیدن، نه تکرار کردن» را نقض می‌کرد. هزینه سنجیده شد:
    # L0/L1 روی ۸۱۵۸ کانفیگ ۰٫۳۵ ثانیه است ⇒ ۰٫۲٪ از ۱۴۹ ثانیهٔ آبشار.
    t = time.time()
    pre = filters.filter_lines(lines)
    l01_s = round(time.time() - t, 2)

    t = time.time()
    l2 = reachability.check_lines(lines)
    l2_s = round(time.time() - t, 2)
    open_lines = l2["kept_open"]

    t = time.time()
    rr = run_l3_round(open_lines, rounds=rounds, **kwargs)
    l3_s = round(time.time() - t, 2)
    warn_refusals(rr["pages"])
    rr, exit_stats = exits.name_by_exit(rr, l2.get("addrs"), tunnels.proven(out_dir))

    book_path = os.path.join(out_dir, iranready.CACHE_DIR, iranready.BOOK_NAME)
    book = iranready.load(book_path)
    buckets = build_buckets(rr, fast_ms=fast_ms, top_n=top_n, addrs=l2.get("addrs"),
                            book=book, carries=lambda L: carry_traffic(L, **kwargs))
    paths = write_buckets(out_dir, buckets)
    try:
        # هدف‌ها برای گامِ پس‌زمینه (متنوع‌ترین‌ها جلوتر) و یک دورِ پایداریِ دیگر.
        spread = identity.spread(buckets["verified"], buckets["servers"],
                                 len(buckets["verified"]))
        iranready.write_servers(out_dir, [buckets["targets"][L] for L in spread
                                          if buckets["targets"][L]])
        iranready.remember(book, [iranready.place_key(buckets["servers"][L]) for L in spread
                                  if buckets["servers"][L]])
        iranready.save(book_path, book, time.time())
    except OSError as exc:                    # دفتر فقط ترتیب را بهتر می‌کند
        print(f"⚠️ {iranready.CACHE_DIR}: {exc}", file=sys.stderr)
    st = buckets["stats"]
    st["l2"] = l2["stats"]
    buckets["paths"] = paths

    # `Countries/` — تفکیکِ همان سبدِ `verified` بر پایهٔ کشور.
    #
    # چرا **این‌جا**، پس از `write_buckets` و پیش از `merge_index`:
    # ورودی‌اش `buckets["verified"]` است که همین بالا ساخته شد، و
    # `merge_index` باید بتواند آمارش را ببیند.
    #
    # چرا `verified` و نه `all`: «تأییدشده» یعنی کانفیگ در همهٔ اجراهای
    # L3 یک درخواستِ واقعیِ پروکسی‌شده را رد کرد. کاربری که فایلِ
    # کشورش را برمی‌دارد، کانفیگِ **کارکن** می‌خواهد نه فهرستِ خام.
    #
    # چرا در `try`: `Countries/` یک قابلیتِ **افزوده** است. همان
    # استدلالِ `write_buckets` برای مبدل‌های شکسته و همان سیاستِ
    # `merge_health`/`merge_index` — زمین انداختنِ انتشارِ ۸۵۰۰ کانفیگ
    # به‌خاطرِ یک قابلیتِ فرعی، معامله‌ای زیان‌ده است. خطا خورده
    # می‌شود ولی **پنهان** نمی‌شود: در stderr می‌آید و در آمار ثبت
    # می‌شود.
    try:
        # فقط آن‌ها که خروجیشان این دور دیده شد؛ نامِ بقیه هنوز کشورِ نشانیِ سرور است.
        st["countries"] = countries.write_countries(
            out_dir, [L for L in buckets["verified"] if L in rr["exits"]])
    except Exception as exc:  # pragma: no cover - گاردِ آخر
        print(f"⚠️ Countries/: {exc}", file=sys.stderr)
        st["countries"] = {"error": str(exc)}

    total_s = round(time.time() - t_all, 2)
    cascade = {
        "exit_country": exit_country(),
        "layers": {
            "l0_l1": {
                "in": pre["stats"]["input"],
                "out": pre["stats"]["kept"],
                "dropped": pre["dropped"],
                "endpoints_unique": pre["stats"]["endpoints_unique"],
                "dedup_saving_pct": pre["stats"]["dedup_saving_pct"],
                "seconds": l01_s,
            },
            # چرا `in` اینجا از `pre` می‌آید و نه از `configs_in`:
            # `reachability.check_lines` سطرهای **خام** را می‌گیرد و خودش
            # L0/L1 را از نو می‌زند، پس `configs_in` همان ورودیِ خام است
            # (سنجیده شد: ۳۰۰ در حالی که L0/L1 تنها ۲۹۵ را نگه داشته بود).
            # گزارش‌کردنِ ۳۰۰ در زنجیره‌ای که لایهٔ قبل ۲۹۵ بیرون داده،
            # خواننده را به این نتیجه می‌رساند که ۵ کانفیگ از هیچ‌جا پیدا
            # شده. چیزی که L2 واقعاً می‌سنجد `pre["kept"]` است، پس زنجیره
            # باید ۳۰۰ → ۲۹۵ → ۶۹ خوانده شود.
            # عددِ خودِ `reachability` حذف نمی‌شود — با نامِ صریحِ
            # `open_pct_of_raw_input` می‌ماند تا کسی گمان نکند یک عددِ
            # سنجیده‌شده را دستکاری کرده‌ام؛ فقط دو پرسشِ متفاوت‌اند.
            "l2": {
                "in": pre["stats"]["kept"],
                "out": l2["stats"]["configs_open"],
                "open_pct": _pct(l2["stats"]["configs_open"],
                                 pre["stats"]["kept"]),
                "open_pct_of_raw_input": l2["stats"]["configs_open_pct"],
                "dns_failed": l2["stats"]["dns_failed"],
                "dns_seconds": l2["stats"]["dns_s"],
                "tcp_seconds": l2["stats"]["tcp_s"],
                "fd_before": l2["stats"]["fd_before"],
                "fd_after": l2["stats"]["fd_after"],
                "seconds": l2_s,
            },
            "l3": {
                "in": len(open_lines),
                "rounds": st["rounds"],
                "per_run_ok": st["per_run_ok"],
                "ever_ok": st["ever_ok"],
                "stable": st["stable"],
                "flaky_pct": st["flaky_pct"],
                "pages": rr["pages"],
                "seconds": l3_s,
            },
        },
        "buckets": {
            "verified": st["verified"],
            "fast": st["fast"],
            "secure": st["secure"],
            "top": st["top"],
            "top_short_by": st["top_short_by"],
            "top_operators": st["top_operators"],
            "fast_threshold_ms": st["fast_threshold_ms"],
            "same_server_lines_removed": st["same_server"],
        },
        IRAN: st[IRAN],
        "exits": exit_stats,
        "total_seconds": total_s,
    }
    st["cascade"] = cascade
    health = merge_health(out_dir, cascade)
    if health:
        buckets["paths"]["health.json"] = health
    # همان الگو برای index.json: تا اینجا `write_buckets` اجرا شده، پس
    # فایل‌های آبشاری روی دیسک‌اند و `merge_index` می‌تواند وجودشان را
    # راستی‌آزمایی کند و فقط همان‌ها را تبلیغ کند.
    index = merge_index(out_dir, buckets)
    if index:
        buckets["paths"]["index.json"] = index
    return buckets


def _main(argv: Sequence[str]) -> int:
    ap = argparse.ArgumentParser(description="four-layer verification cascade")
    ap.add_argument("input", help="file with one config per line")
    ap.add_argument("--out", default=".", help="output directory")
    ap.add_argument("--rounds", type=int, default=None)
    ap.add_argument("--fast-ms", type=int, default=None)
    ap.add_argument("--top-n", type=int, default=None)
    ap.add_argument("--json", default=None, help="write stats as JSON here")
    args = ap.parse_args(argv)

    with open(args.input, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()

    res = run_pipeline(lines, args.out, rounds=args.rounds,
                       fast_ms=args.fast_ms, top_n=args.top_n)
    st = res["stats"]
    print(f"→ rounds={st['rounds']} per_run_ok={st['per_run_ok']} "
          f"ever_ok={st['ever_ok']} stable={st['stable']} "
          f"flaky={st['flaky_pct']}%")
    print(f"→ verified={st['verified']} (same server: -{st['same_server']}) "
          f"fast={st['fast']} secure={st['secure']} "
          f"top={st['top']} from {st['top_operators']} operators")
    print(f"→ iran: {st[IRAN]}")
    if st["top_short_by"]:
        print(f"⚠️ top file is {st['top_short_by']} short of {TOP_N} — "
              f"published unpadded")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(st, fh, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
