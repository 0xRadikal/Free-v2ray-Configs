#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
هویتِ سرور — کِی دو خطِ متفاوت برای کاربر یک سرورند؟

گزارشِ مالک (۲۰۲۶-۱۲-۲۴): «لیستِ Top 100 چندین کانفیگش تکراری است، مخصوصاً IP و
پورت». سنجشِ همان انتشار، با `core.dedup_key` که دو خط را فقط وقتی یکی می‌داند که
**خروجیِ نوشته‌شده‌شان** یکی باشد:

    verified/   ۳٬۹۰۲ خط ⇒ ۳٬۰۰۰ نشانی:پورت؛ ۷۳ سرورِ دیگر هم یک بار با IP و یک بار
                با نام آمده بودند (`82.153.62.190` و `leviko-….shopingggg.ir`)
    all/        ۱۳٬۰۷۲ خط، ۱٬۷۱۲ تای آن‌ها فقط در پارامتری بی‌اثر فرق داشتند
    top100.txt  ۹۹ از ۱۰۰ خط مالِ یک گرداننده، ۴۵ تا در یک محدودهٔ /24

پارامترِ بی‌اثر یعنی چیزی که هیچ کلاینتی نمی‌فرستد: `host` و `path` روی TCPِ ساده،
SNIِ بدونِ TLS، `fp` (قیافهٔ کلاینت)، `raw` به‌جای `tcp`، `scy`ِ vmess (سرور هر مقداری
را می‌پذیرد)، `ed` و `#…` در مسیر، تبلیغِ درونِ نام.

سه پرسش، سه تابع:

  connection_key   همان اتصال؟  برای `all heavy light`، که آزموده نشده‌اند: فقط خطی
                   کنار می‌رود که **هیچ** تفاوتِ مؤثری ندارد. هر تردیدی ⇒ جدا می‌ماند.
  one_per_server   همان سرور؟   برای دسته‌های آزموده: هر نشانی:پورت یک خط. نامی که به
                   یک IP می‌رسد با همان IP یکی است.
  operator / network   همان گرداننده یا همان محدوده؟   برای تنوعِ `top100.txt`.

Cloudflare استثنا است: IPِ لبه سرور نیست؛ پشتِ یک `104.17.x.x:443` هزاران سرور
هست (از رویِ Host/SNI) و یک سرور هم از هزاران لبه پیداست. پس آن‌جا هویت از
«نامِ پشتِ لبه» می‌آید و هر سرور تا `MAX_EDGES` لبه نگه می‌دارد، چون از ایران همهٔ
لبه‌ها یکسان باز نیستند.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import sys
import urllib.parse
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import converters  # noqa: E402
import core  # noqa: E402

#: محدوده‌های لبهٔ Cloudflare: https://www.cloudflare.com/ips-v4 و ips-v6
#: (خوانده‌شده در ۲۰۲۶-۱۲-۲۴). کهنه‌شدنش زیانِ کوچکی دارد: لبهٔ تازه مثلِ یک سرورِ
#: معمولی شمرده می‌شود.
CLOUDFLARE = tuple(ipaddress.ip_network(n) for n in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22",
    "141.101.64.0/18", "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20",
    "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
    "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32",
    "2405:8100::/32", "2a06:98c0::/29", "2c0f:f248::/32"))

#: چند لبهٔ Cloudflare از یک سرور منتشر شود. در `verified/` یک سرور با ۲۴ لبه آمده بود.
MAX_EDGES = 3

_NETS = {"": "tcp", "tcp": "tcp", "raw": "tcp", "none": "tcp", "websocket": "ws",
         "gun": "grpc", "splithttp": "xhttp"}
#: transportهایی که یک نامِ وب (Host یا SNI) می‌فرستند و پس از CDN رد می‌شوند.
_WEB = frozenset({"ws", "httpupgrade", "xhttp", "grpc", "h2", "http"})
_INSECURE = ("insecure", "allowinsecure", "allow_insecure", "skip-cert-verify", "skipcertverify")
_TRUE = frozenset({"1", "true", "yes", "on"})


class Server(NamedTuple):
    place: Tuple[Any, ...]        #: آنچه نباید دو بار بیاید
    backend: Optional[str]        #: نامِ سرورِ پشتِ لبهٔ Cloudflare، اگر لبه است
    address: str                  #: نشانیِ نوشته‌شده در خط (بی کروشه، کوچک)
    port: int
    operator: str                 #: امضای رمز/شناسه: یک گرداننده روی همهٔ سرورهایش یکی دارد
    network: str                  #: ‎/24‎، ‎/48‎ یا دامنهٔ بالادست


def _ip(host: str) -> Optional[Any]:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def is_edge(host: str) -> bool:
    ip = _ip(host)
    return ip is not None and any(ip.version == n.version and ip in n for n in CLOUDFLARE)


