#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
خروجی — ترافیکِ یک کانفیگ در کدام کشور بیرون می‌آید؟

آزمونِ L3 در هر دور IPِ خروجیِ هر کانفیگ را هم می‌بیند (`--rip`)، ولی تا ۲۰۲۶-۱۲-۲۴
هیچ‌کس آن ستون را نمی‌خواند و کشورِ نام از نشانیِ سرور می‌آمد. برای بیشترِ کانفیگ‌ها این
دو یکی است؛ برای تونل‌ها و برای نشانی‌هایی که جای دیگری ثبت شده‌اند نه.

سنجش‌های همان روز:

  • نامِ ۲۵۶ از ۳٬۴۱۲ کانفیگ (۸٪) کشورِ خروجی نبود. در «United Kingdom» ۱۴۵ از ۲۷۲، در
    «Russia» ۱۹ از ۲۰.
  • کدام پایگاه: ۲٬۰۰۶ نشانیِ خروجی در چهار پایگاه (DB-IPِ خودمان، Cloudflare، ip-api،
    MaxMind). DB-IP در ۱٬۹۶۴ از ۱٬۹۸۲ موردی که اکثریتی داشت با اکثریت یکی بود (۹۹٫۱٪)،
    Cloudflare در ۱٬۹۲۳ (۹۷٫۰٪). پس DB-IP، همان فایلی که `geo.py` دارد.
  • پایداری: در سه دورِ پشتِ‌سرِ‌هم خروجیِ ۳٬۶۸۱ کانفیگ هر بار همان نشانی بود، ۱۸ تا
    نشانیِ متغیر و ۳ تا کشورِ متغیر داشتند. خروجیِ ۵ کانفیگ هیچ بار دیده نشد.
"""
from __future__ import annotations

import collections
import os
import sys
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core  # noqa: E402
import countries  # noqa: E402
import geo  # noqa: E402
import identity  # noqa: E402


def country(ips: Sequence[str]) -> Optional[str]:
    """کشورِ خروجی: پرتکرارترین میانِ دورها، و در تساوی آن که زودتر دیده شد."""
    seen = [cc for ip in ips if (cc := geo.country_of_ip(ip))]
    votes = collections.Counter(seen)
    return max(seen, key=lambda cc: votes[cc]) if seen else None


def name_by_exit(rr: Dict[str, Any], addrs: Optional[Mapping[str, Sequence[str]]] = None,
                 proven: Optional[Mapping[str, str]] = None
                 ) -> Tuple[Dict[str, Any], Dict[str, int]]:
    """
    همان نتیجهٔ `run_l3_round`، با کشورِ خروجی در نامِ هر کانفیگِ پایدار؛ و آمارش.

    آنچه خروجی‌اش دیده نشد نامِ قبلی‌اش را نگه می‌دارد و در `exits`ِ نتیجه نیست، تا
    `Countries/` چیزی را که سنجیده نشده ادعا نکند. `proven` نشانی‌هایی است که ثابت شده
    در کشورِ ثبتشان ایستاده‌اند (`tunnels.proven`)؛ راهِ آن‌ها هم در نام می‌آید.
    """
    proven = proven or {}
    new: Dict[str, str] = {}
    changed = tunnels = 0
    for link in rr["stable"]:
        code = country(rr["exits"].get(link, ()))
        if code is None:
            continue
        server = identity.describe(link, addrs) if proven else None
        via = proven.get(str(server.place[0]), "") if server else ""
        new[link] = core.rename(link, code, via)
        changed += countries.country_code_of(link) != code
        tunnels += bool(via) and via != code

    def renamed(old: Mapping[str, Any]) -> Dict[str, Any]:
        return {new.get(link, link): value for link, value in old.items()}

    return dict(rr,
                stable={new.get(link, link) for link in rr["stable"]},
                ever_ok={new.get(link, link) for link in rr["ever_ok"]},
                delays=renamed(rr["delays"]), tls=renamed(rr["tls"]),
                exits={new[link]: rr["exits"][link] for link in new}), {
        "known": len(new), "unknown": len(rr["stable"]) - len(new),
        "not_the_server_country": changed, "through_a_tunnel": tunnels}
