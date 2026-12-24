#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
دفترِ کشورها — کشورِ هر کانفیگ از دیدِ یک سرویس، میانِ اجراها.

`googleready.py` و `metaready.py` کانفیگی را منتشر می‌کنند که خودِ آن سرویس
خروجی‌اش را در کشورِ مجاز ببیند. این را تنها از راهِ همان کانفیگ می‌شود پرسید:
برای هر کدام یک inbound و چند درخواست. پرسیدنِ دوباره از همه در هر دور گران و
بیهوده بود (سنجشِ ۲۰۲۶-۱۲-۲۲ تا ۲۴، روی رانرِ CI):

  • گوگل ۳۳۳ تا ۴۸۹ ثانیه از دورِ ۹۰۰ ثانیه‌ای را می‌گرفت، ولی از هر
    به‌روزرسانی تا بعدی معمولاً فقط ۶۱ تا ۱۵۹ کانفیگ تازه است (حدودِ ۷۴۰ وقتی
    منبعِ بزرگی فهرستش را نو می‌کند). در دورهای کُند وقت تمام می‌شد و ۳۷ تا ۱۰۷
    کانفیگ جا می‌ماندند.
  • پاسخ پایدار است: دو رانرِ جدا هم‌زمان ۳٬۱۰۹ کانفیگ را خواندند و کشورِ هیچ‌کدام
    فرق نداشت. گوگل ۱٬۴۵۰ نشانیِ خروجی دید و هر نشانی فقط یک کشور داشت.
    در شش خواندن طیِ یک ساعت، از حدودِ ۳٬۱۰۰ کانفیگ تنها یکی گاهی رأیِ دیگری داد
    (همان که در قاعدهٔ ۴ آمده)؛ پس از ۳۲ ساعت، ۰ از ۳۱۶ (گوگل) و ۰ از ۳۵۳ (Meta).

قاعده‌ها:

۱) آنچه رأیِ معتبر ندارد همین دور خوانده می‌شود، و تا خوانده نشود منتشر **نمی‌شود**.
۲) هر دور سهمیهٔ ثابتی از کهنه‌ترین رأی‌ها هم تازه می‌شود. بی سهمیه، همهٔ رأی‌های
   هم‌سن در یک دور تازه می‌شدند و همان دور دوباره کُند می‌شد.
۳) رأی بیش از `MAX_AGE_SECONDS` عمر ندارد، حتی اگر تازه‌کردنش بارها نشود.
۴) یک خواندنِ «کشورِ ناپشتیبان» کانفیگ را تا پایانِ عمرِ رأی کنار می‌گذارد. آن یک
   کانفیگ دو IPِ خروجی در دو کشور دارد و در شش نشست `PL RU PL`، `PL PL RU`،
   `RU PL PL`، دو بار `RU RU RU` و یک بار هم `PL PL PL` داد؛ بی این قاعده، همان
   نشستِ خوش‌شانس آن را تا نوبتِ بعد در فهرست نگه می‌داشت.
۵) IPِ خروجیِ تازه رأیِ «مجاز» را باطل می‌کند. این فقط هشدارِ زودهنگام است، نه
   ضمانت: `--rip` خروجی را از دیدِ Cloudflare می‌گوید، و برای ۲٬۰۶۱ از ۳٬۲۵۷ کانفیگ
   این همان IPی نبود که گوگل می‌دید. ضمانت، قاعده‌های ۲ و ۳ است.