def params(line: str) -> Dict[str, str]:
    """پارامترهای خامِ لینک با کلیدِ کوچک (JSONِ vmess یا queryِ بقیه)."""
    if line.startswith("vmess://"):
        obj = converters._b64_json(line[8:].split("#", 1)[0])
        return {str(k).lower(): "" if v is None else str(v) for k, v in (obj or {}).items()}
    try:
        query = urllib.parse.urlsplit(line.split("#", 1)[0]).query
    except ValueError:
        return {}
    return {k.strip().lower(): v[0] for k, v in urllib.parse.parse_qs(query).items()}


def is_insecure(raw: Dict[str, str]) -> bool:
    """خودِ لینک می‌گوید گواهیِ سرور را بررسی نکن؟"""
    return any(raw.get(k, "").strip().lower() in _TRUE for k in _INSECURE)


def _host_of(p: Dict[str, Any]) -> str:
    return str(p.get("server") or "").strip().strip("[]").rstrip(".").lower()


def connection_key(line: str) -> Optional[str]:
    """
    هرچه از این خط واقعاً روی سیم می‌رود؛ `None` اگر خط تجزیه نشود.

    دو خط با کلیدِ یکسان در Xray، sing-box و mihomo **همان** اتصال را می‌سازند.
    هر پارامتری که حتی شاید اثر داشته باشد (alpn، extra، fragment، insecure) در کلید
    می‌ماند.
    """
    p = converters.parse_proxy(line)
    if not p or not _host_of(p) or not p.get("port"):
        return None
    kind, host, raw = p["type"], _host_of(p), params(line)
    key: List[Any] = [kind, host, p.get("port")]
    if kind == "shadowsocks":
        key += [p["cipher"], p["password"], p.get("plugin")]
        return json.dumps(key, sort_keys=True, default=str)
    if kind == "shadowsocksr":
        key += [p[k] for k in ("cipher", "password", "obfs", "protocol", "obfs_param",
                               "protocol_param")]
        return json.dumps(key, default=str)
    if kind in ("hysteria2", "tuic"):
        key += [p.get("uuid"), p.get("password"), (p.get("sni") or host).lower(),
                p.get("obfs"), p.get("obfs_password"), bool(p.get("insecure")), p.get("alpn"),
                p.get("congestion_control"), p.get("udp_relay_mode"),
                raw.get("mport") or raw.get("ports"), raw.get("pinsha256")]
        return json.dumps(key, default=str)

    net = _NETS.get(p.get("network") or "", p.get("network"))
    web_host = (p.get("host_header") or p.get("sni") or host).lower()
    path, query, _ = converters._web_path(raw.get("path"))
    path = "/" + path.lstrip("/")
    if p.get("http_header"):
        transport: List[Any] = ["http-header", p.get("http_hosts"), path, query]
    elif net == "tcp":
        transport = []
    elif net in ("ws", "httpupgrade"):
        transport = [net, web_host, path, query]
    elif net == "grpc":
        transport = [net, converters._grpc_service(p), raw.get("authority"), raw.get("mode")]
    elif net == "xhttp":
        transport = [net, web_host, path, query, raw.get("mode"), raw.get("extra")]
    else:                                     # kcp، quic، h2 و هر ناشناخته: خام بماند
        transport = [net, raw.get("host"), raw.get("path"), raw.get("type"),
                     raw.get("headertype"), raw.get("seed"), raw.get("key")]
    security: List[Any] = []
    if p.get("reality"):
        security = ["reality", (p.get("sni") or "").lower(), raw.get("pbk"), raw.get("sid"),
                    raw.get("pqv")]
    elif p.get("tls"):
        # alpn روی WebSocket بی‌اثر است: هر سه کلاینت همان http/1.1 را می‌فرستند.
        alpn = "" if net in ("ws", "httpupgrade") else raw.get("alpn")
        security = ["tls", (p.get("sni") or host).lower(), alpn, is_insecure(raw),
                    raw.get("ech"), raw.get("pcs"), raw.get("vcn")]
    key += [(p["uuid"].lower() if p.get("uuid") else p.get("password")), transport, security,
            raw.get("flow"), p.get("encryption"), raw.get("fm")]
    return json.dumps([k if k not in (None, "") else 0 for k in key], default=str)


def tidiness(line: str) -> Tuple[Any, ...]:
    """
    از میانِ چند خطِ یک سرور کدام بماند (کوچک‌تر بهتر). تابعِ خودِ خط است نه تأخیر،
    وگرنه نمایندهٔ سرور در هر دور عوض می‌شد و دفترهای کشورِ گوگل و Meta آن را
    کانفیگِ تازه می‌دیدند.
    """
    p = converters.parse_proxy(line) or {}
    raw = params(line)
    core_part = line.split("#", 1)[0]
    return (
        bool(p) and converters._to_clash_proxy(dict(p)) is None,
        bool(p) and converters._to_singbox_outbound(dict(p)) is None,
        is_insecure(raw),
        p.get("alterId", 0) != 0,
        p.get("cipher") in ("none", "zero") if p.get("type") == "vmess" else False,
        any("telegram" in v.lower() or "@" in v or "#" in v for v in raw.values()
            if v != raw.get("ps")),
        len(core_part), core_part)


