#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
دفترِ Muse — از کدام شبکه‌ها کاربرِ تازه به Muse راه پیدا می‌کند؟

کشورِ درست کافی نیست. Muse هنگامِ ثبت‌نام نشانیِ خروجی را هم می‌سنجد و از بسیاری از
شبکه‌ها، حتی در کشورهای باز، حسابِ تازه را به لیستِ انتظار می‌فرستد («You're on the
waitlist. Muse isn't available in your country or region yet»). این رأی فقط پس از ورود
به حساب دیده می‌شود، پس ورک‌فلو نمی‌تواند آن را بپرسد. `musebook.json` نتیجهٔ یک سنجشِ
دستی است: ۲۰۲۶-۱۲-۲۸، با یک حسابِ آزمایشیِ هنوز پذیرفته‌نشده، هر بار یک درخواستِ سبک.

«راه می‌دهد» یعنی Muse همان حساب را از لیستِ انتظار (`/access`) به گامِ بعدیِ ثبت‌نام
(`/access/disclosure` یا `/access/terms`) می‌برد. لیستِ انتظار همیشگی نیست: یک حساب، شش
بازدیدِ یک‌درمیان از دو خروجی، هر بار همان دو جواب.

آنچه سنجیده شد (نه برآورد):
  • ۷۶۷ نشانیِ خروجیِ فهرستِ Meta: ۳۵۴ تا راه می‌دادند (۴۶٪)، بقیه لیستِ انتظار.
  • دفتر اکنون ۹۱۷ نشانی دارد. از ۱۳۸ نشانی‌ای که کشورشان برای Meta کشورِ Muse نبود تنها
    ۱۴ تا راه می‌دادند (۱۰٪)؛ پس صافیِ کشورِ `metaready.py` سرِ جایش است.
  • همهٔ این نشانی‌ها از `verified/`ِ روزِ ۲۸ دسامبر آمدند، یعنی Cloudflare می‌پذیرفتشان.
    دربارهٔ خروجی‌هایی که Cloudflare رد می‌کند دفتر چیزی نمی‌داند (`metaready.py`، بندِ ۷).
  • رأی مالِ نشانی است، نه حساب: حسابِ دومی در ۶۰ سرور از ۳۱ کشور هر ۶۰ بار همان رأی را
    گرفت. پایدار هم هست: ۳۶۷ نشانی تا ۳٫۶ ساعت بعد دوباره پرسیده شدند، هیچ‌کدام عوض نشد.
  • کشور، ارائه‌دهنده یا رأیِ meta.ai به‌تنهایی کافی نبود؛ همسایه‌های شبکه هم‌رأی‌اند.
    با حذفِ خودِ هر نشانی، قاعدهٔ `STEPS` در ۹۲٪ موارد درست «راه می‌دهد» گفت و ۷۷٪ِ
    خروجی‌های خوب را پیدا کرد.
  • پیش‌بینی پیش از پرسش، برای ۲۱۸ کانفیگی که در سنجش نبودند: ۱۱۴ از ۱۱۵ «راه می‌دهد»
    درست بود (بی گزینش ۵۶٪)؛ از آن‌ها ۱۵ تا نشانیِ کاملاً تازه داشتند و هر ۱۵ درست بود.
  • فهرستِ منتشرشده، دو ساعت پس از سنجش: ۱۱۰ از ۱۱۰ سرورِ تصادفی از لیستِ انتظار گذشت.
  • نشانیِ `--rip` همان است که Muse می‌بیند؛ تنها استثنا سرورهای دارای IPv6 است (۳٪).

حدها: رأیِ شبکه‌ها با گذشتِ زمان عوض می‌شود و این‌جا خودکار تازه نمی‌شود؛ تاریخِ سنجش
در سرآیندِ فایل و health.json می‌آید. تأییدِ سن و قاعده‌های خودِ Meta سرِ جایشان‌اند.
"""
from __future__ import annotations

import ipaddress
import json
import os
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "musebook.json")

#: (طولِ پیشوند، حداقلِ نشانیِ سنجیده، حداقلِ سهمِ «راه می‌دهد»)، از نزدیک به دور.
#: نخستین پیشوندی که به اندازهٔ کافی سنجیده شده رأی می‌دهد؛ دورترها دیگر پرسیده نمی‌شوند.
STEPS: Dict[int, Tuple[Tuple[int, int, float], ...]] = {
    4: ((24, 1, 0.6), (20, 2, 0.75)),
    6: ((48, 1, 0.6),),
}


class Book(NamedTuple):
    measured_at: str
    #: پیشوند ⇒ (راه داد، لیستِ انتظار)
    counts: Dict[str, Tuple[int, int]]


def _prefix(ip: Any, length: int) -> str:
    return str(ipaddress.ip_network(f"{ip}/{length}", strict=False))


def build(measured_at: str, networks: Dict[str, Sequence[int]]) -> Book:
    """شمارشِ هر پیشوندِ `STEPS` از روی شمارشِ شبکه‌های سنجیده."""
    counts: Dict[str, Tuple[int, int]] = {}
    for network, (good, bad) in networks.items():
        net = ipaddress.ip_network(network)
        for length, _, _ in STEPS[net.version]:
            key = _prefix(net.network_address, length)
            a, b = counts.get(key, (0, 0))
            counts[key] = (a + good, b + bad)
    return Book(measured_at, counts)


def load(path: str = PATH) -> Book:
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    return build(doc["measured_at"], doc["networks"])


def lets_in(ip: str, book: Book) -> Optional[bool]:
    """آیا حسابِ تازه از این خروجی راه پیدا می‌کند؟ None یعنی شبکه‌اش سنجیده نشده."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    for length, enough, share in STEPS[addr.version]:
        good, bad = book.counts.get(_prefix(addr, length), (0, 0))
        if good + bad >= enough:
            return good / (good + bad) >= share
    return None


def select(links: Sequence[str], ips: Dict[str, List[str]],
           book: Book) -> Tuple[List[str], Dict[str, Any]]:
    """
    کانفیگ‌هایی که همهٔ خروجی‌های دیده‌شده‌شان راه می‌دهند (به ترتیبِ ورودی)، و گزارش
    برای health.json. آنچه خروجی یا رأی ندارد کنار می‌رود (سمتِ امن).
    """
    kept: List[str] = []
    waitlist = unknown = 0
    for link in links:
        verdicts = [lets_in(ip, book) for ip in ips.get(link, [])]
        if verdicts and all(verdicts):
            kept.append(link)
        elif False in verdicts:
            waitlist += 1
        else:
            unknown += 1
    return kept, {"measured_at": book.measured_at, "let_in": len(kept),
                  "left_out_waitlist": waitlist, "left_out_not_measured": unknown}