"""
from __future__ import annotations

import hashlib
import os
import sys
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lkg  # noqa: E402
import realtest  # noqa: E402

#: کمتر از ۳۲ ساعتی که پایداری‌اش مستقیم سنجیده شد.
MAX_AGE_SECONDS = 24 * 3600

Entry = Dict[str, Any]
#: `read(links, deadline_epoch, clock)` ⇒ `{link: {"gl": کد|None, "why": چرا, "tries": n}}`
Reader = Callable[[Sequence[str], float, Callable[[], float]], Dict[str, Dict[str, Any]]]


def config_key(link: str) -> str:
    """کلیدِ یک کانفیگ در دفتر: خودِ لینک بی نامِ نمایشی‌اش."""
    return hashlib.sha256(link.split("#", 1)[0].encode("utf-8")).hexdigest()[:20]


def load(path: str, source: str) -> Dict[str, Entry]:
    """دفتر، یا دفترِ تهی اگر نبود یا خراب بود (آن‌وقت همه از نو خوانده می‌شوند)."""
    doc = lkg._load(path) or {}
    entries = doc.get("entries")
    if doc.get("source") != source or not isinstance(entries, dict):
        return {}
    return {k: e for k, e in entries.items()
            if isinstance(e, dict) and isinstance(e.get("cc"), str)
            and isinstance(e.get("at"), (int, float)) and isinstance(e.get("ips"), list)
            and all(isinstance(ip, str) for ip in e["ips"])}


def save(path: str, source: str, book: Dict[str, Entry], now: float) -> None:
    live = {k: e for k, e in book.items() if now - e["at"] <= MAX_AGE_SECONDS}
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    lkg._dump(path, {"source": source, "entries": live})


def exit_ips(link: str, rounds: Sequence[Dict[str, Dict[str, str]]]) -> List[str]:
    """IPهای خروجی که `--rip` در دورهای همین اجرا برای این کانفیگ دید."""
    seen = {(r.get(link) or {}).get("ip") or "" for r in rounds}
    return sorted(ip for ip in seen if ip and ip != realtest.NULL_TOKEN)


def usable(entry: Optional[Entry], ips: Sequence[str], allowed: FrozenSet[str],
           now: float) -> bool:
    """
    رأیِ دفتر هنوز معتبر است؟ رأیِ «کشورِ ناپشتیبان» تا پایانِ عمرش می‌ماند؛ رأیِ
    «مجاز» فقط تا وقتی که IPِ خروجیِ تازه‌ای دیده نشده باشد.
    """
    return (entry is not None and 0 <= now - entry["at"] <= MAX_AGE_SECONDS
            and (entry["cc"] not in allowed or set(ips) <= set(entry["ips"])))


def plan(links: Sequence[str], ips: Dict[str, List[str]], book: Dict[str, Entry],
         allowed: FrozenSet[str], refresh: int, now: float) -> List[str]:
    """
    چه کانفیگ‌هایی این دور خوانده شوند: همهٔ آن‌ها که رأیِ معتبر ندارند (به ترتیبِ
    ورودی، یعنی تندترها جلوتر)، سپس `refresh` تا از کهنه‌ترین رأی‌های «مجاز».
    """
    missing: List[str] = []
    known: List[Tuple[float, str]] = []
    for link in links:
        entry = book.get(config_key(link))
        if not usable(entry, ips.get(link, []), allowed, now):
            missing.append(link)
        elif entry["cc"] in allowed:
            known.append((entry["at"], link))
    return missing + [link for _, link in sorted(known)[:refresh]]


def _ranked(counts: Dict[str, int]) -> Dict[str, int]:
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def resolve(links: Sequence[str], rounds: Sequence[Dict[str, Dict[str, str]]], *,
            path: str, source: str, allowed: FrozenSet[str], refresh: int, read: Reader,
            deadline_epoch: float, clock: Callable[[], float]) -> Tuple[List[str], Dict[str, Any]]:
    """
    کانفیگ‌هایی که سرویس در کشورِ مجاز می‌بیند (به ترتیبِ ورودی)، و گزارشِ
    `geo` برای health.json. آنچه رأیِ معتبر ندارد منتشر **نمی‌شود** (سمتِ امن).
    """
    t0 = clock()
    book = load(path, source)
    ips = {link: exit_ips(link, rounds) for link in links}
    todo = plan(links, ips, book, allowed, refresh, t0)
    fresh = read(todo, deadline_epoch, clock) if todo else {}
    not_read: Dict[str, int] = {}
    for link in todo:
        got = fresh.get(link) or {}
        if got.get("gl"):
            book[config_key(link)] = {"cc": got["gl"], "at": int(t0), "ips": ips[link]}
        else:
            why = str(got.get("why") or "missing")
            not_read[why] = not_read.get(why, 0) + 1

    ready: List[str] = []
    kept: Dict[str, int] = {}
    dropped: Dict[str, int] = {}
    unknown: Dict[str, int] = {}
    oldest = now = clock()
    for link in links:
        entry = book.get(config_key(link))
        if not usable(entry, ips[link], allowed, now):
            why = str((fresh.get(link) or {}).get("why") or "missing")
            unknown[why] = unknown.get(why, 0) + 1
            continue
        oldest = min(oldest, entry["at"])
        if entry["cc"] in allowed:
            ready.append(link)
            kept[entry["cc"]] = kept.get(entry["cc"], 0) + 1
        else:
            dropped[entry["cc"]] = dropped.get(entry["cc"], 0) + 1
    try:
        save(path, source, book, now)
    except OSError as exc:                    # دفتر فقط وقت می‌خرد؛ نبودش فهرست را نمی‌گیرد
        print(f"⚠️ {path} could not be written ({exc})", file=sys.stderr)
    return ready, {
        "source": source,
        "kept_by_country": _ranked(kept),
        "dropped_unsupported_country": _ranked(dropped),
        "dropped_unknown": _ranked(unknown),
        "read_now": len(todo) - sum(not_read.values()),
        "not_read": _ranked(not_read),
        "retried": sum(1 for v in fresh.values() if (v or {}).get("tries", 0) > 1),
        "oldest_reading_minutes": round((now - oldest) / 60),
        "seconds": round(clock() - t0, 2),
    }