def _domain(host: str) -> str:
    """`nl7.shop.example.ir` ⇒ `shop.example.ir`. نه دو برچسبِ آخر: `workers.dev` هزاران مالک دارد."""
    parts = host.split(".")
    return ".".join(parts[1:]) if len(parts) > 2 else host


def network_of(host: str) -> str:
    ip = _ip(host)
    if ip is None:
        return _domain(host)
    return str(ipaddress.ip_network(f"{ip}/{24 if ip.version == 4 else 48}", strict=False))


def describe(line: str, addrs: Optional[Dict[str, Sequence[str]]] = None) -> Optional[Server]:
    """
    هویتِ یک خط. `addrs` نتیجهٔ DNSِ L2 است (`reachability.resolve_hosts`): نامی که
    دقیقاً **یک** IP دارد با همان IP یکی شمرده می‌شود. نامِ چندIPی خودش می‌ماند.
    """
    p = converters.parse_proxy(line)
    if not p:
        return None
    host, port = _host_of(p), int(p.get("port") or 0)
    if not host or not port:
        return None
    known = tuple((addrs or {}).get(host) or ())
    where = known[0] if len(known) == 1 else host
    ip = _ip(where)
    where = str(ip) if ip is not None else where

    secret = str(p.get("uuid") or p.get("password") or "")
    operator = hashlib.sha256(f"{p['type']}:{secret}".encode("utf-8")).hexdigest()[:12]
    backend = None
    net = _NETS.get(p.get("network") or "", p.get("network"))
    if net in _WEB and is_edge(where):
        # فقط نام: شش UUID یا سه مسیر روی یک نام، کاربرها و ورودی‌های یک سرورند.
        backend = (p.get("host") or p.get("sni") or host).lower()
    place: Tuple[Any, ...] = (where, port) if backend is None else (where, port, backend)
    return Server(place, backend, host, port, operator, network_of(where))


def one_per_server(lines: Iterable[str], addrs: Optional[Dict[str, Sequence[str]]] = None,
                   prefer: Optional[Callable[[str], Any]] = None) -> List[str]:
    """
    از هر سرور یک خط (از هر سرورِ پشتِ Cloudflare تا `MAX_EDGES` لبه)، به ترتیبِ
    ورودی. `prefer` پیش از `tidiness` تصمیم می‌گیرد (کوچک‌تر بهتر). خطی که تجزیه
    نشود دست‌نخورده می‌ماند.
    """
    lines = list(lines)
    seen: Dict[str, Optional[Server]] = {ln: describe(ln, addrs) for ln in lines}
    order = sorted(dict.fromkeys(lines),
                   key=lambda ln: ((prefer(ln),) if prefer else (), tidiness(ln)))
    places: set = set()
    edges: Dict[str, int] = {}
    keep: set = set()
    for ln in order:
        me = seen[ln]
        if me is not None:
            if me.place in places:
                continue
            if me.backend is not None:
                if edges.get(me.backend, 0) >= MAX_EDGES:
                    continue
                edges[me.backend] = edges.get(me.backend, 0) + 1
            places.add(me.place)
        keep.add(ln)
    out: List[str] = []
    for ln in lines:
        if ln in keep:
            out.append(ln)
            keep.discard(ln)
    return out


def spread(lines: Sequence[str], servers: Dict[str, Optional[Server]], count: int) -> List[str]:
    """
    `count` خط با بیشترین تنوع، بی‌آنکه ترتیبِ کیفیت به هم بخورد: نخست بهترینِ هر
    گرداننده، بعد دومینِ هر کدام، و …؛ یک محدودهٔ نشانی یا یک ماشین هم همین‌طور.
    نشانی:پورت هرگز دو بار نمی‌آید، حتی اگر پشتِ یک لبه دو سرورِ متفاوت باشند.

    چرا نه سقفِ ثابت: با سقف، یا فهرست پر نمی‌شد یا سقف باید با هر تغییرِ منبع‌ها
    عوض می‌شد. این‌جا اگر فقط یک گرداننده باشد، همهٔ ۱۰۰ جا مالِ اوست.
    """
    turn: Dict[Tuple[str, str], int] = {}
    ranked: List[Tuple[int, int, str]] = []
    shown: set = set()
    for pos, ln in enumerate(lines):
        me = servers.get(ln)
        if me is None:
            ranked.append((0, pos, ln))
            continue
        if (me.address, me.port) in shown:
            continue
        shown.add((me.address, me.port))
        groups = (("operator", me.operator), ("network", me.network),
                  ("machine", str(me.place[0]) if me.backend is None else me.backend))
        nth = max(turn.get(g, 0) for g in groups)
        for g in groups:
            turn[g] = turn.get(g, 0) + 1
        ranked.append((nth, pos, ln))
    return [ln for _, _, ln in sorted(ranked)[:count]]
