# -*- coding: utf-8 -*-
"""
test_pipeline.py — تست‌های واحد برای خط‌لولهٔ تجمیع.

چرا این فایل وجود دارد
──────────────────────
هر باگی که در این پروژه پیدا شد یک ویژگیِ مشترک داشت: **خاموش** بود. خروجی
تولید می‌شد، فایل حجم داشت، هیچ خطایی چاپ نمی‌شد — ولی کلاینت آن را رد می‌کرد
یا کانفیگ هرگز وصل نمی‌شد. تنها راهِ جلوگیری از بازگشتِ چنین باگ‌هایی، تثبیتِ
هر قاعده در یک تستِ اجراییِ خودکار است.

هر تست به یک باگِ واقعیِ کشف‌شده گره خورده و شمارهٔ آن ذکر شده است.

اجرا:
    python -m pytest scripts/test_pipeline.py -q
    python scripts/test_pipeline.py          # بدون pytest هم کار می‌کند
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import threading
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml  # noqa: E402

import converters  # noqa: E402
import core  # noqa: E402
import filters  # noqa: E402
import reachability  # noqa: E402
import realtest  # noqa: E402
import pipeline  # noqa: E402
import validate  # noqa: E402
import sources  # noqa: E402
import state  # noqa: E402
import aggregate  # noqa: E402
import countries  # noqa: E402
import geo  # noqa: E402


# ──────────────────────────────────────────────────────────────────────────────
# پاک‌سازیِ پوشه‌های موقتِ خودِ سوئیت (F-6)
# ──────────────────────────────────────────────────────────────────────────────
# نقصِ سنجیده‌شده: از ۱۷ فراخوانیِ `mkdtemp`/`mkstemp` در همین فایل، ۱۳ مورد
# هیچ پاک‌سازی‌ای نداشتند. اندازه‌گیریِ واقعی با `TMPDIR` اختصاصی، پس از یک
# اجرای کاملِ سوئیت (۳۷۶/۳۷۶ سبز):
#
#     ۱۹ پوشه، ۱۸۳٬۰۹۲ بایت (۱۷۸.۸ کیلوبایت) جا مانده
#
# و حساب دقیقاً سر می‌رسد: ۱۳ محلِ نشتی ⇄ ۱۹ پوشهٔ مشاهده‌شده، بدون هیچ
# موردِ توضیح‌داده‌نشده در هیچ طرف. چهار محلی که پاک‌سازی دارند
# (`fakexk_`، `f3_owned_`، `f3_empty_` و `mkstemp`ِ خطِ ۱۰۰۷۳) در فهرستِ نشت
# **نیستند** و همین، صحتِ اندازه‌گیری را متقابلاً تأیید می‌کند.
#
# چرا این یک نقصِ واقعی است و نه سلیقه: سوئیت در CI و روی ماشینِ توسعه‌دهنده
# ده‌ها بار در روز اجرا می‌شود و `/tmp` در این سندباکس یک tmpfsِ ۴۹۳ مگابایتی
# است — یعنی نشت به **رَم** است، نه به دیسک. هر اجرا ۱۷۸.۸ کیلوبایت و ۱۹
# پوشه اضافه می‌کند و هیچ‌کس پاکش نمی‌کند.
#
# چرا `finally`ِ محلی کافی **نیست** (دو قیدِ واقعیِ کد):
#   ۱. `_fresh_outdir` پوشه را **برمی‌گرداند**؛ عمرِ پوشه از عمرِ تابع
#      بیشتر است، پس پاک‌سازیِ درون‌تابعی معنا ندارد.
#   ۲. `_f3_fake_xray_knife` و `_f3_input_file` نتیجه را **کش** می‌کنند تا
#      بین تست‌ها بازاستفاده شود؛ پاک‌کردنشان در پایانِ تستِ اول، تستِ بعدی
#      را می‌شکند.
# پس مرزِ درستِ پاک‌سازی «پایانِ فرآیند» است، نه «پایانِ تابع» — همان درسی
# که در F-12 گرفتیم: مرزِ پاک‌سازی را جایی بگذار که مالکیت تمام می‌شود.
#
# چرا `TemporaryDirectory` جای این کار را نمی‌گیرد: آن یک context manager
# است و برای همان دو موردِ بالا (بازگشتی و کش‌شده) قابلِ استفاده نیست؛
# بازنویسیِ ۱۳ محل به سبکِ `with` ساختارِ تست‌ها را عوض می‌کند و ریسکِ
# رگرسیون می‌سازد. این کمکی، همان `mkdtemp` را نگه می‌دارد و فقط ثبتش می‌کند.

def _tmpdir(prefix: str = "tp_") -> str:
    """یک پوشهٔ موقت بساز و برای پاک‌سازیِ خودکار در پایانِ فرآیند ثبتش کن.

    جانشینِ مستقیمِ `tempfile.mkdtemp(prefix=...)` است: همان امضا، همان
    مقدارِ بازگشتی (مسیرِ پوشه). تنها تفاوت این است که مسیر در یک فهرستِ
    ماژولی ثبت می‌شود و یک قلابِ `atexit` در پایانِ فرآیند همه را
    `rmtree` می‌کند.

    نکاتِ طراحی:
      • `ignore_errors=True` عمدی است: پاک‌سازیِ پایانِ کار هرگز نباید
        باعثِ خطا یا تغییرِ کدِ خروجِ سوئیت شود. اگر تستی خودش پوشه را
        پاک کرده باشد، دوباره‌پاک‌کردن باید بی‌صدا رد شود.
      • ثبت **پیش از** بازگشت انجام می‌شود تا حتی اگر فراخوان بلافاصله
        استثنا بدهد، پوشه فراموش نشود.
      • `atexit` فقط یک بار ثبت می‌شود (نگهبانِ `_TMP_HOOKED`)، وگرنه هر
        فراخوانی یک قلابِ تکراری اضافه می‌کرد.
      • این تابع **فقط برای خودِ تست‌ها** است؛ هیچ کدِ محصولی آن را
        صدا نمی‌زند.
    """
    import atexit
    import tempfile

    global _TMP_HOOKED
    path = tempfile.mkdtemp(prefix=prefix)
    _TMP_DIRS.append(path)
    if not _TMP_HOOKED:
        atexit.register(_tmpdir_cleanup)
        _TMP_HOOKED = True
    return path


def _tmpdir_cleanup() -> int:
    """همهٔ پوشه‌های ثبت‌شده را پاک کن و تعدادِ پاک‌شده‌ها را برگردان.

    عددِ بازگشتی برای تست‌پذیریِ خودِ این سازوکار است: بدونِ آن، تنها راهِ
    آزمودنِ پاک‌سازی، اجرای یک فرآیندِ کامل و شمردنِ `TMPDIR` بود.
    """
    import shutil

    removed = 0
    while _TMP_DIRS:
        path = _TMP_DIRS.pop()
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
            removed += 1
    return removed


_TMP_DIRS: list = []
_TMP_HOOKED = False


# ──────────────────────────────────────────────────────────────────────────────
# P0-1 — لیستِ سفیدِ رمزهای shadowsocks و طولِ کلیدِ SS-2022
# ──────────────────────────────────────────────────────────────────────────────

def test_ss_cipher_whitelist_rejects_uuid_as_cipher():
    """باگِ واقعی: یک UUID به‌جای نامِ رمز می‌آمد و mihomo کلِ فایل را رد می‌کرد.

    پیام: `unknown method: 0fb53a60-2372-412a-a693-5157b58ecc94`
    """
    assert converters._sanitize_ss("0fb53a60-2372-412a-a693-5157b58ecc94", "pw") is None
    assert converters._sanitize_ss("aes-256-gcm", "pw") == ("aes-256-gcm", "pw")
    assert converters._sanitize_ss("CHACHA20-IETF-POLY1305", "pw") is not None
    assert converters._sanitize_ss("", "pw") is None


def test_ss2022_key_length_must_match_exactly():
    """SS-2022 کلیدِ base64 با طولِ بایتیِ دقیق می‌خواهد؛ وگرنه کلاینت خطا می‌دهد."""
    import base64
    ok16 = base64.b64encode(b"A" * 16).decode()
    ok32 = base64.b64encode(b"A" * 32).decode()

    assert converters._sanitize_ss("2022-blake3-aes-128-gcm", ok16) is not None
    assert converters._sanitize_ss("2022-blake3-aes-256-gcm", ok32) is not None
    # طولِ اشتباه → حذف
    assert converters._sanitize_ss("2022-blake3-aes-128-gcm", ok32) is None
    assert converters._sanitize_ss("2022-blake3-aes-256-gcm", ok16) is None
    # کلیدِ غیر-base64 → حذف
    assert converters._sanitize_ss("2022-blake3-aes-256-gcm", "not-base64!!") is None
    # چند-کاربره «PSK:PSK» باید پذیرفته شود
    assert converters._sanitize_ss("2022-blake3-aes-256-gcm", f"{ok32}:{ok32}") is not None


# ──────────────────────────────────────────────────────────────────────────────
# P0-2 / BONUS — اعتبارسنجیِ REALITY و flow
# ──────────────────────────────────────────────────────────────────────────────

def test_reality_short_id_must_be_even_length_hex():
    """باگِ واقعی: `sid=cfe08c23a85f24@GEMINI_PROXIES³` → mihomo: invalid REALITY short ID."""
    assert converters._sanitize_short_id("cfe08c23a85f24") == "cfe08c23a85f24"
    assert converters._sanitize_short_id("") == ""                 # خالی مجاز است
    assert converters._sanitize_short_id("abc") is None            # طولِ فرد
    assert converters._sanitize_short_id("zz") is None             # غیر-hex
    assert converters._sanitize_short_id("a" * 18) is None         # بیش از ۱۶
    assert converters._sanitize_short_id("cfe08c23a85f24@GEMINI") is None


def test_reality_public_key_must_be_32_bytes_base64url():
    good = "XF21CCK2RAaefcs24Vtp3UwgFQX_xkC9ANNOcfJ_c2w"   # ۴۳ کاراکتر
    assert converters._sanitize_pbk(good) == good
    assert converters._sanitize_pbk("tooshort") is None
    assert converters._sanitize_pbk("") is None


def test_flow_whitelist_strips_udp443_suffix():
    """باگِ واقعی: sing-box با `unsupported flow: xtls-rprx-vision-udp443` می‌مرد."""
    assert converters._sanitize_flow("xtls-rprx-vision-udp443") == "xtls-rprx-vision"
    assert converters._sanitize_flow("xtls-rprx-vision") == "xtls-rprx-vision"
    assert converters._sanitize_flow("xtls-rprx-direct") == ""     # ناشناخته → حذف
    assert converters._sanitize_flow("") == ""


def test_utls_is_always_emitted_for_reality():
    """sing-box بدون uTLS برای reality هارد-فِیل می‌کند: «uTLS is required by reality client»."""
    p = {"reality": True, "pbk": "XF21CCK2RAaefcs24Vtp3UwgFQX_xkC9ANNOcfJ_c2w",
         "sid": "9e63", "sni": "example.com", "server": "1.2.3.4", "fp": ""}
    tls = converters._singbox_tls(p)
    assert tls["reality"]["enabled"] is True
    # اگر کانفیگ هیچ fp نداشته باشد، باز هم باید uTLS داشته باشد
    assert tls["utls"]["enabled"] is True
    assert tls["utls"]["fingerprint"] == converters.DEFAULT_UTLS_FINGERPRINT
    # اثرانگشتِ نامعتبر هم باید به مقدارِ پیش‌فرضِ معتبر برگردد
    p["fp"] = "totally-bogus"
    assert converters._singbox_tls(p)["utls"]["fingerprint"] in converters.UTLS_FINGERPRINTS
    # و برای کانفیگِ غیر-reality نباید uTLS ِ الکی درج شود
    plain = converters._singbox_tls({"sni": "a.com", "server": "1.2.3.4", "fp": ""})
    assert "reality" not in plain and "utls" not in plain


def test_reality_with_broken_keys_is_dropped_not_emitted():
    """مقادیرِ خرابِ REALITY باید باعثِ حذفِ کانفیگ شوند، نه درجِ ناقص."""
    assert converters._reality_params({"reality": True, "pbk": "short", "sid": ""}) is None
    assert converters._reality_params(
        {"reality": True,
         "pbk": "XF21CCK2RAaefcs24Vtp3UwgFQX_xkC9ANNOcfJ_c2w",
         "sid": "cfe08c23a85f24@GEMINI"}) is None
    # غیر-reality هم None می‌دهد (ولی به معنای «بی‌خیالِ reality»)
    assert converters._reality_params({"pbk": "x", "sid": "aa"}) is None


# ──────────────────────────────────────────────────────────────────────────────
# P0-3 — از دست رفتنِ خاموشِ برند
# ──────────────────────────────────────────────────────────────────────────────

def test_brand_remark_strips_fragment_before_base64_decode():
    """باگِ واقعی: در vmess، `#fragment` داخلِ رشتهٔ base64 حساب می‌شد و decode
    شکست می‌خورد، پس برندینگ **بی‌صدا** انجام نمی‌شد."""
    import base64
    payload = {"v": "2", "ps": "original-name", "add": "1.2.3.4", "port": "443",
               "id": "11111111-1111-1111-1111-111111111111", "aid": "0",
               "net": "ws", "tls": "tls"}
    raw = base64.b64encode(json.dumps(payload).encode()).decode()
    line = f"vmess://{raw}#some-fragment"

    branded = core.brand_remark(line, 7)
    decoded = json.loads(base64.b64decode(
        branded[8:].split("#")[0] + "=" * (-len(branded[8:].split("#")[0]) % 4)))
    assert "@Raydikalx" in decoded["ps"], f"برند درج نشد: {decoded['ps']!r}"

    # ★ این assert عوض شد و دلیلش یک اندازه‌گیری است:
    #   قبلاً انتظار `| 7` بود، یعنی شمارندهٔ **موقعیتی**. آن شمارنده حذف شد
    #   چون هر بار که یک کانفیگ به ابتدای لیست اضافه می‌شد، remarkِ همهٔ
    #   خطوطِ بعدی جابه‌جا می‌شد و delta compressionِ گیت بی‌اثر می‌شد.
    #   حالا برچسب از خودِ محتوا مشتق است، پس idx نباید در خروجی دیده شود.
    assert decoded["ps"].endswith(core.stable_label(line)), \
        f"remark must end with the content-derived tag, got {decoded['ps']!r}"
    assert not decoded["ps"].endswith("| 7"), \
        "the positional index leaked back into the remark"

    # و همین موضوع برای vmess هم باید idempotent باشد: برندینگِ دوباره روی
    # خروجیِ برندشده نباید چیزی را عوض کند (منابعِ این حوزه خروجیِ ما را
    # بازنشر می‌کنند، پس این حالت واقعاً پیش می‌آید).
    assert core.brand_remark(branded) == branded, \
        "brand_remark is not idempotent for vmess"


def test_plain_uri_vmess_is_branded_not_passed_through():
    """باگِ واقعیِ کشف‌شده در بازبینیِ خروجیِ زنده.

    فرضِ نادرست در دو تابع این بود که «vmess بودن ⇒ base64+JSON بودن». بعضی
    منابع vmess را در قالبِ استانداردِ URI می‌دهند، درست مثلِ vless:

        vmess://<uuid>@91.107.139.186:51459?encryption=auto&type=tcp#…

    پیامدش دو مرحله‌ای بود: `endpoint_of` رشتهٔ تهی برمی‌گرداند و بعد
    `brand_remark` در `except` همان خطِ خام را پس می‌داد. پس کانفیگ *برندنخورده*
    منتشر می‌شد و ریمارکِ بالادست — که اتفاقاً تبلیغِ کانالِ رقیب بود — در
    خروجیِ ما می‌نشست. مصداقِ واقعی در فایلِ منتشرشده: «📯1@oneclickvpnkeys».

    این آزمون هر سه ادعا را می‌پاید: مقصد پیدا شود، برند درج شود، و نامِ رقیب
    بیرون برود.
    """
    line = ("vmess://500cdc83-b189-4d79-b06b-139c7972a57f@91.107.139.186:51459"
            "?encryption=auto&security=none&type=tcp#%F0%9F%93%AF1%40oneclickvpnkeys")

    assert core.endpoint_of(line) == "91.107.139.186", (
        f"a plain-URI vmess must still yield its host, got {core.endpoint_of(line)!r}"
    )

    branded = core.brand_remark(line, 1)
    assert "#" in branded, branded
    remark = urllib.parse.unquote(branded.split("#", 1)[1])
    assert "@Raydikalx" in remark, f"برند درج نشد: {remark!r}"
    assert "oneclickvpnkeys" not in branded, (
        f"a competitor's channel must not survive branding: {remark!r}"
    )
    # و بدنهٔ فنی باید دست‌نخورده بماند، وگرنه کانفیگ از کار می‌افتد
    assert branded.split("#")[0] == line.split("#")[0], "technical body must not change"

    # این مسیر هم باید idempotent باشد
    assert core.brand_remark(branded) == branded, \
        "brand_remark is not idempotent for plain-URI vmess"


# ──────────────────────────────────────────────────────────────────────────────
# P0-4 — از دست رفتنِ خاموشِ transport
# ──────────────────────────────────────────────────────────────────────────────

def test_clash_network_maps_aliases_and_never_invents_names():
    """mihomo برای networkِ ناشناخته **بی‌صدا** به TCP برمی‌گردد؛ یعنی کانفیگ
    معتبر به نظر می‌رسد ولی هرگز وصل نمی‌شود. پس نگاشت باید صریح باشد."""
    assert converters._clash_network("websocket") == "ws"
    assert converters._clash_network("httpupgrade") == "ws"   # ws + v2ray-http-upgrade
    assert converters._clash_network("gun") == "grpc"
    assert converters._clash_network("splithttp") == "xhttp"
    assert converters._clash_network("raw") == "tcp"
    assert converters._clash_network("") == "tcp"
    assert converters._clash_network("totallybogus") == "tcp"


def test_httpupgrade_becomes_ws_with_upgrade_flag():
    """در mihomo، httpupgrade یک network نیست: ws است + `v2ray-http-upgrade: true`."""
    out: dict = {}
    converters._clash_transport_opts(
        {"network": "httpupgrade", "path": "/x", "host": "h.com"}, out)
    assert out["network"] == "ws"
    assert out["ws-opts"]["v2ray-http-upgrade"] is True
    assert out["ws-opts"]["path"] == "/x"
    # و ws معمولی نباید این پرچم را بگیرد
    out2: dict = {}
    converters._clash_transport_opts({"network": "ws", "path": "/x"}, out2)
    assert "v2ray-http-upgrade" not in out2["ws-opts"]


def test_xhttp_opts_are_emitted_for_clash():
    out: dict = {}
    converters._clash_transport_opts(
        {"network": "xhttp", "path": "/p", "host": "h.com", "mode": "packet-up"}, out)
    assert out["network"] == "xhttp"
    assert out["xhttp-opts"]["path"] == "/p"
    assert out["xhttp-opts"]["mode"] == "packet-up"


def test_grpc_service_name_falls_back_to_path():
    """برخی منابع serviceName را در path می‌گذارند؛ نباید گم شود."""
    out: dict = {}
    converters._clash_transport_opts({"network": "grpc", "path": "/mysvc"}, out)
    assert out["grpc-opts"]["grpc-service-name"] == "mysvc"
    out2: dict = {}
    converters._clash_transport_opts(
        {"network": "gun", "servicename": "explicit", "path": "/ignored"}, out2)
    assert out2["network"] == "grpc"
    assert out2["grpc-opts"]["grpc-service-name"] == "explicit"


def test_singbox_drops_transports_it_cannot_express():
    """sing-box 1.13 اصلاً transportِ xhttp ندارد. تنزل‌دادن به TCP یعنی دادنِ
    کانفیگی که هرگز وصل نمی‌شود؛ پس باید **حذف** شود."""
    assert converters._singbox_transport({"network": "xhttp"}) is False   # حذفِ نود
    assert converters._singbox_transport({"network": "splithttp"}) is False
    assert converters._singbox_transport({"network": "kcp"}) is False
    assert converters._singbox_transport({"network": "tcp"}) is None      # بدون transport
    assert converters._singbox_transport({"network": ""}) is None
    ws = converters._singbox_transport({"network": "ws", "path": "/a", "host": "h"})
    assert ws and ws["type"] == "ws"
    hu = converters._singbox_transport({"network": "httpupgrade", "path": "/a"})
    assert hu and hu["type"] == "httpupgrade"    # sing-box این را جدا دارد
    # هر تایپِ تولیدشده باید در فهرستِ مجازِ sing-box باشد
    for net in ("ws", "websocket", "httpupgrade", "grpc", "gun", "h2", "http", "quic"):
        tr = converters._singbox_transport({"network": net, "path": "/a"})
        assert tr is not False and tr is not None
        assert tr["type"] in converters._SINGBOX_TRANSPORTS, f"{net} → {tr['type']}"


# ──────────────────────────────────────────────────────────────────────────────
# BONUS — ناسازگاریِ YAML 1.1 (PyYAML) با YAML 1.2 (Go/mihomo)
# ──────────────────────────────────────────────────────────────────────────────

def test_ambiguous_scalars_are_quoted_so_go_reads_them_as_strings():
    """باگِ واقعی: `short-id: 9e63` بدون کوتیشن چاپ می‌شد. PyYAML آن را رشته
    می‌داند (YAML 1.1) ولی yaml.v3 در Go عددِ ۹×۱۰⁶³ می‌خواند (YAML 1.2) و
    mihomo کلِ فایل را با «invalid REALITY short ID» رد می‌کرد."""
    ambiguous = ["9e63", "123456", "0x1f", "true", "False", "null", "~",
                 "1.5", "3e2", ".inf", "", "01", "+7", "0o17", ".5", "1e10"]
    dumped = yaml.dump({"v": ambiguous}, Dumper=converters._clash_dumper(),
                       allow_unicode=True, sort_keys=False,
                       default_flow_style=False, width=10 ** 6)
    for item in ambiguous:
        assert f"'{item}'" in dumped, f"{item!r} کوتیشن نشد → Go آن را عدد می‌خواند"
    # رفت‌وبرگشت: همه باید رشته بمانند
    for original, restored in zip(ambiguous, yaml.safe_load(dumped)["v"]):
        assert isinstance(restored, str) and restored == original


def test_plain_strings_are_not_needlessly_quoted():
    """کوتیشنِ بی‌مورد فایل را بزرگ و ناخوانا می‌کند."""
    dumped = yaml.dump({"v": ["chrome", "aes-256-gcm", "example.com"]},
                       Dumper=converters._clash_dumper(), allow_unicode=True,
                       sort_keys=False, default_flow_style=False, width=10 ** 6)
    assert "'chrome'" not in dumped and "chrome" in dumped


# ──────────────────────────────────────────────────────────────────────────────
# سلامتِ سراسریِ سند
# ──────────────────────────────────────────────────────────────────────────────

def test_singbox_document_has_no_deprecated_block_outbound():
    """`block` در sing-box 1.13 منسوخ است؛ جای آن action-based route rules است."""
    doc = json.loads(converters.build_singbox_json([
        "vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443"
        "?type=ws&security=tls&sni=a.com&path=%2F#n1",
    ]))
    assert all(o.get("type") != "block" for o in doc["outbounds"])
    assert doc["route"]["default_domain_resolver"]["server"]
    tags = {o["tag"] for o in doc["outbounds"]}
    assert doc["route"]["final"] in tags
    for o in doc["outbounds"]:
        if o.get("type") in ("selector", "urltest"):
            assert set(o["outbounds"]) <= tags, "ارجاعِ آویزان → sing-box فایل را رد می‌کند"


def test_empty_input_yields_valid_minimal_documents():
    """اگر همهٔ منابع بیفتند، نباید فایلِ نامعتبر تولید شود."""
    doc = json.loads(converters.build_singbox_json([]))
    assert doc["outbounds"], "sing-box سندِ بدون outbound را رد می‌کند"
    y = yaml.safe_load(converters.build_clash_yaml([]))
    assert isinstance(y, dict)


def test_proxy_names_are_unique_in_clash_output():
    """نامِ تکراری باعث رد شدنِ کلِ فایل توسط mihomo می‌شود."""
    line = ("vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443"
            "?type=ws&security=tls&sni=a.com&path=%2F#same")
    y = yaml.safe_load(converters.build_clash_yaml([line, line.replace("1.2.3.4", "5.6.7.8")]))
    names = [p["name"] for p in y["proxies"]]
    assert len(names) == len(set(names))


def test_output_limit_is_high_enough_not_to_discard_configs():
    """سقفِ قبلی ۱۵۰۰ بود و ~۶۵٪ کانفیگ‌ها را بی‌دلیل دور می‌ریخت."""
    assert converters.OUTPUT_PROXY_LIMIT >= 20000


# ──────────────────────────────────────────────────────────────────────────────
# انتشارِ فایلِ توخالی و بایگانیِ بی‌مصرف
# ──────────────────────────────────────────────────────────────────────────────

def _fresh_outdir():
    """یک پوشهٔ خروجیِ موقت با «فایل‌های دورِ قبل» از پیش کاشته‌شده."""
    d = _tmpdir(prefix="aggtest_")
    os.makedirs(os.path.join(d, "archive"), exist_ok=True)
    os.makedirs(os.path.join(d, "protocols"), exist_ok=True)
    return d


def test_duplicates_files_are_never_written_and_stale_ones_are_removed():
    """پوشهٔ archive/ حقِ تولیدِ ‎*_duplicates*‎ ندارد.

    باگِ واقعی: ۱۳.۸۲ مگابایت فایلِ «تکراری‌ها» در هر دور (۹۸ دور در روز)
    بازنویسی می‌شد. اندازه‌های اندازه‌گیری‌شده روی مخزنِ واقعی:
        all_duplicates_base64.txt   4,286,344 B
        heavy_duplicates_base64.txt 3,720,596 B
        all_duplicates.txt          3,214,809 B
        heavy_duplicates.txt        2,790,499 B
        light_duplicates_base64.txt   274,408 B
        light_duplicates.txt          205,857 B
    ارزشِ کاربردی: صفر (نسخهٔ یکتای همین‌ها در all/ منتشر است).
    """
    import aggregate

    d = _fresh_outdir()
    # فایل‌های دورِ قبل را می‌کاریم تا مطمئن شویم «حذف» می‌شوند نه فقط «نوشته نمی‌شوند»
    for stale in ("all_duplicates.txt", "all_duplicates_base64.txt"):
        with open(os.path.join(d, "archive", stale), "w") as f:
            f.write("STALE DATA FROM PREVIOUS ROUND\n")

    r = aggregate.CategoryResult()
    r.broken = ["vmess://brokenexample"]
    r.duplicates = ["vless://dup1", "vless://dup2"]
    aggregate.write_archive(d, "all", r)

    files = set(os.listdir(os.path.join(d, "archive")))
    dup = {f for f in files if "duplicates" in f}
    assert not dup, f"duplicates files must never be published, found: {dup}"
    # فایل broken باید بماند (کوچک و برای عیب‌یابی مفید)
    assert "all_broken.txt" in files
    assert "all_broken_base64.txt" in files


def test_empty_protocol_never_publishes_a_file_and_prunes_both_members():
    """پروتکلِ بدون کانفیگ نباید هیچ فایلی منتشر کند.

    باگِ واقعی روی مخزن: از ۲۸ فایلِ protocols/، ۱۴ فایل توخالی بودند —
    ۷ فایلِ ‎*_base64.txt‎ دقیقاً ۰ بایت و ۷ فایلِ ‎*.txt‎ فقط سرآیند
    (۳۸..۴۲ بایت). فایلِ خالی از نبودِ فایل بدتر است: کلاینتی که آن را
    subscribe کرده لیستش را با «هیچ» جانشین می‌کند.

    ★ این تست هم‌زمان باگِ کوتاه‌مداری را قفل می‌کند: نوشتنِ
      `if _remove_if_exists(txt) or _remove_if_exists(b64)` باعث می‌شد
      وقتی txt حذف شود، فایلِ base64 هرگز حذف نشود. هر دو عضو باید بروند.
    """
    import aggregate

    d = _fresh_outdir()
    pdir = os.path.join(d, "protocols")
    # جفت‌فایلِ دورِ قبل برای پروتکلی که این دور صفر کانفیگ دارد
    with open(os.path.join(pdir, "wireguard.txt"), "w") as f:
        f.write("# @Raydikalx — wireguard — 3 configs\nwireguard://old\n")
    with open(os.path.join(pdir, "wireguard_base64.txt"), "w") as f:
        f.write("d2lyZWd1YXJkOi8vb2xk\n")

    # ورودی هیچ کانفیگِ wireguard ندارد، ولی vless دارد
    counts = aggregate.write_protocols(d, ["vless://x@1.2.3.4:443#a"])

    left = set(os.listdir(pdir))
    assert "wireguard.txt" not in left, "empty protocol txt must be pruned"
    assert "wireguard_base64.txt" not in left, (
        "empty protocol base64 must ALSO be pruned — `or` short-circuits!")
    # هیچ فایلِ صفر-بایتی یا فقط-سرآیند نباید باقی بماند.
    # سنجهٔ درست «اندازهٔ بایت» نیست (فایلِ یک-کانفیگی قانوناً کوچک است)،
    # بلکه «وجودِ حداقل یک خطِ غیرِ سرآیند/غیرِ خالی» است.
    for f in left:
        p = os.path.join(pdir, f)
        assert os.path.getsize(p) > 0, f"{f} is zero bytes"
        with open(p, encoding="utf-8") as fh:
            body = [ln for ln in fh.read().splitlines()
                    if ln.strip() and not ln.startswith("#")]
        assert body, f"{f} has no payload line (header-only/empty)"
    # شمارش‌ها باید همهٔ پروتکل‌ها را داشته باشند (حتی صفرها) — اطلاعات گم نمی‌شود
    assert counts.get("wireguard") == 0
    assert counts.get("vless") == 1


def test_index_only_advertises_urls_whose_files_exist():
    """index.json نباید لینکی را تبلیغ کند که ۴۰۴ می‌دهد.

    دو باگِ واقعی که تست پیدا کرد:
      ۱) هر ۱۴ پروتکلِ PROTOCOL_ORDER بی‌قید در protocol_files فهرست
         می‌شدند، از جمله ۷ موردی که صفر کانفیگ داشتند.
      ۲) کلیدِ archive.light_broken بی‌قید فهرست می‌شد، حتی وقتی دستهٔ
         light هیچ کانفیگِ خرابی نداشت و فایلش نوشته نمی‌شد.
    """
    import aggregate

    results = {}
    for cat in ("all", "heavy", "light"):
        r = aggregate.CategoryResult()
        r.unique = ["vless://x@1.2.3.4:443#a"]
        r.broken = ["vmess://bad"] if cat != "light" else []   # light: صفر خراب
        results[cat] = r

    proto_counts = {"vless": 1, "vmess": 0, "wireguard": 0, "socks": 0}
    idx = aggregate.build_index(results, proto_counts, 1.0)

    # پروتکل‌های صفر نباید لینک داشته باشند
    for p, n in proto_counts.items():
        if n == 0:
            assert p not in idx["protocol_files"], f"{p} has 0 configs but is advertised"
            assert p not in idx.get("protocol_files_base64", {})
        else:
            assert p in idx["protocol_files"]
    # دستهٔ بدونِ کانفیگِ خراب نباید کلیدِ broken داشته باشد
    assert "light_broken" not in idx["archive"]
    assert "all_broken" in idx["archive"]
    # هیچ کلیدِ duplicates در archive نماند
    assert not [k for k in idx["archive"] if "duplicates" in k]
    # شمارشِ کاملِ پروتکل‌ها (شاملِ صفرها) باید حفظ شود
    assert idx["protocols"].get("wireguard") == 0


def test_primary_links_are_raw_not_jsdelivr():
    """هر لینکِ «اصلی» در index.json باید raw باشد، نه jsDelivr.

    چرا این تست وجود دارد (اندازه‌گیریِ زنده، نه حدس):
      raw.githubusercontent →  cache-control: max-age=300      (۵ دقیقه)
      cdn.jsdelivr.net      →  cache-control: s-maxage=43200   (۱۲ ساعت)
    در یک سنجشِ زنده jsDelivr نسخه‌ای ۱۲ساعت‌و‌۴۵دقیقه‌ای سرو می‌کرد
    (۴٬۳۵۳ کانفیگ) و raw نسخهٔ تازه را (۸٬۱۶۸ کانفیگ) — ۵۱ برابرِ بازهٔ
    هدفِ ۱۵ دقیقه‌ای. پیش از این تغییر، ۳۲ لینک از ۳۳ لینکِ index.json به jsDelivr
    اشاره می‌کرد؛ یعنی هدفِ «آپدیتِ هر ۱۵ دقیقه» برای عملاً همهٔ مشترکان
    بی‌اثر بود. این تست جلوی بازگشتِ آن را می‌گیرد.
    """
    import aggregate

    results = {}
    for cat in ("all", "heavy", "light"):
        r = aggregate.CategoryResult()
        r.unique = ["vless://x@1.2.3.4:443#a"]
        r.broken = ["vmess://bad"]
        results[cat] = r
    idx = aggregate.build_index(results, {"vless": 1}, 1.0)

    JSD = "cdn.jsdelivr.net"
    RAW = "raw.githubusercontent.com"

    # ۱) لینک‌های هر دسته: اصلی=raw، آینه=jsdelivr
    for cat in ("all", "heavy", "light"):
        files = idx["categories"][cat]["files"]
        for key in ("configs_txt", "configs_base64", "clash_yaml", "singbox_json"):
            assert RAW in files[key], f"{cat}.{key} is not raw: {files[key]}"
            assert JSD not in files[key], f"{cat}.{key} still points at jsDelivr"
            mk = f"{key}_mirror"
            assert mk in files, f"{cat}.{mk} missing — mirror must stay available"
            assert JSD in files[mk], f"{cat}.{mk} is not the jsDelivr mirror"

    # ۲) پروتکل‌ها و archive و health هم باید raw باشند
    for p, u in idx["protocol_files"].items():
        assert RAW in u and JSD not in u, f"protocol_files[{p}] not raw: {u}"
    for p, u in idx.get("protocol_files_base64", {}).items():
        assert RAW in u and JSD not in u, f"protocol_files_base64[{p}] not raw: {u}"
    for k, u in idx["archive"].items():
        assert RAW in u and JSD not in u, f"archive[{k}] not raw: {u}"
    assert RAW in idx["sources"]["health_url"]
    assert JSD in idx["sources"]["health_url_mirror"]

    # ۳) آینه باید هنوز کشف‌پذیر باشد (نه حذف‌شده)
    assert JSD in idx["mirror_base"]
    assert RAW in idx["primary_base"]
    assert idx["link_policy"]["primary_cache_seconds"] < \
           idx["link_policy"]["mirror_cache_seconds"], \
           "link_policy must state that primary is fresher"

    # ۴) شمارشِ نهایی: اکثریتِ قاطعِ لینک‌ها باید raw باشد
    blob = json.dumps(idx)
    n_raw = blob.count(RAW)
    n_jsd = blob.count(JSD)
    assert n_raw > n_jsd, f"jsDelivr still dominates: raw={n_raw} jsdelivr={n_jsd}"






def test_index_advertises_its_own_url():
    """index.json باید آدرسِ خودش را هم منتشر کند.

    در بازبینیِ «هر فایلِ منتشرشده باید تبلیغ شود»، تنها فایلی که آدرس نداشت
    خودِ index.json بود. مصرف‌کننده‌ای که فقط این سند را دارد باید بتواند
    منبعش را بدون hard-code کردنِ برنچ پیدا کند.
    """
    import aggregate

    r = aggregate.CategoryResult()
    r.unique = ["vless://x@1.2.3.4:443#a"]
    results = {c: r for c in ("all", "heavy", "light")}
    idx = aggregate.build_index(results, {"vless": 1}, 1.0)

    assert "self_url" in idx, "index.json must advertise its own URL"
    assert idx["self_url"].endswith("/index.json"), idx["self_url"]
    assert "raw.githubusercontent.com" in idx["self_url"]
    assert f"/{aggregate.GH_BRANCH}/" in idx["self_url"], \
        "self_url must sit on the configured data branch"
    assert "cdn.jsdelivr.net" in idx["self_url_mirror"]




def test_docs_do_not_advertise_files_the_pipeline_never_writes():
    """مستندات نباید فایلی را تبلیغ کند که خط‌لوله تولید نمی‌کند.

    تولیدِ `archive/*_duplicates*` حذف شد (۱۳.۸۲ MiB در هر دور).
    اگر README همچنان آن را لیست کند، کاربر روی یک ۴۰۴ فرود می‌آید.
    """
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for name in ("README.md", "README_FA.md"):
        txt = open(os.path.join(repo, name), encoding="utf-8").read()
        assert "duplicates.txt" not in txt, \
            f"{name} still advertises *_duplicates.txt, which the pipeline no longer writes"


# ──────────────────────────────────────────────────────────────────────────────
# انتشار روی شاخهٔ پیش‌فرض + قطعیتِ خروجی (rolling squash)
# ──────────────────────────────────────────────────────────────────────────────

def test_publish_branch_is_the_default_branch_and_configurable():
    """خروجی‌ها باید روی شاخهٔ پیش‌فرض (`main`) منتشر شوند.

    ★ این تست عمداً برعکسِ نسخهٔ قبلیِ خودش است و دلیلش اندازه‌گیری است:

    قبلاً خروجی‌ها به یک شاخهٔ orphan به نامِ `data` منتقل شده بودند تا
    تاریخِ گیت باد نکند. آن تصمیم مهندسی درست ولی از نظرِ محصول مخرب بود:

      • هر لینکی که کاربران قبلاً کپی کرده بودند (`.../main/all/configs.txt`)
        با HTTP 404 پاسخ می‌داد ⇒ اشتراکِ کاربرِ قدیمی بی‌صدا خالی می‌شد.
      • بازدیدکنندهٔ صفحهٔ اصلیِ مخزن هیچ فایلِ کانفیگی نمی‌دید. کاربرِ
        معمولی نمی‌داند «branch» چیست تا عوضش کند.
      • بررسیِ مخازنِ موفقِ همین حوزه: هیچ‌کدام خروجی را روی شاخهٔ جدا
        نمی‌گذارند — Epodonios (⭐3166، ۲۴.۷GB روی main)،
        mahdibland (⭐4003، master)، Pawdroid (⭐18420، main).

    مسئلهٔ حجم با «rolling squash» در ورک‌فلو حل شد (شاخه همیشه
    «تاریخِ سورس + دقیقاً یک کامیتِ خروجی» است ⇒ هزینه O(1)).
    پس اینجا الزام می‌کنیم که برنچِ پیش‌فرض `main` باشد، ولی hard-code نباشد.
    """
    import importlib
    import os as _os
    import aggregate

    assert aggregate.GH_BRANCH == "main", \
        f"outputs must be published on the default branch 'main', got {aggregate.GH_BRANCH!r}"
    assert "/main" in aggregate.RAW_BASE, aggregate.RAW_BASE
    assert "@main" in aggregate.CDN_BASE, aggregate.CDN_BASE

    # قابلِ override با env (چهار نام پشتیبانی می‌شود؛ دو تای آخر legacy)
    for var in ("AGG_PUBLISH_BRANCH", "PUBLISH_BRANCH",
                "AGG_DATA_BRANCH", "DATA_BRANCH"):
        saved = {k: _os.environ.get(k) for k in
                 ("AGG_PUBLISH_BRANCH", "PUBLISH_BRANCH",
                  "AGG_DATA_BRANCH", "DATA_BRANCH")}
        try:
            for k in saved:
                _os.environ.pop(k, None)
            _os.environ[var] = "some-other-branch"
            reloaded = importlib.reload(aggregate)
            assert reloaded.GH_BRANCH == "some-other-branch", \
                f"{var} is ignored by aggregate.py"
            assert "/some-other-branch" in reloaded.RAW_BASE
            assert "@some-other-branch" in reloaded.CDN_BASE
        finally:
            for k, v in saved.items():
                if v is None:
                    _os.environ.pop(k, None)
                else:
                    _os.environ[k] = v
            importlib.reload(aggregate)


def test_docs_advertise_the_default_branch_only():
    """هر لینکِ اشتراک در README/README_FA باید روی `main` باشد.

    اگر حتی یک لینکِ `@data` جا بماند، همان لینک بعد از بازنشستنِ شاخهٔ
    `data` یک ۴۰۴ می‌شود. این تست هر دو README را می‌خواند و
    branch-segmentِ هر لینک را می‌سنجد.
    """
    import re

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    pat_raw = re.compile(
        r"https://raw\.githubusercontent\.com/[\w.-]+/[\w.-]+/([\w.-]+)/")
    pat_cdn = re.compile(
        r"https://cdn\.jsdelivr\.net/gh/[\w.-]+/[\w.-]+@([\w.-]+)/")

    checked = 0
    for name in ("README.md", "README_FA.md"):
        path = os.path.join(repo, name)
        assert os.path.exists(path), f"{name} is missing"
        txt = open(path, encoding="utf-8").read()
        for pat in (pat_raw, pat_cdn):
            for m in pat.finditer(txt):
                checked += 1
                assert m.group(1) == "main", \
                    f"{name}: link pinned to branch {m.group(1)!r}: {m.group(0)}"
        # آینه باید ذکر شده باشد ولی «اصلی» نباشد
        n_raw = txt.count("raw.githubusercontent.com")
        n_cdn = txt.count("cdn.jsdelivr.net")
        assert n_raw > n_cdn, \
            f"{name}: jsDelivr still dominates (raw={n_raw} cdn={n_cdn})"
        # هیچ اثری از شاخهٔ data نباید در مستندات بماند
        assert "-why-a-separate-data-branch" not in txt, \
            f"{name}: still contains the obsolete data-branch rationale anchor"

    assert checked >= 10, f"suspiciously few links checked: {checked}"


def test_workflow_publishes_to_the_same_branch_the_links_advertise():
    """شاخه‌ای که ورک‌فلو رویش push می‌کند باید همانی باشد که در لینک‌ها است.

    باگِ واقعیِ کشف‌شده (نسخهٔ قبلی): aggregate.py فقط `AGG_DATA_BRANCH` را
    می‌خواند، ولی ورک‌فلو `DATA_BRANCH` را ست می‌کرد ⇒ اگر مقدار عوض می‌شد،
    ورک‌فلو روی شاخهٔ X منتشر می‌کرد و index.json شاخهٔ Y را تبلیغ می‌کرد:
    ۳۴ لینکِ ۴۰۴ با buildِ سبز.
    این تست هر دو سمت را از خودِ فایلِ ورک‌فلو می‌خواند.
    """
    import importlib
    import aggregate

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    wf = os.path.join(repo, ".github", "workflows", "aggregate.yml")
    assert os.path.exists(wf), "workflow file is missing"
    doc = yaml.safe_load(open(wf, encoding="utf-8"))

    top_env = doc.get("env") or {}
    branch = top_env.get("PUBLISH_BRANCH")
    assert branch, "workflow must define PUBLISH_BRANCH at the top level"
    assert branch == "main", \
        f"outputs must be published on the default branch, got {branch!r}"
    # نامِ قدیمی باید به همان شاخه اشاره کند تا مصرف‌کنندهٔ قدیمی نشکند
    assert top_env.get("DATA_BRANCH") == branch, \
        "legacy DATA_BRANCH must alias PUBLISH_BRANCH"

    job = doc["jobs"][list(doc["jobs"])[0]]

    pushes = [s for s in job["steps"] if "git push" in (s.get("run") or "")]
    assert len(pushes) == 1, \
        f"expected exactly one pushing step, found {len(pushes)}"
    push_run = pushes[0]["run"]
    assert "refs/heads/$PUBLISH_BRANCH" in push_run, \
        "the push must target $PUBLISH_BRANCH, not a literal branch name"

    # ★ کدِ خروجی باید همان PUBLISH_BRANCH را ببیند
    keys = ("AGG_PUBLISH_BRANCH", "PUBLISH_BRANCH", "AGG_DATA_BRANCH", "DATA_BRANCH")
    saved = {k: os.environ.get(k) for k in keys}
    try:
        for k in keys:
            os.environ.pop(k, None)
        os.environ["PUBLISH_BRANCH"] = "branch-from-workflow"
        reloaded = importlib.reload(aggregate)
        assert reloaded.GH_BRANCH == "branch-from-workflow", (
            "aggregate.py ignores PUBLISH_BRANCH — the workflow would publish to "
            f"one branch while index.json advertises {reloaded.GH_BRANCH!r}")
        assert "/branch-from-workflow" in reloaded.RAW_BASE
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        importlib.reload(aggregate)

    assert aggregate.GH_BRANCH == branch, (
        f"workflow publishes to {branch!r} but links point at "
        f"{aggregate.GH_BRANCH!r}")


def test_publish_step_uses_rolling_squash_and_never_orphans_the_source():
    """مرحلهٔ انتشار باید «rolling squash»ِ ایمن باشد، نه force-pushِ خام.

    چرا این تست وجود دارد — با کنترلِ منفیِ اندازه‌گیری‌شده:
      حالا که خروجی روی `main` منتشر می‌شود، همان شاخه‌ای است که کدِ
      انسان‌نوشته رویش زندگی می‌کند. اگر روزی کسی `--force-with-lease` را به
      `--force` ساده تنزل بدهد، کامیتِ مالک **نابود می‌شود**. این را در
      exp/publish_verify.sh به‌صورتِ کنترلِ منفی اجرا کردم: با force-pushِ
      ساده، تعدادِ کامیتِ مالک روی origin به صفر رسید.
      پس این تست آن تنزل را از سطحِ «حادثهٔ تولید» به «شکستِ CI» می‌آورد.
    """
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    wf = os.path.join(repo, ".github", "workflows", "aggregate.yml")
    doc = yaml.safe_load(open(wf, encoding="utf-8"))
    top_env = doc.get("env") or {}
    job = doc["jobs"][list(doc["jobs"])[0]]

    pushes = [s for s in job["steps"] if "git push" in (s.get("run") or "")]
    assert len(pushes) == 1
    run = pushes[0]["run"]

    # ۱) lease الزامی است؛ force ساده ممنوع.
    assert "--force-with-lease=" in run, \
        "publishing to the default branch REQUIRES --force-with-lease"
    import re as _re
    bare_force = [ln for ln in run.split("\n")
                  if "git push" in ln and "--force " in f"{ln} "
                  and "--force-with-lease" not in ln]
    assert not bare_force, \
        f"a bare --force push would destroy owner commits: {bare_force}"

    # ۲) کامیت باید والد داشته باشد (rolling squash)، نه orphan.
    assert "commit-tree" in run, "the step must build the commit with plumbing"
    assert _re.search(r"commit-tree\s+\"?\$TREE\"?\s+-p\s+\"?\$ANCHOR\"?", run), \
        "the output commit must be parented on the source anchor (-p $ANCHOR)"

    # ۳) نشانگرِ خروجی باید تعریف و استفاده شده باشد تا anchor پیدا شود.
    mark = top_env.get("OUT_MARK")
    assert mark, "workflow must define OUT_MARK"
    assert "$OUT_MARK" in run, "the step must mark its own commits with $OUT_MARK"
    assert "grep -v -F \"$OUT_MARK\"" in run, \
        "the anchor search must exclude commits carrying $OUT_MARK"

    # ۳-ب) ★ anchor باید بر اساس «موضوعِ» کامیت (%s) پیدا شود، نه بدنهٔ کامل (%B).
    #
    # این یک تلهٔ واقعی است که در انتشارِ زندهٔ همین مخزن دیده شد، نه یک فرض:
    # کامیتِ سورسِ d5a31d8 خودِ الگوریتم را در بدنه‌اش توضیح می‌دهد و بنابراین
    # رشتهٔ «[auto-output]» در بدنه‌اش وجود دارد. اگر جست‌وجوی anchor روی %B
    # انجام شود، آن کامیتِ سورس اشتباهاً «کامیتِ خروجی» تشخیص داده می‌شود و
    # anchor به عقب می‌لغزد — یعنی کامیت‌های خروجی روی هم انباشته می‌شوند و
    # کلِ خاصیتِ O(1) از بین می‌رود (اندازه‌گیریِ زنده: با %s تعداد ۱، با %B تعداد ۲).
    #
    # پس این assert صرفاً سلیقه نیست؛ ضامنِ درستیِ الگوریتم است.
    for m in _re.finditer(r"git log --format='([^']*)'[^|]*\|\s*grep -v -F \"\$OUT_MARK\"",
                          run, _re.S):
        fmt = m.group(1)
        assert "%B" not in fmt, (
            "anchor detection must not match on the commit BODY (%B): a source "
            "commit that merely *documents* the marker would be misread as an "
            "output commit and the anchor would slide backwards. Use %s."
        )
        assert "%s" in fmt, \
            f"anchor detection must match on the commit subject (%s), got {fmt!r}"

    # ۴) گاردِ رگرسیونِ سورس باید وجود داشته باشد.
    assert "is_output_path" in run, \
        "the step must classify paths and refuse to regress source files"
    # ۴-ب) کلونِ CI عمق ۱ دارد، پس step باید تاریخ را باز کند تا anchor پیدا شود.
    #
    # ⚠️ این شرط قبلاً «وجودِ رشتهٔ deepen» بود. آن مکانیزم عوض شد چون
    # اندازه‌گیری نشان داد `--deepen` نسبی روی کلونی که نوکش force-push شده
    # مبنای مشخصی ندارد و همان مسیرِ «دانلودِ کلِ تاریخ» را باز می‌کند؛ حالا
    # نردبانِ عمقِ **مطلق** (`--depth=N`) استفاده می‌شود که در هر پله کرانمند
    # است. شرط را به خودِ خاصیت گره می‌زنیم، نه به نامِ یک سوییچِ خاص.
    assert _re.search(r"for\s+depth\s+in\s+[\d\s]+;\s*do", run), \
        ("the step must widen a shallow checkout through a bounded depth "
         "ladder, otherwise no anchor is found on a depth=1 checkout")
    assert _re.search(r"git fetch[^\n]*--depth=\"?\$depth\"?", run), \
        "the depth ladder must actually pass its rung to git fetch"

    # ۵) گاردهای fail-closed باید سرِ جایشان باشند.
    for guard in ("refusing to publish", "EMPTY tree", "MUST_EXIST"):
        assert guard in run, f"missing fail-closed guard: {guard}"


def test_every_workflow_fetch_is_bounded_and_time_capped():
    """هر `git fetch` در workflow باید هم عمقِ محدود داشته باشد و هم سقفِ زمانی.

    چرا این تست وجود دارد — با اندازه‌گیریِ واقعی روی همین مخزنِ ۳.۵۵ گیگابایتی،
    نه حدس:

      کلونِ CI (‏actions/checkout) عمق ۱ دارد. مرحلهٔ انتشار خودش force-push
      است، پس کامیتی که checkout روی آن نشسته، به‌محضِ انتشارِ یک اجرای دیگر
      **از دسترس خارج** می‌شود. در آن لحظه تنها «have»ِ کلونِ shallow دیگر جزوِ
      تاریخِ نوکِ جدید نیست، سرور مبنایی برای بستهٔ کوچک ندارد و کلِ تاریخ را
      می‌فرستد. سنجشِ A/B روی همان نوکِ جابه‌جاشده:

        بدون --depth  → Enumerating 149,895 objects، دریافتِ 3.55 GiB،
                        ۹۶ ثانیه شبکه + ۲۱۴ ثانیه حلِ delta = ۳۵۲.۶ ثانیه
        با  --depth=2 → Enumerating       121 objects،            ۲.۸ ثانیه

      و این فقط نظری نیست: اجرای واقعیِ 30521888746 همین مسیر را ۲۷۰ ثانیه
      سوزاند (۹۸.۵٪ از کلِ ۲۷۴ ثانیهٔ آن مرحله).

    و چرا `timeout` **جدا** لازم است: محدودکردنِ عمق حجم را کم می‌کند ولی یک
    عملیاتِ شبکه‌ای همچنان می‌تواند «معلق» بماند. با یک شنوندهٔ بی‌پاسخ اندازه
    گرفتم: نسخهٔ بی‌سقف تا سقفِ بیرونیِ ۹۰ ثانیه معلق ماند (rc=124)، و نسخهٔ
    باسقف در ۴۵ ثانیه خودش fail-closed شد (rc=1) و شاخه دست‌نخورده ماند.
    """
    import re as _re

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    wf = os.path.join(repo, ".github", "workflows", "aggregate.yml")
    doc = yaml.safe_load(open(wf, encoding="utf-8"))
    job = doc["jobs"][list(doc["jobs"])[0]]

    fetches = []           # (step-name, logical command line)
    for step in job["steps"]:
        run = step.get("run") or ""
        # خطوطِ ادامه‌دار (\) را به یک «فرمانِ منطقی» بچسبان، وگرنه سوییچ‌هایی
        # که در خطِ بعدی آمده‌اند دیده نمی‌شوند و تست الکی سبز/سرخ می‌شود.
        logical, buf = [], ""
        for raw in run.split("\n"):
            stripped = raw.strip()
            if stripped.endswith("\\"):
                buf += stripped[:-1].rstrip() + " "
                continue
            logical.append(buf + stripped)
            buf = ""
        if buf:
            logical.append(buf)
        for cmd in logical:
            if _re.search(r"\bgit fetch\b", cmd):
                fetches.append((str(step.get("name", "?")), cmd))

    # ★ ضدِ تستِ توخالی: اگر الگو بشکند و هیچ fetchی پیدا نشود، تست باید
    #   بترکد — نه اینکه بی‌صدا سبز شود.
    assert len(fetches) >= 4, \
        f"the fetch scanner found only {len(fetches)} fetch commands — pattern broken"

    unbounded = [(n, c) for n, c in fetches if not _re.search(r"--depth[= ]", c)]
    assert not unbounded, (
        "every `git fetch` must carry an explicit --depth. Without it, a fetch "
        "into the shallow CI checkout re-downloads the ENTIRE 3.55 GiB history "
        "(measured: 149,895 objects / 352.6s) whenever the remote tip has moved."
        f" Offenders: {unbounded}"
    )

    uncapped = [(n, c) for n, c in fetches
                if not _re.search(r"\btimeout\s+\S+\s+git fetch\b", c)]
    assert not uncapped, (
        "every `git fetch` must be wrapped in `timeout`, because a half-open "
        "connection hangs forever (measured: rc=124 at a 90s outer cap). "
        f"Offenders: {uncapped}"
    )

    # هیچ fetchی نباید زیرِ `set -euo pipefail` کلِ مرحله را بکشد: یا با
    # `if ! …` گرفته می‌شود (و دور را دوباره تلاش می‌کند)، یا `|| true` دارد.
    unguarded = [(n, c) for n, c in fetches
                 if not c.lstrip().startswith("if !") and "|| true" not in c]
    assert not unguarded, (
        "a bare failing/timing-out fetch under `set -euo pipefail` kills the "
        "whole publish step and forfeits the round; guard it with `if ! …` + "
        f"retry, or `|| true`. Offenders: {unguarded}"
    )

    # سقفِ زمانیِ خودِ مرحلهٔ انتشار — قبلاً هیچ سقفی نداشت و تنها سقفِ موجود
    # سقفِ کلِ job بود؛ یعنی یک عملیاتِ گیرکرده می‌توانست مرحلهٔ purge را هم
    # قربانی کند.
    pub = [s for s in job["steps"] if "git push" in (s.get("run") or "")]
    assert len(pub) == 1
    step_cap = pub[0].get("timeout-minutes")
    assert isinstance(step_cap, int) and step_cap > 0, \
        "the publish step MUST declare its own timeout-minutes"
    job_cap = job.get("timeout-minutes")
    assert isinstance(job_cap, int) and step_cap <= job_cap, (
        f"publish step cap ({step_cap}m) must not exceed the job cap ({job_cap}m), "
        "otherwise the step ceiling is decorative"
    )


# ──────────────────────────────────────────────────────────────────────────────
# فاز D — حافظهٔ بین‌دوره‌ای
# ──────────────────────────────────────────────────────────────────────────────

def test_state_memory_never_raises_on_a_corrupt_or_missing_file():
    """حافظهٔ خراب هرگز نباید یک دورِ سالم را بشکند.

    چرا این تست هست: `state.json` در `OUTPUT_PATHS` است و با force-pushِ
    rolling squash منتشر می‌شود. یعنی می‌تواند نیم‌نوشته، از نسخهٔ دیگری از
    schema، یا دست‌کاری‌شده به دستِ خطِ لوله برسد. اگر `load_state` استثنا
    بدهد، خطِ لوله می‌شکند و **هیچ** خروجی‌ای منتشر نمی‌شود — یعنی حافظه‌ای که
    برای بهبودِ دورِ بعد اضافه شد، دورِ فعلی را نابود می‌کند. پس مسیرِ خرابی
    باید fail-open باشد، نه fail-closed.
    """
    d = _tmpdir(prefix="tp_state_")
    p = os.path.join(d, "state.json")

    # ۱) فایل نیست — اولین دور
    st = state.load_state(p)
    assert st["sources"] == {} and st["schema"] == state.SCHEMA, st
    assert st["round"] == 0, st

    bad_inputs = [
        '',                                    # خالی
        '{"schema": 1, "sourc',                # نیم‌نوشته (force-push وسطِ نوشتن)
        'not json at all',                     # کاملاً غیرِ JSON
        '[]',                                  # نوعِ غلط در ریشه
        '{"schema":1,"sources":[]}',           # sources از نوعِ غلط
        '{"schema":99,"sources":{}}',          # schemaِ ناشناس
        '{"schema":1,"sources":{"k":"notadict"}}',
        '{"schema":1,"sources":{"k":{"url":"no-scheme-here"}}}',
        '{"schema":1,"round":-5,"sources":{}}',
    ]
    for raw in bad_inputs:
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(raw)
        st = state.load_state(p)                       # نباید استثنا بدهد
        assert isinstance(st, dict), raw
        assert st["schema"] == state.SCHEMA, raw
        assert isinstance(st["sources"], dict), raw
        assert st["sources"] == {}, (
            f"ورودیِ خرابِ {raw!r} نباید هیچ منبعی تولید کند، ولی "
            f"{len(st['sources'])} تا داد")
        assert st["round"] >= 0, raw


def test_state_history_growth_is_bounded():
    """حجمِ `state.json` نباید با شمارِ دورها رشد کند.

    چرا: انتشار force-push است و هر دور کلِ snapshot را می‌فرستد. فایلی که
    خطی رشد کند، در هزار دور مگابایتی می‌شود و هزینهٔ هر دور را بالا می‌برد —
    همان جنسِ بدهی‌ای که در اصلاحِ FETCH بسته شد.

    سنجیده‌شده: با ۲۱ منبع و ۱۰۰ دور، اوجِ حجم **۱۸.۴۵ KiB** بود و از دورِ ۲۰
    تا ۱۰۰ فقط **۲۹ بایت** (پهنایِ رقم‌ها) رشد کرد.
    """
    d = _tmpdir(prefix="tp_hist_")
    p = os.path.join(d, "state.json")
    urls = sources.all_sources()

    st = state.empty_state()
    sizes = []
    for i in range(60):
        obs = {u: {"tier": "light", "total": 1000 + i, "unique": 7 + i} for u in urls}
        st = state.record_round(st, obs, urls)
        assert state.save_state(st, p) is True
        st = state.load_state(p)
        sizes.append(os.path.getsize(p))

    for key, ent in st["sources"].items():
        assert len(ent["yield"]) <= state.MAX_HISTORY, (
            f"تاریخچهٔ yield به {len(ent['yield'])} رسید ولی سقف "
            f"{state.MAX_HISTORY} است ⇒ کرانِ رشد شکسته")
        assert len(ent["unique"]) <= state.MAX_HISTORY, len(ent["unique"])

    assert max(sizes) <= 64 * 1024, (
        f"state.json به {max(sizes)} بایت رسید؛ بودجه ۶۴ KiB است")
    # از دورِ MAX_HISTORY به بعد باید عملاً ثابت بماند (فقط پهنایِ رقم).
    tail = sizes[state.MAX_HISTORY:]
    assert max(tail) - min(tail) < 2048, (
        f"بعد از پرشدنِ تاریخچه، حجم {max(tail) - min(tail)} بایت نوسان کرد ⇒ "
        f"چیزی بی‌کران در حال رشد است")

    # حملهٔ رشد: تاریخچهٔ دست‌کاری‌شدهٔ ۱۰٬۰۰۰تایی باید بریده شود.
    k = state.source_key(urls[0])
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"schema": state.SCHEMA, "round": 5, "sources": {
            k: {"url": urls[0], "tier": "light", "rounds": 5,
                "yield": list(range(10000)), "unique": list(range(10000))}}}, fh)
    st = state.load_state(p)
    assert len(st["sources"][k]["yield"]) == state.MAX_HISTORY
    assert len(st["sources"][k]["unique"]) == state.MAX_HISTORY


def test_auto_disable_needs_evidence_and_respects_a_safety_floor():
    """auto-disable نباید بتواند خطِ لوله را از منابع خالی کند.

    چرا این تست هست: تصمیمِ «این منبع را دیگر واکشی نکن» **برگشت‌ناپذیرِ عملی**
    است (منبع دیگر شاهدِ تازه تولید نمی‌کند تا خودش را تبرئه کند). پس گاردها
    باید همگی اجرا شوند، و این تست هر کدام را **جدا‌افتاده** می‌آزماید:

      ۱. شاهدِ کافی: `rounds >= MIN_ROUNDS`
      ۲. پنجرهٔ تاریخچه هم پر باشد هم تماماً صفر
      ۳. وتوی دادهٔ امروز بر تاریخچه (تحملِ صفر)
      ٭ کفِ سراسری: تعدادِ فعال هرگز زیرِ `MIN_ACTIVE`

    ⚠️ «جدا‌افتاده» تشریفاتی نیست. نسخهٔ اولِ همین تست شرطِ ۱ را با
    `hist=[0]*3, rounds=3` می‌آزمود؛ آن‌جا شرطِ ۲ (`len(hist) < MIN_ROUNDS`) هم
    فعال بود، پس حذفِ کاملِ گاردِ شرطِ ۱ از `state.py` این تست را **نمی‌شکست**
    — آزمونِ جهشِ D-14 آن جهش را «بازمانده» گزارش کرد. هر حالت اکنون فقط یک
    گارد را نقض می‌کند تا نبودِ آن گارد قطعاً دیده شود.
    """
    def build(n, hist, rounds):
        st = state.empty_state()
        for i in range(n):
            u = f"https://example.com/s{i}.txt"
            st["sources"][state.source_key(u)] = {
                "url": u, "tier": "heavy", "rounds": rounds, "last_seen": None,
                "yield": [10] * state.MAX_HISTORY, "unique": list(hist),
                "fail": 0, "disabled_since": None, "reason": None}
        return st

    n = state.MIN_ACTIVE + 4
    all_zero = {f"https://example.com/s{i}.txt": 0 for i in range(n)}
    UNION = 8043

    # شرطِ ۱ جدا‌افتاده — پنجره پر و تماماً صفر است (پس شرطِ ۲ راضی است)، ولی
    # `rounds` کم است. تنها گاردِ فعال شرطِ ۱ است. چنین حافظه‌ای خیالی نیست:
    # `state.json` از مسیرِ force-push می‌آید و دست‌کاری‌پذیر است.
    st = build(n, [0] * state.MIN_ROUNDS, rounds=3)
    assert state.disable_candidates(st, all_zero, UNION) == {}, (
        f"منبعی با rounds=3 (< MIN_ROUNDS={state.MIN_ROUNDS}) غیرفعال شد، "
        f"هرچند پنجرهٔ تاریخچه‌اش پر بود ⇒ گاردِ «شاهدِ کافی» وجود ندارد و "
        f"حافظه‌ای دست‌کاری‌شده می‌تواند منبعِ سالم را حذف کند")

    # شرطِ ۲ جدا‌افتاده (الف) — پنجره کوتاه است ولی `rounds` بالاست
    st = build(n, [0] * 3, rounds=state.MIN_ROUNDS + 5)
    assert state.disable_candidates(st, all_zero, UNION) == {}, (
        f"منبعی با تاریخچهٔ ۳تایی (< MIN_ROUNDS={state.MIN_ROUNDS}) غیرفعال شد "
        f"⇒ گاردِ «پنجره باید پر باشد» وجود ندارد")

    # شرطِ ۲ جدا‌افتاده (ب) — یک مقدارِ ناصفر در پنجره ⇒ هیچ تصمیمی
    hist = [0] * state.MAX_HISTORY
    hist[-2] = 5
    st = build(n, hist, rounds=state.MIN_ROUNDS + 5)
    assert state.disable_candidates(st, all_zero, UNION) == {}, (
        "منبعی که در پنجرهٔ تاریخچه یک دور بازدهِ یکتا داشت غیرفعال شد")

    # حالتِ مثبت — واقعاً باید گرفته شود
    st = build(n, [0] * state.MAX_HISTORY, rounds=state.MIN_ROUNDS + 5)
    cand = state.disable_candidates(st, all_zero, UNION)
    assert cand, "منبعِ واقعاً افزونه گرفته نشد ⇒ تست پوچ است"
    budget = n - state.MIN_ACTIVE
    assert len(cand) == budget, (
        f"باید حداکثر {budget} تا (n={n} − کفِ {state.MIN_ACTIVE}) نامزد شود، "
        f"ولی {len(cand)} تا شد")

    # شرطِ ۴ — روی کف، هیچ تصمیمی
    st = build(state.MIN_ACTIVE, [0] * state.MAX_HISTORY, rounds=state.MIN_ROUNDS + 5)
    on_floor = {f"https://example.com/s{i}.txt": 0 for i in range(state.MIN_ACTIVE)}
    assert state.disable_candidates(st, on_floor, UNION) == {}, (
        f"با {state.MIN_ACTIVE} منبعِ فعال (== کف) بازهم غیرفعال‌سازی پیشنهاد "
        f"شد ⇒ خطِ لوله می‌تواند از منابع خالی شود")

    # شرطِ ۳ — وتوی امروز بر تاریخچه
    st = build(n, [0] * state.MAX_HISTORY, rounds=state.MIN_ROUNDS + 5)
    today = dict(all_zero)
    today["https://example.com/s0.txt"] = 90         # سهمِ چشمگیر
    today["https://example.com/s1.txt"] = 1          # ناچیز، ولی ناصفر
    cand = state.disable_candidates(st, today, UNION)
    assert "https://example.com/s0.txt" not in cand, (
        "منبعی که امروز بیش از سهمِ وتو کانفیگِ یکتا داد غیرفعال شد ⇒ دادهٔ "
        "تازه حقِ وتو بر تاریخچه ندارد")
    assert "https://example.com/s1.txt" not in cand, (
        "منبعی که امروز کانفیگِ یکتا داشت غیرفعال شد")
    for u in cand:
        assert today[u] == 0, f"{u} امروز {today[u]} یکتا داشت ولی غیرفعال شد"

    # علامت‌زدن باید idempotent باشد و کف را نگه دارد
    st = build(n, [0] * state.MAX_HISTORY, rounds=state.MIN_ROUNDS + 5)
    st = state.mark_disabled(st, state.disable_candidates(st, all_zero, UNION))
    assert len(state.disabled_urls(st)) == budget
    assert state.disable_candidates(st, all_zero, UNION) == {}, (
        "بعد از رسیدن به کف، دورِ بعد بازهم غیرفعال‌سازی پیشنهاد شد")


def test_unique_yield_detects_a_strict_subset_source():
    """معیارِ درست «بازدهِ یکتا» است، نه «تعدادِ کانفیگ» و نه «HTTP 200».

    چرا: قاعدهٔ نگهداریِ `sources.py` می‌گوید منبعِ صفر باید حذف شود، ولی
    معیارش زنده‌بودن است. اندازه‌گیریِ زندهٔ ۳۰ جولای ۲۰۲۶:
    `mahdibland/Eternity.txt` با ۱۹۸ کانفیگ و `status: ok`، زیرمجموعهٔ محضِ
    **۱۰۰.۰۰٪** از `mahdibland/sub/sub_merge.txt` است. با معیارِ «کانفیگ»
    نامرئی است؛ با معیارِ «یکتا» صفر می‌شود. این تست همان رابطه را می‌سازد و
    اطمینان می‌دهد تشخیص کار می‌کند.
    """
    big = [f"trojan://pw{i}@h{i}.example.com:443?sni=a#n{i}" for i in range(40)]
    subset = big[:12]                        # زیرمجموعهٔ محض
    own = [f"trojan://pw{i}@g{i}.example.net:8443?sni=b#m{i}" for i in range(6)]

    per = {"https://s/big.txt": big,
           "https://s/subset.txt": subset,
           "https://s/own.txt": own}
    totals, uniq, union = aggregate.unique_yield(per)

    assert totals["https://s/subset.txt"] == 12, totals
    assert uniq["https://s/subset.txt"] == 0, (
        f"زیرمجموعهٔ محض باید ۰ یکتا بدهد ولی {uniq['https://s/subset.txt']} داد "
        f"⇒ تشخیصِ افزونگی کار نمی‌کند")
    assert uniq["https://s/big.txt"] == 40 - 12, uniq
    assert uniq["https://s/own.txt"] == 6, uniq
    assert union == 40 + 6, union

    # ضدِ پوچی: منبعی با محتوای کاملاً اختصاصی باید ۱۰۰٪ یکتا بدهد
    solo = {"https://s/only.txt": own}
    _, u2, un2 = aggregate.unique_yield(solo)
    assert u2["https://s/only.txt"] == 6 and un2 == 6, (u2, un2)


def test_state_json_is_published_and_never_gates_the_round():
    """`state.json` باید در `OUTPUT_PATHS` باشد ولی در `MUST_EXIST` نباشد.

    دو خطای متقارن که این تست هر دو را می‌بندد:

      • **اگر در `OUTPUT_PATHS` نباشد:** درختِ snapshot از `$ANCHOR` + همان
        مسیرها ساخته می‌شود، پس `state.json` هر دور از snapshot بیرون می‌افتد و
        حافظه **بی‌صدا** صفر می‌شود — بدترین نوعِ باگ در این پروژه: خاموش.
      • **اگر در `MUST_EXIST` باشد:** در اولین دور فایل وجود ندارد، پس دروازهٔ
        fail-closed انتشار را رد می‌کند و مخزن هرگز به‌روز نمی‌شود.
    """
    wf = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      ".github", "workflows", "aggregate.yml")
    doc = yaml.safe_load(open(wf, encoding="utf-8"))
    steps = doc["jobs"]["aggregate"]["steps"]
    pub = [s for s in steps if "git push" in (s.get("run") or "")]
    assert len(pub) == 1, f"مرحلهٔ انتشار {len(pub)} تا پیدا شد، انتظار ۱"
    run = pub[0]["run"]

    import re as _re
    m = _re.search(r'OUTPUT_PATHS="([^"]+)"', run)
    assert m, "OUTPUT_PATHS در مرحلهٔ انتشار پیدا نشد ⇒ الگوی تست شکسته"
    paths = m.group(1).split()
    assert state.STATE_PATH in paths, (
        f"«{state.STATE_PATH}» در OUTPUT_PATHS نیست ({paths}) ⇒ rolling squash "
        f"هر دور حافظه را دور می‌ریزد و auto-disable هرگز به MIN_ROUNDS نمی‌رسد")

    # باید از دروازهٔ is_output_path() هم عبور کند، وگرنه REGRESS آن را
    # «تغییرِ سورس» می‌بیند.
    case = _re.search(r"is_output_path\(\)\s*\{(.+?)\n\s*\}", run, _re.S)
    assert case, "تابعِ is_output_path پیدا نشد ⇒ الگوی تست شکسته"
    assert state.STATE_PATH in case.group(1), (
        f"«{state.STATE_PATH}» در is_output_path() نیست ⇒ به‌عنوان فایلِ سورس "
        f"دیده می‌شود و منطقِ REGRESS را گمراه می‌کند")

    me = _re.search(r'MUST_EXIST="([^"]+)"', run, _re.S)
    assert me, "MUST_EXIST پیدا نشد ⇒ الگوی تست شکسته"
    assert state.STATE_PATH not in me.group(1).split(), (
        f"«{state.STATE_PATH}» در MUST_EXIST است ⇒ اولین دور (که فایل وجود "
        f"ندارد) fail-closed می‌شود و انتشار هرگز رخ نمی‌دهد")


def test_source_docstring_count_matches_the_actual_list():
    """عددِ منابع در docstringِ `sources.py` باید با خودِ لیست بخواند.

    چرا این تستِ به‌ظاهر بی‌اهمیت لازم است: قاعدهٔ نگهداریِ آن فایل **دستی**
    است و از قبل دریفت کرده بود — docstring می‌گفت «۱۸ منبع» در حالی که
    `LIGHT(7) + HEAVY(14) = 21` بود. یعنی مستنداتِ همان قاعده‌ای که قرار بود
    منابعِ مرده را حذف کند، خودش ۳ منبع عقب افتاده بود. این تست دریفت را
    غیرممکن می‌کند.
    """
    import re as _re
    doc = sources.__doc__ or ""
    fa = "۰۱۲۳۴۵۶۷۸۹"
    m = _re.search(r"هر ([۰-۹]+) منبع", doc)
    assert m, "جملهٔ «هر N منبع» در docstringِ sources.py پیدا نشد"
    claimed = int("".join(str(fa.index(ch)) for ch in m.group(1)))
    actual = len(sources.all_sources())
    assert claimed == actual, (
        f"docstring می‌گوید {claimed} منبع ولی لیست {actual} تا دارد ⇒ همان "
        f"دریفتی که فاز D بستنش را لازم دانست، برگشته")
    assert actual == len(sources.LIGHT_SOURCES) + len(sources.HEAVY_SOURCES), (
        "all_sources() تعدادِ متفاوتی داد ⇒ URLِ تکراری در لیست هست")


def test_remark_tag_is_content_derived_not_positional():
    """برچسبِ انتهایِ remark باید تابعِ محتوا باشد، نه موقعیت.

    باگِ واقعیِ اندازه‌گیری‌شده: برچسب قبلاً شمارندهٔ موقعیتی بود، پس
    اضافه‌شدنِ **یک** کانفیگ در ابتدای لیست، remarkِ همهٔ خطوطِ بعدی را
    جابه‌جا می‌کرد. نتیجه: دو کامیتِ پشت‌سرهمِ ربات از ۳۵۳۷ خط فقط ۹ خط
    مشترک داشتند (با نادیده‌گرفتنِ remark: ۳۲۷۷) ⇒ delta compressionِ گیت
    بی‌اثر می‌شد و تاریخ ۶۰۴ کیلوبایت در هر دور رشد می‌کرد.
    """
    line = "vless://11111111-2222-3333-4444-555555555555@1.2.3.4:443?type=tcp"

    # همان کانفیگ، در دو موقعیتِ مختلف ⇒ باید برچسبِ یکسان بگیرد
    a = core.brand_remark(line, 1)
    b = core.brand_remark(line, 9999)
    assert a == b, f"remark is positional:\n  idx=1    {a}\n  idx=9999 {b}"

    # و برچسب باید از dedup_key مشتق شده باشد (پایدار و تکرارپذیر)
    tag = core.stable_label(line)
    assert tag in a, f"the stable tag {tag!r} is not in the remark {a!r}"
    assert core.stable_label(line) == tag, "stable_label is not deterministic"
    # طولِ ثابت و hex بزرگ
    assert len(tag) == 6 and tag.upper() == tag, tag


def test_country_label_is_locked_to_the_endpoint_not_the_source_remark():
    """برچسبِ کشور باید به endpoint گره بخورد، نه به remarkِ سورس.

    باگِ واقعیِ اندازه‌گیری‌شده: کشور فقط از remarkِ همان سورس خوانده می‌شد.
    یک سرورِ واحد که در دو سورس با remarkِ متفاوت آمده بود، در یک دور
    `RU 🇷🇺` و در دورِ بعد `US 🇺🇸` می‌شد — بسته به اینکه کدام سورس اول
    fetch شده. این «چرخشِ برچسب» یکی از سه ریشهٔ رشدِ تاریخ بود.
    """
    core.reset_country_cache()

    body = "vless://aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee@5.6.7.8:443?type=tcp"
    # اولین تشخیصِ قاطع باید قفل شود
    first  = core.brand_remark(body + "#RU Moscow")
    second = core.brand_remark(body + "#US New York")
    assert first == second, (
        "the country label flips with the source remark:\n"
        f"  first : {first}\n  second: {second}")

    # endpoint_of باید مقصد را درست بیرون بکشد
    assert core.endpoint_of(body) == "5.6.7.8"
    assert core.endpoint_of("trojan://p@example.com:443#x") == "example.com"
    assert core.endpoint_of("vless://u@[2001:db8::1]:443?type=tcp") == "2001:db8::1"

    # reset باید واقعاً پاک کند (وگرنه تست‌های بعدی به هم می‌ریزند): بعد از
    # پاک‌سازی، همان ورودی باید همان خروجیِ قبلی را بدهد — نه چیزِ دیگری.
    #
    # پیش از این، این بخش انتظارِ «US» داشت، چون تنها منبعِ برچسب متنِ ریمارک
    # بود و ریمارکِ ساختگیِ «US New York» همان را تحمیل می‌کرد. اکنون برچسب از
    # مکانِ واقعیِ شبکه می‌آید و 5.6.7.8 در پایگاهِ دادهٔ GeoIP آلمان است، پس
    # ادعای نادرستِ ریمارک بازنویسی می‌شود. آن انتظارِ قدیمی رفتارِ باگ‌دار را
    # تثبیت می‌کرد؛ خاصیتی که واقعاً باید ثابت بماند این است که برچسب به
    # *مقصد* گره خورده باشد و بینِ فراخوانی‌ها عوض نشود.
    core.reset_country_cache()
    third = core.brand_remark(body + "#US New York")
    assert third == first, (
        "after reset_country_cache() the same endpoint produced a different label:\n"
        f"  before reset: {first}\n  after  reset: {third}")
    core.reset_country_cache()
    fourth = core.brand_remark(body + "#CN Beijing")
    assert fourth == first, (
        "a different source remark changed the label for the same endpoint:\n"
        f"  with 'RU Moscow' : {first}\n  with 'CN Beijing': {fourth}")
    core.reset_country_cache()


def test_output_order_is_deterministic():
    """ترتیبِ خطوطِ خروجی باید قطعی باشد.

    اگر ترتیب به ترتیبِ رسیدنِ سورس‌ها وابسته باشد، فایل در هر دور
    جابه‌جا می‌شود و git هیچ deltaیی پیدا نمی‌کند — حتی اگر محتوا یکی باشد.
    """
    import aggregate

    lines = [
        "vless://cccccccc-cccc-cccc-cccc-cccccccccccc@3.3.3.3:443?type=tcp",
        "vless://aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa@1.1.1.1:443?type=tcp",
        "vless://bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb@2.2.2.2:443?type=tcp",
    ]
    core.reset_country_cache()
    r1 = aggregate.process_category({"u": lines}, ["u"])
    core.reset_country_cache()
    r2 = aggregate.process_category({"u": list(reversed(lines))}, ["u"])
    assert r1.unique == r2.unique, (
        "output order depends on input order:\n"
        f"  {r1.unique}\n  {r2.unique}")

    # و باید واقعاً «مرتب» باشد، نه فقط «یکسان»: کلیدِ یکتاسازی صعودی
    keys = [core.dedup_key(ln) or ln for ln in r1.unique]
    assert keys == sorted(keys), \
        f"output is stable but not sorted by dedup_key: {keys}"
    core.reset_country_cache()


def test_index_advertises_the_publish_branch_key():
    """index.json باید شاخهٔ انتشار را با نامِ جدید و قدیمی اعلام کند."""
    import aggregate

    r = aggregate.CategoryResult()
    r.unique = ["vless://x@1.2.3.4:443#a"]
    results = {c: r for c in ("all", "heavy", "light")}
    idx = aggregate.build_index(results, {"vless": 1}, 1.0)

    assert idx.get("publish_branch") == aggregate.GH_BRANCH, \
        "index.json must advertise publish_branch"
    # کلیدِ قدیمی برای مصرف‌کننده‌های موجود حفظ می‌شود
    assert idx.get("data_branch") == aggregate.GH_BRANCH, \
        "the legacy data_branch key must still be present and aliased"
    # نکتهٔ اندازه‌گیری‌شده: `primary_base` بدونِ اسلشِ انتهایی ساخته می‌شود
    #   (".../Free-v2ray-Configs/main")، پس الگوی "/main/" در آن پیدا نمی‌شود.
    #   assert را به همان شکلی می‌نویسیم که کد واقعاً تولید می‌کند.
    assert idx["primary_base"].endswith(f"/{aggregate.GH_BRANCH}"), \
        idx["primary_base"]
    assert f"/{aggregate.GH_BRANCH}/" in idx["self_url"], idx["self_url"]


def test_no_tracked_file_advertises_a_retired_branch():
    """T13 — هیچ فایلِ مخزن نباید URLِ محتوایی روی شاخه‌ای غیر از شاخهٔ انتشار بدهد.

    باگِ واقعیِ کشف‌شده و اندازه‌گیری‌شده: خروجی‌ها یک بار به شاخهٔ orphanِ `data`
    منتقل شدند و README به مدتِ **۸ ساعت و ۲۱ دقیقه و ۲۹ ثانیه**
    (کامیت `1c85af3` در 2026-07-28T22:33:08Z تا `d5a31d8` در 2026-07-29T06:54:37Z)
    نُه لینکِ `…/data/…` را تبلیغ کرد. آن شاخه در 2026-07-30 بازنشسته شد، پس هر
    لینکِ جامانده حالا یک ۴۰۴ است.

    تستِ قبلی (`test_docs_advertise_the_default_branch_only`) فقط دو README را
    می‌خواند. این تست عمداً **کلِ درختِ ردگیری‌شده** را می‌خواند، چون آن دفعه
    نشتی نه‌فقط در README بود: `index.json` هم `raw_base`/`self_url` را روی شاخهٔ
    اشتباه منتشر می‌کرد و مصرف‌کنندهٔ ماشینی از همان فایل ۵۶ لینکِ دیگر را کشف
    می‌کرد.

    نکتهٔ اندازه‌گیری‌شده: فقط دو هاستِ *محتوا* سنجیده می‌شوند
    (`raw.githubusercontent.com` و `cdn.jsdelivr.net`). نشانِ وضعیتِ
    `github.com/<owner>/<repo>/actions/...` در سطرِ ۳ هر دو README عمداً مطابقت
    نمی‌کند، چون آن URL محتوای اشتراک نیست و شاخه‌ای در مسیرش ندارد.
    """
    import re as _re
    import subprocess as _sp
    import aggregate

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    owner, name, branch = aggregate.GH_USER, aggregate.GH_REPO, aggregate.GH_BRANCH

    # فهرستِ فایل‌ها از خودِ گیت گرفته می‌شود تا فایل‌های موقتِ محلی
    # (که در چک‌اوتِ CI وجود ندارند) مثبتِ کاذب نسازند. اگر گیت نبود،
    # به پیمایشِ فایل‌سیستم برمی‌گردیم — تست نباید به گیت وابسته باشد.
    try:
        out = _sp.run(["git", "-C", repo, "ls-files", "-z"],
                      capture_output=True, check=True).stdout
        files = [f.decode("utf-8") for f in out.split(b"\0") if f]
    except Exception:
        files = []
        for root, dirs, names in os.walk(repo):
            dirs[:] = [d for d in dirs if d not in (".git", ".wrangler", "node_modules")]
            for n in names:
                files.append(os.path.relpath(os.path.join(root, n), repo))
    assert len(files) >= 20, f"suspiciously few files to scan: {len(files)}"

    pats = (
        _re.compile(_re.escape(f"raw.githubusercontent.com/{owner}/{name}/")
                    + r"([A-Za-z0-9_.\-]+)"),
        _re.compile(_re.escape(f"cdn.jsdelivr.net/gh/{owner}/{name}@")
                    + r"([A-Za-z0-9_.\-]+)"),
    )

    seen = 0
    offenders = []
    for rel in files:
        path = os.path.join(repo, rel)
        if not os.path.isfile(path):
            continue
        try:
            txt = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for pat in pats:
            for m in pat.finditer(txt):
                seen += 1
                if m.group(1) != branch:
                    offenders.append(f"{rel}: {m.group(0)}")

    assert not offenders, (
        f"{len(offenders)} content URL(s) still pinned to a retired branch "
        f"(publish branch is {branch!r}):\n  " + "\n  ".join(offenders[:20]))
    # ★ تستِ توخالی ممنوع: اگر الگو هیچ‌چیز پیدا نکند، assertِ بالا هم بی‌معنی است.
    assert seen >= 40, \
        f"the scanner matched only {seen} content URLs — the pattern is broken"


# ──────────────────────────────────────────────────────────────────────────────
# C3/C4/C12/C13 — حذفِ حدسِ دوحرفی و مرزِ واژه در کلیدواژه‌ها
#
# باگِ واقعی: مرحلهٔ سومِ تشخیصِ کشور هر واژهٔ دوحرفیِ لاتین را کدِ کشور فرض
# می‌کرد. نمونه‌های زیر همه از دادهٔ زندهٔ همین مخزن بیرون آمده‌اند.
# ──────────────────────────────────────────────────────────────────────────────

def test_gigabyte_unit_is_not_mistaken_for_great_britain():
    """C12 — «55.26 GB» یکای حجم است، نه بریتانیا.

    ریمارکِ واقعیِ منبعِ چینی: «剩余流量：55.26 GB». روشِ قدیمی GB برمی‌گرداند.
    """
    code, _flag = core.detect_country_from_remark("剩余流量：55.26 GB")
    assert code == "Global", f"expected Global, got {code}"


def test_english_word_us_is_not_mistaken_for_united_states():
    """C13 — «join-us-on-Telegram» یک دعوت است، نه ایالاتِ متحده.

    نکتهٔ سنجیده‌شده: «us» هرگز کلیدواژه نبود؛ فقط از راهِ حلقهٔ حدسِ دوحرفی
    برچسب می‌گرفت. پس حذفِ آن حلقه باید این مورد را کاملاً خاموش کند.
    """
    for remark in ("join-us-on-Telegram", "contact us", "trust us", "us server"):
        code, _flag = core.detect_country_from_remark(remark)
        assert code == "Global", f"{remark!r} → {code}"


def test_speed_and_negation_words_are_not_country_codes():
    """«NO limit» نروژ نیست، «my node» مالزی نیست، «Best CH speed» سوئیس نیست."""
    cases = {
        "Speed 20 mb/s NO limit": "Global",
        "my node": "Global",
        "Best CH speed": "Global",
    }
    for remark, expected in cases.items():
        code, _flag = core.detect_country_from_remark(remark)
        assert code == expected, f"{remark!r} → {code}, expected {expected}"


def test_unicode_flag_in_remark_is_still_honoured():
    """حذفِ حدس نباید مرحلهٔ پرچم را خراب کند — پرچم ادعای صریح است."""
    code, flag = core.detect_country_from_remark("🇩🇪 Frankfurt node")
    assert code == "DE", code
    assert flag == "🇩🇪", flag


def test_keyword_stage_requires_a_word_boundary():
    """C4 — کلیدواژهٔ کوتاه نباید داخلِ واژهٔ دیگر بیفتد."""
    # «uk» یک کلیدواژهٔ کوتاه است؛ داخلِ «Sukuma» نباید بگیرد
    assert core.detect_country_from_remark("Sukuma fast")[0] == "Global"
    # ولی به‌صورتِ واژهٔ مستقل باید بگیرد
    assert core.detect_country_from_remark("UK | London")[0] == "GB"


# ──────────────────────────────────────────────────────────────────────────────
# C5/C14 — اولویتِ GeoIP بر متنِ ریمارک
# ──────────────────────────────────────────────────────────────────────────────

def test_geoip_overrides_a_wrong_flag_in_the_remark():
    """C14 — اگر منبع پرچمِ غلط بدهد، مکانِ واقعیِ شبکه باید برنده شود.

    ۵.۶.۷.۸ در پایگاهِ دادهٔ GeoIP آلمان است. ریمارک می‌گوید آمریکا. برچسبِ
    نهایی باید DE باشد. اگر پایگاهِ داده در دسترس نباشد تست رد نمی‌شود، چون
    آن‌وقت رفتارِ درست همان تکیه بر ریمارک است.
    """
    try:
        import geo
    except Exception:
        return
    if not geo.database_available():
        return
    core.reset_country_cache()
    code, _flag = core.country_for_endpoint("5.6.7.8", "US 🇺🇸 New York")
    assert code == "DE", f"GeoIP must win over the remark; got {code}"
    core.reset_country_cache()


def test_country_label_is_stable_for_the_same_endpoint():
    """پایداری: یک مقصد، همیشه یک برچسب — مستقل از ریمارکِ منبع."""
    try:
        import geo
    except Exception:
        return
    if not geo.database_available():
        return
    core.reset_country_cache()
    a = core.country_for_endpoint("8.8.8.8", "RU Moscow")
    core.reset_country_cache()
    b = core.country_for_endpoint("8.8.8.8", "CN Beijing")
    core.reset_country_cache()
    c = core.country_for_endpoint("8.8.8.8", "")
    core.reset_country_cache()
    assert a == b == c, f"unstable label: {a} / {b} / {c}"


# ──────────────────────────────────────────────────────────────────────────────
# پایداریِ DNS — رأی‌گیری روی *مجموعهٔ* رکوردهای A
#
# باگِ واقعیِ اندازه‌گیری‌شده: gethostbyname یکی از چند نشانیِ round-robin را
# برمی‌گرداند و انتخابش عوض می‌شود، پس ۲٫۲۲٪ از میزبان‌ها در اجرای دوم کشورِ
# دیگری می‌گرفتند. راهکار: مجموعهٔ کاملِ رکوردها + رأی‌گیریِ اکثریت.
# ──────────────────────────────────────────────────────────────────────────────

def test_country_of_addrs_is_independent_of_response_order():
    """برچسب باید تابعِ *مجموعه* باشد، نه ترتیبِ پاسخِ DNS."""
    try:
        import geo
    except Exception:
        return
    if not geo.database_available():
        return
    addrs = ["8.8.8.8", "1.1.1.1", "5.6.7.8"]
    first = geo.country_of_addrs(addrs)
    for perm in ([addrs[2], addrs[0], addrs[1]],
                 [addrs[1], addrs[2], addrs[0]],
                 list(reversed(addrs))):
        assert geo.country_of_addrs(perm) == first, \
            f"order changed the result: {perm} → {geo.country_of_addrs(perm)} != {first}"


def test_country_of_addrs_breaks_ties_deterministically():
    """در تساویِ آرا، کوچک‌ترین IP (ترتیبِ الفبایی) تصمیم می‌گیرد.

    بدونِ قاعدهٔ صریحِ تساوی، نتیجه به ترتیبِ پیمایشِ dict وابسته می‌شد و
    همان ناپایداری از راهِ دیگری برمی‌گشت.
    """
    try:
        import geo
    except Exception:
        return
    if not geo.database_available():
        return
    # یک آمریکایی و یک آلمانی: تساویِ ۱-۱
    pair = ["8.8.8.8", "5.6.7.8"]
    expected = geo.country_of_addrs(pair)
    for _ in range(5):
        assert geo.country_of_addrs(list(reversed(pair))) == expected


def test_ip_literals_need_no_dns_and_are_detected():
    """۷۳٪ از میزبان‌ها IP خام‌اند؛ تشخیصِ آن‌ها نباید به شبکه دست بزند."""
    try:
        import geo
    except Exception:
        return
    assert geo.is_ip_literal("8.8.8.8")
    assert geo.is_ip_literal("2606:4700:4700::1111")
    assert not geo.is_ip_literal("example.com")
    assert not geo.is_ip_literal("")
    # برای IP خام، resolve_all باید همان را برگرداند و DNS نزند
    assert geo.resolve_all("8.8.8.8") == ("8.8.8.8",)


def test_flag_is_computed_from_iso_code_not_a_hardcoded_map():
    """پرچم با حسابِ نشانگرهای منطقه‌ای ساخته می‌شود، پس هیچ کشوری جا نمی‌افتد.

    نقشهٔ سختِ قدیمی ۵۶ کشور داشت و GeoIP روی دادهٔ زنده ۸۴ کشور پیدا کرد؛
    یعنی ۳۲ کشور اصلاً قابلِ بیان نبودند.
    """
    try:
        import geo
    except Exception:
        return
    assert geo.flag_of("DE") == "🇩🇪"
    assert geo.flag_of("IR") == "🇮🇷"
    # کشورهایی که در نقشهٔ سختِ قدیمی نبودند
    assert geo.flag_of("CY") == "🇨🇾"
    assert geo.flag_of("MT") == "🇲🇹"
    assert geo.flag_of("KZ") == "🇰🇿"
    # ورودیِ نامعتبر باید به کرهٔ زمین بیفتد، نه استثنا بدهد
    assert geo.flag_of("") == "🌐"
    assert geo.flag_of("XYZ") == "🌐"
    assert geo.flag_of("1A") == "🌐"


def test_geo_degrades_gracefully_without_a_database():
    """نبودِ پایگاهِ داده نباید هیچ استثنایی بدهد — فقط برچسبِ ضعیف‌تر."""
    import importlib
    import geo as _geo
    saved = os.environ.get("GEOIP_MMDB")
    os.environ["GEOIP_MMDB"] = "/nonexistent/definitely-absent.mmdb"
    try:
        fresh = importlib.reload(_geo)
        assert fresh.database_available() is False
        assert fresh.country_of_ip("8.8.8.8") is None
        assert fresh.country_for_host("8.8.8.8") is None
        assert fresh.stats()["db_loaded"] == 0
    finally:
        if saved is None:
            os.environ.pop("GEOIP_MMDB", None)
        else:
            os.environ["GEOIP_MMDB"] = saved
        importlib.reload(_geo)


def test_geo_stats_schema_is_stable():
    """کلیدهای گزارش باید همیشه حاضر باشند، وگرنه «صفر» با «نبود» قاطی می‌شود."""
    try:
        import geo
    except Exception:
        return
    s = geo.stats()
    for key in ("db_loaded", "by_ip_literal", "unknown_ip_literal", "by_dns",
                "dns_failed", "unknown_after_dns", "skipped_no_db",
                "hosts_resolved", "hosts_unknown"):
        assert key in s, f"missing stats key: {key}"
        assert isinstance(s[key], int), f"{key} must be int, got {type(s[key])}"


def test_geo_warm_up_never_double_counts_across_categories():
    """باگِ واقعیِ کشف‌شده در اجرای کاملِ خط‌لوله.

    `warm_up` سه بار صدا زده می‌شود (all / heavy / light). پیش از اصلاح، تنها
    *موفقیت‌ها* کش می‌شدند، پس هر میزبانِ ناموفق در هر سه دور از نو DNS می‌خورد و
    از نو شمرده می‌شد. عددِ منتشرشده در health.json چنین بود:

        dns_failed = ۹۲۴   در حالی که کلِ میزبانِ نامی ۱٬۳۷۵ است

    اندازه‌گیریِ دوریِ همان ورودی، بیش‌شماری را لو داد:
        دورِ ۱ → dns_failed=۲۲۷ ، دورِ ۲ → ۴۵۴ (‎+۲۲۷ تکراری) با by_dns بی‌تغییر

    این آزمون هم *بی‌هزینه بودنِ* دورِ دوم را می‌پاید و هم *ترازِ دقیقِ* آمار را،
    چون گزارشِ غلط بی‌آنکه خطایی بدهد، دروغ می‌گوید.
    """
    try:
        import geo
    except Exception:
        return
    if not geo.database_available():
        return
    geo.reset()

    calls = {"n": 0}
    real_resolve = geo.resolve_all

    # میزبان‌های ساختگی: یکی همیشه حل می‌شود، یکی هرگز. بی‌نیاز از شبکهٔ واقعی.
    def fake_resolve(host):
        calls["n"] += 1
        return ("8.8.8.8",) if host == "good.example" else ()

    geo.resolve_all = fake_resolve  # type: ignore
    try:
        hosts = ["good.example", "bad.example", "1.1.1.1"]
        geo.warm_up(hosts)
        s1 = geo.stats()
        first_calls = calls["n"]

        geo.warm_up(hosts)          # دورِ heavy
        geo.warm_up(hosts)          # دورِ light
        s3 = geo.stats()

        assert s3 == s1, f"repeat warm_up must be free; {s1} -> {s3}"
        assert calls["n"] == first_calls, (
            f"a failed host must not be re-resolved: {first_calls} -> {calls['n']}"
        )
        # ترازِ دقیق: هر میزبان دقیقاً یک بار در یکی از سبدها
        assert s3["hosts_resolved"] + s3["hosts_unknown"] == len(hosts), s3
    finally:
        geo.resolve_all = real_resolve  # type: ignore
        geo.reset()


# ──────────────────────────────────────────────────────────────────────────────
# C8/C9 — پروتکل‌های hysteria2 و tuic
#
# باگِ واقعی: ۸۰ کانفیگِ hysteria2 و ۱ کانفیگِ tuic در هر اجرا **صددرصد** حذف
# می‌شدند، بی‌هیچ پیامی. شمارشِ زنده: hysteria2:// = ۷۷ و hy2:// = ۳.
# ──────────────────────────────────────────────────────────────────────────────

_HY2 = "hysteria2://pass123@1.2.3.4:443?sni=example.com#HY2 node"
_HY2_ALT = "hy2://pass123@1.2.3.5:8443?insecure=1&obfs=salamander&obfs-password=xyz#HY2 alt"
_TUIC = ("tuic://aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee:secret@1.2.3.6:443"
         "?congestion_control=bbr&udp_relay_mode=quic&alpn=h3&sni=example.org#TUIC node")


def _sb_proxy(line: str) -> dict:
    """تنها outboundِ *پروکسیِ* سندِ sing-box را برمی‌گرداند.

    اندیس‌گذاریِ موقعیتی (`outbounds[0]`) در اینجا اشتباه است: سندِ خروجی همیشه
    با گروه‌ها آغاز می‌شود و با `direct` پایان می‌یابد. ترتیبِ واقعیِ سنجیده‌شده:

        ۰ selector «🚀 @Raydikalx»  ۱ urltest «♻️ Auto»  ۲ خودِ پروکسی  ۳ direct

    پس گزینش باید بر اساسِ *نوع* باشد نه جایگاه، وگرنه آزمون به‌جای پروکسی به
    selector نگاه می‌کند و با `KeyError` می‌ترکد — که خطای آزمون است نه کد.
    """
    doc = json.loads(converters.build_singbox_json([line]))
    groups = {"selector", "urltest", "direct", "block", "dns"}
    hits = [o for o in doc["outbounds"] if o.get("type") not in groups]
    assert len(hits) == 1, f"expected exactly one proxy outbound, got {hits}"
    return hits[0]


def test_hysteria2_is_accepted_under_both_schemes():
    """هر دو طرحِ نام باید پارس شوند؛ پذیرشِ یکی، ۳ کانفیگ را بی‌صدا می‌انداخت."""
    for line in (_HY2, _HY2_ALT):
        p = converters.parse_proxy(line)
        assert p is not None, f"failed to parse: {line}"
        assert p["type"] == "hysteria2", p["type"]


def test_tuic_is_parsed_with_uuid_and_password():
    p = converters.parse_proxy(_TUIC)
    assert p is not None, "tuic must parse"
    assert p["type"] == "tuic", p["type"]
    assert p["uuid"] == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", p["uuid"]
    assert p["password"] == "secret", p["password"]
    assert p["congestion_control"] == "bbr", p["congestion_control"]


def test_hysteria2_and_tuic_reach_the_clash_output():
    """پارس شدن کافی نیست — باید در فایلِ نهایی هم ظاهر شوند."""
    doc = yaml.safe_load(converters.build_clash_yaml([_HY2, _HY2_ALT, _TUIC]))
    types = [p["type"] for p in doc["proxies"]]
    assert types.count("hysteria2") == 2, types
    assert types.count("tuic") == 1, types


def test_hysteria2_and_tuic_reach_the_singbox_output():
    doc = json.loads(converters.build_singbox_json([_HY2, _HY2_ALT, _TUIC]))
    types = [o["type"] for o in doc["outbounds"] if o.get("type") in ("hysteria2", "tuic")]
    assert types.count("hysteria2") == 2, types
    assert types.count("tuic") == 1, types


def test_clash_uses_hyphenated_keys_and_singbox_uses_nested_objects():
    """شمای دو کلاینت *واقعاً* متفاوت است — با باینریِ اصلی سنجیده شد.

    mihomo: `obfs` / `obfs-password` / `skip-cert-verify` / `congestion-controller`
    sing-box: `obfs: {type, password}` و `tls: {enabled, server_name, insecure}`
    """
    cl = yaml.safe_load(converters.build_clash_yaml([_HY2_ALT]))["proxies"][0]
    assert cl["obfs"] == "salamander", cl
    assert cl["obfs-password"] == "xyz", cl
    assert cl["skip-cert-verify"] is True, cl

    sb = _sb_proxy(_HY2_ALT)
    assert isinstance(sb["obfs"], dict), sb["obfs"]
    assert sb["obfs"]["type"] == "salamander", sb["obfs"]
    assert sb["obfs"]["password"] == "xyz", sb["obfs"]

    # همان کلید در mihomo تخت است، در sing-box تودرتو — اثباتِ اینکه دو
    # امیت‌کننده واقعاً جدا هستند و یکی از دیگری کپی نشده
    assert "obfs-password" not in sb, "sing-box هرگز کلیدِ خط‌تیره‌دار نمی‌پذیرد"
    assert not isinstance(cl["obfs"], dict), "mihomo هرگز شیءِ تودرتو نمی‌پذیرد"

    sbt = _sb_proxy(_TUIC)
    assert isinstance(sbt["tls"], dict), sbt
    assert sbt["tls"]["enabled"] is True, sbt["tls"]
    assert sbt["tls"]["server_name"] == "example.org", sbt["tls"]
    assert sbt["tls"]["alpn"] == ["h3"], sbt["tls"]
    # sing-box زیرخط می‌خواهد، mihomo خط‌تیره — با باینریِ ۱٫۱۳٫۱۴ سنجیده شد
    assert sbt["congestion_control"] == "bbr", sbt
    assert sbt["udp_relay_mode"] == "quic", sbt
    assert "congestion-controller" not in sbt, sbt
    clt = yaml.safe_load(converters.build_clash_yaml([_TUIC]))["proxies"][0]
    assert clt.get("congestion-controller") == "bbr", clt
    assert clt.get("udp-relay-mode") == "quic", clt
    assert "congestion_control" not in clt, clt


def test_url_shaped_sni_is_dropped_not_forwarded():
    """SNI واقعیِ زنده: «https://t.me/oneclickvpnkeys».

    کلاینت‌ها آن را در بارگذاری می‌پذیرند (rc=0) ولی TLS در زمانِ اتصال شکست
    می‌خورد و کاربر فکر می‌کند کانفیگ خراب است. پس باید حذف شود تا کلاینت به
    نامِ واقعیِ سرور برگردد.
    """
    bad = "hysteria2://pw@1.2.3.4:443?sni=https%3A%2F%2Ft.me%2Foneclickvpnkeys#x"
    p = converters.parse_proxy(bad)
    assert p is not None
    assert not p.get("sni"), f"garbage SNI must be dropped, got {p.get('sni')!r}"


def test_sni_cleanup_is_applied_to_vless_vmess_and_trojan_too():
    """باگِ واقعی: `_clean_sni` تنها بر hysteria2/tuic اعمال می‌شد.

    اندازه‌گیری روی خروجیِ زندهٔ همین مخزن، پیش از رفع: ۴۳۱ مقدارِ نامِ‌میزبانِ
    ساختاراً بی‌اعتبار در سه دستهٔ خروجی — از جمله `sni=t.me/ripaojiedian` (۱۲
    بار) و یک قطعهٔ HTML. پس از رفع: ۱۰ (که همه‌شان نشانیِ سرورِ loopback بودند
    و با درِ جداگانه‌ای بسته شدند). vmess/vless/trojan خام عبور می‌کردند.
    """
    for line, label in (
        ("vless://" + "a" * 8 + "-bbbb-cccc-dddd-" + "e" * 12 +
         "@1.2.3.4:443?security=tls&type=tcp&sni=t.me%2Fripaojiedian#x", "vless"),
        ("trojan://pw@1.2.3.4:443?sni=t.me%2Fripaojiedian#x", "trojan"),
    ):
        p = converters.parse_proxy(line)
        assert p is not None, label
        assert not p.get("sni"), f"{label}: garbage SNI survived: {p.get('sni')!r}"


def test_repairable_sni_is_repaired_rather_than_thrown_away():
    """«ترمیم کن، بعد رد کن» — با حقیقتِ DNS سنجیده شد.

    رد کردنِ سرسریِ هر مقدارِ نامعتبر، SNIِ سالم را دور می‌ریخت:

        `$$hn.xiaohouzi.club` → در DNS شکست  |  `hn.xiaohouzi.club` → 13.248.169.48 ✓
        `.afrcloud22.mmv.kr`  → در DNS شکست  |  `afrcloud22.mmv.kr` → 104.26.14.21 ✓

    و RFC 6066 §3 می‌گوید نامِ server_name «بدونِ نقطهٔ پایانی» بیان می‌شود، پس
    نقطهٔ پایانی بریده می‌شود نه اینکه مقدار حذف شود.
    """
    cases = {
        "$$hn.xiaohouzi.club": "hn.xiaohouzi.club",
        "world.yahoo.com:443": "world.yahoo.com",
        ".afrcloud22.mmv.kr": "afrcloud22.mmv.kr",
        "wwwuk.mobilex55.com.": "wwwuk.mobilex55.com",
        # زیرخط عمداً نگه داشته می‌شود: این نام واقعاً resolve می‌شود
        # (TM_AZARBAYJAB1.new.99.workers.dev → 104.21.61.74)
        "TM_AZARBAYJAB1.new.99.workers.dev": "TM_AZARBAYJAB1.new.99.workers.dev",
    }
    for raw, want in cases.items():
        got = converters._clean_sni(raw)
        assert got == want, f"{raw!r} -> {got!r}, expected {want!r}"

    # و مقادیرِ ذاتاً غیرِ‌میزبان باید همچنان حذف شوند
    for raw in ("https%3A%2F%2Ft.me%2Foneclickvpnkeys", "t.me%2Fripaojiedian",
                "None", "Telegram-Leviko_v2ray", "/?BIA_TELEGRAM@ShadowProxy66"):
        assert converters._clean_sni(raw) == "", f"{raw!r} must be dropped"


def test_unroutable_server_addresses_are_dropped_and_counted():
    """نقصِ جداگانهٔ بالادست: نشانیِ سرور loopback یا 0.0.0.0 است.

    اندازه‌گیریِ زنده پیش از رفع، ۳۲ رخداد در سه دسته — از جمله `127.0.0.53`
    (نشانیِ حل‌کنندهٔ systemd-resolved) ×۲۰ و `0.0.0.0` ×۲. چنین کانفیگی روی
    دستگاهِ کاربر به خودِ دستگاه وصل می‌شود، پس هرگز کار نمی‌کند.

    نکته: نشانیِ خصوصی (`192.168.…`) عمداً حذف *نمی‌شود* — پروکسیِ درونِ شبکهٔ
    محلی برای بخشی از کاربران کاملاً مشروع است.
    """
    assert converters._is_unroutable_server("127.0.0.1")
    assert converters._is_unroutable_server("127.0.0.53")
    assert converters._is_unroutable_server("0.0.0.0")
    assert converters._is_unroutable_server("::1")
    assert not converters._is_unroutable_server("192.168.1.1"), \
        "پروکسیِ شبکهٔ محلی مشروع است و نباید حذف شود"
    assert not converters._is_unroutable_server("8.8.8.8")
    assert not converters._is_unroutable_server("example.com"), \
        "نامِ میزبان به DNS نیاز دارد و در زمانِ تبدیل داوری نمی‌شود"

    good = "trojan://pw@8.8.8.8:443?sni=example.com#ok"
    bad = "trojan://pw@127.0.0.1:443?sni=example.com#loopback"
    doc = yaml.safe_load(converters.build_clash_yaml([good, bad]))
    servers = [p["server"] for p in doc["proxies"]]
    assert servers == ["8.8.8.8"], servers
    st = converters.drop_stats()
    assert st["clash"]["by_reason"].get("unroutable_server") == 1, st["clash"]

    sb = json.loads(converters.build_singbox_json([good, bad]))
    assert [o["server"] for o in sb["outbounds"] if o.get("server")] == ["8.8.8.8"]
    st = converters.drop_stats()
    assert st["singbox"]["by_reason"].get("unroutable_server") == 1, st["singbox"]


def test_structurally_invalid_server_is_dropped_not_published():
    """H8 — نشانیِ سرور که ساختاراً نامِ میزبان نیست باید حذف شود.

    این نقص روی خروجیِ *زندهٔ* CI (کامیتِ `f692efc`، ۸٬۱۵۲ کانفیگ) پیدا شد، نه
    در آزمایشگاه: `_clean_sni` فقط `sni` و `host` را پاک می‌کرد و میدانِ
    `server` — همان جایی که کلاینت واقعاً به آن وصل می‌شود — هیچ سنجشِ شکلی
    نداشت. با پارسرِ خودِ ماژول ۶ کانفیگِ معیوب شمرده شد و **۴ موردشان در ۶
    فایلِ منتشرشده (۱۶ رخداد) حاضر بود**:

        trojan  'masir_sefid'                                 (تک‌برچسب)
        vless   'black_raven_ir'   ← از `@@Black_Raven_ir`    (تک‌برچسب)
        vless   'ip'                                          (تک‌برچسب)
        vmess   'https://github.com/ALIILAPRO/v2rayNG-Config' (کلِ یک URL)

    هر ۶ مقدار در DNS شکست می‌خورند (`gaierror`)، پس «ترمیم» ممکن نیست: تنها
    ترمیمِ موردِ URL تبدیل به `github.com` است که کلاینت را به GitHub می‌برد نه
    به پروکسی — یعنی «معتبر به‌نظر می‌رسد ولی هرگز وصل نمی‌شود». شاهدِ تکمیلی:
    `uuid` همان ردیف `aliilapro-v2rayng-config` است که UUID نیست؛ یک تبلیغ است.

    سنجشِ A/B روی همان ۸٬۱۵۲ خطِ زنده: clash ۸۰۶۷→۸۰۶۳ و singbox ۷۸۳۴→۷۸۳۰،
    یعنی **دقیقاً ۴ حذف در هر کلاینت و صفر حذفِ جانبی و صفر افزوده**.
    """
    f = converters._is_structurally_invalid_server

    # مقادیرِ واقعیِ معیوب — همه باید رد شوند
    for bad in ("", "   ", "masir_sefid", "black_raven_ir", "ip",
                "使用前记得更新订阅",
                "https://github.com/ALIILAPRO/v2rayNG-Config",
                "t.me/ripaojiedian", "example.com:443", "host name.com",
                "foo@bar.com", "a/b.com"):
        assert f(bad), f"{bad!r} باید ساختاراً نامعتبر شمرده شود"

    # مقادیرِ واقعیِ سالم — هیچ‌کدام نباید قربانی شوند
    for ok in ("1.2.3.4", "104.21.61.74",
               "2a01:4f8:1c1b:26eb::1", "[2a01:4f8:1c1b:26eb::1]",
               "TM_AZARBAYJAB1.new.99.workers.dev",  # زیرخط واقعاً حل می‌شود
               "afrcloud22.mmv.kr", "hn.xiaohouzi.club",
               "store.steampowered.com", "ip11-2.freegradely.xyz",
               "a.b", "xn--80ak6aa92e.com", "example.com."):
        assert not f(ok), f"{ok!r} سالم است و نباید حذف شود"

    # IPv6ِ لخت هرگز نباید با «باقی‌ماندهٔ پورت» اشتباه شود
    assert not f("2a0b:8800:580::12d")

    # و در خطِ لولهٔ واقعی: حذف می‌شود و با ریزه‌ی مخصوصِ خودش شمرده می‌شود
    good = "trojan://pw@example.com:443?sni=example.com#ok"
    bad = "trojan://pw@masir_sefid:443?sni=example.com#advert"
    doc = yaml.safe_load(converters.build_clash_yaml([good, bad]))
    assert [p["server"] for p in doc["proxies"]] == ["example.com"], doc["proxies"]
    st = converters.drop_stats()
    assert st["clash"]["by_reason"].get("invalid_server") == 1, st["clash"]
    # ریزه‌ی جدا از unroutable_server است — درهم‌ریختنشان ریشه‌یابی را کور می‌کند
    assert not st["clash"]["by_reason"].get("unroutable_server"), st["clash"]

    sb = json.loads(converters.build_singbox_json([good, bad]))
    assert [o["server"] for o in sb["outbounds"] if o.get("server")] == ["example.com"]
    st = converters.drop_stats()
    assert st["singbox"]["by_reason"].get("invalid_server") == 1, st["singbox"]


def test_invalid_server_gate_runs_in_both_emitters():
    """H8 — دروازه باید در *هر دو* حلقهٔ تولید باشد، نه یکی.

    درسِ سنجیده‌شدهٔ فاز H: `_clean_sni` نوشته شده بود ولی فقط به ۲ پروتکل از ۵
    وصل شده بود، و همین شکاف ۴۳۱ مقدارِ نامعتبر را منتشر کرد. پس «وجودِ تابع»
    شاهدِ کافی نیست؛ باید *فراخوانی‌اش* در هر دو مسیر اثبات شود. اینجا با AST
    بررسی می‌شود تا ذکرِ نام در توضیحات، تست را الکی سبز نکند.
    """
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(converters))
    wanted = {"build_clash_yaml", "build_singbox_json"}
    seen = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            calls = {
                c.func.id
                for c in ast.walk(node)
                if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
            }
            seen[node.name] = calls
    assert wanted <= set(seen), f"توابعِ تولید پیدا نشدند: {set(seen)}"
    for fn in wanted:
        assert "_is_structurally_invalid_server" in seen[fn], \
            f"{fn} دروازهٔ invalid_server را صدا نمی‌زند"
        assert "_is_unroutable_server" in seen[fn], \
            f"{fn} دروازهٔ unroutable_server را صدا نمی‌زند"


def test_alpn_values_are_whitelisted():
    """مقدارِ نامعتبرِ ALPN باید فیلتر شود، نه به کلاینت پاس داده شود."""
    line = "hysteria2://pw@1.2.3.4:443?alpn=h3%2Cgarbage%2Ch2#x"
    p = converters.parse_proxy(line)
    assert p is not None
    assert p["alpn"] == ["h3", "h2"], p["alpn"]


# ──────────────────────────────────────────────────────────────────────────────
# C10 — تلمتریِ حذف در تبدیل
# ──────────────────────────────────────────────────────────────────────────────

def test_drop_stats_counts_unparsable_lines_per_target():
    """حذفِ خاموش باید شمرده شود؛ اندازه‌گیریِ زنده: Clash ۶۸ ، Sing-box ۳۱۳."""
    lines = [_HY2, "vless://not-a-valid-config", "totally garbage line"]
    converters.build_clash_yaml(lines)
    converters.build_singbox_json(lines)
    st = converters.drop_stats()
    assert "clash" in st and "singbox" in st, st
    for target in ("clash", "singbox"):
        assert st[target]["total"] >= 1, st[target]
        assert "unparsable" in st[target]["by_reason"], st[target]


def test_drop_stats_is_reset_per_build_not_accumulated():
    """اگر پاک نشود، عددها بینِ سه دستهٔ all/heavy/light جمع می‌شوند و دروغ می‌گویند."""
    converters.build_clash_yaml(["garbage one", "garbage two"])
    first = converters.drop_stats()["clash"]["total"]
    converters.build_clash_yaml(["garbage one", "garbage two"])
    second = converters.drop_stats()["clash"]["total"]
    assert first == second, f"drop counters accumulated: {first} then {second}"


# ──────────────────────────────────────────────────────────────────────────────
# C1 — مرحلهٔ پایگاهِ دادهٔ GeoIP در ورک‌فلو
# ──────────────────────────────────────────────────────────────────────────────

def _workflow_text() -> str:
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        ".github", "workflows", "aggregate.yml")
    with open(path, encoding="utf-8") as f:
        return f.read()


def _workflow_uses() -> list[str]:
    """هر مقدارِ `uses:`ِ ورک‌فلو — از YAMLِ پارس‌شده، نه regex روی متنِ خام.

    دلیلِ پارس‌کردن: مرجعِ هر اکشن یک کامنتِ دنباله‌دار دارد
    (`…@<sha> # v4.4.0`). regex روی متنِ خام آن کامنت را جزوِ مرجع می‌شمارد و
    آزمون را الکی سرخ می‌کند؛ YAML کامنت را طبعاً حذف می‌کند.
    """
    doc = yaml.safe_load(_workflow_text())
    out: list[str] = []
    for job in (doc.get("jobs") or {}).values():
        for step in (job.get("steps") or []):
            u = step.get("uses")
            if isinstance(u, str):
                out.append(u.strip())
    return out


def _is_sha_pin(ref: str) -> bool:
    """آیا `ref` یک SHAِ کاملِ ۴۰ رقمیِ hex است (و نه تگِ متحرکی مثل `v4`)؟"""
    return len(ref) == 40 and all(c in "0123456789abcdef" for c in ref.lower())


def test_workflow_downloads_and_caches_the_geoip_database():
    """بدونِ این مرحله، خط‌لوله در CI بی‌صدا به برچسب‌گذاریِ ضعیف برمی‌گردد."""
    wf = _workflow_text()
    assert "download.db-ip.com" in wf, "the workflow must fetch the DB-IP database"
    # ⚠️ این ادعا عمداً به رشتهٔ `actions/cache@v4` گره نمی‌خورد. نسخهٔ قبلی همین
    #    کار را می‌کرد و درست در لحظه‌ای شکست که ورک‌فلو *امن‌تر* شد: پین‌شدنِ
    #    اکشن‌ها به SHA، رشتهٔ `@v4` را حذف کرد و این تست سرخ شد در حالی که
    #    مرحلهٔ cache هنوز سرِ جایش بود. یک آزمون باید به «رفتار» گره بخورد
    #    (اینکه cache وجود دارد) نه به «نگارشِ نسخه».
    caches = [u for u in _workflow_uses() if u.split("@", 1)[0] == "actions/cache"]
    assert caches, "the database must be cached, not re-downloaded 96×/day"
    assert "dbip-country-lite.mmdb" in wf


def test_every_workflow_action_is_pinned_to_an_immutable_commit_sha():
    """تگِ متحرک قابلِ جابه‌جایی است؛ SHA نیست.

    مالکِ یک اکشن می‌تواند تگِ `v4` را به کامیتِ دیگری repoint کند. آن‌وقت کدی
    که در CI **اجرا** می‌شود عوض می‌شود بدون آن‌که حتی یک بایت از این مخزن
    تغییر کند — و این ورک‌فلو با `permissions: contents: write` و توکنِ مخزن
    اجرا می‌شود، پس آن کدِ عوض‌شده اجازهٔ نوشتن روی `main` را دارد. پین‌کردنِ
    SHA این مسیر را می‌بندد، و این آزمون نمی‌گذارد کسی در یک PRِ گذری آن را
    باز کند.
    """
    # ① گاردِ خودِ ابزار: سنجه‌ای که نتواند سرخ شود، سنجه نیست. اگر `_is_sha_pin`
    #    روزی همه‌چیز را «پین‌شده» بخواند، ادعای پایین بی‌معنا می‌شود.
    assert _is_sha_pin("11d5960a326750d5838078e36cf38b85af677262") is True
    for bogus in ("v4", "v4.4.0", "main", "", "11d5960", "z" * 40,
                  "11d5960a326750d5838078e36cf38b85af6772620"):
        assert _is_sha_pin(bogus) is False, f"matcher wrongly accepted {bogus!r}"

    uses = _workflow_uses()
    # ② گاردِ پارسر: لیستِ خالی هم «هیچ اکشنِ پین‌نشده‌ای نیست» را راست می‌کند.
    assert len(uses) >= 4, f"parsed only {len(uses)} `uses:` — parser looks broken"

    # اکشن‌های محلی (`./…`) و `docker://` مرجعِ گیت ندارند و پین نمی‌شوند.
    remote = [u for u in uses if not u.startswith("./") and not u.startswith("docker://")]
    unpinned = [u for u in remote
                if "@" not in u or not _is_sha_pin(u.split("@", 1)[1])]
    assert not unpinned, f"these actions are not pinned to a SHA: {unpinned}"


def _workflow_run_text() -> str:
    """فقط بدنهٔ `run:`های ورک‌فلو — یعنی چیزی که *اجرا* می‌شود.

    خواندنِ کلِ فایل برای این کار غلط است: توضیحاتِ فایل عمداً می‌گویند «چرا
    MaxMind نه»، و آزمونی که واژه را در متنِ خام ممنوع کند، مستندسازیِ درست را
    جریمه می‌کند در حالی که هیچ ریسکِ اجرایی وجود ندارد. YAML پارس می‌شود تا
    کامنت‌ها طبعاً حذف شوند و تنها دستورهای واقعی بمانند.
    """
    doc = yaml.safe_load(_workflow_text())
    out = []
    for job in (doc.get("jobs") or {}).values():
        for step in (job.get("steps") or []):
            for key in ("run", "uses", "with"):
                v = step.get(key)
                if isinstance(v, str):
                    out.append(v)
                elif isinstance(v, dict):
                    out.extend(str(x) for x in v.values())
    return "\n".join(out)


def test_workflow_never_uses_maxmind_which_requires_a_licence_key():
    """آزمونِ زنده: MaxMind → HTTP 401 ، DB-IP → HTTP 200.

    ادعا دربارهٔ *دستورهای اجرایی* است، نه دربارهٔ توضیحات. توضیحاتِ فایل حق
    دارند نامِ MaxMind را ببرند تا دلیلِ رد شدنش ثبت بماند.
    """
    runs = _workflow_run_text().lower()
    assert "maxmind" not in runs, "GeoLite2 needs an account key; it would fail in CI"
    assert "geolite" not in runs
    assert "license_key" not in runs and "licence_key" not in runs
    # و آدرسِ واقعیِ دانلود باید همان DB-IP باشد
    assert "download.db-ip.com" in runs, "the executable step must fetch DB-IP"


# ══════════════════════════════════════════════════════════════════════════
# C1-b — تقسیمِ restore/save و راستی‌آزماییِ محتوایی
#
# چرا این بخش اضافه شد: `test_workflow_downloads_and_caches_the_geoip_database`
# سبز می‌ماند حتی اگر **کلِ** مرحلهٔ cacheِ GeoIP حذف شود. سنجیده شد: یک نسخهٔ
# جهش‌یافته از ورک‌فلو با آن مرحلهٔ حذف‌شده ساخته شد و آن تست `PASS` داد. علتش
# این است که `actions/cache` در جای دیگری از همین ورک‌فلو هم استفاده می‌شود
# (cacheِ xray-knife)، پس `assert caches` با آن یکی هم راست می‌شود و ادعا هرگز
# دربارهٔ GeoIP نبوده. تست‌های زیر همان شکاف را می‌بندند و — مهم‌تر — ثابت
# می‌کنند نقصِ «cacheِ مسموم» برنگشته است.
#
# نقصی که بسته شده: `actions/cache` (نسخهٔ یکجا) یک post-step دارد که هرگاه
# `cache-hit != true` باشد، محتوایِ فعلیِ مسیر را زیرِ **کلیدِ اصلی** ذخیره
# می‌کند. اگر پایگاهِ داده از راهِ `restore-keys` از ماهِ **پیش** بازیابی شده
# باشد (یعنی روزِ اولِ ماه که فایلِ ماهِ جاری هنوز منتشر نشده)، همان بایت‌های
# کهنه زیرِ کلیدِ ماهِ جاری ذخیره می‌شوند. کلیدهای cache در GitHub تغییرناپذیرند،
# پس یک بار وقوع، کلِ ماه را مسموم می‌کند. سنجیده شد: پنجرهٔ انتشار حدودِ
# ۰۶:۳۰–۰۶:۴۵ UTCِ روزِ اول است (~۶٫۶ ساعت پاسخِ 404) و این ورک‌فلو با
# `cron: */5` اجرا می‌شود، پس برخورد قطعی است. اثرِ سنجیده‌شده روی دادهٔ واقعی:
# ۱۴۳ از ۳۱۱۹ میزبان (۴٫۵۸۵٪) با پایگاهِ دادهٔ یک‌ماه‌کهنه برچسبِ غلط گرفتند.
# ══════════════════════════════════════════════════════════════════════════
def _c1b_geoip_steps() -> list:
    """گام‌هایی از ورک‌فلو که به پایگاهِ دادهٔ GeoIP مربوط‌اند — از YAMLِ پارس‌شده.

    شناسه‌محور است، نه نام‌محور: نامِ گام متنِ نمایشی است و آزادانه عوض می‌شود،
    اما `id` بخشی از گرافِ وابستگیِ ورک‌فلو است و عوض‌کردنش خودِ ورک‌فلو را
    می‌شکند — پس گره‌زدن به `id` هم پایدارتر است و هم معنادارتر.
    """
    doc = yaml.safe_load(_workflow_text())
    job = doc["jobs"][next(iter(doc["jobs"]))]
    return [s for s in (job.get("steps") or [])
            if "dbip-country-lite" in json.dumps(s, ensure_ascii=False)]


def _c1b_cache_actions() -> dict:
    """نگاشتِ `نامِ اکشنِ cache → لیستِ گام‌ها`، محدود به گام‌های GeoIP.

    فقط بخشِ پیش از `@` نگه داشته می‌شود تا این ادعا — مانندِ همسایه‌اش — به
    نگارشِ نسخه گره نخورد. دلیلش در کامنتِ بالای
    `test_workflow_downloads_and_caches_the_geoip_database` ثبت است: نسخهٔ
    پیشینِ آن تست به رشتهٔ `actions/cache@v4` گره خورده بود و درست در لحظه‌ای
    شکست که ورک‌فلو *امن‌تر* شد (پین‌شدنِ اکشن‌ها به SHA).
    """
    out: dict = {}
    for step in _c1b_geoip_steps():
        uses = step.get("uses")
        if isinstance(uses, str) and "actions/cache" in uses:
            out.setdefault(uses.split("@", 1)[0], []).append(step)
    return out


def test_zzz_c1b_geoip_step_detector_finds_the_real_steps():
    """خود-آزمونِ سنجه: سنجه‌ای که همه‌چیز (یا هیچ‌چیز) را برگرداند، سنجه نیست.

    این ادعا لازم است چون همهٔ ادعاهای بعدی روی `_c1b_geoip_steps()` سوارند.
    اگر آن تابع روزی لیستِ خالی برگرداند، هر `assert not …`ِ پایین‌دستی الکی
    سبز می‌شود — همان تله‌ای که این بخش برای بستنش نوشته شد.
    """
    steps = _c1b_geoip_steps()
    # ① لیست نه خالی است و نه «همهٔ گام‌های ورک‌فلو».
    doc = yaml.safe_load(_workflow_text())
    job = doc["jobs"][next(iter(doc["jobs"]))]
    total = len(job.get("steps") or [])
    assert steps, "هیچ گامِ GeoIPای پیدا نشد ⇒ سنجه شکسته یا مرحله حذف شده"
    assert len(steps) < total, (
        f"سنجه هر {total} گام را «GeoIP» شمرد ⇒ فیلتر کار نمی‌کند")
    # ② گامِ cacheِ xray-knife نباید در این لیست باشد؛ همان گامی که تستِ
    #    قدیمی را الکی سبز نگه می‌داشت.
    for step in steps:
        blob = json.dumps(step, ensure_ascii=False).lower()
        assert "xray-knife" not in blob, (
            f"گامِ xray-knife اشتباهاً GeoIP شمرده شد: {step.get('name')!r}")
    # ③ و مرحله باید هم دانلود داشته باشد هم راستی‌آزمایی.
    joined = "\n".join(s.get("run") or "" for s in steps)
    assert "download.db-ip.com" in joined, (
        "گام‌های GeoIP هیچ دانلودی ندارند ⇒ سنجه گام‌های غلطی را گرفته")


def test_zzz_c1b_geoip_cache_uses_restore_and_save_separately():
    """`actions/cache`ِ یکجا cacheِ GeoIP را ماهانه مسموم می‌کند.

    سنجشِ رفتاری (شبیه‌سازِ کاملِ backendِ cache، ۱۴ سناریو): با نسخهٔ یکجا،
    اجرا در روزِ اولِ ماه بایت‌های ماهِ پیش را زیرِ کلیدِ ماهِ جاری ذخیره کرد و
    تا پایانِ آن ماه — حتی پس از انتشارِ فایلِ درست و پس از ۲۰ اجرا — کهنه
    ماند. با تقسیمِ restore/save، همان سناریو ذخیره را رد کرد و در اجرایِ
    بعدی خود را درمان کرد.

    این ادعا به «نبودنِ `actions/cache`» گره خورده و نه به رشتهٔ خام، چون
    `actions/cache/restore` هم زیررشتهٔ `actions/cache` را در خود دارد.
    """
    actions = _c1b_cache_actions()
    # ① گاردِ پارسر: نگاشتِ خالی هم «هیچ اکشنِ یکجایی نیست» را راست می‌کند.
    assert actions, "هیچ اکشنِ cacheای در گام‌های GeoIP پیدا نشد"
    assert "actions/cache" not in actions, (
        "cacheِ GeoIP از `actions/cache`ِ یکجا استفاده می‌کند. post-stepِ آن "
        "هرگاه `cache-hit != true` باشد زیرِ کلیدِ اصلی ذخیره می‌کند — از جمله "
        "محتوایی که با `restore-keys` از ماهِ پیش آمده. کلیدها تغییرناپذیرند، "
        "پس یک بار وقوع کلِ ماه را مسموم می‌کند. باید به "
        "`actions/cache/restore` + `actions/cache/save` تقسیم شود")
    assert "actions/cache/restore" in actions, (
        "گامِ بازیابی غایب است ⇒ پایگاهِ داده ۹۶ بار در روز دانلود می‌شود")
    assert "actions/cache/save" in actions, (
        "گامِ ذخیره غایب است ⇒ فایلِ دانلودشده هرگز cache نمی‌شود")
    # ② هر کدام دقیقاً یک بار، تا `save`ِ بی‌شرطِ دومی از قلم نیفتد.
    for name in ("actions/cache/restore", "actions/cache/save"):
        assert len(actions[name]) == 1, (
            f"`{name}` باید دقیقاً یک گام باشد، {len(actions[name])} پیدا شد")


def test_zzz_c1b_geoip_cache_is_saved_only_after_a_verified_download():
    """کلیدِ ذخیره باید از «چیزی که واقعاً دانلود و تأیید شد» بیاید.

    اگر کلیدِ `save` از ماهِ *تقویمی* بیاید (`geoip_key.outputs.ym`) به‌جای
    ماهِ *دانلودشده*، تقسیمِ restore/save بی‌فایده است: فایلِ ماهِ پیش باز هم
    زیرِ کلیدِ ماهِ جاری می‌نشیند و همان نقص با یک لایه واسطه برمی‌گردد.
    سنجیده شد (سناریو S10): وقتی مخزنِ بالادست بایت‌های تیر را روی آدرسِ مرداد
    سرو کرد، نسخهٔ درست از ذخیره‌کردن زیرِ کلیدِ مرداد امتناع کرد.
    """
    actions = _c1b_cache_actions()
    # گاردِ پیام: بدونِ این، غیبتِ گامِ `save` به `KeyError` تبدیل می‌شود که
    # «چه چیزی خراب است» را نمی‌گوید. سنجیده شد: روی نسخهٔ پیشِ اصلاحِ ورک‌فلو،
    # این تست با `KeyError: 'actions/cache/save'` می‌مرد به‌جای پیامِ روشن.
    assert "actions/cache/save" in actions, (
        "گامِ `actions/cache/save` غایب است. اگر ورک‌فلو هنوز `actions/cache`ِ "
        "یکجا را به کار می‌برد، ابتدا آزمونِ "
        "`test_zzz_c1b_geoip_cache_uses_restore_and_save_separately` را ببینید؛ "
        f"اکشن‌های cacheِ یافته‌شده: {sorted(actions)}")
    save = actions["actions/cache/save"][0]
    key = str((save.get("with") or {}).get("key", ""))
    assert key, "گامِ `save` هیچ `key`ای ندارد"
    assert "geoip_dl.outputs.got" in key, (
        f"کلیدِ ذخیره از گامِ دانلود مشتق نشده: {key!r}. کلیدی که از ماهِ "
        "تقویمی بیاید، فایلِ ماهِ پیش را زیرِ کلیدِ ماهِ جاری می‌نشاند و نقصِ "
        "مسمومیت را برمی‌گرداند")
    # ذخیره باید شرطی باشد: دانلودِ ناموفق نباید چیزی cache کند.
    cond = str(save.get("if", ""))
    assert "geoip_dl.outputs.got" in cond, (
        f"گامِ ذخیره به موفقیتِ دانلود شرطی نشده: if={cond!r}")
    # و بازیابی باید `restore-keys` داشته باشد، وگرنه در پنجرهٔ ۴۰۴ِ روزِ اول
    # هیچ پایگاهِ داده‌ای در دست نیست.
    assert "actions/cache/restore" in actions, (
        f"گامِ `actions/cache/restore` غایب است؛ یافته‌شده: {sorted(actions)}")
    restore_with = actions["actions/cache/restore"][0].get("with") or {}
    assert "restore-keys" in restore_with, (
        "بدونِ `restore-keys`، اجرا در پنجرهٔ انتشارِ روزِ اولِ ماه بدونِ هیچ "
        "پایگاهِ داده‌ای می‌ماند و برچسب‌گذاری به تحلیلِ remark برمی‌گردد")


def test_zzz_c1b_restored_database_is_validated_by_content_not_by_its_key():
    """نامِ کلید ادعای مخزنِ cache است، نه واقعیتِ بایت‌ها.

    یک کلیدِ مسمومِ از پیش موجود («۲۰۲۶-۰۸» که بایت‌های ۲۰۲۶-۰۷ دارد) فقط
    وقتی درمان می‌شود که ورک‌فلو **محتوا** را بسنجد. سنجیده شد: راستی‌آزما
    `build_epoch`ِ خودِ فایل را می‌خواند — ۱۷۸۲۸۶۹۹۹۶ → `2026-07` و
    ۱۷۸۵۵۴۸۲۲۹ → `2026-08` — پس ماهِ واقعیِ فایل قابلِ اثبات است. گاردِ
    اندازه (`-lt 1000000`) برای این کار کافی نیست: یک آرشیوِ بریده در ۲
    مگابایت، ۳٫۷۷ مگابایت خروجی می‌دهد که از گارد رد می‌شود ولی خواندنش
    `InvalidDatabaseError` می‌دهد.
    """
    steps = _c1b_geoip_steps()
    runs = "\n".join(s.get("run") or "" for s in steps)
    assert "geoip_probe.py" in runs, (
        "هیچ راستی‌آزمایی محتوایی در گام‌های GeoIP نیست ⇒ ورک‌فلو به نامِ "
        "کلیدِ cache اعتماد می‌کند و یک کلیدِ مسموم هرگز درمان نمی‌شود")
    # راستی‌آزما باید وجود داشته باشد؛ ادعایی که به فایلِ غایب اشاره کند بی‌معناست.
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    probe = os.path.join(root, "scripts", "geoip_probe.py")
    assert os.path.isfile(probe), f"{probe} وجود ندارد ولی ورک‌فلو صدایش می‌زند"
    # و دانلود باید به وضعیتِ محتوایی شرطی شود، نه به `cache-hit`.
    dl = [s for s in steps if s.get("id") == "geoip_dl"]
    assert len(dl) == 1, f"باید دقیقاً یک گامِ `geoip_dl` باشد، {len(dl)} پیدا شد"
    cond = str(dl[0].get("if", ""))
    assert "geoip_have.outputs.status" in cond, (
        f"دانلود به راستی‌آزماییِ محتوایی شرطی نشده: if={cond!r}")
    assert "cache-hit" not in cond, (
        "دانلود به `cache-hit` شرطی شده؛ یک کلیدِ مسموم `cache-hit=true` "
        "می‌دهد و ورک‌فلو هرگز خود را درمان نمی‌کند")


def test_geoip_cache_directory_is_gitignored():
    """اگر نبود، هر اجرا ۸ مگابایت commit می‌کرد — همان الگوی رشدی که حذف شد."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, ".gitignore"), encoding="utf-8") as f:
        ignored = f.read()
    assert ".cache/" in ignored, ".cache/ must be gitignored"


def test_requirements_pin_the_mmdb_reader_without_heavy_extras():
    """maxminddb هیچ وابستگی‌ای ندارد؛ geoip2 برای همین کار aiohttp می‌آورد.

    سنجش: روی ۳۷۲۰ آی‌پیِ واقعی، نتیجه صددرصد یکسان و ۱٫۸۲ برابر سریع‌تر.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "requirements.txt"), encoding="utf-8") as f:
        req = f.read()
    assert "maxminddb==" in req, "the mmdb reader must be pinned in requirements.txt"


def test_health_report_carries_drop_and_geo_telemetry():
    """C10 — عددهای حذف و برچسب‌گذاری باید در health.json دیده شوند."""
    import aggregate
    rep = aggregate.build_health_report(1.0)
    assert "converters" in rep, "health.json must expose converter drop stats"
    assert "geo" in rep, "health.json must expose geo stats"


def test_aggregator_warms_up_the_geo_cache_before_branding():
    """بدونِ گرم‌کردن، ۱۳۶۵ پرسشِ DNS سری اجرا می‌شود (اندازه‌گیری: >۱۰ دقیقه).

    با گرم‌کردنِ همروند: ۴٫۹ ثانیه.
    """
    import ast
    import inspect
    import textwrap
    import aggregate

    # نکته: جست‌وجوی متنیِ ساده در اینجا *غلط* است. متنِ تابع یک بلوکِ توضیحِ
    # چندخطی دارد که در آن واژهٔ `brand_remark` برای *توضیحِ* دلیلِ گرم‌کردن آمده،
    # و آن توضیح بالاتر از خودِ فراخوانیِ `warm_up` است. پس `str.index` اولین
    # تطبیقش کامنت می‌شود و آزمون بی‌گناه‌سوز می‌گردد. پیمایشِ AST فقط کدِ
    # اجرایی را می‌بیند و کامنت‌ها در درختِ نحوی وجود ندارند.
    tree = ast.parse(textwrap.dedent(inspect.getsource(aggregate.process_category)))
    fn = tree.body[0]

    warm_lines = [
        n.lineno for n in ast.walk(fn)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        and n.func.attr == "warm_up"
    ]
    brand_lines = [
        n.lineno for n in ast.walk(fn)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        and n.func.attr == "brand_remark"
    ]
    assert warm_lines, "process_category must warm the geo cache in one concurrent pass"
    assert brand_lines, "process_category must brand every line"
    # ترتیب مهم است: گرم‌کردن باید *پیش از* حلقهٔ برندینگ باشد
    assert min(warm_lines) < min(brand_lines), (
        f"warm_up (line {min(warm_lines)}) must run before the branding loop "
        f"(line {min(brand_lines)}), otherwise it is pointless"
    )


# ──────────────────────────────────────────────────────────────────────────────
# فاز B — لایهٔ L0/L1 (`filters.py`)
#
# هر قاعدهٔ `filters.py` این‌جا یک آزمونِ اختصاصی دارد، و هر آزمون **کنترلِ
# منفی** هم دارد: نه‌تنها نشان می‌دهد قاعده مقدارِ بد را می‌گیرد، بلکه نشان
# می‌دهد مقدارِ *سالم* را نمی‌گیرد. بی این نیمهٔ دوم، یک قاعدهٔ «همه‌چیز را رد
# کن» هم در آزمون قبول می‌شد.
# ──────────────────────────────────────────────────────────────────────────────

def test_filters_port_rule_rejects_out_of_range_and_keeps_valid() -> None:
    for bad in (0, -1, 65536, 99999, "abc", None, "", "8.5"):
        assert filters.is_invalid_port(bad), f"port {bad!r} must be rejected"
    # کنترلِ منفی: مرزهای معتبر نباید رد شوند
    for good in (1, 80, 443, 8080, 65535, "443", " 443 "):
        assert not filters.is_invalid_port(good), f"port {good!r} must be kept"


def test_filters_custom_string_ids_are_valid_per_xray_spec() -> None:
    """
    مستندِ رسمیِ Xray برای VLESS و VMess: «any string less than 30 bytes, or a
    valid UUID». پس شناسه‌های سفارشی مثل `13094` مشروع‌اند.

    این آزمون یک اشکالِ *واقعیِ* همین فاز را قفل می‌کند: نخستین پیاده‌سازی
    «UUIDِ متعارف وگرنه حذف» بود و روی دادهٔ زنده ۱۱۳ کانفیگِ سالم را می‌کشت.
    """
    for proto in ("vless", "vmess", "tuic"):
        for ok in ("13094", "AlfredConfig", "@free_conf_iran", "x" * 29,
                   "f23bb427-c1f9-4373-876c-2f43e9f790f3",
                   "f23bb427c1f94373876c2f43e9f790f3"):
            assert not filters.is_invalid_uuid(ok, proto), (
                f"{proto} id {ok!r} is legal per the Xray spec and must be kept"
            )
        # ۳۰ بایت یا بیشتر و UUID هم نیست → بیرونِ هر دو راهِ مجاز
        assert filters.is_invalid_uuid("x" * 30, proto)
        assert filters.is_invalid_uuid("", proto)
        assert filters.is_invalid_uuid("00000000-0000-0000-0000-000000000000", proto)


def test_filters_id_rule_does_not_touch_password_protocols() -> None:
    """در ss/trojan/hysteria2 این میدان رمزِ عبور است، نه شناسه."""
    for proto in ("shadowsocks", "ss", "trojan", "hysteria2"):
        for anything in ("", "x" * 200, "@channel", "p@ssw0rd!"):
            assert not filters.is_invalid_uuid(anything, proto), (
                f"{proto} treats this field as a password; it must never be judged"
            )


def test_filters_reuses_converters_rules_instead_of_reimplementing() -> None:
    """
    L1 نباید قاعدهٔ خودش را برای «سرورِ بد» بنویسد؛ باید همان توابعِ
    `converters` را صدا بزند. دو پیاده‌سازیِ موازی = دو رفتارِ واگرا در آینده.
    داوری با AST، نه با جست‌وجوی رشته — چون رشته در توضیحات هم پیدا می‌شود.
    """
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(filters.classify))
    called = {
        n.func.attr for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
    }
    for required in ("_is_unroutable_server", "_is_structurally_invalid_server",
                     "parse_proxy"):
        assert required in called, (
            f"filters.classify must delegate to converters.{required}, "
            f"not reimplement it; calls found: {sorted(called)}"
        )


def _vmess_link(**over: str) -> str:
    """یک لینکِ vmess معتبر می‌سازد؛ فقط میدانِ موردِ آزمون را عوض می‌کنیم.

    برای میزبان‌هایی مثل «یک URLِ کامل» تنها همین قالب واقع‌گراست: در URIِ
    trojan/vless آن رشته پیش از رسیدن به میدانِ `server` تجزیه می‌شود
    (`server='https'`, `port=0`) و قاعدهٔ پورت زودتر شلیک می‌کند — چنان‌که
    دادهٔ زندهٔ این مخزن هم آن مورد را در vmess نشان داد، نه در trojan.
    """
    body = {"v": "2", "ps": "X", "add": "example.org", "port": "443",
            "id": "f23bb427-c1f9-4373-876c-2f43e9f790f3", "aid": "0",
            "net": "ws", "type": "none", "tls": "tls"}
    body.update(over)
    raw = json.dumps(body).encode("utf-8")
    return "vmess://" + base64.b64encode(raw).decode("ascii")


def test_filters_drops_unroutable_and_structurally_invalid_servers() -> None:
    for host in ("127.0.0.1", "0.0.0.0", "127.0.0.53"):
        line = f"trojan://pw@{host}:443#T"
        _, reason = filters.classify(line)
        assert reason == filters.REASON_UNROUTABLE, (host, reason)
    # هر سه مقدار از دادهٔ زندهٔ همین مخزن آمده‌اند (سندِ `converters`)
    for host in ("masir_sefid", "ip",
                 "https://github.com/ALIILAPRO/v2rayNG-Config",
                 "使用前记得更新订阅"):
        _, reason = filters.classify(_vmess_link(add=host))
        assert reason == filters.REASON_INVALID_SERVER, (host, reason)
    # کنترلِ منفی: میزبانِ سالم باید بگذرد — در هر دو قالب
    proxy, reason = filters.classify("trojan://pw@example.org:443#T")
    assert reason is None and proxy is not None
    proxy, reason = filters.classify(_vmess_link())
    assert reason is None and proxy is not None


def test_filters_checks_cheap_rules_before_expensive_ones() -> None:
    """
    ترتیبِ بندها بخشی از قراردادِ L1 است، نه سلیقه: پورت پیش از میزبان، و
    میزبان پیش از شناسه. اگر ترتیب عوض شود، دلیلِ حذفِ گزارش‌شده در
    `health.json` عوض می‌شود و آمارِ تاریخی ناسازگار می‌گردد.

    شاهدِ عینی: `trojan://pw@https://github.com/x/y:443` را پارسر به
    `server='https', port=0` تبدیل می‌کند؛ پس انتظارِ درست `invalid_port` است.
    """
    _, reason = filters.classify("trojan://pw@https://github.com/x/y:443#T")
    assert reason == filters.REASON_INVALID_PORT, reason
    # میزبانِ بد + شناسهٔ بد هم‌زمان → باید میزبان گزارش شود، نه شناسه
    _, reason = filters.classify(_vmess_link(add="masir_sefid", id=""))
    assert reason == filters.REASON_INVALID_SERVER, reason


def test_filters_deduplicates_endpoints_and_maps_them_back() -> None:
    """
    L0 روی *نقطهٔ پایانی* یکتا کار می‌کند، ولی هر نقطه باید به همهٔ سطرهایش
    برگردد — وگرنه نتیجهٔ آزمون به کانفیگ‌ها نسبت داده نمی‌شود.
    """
    lines = [
        "trojan://pw@example.org:443#A",
        "trojan://pw2@example.org:443#B",   # همان نقطهٔ پایانی
        "trojan://pw@example.net:443#C",
    ]
    res = filters.filter_lines(lines)
    assert res["stats"]["kept"] == 3
    assert res["stats"]["endpoints_unique"] == 2, res["endpoints"]
    assert res["ep_to_lines"][("example.org", 443)] == [0, 1]
    assert res["ep_to_lines"][("example.net", 443)] == [2]
    assert len(res["line_endpoint"]) == 3


def test_filters_skips_comment_header_and_counts_honestly() -> None:
    """
    نخستین سطرِ `configs.txt` توضیح است. شمردنش آمار را باد می‌کند — خطایی که
    در سنجش‌های پیشینِ همین پروژه واقعاً رخ داد.
    """
    res = filters.filter_lines([
        "# Free V2Ray configs — header",
        "",
        "   ",
        "trojan://pw@example.org:443#A",
    ])
    assert res["stats"]["input"] == 1, res["stats"]
    assert res["stats"]["kept"] == 1


def test_filters_reports_every_reason_key_even_when_zero() -> None:
    """
    کلیدهای `dropped` قراردادِ `health.json` هستند. اگر کلیدی تنها وقتی ظاهر
    شود که ≥۱ باشد، مصرف‌کننده مجبور به حدس‌زدن می‌شود.
    """
    res = filters.filter_lines(["trojan://pw@example.org:443#A"])
    assert set(res["dropped"]) == set(filters.ALL_REASONS)
    assert all(v == 0 for v in res["dropped"].values())


def test_filters_stats_are_internally_consistent() -> None:
    """input = kept + dropped، بی استثنا. تراز، خودش یک ناوردا است."""
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(repo, "all", "configs.txt")
    assert os.path.exists(path), f"{path} is tracked in git; it must exist"
    res = filters.filter_file(path)
    st = res["stats"]
    assert st["input"] == st["kept"] + st["dropped"], st
    assert st["dropped"] == sum(res["dropped"].values()), res["dropped"]
    assert st["endpoints_unique"] <= st["kept"]
    assert st["hosts_unique"] <= st["endpoints_unique"]
    # همهٔ نقاطِ پایانی باید به سطر نگاشت شوند
    assert sum(len(v) for v in res["ep_to_lines"].values()) == st["kept"]




# ──────────────────────────────────────────────────────────────────────────────
# فاز B — لایهٔ L2 (`reachability.py`)
#
# این آزمون‌ها عمداً **بی‌شبکه** هستند. آزمونِ واحدی که به اینترنت وصل شود روی
# runnerِ CI ناپایدار است و شکستش چیزی دربارهٔ کد نمی‌گوید. پس رفتارِ شبکه با
# جایگزینیِ `asyncio.open_connection` ساخته می‌شود و آنچه سنجیده می‌شود
# *منطقِ* لایه است: شمارشِ خطاها، سقفِ نشانی، نگاشتِ نتیجه به کانفیگ، و
# مهم‌تر از همه: بلندشدنِ صدای کمبودِ fd.
#
# سنجش‌های شبکه‌ایِ واقعی جای دیگری‌اند و در سندِ ماژول با عدد آمده‌اند.
# ──────────────────────────────────────────────────────────────────────────────

class _FakeWriter:
    """سوکتِ قلابی که می‌شمارد آیا بسته شد یا نه."""

    def __init__(self, ledger):
        self._ledger = ledger
        self._ledger["opened"] += 1

    def close(self):
        self._ledger["closed"] += 1

    async def wait_closed(self):
        return None


def _patch_connect(monkey, behaviour, ledger=None):
    """`asyncio.open_connection` را با یک تابعِ معین جایگزین می‌کند.

    `behaviour(ip, port)` یکی از این‌ها را برمی‌گرداند/می‌اندازد:
        None            → اتصال موفق
        استثنا          → همان استثنا بالا می‌رود
    """
    import asyncio as _a
    led = ledger if ledger is not None else {"opened": 0, "closed": 0}

    async def fake(ip, port, *a, **kw):
        outcome = behaviour(ip, port)
        if isinstance(outcome, BaseException):
            raise outcome
        return object(), _FakeWriter(led)

    monkey.append((_a, "open_connection", _a.open_connection))
    _a.open_connection = fake
    return led


def _unpatch(monkey):
    for obj, name, orig in monkey:
        setattr(obj, name, orig)


def _patch_dns(monkey, mapping):
    """DNS را قطع می‌کند: هیچ آزمونی نباید به resolverِ واقعی وابسته باشد."""
    monkey.append((reachability, "resolve_hosts", reachability.resolve_hosts))
    reachability.resolve_hosts = lambda hosts: ({h: mapping.get(h, ()) for h in hosts}, 0.0)


def test_reachability_emfile_raises_instead_of_reporting_a_wrong_rate() -> None:
    """
    مهم‌ترین آزمونِ این ماژول.

    در سنجشِ واقعیِ فاز B، هم‌روندیِ ۱۲۰۰ باعثِ ۵٬۷۰۰ خطای EMFILE شد و
    فرآیند با **کدِ خروجِ ۰** گزارش داد «۱٫۱٪ کار می‌کنند» — در حالی که
    واقعیت ۴۸٫۰٪ بود. یک شکستِ خاموشِ ۴۴ برابری.

    پس کمبودِ fd باید استثنا باشد، نه یک عددِ کوچک در گزارش.
    """
    monkey = []
    try:
        _patch_dns(monkey, {"a.example": ("203.0.113.1",)})
        _patch_connect(monkey, lambda ip, p: OSError(24, "Too many open files"))
        raised = False
        try:
            reachability.check_endpoints([("a.example", 443)])
        except reachability.FileDescriptorExhaustion as exc:
            raised = True
            assert "EMFILE" in str(exc), str(exc)
        assert raised, "EMFILE must raise FileDescriptorExhaustion, not be reported"
    finally:
        _unpatch(monkey)

    # کنترلِ منفی: خطای *معمولیِ* شبکه نباید استثنا بیندازد
    monkey = []
    try:
        _patch_dns(monkey, {"a.example": ("203.0.113.1",)})
        _patch_connect(monkey, lambda ip, p: ConnectionRefusedError(111, "refused"))
        res = reachability.check_endpoints([("a.example", 443)])
        assert res["errors"][reachability.ERR_REFUSED] == 1, res["errors"]
    finally:
        _unpatch(monkey)


def test_reachability_closes_every_socket_it_opens() -> None:
    """
    نشتِ fd همان فروپاشی را از راهِ دیگری می‌سازد. پس شمارشِ باز و بسته
    باید برابر باشد — و این با شمارنده سنجیده می‌شود، نه با اعتماد.
    """
    monkey = []
    try:
        _patch_dns(monkey, {f"h{i}.example": ("203.0.113.1",) for i in range(20)})
        led = _patch_connect(monkey, lambda ip, p: None)
        reachability.check_endpoints([(f"h{i}.example", 443) for i in range(20)])
        assert led["opened"] == 20, led
        assert led["closed"] == led["opened"], led
    finally:
        _unpatch(monkey)


def test_reachability_raises_when_a_socket_is_left_open() -> None:
    """
    آزمونِ بالا شمارندهٔ *استاب* را می‌سنجد: «هرچه باز شد بسته شد». این
    خصوصیتِ فِیک است، نه خصوصیتِ ماژول. پس محافظِ واقعی — آن `raise` که
    نتیجه را باطل می‌کند — بی‌آزمون می‌ماند. (با mutation ثابت شد:
    برداشتنِ آن `raise` هیچ تستی را نشکست.) این‌جا خودِ محافظ سنجیده
    می‌شود.

    ⚠️ چرا این آزمون بازنویسی شد — و چرا نامش هم عوض شد (F-13) ────────────
    نسخهٔ پیشین `fd_count` را جایگزین می‌کرد و ناوردا را «رشدِ کلِ fdهای
    فرآیند» می‌گرفت. آن ناوردا با اجرا در **هر دو جهت** خطادار ثابت شد:

      • مثبتِ کاذب: یک `open(os.devnull)`ِ بی‌آزار در بازهٔ سنجش، اجرای
        سالم را باطل می‌کرد («‎4 open before, 5 after‏») در حالی که هیچ
        سوکتی نشت نکرده بود.
      • منفیِ کاذب: بستنِ دو fdِ بی‌ربط در همان بازه، دو سوکتِ **واقعاً**
        نشت‌کرده را پنهان می‌کرد و محافظ ساکت می‌ماند.

    پس سنجه به `socket_fd_count` منتقل شد. نامِ آزمون هم از
    `..._when_the_real_fd_count_grows` به `..._when_a_socket_is_left_open`
    عوض شد، چون نامِ قدیمی دیگر همان چیزی را نمی‌گفت که سنجیده می‌شود؛
    نگه‌داشتنش یک سندِ نادرست در فهرستِ آزمون‌ها باقی می‌گذاشت.
    `fd_count` هنوز آزموده می‌شود، ولی در نقشِ درستش: عددِ **گزارشی**.

    چهار حالت، چون محافظی که همیشه بیندازد هم به‌همان اندازه بی‌فایده است:
      ۱) بازماندنِ سوکت → استثنا، با پیامی جدا از پیامِ EMFILE.
      ۲) سوکتِ متوازن → بی‌استثنا، و اعدادِ `fd_*` همچنان در `stats`.
      ۳) نبودِ ‎/proc‏ (‎-1‏) → *نباید* نشتِ کاذب تلقی شود؛ ‎-1 → 4‏ عددی
         بزرگ‌تر است ولی هیچ نشتی را نشان نمی‌دهد. این همان شرطِ
         `sock_before >= 0` است.
      ۴) رشدِ کلِ fd با سوکتِ متوازن → **نباید** استثنا بدهد. این همان
         مثبتِ کاذبِ F-13 است و بی این بند، رگرسیون بی‌صدا برمی‌گردد.
    """
    # ۱) سوکتِ بازمانده → استثنا
    monkey = []
    grew = iter([4, 9])
    try:
        _patch_dns(monkey, {"a.example": ("203.0.113.1",)})
        _patch_connect(monkey, lambda ip, p: None)
        monkey.append((reachability, "socket_fd_count",
                       reachability.socket_fd_count))
        reachability.socket_fd_count = lambda: next(grew)
        msg = ""
        try:
            reachability.check_endpoints([("a.example", 443)])
        except reachability.FileDescriptorExhaustion as exc:
            msg = str(exc)
        assert msg, "بازماندنِ سوکت باید FileDescriptorExhaustion بیندازد"
        assert "socket leak" in msg, f"پیام باید نشتِ سوکت را نام ببرد: {msg!r}"
        assert "4" in msg and "9" in msg, f"پیام باید هر دو عدد را بدهد: {msg!r}"
        assert "5 socket descriptor" in msg, (
            f"پیام باید *اختلاف* را هم بدهد (9-4=5)، نه فقط دو عدد را، "
            f"وگرنه خواننده باید خودش تفریق کند: {msg!r}")
        assert "EMFILE" not in msg, (
            f"پیامِ نشت باید از پیامِ EMFILE جدا باشد، وگرنه علتِ خرابی "
            f"اشتباه تشخیص داده می‌شود: {msg!r}")
    finally:
        _unpatch(monkey)

    # ۲) کنترلِ منفی: سوکتِ متوازن → هیچ استثنایی، و اعدادِ گزارشی سرِ جا
    monkey = []
    same = iter([7, 7])
    try:
        _patch_dns(monkey, {"a.example": ("203.0.113.1",)})
        _patch_connect(monkey, lambda ip, p: None)
        monkey.append((reachability, "socket_fd_count",
                       reachability.socket_fd_count))
        reachability.socket_fd_count = lambda: next(same)
        res = reachability.check_endpoints([("a.example", 443)])
        assert res["stats"]["sock_before"] == 7, res["stats"]
        assert res["stats"]["sock_after"] == 7, res["stats"]
        # `fd_before`/`fd_after` حذف نشده‌اند: `pipeline.py` آن‌ها را در
        # `cascade.layers.l2` منتشر می‌کند و `health.json`ِ زنده داردشان.
        for k in ("fd_before", "fd_after"):
            assert k in res["stats"], (
                f"کلیدِ گزارشیِ «{k}» نباید با تغییرِ ناوردا حذف شود؛ "
                f"pipeline.py آن را می‌خواند: {sorted(res['stats'])}")
            assert isinstance(res["stats"][k], int), res["stats"][k]
    finally:
        _unpatch(monkey)

    # ۳) کنترلِ منفی: /proc نیست → -1، و -1 < 4 نباید «نشت» خوانده شود
    monkey = []
    noproc = iter([-1, 4])
    try:
        _patch_dns(monkey, {"a.example": ("203.0.113.1",)})
        _patch_connect(monkey, lambda ip, p: None)
        monkey.append((reachability, "socket_fd_count",
                       reachability.socket_fd_count))
        reachability.socket_fd_count = lambda: next(noproc)
        res = reachability.check_endpoints([("a.example", 443)])
        assert res["stats"]["sock_before"] == -1, res["stats"]
        assert ("a.example", 443) in res["open"], (
            "بی‌اطلاعی از شمارِ سوکت نباید سنجش را باطل کند")
    finally:
        _unpatch(monkey)

    # ۴) ★ بندِ ضدِ رگرسیونِ F-13 ★
    #    کلِ fd رشد کرده (‎4 → 99‏) ولی سوکت‌ها متوازن‌اند. این حالتِ
    #    «یک fdِ بی‌ربطِ باز در بازهٔ سنجش» است و **نباید** اجرای سالم را
    #    باطل کند. اگر روزی کسی ناوردا را به `fd_*` برگرداند، همین بند
    #    می‌شکند — که تمامِ هدفِ این بند است.
    monkey = []
    fd_grew = iter([4, 99])
    sock_flat = iter([2, 2])
    try:
        _patch_dns(monkey, {"a.example": ("203.0.113.1",)})
        _patch_connect(monkey, lambda ip, p: None)
        monkey.append((reachability, "fd_count", reachability.fd_count))
        monkey.append((reachability, "socket_fd_count",
                       reachability.socket_fd_count))
        reachability.fd_count = lambda: next(fd_grew)
        reachability.socket_fd_count = lambda: next(sock_flat)
        raised = ""
        try:
            res = reachability.check_endpoints([("a.example", 443)])
        except reachability.FileDescriptorExhaustion as exc:
            raised = str(exc)
        assert not raised, (
            f"رشدِ کلِ fd با سوکتِ متوازن «نشت» نیست و نباید سنجش را باطل "
            f"کند؛ این همان مثبتِ کاذبِ F-13 است: {raised!r}")
        assert res["stats"]["fd_before"] == 4, res["stats"]
        assert res["stats"]["fd_after"] == 99, res["stats"]
        assert ("a.example", 443) in res["open"], res["open"]
    finally:
        _unpatch(monkey)


def test_reachability_socket_leak_is_seen_even_when_total_fds_are_flat() -> None:
    """
    نیمهٔ دومِ F-13 — **منفیِ کاذب**.

    اختلافِ کلِ fd الکی دوسویه است: اگر در همان بازه یک fdِ بی‌ربط بسته
    شود، یک سوکتِ واقعاً نشت‌کرده اختلاف را صفر می‌کند و از کنارِ گارد
    می‌گذرد. با اجرا سنجیده شد: ۲ سوکتِ نشت‌کرده در برابرِ ۲ fdِ بسته‌شده
    ⇒ `fd 6 → 6`، و محافظِ قدیمی **ساکت** ماند.

    این‌جا همان سناریو با استاب بازسازی می‌شود: کلِ fd ثابت، سوکت‌ها
    افزایشی. ناوردای درست باید بگیردش.

    چرا این آزمون جدا از آزمونِ بالاست: بندِ (۴) آن‌جا ثابت می‌کند «کلِ
    بالا، سوکتِ ثابت ⇒ سکوت». این آزمون قرینه‌اش را ثابت می‌کند: «کلِ
    ثابت، سوکتِ بالا ⇒ فریاد». دو جهتِ مستقل، و هیچ‌یک دیگری را پوشش
    نمی‌دهد.
    """
    monkey = []
    fd_flat = iter([6, 6])
    sock_grew = iter([0, 2])
    try:
        _patch_dns(monkey, {"a.example": ("203.0.113.1",)})
        _patch_connect(monkey, lambda ip, p: None)
        monkey.append((reachability, "fd_count", reachability.fd_count))
        monkey.append((reachability, "socket_fd_count",
                       reachability.socket_fd_count))
        reachability.fd_count = lambda: next(fd_flat)
        reachability.socket_fd_count = lambda: next(sock_grew)
        msg = ""
        try:
            reachability.check_endpoints([("a.example", 443)])
        except reachability.FileDescriptorExhaustion as exc:
            msg = str(exc)
        assert msg, (
            "نشتِ سوکت با کلِ fdِ ثابت باید دیده شود؛ سکوت در این حالت "
            "همان منفیِ کاذبِ F-13 است")
        assert "socket leak" in msg, msg
        assert "2 socket descriptor" in msg, (
            f"پیام باید اختلافِ سوکت (۲) را بگوید: {msg!r}")
        assert "6" in msg, (
            f"پیام باید عددِ کلِ fd را هم نشان بدهد تا خواننده ببیند چرا "
            f"سنجهٔ کل کور بود: {msg!r}")
    finally:
        _unpatch(monkey)


def test_reachability_socket_counter_ignores_non_socket_descriptors() -> None:
    """
    درستیِ خودِ `socket_fd_count` — بی این، دو آزمونِ بالا فقط استاب را
    می‌سنجند و نه واقعیت را.

    با fdهای **واقعی** سنجیده می‌شود، نه با استاب:
      • باز کردنِ ۳ پروندهٔ معمولی باید شمارِ سوکت را **دست‌نخورده** بگذارد
        (و شمارِ کل را بالا ببرد — پس آزمون تهی نیست).
      • باز کردنِ ۵ سوکت باید شمار را دقیقاً ۵ بالا ببرد.
      • بستنِ همه باید به خطِ پایه برگردد.
    """
    import socket as _s

    base_sock = reachability.socket_fd_count()
    base_all = reachability.fd_count()
    if base_sock < 0:
        return                      # ‎/proc‏ نیست؛ این آزمون بی‌معنا می‌شود

    regs = [open(os.devnull, "rb") for _ in range(3)]
    try:
        assert reachability.socket_fd_count() == base_sock, (
            "پروندهٔ معمولی نباید شمارِ سوکت را تغییر بدهد — دقیقاً همین "
            "خطا مثبتِ کاذبِ F-13 را می‌ساخت")
        assert reachability.fd_count() > base_all, (
            "شمارِ کل باید بالا رفته باشد، وگرنه این آزمون چیزی را "
            "نمی‌سنجد (کنترلِ تهی‌نبودن)")
        socks = [_s.socket(_s.AF_INET, _s.SOCK_STREAM) for _ in range(5)]
        try:
            assert reachability.socket_fd_count() == base_sock + 5, (
                f"۵ سوکت باید شمار را ۵ بالا ببرد: "
                f"{reachability.socket_fd_count()} در برابرِ {base_sock}+5")
        finally:
            for s in socks:
                s.close()
        assert reachability.socket_fd_count() == base_sock, (
            "پس از بستنِ سوکت‌ها باید به خطِ پایه برگردد")
    finally:
        for f in regs:
            f.close()
    assert reachability.socket_fd_count() == base_sock, (
        f"پس از بستنِ همهٔ پرونده‌ها هم باید خطِ پایه باشد: "
        f"{reachability.socket_fd_count()} در برابرِ {base_sock}")


def test_reachability_probes_up_to_the_address_cap_not_just_the_first() -> None:
    """
    سنجشِ واقعی: ۴۳۹ میزبان بیش از یک نشانی دارند و «فقط نشانیِ اول»
    ۲۱ نقطه از ۴۱۱ (۵٫۱٪) را از دست می‌داد. سقفِ ۳ آن‌ها را بازمی‌گرداند.

    این آزمون قاعده را قفل می‌کند: نشانیِ دوم و سوم *واقعاً* آزموده شوند،
    و نشانیِ چهارم *واقعاً* نه.
    """
    seen = []
    monkey = []
    try:
        _patch_dns(monkey, {"multi.example": ("203.0.113.1", "203.0.113.2",
                                              "203.0.113.3", "203.0.113.4")})

        def behave(ip, port):
            seen.append(ip)
            # تنها نشانیِ سوم باز است: اگر فقط اولی آزموده شود، نتیجه «بسته»
            return None if ip == "203.0.113.3" else ConnectionRefusedError(111, "x")

        _patch_connect(monkey, behave)
        res = reachability.check_endpoints([("multi.example", 443)])
        assert ("multi.example", 443) in res["open"], res["closed"]
        assert len(seen) == reachability.ADDR_CAP, seen
        assert "203.0.113.4" not in seen, "the cap must actually cap"
    finally:
        _unpatch(monkey)


def test_reachability_distinguishes_refusal_from_timeout_and_dns_failure() -> None:
    """
    سه شکستِ متفاوت با سه معنای متفاوت:
      رد شد   → سرور زنده است، این درگاه نه
      مهلت    → چیزی جواب نداد (فیلترینگ یا میزبانِ مرده)
      DNS     → اصلاً نامی برای وصل‌شدن نبود
    یکی‌کردنشان یعنی نابودیِ تنها نشانه‌ای که سرورِ زنده را لو می‌دهد.
    """
    import asyncio
    monkey = []
    try:
        _patch_dns(monkey, {"r.example": ("203.0.113.1",),
                            "t.example": ("203.0.113.2",),
                            "d.example": ()})

        def behave(ip, port):
            if ip == "203.0.113.1":
                return ConnectionRefusedError(111, "refused")
            return asyncio.TimeoutError()

        _patch_connect(monkey, behave)
        res = reachability.check_endpoints(
            [("r.example", 443), ("t.example", 443), ("d.example", 443)])
        e = res["errors"]
        assert e[reachability.ERR_REFUSED] == 1, e
        assert e[reachability.ERR_TIMEOUT] == 1, e
        assert e[reachability.ERR_DNS] == 1, e
        assert e[reachability.ERR_OTHER] == 0, e
        assert res["stats"]["open"] == 0, res["stats"]
    finally:
        _unpatch(monkey)


def test_reachability_error_keys_are_always_present_even_at_zero() -> None:
    """کلیدهای خطا قراردادِ `health.json` هستند؛ ظاهرشدنِ شرطی = حدس‌زنیِ مصرف‌کننده."""
    monkey = []
    try:
        _patch_dns(monkey, {"a.example": ("203.0.113.1",)})
        _patch_connect(monkey, lambda ip, p: None)
        res = reachability.check_endpoints([("a.example", 443)])
        assert set(res["errors"]) == set(reachability.ALL_ERRORS), res["errors"]
        assert res["errors"][reachability.ERR_EMFILE] == 0
    finally:
        _unpatch(monkey)


def test_reachability_maps_open_endpoints_back_to_every_config_line() -> None:
    """
    L2 روی نقطهٔ پایانی کار می‌کند ولی خروجیِ منتشرشده کانفیگ است. اگر
    نگاشتِ برگشتی بشکند، چند کانفیگِ سالم بی‌صدا حذف می‌شوند — دقیقاً همان
    صرفه‌جوییِ ۱۲٫۹۲ درصدیِ L0 به زیان درست می‌شود.
    """
    monkey = []
    try:
        _patch_dns(monkey, {"open.example": ("203.0.113.1",),
                            "shut.example": ("203.0.113.9",)})
        _patch_connect(monkey, lambda ip, p:
                       None if ip == "203.0.113.1"
                       else ConnectionRefusedError(111, "x"))
        lines = [
            "# header",
            "trojan://pw@open.example:443#A",
            "trojan://pw2@open.example:443#B",     # همان نقطهٔ پایانی
            "trojan://pw@shut.example:443#C",
        ]
        res = reachability.check_lines(lines)
        assert res["stats"]["configs_in"] == 3, res["stats"]
        assert res["stats"]["configs_open"] == 2, res["stats"]
        assert len(res["line_delay"]) == len(res["kept_open"])
        assert all("open.example" in ln for ln in res["kept_open"]), res["kept_open"]
    finally:
        _unpatch(monkey)


def test_reachability_resolver_accepts_ipv6_only_hosts() -> None:
    """
    `geo.resolve_all` عمداً AF_INET است (پایگاهِ کشور IPv4 است). اگر L2 به
    آن واگذار می‌شد، میزبانِ فقط-IPv6 «حل‌نشده» به حساب می‌آمد.

    دادهٔ زندهٔ همین مخزن یک نمونه دارد و در ۳ تکرار از ۳ تکرار فقط IPv6
    داشت. پس این آزمون بی‌شبکه فقط قاعده را قفل می‌کند: خودِ ماژول نباید
    خانوادهٔ نشانی را محدود کند.
    """
    import ast
    import inspect
    src = inspect.getsource(reachability._resolve_one)
    tree = ast.parse(src.strip())
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert "AF_INET" not in names, \
        "L2 must not restrict the address family; a v6-only host exists in the data"
    assert "AF_INET6" not in names, "nor the other way round"
    # کنترلِ منفی: مرتب‌سازی هم باید حاضر باشد، وگرنه «سه نشانیِ اول» مسابقه است
    assert "sorted" in src, "addresses must be sorted for reproducibility"


def test_reachability_concurrency_stays_under_the_measured_fd_ceiling() -> None:
    """
    ۸۰۰ سقفِ سنجیده‌شده است، نه عددِ دلبخواه: در ۱۲۰۰ اندازه‌گیری فرو ریخت.
    اگر کسی این عدد را بالا ببرد، باید آگاهانه باشد.
    """
    assert reachability.CONCURRENCY <= 1000, reachability.CONCURRENCY
    assert reachability.headroom_warning(10) is None
    assert reachability.headroom_warning(1000000) is not None, \
        "an absurd concurrency must warn before the run, not after the damage"



# ──────────────────────────────────────────────────────────────────────────────
# فاز B — دروازهٔ اعتبارسنجی برای دسته‌های تازه (`validate.py`)
#
# سه دستهٔ verified/ fast/ secure/ هنوز تولید نمی‌شوند. خطرِ واقعی این است که
# افزودنشان به دروازه، دروازه را *همین حالا* بشکند (چون `ok` شرطِ
# `missing == 0` دارد) یا برعکس، آن‌قدر نرم شود که دستهٔ خرابِ حاضر بی‌صدا
# منتشر شود. این آزمون‌ها هر دو سر را قفل می‌کنند.
# ──────────────────────────────────────────────────────────────────────────────

def test_validate_knows_the_phase_b_categories() -> None:
    for cat in ("verified", "fast", "secure"):
        assert cat in validate.CATEGORIES, \
            f"{cat}/ is a published directory; the gate must know it"
    # کنترلِ منفی: دسته‌های اصلی نباید در فهرستِ اختیاری بیفتند
    for cat in ("all", "heavy", "light"):
        assert cat in validate.CORE_CATEGORIES, cat
        assert cat not in validate.OPTIONAL_CATEGORIES, \
            f"{cat}/ is always produced; excusing it would let the gate pass " \
            f"with zero configs"


def test_validate_optional_category_absence_does_not_break_the_gate() -> None:
    """
    سنجیده شد: پیش از تفکیک، ۶ بررسی و rc=0؛ با افزودنِ سادهٔ سه دسته به
    همان تاپل، ۶ موردِ `missing` و rc=1 — یعنی انتشار می‌ایستاد پیش از
    آنکه کدِ تولیدکنندهٔ آن دسته‌ها نوشته شود.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        for cat in validate.CORE_CATEGORIES:
            os.makedirs(os.path.join(root, cat))
            with open(os.path.join(root, cat, "singbox.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"outbounds": [{"type": "direct", "tag": "d"}]}, f)
            with open(os.path.join(root, cat, "clash.yaml"), "w",
                      encoding="utf-8") as f:
                yaml.safe_dump({"proxies": [{"name": "n", "type": "socks5",
                                             "server": "1.2.3.4", "port": 1080}]}, f)
        rep = validate.validate_outputs(root)
        assert sorted(rep["absent_optional"]) == ["fast", "google", "iran", "meta",
                                                  "secure", "verified"], \
            rep["absent_optional"]
        assert rep["summary"]["missing"] == 0, rep["summary"]
        assert rep["ok"] is True, rep


def test_validate_present_but_broken_optional_category_fails_the_gate() -> None:
    """
    نیمهٔ دومِ قاعده، و مهم‌ترش: «اختیاری» یعنی «ممکن است نباشد»، نه
    «اگر خراب بود اشکالی ندارد». یک `verified/` خراب باید انتشار را ببندد.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        for cat in validate.CORE_CATEGORIES:
            os.makedirs(os.path.join(root, cat))
            with open(os.path.join(root, cat, "singbox.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"outbounds": [{"type": "direct", "tag": "d"}]}, f)
            with open(os.path.join(root, cat, "clash.yaml"), "w",
                      encoding="utf-8") as f:
                yaml.safe_dump({"proxies": [{"name": "n", "type": "socks5",
                                             "server": "1.2.3.4", "port": 1080}]}, f)
        # دایرکتوریِ حاضر ولی نیمه‌نوشته: singbox هست، clash نیست
        os.makedirs(os.path.join(root, "verified"))
        with open(os.path.join(root, "verified", "singbox.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"outbounds": [{"type": "direct", "tag": "d"}]}, f)

        rep = validate.validate_outputs(root)
        assert "verified" not in rep["absent_optional"], rep["absent_optional"]
        assert rep["results"]["verified"]["clash"]["status"] == "missing", \
            rep["results"]["verified"]
        assert rep["ok"] is False, "a half-written category must fail the gate"


def test_validate_always_checks_every_core_category() -> None:
    """
    ناوردا: دستهٔ اصلی هرگز از بررسی رد نمی‌شود، حتی وقتی غایب است — در آن
    حالت `missing` می‌شود و دروازه می‌شکند. اگر روزی `all/` در مسیرِ
    «تولیدنشده» بیفتد، دروازه با صفر کانفیگ سبز می‌ماند.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, "all"))
        with open(os.path.join(root, "all", "singbox.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"outbounds": [{"type": "direct", "tag": "d"}]}, f)
        with open(os.path.join(root, "all", "clash.yaml"), "w",
                  encoding="utf-8") as f:
            yaml.safe_dump({"proxies": [{"name": "n", "type": "socks5",
                                         "server": "1.2.3.4", "port": 1080}]}, f)
        # heavy/ و light/ عمداً ساخته نمی‌شوند
        rep = validate.validate_outputs(root)
        for cat in validate.CORE_CATEGORIES:
            assert cat in rep["results"], f"{cat} must stay checked, not excused"
            assert cat not in rep["absent_optional"]
        assert rep["summary"]["missing"] == 4, rep["summary"]
        assert rep["ok"] is False



def _xray_knife_install_step() -> dict:
    """گامِ نصبِ xray-knife را از خودِ ورک‌فلو برمی‌گرداند.

    YAML پارس می‌شود، نه grepِ متنِ خام: کامنت‌های این فایل عمداً دلیلِ هر
    تصمیم را می‌نویسند، و آزمونی که رشته را در متنِ خام بجوید، با یک جملهٔ
    توضیحی هم سبز می‌شود بی‌آنکه گامی واقعاً وجود داشته باشد.
    """
    doc = yaml.safe_load(_workflow_text())
    for step in doc["jobs"]["aggregate"]["steps"]:
        if "Install xray-knife" in (step.get("name") or ""):
            return step
    raise AssertionError("no xray-knife install step in the workflow")


def test_workflow_installs_xray_knife_pinned_to_the_measured_version():
    """لایهٔ L3 بدونِ این ابزار وجود ندارد، و بدونِ pin قراردادش می‌شکند.

    چرا نسخه قفل است: خروجیِ CSVِ نسخهٔ ۱۰٫۱٫۱ پانزده ستون دارد و وضعیتِ
    غیرمستندِ `semi-passed` را تولید می‌کند. اگر upstream ستون‌ها را عوض کند،
    دستهٔ `verified/` بی‌صدا اشتباه پر می‌شود — نه با خطا، که بدترین حالت است.
    """
    step = _xray_knife_install_step()
    env = step.get("env") or {}
    assert env.get("XRAY_KNIFE_VERSION") == "10.1.1", \
        "the version must be pinned to the one whose CSV schema was measured"
    run = step["run"]
    # نسخه باید از همان متغیر ساخته شود، نه به‌صورتِ رشتهٔ ثابتِ دوم
    assert "${XRAY_KNIFE_VERSION}" in run, \
        "the download URL must derive from the pinned version variable"
    assert "lilendian0x00/xray-knife/releases/download" in run, \
        "the binary must come from the upstream release, not a mirror"


def test_workflow_verifies_both_the_xray_knife_archive_and_binary():
    """pinِ نسخه به‌تنهایی کافی نیست: assetِ یک انتشار قابلِ جای‌گزینی است.

    دو checksum لازم است، نه یکی:
      • sha256ِ آرشیو  → دانلودِ دست‌کاری‌شده را می‌گیرد
      • sha256ِ باینری → cacheِ خراب/آلوده را می‌گیرد، که آرشیو هرگز نمی‌بیند
    هر دو مقدار با فایلِ `.dgst`ِ رسمیِ upstream تطبیق داده شده‌اند.

    ⚠️ چرا «حضورِ رشته» سنجیده نمی‌شود: نگارشِ نخستِ این آزمون فقط بررسی
    می‌کرد که `$XRAY_KNIFE_ZIP_SHA256` جایی در متن هست و `exit 1` جایی هست.
    آزمونِ جهش نشانش داد که آن نگارش توخالی است: با تبدیلِ شرطِ آرشیو به
    `if false; then` سوئیت **سبز ماند**، چون رشته در پیامِ خطا هم بود و
    `exit 1` در شاخهٔ دیگر هم بود. پس اینجا خودِ *شرطِ مقایسه* و *بدنهٔ همان
    شرط* سنجیده می‌شود، نه حضورِ واژه‌ها.
    """
    step = _xray_knife_install_step()
    env = step.get("env") or {}
    assert env.get("XRAY_KNIFE_ZIP_SHA256") == \
        "39696103eb99b4cb55ae5d2c2456210d826f4bbcf0f89e298a05fb5fb82f09e5"
    assert env.get("XRAY_KNIFE_BIN_SHA256") == \
        "a3b10a40ccaf423d96836f9606ffec8b2e5f4fce36375eac1aadc10ba9c58034"
    run = step["run"]
    code = [ln for ln in run.splitlines() if not ln.strip().startswith("#")]
    assert run.count("sha256sum") >= 2, \
        "both the archive and the extracted binary must be hashed"

    # هر دو digest باید در یک شرطِ *واقعیِ نامساوی* به کار روند، و بدنهٔ آن
    # شرط باید job را بشکند. تابعِ کمکی هر دو را با هم می‌سنجد، چون جدا
    # سنجیدن‌شان همان سوراخی است که جهشِ m5 از آن گذشت.
    def _guarded(var: str) -> None:
        hits = [i for i, ln in enumerate(code)
                if var in ln and "!=" in ln and ln.strip().startswith("if ")]
        assert hits, (f"{var} must be compared with `!=` inside an `if`, "
                      f"not merely printed in a message")
        for i in hits:
            body = code[i + 1:i + 8]
            assert any("exit 1" in b for b in body), (
                f"the branch guarding {var} must `exit 1`; a warning would let "
                f"the job go green with an unverified binary")

    _guarded("$XRAY_KNIFE_ZIP_SHA256")
    _guarded("$XRAY_KNIFE_BIN_SHA256")


def test_workflow_verifies_the_xray_knife_binary_even_on_a_cache_hit():
    """این ظریف‌ترین بخشِ گام است و عمداً قفل شده.

    اگر تأییدِ باینری داخلِ شاخهٔ «اگر فایل نبود، دانلود کن» می‌بود، یک cacheِ
    آلوده کاملاً از کنترل می‌گشت و L3 با باینریِ ناشناس اجرا می‌شد. سنجش با
    یک cacheِ آلودهٔ ساختگی: خروج ۱ و فایلِ خراب پاک شد.
    """
    run = _xray_knife_install_step()["run"]
    lines = [ln.rstrip() for ln in run.splitlines()]

    # عمقِ تودرتویی را می‌شماریم، نه «بعد از نخستین fi بودن» را. تفاوت مهم
    # است: بلوکِ دانلود خودش یک `if`ِ داخلی برای checksumِ آرشیو دارد، پس
    # آزمونِ ساده‌ترِ «پس از نخستین fi» با یک رگرسیونِ واقعی هم سبز می‌ماند.
    # آزمونِ درست این است: مقایسهٔ باینری باید در عمقِ صفر باشد، یعنی هیچ
    # شرطی احاطه‌اش نکرده باشد.
    depth = 0
    depth_at = {}
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s == "fi":
            depth -= 1
        depth_at[i] = depth
        if s.startswith("if ") and s.endswith("then"):
            depth += 1
    assert depth == 0, f"unbalanced if/fi in the step body (ends at {depth})"

    bin_check = [i for i, ln in enumerate(lines)
                 if "$XRAY_KNIFE_BIN_SHA256" in ln and "sha256sum" not in ln]
    assert bin_check, "the binary digest must be compared somewhere"
    guard = min(bin_check)
    assert depth_at[guard] == 0, (
        "the binary checksum comparison must sit at the top level of the "
        "script, outside the `if [ ! -f $BIN ]` download branch — otherwise a "
        f"poisoned cache is never checked (found at nesting depth "
        f"{depth_at[guard]})")
    # و فایلِ ردشده باید حذف شود تا اجرای بعدی همان cacheِ خراب را نبیند
    assert 'rm -f "$BIN"' in run, \
        "a rejected binary must be deleted so the next run re-downloads"


def test_workflow_uses_the_xray_knife_flag_that_actually_exists():
    """آزمونِ زنده: `xray-knife version` خطای «unknown command» می‌دهد.

    پرچمِ درست `--version` است. اگر گام زیرفرمانِ نادرست را صدا می‌زد، با
    `set -e` کلِ job شکست می‌خورد — و آن شکست شبیهِ «ابزار خراب است» به نظر
    می‌رسید، نه «دستور اشتباه است».

    ⚠️ چرا کامنت‌ها حذف می‌شوند: نخستین نگارشِ این آزمون کلِ بدنهٔ `run:` را
    می‌کاوید و شکست خورد — ولی تنها تطبیق، *همین کامنت* بود که خروجیِ
    سنجیده‌شدهٔ ابزار («xray-knife version 10.1.1») را ثبت می‌کند. آن یک
    مثبتِ کاذب بود: ادعا دربارهٔ دستورهای اجرایی است، نه دربارهٔ مستندسازی.
    همین اصل در `test_workflow_never_uses_maxmind_...` هم به کار رفته: آزمونی
    که واژه را در متنِ خام ممنوع کند، مستندسازیِ درست را جریمه می‌کند.
    """
    import re as _re
    run = _xray_knife_install_step()["run"]
    assert "--version" in run, "the tool exposes --version, not a subcommand"
    code = "\n".join(ln for ln in run.splitlines()
                     if not ln.strip().startswith("#"))
    assert "--version" in code, \
        "the --version call must be real code, not only mentioned in a comment"
    assert not _re.search(r'xray-knife"?\s+version(\s|$)', code), \
        "`xray-knife version` is not a valid command in v10.1.1"


def test_workflow_caches_xray_knife_keyed_by_its_checksum():
    """۲۰ مگابایت × ۹۶ اجرا در روز، همان استدلالی که برای GeoIP به کار رفت.

    کلید شاملِ خودِ checksum است، پس تغییرِ pin به‌طورِ خودکار cache را
    بی‌اعتبار می‌کند و هیچ گامِ دستی‌ای فراموش نمی‌شود.
    """
    doc = yaml.safe_load(_workflow_text())
    caches = [s for s in doc["jobs"]["aggregate"]["steps"]
              if str(s.get("uses", "")).startswith("actions/cache")
              and "xray-knife" in str((s.get("with") or {}).get("path", ""))]
    assert caches, "the 57 MB binary must be cached, not re-downloaded 96×/day"
    key = str((caches[0].get("with") or {}).get("key", ""))
    assert "a3b10a40ccaf423d96836f9606ffec8b2e5f4fce36375eac1aadc10ba9c58034" in key, \
        "the cache key must embed the binary digest so re-pinning invalidates it"
    # مسیرِ cache باید gitignore شده باشد، وگرنه ۵۷ مگابایت commit می‌شود
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, ".gitignore"), encoding="utf-8") as f:
        assert ".cache/" in f.read(), ".cache/ must stay gitignored"



# ──────────────────────────────────────────────────────────────────────────────
# B4 — لایهٔ L3 (`realtest.py`): داوریِ سطر، تجزیهٔ CSV، و بستنِ مسیرهای قفل
#
# هر تستِ زیر به یک **سنجشِ زنده** گره خورده، نه به یک حدس. مرجعِ عددها
# سرشماریِ کاملِ ۳٬۸۴۵ سطری است (۴۴۹ passed · ۵۵ semi-passed · ۳٬۲۵۴ failed ·
# ۸۷ broken = ۵۰۴ موفق).
# ──────────────────────────────────────────────────────────────────────────────

#: سرآیندِ راستینِ CSV، برای ساختنِ ورودیِ تستی
_L3_HEADER = ("link,status,reason,tls,ip,delay,code,download,upload,"
              "location,ttfb,connect_time,success,total,endpoints")


class _FakeXk:
    """
    یک «xray-knife»ِ قلابی برای آزمونِ **رفتاریِ** آفلاین.

    چرا لازم است؟ چون آزمونِ جهش (m12/m17/m21) نشان داد تست‌هایی که فقط
    متنِ کد را می‌خوانند توخالی‌اند: با `if False:` رشتهٔ موردِ نظر هنوز در
    کد هست و تست سبز می‌ماند. تنها راهِ اثباتِ *رفتار*، اجرای واقعیِ
    `run_test` است — ولی بی نیاز به شبکه و بی نیاز به باینریِ ۵۷ مگابایتی.

    این شیم یک اسکریپتِ پوسته است که:
      • آرگومان‌های خود را در `argv.log` می‌نویسد (برای بازرسیِ پرچم‌ها)
      • اگر `csv_text` داده شده باشد، آن را در مسیرِ `-o` می‌نویسد
      • اگر `csv_text` تهی باشد، **هیچ فایلی نمی‌سازد** ولی `rc=0` می‌دهد —
        یعنی همان رفتارِ سنجیده‌شدهٔ «پوشهٔ والدِ ناموجود»
      • اگر `dedup_to` داده شود، فقط همان تعداد سطر می‌نویسد — یعنی همان
        رفتارِ سنجیده‌شدهٔ `--max-passed` (خروجیِ ناقص)
    """

    def __init__(self, csv_text: str | None = None, rc: int = 0,
                 rows_from_input: bool = False) -> None:
        self.csv_text = csv_text
        self.rc = rc
        self.rows_from_input = rows_from_input
        self.dir = ""
        self.binary = ""

    def __enter__(self) -> "_FakeXk":
        import stat
        import tempfile
        self.dir = tempfile.mkdtemp(prefix="fakexk_")
        self.binary = os.path.join(self.dir, "xray-knife")
        payload = os.path.join(self.dir, "payload.csv")
        if self.csv_text is not None:
            with open(payload, "w", encoding="utf-8") as fh:
                fh.write(self.csv_text)
        # اسکریپت عمداً ساده است: هرچه کمتر منطق، کمتر جای اشتباهِ خودِ شیم
        script = [
            "#!/bin/sh",
            'printf "%s\\n" "$@" > "$(dirname "$0")/argv.log"',
            "OUT=''",
            "while [ $# -gt 0 ]; do",
            '  if [ "$1" = "-o" ]; then OUT="$2"; fi',
            '  if [ "$1" = "-f" ]; then IN="$2"; fi',
            "  shift",
            "done",
            'echo "🎉 Results have been saved to $OUT"',
        ]
        if self.csv_text is not None:
            if self.rows_from_input:
                # یک سطرِ CSV برای هر لینکِ *یکتای* ورودی — همان کاری که
                # ابزارِ واقعی می‌کند («Removed N duplicate config link(s)»)
                script += [
                    f'head -1 "{payload}" > "$OUT"',
                    'sort -u "$IN" | while IFS= read -r L; do',
                    '  [ -n "$L" ] || continue',
                    '  printf "%s,passed,,tls,9.9.9.9,120,204,0,0,US,119,8,'
                    '1,1,cp.cloudflare.com=ok(120ms)\\n" "$L" >> "$OUT"',
                    "done",
                ]
            else:
                script += [f'cp "{payload}" "$OUT"']
        script += [f"exit {int(self.rc)}"]
        with open(self.binary, "w", encoding="utf-8") as fh:
            fh.write("\n".join(script) + "\n")
        os.chmod(self.binary, os.stat(self.binary).st_mode | stat.S_IEXEC)
        return self

    def __exit__(self, *exc: object) -> None:
        import shutil as _shutil
        _shutil.rmtree(self.dir, ignore_errors=True)

    def input(self, *links: str) -> str:
        """یک فایلِ ورودی با لینک‌های داده‌شده می‌سازد و مسیرش را می‌دهد."""
        path = os.path.join(self.dir, "in.txt")
        with open(path, "w", encoding="utf-8") as fh:
            for link in links:
                fh.write(link + "\n")
        return path

    def argv(self) -> list:
        """آرگومان‌هایی که واقعاً به فرزند رسیدند."""
        path = os.path.join(self.dir, "argv.log")
        if not os.path.isfile(path):
            return []
        with open(path, encoding="utf-8") as fh:
            return [ln.rstrip("\n") for ln in fh if ln.strip()]


def _l3_row(link: str = "vless://x@1.2.3.4:443#a", status: str = "passed",
            reason: str = "", tls: str = "tls", ip: str = "9.9.9.9",
            delay: str = "120", code: str = "204", location: str = "US",
            ttfb: str = "119", connect_time: str = "8",
            success: str = "1", total: str = "1",
            endpoints: str = "cp.cloudflare.com=ok(120ms)") -> str:
    """یک سطرِ CSV با شکلِ *دقیقاً* سنجیده‌شده؛ هر ستون قابلِ بازنویسی."""
    import csv as _csv
    import io as _io
    buf = _io.StringIO()
    _csv.writer(buf, lineterminator="").writerow(
        [link, status, reason, tls, ip, delay, code, "0", "0", location,
         ttfb, connect_time, success, total, endpoints])
    return buf.getvalue()


def _l3_csv(*rows: str) -> str:
    return _L3_HEADER + "\n" + "\n".join(rows) + "\n"


def test_realtest_accepts_semi_passed_because_it_means_rip_failed() -> None:
    """
    `semi-passed` باید **پذیرفته** شود — و این اصلاحِ پلنِ خودِ ما است.

    پلنِ اولیه ردکردنش را خواسته بود، بر پایهٔ متنِ راهنما نه داده. سنجشِ
    ۵۵ سطرِ `semi-passed` در سرشماریِ کامل، با صفر استثنا: `success == total`،
    `code == 204`، `endpoints=...ok(NNNms)`، `reason == "ip_info_failed"`،
    و `ip`/`location` برابرِ رشتهٔ `null`. یعنی پروکسی کامل کار کرده و فقط
    جست‌وجویِ *اختیاریِ* اطلاعاتِ IP شکست خورده. ردکردنش ۵۵ کانفیگِ سالم
    (۱۰٫۹٪ از خروجیِ نهایی) را خاموشانه دور می‌ریخت.
    """
    semi = {"status": "semi-passed", "reason": "ip_info_failed",
            "ip": "null", "location": "null", "delay": "101", "code": "204",
            "success": "1", "total": "1",
            "endpoints": "cp.cloudflare.com=ok(101ms)"}
    assert realtest.is_row_genuinely_ok(semi), (
        "semi-passed must be accepted: measured on 55/55 rows it means the "
        "proxy worked and only the optional --rip lookup failed")
    assert "semi-passed" in realtest.OK_STATUSES, \
        "OK_STATUSES must carry semi-passed, not only passed"
    # و location برای این سطرها None است، نه رشتهٔ "null"
    assert realtest.row_location(semi) is None, \
        "the literal string 'null' must not leak out as a country code"


def test_realtest_rejects_broken_rows_whose_success_equals_total() -> None:
    """
    سوراخِ واقعیِ قفل: سطرهای `broken` مقدارِ `success=0, total=0` دارند، پس
    شرطِ `success == total` برایشان **درست** است (۰ == ۰).

    سنجش: هر ۸۷ سطرِ `broken` در سرشماری این شرط را برآورده می‌کنند. بی
    شرطِ `total >= 1` همه‌شان «موفق» شمرده می‌شدند. این تست همان سوراخ را
    قفل می‌کند.
    """
    broken = {"status": "broken",
              "reason": "infra/conf: failed to build outbound handler",
              "ip": "null", "location": "null", "delay": "-1", "code": "-1",
              "success": "0", "total": "0", "endpoints": ""}
    assert broken["success"] == broken["total"], \
        "this fixture must reproduce the real hole: success == total (0 == 0)"
    assert not realtest.is_row_genuinely_ok(broken), (
        "a broken row satisfies success == total; only `total >= 1` keeps it "
        "out. All 87 broken rows in the census have total=0")
    # و همان سطر با total=0 ولی status موفق هم باید رد شود
    sneaky = dict(broken, status="passed", code="204")
    assert not realtest.is_row_genuinely_ok(sneaky), \
        "total=0 must be rejected regardless of the status label"


def test_realtest_requires_a_successful_http_code() -> None:
    """
    کدِ HTTP باید در بازهٔ موفق باشد. سنجش: تنها دو مقدار در سرشماری دیده
    شد — `204` روی هر ۵۰۴ سطرِ موفق و `-1` روی هر ۳٬۳۴۱ سطرِ ناموفق.
    """
    ok = {"status": "passed", "success": "1", "total": "1", "code": "204"}
    assert realtest.is_row_genuinely_ok(ok)
    for bad_code in ("-1", "0", "403", "500", "null", "", "abc"):
        row = dict(ok, code=bad_code)
        assert not realtest.is_row_genuinely_ok(row), \
            f"code={bad_code!r} is not a successful response"


def test_realtest_rejects_partial_endpoint_success() -> None:
    """
    اگر بخشی از نقاطِ پایانی موفق شده باشند (`success < total`) سطر پذیرفته
    نمی‌شود. سنجش: هر ۳٬۲۵۴ سطرِ `failed` الگویِ `success=0, total=1` دارند.
    """
    row = {"status": "passed", "success": "1", "total": "3", "code": "204"}
    assert not realtest.is_row_genuinely_ok(row), \
        "success must equal total; 1 of 3 endpoints is not a working config"
    assert realtest.is_row_genuinely_ok(dict(row, success="3"))


def test_realtest_guard_reproduces_the_measured_census_exactly() -> None:
    """
    قفلِ عددی باید دقیقاً همان مجموعه‌ای را بپذیرد که برچسبِ وضعیت می‌گوید —
    نه سخت‌گیرتر، نه سست‌تر.

    سنجشِ مرجع روی ۳٬۸۴۵ سطر: قفل ۵۰۴ سطر را پذیرفت و مجموعه‌اش با
    مجموعهٔ `status ∈ {passed, semi-passed}` اختلافِ دوسویهٔ صفر داشت. این
    تست همان هم‌ارزی را روی نمونه‌ای که هر چهار وضعیت را دارد بازآزمایی
    می‌کند.
    """
    rows = realtest.parse_csv(_l3_csv(
        _l3_row(link="p1", status="passed"),
        _l3_row(link="s1", status="semi-passed", reason="ip_info_failed",
                ip="null", location="null"),
        _l3_row(link="f1", status="failed", reason="Get ...: refused",
                ip="null", location="null", delay="-1", code="-1",
                ttfb="0", connect_time="0", success="0", total="1",
                endpoints="cp.cloudflare.com=error"),
        _l3_row(link="b1", status="broken", reason="parse protocol: ...",
                tls="", ip="null", location="null", delay="-1", code="-1",
                ttfb="0", connect_time="0", success="0", total="0",
                endpoints=""),
    ))
    by_guard = {r["link"] for r in rows if realtest.is_row_genuinely_ok(r)}
    by_label = {r["link"] for r in rows
                if r["status"] in realtest.OK_STATUSES}
    assert by_guard == by_label == {"p1", "s1"}, (
        f"the numeric guard and the status label must agree; guard={by_guard} "
        f"label={by_label}")

    res = realtest.classify(rows)
    assert res["stats"]["ok"] == 2
    assert res["stats"]["failed"] == 1
    assert res["stats"]["broken"] == 1
    assert res["stats"]["by_status"] == {
        "passed": 1, "semi-passed": 1, "failed": 1, "broken": 1}
    # broken جدا از failed شمرده می‌شود: broken دادهٔ بد است (در سرچشمه قابلِ
    # تعمیر)، failed سرورِ مرده است (طبیعی و گذرا)
    assert res["broken"] == ["b1"] and res["failed"] == ["f1"], \
        "broken and failed are different problems and must stay separate"


def test_realtest_parses_csv_with_commas_inside_quoted_fields() -> None:
    """
    تجزیه باید با ماژولِ `csv` باشد، نه `split(",")`.

    سنجش روی سرشماریِ ۳٬۸۴۵ سطری: **۲۳۶ سطر** با تفکیکِ سادهٔ کاما تعدادِ
    ستونِ اشتباه می‌دادند (۱۸۲ لینک خودشان کاما دارند و ۳٬۳۲۱ سطر
    گیومه‌گذاری‌شده‌اند). یعنی تفکیکِ ساده ~۶٪ داده را خراب می‌کرد.
    """
    link = "vless://u@1.2.3.4:443?type=tcp#remark, with comma"
    reason = 'https://x: Get "https://x": bad, very bad'
    text = _l3_csv(_l3_row(link=link, status="failed", reason=reason,
                           ip="null", location="null", delay="-1", code="-1",
                           success="0", total="1",
                           endpoints="cp.cloudflare.com=error"))
    # پیش‌شرط: این سطر واقعاً تله‌ی کاما دارد
    data_line = text.splitlines()[1]
    assert len(data_line.split(",")) != 15, \
        "this fixture must actually break a naive split(',')"

    rows = realtest.parse_csv(text)
    assert len(rows) == 1
    assert rows[0]["link"] == link, \
        "the link must survive parsing byte-for-byte, commas included"
    assert rows[0]["reason"] == reason
    assert rows[0]["endpoints"] == "cp.cloudflare.com=error", \
        "the last column must not absorb a shifted field"


def test_realtest_raises_on_a_changed_csv_schema() -> None:
    """
    اگر بالادست شِما را عوض کند باید **بلند** بشکنیم. خواندنِ خاموشِ ستونِ
    اشتباه یعنی داوریِ غلط روی هر کانفیگ.
    """
    assert len(realtest.CSV_COLUMNS) == 15, \
        "the measured contract is exactly 15 columns"
    for bad, label in (
            ("link,status\nx,passed\n", "too few columns"),
            (_L3_HEADER + ",extra\n", "an added column"),
            ("a,b,c,d,e,f,g,h,i,j,k,l,m,n,o\n", "renamed columns"),
    ):
        try:
            realtest.parse_csv(bad)
        except realtest.MalformedCsv:
            pass
        else:
            raise AssertionError(
                f"{label} must raise MalformedCsv, not parse silently")
    # ورودیِ تهی خطا نیست — صفر سطر است
    assert realtest.parse_csv("") == []
    assert realtest.parse_csv("   \n") == []


def test_realtest_refuses_an_empty_input_that_would_hang_the_job() -> None:
    """
    ★ مسیرِ قفل‌شدنِ CI، بسته‌شده پیش از فراخوانی.

    سنجشِ زنده زیرِ شرطِ واقعیِ CI (stdin یک FIFO که بسته نمی‌شود):

        فایلِ تهی     + stdin باز    → rc=124 (قفل روی «Please enter a config link»)
        فایلِ ناموجود  + stdin باز    → rc=124 (قفل)
        فایلِ تهی     + `</dev/null` → rc=1   (شکستِ پاک)

    در CI ورودیِ استاندارد بسته نمی‌شود، پس job تا سقفِ ۶ ساعتِ GitHub
    می‌سوزد و `concurrency: group: aggregate` هر اجرایِ بعدی را هم در صف
    نگه می‌دارد. حالتِ «فایلِ تهی» واقع‌بینانه است: هر بار که L2 صفر نقطهٔ
    بازِ باقی بگذارد همین رخ می‌دهد.

    ★ نکتهٔ حیاتیِ طراحیِ تست (اصلاحیهٔ جهشِ m21): هر فراخوانی در این‌جا
    یک `binary=` **عمداً ناموجود** می‌فرستد. دلیل: اگر `run_test` روزی
    باینری را **پیش از** ورودی resolve کند، روی ماشینی که ابزار نصب است
    (مثلِ CI و مثلِ محیطِ جهش‌سنجی که `L3_XK_BIN` را ست می‌کند) خطا هم‌چنان
    `EmptyInput` می‌شود و تست الکی سبز می‌ماند — یعنی تست توخالی است.
    با باینریِ ناموجود، ترتیبِ غلط ناچار `XrayKnifeMissing` می‌دهد و شاخهٔ
    `except` زیر آن را به‌عنوان شکست اعلام می‌کند. این تست باید بدونِ
    هیچ ابزارِ نصب‌شده‌ای و **مستقل از محیط** معنا داشته باشد.
    """
    absent_xk = os.path.join(_tmpdir(prefix="l3_noxk_"), "xray-knife")
    assert not os.path.exists(absent_xk), "the shim path must not exist"

    missing = os.path.join(_tmpdir(prefix="l3_none_"), "nope.txt")
    try:
        realtest.run_test(missing, binary=absent_xk)
    except realtest.EmptyInput:
        pass
    except realtest.XrayKnifeMissing:
        raise AssertionError(
            "the input check must come BEFORE the binary lookup, otherwise a "
            "machine without the tool never exercises the hang guard")
    else:
        raise AssertionError("a missing input file must raise EmptyInput")

    for content, label in (("", "a zero-byte file"),
                           ("\n   \n\t\n", "a whitespace-only file")):
        path = os.path.join(_tmpdir(prefix="l3_empty_"), "in.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        try:
            realtest.run_test(path, binary=absent_xk)
        except realtest.EmptyInput:
            pass
        except realtest.XrayKnifeMissing:
            raise AssertionError(
                f"{label}: the input check must come BEFORE the binary lookup")
        else:
            raise AssertionError(
                f"{label} must raise EmptyInput; measured rc=124 otherwise")


def test_realtest_never_lets_the_subprocess_inherit_stdin() -> None:
    """
    لایهٔ دومِ دفاع در برابرِ قفل: حتی اگر بررسیِ ورودی روزی دور زده شود،
    فرزند نباید ورودیِ استاندارد را به ارث ببرد.

    این تست به **کدِ اجرایی** نگاه می‌کند نه به مستندات، چون یک رشتهٔ درستِ
    داخلِ توضیحات هیچ چیزی را تضمین نمی‌کند (درسِ بندِ B3: تستی که با یک
    کامنت سبز می‌شود توخالی است).
    """
    import inspect as _inspect
    import re as _re
    src = _inspect.getsource(realtest.run_test)
    code = "\n".join(ln for ln in src.splitlines()
                     if not ln.strip().startswith("#"))
    assert _re.search(r"stdin\s*=\s*subprocess\.DEVNULL", code), \
        "run_test must pass stdin=subprocess.DEVNULL in real code"
    assert _re.search(r"timeout\s*=\s*limit", code), \
        "run_test must pass a hard timeout to subprocess.run"


def test_realtest_deletes_a_stale_output_before_running() -> None:
    """
    ★ خطرناک‌ترین موردِ سنجیده‌شده: خروجیِ کهنه زنده می‌ماند.

    سنجش: CSVای با سطرِ `STALE_MARKER,passed` ساختیم و اجرایِ شکست‌خورده
    (فایلِ تهی) را با همان `-o` صدا زدیم؛ نتیجه `rc=1` بود و
    `STALE_MARKER` **دست‌نخورده باقی ماند**. بی حذفِ پیش از اجرا، دادهٔ
    دفعهٔ قبل «نتیجهٔ تازه» خوانده می‌شود.

    این تست **رفتاری** است، نه متنی: با یک باینریِ قلابی اجرا می‌شود.
    نسخهٔ اولش فقط `"OutputNotWritten" in code` را می‌سنجید و آزمونِ جهش
    (m12) نشانش داد توخالی است — با `if False: raise OutputNotWritten` آن
    رشته هنوز در کد بود و تست سبز می‌ماند. درسِ تکراریِ بندِ B3: «رشته
    حاضر است» هیچ چیزی را اثبات نمی‌کند.
    """
    stale = _l3_csv(_l3_row(link="STALE_MARKER_LINK", status="passed"))
    fresh = _l3_csv(_l3_row(link="FRESH_LINK", status="passed"))

    # ۱) خروجیِ کهنه باید ناپدید شود، نه این‌که با نتیجهٔ تازه قاطی شود
    with _FakeXk(csv_text=fresh) as fake:
        out = os.path.join(fake.dir, "out.csv")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(stale)
        res = realtest.run_test(fake.input("l1"), out_path=out,
                                binary=fake.binary)
        assert "STALE_MARKER_LINK" not in res["rows"], (
            "the previous run's rows were read as fresh results; measured: a "
            "failed run leaves the old CSV fully intact")
        assert "FRESH_LINK" in res["rows"]

    # ۱ب) موردِ **تمیزکنندهٔ** واقعی: اجرایی که هیچ فایلی نمی‌نویسد ولی
    #     rc=0 می‌دهد (رفتارِ سنجیده‌شدهٔ «پوشهٔ والدِ ناموجود»). اگر حذفِ
    #     پیش از اجرا نباشد، CSVِ کهنه سرِ جایش می‌ماند و بی هیچ هشداری
    #     «نتیجهٔ تازه» خوانده می‌شود — دقیقاً همان چیزی که سنجیدیم.
    #     زیرموردِ ۱ به‌تنهایی این را نمی‌گیرد، چون در آن اجرا خروجیِ تازه
    #     روی فایلِ کهنه بازنویسی می‌شود و اثرِ حذف دیده نمی‌شود.
    with _FakeXk(csv_text=None) as fake:
        out = os.path.join(fake.dir, "out.csv")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(stale)
        try:
            res = realtest.run_test(fake.input("l1b"), out_path=out,
                                    binary=fake.binary)
        except realtest.OutputNotWritten:
            pass
        else:
            raise AssertionError(
                "the stale CSV was not deleted before the run, so a run that "
                "wrote nothing returned the previous run's rows as fresh "
                f"results: {sorted(res['rows'])!r}")

    # ۲) پوشهٔ والدِ ناموجود باید ساخته شود، وگرنه دادهٔ کامل گم می‌شود
    with _FakeXk(csv_text=fresh) as fake:
        out = os.path.join(fake.dir, "no", "such", "dir", "out.csv")
        res = realtest.run_test(fake.input("l2"), out_path=out,
                                binary=fake.binary)
        assert os.path.isfile(out), (
            "run_test must create the output parent; measured: xray-knife "
            "exits 0 and prints 'Results have been saved to ...' while "
            "creating nothing")
        assert "FRESH_LINK" in res["rows"]

    # ۳) rc=0 بدونِ فایل باید **بلند** بشکند، نه «صفر کانفیگِ سالم» بدهد
    with _FakeXk(csv_text=None) as fake:          # موفق می‌شود، ولی نمی‌نویسد
        out = os.path.join(fake.dir, "never.csv")
        try:
            realtest.run_test(fake.input("l3"), out_path=out,
                              binary=fake.binary)
        except realtest.OutputNotWritten:
            pass
        else:
            raise AssertionError(
                "exit code 0 with no output file must raise OutputNotWritten; "
                "silently reporting zero working configs hides total data loss")


def test_realtest_pins_the_test_url_instead_of_trusting_the_default() -> None:
    """
    نشانیِ آزمون یک متغیرِ پنهان بود.

    سنجش: پیش‌فرضِ v10.1.1 یعنی `https://cloudflare.com/cdn-cgi/trace` که HTTP 200
    می‌دهد، نه 204ای که ما می‌خواهیم. بی تثبیتِ صریح، نتایجِ دو اجرا قابلِ مقایسه نیستند.
    ترتیب هم سنجیده است: gstatic هیچ سرورِ سالمی را رد نکرد، Cloudflare بیش از نیمی را.
    """
    assert realtest.TEST_URLS == ("https://www.gstatic.com/generate_204",
                                  "https://cp.cloudflare.com/generate_204"), \
        "the pages must stay pinned to the ones that were measured"
    assert realtest.TEST_URL == realtest.TEST_URLS[0]
    argv = realtest.build_argv("in.txt", "out.csv", binary="xk")
    assert "-u" in argv, "the URL must be passed explicitly, never defaulted"
    assert argv[argv.index("-u") + 1] == realtest.TEST_URL
    # و `--rip` نباید خاموش شود: سنجشِ A/B نشان داد با `--rip=false` ستونِ
    # location در صفر سطر پر می‌شود، که بندِ B6b را ناممکن می‌کند
    joined = " ".join(argv)
    assert "--rip=false" not in joined and "-r=false" not in joined, \
        "--rip must stay on; measured: with --rip=false, location is never set"
    # پرچم‌های سنجیده‌شده و ردشده نباید به‌طورِ پیش‌فرض حاضر باشند
    assert "--retries" not in joined, \
        "--retries hides the measured 32.7% flakiness inside a single run"
    assert "--max-passed" not in joined, \
        "--max-passed yields partial output; absence must never mean failure"
    assert "--prescan" not in joined, "--prescan was measured and rejected"


def test_realtest_marks_partial_output_but_not_mere_deduplication() -> None:
    """
    نبودِ یک لینک در CSV هرگز «شکست خورد» نیست.

    دو سنجشِ جدا: (الف) `--max-passed 2 -t 5` پنج سطر داد (۲ موفق + ۳
    نیمه‌کاره) — یعنی خروجی ناقص است. (ب) خودِ ابزار تکراری‌ها را حذف
    می‌کند («Removed 2 duplicate config link(s). Testing 1 unique configs»)
    — یعنی کمتربودنِ سطرها از *سطرهای ورودی* به‌تنهایی نشانهٔ نقص نیست.
    پس مقایسه باید با لینک‌های **یکتا** باشد، نه با تعدادِ سطرها.

    این تست **رفتاری** است. نسخهٔ اولش فقط `"unique" in code` را می‌سنجید و
    آزمونِ جهش (m17) نشانش داد توخالی است: با مقایسهٔ اشتباه در برابرِ
    تعدادِ سطرهای خام، آن واژه هنوز جایی در کد بود و تست سبز می‌ماند.
    """
    row = _l3_row(link="LINK_A", status="passed")

    # (الف) ورودیِ دارای تکرار: ۳ سطر، ۱ لینکِ یکتا، ۱ سطرِ CSV.
    #       این **ناقص نیست** — خودِ ابزار تکراری‌ها را حذف می‌کند.
    with _FakeXk(csv_text=_l3_csv(row)) as fake:
        path = fake.input("LINK_A", "LINK_A", "LINK_A")
        res = realtest.run_test(path, out_path=os.path.join(fake.dir, "o.csv"),
                                binary=fake.binary)
        assert res["stats"]["lines_in"] == 3
        assert res["stats"]["unique_in"] == 1
        assert res["partial"] is False, (
            "deduplication is not partial output; comparing against raw line "
            "count would mislabel every input that repeats a link, and the "
            "tool itself prints 'Removed N duplicate config link(s)'")

    # (ب) خروجیِ واقعاً ناقص: ۲ لینکِ یکتا، ولی CSV تنها یکی را دارد.
    #     سنجش: `--max-passed 2 -t 5` پنج سطر داد از ۲۰ لینک — پس نبودِ یک
    #     لینک هرگز «شکست خورد» نیست.
    with _FakeXk(csv_text=_l3_csv(row)) as fake:
        path = fake.input("LINK_A", "LINK_B")
        res = realtest.run_test(path, out_path=os.path.join(fake.dir, "o.csv"),
                                binary=fake.binary)
        assert res["stats"]["unique_in"] == 2 and len(res["rows"]) == 1
        assert res["partial"] is True, (
            "a link missing from the CSV must mark the result partial, never "
            "be silently counted as a failure")
        assert "LINK_B" not in res["failed"], \
            "an untested link must not appear in the failed bucket"

    # قراردادِ خروجی: کلیدهایی که بندهای B5/B6/B7/B13 روی آن‌ها حساب می‌کنند
    res = realtest.classify(realtest.parse_csv(_l3_csv(
        _l3_row(link="p1"),
        _l3_row(link="f1", status="failed", success="0", total="1",
                code="-1", delay="-1"))))
    for key in ("ok", "failed", "broken", "rows", "stats"):
        assert key in res, f"the B5/B6/B7/B13 contract needs the {key!r} key"
    assert res["rows"]["p1"]["status"] == "passed", \
        "rows must map link -> full row so later items can read every column"


def test_realtest_exposes_delay_and_tls_for_the_fast_and_secure_buckets() -> None:
    """
    بندهای B6 (`fast/`) و B7 (`secure/`) از همین دو کمک‌تابع تغذیه می‌شوند،
    پس قراردادشان همین‌جا تثبیت می‌شود.

    سنجشِ سرشماری: بازهٔ تأخیرِ سطرهای موفق ۵۴ تا ۴٬۷۷۶ میلی‌ثانیه، میانهٔ
    ۶۷۵؛ و مقادیرِ `tls` عبارت‌اند از `tls` (۲٬۰۳۲) · تهی (۸۲۸) ·
    `none` (۵۶۵) · `reality` (۴۱۴) · `false` (۴) · `…` (۱) · `auto` (۱).
    """
    assert realtest.row_delay_ms({"delay": "674"}) == 674
    for bad in ("-1", "null", "", "abc"):
        assert realtest.row_delay_ms({"delay": bad}) is None, \
            f"delay={bad!r} must not be reported as a real latency"
    assert realtest.row_tls({"tls": "reality"}) == "reality"
    assert realtest.row_tls({"tls": ""}) == ""
    assert realtest.row_tls({}) == "", "a missing column must not raise"
    assert realtest.row_location({"location": "NL"}) == "NL"
    for bad in ("null", "", "   "):
        assert realtest.row_location({"location": bad}) is None, \
            f"location={bad!r} must be reported as unknown, not as a country"


def test_realtest_stats_are_internally_consistent() -> None:
    """
    آمار باید خودسازگار باشد: هر سطر دقیقاً در یک سبد، و مجموع = تعدادِ سطرها.
    یک ناسازگاریِ خاموش در آمار یعنی گزارشِ سلامتِ دروغین در بندِ B13.
    """
    rows = realtest.parse_csv(_l3_csv(
        _l3_row(link="p1"), _l3_row(link="p2"),
        _l3_row(link="s1", status="semi-passed", ip="null", location="null"),
        _l3_row(link="f1", status="failed", success="0", total="1",
                code="-1", delay="-1"),
        _l3_row(link="b1", status="broken", success="0", total="0",
                code="-1", delay="-1", endpoints=""),
    ))
    res = realtest.classify(rows)
    s = res["stats"]
    assert s["rows"] == 5
    assert s["ok"] + s["failed"] + s["broken"] == s["rows"], \
        "every row must land in exactly one bucket"
    assert len(res["ok"]) == s["ok"] and len(res["failed"]) == s["failed"]
    assert sum(s["by_status"].values()) == s["rows"]
    assert set(s["by_status"]) == set(realtest.ALL_STATUSES), \
        "every measured status must be reported even at zero"
    assert s["ok_pct"] == 60.0
    # ۳ سطرِ موفق، ولی یکی از آن‌ها location ندارد
    assert s["with_location"] == 2, \
        "semi-passed rows carry no country; B6b must not over-count"
    assert s["delay_min"] == 120 and s["delay_max"] == 120


def test_realtest_reports_an_unknown_status_instead_of_hiding_it() -> None:
    """
    سنجشِ ما فقط چهار وضعیت را ثبت کرده. اگر روزی پنجمی بیاید، باید دیده
    شود — نه این‌که خاموشانه در سبدِ «ناموفق» گم شود.
    """
    rows = realtest.parse_csv(_l3_csv(
        _l3_row(link="x1", status="totally-new-status")))
    res = realtest.classify(rows)
    assert "unknown_status" in res["stats"], \
        "a fifth status value means upstream changed; it must surface"
    assert res["stats"]["unknown_status"] == {"totally-new-status": 1}
    assert res["stats"]["ok"] == 0, \
        "an unrecognised status must never be treated as working"




# ──────────────────────────────────────────────────────────────────────────────
# آبشارِ چهارلایه — بندهای B5/B6/B7/B8/B11
# ──────────────────────────────────────────────────────────────────────────────

def _pl_row(link: str, status: str = "passed", delay: int = 120,
            tls: str = "tls", code: int = 204, success: int = 1,
            total: int = 1) -> dict:
    """یک ردیفِ CSVِ L3 به‌شکلِ دیکشنری — همان ۱۵ ستونِ واقعی."""
    return {
        "link": link, "status": status, "reason": "", "tls": tls,
        "ip": "9.9.9.9", "delay": str(delay), "code": str(code),
        "download": "0", "upload": "0", "location": "US", "ttfb": "119",
        "connect_time": "8", "success": str(success), "total": str(total),
        "endpoints": "cp.cloudflare.com=ok",
    }


class _StubL3:
    """
    جایگزینِ `realtest.test_lines` که نتیجهٔ **هر اجرا را جداگانه** می‌دهد.

    چرا لازم است؟ چون قاعدهٔ «پایدار = موفق در همهٔ اجراها» تنها وقتی
    سنجیدنی است که اجراها بتوانند **با هم اختلاف داشته باشند**. یک شیمِ
    ثابت این قاعده را غیرقابلِ‌مشاهده می‌کند و تست را توخالی.
    """

    def __init__(self, per_round: list) -> None:
        self.per_round = per_round
        self.calls = 0
        self.seen_lines = []
        self._orig = None

    def __enter__(self) -> "_StubL3":
        self._orig = realtest.test_lines

        def fake(lines, **kwargs):
            self.seen_lines.append(list(lines))
            rows = self.per_round[min(self.calls, len(self.per_round) - 1)]
            self.calls += 1
            # شکلِ **واقعیِ** `realtest.run_test`: نقشهٔ لینک→ردیف، نه لیست.
            # این نکته با هزینه آموخته شد: شیمِ قبلی لیست می‌داد، همهٔ
            # آزمون‌ها سبز بودند و اجرای واقعی با
            # `'str' object has no attribute 'get'` شکست. یک فِیکِ
            # بدشکل، آزمون را از «اثبات» به «توهم» تبدیل می‌کند.
            return realtest.classify(rows)

        realtest.test_lines = fake
        return self

    def __exit__(self, *exc: object) -> None:
        realtest.test_lines = self._orig


def test_pipeline_stable_requires_success_in_every_round():
    """
    قاعدهٔ B4b: «پایدار» = موفق در **همهٔ** اجراهای دور.

    سنجشِ واقعی که این قاعده را ساخت: از ۶۲۶ کانفیگی که دست‌کم یک بار کار
    کرد، تنها ۲۲۴ همیشه کار کرد ⇒ ۶۴٪ لرزان. پس «یک بار موفق» کافی نیست.
    """
    always = "vless://a@1.1.1.1:443?security=tls#always"
    sometimes = "vless://b@2.2.2.2:443?security=tls#sometimes"
    never = "vless://c@3.3.3.3:443?security=tls#never"

    rounds = [
        [_pl_row(always), _pl_row(sometimes), _pl_row(never, status="failed",
                                                     code=-1, success=0)],
        [_pl_row(always), _pl_row(sometimes, status="failed", code=-1,
                                 success=0), _pl_row(never, status="failed",
                                                     code=-1, success=0)],
        [_pl_row(always), _pl_row(sometimes), _pl_row(never, status="failed",
                                                     code=-1, success=0)],
    ]
    with _StubL3(rounds) as stub:
        res = pipeline.run_l3_round([always, sometimes, never], rounds=3)

    assert stub.calls == 3, \
        f"the round must run L3 exactly 3 times, ran {stub.calls}"
    assert res["stable"] == {always}, \
        ("only a config that succeeded in EVERY round may be stable; got "
         f"{sorted(res['stable'])!r}")
    assert res["ever_ok"] == {always, sometimes}, \
        f"ever_ok must union all rounds; got {sorted(res['ever_ok'])!r}"
    assert never not in res["ever_ok"], \
        "a config that never succeeded must not appear anywhere"
    # ۱ از ۲ لینکی که کار کرد، لرزان بود
    assert res["flaky_pct"] == 50.0, \
        f"flaky share must be measured and reported; got {res['flaky_pct']}"


def test_pipeline_one_bad_round_cannot_be_ignored():
    """
    کنترلِ منفی: اگر کانفیگی در **یک** اجرا شکست بخورد، نباید پایدار شود.

    این تست دقیقاً همان اشتباهی را می‌گیرد که «موفق در بیشتر اجراها» یا
    «موفق در آخرین اجرا» مرتکب می‌شود.
    """
    link = "vless://x@4.4.4.4:443?security=tls#x"
    for bad_index in (0, 1, 2):
        rounds = []
        for i in range(3):
            if i == bad_index:
                rounds.append([_pl_row(link, status="failed", code=-1,
                                       success=0)])
            else:
                rounds.append([_pl_row(link)])
        with _StubL3(rounds) as stub:
            res = pipeline.run_l3_round([link], rounds=3)
        assert res["stable"] == set(), \
            (f"a failure in round {bad_index} must disqualify the config, "
             f"but it was called stable")
        assert res["ever_ok"] == ({link} if bad_index else set()), \
            "ever_ok holds what passed the first round"
        assert stub.calls == bad_index + 1 and len(res["per_run_ok"]) == 3, \
            "a config that failed once can never be stable, so it is not tested again"


def test_pipeline_broken_rows_never_become_stable():
    """
    ★ سوراخِ سنجیده: `success == total` برای هر ۸۷ ردیفِ `broken` هم درست است
    (۰ == ۰). قاعدهٔ چهارشرطی باید این‌ها را رد کند — در همهٔ اجراها.
    """
    link = "vless://b@5.5.5.5:443?security=tls#broken"
    broken = _pl_row(link, status="broken", code=-1, success=0, total=0,
                     delay=0)
    assert broken["success"] == broken["total"], \
        "the fixture must reproduce the real 0==0 trap, else the test is vacuous"
    with _StubL3([[broken]] * 3):
        res = pipeline.run_l3_round([link], rounds=3)
    assert res["stable"] == set(), \
        "a broken row satisfies success==total and MUST still be rejected"
    assert res["ever_ok"] == set(), \
        "a broken row must never count as having worked"


def test_pipeline_fast_uses_the_median_not_a_single_run():
    """
    قاعدهٔ B6: `fast` بر **میانهٔ** اجراها است، نه یک نمونه.

    سنجش: ۷۷ کانفیگ (۳۴٫۴٪) خطِ ۸۰۰ms را بینِ اجراها رد و بدل می‌کنند، پس
    یک نمونه برچسب را هر دور عوض می‌کند. این تست کانفیگی می‌سازد که در یک
    اجرا سریع و در دو اجرا کند است: میانه باید «کند» بگوید.
    """
    slowish = "vless://s@6.6.6.6:443?security=tls#slowish"
    quick = "vless://q@7.7.7.7:443?security=tls#quick"
    rounds = [
        [_pl_row(slowish, delay=100), _pl_row(quick, delay=100)],
        [_pl_row(slowish, delay=1500), _pl_row(quick, delay=200)],
        [_pl_row(slowish, delay=1600), _pl_row(quick, delay=150)],
    ]
    with _StubL3(rounds):
        res = pipeline.run_l3_round([slowish, quick], rounds=3)
    assert res["delays"][slowish] == 1500, \
        (f"median of (100,1500,1600) is 1500, got {res['delays'][slowish]} — "
         "a mean or a first/last sample would give a different number")
    assert res["delays"][quick] == 150, \
        f"median of (100,200,150) is 150, got {res['delays'][quick]}"

    buckets = pipeline.build_buckets(res, fast_ms=800)
    assert quick in buckets["fast"], "150ms median must be fast"
    assert slowish not in buckets["fast"], \
        ("1500ms median must NOT be fast even though one run measured 100ms — "
         "otherwise a single lucky sample decides the label")
    assert slowish in buckets["verified"], \
        "being slow does not make a config unverified"


def test_pipeline_secure_requires_forward_secrecy():
    """
    قاعدهٔ B7 — سنجیده، نه سلیقه‌ای. سه اثباتِ رمزنگاشتیِ اجراشده پشتِ آن است:
    `ss`+AEAD و `vmess` بی‌TLS با موادِ **منتشرشده** بازگشایی شدند، پس در یک
    مخزنِ عمومی «امن» نیستند؛ `vless` هم `encryption` را تنها `none` می‌پذیرد.
    """
    cases = [
        ("vless://a@1.1.1.1:443?security=reality&pbk=k#r", "reality", True,
         "REALITY does an (EC)DHE handshake"),
        ("vless://a@1.1.1.1:443?security=tls#t", "tls", True,
         "TLS gives forward secrecy"),
        ("trojan://p@1.1.1.1:443?sni=x#tj", "tls", True,
         "trojan is always a TLS socket"),
        ("hysteria2://p@1.1.1.1:443?sni=x#h2", "", True,
         "QUIC mandates TLS 1.3 per RFC 9001 §4.2, so an empty tls column "
         "must NOT be read as plaintext"),
        ("vless://a@1.1.1.1:443?security=none#n", "none", False,
         "VLESS encryption accepts only 'none' ⇒ genuinely plaintext"),
        ("ss://YWVzLTEyOC1nY206cHc@1.1.1.1:8388#ss", "", False,
         "shadowsocks AEAD is decryptable from the published link"),
        ("vmess://eyJhZGQiOiIxLjEuMS4xIn0=", "", False,
         "vmess without TLS: the published UUID yields the session key"),
    ]
    for link, tls_value, want, why in cases:
        got = pipeline.is_secure(link, tls_value)
        assert got is want, \
            f"is_secure({link[:34]}…, tls={tls_value!r}) = {got}, want {want}: {why}"


def test_pipeline_secure_rejects_a_link_that_disables_cert_checks():
    """
    یک لینکِ `tls` که خودش `insecure=1` گفته، در برابر MITM محافظت ندارد.
    سنجش: دقیقاً ۱ کانفیگ از ۲۲۴ پایدار چنین است و باید حذف شود.
    """
    base = "trojan://p@1.1.1.1:443?sni=x"
    assert pipeline.is_secure(base + "#ok", "tls") is True, \
        "the control case must be secure, otherwise the test proves nothing"
    for key in ("insecure", "allowInsecure", "skip-cert-verify"):
        for val in ("1", "true", "yes"):
            link = f"{base}&{key}={val}#bad"
            assert pipeline.declares_insecure(link) is True, \
                f"{key}={val} must be detected"
            assert pipeline.is_secure(link, "tls") is False, \
                (f"{key}={val} disables certificate validation, so the config "
                 "must not be labelled secure despite tls=tls")
    # صفر/غایب نباید حذف کند
    for link in (base + "&insecure=0#z", base + "#absent"):
        assert pipeline.declares_insecure(link) is False, \
            f"insecure=0 or absent must NOT be treated as insecure: {link}"


def test_pipeline_verified_never_holds_a_failed_config():
    """
    ★ B11 — کنترلِ منفیِ اصلی: هیچ سبدی نباید کانفیگی داشته باشد که در آزمونِ
    واقعی نپذیرفته شده. این تست هر چهار خروجی را با هم می‌سنجد.
    """
    good = "vless://g@1.1.1.1:443?security=tls#good"
    bads = {
        "failed": _pl_row("vless://f@2.2.2.2:443?security=tls#f",
                          status="failed", code=-1, success=0),
        "broken": _pl_row("vless://b@3.3.3.3:443?security=tls#b",
                          status="broken", code=-1, success=0, total=0),
        "code_400": _pl_row("vless://c@4.4.4.4:443?security=tls#c",
                            code=400),
        "partial_success": _pl_row("vless://p@5.5.5.5:443?security=tls#p",
                                   success=1, total=2),
    }
    rows = [_pl_row(good)] + list(bads.values())
    with _StubL3([rows] * 3):
        res = pipeline.run_l3_round([good] + [r["link"] for r in bads.values()],
                                    rounds=3)
    buckets = pipeline.build_buckets(res)
    for cat in ("verified", "fast", "secure", "top"):
        assert buckets[cat] == [good], \
            (f"{cat} must contain exactly the one genuinely-ok config; got "
             f"{buckets[cat]!r}")
        for label, row in bads.items():
            assert row["link"] not in buckets[cat], \
                f"{cat} leaked a {label} config — the publication gate is broken"


def test_pipeline_top_file_is_sorted_and_never_padded():
    """
    B8: `top100.txt` بر تأخیر مرتب است و اگر استخر کوچک بود، **پر نمی‌شود**.
    پرکردنِ مصنوعی با کانفیگِ نیازموده بدترین شکلِ ادعای الکی است.
    """
    links = [f"vless://u{i}@1.1.1.{i}:443?security=tls#u{i}" for i in range(5)]
    delays = [900, 100, 500, 300, 700]
    rows = [_pl_row(L, delay=d) for L, d in zip(links, delays)]
    with _StubL3([rows] * 3):
        res = pipeline.run_l3_round(links, rounds=3)
    buckets = pipeline.build_buckets(res, top_n=3)
    got = [res["delays"][L] for L in buckets["top"]]
    assert got == [100, 300, 500], \
        f"top must be sorted ascending by median delay; got {got}"
    assert len(buckets["top"]) == 3

    # استخرِ کوچک‌تر از سقف
    buckets2 = pipeline.build_buckets(res, top_n=100)
    assert len(buckets2["top"]) == 5, \
        "with only 5 stable configs the file must hold 5, not 100"
    assert buckets2["stats"]["top_short_by"] == 95, \
        "the shortfall must be counted so it can be announced honestly"

    # ── ضدِ پرکردن، با استخری که «هرچه کار کرد» > «پایدار» است ────────────
    # چرا این بند لازم است؟ در چیدمانِ بالا `ever_ok == stable` بود، پس
    # منبعِ پرکردن **تهی** بود و «پر کردنِ سقف با کانفیگِ ناپایدار» به‌کل
    # غیرقابلِ‌مشاهده می‌ماند. آزمونِ جهش همین را گرفت (m20). حالا چهار
    # لینکِ لرزان می‌سازیم که **سریع‌تر** از پایدارها هستند تا اگر روزی کسی
    # سقف را پر کند، آن‌ها جذاب‌ترین گزینه برای پرکردن باشند.
    flaky = [f"vless://f{i}@3.3.3.{i}:443?security=tls#f{i}" for i in range(4)]
    stable_rows = [_pl_row(L, delay=d) for L, d in zip(links, delays)]
    round1 = stable_rows + [_pl_row(L, delay=10) for L in flaky]
    round2 = stable_rows                                  # لرزان‌ها همه افتادند
    round3 = stable_rows + [_pl_row(flaky[0], delay=10)]  # یکی برگشت
    with _StubL3([round1, round2, round3]):
        res2 = pipeline.run_l3_round(links + flaky, rounds=3)
    assert len(res2["stable"]) == 5, \
        f"only the 5 always-ok links are stable; got {len(res2['stable'])}"
    assert len(res2["ever_ok"]) == 9, \
        ("the fixture must offer a NON-empty padding source, otherwise this "
         f"test cannot observe padding at all; ever_ok={len(res2['ever_ok'])}")

    buckets3 = pipeline.build_buckets(res2, top_n=100)
    assert len(buckets3["top"]) == 5, \
        (f"top must never be padded past the stable pool; it holds "
         f"{len(buckets3['top'])} while only 5 configs passed every round")
    for L in flaky:
        for cat in ("verified", "fast", "secure", "top"):
            assert L not in buckets3[cat], \
                f"a flaky config leaked into {cat!r}: {L}"


def test_pipeline_writes_files_with_an_honest_shortfall_notice():
    """خروجی باید معیارش را بنویسد و کمبود را **اعلام** کند، نه پنهان."""
    good = "vless://g@1.1.1.1:443?security=tls#g"
    plain = "vless://p@2.2.2.2:443?security=none#p"
    rows = [_pl_row(good, delay=100), _pl_row(plain, delay=100, tls="none")]
    with _StubL3([rows] * 3):
        res = pipeline.run_l3_round([good, plain], rounds=3)
    buckets = pipeline.build_buckets(res, top_n=100)
    out = _tmpdir(prefix="pl_out_")
    paths = pipeline.write_buckets(out, buckets)

    for cat in ("verified", "fast", "secure"):
        with open(paths[cat], encoding="utf-8") as fh:
            body = fh.read()
        assert body.startswith("#"), f"{cat} must carry a header"
        assert good in body, f"{cat} must list the good config"
    with open(paths["secure"], encoding="utf-8") as fh:
        sec = fh.read()
    assert plain not in sec, \
        "a security=none config must not be written into secure/"
    assert "forward secrecy" in sec, \
        "secure/ must state its measured criterion, not just a label"

    with open(paths["top"], encoding="utf-8") as fh:
        top = fh.read()
    assert "98 short of 100" in top, \
        f"the shortfall must be announced in the file itself; got:\n{top[:400]}"
    assert "NOT padded" in top, \
        "the file must say explicitly that it was not padded"


def test_pipeline_refuses_an_empty_input_loudly():
    """
    ورودیِ تهی باید **بلند** بشکند — همان درسِ لایهٔ L3.

    و مهم‌تر: باید **پیش از** فراخوانیِ L3 بشکند. اگر فقط استثنا را بسنجیم،
    آزمونِ جهش (m22) نشان داد که برداشتنِ نگهبانِ این ماژول هیچ‌چیز را
    نمی‌شکند، چون `realtest.test_lines` خودش همان `EmptyInput` را می‌دهد.
    اما آن مسیر یک فایلِ موقت می‌سازد و xray-knife را اجرا می‌کند؛ و در CI
    با stdinِ باز، فایلِ تهی دقیقاً همان‌جاست که ابزار قفل می‌کرد (rc=124).
    پس «هیچ اجرایی رخ نداد» رفتارِ قابلِ‌سنجش و لازم است.
    """
    spy = {"calls": 0}
    orig = realtest.test_lines

    def counting(lines, **kwargs):
        spy["calls"] += 1
        return {"rows": []}

    realtest.test_lines = counting
    try:
        for bad in ([], ["", "   ", "\t"]):
            try:
                pipeline.run_l3_round(bad, rounds=3)
            except realtest.EmptyInput:
                pass
            else:
                raise AssertionError(
                    "an input with no usable configs must raise EmptyInput: "
                    f"{bad!r}")
            assert spy["calls"] == 0, \
                ("L3 must never be launched for an empty input — that is the "
                 "measured CI hang (rc=124); it was launched "
                 f"{spy['calls']}× for {bad!r}")

        try:
            pipeline.run_l3_round(["vless://a@1.1.1.1:443#a"], rounds=0)
        except ValueError:
            pass
        else:
            raise AssertionError(
                "rounds=0 must be rejected, not silently accepted")
        assert spy["calls"] == 0, \
            f"rounds=0 must not launch L3 either; got {spy['calls']} call(s)"
    finally:
        realtest.test_lines = orig


def test_pipeline_reproduces_the_measured_secure_share():
    """
    قفلِ عددی روی دادهٔ **واقعیِ** ۵ اجرا: قاعدهٔ B7 باید همان ۸۱ از ۲۲۴ را
    بدهد که مستقلاً سنجیده شد (۳۶٫۲٪). اگر روزی قاعده عوض شد، این تست
    می‌شکند و کسی مجبور می‌شود عدد را دوباره توجیه کند.
    """
    import csv as _csv
    base = "/home/user/exp/b4b"
    if not os.path.isdir(base):
        return  # دادهٔ سنجش در این محیط نیست؛ تست بی‌صدا رد می‌شود
    ok_sets, tls_of = [], {}
    for n in range(1, 6):
        path = os.path.join(base, f"run{n}.csv")
        if not os.path.isfile(path):
            return
        with open(path, newline="", encoding="utf-8") as fh:
            rows = list(_csv.DictReader(fh))
        ok_sets.append({r["link"] for r in rows
                        if realtest.is_row_genuinely_ok(r)})
        for r in rows:
            tls_of.setdefault(r["link"], (r["tls"] or "").strip())
    stable = set.intersection(*ok_sets)
    assert len(stable) == 224, \
        f"the measured stable set is 224 configs, got {len(stable)}"
    secure = [L for L in stable if pipeline.is_secure(L, tls_of.get(L, ""))]
    assert len(secure) == 81, \
        (f"the measured secure count is 81/224 = 36.2%, got {len(secure)}. "
         "The plan's original 47% figure came from a 36-config pilot and was "
         "corrected.")


def test_pipeline_matches_the_real_l3_result_contract():
    """
    شیمِ آزمون باید همان شکلی را بدهد که `realtest` واقعاً می‌دهد.

    این تست از یک شکستِ **واقعاً رخ‌داده** محافظت می‌کند: `rows` در
    `realtest.run_test` یک **dict**ِ لینک→ردیف است (خطِ «"rows": by_link»)،
    ولی شیم لیست می‌داد. نتیجه: ۱۲۲ آزمون سبز و اجرای واقعی شکسته. پس
    قرارداد را از خودِ منبع می‌خوانیم، نه از حافظه.
    """
    # قرارداد را **رفتاری** می‌سنجیم، نه با جست‌وجوی متنِ کد. منبعِ شکلِ
    # `rows` تابعِ `classify` است؛ پس همان را با یک ردیفِ واقعی صدا می‌زنیم.
    probe = _pl_row("vless://probe@1.2.3.4:443?security=tls#p")
    shape = realtest.classify([probe])
    assert isinstance(shape["rows"], dict), \
        (f"realtest.classify now returns rows as {type(shape['rows']).__name__},"
         " not a link→row map; the pipeline contract helper and the test stub "
         "must be revisited")
    assert shape["rows"][probe["link"]] == probe, \
        "the rows map must be keyed by the config link"

    # ۱) شیم باید dict بدهد، مثل منبع
    rows = [_pl_row("vless://x@1.1.1.1:443?security=tls#x")]
    with _StubL3([rows]):
        out = realtest.test_lines(["vless://x@1.1.1.1:443?security=tls#x"])
    assert isinstance(out["rows"], dict), \
        f"the stub must mimic the real dict shape, got {type(out['rows'])}"

    # ۲) خودِ pipeline باید هر دو شکل را درست بخواند و شکلِ بیگانه را
    #    **بلند** رد کند — نه آن‌که خاموش صفر ردیف ببیند.
    row = _pl_row("vless://y@2.2.2.2:443?security=tls#y")
    assert pipeline._rows_of({"rows": {row["link"]: row}}) == [row]
    assert pipeline._rows_of({"rows": [row]}) == [row]
    for bad in ({"rows": None}, {"rows": "oops"}, {}):
        try:
            pipeline._rows_of(bad)
        except pipeline.StabilityError:
            pass
        else:
            raise AssertionError(
                f"an unexpected rows shape must break loudly: {bad!r}")


def test_pipeline_output_survives_the_publication_gate():
    """
    شرطِ خروجِ ۷ فاز B: آبشار نباید دروازهٔ انتشار را بشکند.

    این تست از یک اشتباهِ **سنجیده‌شده** محافظت می‌کند، نه فرضی: وقتی
    `write_buckets` تنها `configs.txt` می‌نوشت، `validate.py` روی همان
    دایرکتوری `ok=False` و `missing=2` داد — چون هر دسته‌ای که **وجود
    داشته باشد** به‌سختیِ دسته‌های اصلی سنجیده می‌شود. یعنی وصل‌کردنِ
    آبشار به CI، کلِ انتشار را می‌شکست.
    """
    import validate as _validate

    links = [
        "vless://11111111-1111-1111-1111-111111111111@1.1.1.1:443"
        "?security=tls&sni=a.example&type=ws#a",
        "trojan://pw@2.2.2.2:443?security=tls&sni=b.example#b",
    ]
    rows = [_pl_row(L, delay=120) for L in links]
    with _StubL3([rows] * 3):
        res = pipeline.run_l3_round(links, rounds=3)
    buckets = pipeline.build_buckets(res)

    out = _tmpdir(prefix="pl_gate_")
    pipeline.write_buckets(out, buckets)

    # دسته‌های اصلی را هم می‌سازیم، چون دروازه بی‌قید و شرط سراغشان می‌رود.
    for cat in _validate.CORE_CATEGORIES:
        base = os.path.join(out, cat)
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, "configs.txt"), "w",
                  encoding="utf-8") as fh:
            fh.write("\n".join(links) + "\n")
        with open(os.path.join(base, "clash.yaml"), "w",
                  encoding="utf-8") as fh:
            fh.write(converters.build_clash_yaml(links))
        with open(os.path.join(base, "singbox.json"), "w",
                  encoding="utf-8") as fh:
            fh.write(converters.build_singbox_json(links))

    for cat in pipeline.CATEGORIES:
        for name in ("configs.txt", "configs_base64.txt", "clash.yaml",
                     "singbox.json"):
            p = os.path.join(out, cat, name)
            assert os.path.isfile(p), \
                (f"{cat}/{name} is missing — the publication gate counts a "
                 "missing artifact as a failure, so the whole publish breaks")

    rep = _validate.validate_outputs(out)
    assert rep["summary"]["missing"] == 0, \
        (f"the gate found missing artifacts: {rep['summary']} / "
         f"{rep['results']}")
    assert rep["ok"], f"the publication gate rejected pipeline output: {rep}"


# ──────────────────────────────────────────────────────────────────────────────
# B13 — آمارِ هر لایه و کشورِ خروج در health.json
# ──────────────────────────────────────────────────────────────────────────────

def test_pipeline_merges_layer_stats_into_health_without_losing_anything():
    """
    `health.json` را `aggregate.py` می‌سازد و **پیش از** آبشار اجرا می‌شود.
    پس ادغام باید افزایشی باشد: اگر آبشار فایل را بازنویسی کند، آمارِ
    منابع و مبدل‌ها و GeoIP نابود می‌شود و مانیتورینگ کور می‌شود.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as out:
        original = {
            "brand": "@Raydikalx",
            "summary": {"total": 21, "ok": 21, "empty": 0, "fail": 0},
            "sources": [{"url": "https://example.invalid/a", "status": "ok"}],
            "converters": {"dropped": 7},
            "geo": {"db_loaded": True},
        }
        hp = os.path.join(out, "health.json")
        with open(hp, "w", encoding="utf-8") as fh:
            json.dump(original, fh)

        cascade = {"exit_country": {"loc": "US"}, "total_seconds": 149.34}
        got = pipeline.merge_health(out, cascade)
        assert got == hp, f"مسیرِ برگشتی غلط: {got!r}"

        with open(hp, encoding="utf-8") as fh:
            after = json.load(fh)

        # کلیدِ تازه هست
        assert after.get("cascade") == cascade, (
            f"بلوکِ cascade درست نوشته نشد: {after.get('cascade')!r}")
        # و **هیچ** کلیدِ قبلی گم نشده
        for k, v in original.items():
            assert after.get(k) == v, (
                f"ادغام کلیدِ «{k}» را خراب کرد: {after.get(k)!r} در برابر {v!r}")


def test_pipeline_survives_a_missing_or_broken_health_file():
    """
    آمارِ سلامت **مانیتورینگ** است، نه محصول. اگر `health.json` نبود یا
    خراب بود، آبشار باید هشدار بدهد و رد شود — نه آن‌که کلِ انتشارِ
    کانفیگ‌ها را با یک استثنا بشکند.
    """
    import contextlib
    import io
    import tempfile

    def _warned(fn):
        """(خروجی, هشدارِ چاپ‌شده روی stderr) را برمی‌گرداند."""
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            value = fn()
        return value, buf.getvalue()

    with tempfile.TemporaryDirectory() as out:
        # ۱) فایل وجود ندارد
        got, warn_absent = _warned(lambda: pipeline.merge_health(out, {"x": 1}))
        assert got is None, "نبودنِ health.json باید None بدهد، نه استثنا"

        # ۲) JSONِ خراب
        hp = os.path.join(out, "health.json")
        with open(hp, "w", encoding="utf-8") as fh:
            fh.write("{ this is not json")
        got, warn_broken = _warned(lambda: pipeline.merge_health(out, {"x": 1}))
        assert got is None, "JSONِ خراب باید None بدهد، نه استثنا"

        # ۳) JSONِ درست ولی نه یک شیء (مثلاً آرایه)
        with open(hp, "w", encoding="utf-8") as fh:
            json.dump([1, 2, 3], fh)
        got, warn_notdict = _warned(lambda: pipeline.merge_health(out, {"x": 1}))
        assert got is None, "آرایهٔ JSON باید None بدهد، نه استثنا"

        # ── و سه شکستِ بالا باید از هم **قابلِ تشخیص** باشند ───────────────
        # هر سه `None` برمی‌گردانند، پس تنها چیزی که در لاگِ CI می‌ماند
        # همین هشدار است. اگر پیام‌ها یکی شوند، نگهدارنده نمی‌فهمد فایل
        # ساخته نشده یا ساخته و خراب شده — دو عیبِ کاملاً متفاوت با دو
        # راه‌حلِ متفاوت. (جهشِ m5 نشان داد نگهبانِ os.path.exists از نظرِ
        # مقدارِ بازگشتی زائد است و ارزشش فقط همین تفکیکِ تشخیصی است؛
        # پس همان ارزش اینجا صریحاً سنجیده می‌شود.)
        assert warn_absent.strip(), "نبودنِ فایل باید هشدار بدهد، نه سکوت"
        assert warn_broken.strip(), "خرابیِ JSON باید هشدار بدهد، نه سکوت"
        assert warn_notdict.strip(), "نوعِ نادرست باید هشدار بدهد، نه سکوت"
        assert "نیست" in warn_absent, (
            f"هشدارِ «نبودنِ فایل» باید همین را بگوید: {warn_absent!r}")
        assert warn_absent != warn_broken, (
            "هشدارِ «فایل نیست» و «فایل خراب است» یکی شده‌اند؛ "
            f"عیب‌یابی در CI کور می‌شود: {warn_absent!r}")
        assert warn_broken != warn_notdict, (
            "هشدارِ «JSONِ خراب» و «شیء نبودن» یکی شده‌اند: "
            f"{warn_broken!r}")


def test_pipeline_exit_country_never_raises_and_parses_the_real_format():
    """
    کشورِ خروج باید «بهترین تلاش» باشد. این تست شکلِ **واقعیِ** پاسخِ
    `cdn-cgi/trace` را تزریق می‌کند (سنجیده شد: کلیدهای `key=value` در
    خطوطِ جدا، شاملِ `loc` و `colo`) و بعد شبکه را می‌شکند تا ثابت شود
    خطا به بالا پرت نمی‌شود.
    """
    import urllib.request

    real_body = (b"fl=123abc\nh=cp.cloudflare.com\nip=203.0.113.7\n"
                 b"ts=1785367152.1\nvisit_scheme=https\ncolo=IAD\n"
                 b"sliver=none\nhttp=http/2\nloc=US\ntls=TLSv1.3\n")

    class _Resp:
        def read(self, n=-1):
            return real_body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    orig = urllib.request.urlopen
    try:
        urllib.request.urlopen = lambda *a, **k: _Resp()
        got = pipeline.exit_country()
        assert got is not None, "پاسخِ سالم باید تجزیه شود"
        assert got.get("loc") == "US", f"loc غلط: {got!r}"
        assert got.get("colo") == "IAD", f"colo غلط: {got!r}"
        assert got.get("source") == pipeline.TRACE_URL, f"source غلط: {got!r}"
        # ip نباید در گزارشِ عمومی بیفتد
        assert "ip" not in got, f"نشانیِ IP نباید منتشر شود: {got!r}"

        # شبکه خراب ⇒ None، نه استثنا
        def boom(*a, **k):
            raise OSError("network is unreachable")

        urllib.request.urlopen = boom
        assert pipeline.exit_country() is None, (
            "خطای شبکه باید None بدهد، نه استثنا")

        # پاسخی که هیچ کلیدی ندارد — مثلاً صفحهٔ خطای یک captive portal یا
        # یک پراکسیِ میانی. این حالت با «خطای شبکه» یکی نیست: اتصال موفق
        # است ولی محتوا بی‌ربط. باید None بدهد، نه نقشهٔ تهی؛ چون `{}` در
        # health.json یعنی «سنجیده شد و کشوری نداشت» در حالی که واقعیت
        # «سنجیده نشد» است و این دو برای عیب‌یابی یکی نیستند.
        # (این حالت با جهشِ m4 کشف شد: آزمونِ قبلی این شاخه را نمی‌سنجید.)
        class _Html:
            def read(self, n=-1):
                return b"<html><body>403 Forbidden</body></html>"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        urllib.request.urlopen = lambda *a, **k: _Html()
        got_html = pipeline.exit_country()
        assert got_html is None, (
            f"پاسخِ غیرقابل‌تجزیه باید None بدهد، نه {got_html!r}")
    finally:
        urllib.request.urlopen = orig


def test_pipeline_reports_every_layer_with_input_output_time_and_reasons():
    """
    B13 چهار چیز می‌خواهد: ورودی، خروجی، زمان، و **دلیلِ حذف** برای هر لایه.
    این تست ساختار را روی یک اجرای واقعیِ آبشار (با L3ِ بدل) می‌سنجد.
    """
    import tempfile

    good = "vless://a@1.1.1.1:443?security=tls#a"
    rows = [_pl_row(good, delay=100)]

    # ── چرا ورودی **نامتقارن** است ─────────────────────────────────────────
    # یک سطرِ نامعتبر لازم است تا «ورودیِ خام» و «چیزی که از L0/L1 رد شد»
    # دو عددِ متفاوت باشند (سنجیده شد: input=2 ولی kept=1). با ورودیِ
    # یک‌سطریِ سالم هر دو برابرِ ۱ می‌شوند و تست نسبت به این اشتباه که
    # ورودیِ L2 از شمارشِ خام برداشته شود **کور** می‌ماند — دقیقاً همان
    # اشتباهی که در اجرای زنده رخ داد (۳۰۰ در برابرِ ۲۹۵).
    # همچنین دو نرخِ عبور از هم جدا می‌شوند: ۱/۲=۵۰٪ در برابرِ ۱/۱=۱۰۰٪.
    lines = [good, "این یک کانفیگ نیست"]

    with tempfile.TemporaryDirectory() as out:
        with open(os.path.join(out, "health.json"), "w", encoding="utf-8") as fh:
            json.dump({"brand": "@Raydikalx", "sources": []}, fh)

        real_check = reachability.check_lines
        real_country = pipeline.exit_country
        try:
            # بدل، رفتارِ **واقعیِ** `check_lines` را بازمی‌سازد: سطرهای خام
            # را می‌گیرد و `configs_in` را برابرِ ورودیِ خام می‌گذارد،
            # و `configs_open_pct` را هم نسبت به همان خام حساب می‌کند.
            reachability.check_lines = lambda L: {
                "kept_open": [good],
                "stats": {"configs_in": 2, "configs_open": 1,
                          "configs_open_pct": 50.0, "dns_failed": 0,
                          "dns_s": 0.1, "tcp_s": 0.2,
                          "fd_before": 4, "fd_after": 4},
            }
            pipeline.exit_country = lambda *a, **k: {"loc": "US", "colo": "IAD"}
            with _StubL3([rows, rows, rows]):
                res = pipeline.run_pipeline(lines, out)
        finally:
            reachability.check_lines = real_check
            pipeline.exit_country = real_country

        casc = res["stats"]["cascade"]
        assert casc["exit_country"]["loc"] == "US", (
            f"کشورِ خروج ثبت نشد: {casc.get('exit_country')!r}")

        layers = casc["layers"]
        for name in ("l0_l1", "l2", "l3"):
            assert name in layers, f"لایهٔ «{name}» در گزارش نیست: {list(layers)}"
            assert "seconds" in layers[name], f"زمانِ «{name}» ثبت نشده"
            assert isinstance(layers[name]["seconds"], (int, float)), (
                f"زمانِ «{name}» عدد نیست: {layers[name]['seconds']!r}")

        for name in ("l0_l1", "l2"):
            for k in ("in", "out"):
                assert k in layers[name], f"«{k}» برای «{name}» ثبت نشده"

        # دلیلِ حذف — همان چیزی که `check_lines` بیرون نمی‌دهد
        dropped = layers["l0_l1"]["dropped"]
        assert isinstance(dropped, dict), f"dropped باید نقشه باشد: {dropped!r}"
        for reason in (filters.REASON_UNPARSABLE, filters.REASON_INVALID_PORT,
                       filters.REASON_INVALID_UUID, filters.REASON_UNROUTABLE,
                       filters.REASON_INVALID_SERVER):
            assert reason in dropped, (
                f"دلیلِ «{reason}» در گزارش نیست: {sorted(dropped)}")

        assert layers["l3"]["rounds"] == 3, f"تعدادِ راند: {layers['l3']!r}"
        assert casc["total_seconds"] >= 0

        # ── زنجیره باید حسابی درست باشد ────────────────────────────────────
        # خروجیِ هر لایه ورودیِ لایهٔ بعد است. این در یک اجرای واقعی نقض
        # شده بود: `reachability.check_lines` سطرهای خام را می‌گیرد و
        # `configs_in` را برابرِ ورودیِ **خام** می‌گذارد (۳۰۰) در حالی که
        # L0/L1 تنها ۲۹۵ را نگه داشته بود. گزارش این‌طور خوانده می‌شد که
        # ۵ کانفیگ از هیچ‌جا پیدا شده‌اند.
        assert layers["l2"]["in"] == layers["l0_l1"]["out"], (
            f"زنجیره پاره است: L0/L1 خروجی={layers['l0_l1']['out']} ولی "
            f"ورودیِ L2={layers['l2']['in']}")
        assert layers["l3"]["in"] == layers["l2"]["out"], (
            f"زنجیره پاره است: L2 خروجی={layers['l2']['out']} ولی "
            f"ورودیِ L3={layers['l3']['in']}")
        # و `in`/`out` هر لایه باید با دلایلِ حذف جمع بزند
        assert (layers["l0_l1"]["in"] - layers["l0_l1"]["out"]
                == sum(layers["l0_l1"]["dropped"].values())), (
            f"جمعِ دلایلِ حذف با اختلافِ ورودی/خروجی نمی‌خواند: "
            f"{layers['l0_l1']!r}")
        # درصدِ عبورِ L2 باید نسبت به ورودیِ **همان لایه** باشد
        exp = round(100.0 * layers["l2"]["out"] / layers["l2"]["in"], 2)
        assert abs(layers["l2"]["open_pct"] - exp) < 0.01, (
            f"open_pct نسبت به ورودیِ لایه نیست: "
            f"{layers['l2']['open_pct']} در برابرِ {exp}")

        # و در health.json هم نشسته باشد
        with open(os.path.join(out, "health.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        assert doc.get("brand") == "@Raydikalx", "ادغام brand را پاک کرد"
        assert doc["cascade"]["layers"]["l3"]["rounds"] == 3, (
            "بلوکِ cascade در health.json ننشست")


# ──────────────────────────────────────────────────────────────────────────────
# B5 در CI — گامِ آبشار در ورک‌فلو
# ──────────────────────────────────────────────────────────────────────────────

def test_workflow_runs_the_cascade_before_it_validates_and_publishes():
    """
    ترتیبِ گام‌ها **رفتار** است، نه سلیقه.

    اگر آبشار بعد از اعتبارسنجی بیاید، دسته‌های تازه‌ساخته هرگز سنجیده
    نمی‌شوند؛ و اگر بعد از انتشار بیاید، همان دور منتشر نمی‌شوند. پس
    این تست اندیسِ واقعیِ گام‌ها را در YAMLِ تجزیه‌شده مقایسه می‌کند، نه
    متنِ فایل را.
    """
    doc = yaml.safe_load(_workflow_text())
    steps = doc["jobs"]["aggregate"]["steps"]
    names = [s.get("name", "") for s in steps]

    def idx(pred, what):
        hits = [i for i, n in enumerate(names) if pred(n)]
        assert hits, f"گامِ «{what}» در ورک‌فلو نیست: {names}"
        return hits[0]

    cascade = idx(lambda n: "L3 cascade" in n, "آبشار L3")
    validate = idx(lambda n: n.startswith("🔍 Validate"), "اعتبارسنجی")
    publish = idx(lambda n: "Publish" in n, "انتشار")

    assert cascade < validate, (
        f"آبشار (گام {cascade}) بعد از اعتبارسنجی (گام {validate}) اجرا "
        f"می‌شود ⇒ دسته‌های verified/fast/secure هرگز سنجیده نمی‌شوند")
    assert validate < publish, (
        f"اعتبارسنجی (گام {validate}) بعد از انتشار (گام {publish}) است ⇒ "
        f"دروازه بی‌اثر می‌شود")

    step = steps[cascade]
    run = step.get("run", "")
    assert "scripts/pipeline.py" in run, (
        f"گامِ آبشار خودِ pipeline.py را صدا نمی‌زند: {run!r}")
    assert "all/configs.txt" in run, (
        f"ورودیِ آبشار باید خروجیِ همین دور باشد؛ دیده شد: {run!r}")

    # این لایه به شبکه وابسته است و **نباید** انتشارِ all/heavy/light را
    # بشکند — آن‌ها با معیارِ دیگری تولید می‌شوند.
    assert step.get("continue-on-error") is True, (
        "گامِ آبشار continue-on-error ندارد ⇒ یک دورِ بدشبکه کلِ انتشار را "
        "می‌شکند")

    # بودجهٔ سنجیده‌شده ۱۴۹٫۳۴ ثانیه بود؛ سقف باید وجود داشته باشد و از آن
    # بزرگ‌تر ولی از بودجهٔ ۹۰۰ ثانیه‌ایِ CI کوچک‌تر باشد.
    tmo = step.get("timeout-minutes")
    assert isinstance(tmo, int), (
        f"گامِ آبشار سقفِ زمانی ندارد ⇒ یک اجرای گیرکرده runner را می‌بلعد "
        f"(دیده شد: {tmo!r})")
    assert 149.34 / 60.0 < tmo <= 15, (
        f"سقفِ زمانیِ {tmo} دقیقه با بودجهٔ سنجیده‌شدهٔ ۱۴۹٫۳۴s نمی‌خواند")


def test_workflow_publishes_the_cascade_categories_it_builds():
    """
    اشکالی که با خواندنِ گامِ انتشار پیدا شد، نه با حدس.

    درختِ snapshot از `$ANCHOR` ساخته می‌شود و **فقط** مسیرهای
    `$OUTPUT_PATHS` را stage می‌کند. پس اگر آبشار `verified/` را بسازد ولی
    آن مسیر در فهرست نباشد، فایل تولید می‌شود و بعد **بی‌صدا دور ریخته
    می‌شود** — بدونِ هیچ خطایی. این تست همان سوراخ را می‌بندد.
    """
    import re as _re

    text = _workflow_text()
    m = _re.search(r'OUTPUT_PATHS="([^"]*)"', text)
    assert m, "متغیرِ OUTPUT_PATHS در گامِ انتشار پیدا نشد"
    paths = m.group(1).split()

    for need in ("verified", "fast", "secure", "top100.txt"):
        assert need in paths, (
            f"«{need}» در OUTPUT_PATHS نیست ⇒ آبشار می‌سازدش و انتشار "
            f"بی‌صدا دورش می‌ریزد. فهرستِ دیده‌شده: {paths}")

    # مسیرهای قدیمی نباید قربانیِ افزودنِ جدیدها شده باشند.
    for old in ("all", "heavy", "light", "index.json", "health.json"):
        assert old in paths, f"مسیرِ قدیمیِ «{old}» از OUTPUT_PATHS افتاده"


def _summary_cascade_snippet() -> str:
    """کدِ پایتونِ بلوکِ «نرخِ کارکرد» را از گامِ خلاصه بیرون می‌کشد.

    از خودِ YAML خوانده می‌شود تا تودرتوییِ ۱۰ فاصله‌ای دستی حذف نشود:
    `run: |` را که yaml باز می‌کند، فاصله‌ها همان‌جا برداشته می‌شوند.
    """
    import re as _re

    doc = yaml.safe_load(_workflow_text())
    job = doc["jobs"][next(iter(doc["jobs"]))]
    steps = [s for s in job["steps"] if "Job summary" in str(s.get("name", ""))]
    assert len(steps) == 1, f"گامِ «Job summary» یکتا نیست: {len(steps)}"
    blocks = _re.findall(
        r"python - <<'PY' >> \"\$GITHUB_STEP_SUMMARY\"\n(.*?)\nPY\n",
        steps[0]["run"], _re.S)
    casc = [b for b in blocks if "cascade" in b]
    assert len(casc) == 1, (
        f"باید دقیقاً یک بلوکِ خلاصهٔ آبشار باشد، {len(casc)} پیدا شد")
    return casc[0]


def test_workflow_summary_reports_the_measured_working_rate_every_run():
    """
    شرطِ خروجیِ ② فاز B: نرخِ کارکردِ `verified/` باید «با CI» سنجیده شود،
    نه یک‌بار روی یک ماشین و بعد به‌صورت عددِ ثابت در README بماند.

    این تست متن را match نمی‌کند — خودِ بلوک را **اجرا** می‌کند، چون یک
    بلوکِ خلاصه که syntax درستی دارد ولی عدد اشتباه می‌دهد بدتر از نبودنش
    است.

    سه سناریو:
      ۱) آبشار موجود → درصدها باید نسبت به **کلِ pool** حساب شوند، نه نسبت
         به ورودیِ L3. (تفاوتشان این‌جا ۵٪ در برابر ۱۲٫۵٪ است.)
      ۲) آبشار غایب (مرحله `continue-on-error` شکسته) → خروجیِ خالی، بدونِ
         استثنا؛ خلاصهٔ خراب کلِ گزارش را می‌بلعد.
      ۳) `exit_country` تهی → «از کجا» نامعلوم، ولی گزارش باید بایستد.
    """
    import subprocess as _sp
    import tempfile as _tf

    code = _summary_cascade_snippet()
    cascade = {
        "exit_country": {"loc": "DE", "colo": "FRA",
                         "source": "https://example.invalid/trace"},
        "layers": {
            "l0_l1": {"in": 1000, "out": 900,
                      "dropped": {"unparsable": 100}, "seconds": 0.5},
            "l2": {"in": 900, "out": 400, "open_pct": 44.44, "seconds": 9.0},
            "l3": {"in": 400, "rounds": 3, "per_run_ok": [80, 70, 60],
                   "ever_ok": 90, "stable": 50, "flaky_pct": 44.44,
                   "seconds": 30.0},
        },
        "buckets": {"verified": 50, "fast": 20, "secure": 7, "top": 50},
        "total_seconds": 39.5,
    }

    def render(doc) -> tuple[int, str, str]:
        with _tf.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "health.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False)
            with open(os.path.join(tmp, "snippet.py"), "w",
                      encoding="utf-8") as fh:
                fh.write(code + "\n")
            p = _sp.run([sys.executable, "snippet.py"], cwd=tmp,
                        capture_output=True, text=True, timeout=120)
            return p.returncode, p.stdout, p.stderr

    # ۱) آبشارِ موجود
    rc, out, err = render({"summary": {}, "cascade": cascade})
    assert rc == 0, f"بلوکِ خلاصه نباید خطا بدهد: {err[-400:]}"
    assert "DE/FRA" in out, f"محلِ سنجش باید ذکر شود: {out!r}"
    assert "50" in out and "90" in out, out
    # ۵۰ از ۱۰۰۰ = ۵٫۰٪ ؛ اگر مخرج اشتباه (۴۰۰) باشد ۱۲٫۵٪ می‌شود
    assert "5.0%" in out, (
        f"درصدِ پایدار باید نسبت به کلِ pool (۱۰۰۰) باشد، نه ورودیِ L3: {out!r}")
    assert "12.5%" not in out, (
        f"مخرجِ اشتباه (ورودیِ L3) به‌کار رفته است: {out!r}")
    assert "9.0%" in out, f"درصدِ «حداقل یک‌بار» غایب است: {out!r}"
    assert "[80, 70, 60]" in out, (
        f"شمارشِ هر راند باید دیده شود، وگرنه پایداری قابلِ بازبینی نیست: {out!r}")
    assert "verified=50" in out and "secure=7" in out, out

    # ۲) کنترلِ منفی: آبشار نیست → سکوت، نه خطا
    rc, out, err = render({"summary": {}, "sources": []})
    assert rc == 0, f"غیبتِ آبشار نباید خلاصه را بشکند: {err[-400:]}"
    assert out.strip() == "", f"باید ساکت بماند، این چاپ شد: {out!r}"

    # ۳) exit_country تهی
    no_geo = json.loads(json.dumps(cascade))
    no_geo["exit_country"] = None
    rc, out, err = render({"summary": {}, "cascade": no_geo})
    assert rc == 0, f"نبودِ ژئو نباید گزارش را بشکند: {err[-400:]}"
    assert "?/?" in out, f"محلِ نامعلوم باید صریح باشد: {out!r}"


def test_workflow_treats_cascade_output_as_output_not_as_source():
    """
    `is_output_path` قلبِ گاردِ رگرسیونِ سورس است.

    اگر `verified/*` را «سورس» بشمارد، وجودِ آن هر بار به‌عنوان «تغییرِ
    سورس» دیده می‌شود و انتشار در حلقهٔ تلاشِ مجدد گیر می‌کند. این تست
    خودِ تابعِ شل را جدا می‌کند و **اجرا** می‌کند — به متن اکتفا نمی‌کند.
    """
    import re as _re
    import subprocess

    text = _workflow_text()
    m = _re.search(r"is_output_path\(\)\s*\{(.*?)\n          \}", text, _re.S)
    assert m, "تابعِ is_output_path در گامِ انتشار پیدا نشد"
    body = m.group(1)

    fn = "is_output_path() {" + body + "\n}\n"
    script = fn + '\nfor p in "$@"; do\n' \
                  '  if is_output_path "$p"; then echo "OUT $p"; ' \
                  'else echo "SRC $p"; fi\ndone\n'

    cases_out = ["verified/configs.txt", "verified/singbox.json",
                 "fast/clash.yaml", "secure/configs_base64.txt",
                 "top100.txt", "all/configs.txt", "health.json"]
    cases_src = ["scripts/pipeline.py", ".github/workflows/aggregate.yml",
                 "README.md"]

    proc = subprocess.run(["bash", "-c", script, "bash"] + cases_out + cases_src,
                          capture_output=True, text=True)
    assert proc.returncode == 0, f"اجرای تابع شکست: {proc.stderr}"
    verdict = dict(reversed(ln.split(" ", 1))
                   for ln in proc.stdout.strip().splitlines() if " " in ln)

    for p in cases_out:
        assert verdict.get(p) == "OUT", (
            f"«{p}» خروجی است ولی تابع «{verdict.get(p)}» گفت ⇒ گاردِ "
            f"رگرسیون آن را تغییرِ سورس می‌بیند و انتشار قفل می‌شود")
    for p in cases_src:
        assert verdict.get(p) == "SRC", (
            f"«{p}» سورس است ولی تابع «{verdict.get(p)}» گفت ⇒ ربات "
            f"می‌تواند کارِ مالک را پاک کند")


# ──────────────────────────────────────────────────────────────────────────────
# فاز E — کارگاه A: برندینگ یک **ناوردا** است، نه یک اتفاق
# ──────────────────────────────────────────────────────────────────────────────
# مالکِ مخزن صریحاً خواسته آیدی کانال «همیشه» روی کانفیگ‌ها باشد. پیش از این
# فاز، برندینگ عملاً ۱۰۰٪ بود ولی **هیچ تستی آن را قفل نکرده بود** — یعنی هر
# رگرسیونی بی‌صدا منتشر می‌شد. اندازه‌گیریِ فاز E سه ریسک پیدا کرد:
#
#   ۱. چهار fallbackِ «بی‌برند» در `converters.py` که *امروز* شلیک نمی‌کنند
#      (روی ۸٬۱۳۶ کانفیگِ واقعی سنجیده شد) ولی موضعِ دفاعی‌شان به سمتِ غلط بود.
#   ۲. نامِ سه گروهِ خروجی (`♻️ Auto` در clash و sing-box، `🔯 Fallback` در clash)
#      برند نداشتند — و در UIِ کلاینت **گروه نخستین چیزی است که کاربر می‌بیند**.
#   ۳. هیچ تستی روی نامِ گروه‌ها نبود؛ سوئیتِ ۱۴۰ تستی با نام‌های بی‌برند هم
#      سبز می‌ماند. همین ثابت می‌کند پوشش وجود نداشته.

def _e4_freeze_country(host: str, port: int) -> None:
    """کشور را در کش قفل می‌کند تا تست به DNS/GeoIP دست نزند (قطعی و بی‌شبکه)."""
    core._HOST_COUNTRY_CACHE[f"{host}:{port}".lower()] = ("DE", "🇩🇪")
    core._HOST_COUNTRY_CACHE[host.lower()] = ("DE", "🇩🇪")


#: ریمارک‌های خصمانه. هر ردیف یک شکستِ واقعی یا محتمل است، نه تزئین:
#:   • تبلیغِ کانالِ رقیب — یک موردِ **واقعی** در خروجیِ زنده دیده شده بود
#:   • خالی / فقط‌فاصله — مسیرِ fallbackها را فعال می‌کند
#:   • percent-encoded — اگر unquote نشود برند در متنِ خام گم می‌شود
#:   • یونیکد/RTL — شکستنِ تحلیل‌گرهای ساده
#:   • «a | b | c» — شکلِ لوله‌ای که می‌تواند تحلیلِ ریمارک را گمراه کند
#:   • از قبل برنددار — برندزنیِ دوباره نباید برند را تکرار کند
#:   • ۳۰۰ کاراکتر — طولِ بیمارگونه
_E4_REMARKS = [
    "",
    "📯1@oneclickvpnkeys",
    "%F0%9F%87%A9%F0%9F%87%AA%20DE%20node",
    "🇩🇪 آلمان — سرور تست",
    "a | b | c",
    "DE 🇩🇪 | @Raydikalx | DEADBE",
    "x" * 300,
    "  ",
]


def _e4_corpus():
    """پیکرهٔ خصمانه: ۷ خانوادهٔ پروتکل × ۸ ریمارک = ۵۶ کانفیگِ **خام** (بی‌برند)."""
    host, port = "test-node.example.com", 443
    uuid = "eb78e1f0-d921-4ca9-a889-261fcc5a0547"
    _e4_freeze_country(host, port)

    def vmess_json(rem: str) -> str:
        obj = {"v": "2", "ps": rem, "add": host, "port": str(port), "id": uuid,
               "aid": "0", "net": "ws", "type": "none", "host": host,
               "path": "/", "tls": "tls", "sni": host, "scy": "auto"}
        body = base64.b64encode(
            json.dumps(obj, separators=(",", ":")).encode("utf-8")).decode("utf-8")
        return "vmess://" + body

    ss_ui = base64.b64encode(b"chacha20-ietf-poly1305:secretpass").decode().rstrip("=")
    bases = {
        "vmess-uri": f"vmess://{uuid}@{host}:{port}?encryption=none&security=tls&type=ws&path=%2F",
        "vless": f"vless://{uuid}@{host}:{port}?encryption=none&security=tls&type=ws&path=%2F&sni={host}",
        "trojan": f"trojan://password123@{host}:{port}?security=tls&type=tcp&sni={host}",
        "ss-sip002": f"ss://{ss_ui}@{host}:{port}",
        "hysteria2": f"hysteria2://password123@{host}:{port}?sni={host}",
        "tuic": f"tuic://{uuid}:password123@{host}:{port}?congestion_control=bbr&alpn=h3&sni={host}",
    }
    out = []
    for rem in _E4_REMARKS:
        out.append(("vmess-json", vmess_json(rem)))
        for kind, base in bases.items():
            out.append((kind, base if not rem else base + "#" + rem))
    return out


def _e4_remark_of(line: str) -> str:
    """
    ریمارکِ منتشرشدهٔ یک خط را می‌خواند — برای vmess از داخلِ base64/JSON.

    عمداً از `core` استفاده نمی‌کند تا تست، پیاده‌سازیِ زیرِ آزمون را بازگو
    نکند؛ وگرنه تست با هر باگی هم‌داستان می‌شود و بی‌ارزش است.
    """
    if line.startswith("vmess://"):
        body = line[8:].split("#")[0].strip()
        for pad in ("", "=", "==", "==="):
            try:
                obj = json.loads(
                    base64.urlsafe_b64decode(body + pad).decode("utf-8", "ignore"))
                if isinstance(obj, dict):
                    return str(obj.get("ps") or obj.get("name") or "")
            except Exception:
                continue
    if "#" in line:
        try:
            return urllib.parse.unquote(line.split("#", 1)[1])
        except Exception:
            return line.split("#", 1)[1]
    return ""


def test_branding_survives_every_adversarial_remark_in_the_text_outputs():
    """
    ناوردا: پس از `brand_remark` **هر** خط باید برند داشته باشد — مهم نیست
    ریمارکِ بالادست چه بوده. `configs.txt`، `configs_base64.txt`،
    `protocols/*` و `archive/*` همه از همین یک خط مشتق می‌شوند، پس این تست
    هر چهار قالبِ متنی را پوشش می‌دهد.
    """
    corpus = _e4_corpus()
    assert len(corpus) == 56, f"پیکره کوچک شده: {len(corpus)}"

    bad = []
    for kind, raw in corpus:
        branded = core.brand_remark(raw)
        if core.BRAND_CHANNEL not in _e4_remark_of(branded):
            bad.append((kind, _e4_remark_of(raw)[:40]))
    assert not bad, (
        f"{len(bad)} از {len(corpus)} کانفیگ بی‌برند منتشر می‌شوند — "
        f"خواستهٔ صریحِ مالک نقض می‌شود. نمونه: {bad[:5]}")

    # برندِ رقیب باید **بازنویسی** شود، نه اینکه کنارِ برندِ ما بنشیند.
    ad = [ln for k, ln in corpus if k == "vless" and "oneclickvpnkeys" in ln][0]
    assert "oneclickvpnkeys" not in _e4_remark_of(core.brand_remark(ad)), \
        "تبلیغِ کانالِ رقیب در ریمارکِ منتشرشدهٔ ما باقی مانده است"


def test_branding_survives_in_clash_and_singbox_for_the_adversarial_corpus():
    """
    همان ناوردا در دو قالبِ **ساختاریافته**، با تحلیل‌گرِ رسمی (yaml/json) نه
    regex — چون در فاز E یک «یافتهٔ» غلط دقیقاً از همین اشتباه زاده شد:
    regexِ ساده‌تر از قالبِ داده، `proxy-group` را `proxy` شمرد و ۲ موردِ
    بی‌برندِ کاذب ساخت. قاعده: وقتی ابزارِ سنجش از قالبِ داده ساده‌تر است،
    مرجع، تحلیل‌گرِ رسمی است.
    """
    branded = [core.brand_remark(ln) for _, ln in _e4_corpus()]

    doc = yaml.safe_load(converters.build_clash_yaml(branded))
    names = [p["name"] for p in doc["proxies"]]
    assert names, "clash هیچ نودی تولید نکرد — تست بی‌معنا می‌شود"
    unbranded = [n for n in names if core.BRAND_CHANNEL not in n]
    assert not unbranded, f"{len(unbranded)} نامِ نودِ clash بی‌برند: {unbranded[:5]}"

    sb = json.loads(converters.build_singbox_json(branded))
    node_tags = [o["tag"] for o in sb["outbounds"]
                 if o["type"] not in ("selector", "urltest", "direct")]
    assert node_tags, "sing-box هیچ outbound نودی تولید نکرد"
    unbranded = [t for t in node_tags if core.BRAND_CHANNEL not in t]
    assert not unbranded, f"{len(unbranded)} تگِ sing-box بی‌برند: {unbranded[:5]}"


def test_every_output_group_name_carries_the_brand():
    """
    گروه‌ها در UIِ کلاینت **بالاتر از** فهرستِ نودها دیده می‌شوند، پس بی‌برند
    بودنشان از بی‌برند بودنِ یک نود بدتر است. تا پیش از فاز E سه گروه بی‌برند
    بودند: `♻️ Auto` (clash و sing-box) و `🔯 Fallback` (clash).
    """
    branded = [core.brand_remark(ln) for _, ln in _e4_corpus()]

    doc = yaml.safe_load(converters.build_clash_yaml(branded))
    gnames = [g["name"] for g in doc["proxy-groups"]]
    assert len(gnames) >= 3, f"تعدادِ گروه‌های clash کم شد: {gnames}"
    for n in gnames:
        assert core.BRAND_CHANNEL in n, f"گروهِ clash بی‌برند: {n!r}"

    for rule in doc["rules"]:
        target = rule.split(",")[-1]
        assert target in gnames, f"هدفِ rule وجود ندارد: {target!r}"
        assert core.BRAND_CHANNEL in target, f"هدفِ rule بی‌برند: {target!r}"

    sb = json.loads(converters.build_singbox_json(branded))
    gtags = [o["tag"] for o in sb["outbounds"] if o["type"] in ("selector", "urltest")]
    assert len(gtags) >= 2, f"تعدادِ گروه‌های sing-box کم شد: {gtags}"
    for t in gtags:
        assert core.BRAND_CHANNEL in t, f"گروهِ sing-box بی‌برند: {t!r}"
    assert core.BRAND_CHANNEL in sb["route"]["final"], "route.final بی‌برند است"


def test_no_group_reference_is_left_dangling():
    """
    نامِ گروه در چند نقطه ارجاع می‌شود: `proxies` گروهِ select، `rules`،
    `outbounds`/`default` سلکتور، `route.final` و `dns…detour`. اگر نام در یک
    نقطه عوض شود و در بقیه نه، فایل **بی‌صدا** خراب می‌شود: کلاینت گروهی را
    می‌جوید که وجود ندارد. برای همین نام‌ها در `converters.GROUP_*` یک‌جا
    تعریف شده‌اند؛ این تست همان قرارداد را قفل می‌کند.
    """
    branded = [core.brand_remark(ln) for _, ln in _e4_corpus()]

    doc = yaml.safe_load(converters.build_clash_yaml(branded))
    universe = ({p["name"] for p in doc["proxies"]}
                | {g["name"] for g in doc["proxy-groups"]})
    for g in doc["proxy-groups"]:
        for ref in g.get("proxies", []):
            assert ref in universe, \
                f"گروهِ {g['name']!r} به {ref!r} ارجاع می‌دهد که وجود ندارد"

    # `rules` جدا بررسی می‌شود، نه با فرضِ «چون گروه‌ها درست‌اند قاعده هم
    # درست است». جهش‌سنجی نشان داد نبودِ این بخش یک شکافِ واقعی بود: قاعده‌ی
    # `MATCH,<گروهِ ناموجود>` از همهٔ بررسی‌های قبلی سالم رد می‌شد و کلاینت
    # عملاً هیچ ترافیکی را پروکسی نمی‌کرد.
    assert doc.get("rules"), "Clash بدونِ هیچ قاعده‌ای منتشر شده است"
    for rule in doc["rules"]:
        parts = [s.strip() for s in str(rule).split(",")]
        # قالبِ Clash: «MATCH,TARGET» یا «TYPE,VALUE,TARGET[,params]»
        target = parts[1] if parts[0].upper() == "MATCH" else (
            parts[2] if len(parts) >= 3 else None)
        assert target, f"هدفِ قاعده‌ی {rule!r} قابلِ استخراج نیست"
        assert target in universe or target.upper() in ("DIRECT", "REJECT"), (
            f"قاعده‌ی {rule!r} به {target!r} ارجاع می‌دهد که نه نود است نه گروه "
            f"⇒ کلاینت هیچ چیز را پروکسی نمی‌کند")

    sb = json.loads(converters.build_singbox_json(branded))
    tags = {o["tag"] for o in sb["outbounds"]}
    for o in sb["outbounds"]:
        if o["type"] in ("selector", "urltest"):
            for ref in o.get("outbounds", []):
                assert ref in tags, f"{o['tag']!r} به {ref!r} ارجاع می‌دهد که وجود ندارد"
            if o.get("default"):
                assert o["default"] in tags, f"defaultِ {o['tag']!r} وجود ندارد"
    for srv in sb["dns"]["servers"]:
        if srv.get("detour"):
            assert srv["detour"] in tags, f"detourِ DNS وجود ندارد: {srv['detour']!r}"

    # همان شکاف در sing-box: `route.final` معادلِ `MATCH` در Clash است.
    final = sb["route"].get("final")
    assert final, "sing-box بدونِ route.final منتشر شده است"
    assert final in tags, (
        f"route.final = {final!r} در هیچ outboundای وجود ندارد ⇒ فایل بی‌صدا "
        f"خراب است")
    for r in (sb["route"].get("rules") or []):
        ob = r.get("outbound")
        if ob:
            assert ob in tags, f"قاعده‌ی route به {ob!r} ارجاع می‌دهد که نیست"
    # سرورِ DNSِ نهایی هم باید موجود باشد، وگرنه resolve بی‌صدا می‌شکند
    dns_tags = {s["tag"] for s in sb["dns"]["servers"] if s.get("tag")}
    if sb["dns"].get("final"):
        assert sb["dns"]["final"] in dns_tags, "dns.final وجود ندارد"
    for r in (sb["dns"].get("rules") or []):
        if r.get("server"):
            assert r["server"] in dns_tags, f"قاعده‌ی DNS به {r['server']!r} …"


def test_a_node_can_never_shadow_a_group_name():
    """
    در Clash فضایِ نامِ گروه و نود **یکی** است. نودی که همنامِ یک گروه شود،
    ارجاعِ گروه را می‌دزدد و کلاینت به‌جای گروه به آن نود می‌رسد. امروز با
    برندینگِ ۱۰۰٪ برخورد ممکن نیست، ولی درستی نباید به «بختِ داده» بند باشد:
    نامِ گروه‌ها از پیش در `used_names`/`used_tags` رزرو شده‌اند.
    """
    host, port = "shadow-test.example.com", 8443
    _e4_freeze_country(host, port)
    uuid = "eb78e1f0-d921-4ca9-a889-261fcc5a0547"

    hostile = [
        f"vless://{uuid}@{host}:{port}?encryption=none&security=tls&type=tcp"
        f"&sni={host}#{urllib.parse.quote(g)}"
        for g in (converters.GROUP_MAIN, converters.GROUP_AUTO,
                  converters.GROUP_FALLBACK)
    ]

    doc = yaml.safe_load(converters.build_clash_yaml(hostile))
    gnames = {g["name"] for g in doc["proxy-groups"]}
    pnames = [p["name"] for p in doc["proxies"]]
    assert not (set(pnames) & gnames), (
        f"نودی همنامِ گروه منتشر شد ⇒ ارجاعِ گروه می‌شکند: "
        f"{sorted(set(pnames) & gnames)}")
    assert len(set(pnames)) == len(pnames), "نامِ نودها یکتا نیست"

    sb = json.loads(converters.build_singbox_json(hostile))
    gtags = {o["tag"] for o in sb["outbounds"] if o["type"] in ("selector", "urltest")}
    ntags = [o["tag"] for o in sb["outbounds"]
             if o["type"] not in ("selector", "urltest", "direct")]
    assert not (set(ntags) & gtags), \
        f"outbound همنامِ گروه منتشر شد: {sorted(set(ntags) & gtags)}"


# ──────────────────────────────────────────────────────────────────────────────
# E-2 / E-5 / E-9 / E-10 — قفلِ fallbackهای برنددار، idempotency، قطعیتِ base64
#                          و پینِ نسخهٔ Python
# ──────────────────────────────────────────────────────────────────────────────
# این نیمهٔ دوم بلوکِ فاز E است. نیمهٔ اول (پیکرهٔ خصمانه + گروه‌ها) بالاتر است و
# کمک‌تابع‌های `_e4_corpus` / `_e4_remark_of` / `_e4_freeze_country` را تعریف
# کرده؛ اینجا از همان‌ها استفاده می‌شود تا دو پیکرهٔ موازی و واگرا نداشته باشیم.


def test_converter_default_names_are_branded_not_bare_protocol():
    """E-2 — هیچ نودی نباید با نامِ «برهنه»ی پروتکل («vmess»/«ss»/…) منتشر شود.

    چرا رفتاری و نه جست‌وجویِ متنِ سورس: کامنت‌های خودِ `converters.py` عبارتِ
    قدیمیِ `or "vmess"` را برای توضیحِ «قبلاً چه بود» نقل می‌کنند. آزمونی که در
    متنِ فایل بگردد، روی مستندسازیِ درست مثبتِ کاذب می‌دهد — همان درسی که در این
    مخزن قبلاً با `str.index()` ثبت شده است. پس رفتار سنجیده می‌شود.

    سه لایه پوشش داده می‌شود، چون سه نقطهٔ متفاوتِ کد است:
      ۱) خودِ `_branded_fallback` (واحد)
      ۲) مسیرِ `parse_proxy` — جایی که ریمارکِ بالادست خالی/غایب است
      ۳) موقعیتِ دفاعیِ درونِ `build_clash_yaml` / `build_singbox_json` که با
         دادهٔ امروزی **دست‌نیافتنی** است. برای رسیدن به آن، مبدل‌های سطحِ‌پایین
         موقتاً monkeypatch می‌شوند تا نام/تگِ خالی برگردانند. بدونِ این کار آن
         دو خط هرگز اجرا نمی‌شوند و «پوشش» توهمی است.
    """
    brand = converters.BRAND

    # ── لایهٔ ۱: واحد ────────────────────────────────────────────────────────
    for kind in (None, "", "   ", "vmess", "vless", "ss", "trojan", "🙂"):
        got = converters._branded_fallback(kind)
        assert brand in got, (
            f"_branded_fallback({kind!r}) = {got!r} بی‌برند است ⇒ نودِ بی‌نام "
            f"بی‌برند منتشر می‌شود")
        assert got != (kind or ""), "نام نباید فقط نامِ پروتکلِ برهنه باشد"
    # ورودیِ تهی نباید نامِ بی‌معنیِ « | @brand» بسازد
    assert converters._branded_fallback(None) == f"node | {brand}"
    assert converters._branded_fallback("") == converters._branded_fallback("   ")
    # قطعی است: فقط تابعِ kind، بی‌اثرِ زمان/موقعیت
    assert (converters._branded_fallback("vmess")
            == converters._branded_fallback("vmess"))

    # ── لایهٔ ۲: مسیرِ parse_proxy با ریمارکِ غایب ───────────────────────────
    uu = "eb78e1f0-d921-4ca9-a889-261fcc5a0547"
    host = "test-node.example.com"

    vmess_obj = {"v": "2", "ps": "", "add": host, "port": "443", "id": uu,
                 "aid": "0", "net": "tcp", "type": "none", "tls": "tls"}
    cases = {
        "vmess (ps خالی)": "vmess://" + base64.b64encode(
            json.dumps(vmess_obj).encode()).decode(),
        "vless (بدون #)": f"vless://{uu}@{host}:443?security=tls&type=tcp",
        "trojan (بدون #)": f"trojan://password123@{host}:443?security=tls",
    }
    for label, line in cases.items():
        p = converters.parse_proxy(line)
        assert p is not None, f"«{label}» باید پارس شود"
        assert brand in (p.get("name") or ""), (
            f"«{label}» نامِ {p.get('name')!r} گرفت — بی‌برند")

    # کلیدِ ps کاملاً غایب (نه خالی) هم همان مسیر را می‌رود
    vmess_obj.pop("ps")
    p = converters.parse_proxy("vmess://" + base64.b64encode(
        json.dumps(vmess_obj).encode()).decode())
    assert p is not None and brand in p["name"], "vmess بدون کلیدِ ps بی‌برند شد"

    # ── لایهٔ ۳: موقعیتِ دفاعیِ درونِ سازندهٔ خروجی ──────────────────────────
    lines = [ln for _k, ln in _e4_corpus()]
    _e4_freeze_country(host, 443)

    orig_clash = converters._to_clash_proxy
    orig_sing = converters._to_singbox_outbound
    try:
        def _blank_name(p):
            cp = orig_clash(p)
            if cp:
                cp = dict(cp)
                cp["name"] = ""          # ← شبیه‌سازیِ مبدلی که نام نمی‌دهد
            return cp

        converters._to_clash_proxy = _blank_name
        doc = yaml.safe_load(converters.build_clash_yaml(lines))
        names = [p["name"] for p in doc["proxies"]]
        assert names, "پیکره باید حداقل یک پروکسیِ Clash تولید کند"
        unbranded = [n for n in names if brand not in n]
        assert not unbranded, (
            f"{len(unbranded)} نودِ Clash با نامِ خالی به fallbackِ بی‌برند "
            f"رسید — نمونه: {unbranded[:3]}")
        # و یکتاسازی هم باید کار کند، وگرنه گروه به نودِ همنام می‌شکند
        assert len(set(names)) == len(names), "نام‌های fallback یکتا نشدند"
    finally:
        converters._to_clash_proxy = orig_clash

    try:
        def _blank_tag(p):
            ob = orig_sing(p)
            if ob:
                ob = dict(ob)
                ob["tag"] = ""
            return ob

        converters._to_singbox_outbound = _blank_tag
        sb = json.loads(converters.build_singbox_json(lines))
        tags = [o["tag"] for o in sb["outbounds"]
                if o["type"] not in ("selector", "urltest", "direct")]
        assert tags, "پیکره باید حداقل یک outboundِ نود تولید کند"
        unbranded = [t for t in tags if brand not in t]
        assert not unbranded, (
            f"{len(unbranded)} outboundِ sing-box با تگِ خالی به fallbackِ "
            f"بی‌برند رسید — نمونه: {unbranded[:3]}")
        assert len(set(tags)) == len(tags), "تگ‌های fallback یکتا نشدند"
    finally:
        converters._to_singbox_outbound = orig_sing

    # بازگردانیِ موفق را هم اثبات کن؛ وگرنه آزمون‌های بعدی روی حالتِ آلوده
    # اجرا می‌شوند و شکستشان گمراه‌کننده است.
    assert converters._to_clash_proxy is orig_clash
    assert converters._to_singbox_outbound is orig_sing


def test_brand_remark_is_idempotent_over_the_adversarial_corpus():
    """E-5 — `brand_remark` باید تابعِ خودتوان (idempotent) باشد.

    اهمیت: خط‌لوله ممکن است ورودی‌ای بگیرد که *قبلاً* برندخوردهٔ همین مخزن
    است (کانفیگ‌های ما در منابعِ دیگر بازنشر می‌شوند و از آن‌ها fetch می‌کنیم).
    اگر برندینگ خودتوان نباشد، ریمارک با هر دور رشد می‌کند:
    «DE | @X | AAA | @X | AAA | …» — و هم زشت است، هم در برخی کلاینت‌ها
    نامِ بیش‌ازحد بلند را می‌بُرد و برند را قربانی می‌کند.

    ناوردا روی *ریمارکِ استخراج‌شده* سنجیده می‌شود، نه روی رشتهٔ خامِ خط.
    دلیلِ اندازه‌گیری‌شده: در `vmess://` ریمارک درونِ JSONِ base64شده
    (کلیدِ `ps`) می‌نشیند، پس رشتهٔ برند در متنِ خامِ خط **صفر** بار دیده
    می‌شود در حالی که کاربر آن را می‌بیند. شمارشِ خام، آزمونی غلط می‌ساخت.
    """
    brand = core.BRAND_CHANNEL
    _e4_freeze_country("test-node.example.com", 443)

    for kind, line in _e4_corpus():
        once = core.brand_remark(line, 0)

        # (۱) دو بار = یک بار
        twice = core.brand_remark(once, 0)
        assert twice == once, (
            f"[{kind}] brand_remark خودتوان نیست:\n  once={once[:160]!r}"
            f"\n  twice={twice[:160]!r}")

        # (۲) پنج اعمالِ متوالی هم نقطهٔ ثابت را ترک نمی‌کند
        cur = once
        for i in range(5):
            nxt = core.brand_remark(cur, 0)
            assert nxt == cur, (
                f"[{kind}] در اعمالِ #{i + 2} از نقطهٔ ثابت خارج شد")
            cur = nxt

        # (۳) برند دقیقاً یک بار در ریمارک — نه صفر، نه تکراری
        rem = _e4_remark_of(once)
        cnt = rem.count(brand)
        assert cnt == 1, (
            f"[{kind}] برند {cnt} بار در ریمارک آمد (باید ۱): {rem[:160]!r}")

        # (۴) قالبِ سه‌بخشیِ «کشور | برند | TAG» حفظ شود و بخشِ سومْ همان
        #     برچسبِ هویتِ خطِ اصلی باشد (نه برچسبِ خطِ برندخورده — چون
        #     `dedup_key` نباید به ریمارک وابسته باشد).
        parts = [s.strip() for s in rem.split("|")]
        assert len(parts) >= 3, f"[{kind}] قالبِ ریمارک شکست: {rem[:160]!r}"
        assert parts[1] == brand, (
            f"[{kind}] برند در جایگاهِ دومِ ریمارک نیست: {parts!r}")
        assert parts[2] == core.stable_label(line), (
            f"[{kind}] برچسبِ هویت با stable_label(خطِ خام) نمی‌خواند ⇒ "
            f"هویت به ریمارک وابسته شده است")


def test_decode_base64_text_refuses_ambiguous_input_deterministically():
    """E-9 — رگرسیونِ وکتورهای base64: خروجی نباید به نسخهٔ Python وابسته باشد.

    زمینه (اندازه‌گیری‌شده در فاز E): `base64.b64decode(..., validate=False)`
    در Python ≤۳.۱۱ نویسه‌های بیرونِ الفبا — از جمله `=`ِ میانِ رشته — را دور
    می‌ریزد و *چیزی* برمی‌گرداند؛ در ۳.۱۲+ رفتارِ هرس تغییر کرده و خروجیِ
    دیگری می‌دهد. چون `dedup_key` روی همین خروجی ساخته می‌شود، هویتِ کانفیگ
    بین مفسرها فرق می‌کرد. `decode_base64_text` با «اول اعتبارسنجیِ نحوی،
    بعد دیکود» این را قطعی می‌کند: ورودیِ مبهم ⇒ `None`.

    مقادیرِ زیر همه *سنجیده* شده‌اند، نه حدس.
    """
    d = core.decode_base64_text

    # ── ورودیِ مبهم (padding در میانِ رشته) ⇒ قطعاً None ────────────────────
    ambiguous = [
        "QUJDRA==EFGH",          # کمینه‌ترین بازتولیدکنندهٔ اختلافِ نسخه‌ها
        "QUJDRA==@host:443",     # همان الگو در بافتِ واقعیِ ss:sip002
        "QUJDRQ=XYZ",            # یک `=` میانی
        "QUJD=RA==",             # `=` میانی + padding پایانی
        "====",                  # فقط padding
    ]
    for v in ambiguous:
        got = d(v)
        assert got is None, (
            f"{v!r} نحواً base64 نیست ولی تابع {got!r} داد ⇒ رفتارْ "
            f"نسخه‌وابسته باقی مانده است")

    # ── نویسهٔ بیرونِ الفبا ⇒ None (نه «هرسِ خاموش») ─────────────────────────
    for v in ("!!!!", "AB CD", "ab\ncd", "ABCD%3D", "زبان"):
        assert d(v) is None, f"{v!r} باید رد شود، نه هرس"

    # ── طولِ نامعتبر (۴k+1) ⇒ None ──────────────────────────────────────────
    for v in ("ABCDE", "a-b_c", "A"):
        assert d(v) is None, f"طولِ {len(v)} نمی‌تواند base64 معتبر باشد: {v!r}"

    # ── ورودیِ درست ⇒ دیکودِ درست (رگرسیونِ معکوس: تابع نباید همه را رد کند) ─
    good = {
        "QUJDRA==": "ABCD",
        "QUJDRA": "ABCD",       # بدون padding — پذیرفته و ترمیم می‌شود
        "SGVsbG8=": "Hello",
        "QQ==": "A",
    }
    for src, want in good.items():
        assert d(src) == want, f"{src!r} باید {want!r} بدهد، داد {d(src)!r}"

    # هر دو الفبا (استاندارد و url-safe) باید کار کنند، چون منابعِ بالادست
    # هر دو را می‌فرستند.
    raw = b"\xfb\xff\xfe~ok"
    std = base64.b64encode(raw).decode()
    url = base64.urlsafe_b64encode(raw).decode()
    assert "+" in std or "/" in std, "وکتورِ آزمون باید نویسهٔ افتراقی داشته باشد"
    assert "-" in url or "_" in url
    assert d(std) is not None and d(url) is not None, (
        "هر دو الفبا باید پشتیبانی شوند")
    assert d(std) == d(url), "دو الفبای همان بایت‌ها باید یک نتیجه بدهند"

    # ── تهی/None ⇒ None و هرگز استثنا ───────────────────────────────────────
    for v in ("", None):
        assert d(v) is None
    # قطعیت: ۳ فراخوانِ متوالی همان نتیجه
    for v in ambiguous + list(good):
        assert d(v) == d(v) == d(v)


def test_the_identity_functions_never_call_the_version_dependent_primitive():
    """E-9 — قفلِ ساختاری: مسیرِ هویت نباید مستقیماً `b64decode` صدا بزند.

    آزمونِ رفتاری بالا فقط *امروز* را می‌بندد؛ این آزمون **الگو** را می‌بندد:
    اگر کسی فردا در `dedup_key` دوباره `base64.b64decode(...)` بنویسد،
    ممکن است روی مفسرِ CI هم نتیجهٔ درست بدهد و آزمونِ رفتاری سبز بماند،
    در حالی که هویت دوباره نسخه‌وابسته شده است.

    از AST استفاده می‌شود، نه جست‌وجویِ متن: در همین فایل و در `core.py`
    نامِ `b64decode` داخلِ **کامنت** آمده (برای توضیحِ همین باگ)، و آزمونِ
    متنی روی مستندسازی مثبتِ کاذب می‌دهد — درسِ ثبت‌شدهٔ همین مخزن.
    """
    import ast as _ast
    import inspect as _inspect

    tree = _ast.parse(_inspect.getsource(core))
    funcs = {n.name: n for n in tree.body if isinstance(n, _ast.FunctionDef)}

    identity_path = ["dedup_key", "stable_label", "endpoint_of", "brand_remark"]
    for name in identity_path:
        assert name in funcs, f"تابعِ «{name}» در core.py پیدا نشد"
        offenders = []
        for sub in _ast.walk(funcs[name]):
            if isinstance(sub, _ast.Attribute) and "b64decode" in sub.attr:
                offenders.append(f"{name}: .{sub.attr} (خط {sub.lineno})")
            elif isinstance(sub, _ast.Name) and "b64decode" in sub.id:
                offenders.append(f"{name}: {sub.id} (خط {sub.lineno})")
        assert not offenders, (
            "مسیرِ هویت مستقیماً از پریمیتیوِ نسخه‌وابسته استفاده می‌کند "
            f"⇒ {offenders}. از `core.decode_base64_text()` استفاده کنید.")

    # روی معکوس هم صحت‌سنجی: آزمون باید *بتواند* تخلف را ببیند. اگر هیچ
    # تابعی در فایل b64decode نداشته باشد، آزمونِ بالا بی‌معنی و همیشه‌سبز
    # است. `try_base64_decode` استثنایِ **عمدی** است: روی *بدنهٔ منبع* کار
    # می‌کند نه روی هویت، و باید بیشینه‌بخشنده بماند.
    assert "try_base64_decode" in funcs, "تابعِ استثنا حذف/تغییرِ نام شده است"
    exception_hits = [
        sub.attr for sub in _ast.walk(funcs["try_base64_decode"])
        if isinstance(sub, _ast.Attribute) and "b64decode" in sub.attr]
    assert exception_hits, (
        "`try_base64_decode` دیگر b64decode صدا نمی‌زند ⇒ یا رفتارش عوض شده "
        "یا آزمونِ باقیِ این تابع سنجهٔ خود را از دست داده است")

    # و خودِ پریمیتیوِ قطعی باید فقط یک الفبا داشته باشد (urlsafe کافی است،
    # چون پیش از دیکود نویسه‌های `-_` و `+/` هر دو مجاز شمرده می‌شوند).
    assert "decode_base64_text" in funcs, "پریمیتیوِ قطعی حذف شده است"
    prim = [sub.attr for sub in _ast.walk(funcs["decode_base64_text"])
            if isinstance(sub, _ast.Attribute) and "b64decode" in sub.attr]
    assert prim == ["urlsafe_b64decode"], (
        f"decode_base64_text باید تنها از urlsafe_b64decode استفاده کند، "
        f"دیده شد: {prim}")


def test_workflow_pins_python_precisely_because_identity_depends_on_it():
    """E-10 — پینِ `python-version` در ورک‌فلو **بارکش** است، نه تزئینی.

    با اصلاحِ فاز E، `dedup_key` دیگر بین ۳.۱۰ و ۳.۱۳ فرق نمی‌کند (اثباتِ
    md5 روی کلِ ۸٬۱۳۶ کلید). ولی پینِ دقیق همچنان لازم است: هر رفتارِ
    نسخه‌وابستهٔ *بعدی* در کتابخانهٔ استانداردْ می‌تواند هویت را جابه‌جا کند و
    نتیجه‌اش «بازنویسیِ کلِ فایلِ خروجی در یک ران» است. این آزمون سه چیز را
    قفل می‌کند:

      ۱) حداقل یک مرحلهٔ `setup-python` وجود دارد (حذفش باید آزمون را بشکند)
      ۲) هر مرحله پینِ *صریح* دارد — نه غایب، نه `3.x`، نه فقط `3`
      ۳) مقدار در YAML **رشته** است. اگر بی‌نقل‌قول نوشته شود، YAML آن را
         عدد می‌خواند و `3.10` به `3.1` تبدیل می‌شود — نسخه‌ای که وجود ندارد
         و CI را می‌شکند یا بدتر، نسخهٔ نادرست نصب می‌کند.
    """
    doc = yaml.safe_load(_workflow_text())
    jobs = doc.get("jobs") or {}
    assert jobs, "ورک‌فلو هیچ jobای ندارد"

    pins = []
    for job_name, job in jobs.items():
        for step in (job.get("steps") or []):
            uses = str(step.get("uses") or "")
            if "actions/setup-python" in uses:
                pins.append((job_name, uses, (step.get("with") or {}).get(
                    "python-version")))

    assert pins, (
        "هیچ مرحلهٔ actions/setup-python پیدا نشد ⇒ CI روی Pythonِ پیش‌فرضِ "
        "runner اجرا می‌شود که GitHub بی‌اطلاع ما ارتقایش می‌دهد، و هویتِ "
        "کانفیگ‌ها می‌تواند یک‌شبه جابه‌جا شود")

    for job_name, uses, pin in pins:
        assert pin is not None, (
            f"[{job_name}/{uses}] بدونِ python-version ⇒ پین وجود ندارد")
        assert isinstance(pin, str), (
            f"[{job_name}] python-version باید در YAML نقل‌قول شود؛ الان "
            f"{type(pin).__name__} است ({pin!r}) — «3.10» بی‌نقل‌قول به «3.1» "
            f"تبدیل می‌شود")
        pin_s = pin.strip()
        assert pin_s, f"[{job_name}] python-version تهی است"
        bits = pin_s.split(".")
        assert len(bits) >= 2, (
            f"[{job_name}] پینِ «{pin_s}» دقیق نیست؛ حداقل major.minor لازم است")
        assert all(b.isdigit() for b in bits[:2]), (
            f"[{job_name}] پینِ «{pin_s}» شاملِ محدودهٔ شناور است (مثلِ x/*) — "
            f"نسخه باید عددیِ صریح باشد")


# ──────────────────────────────────────────────────────────────────────────────
# E-6 / E-11 — دروازهٔ انتشارِ برند و انتسابِ درستِ آمارِ حذفِ مبدل‌ها
# ──────────────────────────────────────────────────────────────────────────────


def _e6_sources(lines):
    """یک «منبع» ساختگی برای `aggregate.process_category` بساز."""
    url = "https://example.invalid/e6"
    return {url: list(lines)}, [url]


def test_the_publish_gate_drops_unbranded_lines_instead_of_publishing_them():
    """E-6 — اگر برندینگ روی خطی شکست بخورد، آن خط **منتشر نمی‌شود**.

    ناوردایِ محصول (سیاستِ مالک، بالای `core.py`): هر نودِ منتشرشده باید برند
    داشته باشد. `brand_remark` امروز روی ۱۰۰٫۰۰٪ خطوط موفق است، ولی «امروز
    موفق است» ضمانتِ فردا نیست: قالبی تازه از بالادست می‌تواند مسیری بسازد که
    برندینگ خاموشانه ردش کند.

    چهار سناریو سنجیده می‌شود — چون هر چهار، رفتارِ *متفاوتی* از دروازه
    می‌خواهند و آزمونی که فقط یکی را ببیند، بقیه را باز می‌گذارد:

      ۱) خطِ سالم        → منتشر می‌شود، هیچ شمارنده‌ای تکان نمی‌خورد
      ۲) برندینگِ شکسته  → حذف + شمارش، و **اجرا ادامه می‌یابد** (نه abort)
      ۳) شکستِ گذرا      → تلاشِ دوم نجاتش می‌دهد و جدا شمرده می‌شود
      ۴) شکستِ جزئی      → فقط خطِ بد می‌افتد، خطوطِ خوبِ همان دور می‌مانند
    """
    _e4_freeze_country("test-node.example.com", 443)
    corpus = [ln for _k, ln in _e4_corpus()]
    per_source, urls = _e6_sources(corpus)

    # ── ۱) خطِ سالم: صفر مداخله ─────────────────────────────────────────────
    r = aggregate.process_category(per_source, urls, {})
    assert r.unique, "پیکره باید کانفیگِ یکتا تولید کند"
    assert r.unbranded_dropped == 0, (
        f"دروازه {r.unbranded_dropped} خطِ سالم را انداخت ⇒ رگرسیون")
    assert r.unbranded_rebranded == 0, "خطِ سالم نباید نیاز به برندِ دوباره داشته باشد"
    assert all(core.is_branded(x) for x in r.unique), (
        "خروجیِ دروازه باید ۱۰۰٪ برنددار باشد")
    healthy_count = len(r.unique)

    orig = core.brand_remark
    try:
        # ── ۲) برندینگِ کاملاً شکسته ────────────────────────────────────────
        core.brand_remark = lambda line, idx=None: (
            line.split("#")[0] + "#no-brand")
        r2 = aggregate.process_category(per_source, urls, {})
        assert r2.unique == [], (
            f"{len(r2.unique)} خطِ بی‌برند منتشر شد ⇒ نقضِ ناوردایِ محصول")
        assert r2.unbranded_dropped == healthy_count, (
            f"شمارشِ حذف غلط: {r2.unbranded_dropped} != {healthy_count}")
        # سقفِ نمونه‌ها: `health.json` را کاربران دانلود می‌کنند
        assert len(r2.unbranded_samples) <= 3, (
            f"{len(r2.unbranded_samples)} نمونه ذخیره شد ⇒ health.json باد می‌کند")
        assert r2.unbranded_samples, "بدونِ نمونه، ریشه‌یابی ناممکن است"
        assert all(len(s) <= 160 for s in r2.unbranded_samples), (
            "نمونه‌ها باید کوتاه شوند")

        # ── ۳) شکستِ گذرا: تلاشِ دوم نجات می‌دهد ────────────────────────────
        calls = {"n": 0}

        def _flaky(line, idx=None):
            calls["n"] += 1
            if calls["n"] % 2 == 1:
                return line.split("#")[0] + "#no-brand"
            return orig(line, idx)

        core.brand_remark = _flaky
        r3 = aggregate.process_category(per_source, urls, {})
        assert r3.unbranded_dropped == 0, (
            "تلاشِ دوباره موفق بود ولی خط حذف شد")
        assert r3.unbranded_rebranded == healthy_count, (
            f"شمارشِ rebranded غلط: {r3.unbranded_rebranded}")
        assert len(r3.unique) == healthy_count and all(
            core.is_branded(x) for x in r3.unique)

        # ── ۴) شکستِ جزئی: خطوطِ خوب قربانیِ خطِ بد نشوند ───────────────────
        #
        # نکتهٔ ظریف که اولین طرحِ این آزمون را غلط کرد: دروازه برای هر خط
        # `brand_remark` را **دو بار** صدا می‌زند (تلاش + تلاشِ دوباره). پس
        # شمارشِ فراخوانی، خطِ قربانی را مشخص نمی‌کند — تلاشِ دومْ خطِ بد را
        # نجات می‌داد و آزمون رفتارِ درست را «شکست» می‌دید. قربانی باید با
        # *هویتِ خط* شناسایی شود تا هر دو تلاش شکست بخورد.
        victim_core = None
        for _k, ln in _e4_corpus():
            if _k == "vless":
                victim_core = ln.split("#")[0]
                break
        assert victim_core, "پیکره باید نمونهٔ vless داشته باشد"

        def _one_bad(line, idx=None):
            if line.split("#")[0] == victim_core:
                return line.split("#")[0] + "#no-brand"
            return orig(line, idx)

        core.brand_remark = _one_bad
        r4 = aggregate.process_category(per_source, urls, {})
        assert r4.unbranded_dropped >= 1, "خطِ بد باید حذف شود"
        assert r4.unbranded_rebranded == 0, (
            "خطِ بد در هر دو تلاش بی‌برند بود، پس نباید rebranded شمرده شود")
        assert len(r4.unique) >= healthy_count - 2, (
            f"شکستِ یک خط، {healthy_count - len(r4.unique)} خط را برد ⇒ "
            f"دروازه بیش‌ازحد تنبیه‌گر است")
        assert all(core.is_branded(x) for x in r4.unique)
    finally:
        core.brand_remark = orig
    assert core.brand_remark is orig, "monkeypatch بازگردانده نشد"


def test_is_branded_reads_the_remark_the_user_actually_sees():
    """E-6 — تعریفِ «برنددار» باید همان چیزی باشد که کاربر می‌بیند.

    این آزمون دو خطای *دقیقاً مقابلِ هم* را می‌بندد:

      • منفیِ کاذب — `BRAND_CHANNEL in line`: در `vmess://` ریمارک درونِ JSONِ
        base64شده است و در متنِ خام دیده نمی‌شود. اندازه‌گیریِ زنده: از ۸٬۱۳۶
        خطِ منتشرشده، ۲٬۳۵۶ خط رشتهٔ برند را در متنِ خام **ندارند** ولی همه
        در کلاینت برنددار دیده می‌شوند. با آن تعریفِ ساده، دروازه ۲٬۳۵۶ نودِ
        سالم را می‌انداخت.
      • مثبتِ کاذب — برند جایی غیر از ریمارک (مثلاً در query یا نامِ میزبان)
        نباید «برنددار» شمرده شود، چون کاربر چیزی نمی‌بیند.
    """
    brand = core.BRAND_CHANNEL
    _e4_freeze_country("test-node.example.com", 443)

    # همهٔ اعضای پیکره پس از برندینگ باید «برنددار» تشخیص داده شوند
    for kind, line in _e4_corpus():
        b = core.brand_remark(line, 1)
        assert core.is_branded(b), (
            f"[{kind}] برندخورده است ولی is_branded منفی داد: {b[:140]!r}")
        assert brand in core.remark_of(b), f"[{kind}] ریمارک برند ندارد"

    # منفیِ کاذبِ تعریفِ ساده را *اثبات* کن: باید حداقل یک vmess باشد که
    # رشتهٔ برند در متنِ خامش نیست ولی is_branded مثبت است.
    hidden = [core.brand_remark(ln, 1) for k, ln in _e4_corpus()
              if k == "vmess-json"]
    assert hidden, "پیکره باید vmess-json داشته باشد"
    assert any(brand not in h for h in hidden), (
        "وکتورِ آزمون بی‌سنجه است: باید vmessای باشد که برند را در متنِ خام "
        "نشان ندهد")
    assert all(core.is_branded(h) for h in hidden), (
        "vmessِ برنددار باید مثبت تشخیص داده شود (منفیِ کاذبِ تعریفِ ساده)")

    # مثبتِ کاذب: برند در query، نه در ریمارک
    uu = "eb78e1f0-d921-4ca9-a889-261fcc5a0547"
    sneaky = f"vless://{uu}@test-node.example.com:443?sni={brand}#plain-name"
    assert not core.is_branded(sneaky), (
        "برندِ بیرونِ ریمارک نباید «برنددار» شمرده شود — کاربر آن را نمی‌بیند")
    assert core.remark_of(sneaky) == "plain-name"

    # خطِ بی‌ریمارک و ورودی‌های مرزی
    for v in ("", "   ", f"vless://{uu}@test-node.example.com:443"):
        assert core.remark_of(v) == ""
        assert not core.is_branded(v)


def test_health_report_attributes_converter_drops_to_the_right_category():
    """E-11 — عددِ حذفِ مبدل در `health.json` باید به دستهٔ درست تعلق داشته باشد.

    ریشهٔ باگ (اندازه‌گیری‌شده): `converters._drops` سراسری است و
    `build_clash_yaml`/`build_singbox_json` در شروعِ کار `clear_target()`
    می‌زنند. فایل‌ها به ترتیبِ all → heavy → light نوشته می‌شوند و گزارشِ
    سلامت **بعد** از همهٔ آن‌ها ساخته می‌شد، پس عددِ منتشرشده فقط به `light`
    تعلق داشت. رویِ دادهٔ زنده: منتشر می‌شد clash=۲۱ / singbox=۱۰۲ در حالی که
    مقدارِ درستِ `all` برابرِ clash=۹۳ / singbox=۳۵۶ بود — یعنی خطای بیش از
    چهاربرابر در همان سنجه‌ای که برای «هشدارِ حذفِ ناگهانیِ هزاران کانفیگ»
    ساخته شده بود.
    """
    _e4_freeze_country("test-node.example.com", 443)
    branded = [core.brand_remark(ln, i + 1)
               for i, (_k, ln) in enumerate(_e4_corpus())]

    class _R:
        def __init__(self, u):
            self.unique = list(u)
            self.broken = []
            self.duplicates = []
            self.total_seen = len(u)
            self.active_sources = 1
            self.protocol_counts = {}
            self.unbranded_dropped = 0
            self.unbranded_rebranded = 0
            self.unbranded_samples = []

    # دو دسته با تعدادِ حذفِ *متفاوت* — وگرنه آزمون سنجه‌ای ندارد
    big = _R(branded)
    small = _R(branded[:6])
    results = {"all": big, "light": small}

    import tempfile as _tf
    with _tf.TemporaryDirectory() as td:
        # الف) رفتارِ باگ‌دار را بازتولید کن: snapshot فقط در پایان
        for cat, rr in results.items():
            aggregate.write_category(td, cat, rr)
        buggy = converters.drop_stats()

        # ب) رفتارِ درست: snapshot پس از هر دسته
        per_cat = {}
        for cat, rr in results.items():
            aggregate.write_category(td, cat, rr)
            per_cat[cat] = converters.drop_stats()

    a_total = per_cat["all"]["clash"]["total"]
    l_total = per_cat["light"]["clash"]["total"]
    assert a_total != l_total, (
        f"وکتورِ آزمون بی‌سنجه است: all و light هر دو {a_total} حذف دارند")
    assert buggy["clash"]["total"] == l_total, (
        "فرضِ ریشهٔ باگ تأیید نشد — سنجهٔ این آزمون نامعتبر است")

    health = aggregate.build_health_report(1.0, per_cat, results)
    assert health["converters"]["clash"]["total"] == a_total, (
        f"عددِ منتشرشده {health['converters']['clash']['total']} است ولی "
        f"دستهٔ `all` — همان لینکِ پیش‌فرضِ کاربران — {a_total} حذف داشت")
    assert health["converters_by_category"], "تفکیکِ دسته‌ها منتشر نمی‌شود"
    assert set(health["converters_by_category"]) == set(results), (
        "همهٔ دسته‌ها باید در تفکیک باشند")

    # شمارنده‌های دروازهٔ برند هم باید رصدپذیر باشند
    assert health["brand_gate"] is not None, "brand_gate در گزارش نیست"
    for cat in results:
        assert health["brand_gate"][cat] == {
            "dropped": 0, "rebranded": 0, "samples": []}, (
            f"brand_gate[{cat}] نادرست است")

    # سازگاریِ عقب‌رو: امضای قدیمی نباید بشکند (مصرف‌کننده‌های بیرونی)
    old = aggregate.build_health_report(1.0)
    assert "converters" in old and old["converters_by_category"] is None
    assert old["brand_gate"] is None
    assert set(old) >= {"brand", "checked_at", "summary", "sources",
                        "converters", "geo"}, "کلیدهای قدیمیِ گزارش حفظ نشدند"


def test_the_drop_stats_snapshot_happens_inside_the_per_category_loop():
    """E-11 — نقطهٔ *فراخوانی* هم قفل شود، نه فقط تابعِ گزارش.

    آزمونِ بالا `build_health_report` را مستقیم صدا می‌زند و صحتِ آن را ثابت
    می‌کند، ولی باگِ اصلی در **جای فراخوانی** بود: snapshot باید *درونِ* حلقهٔ
    دسته‌ها و بلافاصله پس از `write_category` گرفته شود، وگرنه
    `clear_target()`ِ دستهٔ بعدی آن را پاک می‌کند. اگر کسی فردا آن خط را از
    حلقه بیرون ببرد، همان باگ برمی‌گردد و هیچ آزمونِ رفتاری آن را نمی‌بیند
    (چون `main()` شبکه می‌خواهد و در این مجموعه اجرا نمی‌شود).

    از AST استفاده می‌شود، نه جست‌وجویِ متن: توضیحاتِ خودِ `aggregate.py` نامِ
    `drop_stats` را برای شرحِ همین باگ نقل می‌کنند.
    """
    import ast as _ast
    import inspect as _inspect

    tree = _ast.parse(_inspect.getsource(aggregate))
    main_fn = [n for n in tree.body
               if isinstance(n, _ast.FunctionDef) and n.name == "main"]
    assert main_fn, "تابعِ main در aggregate.py پیدا نشد"

    def _called(node):
        names = set()
        for s in _ast.walk(node):
            if isinstance(s, _ast.Call):
                f = s.func
                nm = (f.attr if isinstance(f, _ast.Attribute)
                      else (f.id if isinstance(f, _ast.Name) else ""))
                if nm:
                    names.add(nm)
        return names

    write_loops = [n for n in _ast.walk(main_fn[0])
                   if isinstance(n, _ast.For) and "write_category" in _called(n)]
    assert write_loops, "حلقه‌ای که write_category صدا می‌زند پیدا نشد"
    for loop in write_loops:
        assert "drop_stats" in _called(loop), (
            f"حلقهٔ نوشتنِ دسته‌ها (خط {loop.lineno}) snapshotِ drop_stats "
            f"نمی‌گیرد ⇒ عددِ health.json دوباره به آخرین دسته تعلق می‌گیرد")

    # و گزارش باید با هر دو آرگومانِ تازه صدا زده شود، نه با امضای قدیمی
    health_calls = [s for s in _ast.walk(main_fn[0])
                   if isinstance(s, _ast.Call)
                   and isinstance(s.func, _ast.Name)
                   and s.func.id == "build_health_report"]
    assert health_calls, "main باید build_health_report را صدا بزند"
    for c in health_calls:
        assert len(c.args) + len(c.keywords) >= 3, (
            "build_health_report بدونِ تفکیکِ دسته‌ها و نتایج صدا زده شده ⇒ "
            "گزارش به رفتارِ باگ‌دارِ قبلی برمی‌گردد")


# ──────────────────────────────────────────────────────────────────────────────
# اجرا بدون pytest
# ──────────────────────────────────────────────────────────────────────────────

# ══════════════════════════════════════════════════════════════════════════════
# فاز F — پارسِ authority در شاخهٔ ss:// از dedup_key
#
# پیش از این فاز، شاخهٔ ss هیچ تستی نداشت (`grep sip002` → صفر). نقص: عبارتِ
# `rest.rsplit("@", 1)` روی **کلِ** بدنه اجرا می‌شد، پس '@'ِ داخلِ query
# (مثلِ `?note=@SomeChannel`) به‌عنوان مرزِ userinfo/host گرفته می‌شد و
# host خالی و port نامِ کانال می‌شد. شمارشِ زنده: ۱۴ کلید از ۳٬۰۰۶ خطِ ss.
# ══════════════════════════════════════════════════════════════════════════════

def _f_ss_parts(key: str):
    """(userinfo, host, port) را از کلیدِ `ss:sip002:...` بیرون می‌کشد."""
    assert key.startswith("ss:sip002:"), f"not a sip002 key: {key!r}"
    body = key[len("ss:sip002:"):]
    body, _, port = body.rpartition(":")
    userinfo, _, host = body.rpartition("@")
    return userinfo, host, port


def _f_ss_key_old_algorithm(line: str) -> str:
    """بازسازیِ **الگوریتمِ قدیمِ باگ‌دار** — فقط برای تستِ کنترل.

    این تابع عمداً کدِ قبل از وصله را تکرار می‌کند تا بتوانیم اثبات کنیم
    تست‌های این بلوک واقعاً ابطال‌پذیرند: اگر وصله برگردد، خروجی همین می‌شود.
    """
    without_remark = line.split("#")[0].strip()
    rest = without_remark[5:]
    if "@" in rest:
        userinfo, hostpart = rest.rsplit("@", 1)
        hostpart = hostpart.split("?")[0]
        decoded_ui = core.decode_base64_text(userinfo)
        if decoded_ui and ":" in decoded_ui:
            userinfo = decoded_ui
        userinfo = urllib.parse.unquote(userinfo).lower()
        host, _, port = hostpart.rpartition(":")
        return f"ss:sip002:{userinfo}@{host.lower()}:{port}"
    return ""


# userinfoِ base64 که به `chacha20-ietf-poly1305:deadbeefcafe1234` باز می‌شود.
_F_UI_B64 = base64.b64encode(
    b"chacha20-ietf-poly1305:deadbeefcafe1234").decode("ascii")


def test_zz_f_ss_at_in_query_does_not_destroy_endpoint():
    """S1 — '@' داخلِ query نباید host/port را نابود کند."""
    line = f"ss://{_F_UI_B64}@1.2.3.4:11201?note=@SomeChannel#tag"
    ui, host, port = _f_ss_parts(core.dedup_key(line))
    assert host == "1.2.3.4", f"host={host!r}"
    assert port == "11201", f"port={port!r}"
    assert "note=" not in ui, f"query leaked into userinfo: {ui!r}"
    assert "somechannel" not in ui.lower(), f"tag leaked: {ui!r}"


def test_zz_f_ss_two_at_in_query():
    """S2 — دو '@' در query هم باید بی‌اثر باشد."""
    line = f"ss://{_F_UI_B64}@1.2.3.4:11201?note=@A&ref=@B"
    _ui, host, port = _f_ss_parts(core.dedup_key(line))
    assert (host, port) == ("1.2.3.4", "11201"), (host, port)


def test_zz_f_ss_slash_before_query_port_clean():
    """S3 — '/' قبل از '?' نباید به port بچسبد."""
    line = f"ss://{_F_UI_B64}@1.2.3.4:443/?plugin=obfs-local"
    _ui, host, port = _f_ss_parts(core.dedup_key(line))
    assert port == "443", f"port polluted by slash: {port!r}"
    assert host == "1.2.3.4", f"host={host!r}"


def test_zz_f_ss_2022_userinfo_with_slash_preserved():
    """S4 — userinfoِ SS2022 با '/' و '+' و '=' باید حفظ شود و host درست بیاید.

    این حالت رگرسیونِ *کاندیدِ اولِ خودم* بود: بریدنِ authority سرِ نخستین '/'
    (قاعدهٔ خالصِ RFC 3986) این خط را به شاخهٔ legacy می‌انداخت و کلید را
    خراب‌تر می‌کرد. الگوریتمِ درست فقط سرِ '?' می‌بُرد.
    """
    ui = "2022-blake3-aes-256-gcm:bw2o/kKFuOWo+xcI3F6PqNg=:o0BV/LUba3D+ZA="
    line = f"ss://{ui}@5.6.7.8:8388"
    key = core.dedup_key(line)
    assert key.startswith("ss:sip002:"), f"fell back: {key!r}"
    got_ui, host, port = _f_ss_parts(key)
    assert (host, port) == ("5.6.7.8", "8388"), (host, port)
    assert "bw2o/kkfuowo+xci3f6pqng=" in got_ui, f"userinfo mangled: {got_ui!r}"


def test_zz_f_ss_base64_userinfo_decoded():
    """S5 — userinfoِ base64 باید به `method:password` باز شود."""
    line = f"ss://{_F_UI_B64}@1.2.3.4:11201?note=@X"
    ui, _h, _p = _f_ss_parts(core.dedup_key(line))
    assert ui == "chacha20-ietf-poly1305:deadbeefcafe1234", f"ui={ui!r}"


def test_zz_f_ss_plain_userinfo_kept():
    """S6 — userinfoِ متنی نباید تحریف شود."""
    line = "ss://aes-256-gcm:hunter2@1.2.3.4:8388"
    ui, host, port = _f_ss_parts(core.dedup_key(line))
    assert ui == "aes-256-gcm:hunter2", f"ui={ui!r}"
    assert (host, port) == ("1.2.3.4", "8388")


def test_zz_f_ss_ipv6_bracketed():
    """S7 — IPv6ِ کروشه‌دار: port باید درست جدا شود."""
    line = f"ss://{_F_UI_B64}@[2001:db8::1]:8388?note=@Y"
    _ui, host, port = _f_ss_parts(core.dedup_key(line))
    assert port == "8388", f"port={port!r}"
    assert "2001:db8::1" in host, f"host={host!r}"


def test_zz_f_ss_legacy_no_at():
    """S8 — بدنهٔ legacy (بی '@') باید ss:legacy بدهد."""
    body = base64.b64encode(b"aes-256-gcm:pw@1.2.3.4:8388").decode("ascii")
    key = core.dedup_key(f"ss://{body}")
    # ★ فاز J / J-4: بدنهٔ رمزگشودهٔ legacy دقیقاً
    # `method:pass@host:port` است — همان چیزی که شاخهٔ sip002 از
    # اجزا می‌سازد؛ پس یکسان‌سازی هم‌ارزی است، نه ادغامِ
    # کاذب: برخورد تنها وقتی رخ می‌دهد که method و گذرواژه و
    # میزبان و پورت هر چهار یکی باشند ⇒ همان سرور.
    assert key == "ss:sip002:aes-256-gcm:pw@1.2.3.4:8388", f"key={key!r}"
    assert "1.2.3.4" in key
    # ★ خودِ هدفِ J-4: همین کانفیگ در فرمِ sip002 باید **همان**
    # کلید را بدهد. پیش از وصله دو کلیدِ متفاوت می‌ساختند و
    # یک کانفیگ دو بار منتشر می‌شد (اندازه‌گیری: ۴ مورد).
    _ui = base64.b64encode(b"aes-256-gcm:pw").decode("ascii")
    assert core.dedup_key(f"ss://{_ui}@1.2.3.4:8388") == key


def test_zz_f_ss_legacy_not_base64_fallback():
    """S9 — legacyِ غیر-base64 باید fallbackِ قطعی بدهد، نه استثنا."""
    key = core.dedup_key("ss://!!!not-base64-at-all!!!")
    assert key == "ss://!!!not-base64-at-all!!!", f"key={key!r}"
    assert key == core.dedup_key("ss://!!!not-base64-at-all!!!")


def test_zz_f_ss_no_query_semantics_unchanged():
    """S10 — بدونِ query و path، وصله نباید هیچ چیزی را عوض کند."""
    line = f"ss://{_F_UI_B64}@1.2.3.4:8388"
    assert core.dedup_key(line) == _f_ss_key_old_algorithm(line)


def test_zz_f_ss_fragment_with_at_stripped():
    """S11 — '@' داخلِ fragment نباید به کلید نفوذ کند."""
    a = f"ss://{_F_UI_B64}@1.2.3.4:8388"
    b = f"ss://{_F_UI_B64}@1.2.3.4:8388#@SomeChannel"
    assert core.dedup_key(a) == core.dedup_key(b)


def test_zz_f_ss_percent_encoded_userinfo():
    """S12 — percent-encoding در userinfo باید unquote شود."""
    line = "ss://aes-256-gcm:p%40ss@1.2.3.4:8388?note=@Z"
    ui, host, port = _f_ss_parts(core.dedup_key(line))
    assert ui == "aes-256-gcm:p@ss", f"ui={ui!r}"
    assert (host, port) == ("1.2.3.4", "8388")


def test_zz_f_ss_host_lowercased():
    """S13 — hostِ حروف‌بزرگ باید یکسان‌سازی شود."""
    up = f"ss://{_F_UI_B64}@Example.COM:8388?note=@Q"
    lo = f"ss://{_F_UI_B64}@example.com:8388?note=@Q"
    assert core.dedup_key(up) == core.dedup_key(lo)


def test_zz_f_ss_note_tag_does_not_split_identity():
    """S14 — دو URI که فقط در `?note=` فرق دارند باید **یک** هویت باشند."""
    a = f"ss://{_F_UI_B64}@1.2.3.4:8388?note=@ChannelA"
    b = f"ss://{_F_UI_B64}@1.2.3.4:8388?note=@ChannelB"
    assert core.dedup_key(a) == core.dedup_key(b), "same server split by tag"
    # و اثبات اینکه قبلاً این‌طور نبود:
    assert _f_ss_key_old_algorithm(a) != _f_ss_key_old_algorithm(b)


def test_zz_f_ss_query_presence_does_not_split_identity():
    """★ S14b — **همان سرور** با و بدونِ query باید یک هویت باشد.

    این حالت با S14 فرق دارد و مهم‌تر است: S14 دو خط را مقایسه می‌کند که
    **هر دو** query دارند؛ اینجا یکی query دارد و دیگری ندارد.

    چرا مهم است — و چرا باید صادقانه ثبت شود: در کدِ قدیم این دو خط
    **دو کلیدِ متفاوت** می‌ساختند (خطِ باquery کلیدِ خراب با hostِ خالی
    می‌گرفت)، پس یک سرور **دو بار** شمرده می‌شد. با وصله هر دو یک کلید
    می‌شوند؛ یعنی وصله می‌تواند باعثِ **ادغامِ درست** شود و تعدادِ نودِ
    منتشرشده را کمی کم کند.

    این را با اجرای واقعی سنجیدم (HEAD در برابرِ درختِ کاری):
        old → ۲ کلیدِ یکتا   |   new → ۱ کلیدِ یکتا
    در پیکرهٔ امروز چنین جفتی هم‌زمان وجود ندارد، پس `merges = 0` سنجیده شد و
    اثرِ عملیِ امروز صفر است — ولی مدعیِ «هرگز ادغام نمی‌شود» **نیستم**.
    """
    a = f"ss://{_F_UI_B64}@1.2.3.4:8388?note=@Chan"
    b = f"ss://{_F_UI_B64}@1.2.3.4:8388"
    assert core.dedup_key(a) == core.dedup_key(b), (
        f"same server split by query presence: {core.dedup_key(a)!r} != "
        f"{core.dedup_key(b)!r}"
    )
    # شاهدِ ابطال‌پذیری: الگوریتمِ قدیم این دو را از هم جدا می‌کرد
    assert _f_ss_key_old_algorithm(a) != _f_ss_key_old_algorithm(b), (
        "control invalid: old algorithm already merged these"
    )


def test_zz_f_ss_fragment_does_not_split_identity():
    """S15 — تفاوت در fragment نباید هویت را بشکند."""
    a = f"ss://{_F_UI_B64}@1.2.3.4:8388#one"
    b = f"ss://{_F_UI_B64}@1.2.3.4:8388#two"
    assert core.dedup_key(a) == core.dedup_key(b)


def test_zz_f_ss_different_host_not_merged():
    """S16 — hostِ متفاوت با queryِ یکسان نباید ادغام شود (ادغامِ کاذب)."""
    a = f"ss://{_F_UI_B64}@1.2.3.4:8388?note=@Same"
    b = f"ss://{_F_UI_B64}@5.6.7.8:8388?note=@Same"
    assert core.dedup_key(a) != core.dedup_key(b)


def test_zz_f_ss_key_deterministic():
    """S17 — کلید باید قطعی باشد (چند بار صدا زدن، یک خروجی)."""
    lines = [
        f"ss://{_F_UI_B64}@1.2.3.4:8388?note=@X#t",
        "ss://aes-256-gcm:pw@[2001:db8::2]:443/?plugin=p",
        "ss://!!!bad!!!",
    ]
    for ln in lines:
        keys = {core.dedup_key(ln) for _ in range(5)}
        assert len(keys) == 1, f"non-deterministic for {ln!r}: {keys}"


def test_zz_f_ss_last_at_is_the_delimiter():
    """authority با چند '@': مرزِ userinfo/host **آخرین** '@' است.

    RFC 3986 اجازهٔ '@'ِ رمزنگاری‌نشده در userinfo را نمی‌دهد، و
    `endpoint_of()` هم همین قاعده را به‌کار می‌برد.

    ⚠️ **هشدارِ صداقت — این تست جهشِ M5 را نمی‌کُشد.**
    تبدیلِ `rsplit("@", 1)` → `split("@", 1)` این تست را **نمی‌شکند**، و من
    این را با اجرایِ واقعیِ جهش سنجیدم (نه حدس). دلیلش «بازچینشِ رشتهٔ کلید»
    است: قالبِ کلید `f"{userinfo}@{host}:{port}"` است، پس هرجای authority را
    که بشکنید، `userinfo + "@" + host` دوباره **همان** authority را می‌سازد و
    رشتهٔ کلید تغییر نمی‌کند — هرچند `host` در باطن آلوده است
    (`word@1.2.3.4` به‌جای `1.2.3.4`).
    کُشتنِ M5 نیازمندِ ورودی‌ای است که در آن تبدیل‌های **نامتقارنِ** روی
    userinfo (percent-decode / base64-decode) رشته را واقعاً جابه‌جا کنند؛
    آن تست جداگانه است: `test_zz_f_ss_userinfo_spans_to_last_at`.
    """
    line = "ss://aes-256-gcm:pw@word@1.2.3.4:8388?note=@Chan"
    ui, host, port = _f_ss_parts(core.dedup_key(line))
    assert host == "1.2.3.4", f"host={host!r} (باید از آخرین '@' جدا شود)"
    assert port == "8388", f"port={port!r}"
    assert ui == "aes-256-gcm:pw@word", f"ui={ui!r}"
    # و هم‌خوانی با endpoint_of
    assert core.endpoint_of(line) == "1.2.3.4"


def test_zz_f_ss_userinfo_spans_to_last_at():
    """★ تستی که واقعاً جهشِ M5 (`rsplit`→`split`) را می‌کُشد.

    **ویژگیِ سنجیده‌شده:** percent-decoding باید روی **کلِ** userinfo — یعنی
    هرچه پیش از آخرین '@' است — اعمال شود، چون کلِ آن userinfo است.

    چرا این ورودی کار می‌کند و ورودیِ سادهٔ دو-'@' نه: `unquote()` فقط روی
    userinfo اجرا می‌شود و روی host نه. پس اگر بخشِ percent-encoded **بینِ**
    دو '@' بنشیند، جای مرز تعیین می‌کند که آن بخش رمزگشایی شود یا نه، و
    «بازچینشِ رشتهٔ کلید» دیگر جهش را پنهان نمی‌کند.

    اندازه‌گیریِ واقعی (جهش روی نسخهٔ کپیِ `core.py`، نه بازنویسیِ دستی):
        rsplit → ss:sip002:aes-256-gcm:pw@ab@1.2.3.4:8388     ← درست
        split  → ss:sip002:aes-256-gcm:pw@%41%42@1.2.3.4:8388 ← جهش

    توجه: `%41%42` یعنی `AB`، و چون کلید lowercase می‌شود انتظارِ `ab` داریم.
    """
    line = "ss://aes-256-gcm:pw@%41%42@1.2.3.4:8388"
    key = core.dedup_key(line)
    ui, host, port = _f_ss_parts(key)
    # ۱) نقطهٔ برش درست است → host/port سالم
    assert host == "1.2.3.4", f"host={host!r}"
    assert port == "8388", f"port={port!r}"
    # ۲) percent-decoding روی کلِ userinfo (تا آخرین '@') اعمال شده
    assert ui == "aes-256-gcm:pw@ab", f"ui={ui!r}"
    # ۳) هیچ percent-encoding رمزگشایی‌نشده‌ای در کلید نمانده باشد
    assert "%41" not in key and "%42" not in key, f"key={key!r}"
    # ۴) شاهدِ دوم و مستقل: '/'ِ رمزنگاری‌شده هم باید رمزگشایی شود
    line2 = "ss://aes-256-gcm:pw@a%2Fb@1.2.3.4:8388"
    key2 = core.dedup_key(line2)
    ui2, host2, port2 = _f_ss_parts(key2)
    assert ui2 == "aes-256-gcm:pw@a/b", f"ui2={ui2!r}"
    assert host2 == "1.2.3.4" and port2 == "8388"
    assert "%2f" not in key2 and "%2F" not in key2, f"key2={key2!r}"
    # ۵) و هم‌خوانی با endpoint_of در هر دو
    assert core.endpoint_of(line) == "1.2.3.4"
    assert core.endpoint_of(line2) == "1.2.3.4"


def test_zz_f_ss_host_agrees_with_endpoint_of():
    """★ ناوردایِ بین‌تابعی: hostِ کلید باید با `endpoint_of` یکی باشد.

    `endpoint_of()` از پیش قاعدهٔ درست را داشت (برشِ query → rsplit '@' →
    برشِ path). این تست دو تابع را به هم گره می‌زند تا واگراییِ آینده گرفته شود.
    """
    cases = [
        f"ss://{_F_UI_B64}@1.2.3.4:11201?note=@SomeChannel#tag",
        f"ss://{_F_UI_B64}@1.2.3.4:443/?plugin=obfs",
        "ss://aes-256-gcm:hunter2@example.com:8388",
        f"ss://{_F_UI_B64}@[2001:db8::1]:8388?note=@Y",
        "ss://aes-256-gcm:pw@word@9.9.9.9:1080?note=@N",   # دو '@' در authority
    ]
    for ln in cases:
        _ui, host, _port = _f_ss_parts(core.dedup_key(ln))
        want = core.endpoint_of(ln)
        got = host.strip("[]")          # کلید کروشهٔ IPv6 را نگه می‌دارد
        assert got == want, f"{ln!r}: key host={got!r} endpoint_of={want!r}"


def test_zz_f_ss_control_patch_is_falsifiable():
    """S18 — تستِ کنترلِ داربست: اثبات اینکه الگوریتمِ قدیم **می‌شکست**.

    اگر بقیهٔ تست‌ها بدونِ وصله هم پاس شوند، داربست بی‌اثر است. این‌جا صریحاً
    نشان می‌دهیم الگوریتمِ قدیم روی همان ورودی hostِ خالی و portِ غیرعددی
    می‌ساخت، و وصلهٔ فعلی هر دو نشانه را از بین می‌برد.
    """
    line = f"ss://{_F_UI_B64}@1.2.3.4:11201?note=@FreeOnlineVPN"
    old = _f_ss_key_old_algorithm(line)
    _o_ui, o_host, o_port = _f_ss_parts(old)
    assert o_host == "", f"control invalid: old host was {o_host!r}"
    assert o_port == "FreeOnlineVPN", f"control invalid: old port {o_port!r}"
    assert not o_port.isdigit()
    _n_ui, n_host, n_port = _f_ss_parts(core.dedup_key(line))
    assert n_host == "1.2.3.4" and n_port.isdigit()
    assert old != core.dedup_key(line)


def test_zz_f_ss_patch_scope_is_surgical():
    """اثباتِ دامنه: وصله نباید هیچ پروتکلِ دیگری را عوض کند."""
    others = [
        "vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443"
        "?type=tcp&sni=a.com#x",
        "trojan://pass@1.2.3.4:443?sni=b.com#y",
        "hysteria2://pw@1.2.3.4:443?sni=c.com#z",
        "vmess://" + base64.b64encode(
            json.dumps({"add": "1.2.3.4", "port": 443, "id": "u",
                        "net": "ws", "path": "/p"}).encode()).decode(),
    ]
    for ln in others:
        k1 = core.dedup_key(ln)
        k2 = core.dedup_key(ln)
        assert k1 == k2 and k1 and not k1.startswith("ss:")


# ══════════════════════════════════════════════════════════════════════════════
# فاز H — اعتبارسنجیِ مقدارِ fronting در `dedup_key` (همهٔ پروتکل‌ها جز ss)
#
# نقصِ ساختاری: `dedup_key` هرگاه `sni`/`host` وجود داشت، **میزبانِ واقعی را
# دور می‌ریخت** (`host_for_key = ""`) و هویتِ سرور را به آن مقدار می‌سپرد. پس
# هر دو سرورِ متفاوت با مقدارِ frontingِ مشترک یک هویت می‌شدند و در
# `aggregate.py` (خطوط ۲۵۹–۲۶۳) دومی به `r.duplicates` می‌رفت و **هرگز منتشر
# نمی‌شد** — یعنی حذفِ خاموشِ یک سرورِ سالم.
#
# دو واقعیتِ **مستندِ** پروتکلی که قاعده بر آن‌ها بنا شد:
#   ۱. SNI یک افزونهٔ TLS است ⇒ با `security` = none/غایب هرگز ارسال نمی‌شود.
#   ۲. در REALITY مقدارِ `serverName` عمداً دامنهٔ یک **سایتِ ثالث** است که
#      گواهی‌اش قرض گرفته می‌شود (مستنداتِ رسمیِ XTLS)، نه میزبانِ خودِ سرور.
#
# سنجشِ زنده روی یک عکسِ ثابتِ ۱۸٬۷۳۵ خطی: کلیدهایی که ≥۲ نقطهٔ پایانیِ واقعیِ
# متفاوت را در خود جمع کرده بودند **۶۴۱ → ۵۰۰**، و ادغامِ کاذبِ **تازه = ۰**.
# ══════════════════════════════════════════════════════════════════════════════

_H_UUID = "11111111-1111-1111-1111-111111111111"


def _h_parts(key: str):
    """(host_for_key, endpoint, port, مجموعهٔ پارامترها) از کلیدِ شاخهٔ عمومی."""
    assert "|ep=" in key, f"not a generic key: {key!r}"
    head, _, tail = key.partition("|ep=")
    host_for_key = head.rpartition("@")[2]
    body, _, query = tail.rpartition("?")
    endpoint, _, port = body.rpartition(":")
    return host_for_key, endpoint, port, {p for p in query.split("&") if p}


def _h_vmess_parts(key: str):
    """(add_for_key, fronting) از کلیدِ شاخهٔ vmess."""
    assert key.startswith("vmess:") and "|ep=" in key, f"not vmess: {key!r}"
    head, _, tail = key.partition("|ep=")
    return head[len("vmess:"):], tail.split(":", 1)[0]


def _h_old_fronting_generic(line: str) -> str:
    """frontingِ **الگوریتمِ قدیم** برای شاخهٔ عمومی — فقط برای تستِ کنترل.

    قاعدهٔ قدیم: `sni or host`، **بدونِ هیچ اعتبارسنجی**. این تابع عمداً
    بازسازی می‌شود تا ثابت شود تست‌های این بلوک ابطال‌پذیرند: اگر وصله برگردد،
    خروجی دوباره همین می‌شود.
    """
    without_remark = line.split("#")[0].strip()
    parsed = urllib.parse.urlparse(without_remark)
    raw = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)

    def _nv(name: str) -> str:
        v = (raw.get(name, [""])[0] or "").strip().lower()
        for _ in range(2):                      # همان دو دورِ unquote در core
            nxt = urllib.parse.unquote(v)
            if nxt == v:
                break
            v = nxt
        return v.strip().lower()

    return _nv("sni") or _nv("host")


def _h_vless(query: str) -> str:
    return f"vless://{_H_UUID}@1.2.3.4:443?{query}#tag"


def _h_vmess(**kw) -> str:
    obj = {"add": "1.2.3.4", "port": 443, "id": "u1", "net": "ws", "path": "/p"}
    obj.update(kw)
    return "vmess://" + base64.b64encode(
        json.dumps(obj).encode("utf-8")).decode("ascii")


# ── ۱) قاعدهٔ REALITY: sni دامنهٔ استتارِ ثالث است، نقطهٔ پایانی نیست ──────────

def test_zz_h_reality_sni_keeps_real_host():
    """REALITY + sni ⇒ میزبانِ واقعی باید در کلید بماند، نه دامنهٔ استتار."""
    key = core.dedup_key(_h_vless("security=reality&sni=www.apple.com&pbk=K&type=tcp"))
    host, ep, port, params = _h_parts(key)
    assert host == "1.2.3.4", f"میزبانِ واقعی گم شد: {key!r}"
    assert ep == "", f"دامنهٔ استتار به‌عنوان نقطهٔ پایانی نشست: {key!r}"
    assert port == "443"
    # مقدارِ معتبر ولی «ردشده با قاعدهٔ TLS» باید در query بماند (نوعِ ۲).
    assert "sni=www.apple.com" in params, (
        f"sni معتبر بود و باید به‌عنوان پارامترِ هویتی می‌ماند: {params!r}")


def test_zz_h_security_none_sni_keeps_real_host():
    """`security=none` ⇒ هیچ TLSی نیست ⇒ SNI ارسال نمی‌شود ⇒ بی‌اثر."""
    key = core.dedup_key(_h_vless("security=none&sni=www.apple.com&type=tcp"))
    host, ep, _p, params = _h_parts(key)
    assert host == "1.2.3.4" and ep == "", key
    assert "sni=www.apple.com" in params


def test_zz_h_security_absent_sni_keeps_real_host():
    """پارامترِ `security` غایب ⇒ همان حکمِ none."""
    key = core.dedup_key(_h_vless("sni=www.apple.com&type=tcp"))
    host, ep, _p, _q = _h_parts(key)
    assert host == "1.2.3.4" and ep == "", key


def test_zz_h_reality_sni_two_servers_stay_distinct():
    """★ سنجهٔ اصلی: دو سرورِ REALITYِ متفاوت با استتارِ مشترک نباید یکی شوند."""
    a = f"vless://{_H_UUID}@1.2.3.4:443?security=reality&sni=www.apple.com&type=tcp#a"
    b = f"vless://{_H_UUID}@5.6.7.8:443?security=reality&sni=www.apple.com&type=tcp#b"
    ka, kb = core.dedup_key(a), core.dedup_key(b)
    assert ka != kb, (
        "دو سرورِ متفاوت هم‌هویت شدند ⇒ یکی در aggregate به duplicates می‌رود "
        f"و منتشر نمی‌شود: {ka!r}")
    # و اثباتِ ابطال‌پذیری: با قاعدهٔ قدیم هم‌هویت **بودند**.
    assert _h_old_fronting_generic(a) == _h_old_fronting_generic(b) != ""


# ── ۲) مواردی که **نباید** عوض شوند ────────────────────────────────────────────

def test_zz_h_tls_valid_sni_key_unchanged():
    """`security=tls` + sniِ معتبر ⇒ کلید **دقیقاً** مثلِ قبل بماند."""
    line = _h_vless("security=tls&sni=cdn.example.com&type=ws")
    host, ep, _p, params = _h_parts(core.dedup_key(line))
    assert ep == "cdn.example.com", "frontingِ مشروع نباید رد شود"
    # ★ قرارداد در فازِ I عوض شد: میزبانِ واقعی **دیگر حذف نمی‌شود** و `sni` هم
    # در query می‌ماند، چون `ep` جای میزبان را نگرفته است. آنچه این تست از فازِ H
    # پاس می‌دارد — استخراجِ درستِ مقدارِ fronting — همچنان سنجیده می‌شود.
    assert host == "1.2.3.4", "فازِ I: میزبانِ واقعی باید در کلید بماند"
    assert "security=tls" in params
    assert "sni=cdn.example.com" in params, "فازِ I: sni دیگر دور ریخته نمی‌شود"
    assert ep == _h_old_fronting_generic(line)


def test_zz_h_host_param_unchanged_by_tls_rule():
    """`host` هرگز به قاعدهٔ TLS مشروط نشد — فقط اعتبارِ نحوی."""
    line = _h_vless("security=none&host=cdn.example.com&type=ws")
    host, ep, _p, _q = _h_parts(core.dedup_key(line))
    assert ep == "cdn.example.com", (
        "host با security=none هم fronting معتبر است (هدرِ HTTP، نه TLS)")
    assert host == "1.2.3.4", "فازِ I: میزبانِ واقعی حفظ می‌شود"
    assert ep == _h_old_fronting_generic(line)


def test_zz_h_trailing_dot_fqdn_accepted():
    """FQDNِ لنگرانداخته به ریشه (`a.com.`) از نظرِ DNS معتبر است ⇒ پذیرش."""
    line = _h_vless("security=tls&sni=ayar24gold.com.&type=ws")
    _h, ep, _p, _q = _h_parts(core.dedup_key(line))
    assert ep == "ayar24gold.com.", (
        "نقطهٔ پایانی نباید باعثِ ردِ FQDN شود — این دقیقاً باگی بود که در "
        "نسخهٔ اولِ ابزارِ سنجشِ خودم ۴ مثبتِ کاذب ساخت")


def test_zz_h_ipv6_literal_fronting_accepted():
    """لیترالِ IPv6 در کروشه مقدارِ نحوی‑معتبر است."""
    line = _h_vless("security=tls&sni=%5B2001%3Adb8%3A%3A1%5D&type=ws")
    _h, ep, _p, _q = _h_parts(core.dedup_key(line))
    assert ep == "[2001:db8::1]", ep


# ── ۳) مقادیرِ زباله: هم به‌عنوان نقطهٔ پایانی رد، هم از query حذف ─────────────

def test_zz_h_garbage_fronting_rejected_and_popped():
    """زباله هیچ اطلاعِ هویتی ندارد ⇒ باید **کاملاً** از کلید بیرون برود.

    اگر فقط «تنزیل» شود و در query بماند، همان زباله هویت را می‌شکند: سنجیده
    شد که ۳۶ افراز، **یک** نقطهٔ پایانیِ واقعی را به چند کلید می‌بردند.
    """
    cases = [
        ("security=tls&sni=https%3A%2F%2Ft.me%2Fx&type=ws", "sni"),
        ("security=tls&sni=t.me%2Fripaojiedian&type=ws", "sni"),
        ("security=tls&sni=rd.autos.yahoo.com:40069&type=ws", "sni"),
        ("security=tls&sni=v2raynplus--v2raynplus&type=ws", "sni"),
        ("security=none&host=%7B%22host%22%3A%22a%22%7D&type=ws", "host"),
        ("security=none&host=%2F%3Fbia%40mar&type=ws", "host"),
        ("security=none&host=a.com%2Cb.com&type=ws", "host"),
        ("security=none&host=d2e.cloudfront.net%3Aassets.opensignal.com&type=ws",
         "host"),
    ]
    for query, which in cases:
        line = _h_vless(query)
        host, ep, _p, params = _h_parts(core.dedup_key(line))
        assert host == "1.2.3.4", f"میزبانِ واقعی گم شد ({query}): {host!r}"
        assert ep == "", f"زباله نقطهٔ پایانی شد ({query}): {ep!r}"
        assert not any(p.startswith(which + "=") for p in params), (
            f"زباله در query ماند و هویت را می‌شکند ({query}): {params!r}")
        # ابطال‌پذیری: الگوریتمِ قدیم همین زباله را نقطهٔ پایانی می‌کرد.
        assert _h_old_fronting_generic(line) not in ("",), query


def test_zz_h_single_label_fronting_rejected():
    """دامنهٔ frontingِ عمومی همیشه FQDN است؛ مقدارِ تک‌برچسبی نامِ کانال است."""
    line = _h_vless("security=tls&sni=v2raynplus--v2raynplus--v2raynplus&type=ws")
    host, ep, _p, _q = _h_parts(core.dedup_key(line))
    assert host == "1.2.3.4" and ep == "", (
        "پذیرشِ مقادیرِ تک‌برچسبی ۱۲ افرازِ هم‑نقطه‌پایانی باقی می‌گذاشت")


# ── ۴) شاخهٔ vmess ────────────────────────────────────────────────────────────

def test_zz_h_vmess_reality_sni_keeps_add():
    add, front = _h_vmess_parts(core.dedup_key(
        _h_vmess(tls="reality", sni="www.apple.com")))
    assert add == "1.2.3.4" and front == "", (add, front)


def test_zz_h_vmess_tls_valid_sni_unchanged():
    add, front = _h_vmess_parts(core.dedup_key(
        _h_vmess(tls="tls", sni="cdn.example.com")))
    # ★ فاز J / J-7b: `fronting` دیگر `host or sni` نیست؛ دو منبع
    # صریحاً تفکیک می‌شوند («میزبان~sni»)، چون محصول آن‌ها را به
    # دو فیلدِ متفاوت امیت می‌کند (`Host` و `servername`) و یکی‌کردنِ
    # آن‌ها یک مصنوع را خاموش حذف می‌کرد.
    assert front == "~cdn.example.com", (add, front)
    # ★ دروازهٔ تمایز: همان مقدار اگر از `host` بیاید باید کلیدِ
    # دیگری بدهد — وگرنه تفکیک بی‌معناست.
    _a2, f2 = _h_vmess_parts(core.dedup_key(
        _h_vmess(tls="tls", host="cdn.example.com")))
    assert f2 != front, (front, f2)
    assert add == "1.2.3.4", "فازِ I: `add` باید در کلید بماند"


def test_zz_h_vmess_host_kept_without_tls():
    """در vmess هم `host` مشروط به TLS نیست."""
    add, front = _h_vmess_parts(core.dedup_key(_h_vmess(host="cdn.example.com")))
    assert front == "cdn.example.com", (add, front)
    assert add == "1.2.3.4", "فازِ I: `add` باید در کلید بماند"


def test_zz_h_vmess_garbage_host_falls_back_to_add():
    add, front = _h_vmess_parts(core.dedup_key(_h_vmess(host="t.me/chan")))
    assert add == "1.2.3.4" and front == "", (add, front)


def test_zz_h_vmess_invalid_host_valid_sni_shifts_to_sni():
    """`host` نامعتبر و `sni` معتبر با tls ⇒ fronting به sni منتقل می‌شود."""
    add, front = _h_vmess_parts(core.dedup_key(
        _h_vmess(host="onelabel", sni="cdn.example.com", tls="tls")))
    # ★ فاز J / J-7b: اطلاعاتِ فاز H دست‌نخورده می‌مانَد (sni در
    # کلید می‌آید)، فقط اکنون **منبعش** هم ثبت می‌شود.
    assert front == "~cdn.example.com", (add, front)
    assert "cdn.example.com" in front
    assert add == "1.2.3.4", "فازِ I: `add` باید در کلید بماند"


# ── ۵) پروتکل‌های دیگر (اثباتِ اینکه وصله فقط ss را دست‌نخورده می‌گذارد) ───────

def test_zz_h_other_schemes_follow_same_rule():
    # پس از فازِ I میزبانِ واقعی در **همهٔ** حالت‌ها می‌ماند، پس `ep`ِ انتظاری هم
    # سنجیده می‌شود تا تست قدرتِ تفکیکش را از دست ندهد.
    for line, want_host, want_ep in (
        ("trojan://pw@5.6.7.8:443?security=reality&sni=www.bing.com#t",
         "5.6.7.8", ""),
        ("hysteria2://pw@5.6.7.8:443?sni=t.me%2Fripaojiedian#h",
         "5.6.7.8", ""),
        ("tuic://u:p@5.6.7.8:443?security=none&sni=a.example.com#u",
         "5.6.7.8", ""),
        ("trojan://pw@5.6.7.8:443?security=tls&sni=cdn.example.com#ok",
         "5.6.7.8", "cdn.example.com"),
    ):
        host, ep, _p, _q = _h_parts(core.dedup_key(line))
        assert (host, ep) == (want_host, want_ep), (line, host, ep)


def test_zz_h_ss_branch_untouched():
    """دامنهٔ وصلهٔ H: شاخهٔ ss (دستاوردِ فازِ F) باید دست‌نخورده بماند.

    ⚠️ نسخهٔ اولِ همین تست را **خودم غلط** نوشتم: با `_f_ss_key_old_algorithm`
    مقایسه کردم، در حالی که آن تابع عمداً بازسازیِ الگوریتمِ **باگ‌دارِ** پیش از
    فازِ F است و برای موردِ `?note=@SomeChannel` باید نتیجهٔ *متفاوتی* بدهد.
    پس ثابتِ درست این است: کلیدِ ss هنوز host/port را درست می‌دهد (یعنی وصلهٔ F
    زنده است) و برای آن مورد **برابرِ** الگوریتمِ باگ‌دار نیست.
    """
    tricky = f"ss://{_F_UI_B64}@1.2.3.4:11201?note=@SomeChannel#tag"
    ui, host, port = _f_ss_parts(core.dedup_key(tricky))
    assert (host, port) == ("1.2.3.4", "11201"), (host, port)
    assert ui == "chacha20-ietf-poly1305:deadbeefcafe1234", ui
    assert core.dedup_key(tricky) != _f_ss_key_old_algorithm(tricky), (
        "دستاوردِ فازِ F از دست رفته است")
    for line, want in (
        (f"ss://{_F_UI_B64}@1.2.3.4:8388", ("1.2.3.4", "8388")),
        (f"ss://{_F_UI_B64}@[2001:db8::1]:8388?note=@Y", ("[2001:db8::1]", "8388")),
        (f"ss://{_F_UI_B64}@1.2.3.4:443/?plugin=obfs-local", ("1.2.3.4", "443")),
    ):
        _u, h, p = _f_ss_parts(core.dedup_key(line))
        assert (h, p) == want, (line, h, p)


# ── ۶) ساختار و پایداری ──────────────────────────────────────────────────────

def test_zz_h_other_identity_params_preserved():
    """همهٔ پارامترهای هویتی جز sni/host باید بایت‑به‑بایت دست‌نخورده بمانند."""
    line = _h_vless(
        "security=reality&sni=www.apple.com&pbk=PBK&sid=SID&flow=xtls-rprx-vision"
        "&type=grpc&mode=gun&servicename=SVC&encryption=none")
    _h, _e, _p, params = _h_parts(core.dedup_key(line))
    # ★ فاز J / J-7e: پارامترهای **حساس به بزرگی/کوچکی** دیگر
    # کوچک نمی‌شوند (`pbk` base64url است، `servicename` مانندِ مسیر
    # حساس است)، ولی `sid` عامداً کوچک می‌ماند چون shortId
    # مبنای ۱۶ است و hex غیرحساس است.
    for expect in ("pbk=PBK", "sid=sid", "flow=xtls-rprx-vision",
                   "type=grpc", "mode=gun", "servicename=SVC",
                   "security=reality"):
        assert expect in params, (expect, params)
    assert not any(p.startswith("host=") for p in params)


def test_zz_h_kept_host_agrees_with_endpoint_of():
    """وقتی fronting رد شد، میزبانِ کلید باید همان `endpoint_of` باشد."""
    for query in ("security=reality&sni=www.apple.com",
                  "security=none&sni=a.example.com",
                  "security=tls&sni=t.me%2Fx",
                  "security=none&host=%2Fjunk"):
        line = _h_vless(query)
        host, ep, _p, _q = _h_parts(core.dedup_key(line))
        assert ep == "" and host == core.endpoint_of(line), (query, host, ep)


def test_zz_h_dedup_key_is_deterministic():
    lines = [_h_vless("security=reality&sni=www.apple.com&type=tcp"),
             _h_vless("security=tls&sni=cdn.example.com&type=ws"),
             _h_vmess(tls="reality", sni="www.apple.com"),
             _h_vmess(host="t.me/chan")]
    for ln in lines:
        assert core.dedup_key(ln) == core.dedup_key(ln) != ""


def test_zz_h_remark_does_not_affect_key():
    a = _h_vless("security=reality&sni=www.apple.com&type=tcp")
    b = a.replace("#tag", "#@SomeOtherChannel")
    assert core.dedup_key(a) == core.dedup_key(b)


# ── ۷) تست‌های واحدِ دو کمک‌تابع ───────────────────────────────────────────────

def test_zz_h_is_plausible_fronting_host_table():
    """جدولِ سنجیده‌شدهٔ کمک‌تابع — هر ردیف یک قاعدهٔ مستقل."""
    ok = ["a.com", "a.b.c.com", "example.com.", "[2001:db8::1]", "1.2.3.4",
          "xn--bcher-kva.com", "[x]",
          ("a" * 60) + "." + ("b" * 60) + "." + ("c" * 60) + "." +
          ("d" * 60) + ".com"]
    bad = ["", "onelabel", "a..com", ".com", "com.", "-a.com", "a-.com",
           "tést.com", "a b.com", "a/b.com", "a:b.com", "a@b.com",
           '{"h":"a"}', "https://t.me/x", ("a" * 64) + ".com",
           ("a" * 250) + ".com", "[]", "a.com..", "a.com:443", "a,b.com"]
    for v in ok:
        assert core._is_plausible_fronting_host(v) is True, repr(v[:40])
    for v in bad:
        assert core._is_plausible_fronting_host(v) is False, repr(v[:40])


def test_zz_h_sni_is_endpoint_only_for_tls():
    """فقط TLSِ معمولی؛ مقدار پیش از فراخوانی در core به حروفِ کوچک آمده است."""
    assert core._sni_is_endpoint("tls") is True
    for s in ("reality", "none", "", "xtls", "TLS"):
        assert core._sni_is_endpoint(s) is False, s


# ── ۸) تستِ کنترل (H‑9): اثبات اینکه الگوریتمِ قدیم نتیجهٔ دیگری می‌داد ────────

def test_zz_h_control_old_algorithm_gave_different_result():
    """اگر این تست بی‌اثر شود یعنی وصله کاری نکرده و بقیهٔ تست‌ها پوچ‌اند."""
    changed = [
        _h_vless("security=reality&sni=www.apple.com&type=tcp"),
        _h_vless("security=none&sni=www.apple.com&type=tcp"),
        _h_vless("security=tls&sni=https%3A%2F%2Ft.me%2Fx&type=ws"),
        _h_vless("security=none&host=%2F%3Fbia%40mar&type=ws"),
        _h_vless("security=tls&sni=v2raynplus--v2raynplus&type=ws"),
    ]
    for line in changed:
        _h, ep, _p, _q = _h_parts(core.dedup_key(line))
        old = _h_old_fronting_generic(line)
        assert old != "", f"تستِ کنترل بی‌اثر است: {line!r}"
        assert ep != old, (
            f"وصله اثری نداشت — نقطهٔ پایانی همان frontingِ قدیم است: {old!r}")
    unchanged = [_h_vless("security=tls&sni=cdn.example.com&type=ws"),
                 _h_vless("security=none&host=cdn.example.com&type=ws")]
    for line in unchanged:
        _h, ep, _p, _q = _h_parts(core.dedup_key(line))
        assert ep == _h_old_fronting_generic(line), (
            f"وصله بیش از دامنهٔ خود عمل کرد: {line!r}")


# ══════════════════════════════════════════════════════════════════════════════
# فازِ I — «مقدارِ fronting جانشینِ میزبانِ واقعی نمی‌شود»
#
# چه چیزی عوض شد و چرا:
#   پیش از فازِ I، اگر یک مقدارِ fronting (`sni` یا `host`) اعتبارسنجیِ فازِ H را
#   رد می‌کرد، کلیدِ یکتاسازی **میزبانِ واقعی را دور می‌ریخت** (`host_for_key=""`
#   در شاخهٔ عمومی و `add_for_key=""` در شاخهٔ vmess) و همان مقدار را هم از
#   `meaningful` بیرون می‌انداخت. نتیجه: چند سرورِ **واقعاً متفاوت** که پشتِ یک
#   دامنهٔ fronting نشسته بودند یک کلید می‌گرفتند و در
#   `aggregate.py` (خطوطِ ۲۵۹–۲۶۳) بازنده‌ها به `r.duplicates` می‌رفتند که
#   **هیچ‌وقت منتشر نمی‌شود** ⇒ حذفِ خاموشِ یک سرورِ سالم.
#
# چرا IPهای متفاوت پشتِ یک دامنه «تکراری» نیستند — مستندِ رسمیِ Hiddify:
#   «Due to the severe filtering of the Internet in Iran … To reduce the impact
#    of these disturbances, you should find clean IPs (IPs that are not
#    disturbed).»  یعنی IP دقیقاً همان میدانی است که کاربر برای دسترسی‌پذیری
#   می‌گردد و انتخاب می‌کند؛ و این خط‌لوله **هیچ آزمونِ دسترسی‌پذیریِ
#   per-config ندارد**، پس انداختنِ یک کانفیگ صرفاً «از دست دادن» است.
#
# سنجشِ زنده روی همان عکسِ ثابتِ ۱۸٬۷۳۵ خطی (i_measure.py / i_verify.py،
# drift = 0): کلیدِ آلوده ۸۳۴ → ۴۱۰، کانفیگِ ادغام‌شده ۱۹۵۱ → ۵۰۵،
# یکتا ۸۶۶۰ → ۱۰۱۰۷، ادغامِ کاذبِ تازه ۰، افرازِ تازه ۰ (تکراری ۲۷ → ۲۷).
# ══════════════════════════════════════════════════════════════════════════════


def _i_vless(host: str, query: str, uuid: str = _H_UUID) -> str:
    return f"vless://{uuid}@{host}:443?{query}#tag"


def _i_old_key_generic(key: str) -> str:
    """کلیدِ **پیش از فازِ I** را از کلیدِ امروزیِ شاخهٔ عمومی بازمی‌سازد.

    فقط برای تستِ کنترل. قاعدهٔ قدیم دقیقاً دو کار می‌کرد که فازِ I برداشت:
      • `host_for_key = ""` (میزبانِ واقعی از کلید حذف می‌شد)،
      • `meaningful.pop("sni")` و `meaningful.pop("host")`.
    بقیهٔ ساختِ کلید دست‌نخورده مانده، پس این بازسازیِ *متنی* وفادار است.
    """
    host, endpoint, _port, _params = _h_parts(key)
    if endpoint == "":
        return key                     # وقتی fronting نیست، قدیم و جدید یکی‌اند
    head, sep, tail = key.partition("|ep=")
    assert head.endswith(host), f"ساختارِ کلید عوض شده: {key!r}"
    head = head[: len(head) - len(host)]                 # حذفِ میزبانِ واقعی
    body, q_sep, query = tail.rpartition("?")
    kept = [p for p in query.split("&")
            if p and p.split("=", 1)[0] not in ("sni", "host")]
    return head + sep + body + q_sep + "&".join(kept)


def _i_old_key_vmess(key: str) -> str:
    """همان بازسازی برای شاخهٔ vmess: قدیم `add_for_key = ""` می‌گذاشت."""
    _add, fronting = _h_vmess_parts(key)
    if fronting == "":
        return key
    _head, sep, tail = key.partition("|ep=")
    return "vmess:" + sep + tail


# ── ۱) هستهٔ فازِ I: دو سرورِ متفاوت پشتِ یک دامنه باید دو کلید بگیرند ────────

def test_zz_i_fronting_does_not_replace_real_host():
    """همان آسیبِ سنجیده‌شده (۷۰۴–۱۴۲۰ سرورِ حذف‌شده) دیگر رخ نمی‌دهد."""
    q = "security=tls&sni=cdn.example.com&type=ws"
    k1 = core.dedup_key(_i_vless("1.2.3.4", q))
    k2 = core.dedup_key(_i_vless("5.6.7.8", q))
    assert k1 != k2, f"دو میزبانِ متفاوت یک کلید گرفتند ⇒ حذفِ خاموش: {k1!r}"
    for k, want in ((k1, "1.2.3.4"), (k2, "5.6.7.8")):
        host, ep, port, params = _h_parts(k)
        assert host == want, f"میزبانِ واقعی در کلید نیست: {k!r}"
        assert ep == "cdn.example.com", f"دامنهٔ fronting گم شد: {k!r}"
        assert port == "443", k
        assert "sni=cdn.example.com" in params, (
            f"مقدارِ fronting از query بیرون انداخته شد: {k!r}")
    # تستِ کنترل — قاعدهٔ قدیم این دو را **یکی** می‌کرد.
    old1, old2 = _i_old_key_generic(k1), _i_old_key_generic(k2)
    assert old1 != k1, "بازسازیِ قاعدهٔ قدیم بی‌اثر است ⇒ تست پوچ می‌شود"
    assert old1 == old2, (
        "تستِ کنترل بی‌اثر است: قاعدهٔ قدیم هم این دو را جدا می‌کرد")


# ── ۲) «IPِ پاک»: تنوعِ کارکردیِ چند IP پشتِ یک دامنه باید حفظ شود ───────────

def test_zz_i_cdn_clean_ip_diversity_preserved():
    """سه IPِ متفاوتِ لبهٔ CDN با یک `host` ⇒ سه کلیدِ متفاوت."""
    ips = ("104.16.1.1", "104.17.2.2", "172.67.3.3")
    q = "security=none&host=cdn.example.com&type=ws"
    keys = {core.dedup_key(_i_vless(ip, q)) for ip in ips}
    assert len(keys) == len(ips), f"IPهای پاک ادغام شدند: {sorted(keys)!r}"
    olds = {_i_old_key_generic(k) for k in keys}
    assert len(olds) == 1, (
        f"تستِ کنترل بی‌اثر است — قاعدهٔ قدیم هم جدا می‌کرد: {sorted(olds)!r}")


# ── ۳) مقدارِ fronting بازنده هم دیگر از کلید بیرون انداخته نمی‌شود ──────────

def test_zz_i_loser_fronting_value_retained():
    """`sni` برنده می‌شود ولی `host` هم باید در query بماند (pop برداشته شد)."""
    base = "security=tls&sni=cdn.example.com&type=ws&host="
    k1 = core.dedup_key(_i_vless("1.2.3.4", base + "h1.example.com"))
    k2 = core.dedup_key(_i_vless("1.2.3.4", base + "h2.example.com"))
    assert k1 != k2, f"دو مقدارِ `host` متفاوت یک کلید گرفتند: {k1!r}"
    _h1, ep1, _p1, params1 = _h_parts(k1)
    assert ep1 == "cdn.example.com", k1
    assert "host=h1.example.com" in params1, f"`host` حذف شد: {k1!r}"
    old1, old2 = _i_old_key_generic(k1), _i_old_key_generic(k2)
    assert old1 != k1, "بازسازیِ قاعدهٔ قدیم بی‌اثر است ⇒ تست پوچ می‌شود"
    assert old1 == old2, "تستِ کنترل بی‌اثر است"


# ── ۴) شاخهٔ vmess: `add` دیگر خالی نمی‌شود ───────────────────────────────────

def test_zz_i_vmess_add_retained():
    """vmess با `host`ِ معتبر باید `add` را در کلید نگه دارد."""
    k1 = core.dedup_key(_h_vmess(add="1.2.3.4", host="cdn.example.com", tls="tls"))
    k2 = core.dedup_key(_h_vmess(add="5.6.7.8", host="cdn.example.com", tls="tls"))
    assert k1 != k2, f"دو `add` متفاوت یک کلید گرفتند ⇒ حذفِ خاموش: {k1!r}"
    add1, fr1 = _h_vmess_parts(k1)
    assert add1 == "1.2.3.4", f"`add` از کلید حذف شد: {k1!r}"
    assert fr1 == "cdn.example.com", f"fronting گم شد: {k1!r}"
    old1, old2 = _i_old_key_vmess(k1), _i_old_key_vmess(k2)
    assert old1 != k1, "بازسازیِ قاعدهٔ قدیم بی‌اثر است ⇒ تست پوچ می‌شود"
    assert old1 == old2, "تستِ کنترل بی‌اثر است"


# ── ۵) تستِ کنترلِ چند-طرحی: قاعدهٔ قدیم در همهٔ طرح‌ها ادغام می‌کرد ──────────

def test_zz_i_control_old_rule_merged_them_all_schemes():
    """برای هر طرحِ شاخهٔ عمومی: کلیدِ جدید جدا، کلیدِ بازسازی‌شدهٔ قدیم یکی."""
    templates = (
        "vless://" + _H_UUID + "@{h}:443?security=tls&sni=cdn.example.com&type=ws#t",
        "trojan://pw@{h}:443?security=tls&sni=cdn.example.com&type=ws#t",
        "tuic://u:p@{h}:443?security=tls&sni=cdn.example.com#t",
        "hysteria2://pw@{h}:443?security=tls&sni=cdn.example.com#t",
    )
    for tpl in templates:
        k1 = core.dedup_key(tpl.format(h="1.2.3.4"))
        k2 = core.dedup_key(tpl.format(h="5.6.7.8"))
        assert k1 != k2, f"ادغامِ خاموش در {tpl!r}: {k1!r}"
        old1, old2 = _i_old_key_generic(k1), _i_old_key_generic(k2)
        assert old1 != k1, f"بازسازیِ قدیم بی‌اثر است: {tpl!r}"
        assert old1 == old2, f"تستِ کنترل بی‌اثر است: {tpl!r}"


# ── ۶) دستاوردهای فازِ H و F باید دست‌نخورده بمانند ──────────────────────────

def test_zz_i_phase_h_and_f_gains_intact():
    """وصلهٔ فازِ I نباید اعتبارسنجیِ فازِ H یا شاخهٔ ssِ فازِ F را بشکند."""
    # (الف) مقدارِ زبالهٔ fronting همچنان باید از کلید بیرون انداخته شود.
    host, ep, _p, params = _h_parts(
        core.dedup_key(_h_vless("security=none&host=%2F%3Fbia%40mar&type=ws")))
    assert host == "1.2.3.4", "میزبانِ واقعی گم شد"
    assert ep == "", f"مقدارِ زباله نقطهٔ پایانی شد: {ep!r}"
    assert not any(p.startswith("host=") for p in params), (
        f"مقدارِ زباله در query ماند ⇒ افراز: {sorted(params)!r}")
    # (ب) REALITY: sni دامنهٔ استتار است، نقطهٔ پایانی نیست.
    host, ep, _p, params = _h_parts(core.dedup_key(
        _h_vless("security=reality&sni=www.apple.com&pbk=K&type=tcp")))
    assert (host, ep) == ("1.2.3.4", ""), f"قاعدهٔ REALITY شکست: {host!r} {ep!r}"
    assert "sni=www.apple.com" in params, "sniِ ردشده باید در query بماند"
    # (ج) شاخهٔ ss دست‌نخورده: نه `|ep=` دارد و نه میزبانش را گم می‌کند.
    k_ss = core.dedup_key(f"ss://{_F_UI_B64}@1.2.3.4:8388#x")
    assert "|ep=" not in k_ss, f"شاخهٔ ss آلوده شد: {k_ss!r}"
    _ui, ss_host, ss_port = _f_ss_parts(k_ss)
    assert (ss_host, ss_port) == ("1.2.3.4", "8388"), k_ss
    assert core.dedup_key(f"ss://{_F_UI_B64}@5.6.7.8:8388#x") != k_ss


# ── ۷) یکتاسازی همچنان کار می‌کند (وصله dedup را خاموش نکرده) ────────────────

def test_zz_i_true_duplicates_still_collapse():
    """دو خطِ واقعاً یکسان (فقط ترتیبِ پارامتر/برچسب متفاوت) ⇒ یک کلید."""
    a = _i_vless("1.2.3.4", "security=tls&sni=cdn.example.com&type=ws")
    b = f"vless://{_H_UUID}@1.2.3.4:443?type=ws&sni=cdn.example.com&security=tls#other"
    assert core.dedup_key(a) == core.dedup_key(b), (
        f"یکتاسازیِ درست از کار افتاد:\n  {core.dedup_key(a)!r}\n  {core.dedup_key(b)!r}")
    v1 = core.dedup_key(_h_vmess(add="1.2.3.4", host="cdn.example.com", tls="tls"))
    v2 = core.dedup_key(_h_vmess(add="1.2.3.4", host="cdn.example.com", tls="tls",
                                 ps="یک برچسبِ دیگر"))
    assert v1 == v2, f"برچسب واردِ کلیدِ vmess شد: {v1!r} / {v2!r}"


# ── ۸) دو بُعدی که سنجش نشان داد امروز هیچ آسیبی از آن‌ها نمی‌آید ────────────

def test_zz_i_port_and_credential_still_distinguish():
    """پورت و اعتبارنامه باید همچنان تمایز بسازند (A_diff_port/B_diff_cred = 0)."""
    q = "security=tls&sni=cdn.example.com&type=ws"
    k443 = core.dedup_key(_i_vless("1.2.3.4", q))
    k8080 = core.dedup_key(
        f"vless://{_H_UUID}@1.2.3.4:8080?{q}#tag")
    assert k443 != k8080, f"دو پورتِ متفاوت یک کلید گرفتند: {k443!r}"
    other_uuid = "22222222-2222-2222-2222-222222222222"
    assert core.dedup_key(_i_vless("1.2.3.4", q, uuid=other_uuid)) != k443, (
        "دو اعتبارنامهٔ متفاوت یک کلید گرفتند")


# ── ۹) دامنهٔ وصله محدود است: بی‌fronting هیچ چیز عوض نشده ───────────────────

def test_zz_i_patch_scope_no_fronting_unchanged():
    """خطِ بدونِ sni/host: کلید باید عیناً همان قبل باشد (قدیم == جدید)."""
    for line in (_i_vless("1.2.3.4", "security=none&type=tcp"),
                 _i_vless("1.2.3.4", "type=grpc&servicename=svc"),
                 "trojan://pw@1.2.3.4:443?type=tcp#t"):
        key = core.dedup_key(line)
        host, ep, _p, _q = _h_parts(key)
        assert ep == "", f"fronting از هوا آمد: {key!r}"
        assert host == "1.2.3.4", f"میزبان گم شد: {key!r}"
        assert _i_old_key_generic(key) == key, (
            f"وصله بیرونِ دامنهٔ خود اثر گذاشت: {key!r}")


# ══════════════════════════════════════════════════════════════════════════════
# فاز J — سناریوهای رفتاری + کنترل‌های ابطال‌پذیر
# ══════════════════════════════════════════════════════════════════════════════
#
# چرا این بلوک وجود دارد
# ──────────────────────
# فازِ J یازده یافته را سنجید و از میانِ آن‌ها **نُه** تغییر را روی
# `core.py` نشاند (J-1…J-4 و J-7a…J-7e). هر تغییر با «اوراکلِ هم‌ارزیِ
# برگرفته از خودِ محصول» اثبات شد: دو خط تنها آن‌گاه هم‌ارزند که همین
# مخزن از هر دو خروجیِ **مو‌به‌موی یکسان** بسازد
# (`converters.parse_proxy` + `_to_clash_proxy` + `_to_singbox_outbound`،
# منهای `name`/`tag` که آرایشی‌اند).
#
# دو زیانِ **متفاوت** — که هرگز با هم جمع نمی‌شوند:
#   (الف) ادغامِ کاذب  ⇒ بازنده به `r.duplicates` می‌رود و **هرگز منتشر
#         نمی‌شود** (`aggregate.py:259-263`) ⇒ **حذفِ خاموش**.
#   (ب)  افرازِ کاذب   ⇒ همان سرور **چند بار** منتشر می‌شود ⇒ فقط شلوغی.
# (الف) از (ب) مهم‌تر است چون پیامدش **از جنسِ دیگری** است. پس قاعده:
# «در تردید، ادغام نکن» و «وقتی هم‌ارزی **اثبات** شد، نشکاف».
#
# ⚠️ هر تستِ این بلوک یک **کنترلِ ابطال‌پذیر** هم دارد: در کنارِ «چه چیزی
# حالا یکی می‌شود» همیشه «چه چیزی هنوز باید جدا بماند» هم سنجیده می‌شود،
# تا تستی که با خاموش‌کردنِ کلِ یکتاسازی هم سبز بماند وجود نداشته باشد.

_J_UUID = "22222222-2222-2222-2222-222222222222"
_J_PBK = "jWVk2Z7eFkyDcu2xgzqX8JsPbZuCVhHUWD463Vfgazw"


def _j_vless(query: str, host: str = "1.2.3.4", port: int = 443,
             uuid: str = _J_UUID) -> str:
    return f"vless://{uuid}@{host}:{port}?{query}#tag"


def _j_vmess_obj(obj: dict) -> str:
    """vmess از یک dictِ **دقیقاً همان** — بدونِ هیچ پیش‌فرضِ تزریقی."""
    return "vmess://" + base64.b64encode(
        json.dumps(obj).encode("utf-8")).decode("ascii")


_J_VM_BASE = {"add": "9.9.9.9", "port": 8443, "id": "u9", "net": "ws",
              "path": "/p"}


def _j_vmess(**kw) -> str:
    obj = dict(_J_VM_BASE)
    obj.update(kw)
    return _j_vmess_obj(obj)


def _j_query_of(key: str) -> set:
    """مجموعهٔ جفت‌های queryِ داخلِ کلیدِ شاخهٔ عمومی."""
    if "?" not in key:
        return set()
    return {p for p in key.split("?", 1)[1].split("&") if p}


def _j_old_norm_identity_value(key: str, val: str) -> str:
    """بازپیاده‌سازیِ نرمال‌سازِ **پیش از فاز J** — برای کنترلِ ابطال‌پذیری.

    این تابع عمداً در فایلِ تست زندگی می‌کند و از `core` نمی‌آید: کارش
    این است که نشان دهد قاعدهٔ جدید واقعاً چیزی را عوض کرده، نه اینکه
    تست‌ها همان‌طوری هم سبز می‌شدند.
    """
    v = (val or "").strip().lower()
    if key in ("sni", "host"):
        for _ in range(2):
            nv = urllib.parse.unquote(v)
            if nv == v:
                break
            v = nv
        v = v.strip().lower()
    if key == "type":
        return core._norm_type(v)          # ← «tcp» برمی‌گشت و در کلید می‌ماند
    if key in ("encryption", "security", "headertype"):
        return "" if v in ("", "none") else v
    return v                               # ← همه‌چیز کوچک‌شده


# ── J-1) `&amp;` — نقصِ **تجزیه‌گر**، نه یکتاسازی ─────────────────────────────

def test_zz_j_amp_entity_repaired_in_ingestion_funnel():
    """`&amp;` در قیفِ یگانهٔ ورود (`extract_valid_lines`) ترمیم می‌شود.

    باگِ واقعی: ۱۰ کانفیگِ منتشرشده در پیکرهٔ زنده، `&amp;` داشتند؛ یعنی
    `security=tls&amp;sni=…` یک پارامترِ **واحد** به نامِ `security` با
    مقدارِ `tls&amp;sni=…` می‌شد و همهٔ پارامترهای بعدی نابود می‌شدند.
    تنها فراخوانندهٔ این تابع `aggregate.py:159` است، پس همین یک نقطه
    کافی است و `converters.py` دست‌نخورده می‌ماند.
    """
    broken = _j_vless("security=tls&amp;sni=cdn.example.com&amp;type=ws")
    clean = _j_vless("security=tls&sni=cdn.example.com&type=ws")
    got = core.extract_valid_lines(broken)
    assert len(got) == 1, f"قیفِ ورود خط را انداخت: {got!r}"
    assert "&amp;" not in got[0], f"`&amp;` ترمیم نشد: {got[0]!r}"
    assert got[0] == clean, f"ترمیم دقیق نبود:\n  {got[0]!r}\n  {clean!r}"
    assert core.dedup_key(got[0]) == core.dedup_key(clean), (
        "خطِ ترمیم‌شده و خطِ سالم باید یک کلید بگیرند")


def test_zz_j_amp_control_raw_line_really_is_broken():
    """کنترلِ ابطال‌پذیر: خطِ **ترمیم‌نشده** واقعاً خروجیِ خراب می‌دهد.

    اگر این تست شکست بخورد، یعنی `&amp;` بی‌آزار بود و ترمیمِ J-1 بی‌دلیل.
    سنجشِ واقعی: `network` از `ws` به `tcp` فرومی‌ریزد و `sni` خالی می‌شود.
    """
    broken = _j_vless("security=tls&amp;sni=cdn.example.com&amp;type=ws")
    clean = _j_vless("security=tls&sni=cdn.example.com&type=ws")
    p_bad = converters.parse_proxy(broken)
    p_ok = converters.parse_proxy(clean)
    assert p_bad is not None and p_ok is not None, "هر دو خط باید تجزیه شوند"
    assert p_bad != p_ok, "خطِ خراب و سالم خروجیِ یکسان دادند ⇒ J-1 بی‌دلیل بود"
    assert p_ok.get("network") == "ws", f"خطِ سالم: {p_ok.get('network')!r}"
    assert p_bad.get("network") == "tcp", (
        f"انتظار فروریزیِ network به tcp، دیده شد: {p_bad.get('network')!r}")
    assert p_ok.get("sni") == "cdn.example.com", p_ok.get("sni")
    assert not p_bad.get("sni"), f"sniِ خطِ خراب باید خالی باشد: {p_bad.get('sni')!r}"


def test_zz_j_amp_repair_precision_non_separator_untouched():
    """`&amp;` که **جداکننده نیست** دست‌نخورده می‌ماند (قاعدهٔ محافظه‌کارانه).

    سنجش روی پیکرهٔ ۱۸٬۷۳۵ خطی: از ۵۵ رخدادِ `&amp;`، هر ۵۵ جداکننده
    بودند و ۰ مورد استثنا. ولی قاعده عمداً شرطی است تا اگر روزی `&amp;`
    داخلِ **مقدار** بیاید، خرابش نکند.
    """
    line = _j_vless("security=tls&note=a&amp;b&type=ws")
    got = core.extract_valid_lines(line)[0]
    assert "&amp;b" in got, f"`&amp;` غیرِ جداکننده ترمیم شد: {got!r}"
    line2 = f"vless://{_J_UUID}@1.2.3.4:443?path=%2Fa&amp;%2Fb&type=ws#t"
    assert core.extract_valid_lines(line2)[0].count("&amp;") == 1, (
        "`&amp;` پیش از یک مقدارِ درصدرمز نباید جداکننده شمرده شود")


def test_zz_j_amp_repair_is_idempotent_and_key_stable():
    """ترمیم idempotent است و روی خطِ بی‌`&amp;` هیچ اثری ندارد."""
    broken = _j_vless("security=tls&amp;sni=cdn.example.com&amp;type=ws")
    once = core._repair_amp_separator(broken)
    assert core._repair_amp_separator(once) == once, "ترمیم idempotent نیست"
    for neutral in (_j_vless("security=tls&sni=a.example.com&type=ws"),
                    _j_vmess(tls="tls", sni="a.example.com"),
                    "trojan://pw@1.2.3.4:443?type=tcp#t"):
        assert core._repair_amp_separator(neutral) == neutral, (
            f"خطِ بی‌`&amp;` عوض شد: {neutral!r}")


# ── J-2) vmess `tls`: هر مقداری که محصول «TLS» نمی‌شمارد ≡ بی‌TLS ────────────

def test_zz_j_vmess_tls_auto_equals_absent():
    """`tls:"auto"` ≡ `tls:""` ≡ `tls:"none"` — خروجی مو‌به‌مو یکسان است.

    پنج شاهدِ مستقل: ویکیِ v2rayN (`auto` به `scy` تعلق دارد)،
    `Global.cs:62-63`، `V2rayOutboundService.cs:401,452` (بی‌`else`)،
    `SingboxOutboundService.cs:391` (بازگشتِ زودهنگام)، و ★ قاطع‌ترین:
    `converters.py:553` که مقدار را به یک **بولین** بدل می‌کند
    (`in ("tls","reality")`). در پیکره ۲۸ خط `tls:auto` داشتند.
    """
    k_auto = core.dedup_key(_j_vmess(tls="auto"))
    k_absent = core.dedup_key(_j_vmess())
    k_none = core.dedup_key(_j_vmess(tls="none"))
    k_empty = core.dedup_key(_j_vmess(tls=""))
    assert k_auto == k_absent == k_none == k_empty, (
        f"مقادیرِ هم‌ارزِ tls جدا افتادند:\n  auto={k_auto!r}\n"
        f"  absent={k_absent!r}\n  none={k_none!r}\n  empty={k_empty!r}")


def test_zz_j_vmess_tls_real_values_still_split():
    """کنترل: مقادیرِ **واقعیِ** TLS هرگز ادغام نمی‌شوند.

    `xtls` عامدانه در فهرستِ مجاز مانده تا این قاعده فقط بتواند بشکافد،
    نه ادغام کند (جهتِ محافظه‌کارانه؛ در پیکره هیچ `xtls` نبود).
    """
    keys = {
        "absent": core.dedup_key(_j_vmess()),
        "tls": core.dedup_key(_j_vmess(tls="tls")),
        "reality": core.dedup_key(_j_vmess(tls="reality")),
        "xtls": core.dedup_key(_j_vmess(tls="xtls")),
    }
    assert len(set(keys.values())) == 4, (
        f"مقادیرِ متمایزِ TLS ادغام شدند: {keys!r}")


# ── J-3) تقارنِ `type` پیش‌فرض با **غیبتِ** `type` ───────────────────────────

def test_zz_j_type_default_symmetric_with_absence():
    """`?type=tcp` ≡ `?type=raw` ≡ `?type=none` ≡ بی‌`type` (۸ نشرِ تکراری).

    نامتقارنی: `_norm_type` برای مقادیرِ پیش‌فرض «tcp» برمی‌گرداند و
    حلقهٔ شاخهٔ عمومی آن را با شرطِ `nv != ""` نگه می‌داشت — اما `type`ِ
    **غایب** هرگز واردِ `meaningful` نمی‌شد. پس یک سرورِ واحد دو کلید
    می‌گرفت و دو بار منتشر می‌شد.
    """
    base = "security=tls&sni=cdn.example.com"
    keys = [core.dedup_key(_j_vless(q)) for q in (
        base, base + "&type=tcp", base + "&type=raw", base + "&type=none",
        base + "&type=TCP", base + "&type=%20tcp%20")]
    assert len(set(keys)) == 1, f"تقارنِ typeِ پیش‌فرض شکست: {set(keys)!r}"
    assert not any(p.startswith("type=") for p in _j_query_of(keys[0])), (
        f"`type`ِ پیش‌فرض نباید در کلید بنشیند: {keys[0]!r}")


def test_zz_j_type_real_transport_still_splits():
    """کنترل: لایهٔ انتقالِ **واقعی** همچنان تمایز می‌سازد."""
    base = "security=tls&sni=cdn.example.com"
    keys = {t: core.dedup_key(_j_vless(base + f"&type={t}"))
            for t in ("ws", "grpc", "http", "h2", "xhttp")}
    keys["absent"] = core.dedup_key(_j_vless(base))
    assert len(set(keys.values())) == 6, f"انتقال‌ها ادغام شدند: {keys!r}"


def test_zz_j_norm_type_deliberately_untouched():
    """`_norm_type` عامدانه دست‌نخورده مانده — شاخهٔ vmess به آن وابسته است.

    در شاخهٔ vmess مقدارِ `net` **موضعی** در کلید نوشته می‌شود و آنجا
    «» باید همان «tcp» بماند؛ اگر `_norm_type` را عوض می‌کردیم،
    `net:""` و `net:"tcp"` جدا می‌شدند (افرازِ کاذبِ تازه).
    """
    assert core._norm_type("") == "tcp", core._norm_type("")
    assert core._norm_type("raw") == "tcp", core._norm_type("raw")
    assert core._norm_type("none") == "tcp", core._norm_type("none")
    assert core._norm_type("ws") == "ws", core._norm_type("ws")
    assert core.dedup_key(_j_vmess(net="")) == core.dedup_key(_j_vmess(net="tcp")), (
        "شاخهٔ vmess: `net` خالی و `tcp` باید یکی بمانند")


# ── J-4) دو فرمِ Shadowsocks یکی می‌شوند ─────────────────────────────────────

def test_zz_j_ss_legacy_unified_with_sip002():
    """فرمِ قدیمِ ss (بی‌`@`) به همان کلیدِ SIP002 می‌رسد (۴ نشرِ تکراری).

    بدنهٔ رمزگشایی‌شدهٔ فرمِ قدیم دقیقاً `method:pass@host:port` است —
    همان چیزی که شاخهٔ SIP002 از اجزای جدا می‌سازد.
    """
    legacy = "ss://" + base64.b64encode(
        b"aes-256-gcm:pw@1.2.3.4:8388").decode("ascii").rstrip("=") + "#x"
    sip002 = "ss://" + base64.b64encode(
        b"aes-256-gcm:pw").decode("ascii").rstrip("=") + "@1.2.3.4:8388#x"
    k_leg, k_sip = core.dedup_key(legacy), core.dedup_key(sip002)
    assert k_leg == k_sip, f"دو فرمِ ss جدا ماندند:\n  {k_leg!r}\n  {k_sip!r}"
    assert k_leg == "ss:sip002:aes-256-gcm:pw@1.2.3.4:8388", k_leg
    assert not k_leg.startswith("ss:legacy:"), k_leg


def test_zz_j_ss_legacy_distinct_parts_still_split():
    """کنترل: ادغامِ کاذب ساختاراً ناممکن است — هر چهار جزء باید یکی باشند."""
    def leg(body: bytes) -> str:
        return "ss://" + base64.b64encode(body).decode("ascii").rstrip("=") + "#x"
    keys = {
        "base": core.dedup_key(leg(b"aes-256-gcm:pw@1.2.3.4:8388")),
        "pass": core.dedup_key(leg(b"aes-256-gcm:pw2@1.2.3.4:8388")),
        "host": core.dedup_key(leg(b"aes-256-gcm:pw@5.6.7.8:8388")),
        "port": core.dedup_key(leg(b"aes-256-gcm:pw@1.2.3.4:9999")),
        "method": core.dedup_key(leg(b"chacha20-ietf-poly1305:pw@1.2.3.4:8388")),
    }
    assert len(set(keys.values())) == 5, f"اجزای متفاوتِ ss ادغام شدند: {keys!r}"


def test_zz_j_ss_legacy_not_base64_still_falls_back():
    """بدنهٔ غیرِbase64 باید به مسیرِ fallback برود، نه استثنا بدهد."""
    k = core.dedup_key("ss://!!!not-base64!!!#x")
    assert k == "ss://!!!not-base64!!!", k
    k2 = core.dedup_key("ss://" + base64.b64encode(
        b"no-at-sign-here").decode("ascii").rstrip("=") + "#x")
    assert k2.startswith("ss:legacy:"), (
        f"بدنهٔ base64ِ بی‌`@` باید legacy بماند: {k2!r}")


# ── J-7a) `alpn` و `extra` هویتی‌اند ────────────────────────────────────────

def test_zz_j_alpn_and_extra_are_identity():
    """`alpn`/`extra` بر «رسیدن» مؤثرند ⇒ نبودشان در کلید = حذفِ خاموش."""
    base = "security=tls&sni=cdn.example.com&type=ws"
    k_none = core.dedup_key(_j_vless(base))
    k_h3 = core.dedup_key(_j_vless(base + "&alpn=h3"))
    k_h2 = core.dedup_key(_j_vless(base + "&alpn=h2"))
    assert len({k_none, k_h3, k_h2}) == 3, (
        f"alpn هویت نساخت: {(k_none, k_h3, k_h2)!r}")
    assert "alpn=h3" in _j_query_of(k_h3), k_h3
    k_ex = core.dedup_key(_j_vless(base + "&extra=%7B%22a%22%3A1%7D"))
    assert k_ex != k_none, f"extra هویت نساخت: {k_ex!r}"


def test_zz_j_alpn_same_value_still_collapses():
    """کنترل: `alpn` یکسان با ترتیبِ متفاوتِ پارامتر ⇒ همان یک کلید."""
    a = _j_vless("security=tls&sni=cdn.example.com&type=ws&alpn=h3")
    b = _j_vless("alpn=h3&type=ws&sni=cdn.example.com&security=tls")
    assert core.dedup_key(a) == core.dedup_key(b), (
        f"ترتیبِ پارامتر کلید را عوض کرد:\n  {core.dedup_key(a)!r}\n"
        f"  {core.dedup_key(b)!r}")


# ── J-7b) vmess: `host` و `sni` دو مصنوعِ متمایزند ──────────────────────────

def test_zz_j_vmess_host_and_sni_no_longer_conflated():
    """`host or sni` این دو را قاطی می‌کرد ⇒ یکی خاموش حذف می‌شد.

    محصول آن‌ها را به **دو فیلدِ متفاوت** امیت می‌کند: هدرِ `Host` در
    clash و `servername`/`server_name` در TLS.
    """
    k_host = core.dedup_key(_j_vmess(host="cdn.example.com", tls="tls"))
    k_sni = core.dedup_key(_j_vmess(sni="cdn.example.com", tls="tls"))
    assert k_host != k_sni, f"host و sni یک کلید گرفتند: {k_host!r}"
    assert "~" not in k_host.split("|ep=", 1)[1].split(":", 1)[0], k_host
    assert k_sni.split("|ep=", 1)[1].startswith("~cdn.example.com"), k_sni
    k_both = core.dedup_key(_j_vmess(host="a.example.com",
                                     sni="cdn.example.com", tls="tls"))
    assert len({k_host, k_sni, k_both}) == 3, (
        f"سه ترکیبِ متمایزِ fronting ادغام شدند: {(k_host, k_sni, k_both)!r}")
    # کنترل: مقدارِ یکسان در همان جایگاه ⇒ همان کلید.
    assert core.dedup_key(_j_vmess(host="cdn.example.com", tls="tls",
                                   ps="برچسبِ دیگر")) == k_host


# ── J-7c) vmess `alterId` ───────────────────────────────────────────────────

def test_zz_j_vmess_alter_id_normalized_like_the_product():
    """`aid` غایب ≡ `0` ≡ `"0"` ≡ `""` ≡ زباله؛ ولی `4` جداست.

    محصول مقدار را با `converters._safe_int(obj.get("aid"), 0)` می‌خواند،
    پس همهٔ صورت‌های «صفر» خروجیِ مو‌به‌مو یکسان می‌دهند (افرازِ کاذبِ
    اجتناب‌پذیر = زیانِ ب). ولی هم‌ارزیِ `aid` **واقعی** اثبات نشد
    (`mihomo/transport/vmess/vmess.go:107` آن را به `newAlterIDs`
    می‌دهد) ⇒ بر پایهٔ «در تردید، ادغام نکن» می‌شکافیم.
    """
    assert core._norm_aid(None) == "0", core._norm_aid(None)
    assert core._norm_aid("") == "0"
    assert core._norm_aid(" 4 ") == "4"
    assert core._norm_aid("xx") == "0", "مقدارِ نامعتبر باید به پیش‌فرض برود"
    assert core._norm_aid("07") == "7"
    zeros = {core.dedup_key(_j_vmess()),
             core.dedup_key(_j_vmess(aid=0)),
             core.dedup_key(_j_vmess(aid="0")),
             core.dedup_key(_j_vmess(aid="")),
             core.dedup_key(_j_vmess(aid="xx"))}
    assert len(zeros) == 1, f"صورت‌های «صفر»ِ aid جدا افتادند: {zeros!r}"
    k4 = core.dedup_key(_j_vmess(aid=4))
    assert k4 not in zeros, f"aid=4 با صفر ادغام شد: {k4!r}"
    assert core.dedup_key(_j_vmess(aid=4)) != core.dedup_key(_j_vmess(aid=64))


# ── J-7d) vmess `path`: تنها هم‌ارزیِ **اثبات‌شده** ─────────────────────────

def test_zz_j_vmess_path_root_equivalent_but_trailing_slash_not():
    """`""` ≡ `"/"`؛ ولی `/abc/` ≢ `/abc`.

    شاهد: `mihomo/transport/vmess/websocket.go:350-351` اگر مسیر با `/`
    شروع نشود، `/` را **جلوش می‌گذارد** ⇒ «» و «/» یکی‌اند. ولی
    `rstrip("/")` پیشین `/abc/` را هم با `/abc` یکی می‌کرد که دو مسیرِ
    متفاوتِ HTTP‌اند (RFC 3986 §6.2.2) ⇒ ادغامِ کاذبِ نهفته.
    """
    no_path = {"add": "9.9.9.9", "port": 8443, "id": "u9", "net": "ws"}
    k_absent = core.dedup_key(_j_vmess_obj(no_path))
    k_empty = core.dedup_key(_j_vmess_obj(dict(no_path, path="")))
    k_slash = core.dedup_key(_j_vmess_obj(dict(no_path, path="/")))
    assert k_absent == k_empty == k_slash, (
        f"«» و «/» جدا افتادند: {(k_absent, k_empty, k_slash)!r}")
    k_abc = core.dedup_key(_j_vmess(path="/abc"))
    k_abc_slash = core.dedup_key(_j_vmess(path="/abc/"))
    assert k_abc != k_abc_slash, (
        f"`/abc` و `/abc/` ادغام شدند (ادغامِ کاذب): {k_abc!r}")
    assert k_abc != k_slash and k_abc_slash != k_slash


# ── J-7e) حساسیت به بزرگی/کوچکی — نقصِ واقعیِ یکتاسازی ─────────────────────

def test_zz_j_case_sensitive_params_preserved():
    """`path`/`servicename`/`pbk`/`presharedkey` باید عیناً بمانند (۲۷ مصنوع).

    RFC 3986 §6.2.2.1: تنها `scheme` و `host` بی‌حساس به بزرگی‌اند.
    در پیکرهٔ زنده `path=TG%40ZDYZ2` و `path=tg%40zdyz2` یک کلید
    می‌گرفتند و یکی خاموش حذف می‌شد. دربارهٔ `pbk` بدتر است: base64url
    است و کوچک‌سازی یک **کلیدِ عمومیِ دیگر** می‌سازد.
    """
    base = "security=tls&sni=cdn.example.com&type=ws"
    k_up = core.dedup_key(_j_vless(base + "&path=%2FTG%40ZDYZ2"))
    k_lo = core.dedup_key(_j_vless(base + "&path=%2Ftg%40zdyz2"))
    assert k_up != k_lo, f"دو مسیرِ متفاوت یک کلید گرفتند: {k_up!r}"
    assert "path=/TG@ZDYZ2" in _j_query_of(k_up), k_up
    rq = f"security=reality&sni=www.apple.com&type=grpc&pbk={_J_PBK}"
    k_pbk = core.dedup_key(_j_vless(rq))
    assert f"pbk={_J_PBK}" in _j_query_of(k_pbk), (
        f"`pbk` کوچک شد ⇒ کلیدِ عمومیِ دیگری ساخته شد: {k_pbk!r}")
    assert k_pbk != core.dedup_key(_j_vless(
        f"security=reality&sni=www.apple.com&type=grpc&pbk={_J_PBK.lower()}"))
    k_svc = core.dedup_key(_j_vless(
        "security=tls&sni=a.example.com&type=grpc&servicename=SvcName"))
    assert "servicename=SvcName" in _j_query_of(k_svc), k_svc


def test_zz_j_case_insensitive_params_still_folded():
    """کنترل: پارامترهایی که واقعاً بی‌حساس‌اند همچنان تا می‌خورند.

    `sid` (shortId) هگز است، `flow` یک شناسهٔ ثابت، و `sni`/`host` نامِ
    میزبان‌اند (RFC 3986 §6.2.2.1) ⇒ کوچک‌سازی درست است.
    """
    rq = f"security=reality&sni=www.apple.com&type=grpc&pbk={_J_PBK}"
    assert core.dedup_key(_j_vless(rq + "&sid=ABCD")) == \
        core.dedup_key(_j_vless(rq + "&sid=abcd")), "sid نباید حساس شود"
    assert core.dedup_key(_j_vless(
        "security=tls&sni=a.example.com&type=tcp&flow=XTLS-RPRX-VISION")) == \
        core.dedup_key(_j_vless(
            "security=tls&sni=a.example.com&type=tcp&flow=xtls-rprx-vision"))
    assert core.dedup_key(_j_vless("security=tls&sni=CDN.Example.COM&type=ws")) == \
        core.dedup_key(_j_vless("security=tls&sni=cdn.example.com&type=ws"))


# ── کنترلِ کلان: قواعدِ قدیم واقعاً چیزِ دیگری می‌گفتند ─────────────────────

def test_zz_j_control_old_rules_really_differed():
    """اثباتِ غیرِتُهی‌بودنِ فازِ J: قاعدهٔ قدیم و جدید هم‌ارز نیستند.

    اگر این تست شکست بخورد، یعنی هیچ‌یک از تست‌های بالا چیزی را تثبیت
    نمی‌کند — همان‌قدر با قاعدهٔ قدیم هم سبز می‌شدند.
    """
    # (۱) `type` پیش‌فرض: قدیم «tcp» می‌داد و در کلید می‌نشست، جدید «».
    assert _j_old_norm_identity_value("type", "tcp") == "tcp"
    assert core._norm_identity_value("type", "tcp") == "", (
        core._norm_identity_value("type", "tcp"))
    # (۲) بزرگی/کوچکی: قدیم `path` را تا می‌زد، جدید نه.
    assert _j_old_norm_identity_value("path", "/TG@ZDYZ2") == \
        _j_old_norm_identity_value("path", "/tg@zdyz2"), "قاعدهٔ قدیم تا می‌زد"
    assert core._norm_identity_value("path", "/TG@ZDYZ2") != \
        core._norm_identity_value("path", "/tg@zdyz2"), "قاعدهٔ جدید نباید تا بزند"
    assert core._norm_identity_value("path", "/TG@ZDYZ2") == "/TG@ZDYZ2"
    # (۳) `alpn`/`extra` پیش از J هرگز واردِ کلید نمی‌شدند.
    for p in ("alpn", "extra"):
        assert p in core._IDENTITY_PARAMS, f"{p} از فهرستِ هویت افتاد"
    # (۴) پارامترهای حساس، صریحاً فهرست شده‌اند.
    for p in ("path", "servicename", "pbk", "publickey", "presharedkey"):
        assert p in core._CASE_SENSITIVE_PARAMS, f"{p} در فهرستِ حساس نیست"
    # (۵) قواعدِ بی‌حساس نباید به فهرست راه یافته باشند.
    for p in ("sni", "host", "sid", "flow", "security", "type"):
        assert p not in core._CASE_SENSITIVE_PARAMS, (
            f"{p} نباید حساس باشد — نامِ میزبان/هگز/شناسهٔ ثابت است")


def test_zz_j_phase_f_h_i_gains_intact():
    """دستاوردهای فازهای F/H/I پس از وصله‌های J هنوز برجایند.

    این تست عمداً ترکیبی است: هر سه ویژگی در **همین** `dedup_key` زندگی
    می‌کنند، پس اگر وصله‌های J چیزی را بشکنند، اینجا دیده می‌شود.
    """
    # F: '@' داخلِ query نباید هویتِ endpoint را نابود کند.
    ui = base64.b64encode(b"aes-256-gcm:pw").decode("ascii").rstrip("=")
    k_f = core.dedup_key(f"ss://{ui}@1.2.3.4:11201?note=@FreeVPN#x")
    assert k_f == "ss:sip002:aes-256-gcm:pw@1.2.3.4:11201", k_f
    # H: مقدارِ زبالهٔ fronting کاملاً از کلید حذف می‌شود (نه در ep، نه در query).
    k_h = core.dedup_key(_j_vless(
        "security=tls&sni=https%3A%2F%2Ft.me%2Fx&type=ws"))
    assert "|ep=:" in k_h, f"زباله نقطهٔ پایانی شد: {k_h!r}"
    assert not any(p.startswith("sni=") for p in _j_query_of(k_h)), (
        f"زباله در query ماند ⇒ افراز: {k_h!r}")
    # I: میزبانِ واقعی همیشه در کلید می‌ماند و دو میزبان را جدا می‌کند.
    a = _j_vless("security=tls&sni=cdn.example.com&type=ws", host="1.2.3.4")
    b = _j_vless("security=tls&sni=cdn.example.com&type=ws", host="5.6.7.8")
    assert "@1.2.3.4|ep=cdn.example.com" in core.dedup_key(a), core.dedup_key(a)
    assert core.dedup_key(a) != core.dedup_key(b), (
        "دو میزبانِ متفاوت با fronting مشترک ادغام شدند ⇒ حذفِ خاموش")


# ──────────────────────────────────────────────────────────────────────────────
# فاز K — سه نقصِ اثبات‌شدهٔ کلید که تفاوتِ **رسیده‌به‌خروجی** را می‌بلعیدند
#
# روشِ داوری در همهٔ این تست‌ها یکی است و از خودِ محصول می‌آید: دو خط را
# `dedup_key` تنها وقتی می‌تواند یکی بشمارد که `_to_clash_proxy` و
# `_to_singbox_outbound` برایشان بایتِ یکسان بدهند. اگر خروجی متفاوت باشد و
# کلید یکی، بازندهٔ گروه خاموش به `r.duplicates` می‌رود (`aggregate.py:259`)
# ⇒ **حذفِ بی‌صدای یک کانفیگِ متمایز**. پس هر تست هر دو سو را می‌سنجد.
# ──────────────────────────────────────────────────────────────────────────────

_K_HY2 = ("hysteria2://pw@1.2.3.4:443?sni=a.example.com"
          "&obfs=salamander&obfs-password=x")
_K_TUIC = "tuic://uuid:pw@1.2.3.4:443?sni=a.example.com&congestion_control=bbr"
_K_VLESS = "vless://u@1.2.3.4:443?security=tls&sni=a.example.com&type=tcp"
_K_TROJAN = "trojan://pw@1.2.3.4:443?security=tls&sni=a.example.com&type=tcp"


def _k_vm(**kw) -> str:
    """vmess با پایهٔ **بی‌TLS** — چون نقصِ K-D دقیقاً در همین حالت بود."""
    obj = {"add": "1.2.3.4", "port": "80",
           "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
           "net": "ws", "path": "/x", "tls": "", "aid": "0"}
    obj.update(kw)
    return _j_vmess_obj(obj)


def _k_emit(line: str):
    """بایتِ خروجیِ محصول برای یک خط — نام/تگ حذف می‌شود چون هویت نیست."""
    p = converters.parse_proxy(line)
    if not p:
        return None
    import copy as _copy
    cl = converters._to_clash_proxy(_copy.deepcopy(p))
    sb = converters._to_singbox_outbound(_copy.deepcopy(p))
    if cl:
        cl.pop("name", None)
    if sb:
        sb.pop("tag", None)
    return json.dumps([cl, sb], sort_keys=True, default=str)


def _k_pair(a: str, b: str, want_same: bool, why: str) -> None:
    """کلید و خروجی باید **هم‌داستان** باشند؛ ناهم‌داستانی خودش نقص است."""
    ke = core.dedup_key(a) == core.dedup_key(b)
    oe = _k_emit(a) == _k_emit(b)
    assert oe == want_same, (
        f"فرضِ تست دربارهٔ خروجی غلط است ({why}): "
        f"خروجی {'یکسان' if oe else 'متفاوت'} شد")
    assert ke == want_same, (
        f"{why}: خروجی {'یکسان' if oe else 'متفاوت'} است ولی کلید "
        f"{'یکی' if ke else 'دوتا'} شد\n  A={core.dedup_key(a)!r}\n  B={core.dedup_key(b)!r}")


# ── K-A: رمزنگاریِ vmess (`scy`) ─────────────────────────────────────────────

def test_zz_k_vmess_scy_is_identity():
    """`scy` به `cipher` (clash) و `security` (sing-box) می‌رسد."""
    _k_pair(_k_vm(scy="none"), _k_vm(scy="auto"), False, "scy=none در برابر auto")
    _k_pair(_k_vm(scy="zero"), _k_vm(scy="auto"), False, "scy=zero در برابر auto")


def test_zz_k_vmess_scy_absent_equals_auto():
    """`converters.py:551` غایب را `auto` می‌کند، پس کلید هم باید یکی کند."""
    _k_pair(_k_vm(), _k_vm(scy="auto"), True, "scy غایب در برابر auto")


def test_zz_k_vmess_scy_case_preserved_like_the_product():
    """★ بازنویسی‌شده در حادثهٔ ۲۰۲۶-۰۹-۰۷.

    فرضِ پیشینِ این تست «مبدّل مقدار را حرف‌به‌حرف امیت می‌کند» بود و
    `scy=AUTO` را جدا از `auto` می‌شمرد. آن فرض دیگر درست نیست: مبدّل حالا
    `scy` را از whitelistِ `VMESS_SECURITY` عبور می‌دهد، چون یک مقدارِ
    نامعتبر (نمونهٔ واقعی: رشتهٔ «null») کلِ فایل را در **هر دو** کلاینت
    می‌سوزاند و چهار سطل را سرخ می‌کند.

    ناوردایِ حقیقی — که هم پیش و هم پس از وصله برقرار است — این است که
    کلید و خروجی **هم‌داستان** بمانند. پس اکنون `AUTO` و `auto` خروجیِ
    یکسان می‌دهند، و کلید هم باید یکی شود.
    """
    _k_pair(_k_vm(scy="AUTO"), _k_vm(scy="auto"), True, "scy=AUTO در برابر auto")
    _k_pair(_k_vm(scy="Auto"), _k_vm(scy="auto"), True, "scy=Auto در برابر auto")
    # مقدارِ زباله هم به `auto` می‌رسد — همان نودی که مخزن را قفل کرد.
    _k_pair(_k_vm(scy="null"), _k_vm(scy="auto"), True, "scy=null در برابر auto")
    # ولی مقادیرِ **معتبر و متفاوت** هنوز باید بشکافند.
    _k_pair(_k_vm(scy="none"), _k_vm(scy="auto"), False, "scy=none در برابر auto")


def test_zz_k_vmess_security_whitelist_matches_both_clients() -> None:
    """`VMESS_SECURITY` دقیقاً تقاطعِ چیزی است که دو کلاینت می‌پذیرند.

    مقادیر با اجرای واقعیِ باینری‌های pinشدهٔ CI استخراج شده‌اند. این تست
    مجموعه را **قفل** می‌کند تا کسی بعداً مقداری اضافه/کم نکند بی‌آنکه
    دوباره با کلاینتِ واقعی بسنجد.
    """
    assert converters.VMESS_SECURITY == frozenset({
        "auto", "none", "zero", "aes-128-cfb", "aes-128-gcm",
        "chacha20-poly1305",
    }), sorted(converters.VMESS_SECURITY)
    # رشتهٔ تهی عمداً بیرون است: sing-box می‌پذیرد ولی mihomo رد می‌کند.
    assert "" not in converters.VMESS_SECURITY
    # گونه‌های بزرگ‌نویس عمداً بیرون‌اند: mihomo می‌پذیرد ولی sing-box نه.
    assert "AUTO" not in converters.VMESS_SECURITY


def test_zz_k_vmess_security_sanitizer_is_total_and_safe() -> None:
    """هیچ ورودی‌ای — هرچقدر زباله — نمی‌تواند مقدارِ نامعتبر بیرون بدهد."""
    JUNK = ["null", "NULL", "None", "undefined", "", "   ", None, 0, [], {},
            "aes-256-gcm", "chacha20-ietf-poly1305", "rc4-md5", "http", "tls",
            "AUTO", "Auto", " auto ", "ZERO", "AES-128-GCM", "\n", "\t auto"]
    for j in JUNK:
        got = converters._sanitize_vmess_security(j)
        assert got in converters.VMESS_SECURITY, (j, got)
    # مقادیرِ معتبر باید **دست‌نخورده** بمانند (با نرمال‌سازیِ حروف/فاصله).
    for ok in sorted(converters.VMESS_SECURITY):
        assert converters._sanitize_vmess_security(ok) == ok
        assert converters._sanitize_vmess_security(ok.upper()) == ok
        assert converters._sanitize_vmess_security(f"  {ok}  ") == ok


def test_zz_k_vmess_security_mirror_never_diverges() -> None:
    """`core._VMESS_SECURITY` باید آینهٔ دقیقِ `converters.VMESS_SECURITY` باشد.

    `core` نمی‌تواند `converters` را import کند (وارونگیِ وابستگی)، پس
    مجموعه تکرار شده است. این تست تنها چیزی است که مانعِ واگراییِ خاموشِ
    آن دو می‌شود — واگرایی یعنی کلید و خروجی از هم می‌پاشند.
    """
    assert core._VMESS_SECURITY == converters.VMESS_SECURITY, (
        sorted(core._VMESS_SECURITY), sorted(converters.VMESS_SECURITY))
    # ★ این فهرست با mutation testing ساخته شد، نه با حدس. جهشی که فقط
    # `.lower()` را از آینهٔ `core` برمی‌داشت **زنده ماند**، چون فهرستِ اولیه
    # تنها مقادیرِ زبالهٔ بزرگ‌نویس (`AUTO`) را می‌آزمود — و آن‌ها در هر دو
    # پیاده‌سازی به `auto` می‌رسند، پس واگرایی را پنهان می‌کردند. تنها جایی
    # که نبودِ `.lower()` خود را نشان می‌دهد، مقادیرِ **معتبرِ** بزرگ‌نویس‌اند
    # (`ZERO`, `NONE`, `AES-128-GCM`) که باید به همان مقدارِ معتبر برسند.
    probes: list = ["null", "AUTO", "", "zero", " auto ", "aes-256-gcm", None,
                    "undefined", "  ", 0, [], {}]
    probes += [v.upper() for v in sorted(converters.VMESS_SECURITY)]
    probes += [f" {v.title()} " for v in sorted(converters.VMESS_SECURITY)]
    for j in probes:
        assert core._vmess_security(j) == converters._sanitize_vmess_security(j), j


# ── K-B: `insecure` در hysteria2/tuic ───────────────────────────────────────

def test_zz_k_insecure_is_identity_for_hysteria2_and_tuic():
    """`skip-cert-verify` (clash) و `tls.insecure` (sing-box) امیت می‌شوند."""
    for base in (_K_HY2, _K_TUIC):
        _k_pair(base + "&insecure=1", base + "&insecure=0", False,
                f"insecure=1/0 در {base.split(':')[0]}")
        _k_pair(base + "&insecure=1", base, False,
                f"insecure=1 در برابر غایب در {base.split(':')[0]}")


def test_zz_k_insecure_absent_equals_false():
    """غایب و هر مقدارِ نادرست ⇒ همان خروجی، پس همان کلید."""
    for base in (_K_HY2, _K_TUIC):
        for falsy in ("0", "false", "no", "off", ""):
            _k_pair(base + f"&insecure={falsy}", base, True,
                    f"insecure={falsy!r} باید با غایب یکی باشد")


def test_zz_k_insecure_truthy_spellings_fold():
    """`_truthy` مبدّل (`converters.py:507`) دقیقاً همین چهار مقدار را می‌پذیرد."""
    keys = {core.dedup_key(_K_HY2 + f"&insecure={v}")
            for v in ("1", "true", "yes", "on", "TRUE", " 1 ")}
    assert len(keys) == 1, f"نگارش‌های هم‌معنا جدا افتادند: {keys}"
    # نگارشِ حرف‌به‌حرفِ کلیدها — `converters.py:691`/`:727` دقیقاً همین‌ها را می‌خواند
    for alt in ("allowInsecure", "allow_insecure"):
        assert core.dedup_key(_K_HY2 + f"&{alt}=1") == \
            core.dedup_key(_K_HY2 + "&insecure=1"), f"{alt} نادیده گرفته شد"


def test_zz_k_insecure_has_no_weight_where_it_is_never_emitted():
    """در vless/trojan هیچ‌کدام از دو مبدّل آن را نمی‌نویسد ⇒ نباید بشکافد.

    نسخهٔ بی‌دامنهٔ این قاعده سنجیده شد: **۷۶ افرازِ کاذب**.
    """
    for base in (_K_VLESS, _K_TROJAN):
        _k_pair(base + "&insecure=1", base, True,
                f"insecure در {base.split(':')[0]} نارساست")


# ── K-D: نامِ سرورِ مؤثر (`sni or host`) ────────────────────────────────────

def test_zz_k_vmess_sni_reaches_output_without_tls():
    """`converters.py:854-855` `servername` را **بی‌قید** امیت می‌کند.

    پس در `net=tcp` و `net=grpc` — که هیچ هدرِ Host هم ندارند — باز هم
    تفاوت به خروجی می‌رسد. این نقص **نهفته** بود: در پیکرهٔ آن روز جفتش
    نبود، ولی جهتش «حذفِ خاموش» است.
    """
    for net in ("tcp", "grpc", "ws", "httpupgrade", "h2"):
        _k_pair(_k_vm(net=net, sni="front.example.com"), _k_vm(net=net),
                False, f"sni در net={net}")


def test_zz_k_vmess_sni_falls_back_to_host_like_the_product():
    """`sni or host` — بی این fallback ۳ افرازِ کاذبِ سنجیده‌شده می‌ساخت."""
    for net in ("ws", "tcp", "grpc"):
        _k_pair(_k_vm(net=net, host="h.example.com", sni="h.example.com"),
                _k_vm(net=net, host="h.example.com"), True,
                f"sni==host در net={net} باید یکی شود")


def test_zz_k_vmess_host_dominant_sni_still_splits():
    """`host` هست ولی `sni` متفاوت ⇒ `servername` دو مقدارِ متفاوت."""
    _k_pair(_k_vm(host="h.example.com", sni="front.example.com"),
            _k_vm(host="h.example.com"), False, "host + sniِ متفاوت")


def test_zz_k_vmess_two_different_snis_split():
    _k_pair(_k_vm(sni="a.example.com"), _k_vm(sni="b.example.com"), False,
            "دو sniِ متفاوت")


def test_zz_k_vmess_garbage_sni_does_not_split():
    """`_clean_sni` زباله را دور می‌ریزد، پس کلید هم نباید رویش بشکافد."""
    _k_pair(_k_vm(sni="t.me/x"), _k_vm(), True, "sniِ زباله در برابر غایب")
    _k_pair(_k_vm(sni="t.me/x"), _k_vm(sni="https%3A%2F%2Ft.me%2Fone"), True,
            "دو زبالهٔ متفاوت، هر دو حذف‌شده")


def test_zz_k_srv_component_is_vmess_scoped_and_present():
    """مؤلفه فقط در شاخهٔ vmess است — شاخهٔ عمومی سازوکارِ خودش را دارد."""
    assert "srv=" in core.dedup_key(_k_vm()), core.dedup_key(_k_vm())
    for other in (_K_VLESS, _K_TROJAN, _K_HY2, _K_TUIC):
        assert "srv=" not in core.dedup_key(other), other


def test_zz_k_srv_is_deterministic_and_never_empty_key():
    line = _k_vm(sni="front.example.com", net="grpc")
    keys = {core.dedup_key(line) for _ in range(5)}
    assert len(keys) == 1 and keys.pop() != "", "کلید ناپایدار یا تهی"


def test_zz_k_phase_hij_endpoint_marking_intact():
    """مسیرِ TLS دست‌نخورده: `ep=host~sni` و شکافتنِ دو میزبانِ متفاوت."""
    k = core.dedup_key(_k_vm(tls="tls", sni="front.example.com"))
    assert "~front.example.com" in k, k
    a = core.dedup_key(_k_vm(add="1.2.3.4", tls="tls", host="cdn.example.com"))
    b = core.dedup_key(_k_vm(add="5.6.7.8", tls="tls", host="cdn.example.com"))
    assert a != b, "دو میزبانِ واقعیِ متفاوت با fronting مشترک ادغام شدند"


def test_zz_k_key_and_product_never_disagree():
    """جمعِ همهٔ سناریوهای فاز K در یک جدول — کلید و خروجی هم‌داستان‌اند."""
    cases = [
        (_k_vm(), _k_vm(scy="auto"), True),
        # ★ ۲۰۲۶-۰۹-۰۷: پس از whitelist شدنِ `scy`، این دو خروجیِ یکسان
        # می‌دهند، پس باید یک کلید بگیرند.
        (_k_vm(scy="AUTO"), _k_vm(scy="auto"), True),
        (_k_vm(scy="null"), _k_vm(scy="auto"), True),
        (_k_vm(scy="none"), _k_vm(scy="auto"), False),
        (_k_vm(net="tcp", sni="f.example.com"), _k_vm(net="tcp"), False),
        (_k_vm(net="grpc", sni="f.example.com"), _k_vm(net="grpc"), False),
        (_k_vm(host="h.example.com", sni="h.example.com"),
         _k_vm(host="h.example.com"), True),
        (_k_vm(sni="t.me/x"), _k_vm(), True),
        (_K_HY2 + "&insecure=1", _K_HY2, False),
        (_K_VLESS + "&insecure=1", _K_VLESS, True),
    ]
    for a, b, same in cases:
        _k_pair(a, b, same, "جدولِ جمعیِ فاز K")


def _run_all() -> int:
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"  ✅ {name}")
        except AssertionError as e:
            failed += 1
            print(f"  ❌ {name}\n       {e}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"  💥 {name}\n       {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


# ⚠️⚠️ نقطهٔ ورود (`if __name__ == "__main__"`) عمداً در **انتهای مطلقِ فایل**
# است، نه اینجا. دلیلش یک دامِ واقعی است که در فاز C11 گرفتار شد: پایتون ماژول
# را از بالا به پایین اجرا می‌کند، پس اگر `sys.exit(_run_all())` اینجا بماند،
# هر آزمونی که **پایین‌ترش** اضافه شود هرگز تعریف نمی‌شود و `_run_all` (که با
# `globals()` کشف می‌کند) آن را نمی‌بیند. نتیجه: آزمون‌ها بی‌صدا کدِ مرده
# می‌شوند و شمارشِ «۲۴۷/۲۴۷ پاس» سبز می‌ماند در حالی که ۱۷ آزمونِ تازه اصلاً
# اجرا نشده‌اند. اگر بلوکِ فازِ جدیدی افزودی، آن را **پیش از** بلوکِ انتهایی
# بگذار یا (بهتر) فقط به انتهای فایل اضافه کن و بلوکِ ورود را پایین‌تر ببر.


# ══════════════════════════════════════════════════════════════════════════════
# فاز C11 — ShadowsocksR: انتشارِ **نامتقارن** (Clash آری، sing-box نه)
# ══════════════════════════════════════════════════════════════════════════════
# پیش از این فاز، ۲۸ کانفیگِ ssr در `all/configs.txt` بودند و هیچ‌کدام به هیچ
# خروجی نمی‌رسیدند — نه چون خراب بودند، بلکه چون `parse_proxy` هیچ شاخه‌ای برای
# scheme «ssr» نداشت و خاموشانه به `return None` می‌رسید. سنجشِ فاز C11 نشان داد
# ۲۸/۲۸ ساختاراً سالم‌اند و mihomo 1.19.29 صددرصدشان را می‌پذیرد، ولی sing-box
# از ۱.۶.۰ ssr را حذف کرده و یک outbound از این نوع **کلِ** سند را رد می‌کند.
#
# پس تصمیمِ سنجیده این است: ssr فقط به Clash برود. تست‌های زیر همان تصمیم را
# قفل می‌کنند تا هیچ‌کس در آینده نه آن را خاموشانه بشکند و نه «تعمیر»ش کند.


def _c11_b64(s: str, *, pad: bool = False, urlsafe: bool = True) -> str:
    raw = s.encode("utf-8")
    e = (base64.urlsafe_b64encode(raw) if urlsafe
         else base64.b64encode(raw)).decode()
    return e if pad else e.rstrip("=")


def _c11_ssr(host: str = "node.example.com", port=8388, proto: str = "origin",
             method: str = "aes-256-cfb", obfs: str = "plain",
             pwd: str = "pw123", obfsparam=None, protoparam=None, remarks=None,
             main_override=None, body_override=None,
             urlsafe: bool = False, pad: bool = True, frag=None) -> str:
    """یک ssr:// ساختگی می‌سازد؛ هر جزء قابلِ خراب‌کردن است."""
    if body_override is not None:
        body = body_override
    else:
        pwd_b64 = _c11_b64(pwd) if pwd != "" else ""
        main = (main_override if main_override is not None
                else f"{host}:{port}:{proto}:{method}:{obfs}:{pwd_b64}")
        qs = []
        if obfsparam is not None:
            qs.append("obfsparam=" + _c11_b64(obfsparam))
        if protoparam is not None:
            qs.append("protoparam=" + _c11_b64(protoparam))
        if remarks is not None:
            qs.append("remarks=" + _c11_b64(remarks))
        body = main + ("/?" + "&".join(qs) if qs else "")
    enc = (base64.urlsafe_b64encode(body.encode("utf-8")) if urlsafe
           else base64.b64encode(body.encode("utf-8"))).decode()
    if not pad:
        enc = enc.rstrip("=")
    return "ssr://" + enc + (("#" + frag) if frag is not None else "")


def _c11_clash(lines):
    doc = yaml.safe_load(converters.build_clash_yaml(lines))
    return doc.get("proxies") or [], doc


def test_zz_c11_ssr_allowlists_are_exactly_the_mihomo_registry():
    """
    allowlistها باید **عیناً** رجیستریِ mihomo v1.19.29 باشند — نه بیشتر، نه کمتر.

    منبع (کلمه‌به‌کلمه از سورس، نه مستندات):
      transport/shadowsocks/core/cipher.go → streamList (+ مسیرِ none→dummy)
      transport/ssr/obfs/*.go              → ۶ register() درونِ init()
      transport/ssr/protocol/*.go          → ۶ register() درونِ init()
    یک مقدارِ اضافه یعنی کانفیگی منتشر می‌شود که mihomo کلِ فایل را برایش رد
    می‌کند؛ یک مقدارِ کم یعنی کانفیگِ سالم خاموشانه گم می‌شود.
    """
    assert converters.SSR_CIPHERS == frozenset({
        "rc4-md5",
        "aes-128-ctr", "aes-192-ctr", "aes-256-ctr",
        "aes-128-cfb", "aes-192-cfb", "aes-256-cfb",
        "chacha20", "chacha20-ietf", "xchacha20",
        "none", "dummy",
    }), sorted(converters.SSR_CIPHERS)
    assert converters.SSR_OBFS == frozenset({
        "plain", "http_simple", "http_post", "random_head",
        "tls1.2_ticket_auth", "tls1.2_ticket_fastauth",
    }), sorted(converters.SSR_OBFS)
    assert converters.SSR_PROTOCOLS == frozenset({
        "origin", "auth_sha1_v4", "auth_aes128_md5", "auth_aes128_sha1",
        "auth_chain_a", "auth_chain_b",
    }), sorted(converters.SSR_PROTOCOLS)


def test_zz_c11_ssr_aead_ciphers_are_rejected_even_though_ss_allows_them():
    """
    ⚠️ تفاوتِ حیاتی با shadowsocks: `NewShadowSocksR` پس از `PickCipher` یک
    type-assertion به `*core.StreamCipher` می‌زند
    (adapter/outbound/shadowsocksr.go:132) و رمزِ AEAD را رد می‌کند. پس
    بازاستفاده از `SS_CIPHERS` برای ssr یک دامِ خاموش است.
    """
    aead = ["aes-128-gcm", "aes-256-gcm", "chacha20-ietf-poly1305",
            "xchacha20-ietf-poly1305", "2022-blake3-aes-256-gcm"]
    for m in aead:
        assert m in converters.SS_CIPHERS, f"پیش‌فرضِ تست غلط شد: {m}"
        assert m not in converters.SSR_CIPHERS, m
        assert converters.parse_proxy(_c11_ssr(method=m)) is None, m
    for m in sorted(converters.SSR_CIPHERS):
        p = converters.parse_proxy(_c11_ssr(method=m))
        assert isinstance(p, dict) and p["cipher"] == m, m


def test_zz_c11_ssr_parses_with_and_without_query():
    p = converters.parse_proxy(_c11_ssr(obfsparam="cdn.example.org",
                                        protoparam="64", remarks="X"))
    assert p and p["type"] == "shadowsocksr"
    assert p["server"] == "node.example.com" and p["port"] == 8388
    assert p["cipher"] == "aes-256-cfb" and p["password"] == "pw123"
    assert p["obfs"] == "plain" and p["protocol"] == "origin"
    assert p["obfs_param"] == "cdn.example.org" and p["protocol_param"] == "64"
    q = converters.parse_proxy(_c11_ssr())
    assert q and q["obfs_param"] == "" and q["protocol_param"] == ""


def test_zz_c11_ssr_rejects_malformed_body():
    """بدنهٔ ناقص/زباله باید `None` بدهد — نه استثنا، نه کانفیگِ نیم‌بند."""
    bad = [
        _c11_ssr(main_override="h.example.com:8388:origin:aes-256-cfb:plain"),
        _c11_ssr(main_override="h.example.com:8388:origin:aes-256-cfb:plain:"
                               + _c11_b64("pw") + ":extra"),
        _c11_ssr(main_override="onlyhost"),
        "ssr://!!!!not-base64!!!!",
        "ssr://" + base64.b64encode(b"\xff\xfe\xfd\xfc").decode(),
        "ssr://",
        "ssr://=====",
    ]
    for ln in bad:
        assert converters.parse_proxy(ln) is None, ln[:70]


def test_zz_c11_ssr_port_and_password_gates():
    """
    پورتِ ۰ و غیرعددی در خودِ پارسر می‌افتند؛ بازهٔ پورت عمداً اینجا تکرار
    نشده و صاحبِ آن قاعده `filters.is_invalid_port` است.
    """
    assert converters.parse_proxy(_c11_ssr(port=0)) is None
    assert converters.parse_proxy(_c11_ssr(port="abc")) is None
    ln = _c11_ssr(port=70000)
    assert converters.parse_proxy(ln)["port"] == 70000
    assert filters.classify(ln)[1] == filters.REASON_INVALID_PORT
    assert converters.parse_proxy(_c11_ssr(pwd="")) is None
    assert converters.parse_proxy(_c11_ssr(main_override=(
        "h.example.com:8388:origin:aes-256-cfb:plain:"))) is None


def test_zz_c11_ssr_rejects_values_outside_registry():
    """مقدارِ بیرونِ رجیستری در mihomo کلِ فایل را می‌سوزاند، پس drop می‌شود."""
    for o in ("tls1.2_ticket_fastauth2", "obfs_none", "tls1.3_ticket_auth", ""):
        assert converters.parse_proxy(_c11_ssr(obfs=o)) is None, o
    for pr in ("auth_chain_c", "auth_chain_f", "auth_aes128_sha256", ""):
        assert converters.parse_proxy(_c11_ssr(proto=pr)) is None, pr
    for o in sorted(converters.SSR_OBFS):
        assert converters.parse_proxy(_c11_ssr(obfs=o)), o
    for pr in sorted(converters.SSR_PROTOCOLS):
        assert converters.parse_proxy(_c11_ssr(proto=pr)), pr


def test_zz_c11_ssr_case_is_normalised_like_mihomo_needs():
    """
    `PickObfs`/`PickProtocol` هیچ نرمال‌سازیِ حروف ندارند و همهٔ نام‌های ثبت‌شده
    کوچک‌نویس‌اند؛ `option.Cipher == "none"` هم مقایسه‌ای حساس‌به‌حروف است. پس
    خروجی **باید** کوچک‌نویس باشد وگرنه mihomo خطا می‌دهد.
    """
    p = converters.parse_proxy(_c11_ssr(method="AES-256-CFB", obfs="PLAIN",
                                       proto="ORIGIN"))
    assert p and p["cipher"] == "aes-256-cfb"
    assert p["obfs"] == "plain" and p["protocol"] == "origin"
    n = converters.parse_proxy(_c11_ssr(method="NONE"))
    assert n and n["cipher"] == "none"


def test_zz_c11_ssr_server_gates_are_recorded_not_silent():
    for host, reason in (("127.0.0.1", "unroutable_server"),
                         ("0.0.0.0", "unroutable_server"),
                         ("localbox", "invalid_server")):
        ln = _c11_ssr(host=host)
        assert isinstance(converters.parse_proxy(ln), dict), host
        nodes, _ = _c11_clash([ln])
        st = converters.drop_stats().get("clash", {})
        assert not nodes, host
        assert st["by_reason"].get(reason) == 1, (host, st)
        assert st["by_protocol"].get("shadowsocksr") == 1, (host, st)


def test_zz_c11_ssr_accepts_base64url_and_missing_padding():
    """
    لینکِ واقعیِ ssr غالباً base64url و بی‌padding است. «_» از نویسهٔ «?»ِ
    اجباریِ بخشِ «/?» زاده می‌شود؛ «-» در بدنهٔ ASCII تنها از «>»/«~» ممکن است
    که در لینکِ مطابقِ مشخصه رخ نمی‌دهد، پس در سطحِ رمزگشا آزموده می‌شود.
    """
    line_us = None
    for L in range(0, 60):
        cand = _c11_ssr(host="h" + "x" * L + ".example.com", remarks="R",
                        urlsafe=True, pad=False)
        if "_" in cand[len("ssr://"):]:
            line_us = cand
            break
    assert line_us, "نتوانستم «_» را در بدنه تراز کنم"
    body = line_us[len("ssr://"):]
    assert "=" not in body
    raw = base64.urlsafe_b64decode(
        body + "=" * ((4 - len(body) % 4) % 4)).decode()
    line_std = "ssr://" + base64.b64encode(raw.encode()).decode()
    assert converters.parse_proxy(line_us) == converters.parse_proxy(line_std)
    both = base64.urlsafe_b64encode("🇯🇵?~".encode()).decode()
    assert "-" in both and "_" in both, both
    assert converters._ub64_text(both) == "🇯🇵?~"
    assert converters._ub64_text(both.rstrip("=")) == "🇯🇵?~"
    assert converters._ub64_text("YWJj") == "abc"
    assert converters._ub64_text("YWJj=") == "abc"
    assert converters._ub64_text("") is None
    assert converters._ub64_text("", allow_empty=True) == ""


def test_zz_c11_ssr_different_password_never_merges():
    """دو ssr با گذرواژهٔ متفاوت دو نودِ **مستقل**اند.

    از بازنگریِ ۲۰۲۶-۰۸-۰۲ (سازگاریِ Hiddify) ssr دیگر به clash.yaml نمی‌رود،
    پس این ویژگی جایی سنجیده می‌شود که هنوز هست: کلیدِ یکتاییِ خطِ متنی (که
    `configs.txt` و `protocols/shadowsocksr.txt` بر پایهٔ آن ساخته می‌شوند) و
    شمارشِ مستقلِ افت‌ها.
    """
    a = _c11_ssr(host="dup.example.com", port=9001, pwd="AAA")
    b = _c11_ssr(host="dup.example.com", port=9001, pwd="BBB")
    assert core.dedup_key(a) != core.dedup_key(b)
    pa, pb = converters.parse_proxy(a), converters.parse_proxy(b)
    assert pa and pb and pa["password"] != pb["password"]
    nodes, _ = _c11_clash([a, b])
    assert nodes == []
    st = converters.drop_stats().get("clash", {})
    assert st["by_reason"].get("not_expressible") == 2, st
    assert st["by_protocol"].get("shadowsocksr") == 2, st


def test_zz_c11_ssr_name_comes_from_fragment_then_brand_fallback():
    tag = "Japan 🇯🇵 | @Raydikalx | ABC123"
    assert converters.parse_proxy(
        _c11_ssr(remarks="inner-ignored", frag=tag))["name"] == tag
    assert converters.parse_proxy(_c11_ssr())["name"] == \
        converters._branded_fallback("ssr")


def test_zz_c11_ssr_is_not_expressible_in_clash_but_stays_fully_parsed():
    """
    🔒 قفلِ سیاستِ ۲۰۲۶-۰۸-۰۲: ssr **نباید** در clash.yaml بیاید.

    علت با اجرای هستهٔ رسمیِ Hiddify v4.1.0 ثابت شد: `clash2singbox` سطرِ
    `"ssr": "shadowsocksr"` را در `typeMap` کامنت کرده و برای نوعِ
    پشتیبانی‌نشده خطا **انباشته** می‌کند، و `hiddify-core/v2/config/parser.go`
    هر خطای این تبدیل را کشنده می‌گیرد ⇒ یک نودِ ssr کلِ فایل را می‌سوزاند.

    ولی خودِ تجزیه باید **کامل** بماند: لینکِ ssr همچنان در `configs.txt` و
    `protocols/shadowsocksr.txt` منتشر می‌شود و mihomo آن را مستقیم می‌فهمد
    (`common/convert/converter.go`, `case "ssr":`). پس همان میدان‌هایی که
    `ShadowSocksROption` الزامی می‌داند باید از تجزیه بیرون بیایند.
    """
    ln = _c11_ssr(obfsparam="cdn.example.org", protoparam="64", frag="N1")
    p = converters.parse_proxy(ln)
    assert p and p["type"] == "shadowsocksr"
    for k in ("name", "server", "port", "password", "cipher", "obfs",
              "protocol"):
        assert p.get(k) not in (None, ""), (k, p)
    assert p["obfs_param"] == "cdn.example.org"
    assert p["protocol_param"] == "64"
    # …ولی به clash نمی‌رسد، و این افت **ثبت** می‌شود نه خاموش.
    assert converters._to_clash_proxy(p) is None
    nodes, _ = _c11_clash([ln])
    assert nodes == []
    st = converters.drop_stats().get("clash", {})
    assert st["by_reason"].get("not_expressible") == 1, st
    assert st["by_protocol"].get("shadowsocksr") == 1, st


def test_zz_c11_ssr_optional_params_are_omitted_not_emptied():
    """پارامترِ اختیاریِ تهی باید **غایب** باشد، نه رشتهٔ تهی.

    پس از بازنگریِ ۲۰۲۶-۰۸-۰۲ ssr به clash نمی‌رود، پس این تمایز آنجا سنجیده
    می‌شود که هنوز معنا دارد: خروجیِ `parse_proxy`. اهمیتش پابرجاست، چون
    mihomo همین پارامترها را از خودِ لینکِ `ssr://` می‌خواند و رشتهٔ تهی در
    obfsهایی مثلِ `http_simple` رفتارِ متفاوت می‌سازد.
    """
    cases = {
        "absent": (_c11_ssr(), False, False),
        "empty": (_c11_ssr(obfsparam="", protoparam=""), False, False),
        "obfs_only": (_c11_ssr(obfsparam="h.example.net"), True, False),
        "proto_only": (_c11_ssr(protoparam="32"), False, True),
        "bad_b64": (_c11_ssr(body_override=(
            "h.example.com:8388:origin:aes-256-cfb:plain:"
            + _c11_b64("pw") + "/?obfsparam=!!!!&protoparam=!!!!")),
            False, False),
    }
    for label, (ln, want_o, want_p) in cases.items():
        p = converters.parse_proxy(ln)
        assert p and p["type"] == "shadowsocksr", label
        assert bool(p.get("obfs_param")) is want_o, (label, p)
        assert bool(p.get("protocol_param")) is want_p, (label, p)
        # و در هیچ حالتی به clash نمی‌رسد.
        assert converters._to_clash_proxy(p) is None, label


def test_zz_c11_ssr_must_never_appear_in_singbox():
    """
    🔒 مهم‌ترین تستِ این فاز. sing-box از ۱.۶.۰ ssr را حذف کرده و
    `include/registry.go` یک stub ثبت می‌کند که خطای «ShadowsocksR is
    deprecated and removed in sing-box 1.6.0» می‌دهد و **کلِ سند** را رد
    می‌کند. اگر روزی کسی این را «تعمیر» کند، هزاران پروکسیِ سالمِ دیگر هم با
    آن نابود می‌شوند — این تست همان لحظه می‌شکند.
    """
    ln = _c11_ssr(frag="N")
    p = converters.parse_proxy(ln)
    assert p and p["type"] == "shadowsocksr"
    assert converters._to_singbox_outbound(p) is None
    # از ۲۰۲۶-۰۸-۰۲ همین حکم برای clash هم برقرار است — به همان دلیلِ ریشه‌ای
    # (تبدیل‌کنندهٔ Hiddify نوعِ ssr را نمی‌شناسد و خطایش کشنده است).
    assert converters._to_clash_proxy(p) is None
    doc = json.loads(converters.build_singbox_json([ln]))
    assert doc["outbounds"] == [{"type": "direct", "tag": "direct"}], doc
    st = converters.drop_stats().get("singbox", {})
    assert st["by_reason"].get("not_expressible") == 1, st
    assert st["by_protocol"].get("shadowsocksr") == 1, st


def test_zz_c11_ssr_mixed_input_keeps_neighbours_intact():
    """ssr نباید هیچ همسایه‌ای را بیندازد — نه در singbox، نه در clash.

    این دقیقاً همان نقصی است که در دنیای واقعی رخ داد: ۲۸ نودِ ssr باعث شدند
    `clash.yaml` دسته‌های all/heavy/light برای Hiddify کاملاً بی‌مصرف شود
    (۲۲٬۱۹۱ نودِ سالم گروگانِ ۲۸ نود). حالا ssr می‌افتد و همسایه‌ها می‌مانند.
    """
    ss = ("ss://" + base64.urlsafe_b64encode(
        b"aes-256-gcm:pw@ss.example.com:8388").decode().rstrip("=") + "#SS")
    lines = [ss, _c11_ssr(frag="R1"), ss.replace("ss.example", "ss2.example"),
             _c11_ssr(host="n2.example.com", frag="R2")]
    nodes, _ = _c11_clash(lines)
    doc = json.loads(converters.build_singbox_json(lines))
    kinds = [o["type"] for o in doc["outbounds"]]
    assert sorted(n["type"] for n in nodes) == ["ss", "ss"], nodes
    assert kinds.count("shadowsocks") == 2, kinds
    assert "shadowsocksr" not in kinds and "ssr" not in kinds, kinds


def test_zz_c11_group_name_collision_gets_suffix():
    """برخوردِ نامِ نود با نامِ گروه باید پسوند بگیرد.

    این منطق **عمومی** است و به ssr ربطی ندارد؛ چون ssr دیگر نودِ clash تولید
    نمی‌کند (بازنگریِ ۲۰۲۶-۰۸-۰۲)، همان قاعده با یک پروتکلِ بیان‌شدنی سنجیده
    می‌شود تا پوشش از دست نرود.
    """
    ss = ("ss://" + base64.urlsafe_b64encode(
        b"aes-256-gcm:pw@ss.example.com:8388").decode().rstrip("=")
        + "#" + converters.GROUP_MAIN)
    nodes, doc = _c11_clash([ss])
    assert nodes[0]["name"] == f"{converters.GROUP_MAIN} #1", nodes
    assert converters.GROUP_MAIN in [g["name"] for g in doc["proxy-groups"]]
    # و ssr اصلاً نودی نمی‌سازد که بخواهد با نامِ گروه برخورد کند.
    ssr_nodes, _ = _c11_clash([_c11_ssr(frag=converters.GROUP_MAIN)])
    assert ssr_nodes == []


def test_zz_c11_ssr_build_is_deterministic():
    lines = [_c11_ssr(host=f"n{i}.example.com", port=9000 + i, pwd=f"p{i}",
                      frag=f"N{i}") for i in range(6)]
    y = {converters.build_clash_yaml(lines) for _ in range(3)}
    j = {converters.build_singbox_json(lines) for _ in range(3)}
    assert len(y) == 1 and len(j) == 1


def test_zz_c11_ssr_empty_decoded_password_is_rejected():
    """گذرواژه‌ای که **رمزگشایی‌اش** تهی می‌شود هم باید بیفتد، نه فقط میدانِ تهی.

    ★ این آزمون از دلِ آزمونِ جهش (C11‑9) بیرون آمد: جهشِ
    `M09a_password_gate_disabled` (خاموش‌کردنِ `if not password` در
    `_sanitize_ssr`) **زنده مانده بود**، چون آزمونِ پیشین فقط میدانِ خالیِ
    `pwd_b64=""` را می‌سنجید و آن را لایهٔ بالاتر (`_ub64_text` → `None`)
    می‌گرفت. ورودیِ متمایزکننده این است: `pwd_b64` **ناتهی** ولی حاصلِ
    رمزگشایی تهی — مثلِ رشتهٔ فقط‌padding «====» که `b""` می‌دهد. در آن حالت
    تنها همین دروازه جلویش را می‌گیرد؛ بی‌آن، یک نودِ ssr با
    `password: ""` منتشر می‌شد که در mihomo میدانی الزامی است.
    """
    for pw_field in ("====", "==", "="):
        ln = _c11_ssr(main_override=(
            f"h.example.com:8388:origin:aes-256-cfb:plain:{pw_field}"))
        assert converters._ub64_text(pw_field) == "", pw_field
        assert converters.parse_proxy(ln) is None, pw_field
    # کنترلِ متقابل: گذرواژهٔ واقعیِ یک‌بایتی باید بپذیرد، یعنی دروازه
    # «هر چیزِ کوتاه» را نمی‌کشد، فقط «تهی» را.
    ok = converters.parse_proxy(_c11_ssr(pwd="x"))
    assert ok and ok["password"] == "x"


def test_zz_c11_ssr_password_with_invalid_utf8_is_dropped_not_mangled():
    """بایت‌های نامعتبرِ UTF-8 در گذرواژه ⇒ کانفیگ بیفتد، نه اینکه مثله شود.

    ★ این آزمون هم از آزمونِ جهش بیرون آمد: جهشِ
    `M12d_utf8_decode_made_lenient` (افزودنِ `errors="ignore"` به
    `_ub64_text`) **زنده مانده بود**. خطرش دقیقاً همان چیزی است که در سرِ
    `_ub64_text` مستند شده: با رمزگشاییِ سهل‌گیر، گذرواژهٔ `b"pw\\xff"` به
    `"pw"` بدل می‌شود و کانفیگی منتشر می‌شود که «معتبر به‌نظر می‌رسد ولی
    هرگز وصل نمی‌شود» — بدترین حالت برای کاربر، چون نه در health.json دیده
    می‌شود و نه کاربر می‌فهمد چرا کار نمی‌کند.

    (سنجشِ پیکرهٔ واقعی: ۲۸/۲۸ خطِ ssr با رمزگشاییِ سخت سالم‌اند و همه ASCII،
    پس این سخت‌گیری امروز هیچ کانفیگی را قربانی نمی‌کند.)
    """
    bad_pw = base64.b64encode(b"pw\xff").decode()
    # پیش‌فرضِ آزمون: با رمزگشاییِ سهل‌گیر این بایت‌ها **بی‌صدا** «pw» می‌شدند.
    assert base64.b64decode(bad_pw).decode("utf-8", errors="ignore") == "pw"
    ln = _c11_ssr(main_override=(
        f"h.example.com:8388:origin:aes-256-cfb:plain:{bad_pw}"))
    assert converters._ub64_text(bad_pw) is None
    assert converters.parse_proxy(ln) is None
    # و در پارامترهای اختیاری هم نباید مثله شود: تهی می‌شود (پس در YAML
    # نوشته نمی‌شود) ولی خودِ کانفیگ نمی‌افتد.
    assert converters._ub64_text(bad_pw, allow_empty=True) is None
    good = converters.parse_proxy(_c11_ssr(obfsparam="cdn.example.org"))
    assert good and good["obfs_param"] == "cdn.example.org"




# ══════════════════════════════════════════════════════════════════════════════
# فاز C12 — ناوردای برندینگ روی **نامِ خروجیِ نهایی**
#
# نقصِ سنجیده‌شده: یک نود از ۹٬۷۰۶ نودِ منتشرشده، بی‌برند بیرون می‌آمد و کانالِ
# رقیب را تبلیغ می‌کرد. زنجیرهٔ علّی (هر چهار حلقه اندازه‌گیری شده):
#
#   ۱) بدنهٔ base64ِ vmess یک نویسهٔ بیرونِ الفبا دارد (در دادهٔ واقعی: backtick)
#   ۲) `core.decode_base64_text` **سخت‌گیر** است ⇒ None
#   ۳) `converters._b64_json` **سهل‌گیر** است ⇒ موفق
#   ۴) پس `brand_remark` به شاخهٔ عمومی می‌افتد و فقط `#…` را بازنویسی می‌کند؛
#      `ps`ِ درونی کهنه می‌ماند و مبدل همان را `name` می‌کرد.
#
# نتیجه: ناوردا روی یک سطح (`core.remark_of`) راستی‌آزمایی می‌شد و روی سطحِ
# دیگری (نامِ خروجی) نقض می‌شد — یعنی دروازهٔ E-6 مثبتِ کاذب می‌داد.
#
# دو لایهٔ رفع، و هر لایه تستِ خودش را دارد:
#   لایهٔ ۱ — اولویتِ fragment در شاخهٔ vmessِ `parse_proxy` (ریشه)
#   لایهٔ ۲ — `_enforce_brand` روی نامِ نهایی؛ **بازبرندزنی، نه حذفِ نود**
#
# سیاستِ مرجع: `core.py` خطوطِ ۳۲–۶۲ — «هر نودی که منتشر می‌شود … باید
# `BRAND_CHANNEL` را در ریمارک/**نام**/**تگِ** خود داشته باشد».
# ══════════════════════════════════════════════════════════════════════════════

_C12_HOST = "test-node.example.com"
_C12_PORT = 443
_C12_UUID = "eb78e1f0-d921-4ca9-a889-261fcc5a0547"

#: ریمارکِ رقیب — یک موردِ **واقعی**. کامنتِ `core.brand_remark` حادثهٔ
#: «📯1@oneclickvpnkeys» را ثبت کرده و نودِ واقعیِ C12 هم «@AZARBAYJAB1» بود.
_C12_FOREIGN = "📯1@oneclickvpnkeys"


def _c12_vmess(ps="", *, frag=None, broken=True, drop_ps=False,
               name_key=None):
    """
    یک `vmess://` می‌سازد که بدنه‌اش برای دیکودرِ **سخت‌گیر** خراب است ولی برای
    دیکودرِ **سهل‌گیر** سالم — یعنی بازتولیدِ دقیقِ کلاسِ نقصِ C12.

    `broken=False` حالتِ سالم را می‌دهد تا رگرسیونِ ۲٬۹۸۰ نودِ دیگر هم پوشش
    داده شود. عمداً هیچ‌چیز از `converters` یا `core` وارد نمی‌شود تا تست
    پیاده‌سازیِ زیرِ آزمون را بازگو نکند.
    """
    obj = {"v": "2", "ps": ps, "add": _C12_HOST, "port": str(_C12_PORT),
           "id": _C12_UUID, "aid": "0", "net": "tcp", "type": "none",
           "tls": "tls"}
    if drop_ps:
        obj.pop("ps")
    if name_key is not None:
        obj["name"] = name_key
    body = base64.b64encode(
        json.dumps(obj, separators=(",", ":")).encode("utf-8")).decode("ascii")
    if broken:
        # درجِ یک نویسهٔ بیرونِ الفبای base64 در میانهٔ بدنه. سنجیده شد که این
        # کار `_B64_BODY_RE` را رد می‌کند (⇒ None) ولی `b64decode(validate=False)`
        # نویسه را بی‌صدا می‌اندازد و JSON سالم درمی‌آید.
        body = body[:10] + "`" + body[10:]
    line = "vmess://" + body
    if frag is not None:
        line += "#" + frag
    return line


def _c12_freeze():
    """کشور را قفل می‌کند تا تست به DNS/GeoIP دست نزند."""
    core._HOST_COUNTRY_CACHE[f"{_C12_HOST}:{_C12_PORT}".lower()] = ("DE", "🇩🇪")
    core._HOST_COUNTRY_CACHE[_C12_HOST.lower()] = ("DE", "🇩🇪")


def _c12_clash_names(lines):
    """نام‌های نودِ clash — با تجزیه‌کنندهٔ رسمی، نه regex.

    درسِ مستندِ فاز E: یک regexِ ساده‌انگار `proxy-group` را `proxy` شمرد و دو
    «بی‌برندِ» کاذب ساخت. پس این‌جا YAML واقعاً تجزیه می‌شود.
    """
    doc = yaml.safe_load(converters.build_clash_yaml(lines))
    return [p["name"] for p in doc["proxies"]]


def _c12_singbox_tags(lines):
    """تگِ نودهای sing-box (بدونِ selector/urltest/direct که نود نیستند)."""
    sb = json.loads(converters.build_singbox_json(lines))
    return [o["tag"] for o in sb["outbounds"]
            if o["type"] not in ("selector", "urltest", "direct")]


def test_zz_c12_the_two_decoders_diverge_and_that_is_the_root_cause():
    """
    حلقه‌های ۱–۳ زنجیرهٔ علّی را **قفل** می‌کند.

    اگر روزی یکی از دو دیکودر عوض شود (سهل‌گیر شدنِ `core` یا سخت‌گیر شدنِ
    `converters`)، این تست می‌شکند و همان‌جا معلوم می‌شود که مبنای فاز C12
    تغییر کرده — نه اینکه بی‌صدا هزاران رکورد جابه‌جا شود.
    """
    body = _c12_vmess(ps=_C12_FOREIGN)[8:]
    assert "`" in body, "پیش‌فرضِ آزمون: بدنه باید نویسهٔ بیرونِ الفبا داشته باشد"

    # حلقهٔ ۲: سخت‌گیر ⇒ None
    assert core.decode_base64_text(body) is None, \
        "دیکودرِ سخت‌گیرِ core نباید بدنهٔ نامعتبر را بپذیرد"

    # حلقهٔ ۳: سهل‌گیر ⇒ موفق، با psِ بی‌برند
    obj = converters._b64_json(body)
    assert isinstance(obj, dict), "دیکودرِ سهل‌گیرِ converters باید موفق شود"
    assert obj.get("ps") == _C12_FOREIGN, f"psِ خوانده‌شده: {obj.get('ps')!r}"
    assert core.BRAND_CHANNEL not in obj["ps"], "psِ درونی باید بی‌برند باشد"

    # حالتِ سالم برای مقایسه: هر دو دیکودر موفق
    ok_body = _c12_vmess(ps="whatever", broken=False)[8:]
    assert core.decode_base64_text(ok_body) is not None
    assert converters._b64_json(ok_body) is not None


def test_zz_c12_the_gate_and_the_output_name_disagreed_before_the_fix():
    """
    حلقهٔ ۴ — همان «مثبتِ کاذب»ی که ادعای «برندینگ ۱۰۰٪» را بی‌اعتبار کرد.

    این تست *وجودِ* اختلافِ دو سطح را ثبت نمی‌کند تا آن را تثبیت کند؛ ثبت
    می‌کند که پس از رفع، سطحِ خروجی هم برنددار است در حالی که سطحِ خط از قبل
    برنددار بود. یعنی هر دو سطح باید موافق باشند.
    """
    _c12_freeze()
    branded = core.brand_remark(_c12_vmess(ps=_C12_FOREIGN))

    # سطحِ ۱ — خط: از قبل درست بود (دروازهٔ E-6 قبولش می‌کرد)
    assert core.is_branded(branded), "خطِ برندشده باید از دروازهٔ E-6 بگذرد"
    assert core.BRAND_CHANNEL in core.remark_of(branded)

    # سطحِ ۲ — نامِ خروجی: همین بود که نقض می‌شد
    p = converters.parse_proxy(branded)
    assert p is not None, "نودِ mutant باید تجزیه شود (حذف‌شدنی نیست)"
    assert core.BRAND_CHANNEL in p["name"], (
        f"نامِ خروجی بی‌برند ماند: {p['name']!r} — همان نقصِ C12")
    assert _C12_FOREIGN not in p["name"], (
        f"تبلیغِ کانالِ رقیب در نامِ خروجی: {p['name']!r}")


def test_zz_c12_mutant_vmess_is_branded_in_clash_and_singbox():
    """
    **اثباتِ تشخیص** (دروازهٔ G-4): این تست پیش از رفع می‌شکند.

    عمداً پیکرهٔ خصمانهٔ مشترک (`_e4_corpus`) گسترش داده **نشد**؛ دو دلیلِ
    سنجیده‌شده در `PHASE_C12_PLAN.md` §۵:
      • `test_..._adversarial_corpus` روی `len(corpus) == 56` تأکید دارد
      • خوانندهٔ مستقلِ آن تست (`_e4_remark_of`) سهل‌گیر است، پس mutant تستِ
        خروجیِ **متنی** را هم می‌شکست — و آن شکست تنها با تغییرِ
        `brand_remark` بسته می‌شد که خارج از دامنهٔ تأییدشدهٔ این فاز است.
    پس یک پیکرهٔ اختصاصی می‌سازیم که همان مسیر را می‌پیماید.
    """
    _c12_freeze()
    corpus = [
        _c12_vmess(ps=_C12_FOREIGN),                       # قلبِ نقص
        _c12_vmess(ps="🇮🇳TM (@AZARBAYJAB1)"),              # نودِ واقعیِ C12
        _c12_vmess(ps=""),                                 # psِ تهی + بدنهٔ خراب
        _c12_vmess(ps="a | b | c"),
        _c12_vmess(ps="x" * 300),
        _c12_vmess(ps="  "),
        _c12_vmess(ps=_C12_FOREIGN, broken=False),         # سالم، برای رگرسیون
    ]
    branded = [core.brand_remark(ln) for ln in corpus]

    # پیش‌شرط: همه باید از دروازهٔ انتشار بگذرند، وگرنه تست چیزِ دیگری می‌سنجد
    not_gated = [b for b in branded if not core.is_branded(b)]
    assert not not_gated, f"{len(not_gated)} خط از دروازهٔ E-6 نگذشت"

    names = _c12_clash_names(branded)
    assert len(names) == len(corpus), (
        f"نود گم شد: {len(names)} از {len(corpus)} — رفع نباید داده حذف کند")
    unbranded = [n for n in names if core.BRAND_CHANNEL not in n]
    assert not unbranded, f"{len(unbranded)} نامِ نودِ clash بی‌برند: {unbranded}"
    leaked = [n for n in names if "@oneclickvpnkeys" in n or "@AZARBAYJAB1" in n]
    assert not leaked, f"تبلیغِ کانالِ رقیب در clash: {leaked}"

    tags = _c12_singbox_tags(branded)
    assert len(tags) == len(corpus), f"outbound گم شد: {len(tags)}"
    unbranded_t = [t for t in tags if core.BRAND_CHANNEL not in t]
    assert not unbranded_t, f"{len(unbranded_t)} تگِ sing-box بی‌برند: {unbranded_t}"
    leaked_t = [t for t in tags
                if "@oneclickvpnkeys" in t or "@AZARBAYJAB1" in t]
    assert not leaked_t, f"تبلیغِ کانالِ رقیب در sing-box: {leaked_t}"


def test_zz_c12_vmess_name_precedence_is_fragment_then_ps_then_fallback():
    """
    لایهٔ ۱ — همان ترتیبی که **شش شاخهٔ دیگرِ** `parse_proxy` (خطِ ۶۶۶) دارند.

    پیش از C12، شاخهٔ vmess یگانه استثنا بود: مستقیم `ps` را می‌خواند. ولی
    `ps` عمداً حذف نمی‌شود (برخلافِ ssr)، چون ۲٬۹۸۰ نودِ واقعی نامِ برندشده و
    حاملِ برچسبِ کشورشان را از `ps` می‌گیرند.
    """
    tag = "DE 🇩🇪 | @Raydikalx | ABC123"

    # S-1/S-3: fragment برنده است — هم روی بدنهٔ خراب، هم روی بدنهٔ سالم
    for broken in (True, False):
        p = converters.parse_proxy(
            _c12_vmess(ps=_C12_FOREIGN, frag=tag, broken=broken))
        assert p is not None and p["name"] == tag, (
            f"broken={broken}: fragment باید برنده شود، نه psِ درونی: "
            f"{None if not p else p['name']!r}")

    # S-2: بدونِ fragment ⇒ `ps` (رفتارِ ۲٬۹۸۰ نود، نباید رگرسیون کند)
    ps_branded = "NL 🇳🇱 | @Raydikalx | FEED01"
    p = converters.parse_proxy(_c12_vmess(ps=ps_branded))
    assert p is not None and p["name"] == ps_branded, \
        f"نامِ برگرفته از ps از دست رفت: {None if not p else p['name']!r}"

    # S-4: psِ تهی و بدونِ fragment ⇒ fallbackِ برنددار
    p = converters.parse_proxy(_c12_vmess(ps=""))
    assert p is not None and p["name"] == converters._branded_fallback("vmess")

    # S-5: کلیدِ ps کاملاً غایب
    p = converters.parse_proxy(_c12_vmess(drop_ps=True))
    assert p is not None and p["name"] == converters._branded_fallback("vmess")

    # S-6: کلیدِ `name` جایگزینِ `ps`
    alt = "FR 🇫🇷 | @Raydikalx | 0FF1CE"
    p = converters.parse_proxy(_c12_vmess(drop_ps=True, name_key=alt))
    assert p is not None and p["name"] == alt, \
        f"کلیدِ name خوانده نشد: {None if not p else p['name']!r}"


def test_zz_c12_vmess_fragment_edge_cases_fall_back_instead_of_emptying():
    """
    S-7…S-10 — حالت‌هایی که «اولویتِ fragment» می‌توانست نام را **تهی** کند.

    اگر fragmentِ تهی/فقط‌فاصله برنده می‌شد، نامِ نود خالی می‌ماند و سازندهٔ
    خروجی مجبور می‌شد fallback بزند — یعنی برچسبِ کشور را بی‌دلیل از دست
    می‌دادیم. پس شرط، «fragmentِ **ناتهی**» است نه «وجودِ `#`».
    """
    ps_branded = "GB 🇬🇧 | @Raydikalx | C0FFEE"

    # S-8: `#` با مقدارِ تهی  /  S-9: فقط فاصله
    for frag in ("", "   ", "\t"):
        p = converters.parse_proxy(_c12_vmess(ps=ps_branded, frag=frag))
        assert p is not None and p["name"] == ps_branded, (
            f"fragmentِ تهی {frag!r} نباید نام را بدزدد: "
            f"{None if not p else p['name']!r}")

    # S-7: درصد-کدشده باید unquote شود، وگرنه برند در متنِ خام گم می‌شود
    p = converters.parse_proxy(
        _c12_vmess(ps=_C12_FOREIGN, frag="DE%20%F0%9F%87%A9%F0%9F%87%AA%20%7C%20%40Raydikalx"))
    assert p is not None, "نود نباید حذف شود"
    assert core.BRAND_CHANNEL in p["name"], \
        f"fragmentِ درصد-کدشده unquote نشد: {p['name']!r}"

    # S-10: چند `#` — باید مثلِ شش شاخهٔ دیگر با split(maxsplit=1) رفتار کند
    p = converters.parse_proxy(_c12_vmess(ps=_C12_FOREIGN, frag="a | @Raydikalx#b"))
    assert p is not None and p["name"] == "a | @Raydikalx#b", \
        f"رفتارِ چند-# با بقیهٔ شاخه‌ها یکسان نیست: {p['name']!r}"


def test_zz_c12_enforce_brand_rebrands_the_final_name_and_never_drops():
    """
    لایهٔ ۲ (S-11/S-13) — دروازهٔ نامِ نهایی.

    شبیه‌سازی: مبدلی که نامِ **بی‌برند** تولید می‌کند (هر مسیرِ ناشناختهٔ
    آینده). ناوردا باید حفظ شود **بدونِ حذفِ نود** — همان ریسکی که مالک در
    گزینهٔ (ب) رد کرد.
    """
    _c12_freeze()
    lines = [core.brand_remark(_c12_vmess(ps=f"node-{i}", broken=False))
             for i in range(4)]

    orig_clash = converters._to_clash_proxy
    orig_sing = converters._to_singbox_outbound
    try:
        def _foreign_name(p):
            cp = orig_clash(p)
            if cp:
                cp = dict(cp)
                cp["name"] = _C12_FOREIGN      # ← نامِ بی‌برندِ رقیب
            return cp

        def _foreign_tag(p):
            ob = orig_sing(p)
            if ob:
                ob = dict(ob)
                ob["tag"] = _C12_FOREIGN
            return ob

        converters._to_clash_proxy = _foreign_name
        names = _c12_clash_names(lines)
        assert len(names) == len(lines), (
            f"دروازه نود حذف کرد: {len(names)} از {len(lines)} — ممنوع")
        bad = [n for n in names if core.BRAND_CHANNEL not in n]
        assert not bad, f"دروازه ناوردا را اجرا نکرد: {bad}"
        assert not [n for n in names if "@oneclickvpnkeys" in n], \
            f"تبلیغِ رقیب پس از دروازه باقی ماند: {names[:3]}"

        converters._to_singbox_outbound = _foreign_tag
        tags = _c12_singbox_tags(lines)
        assert len(tags) == len(lines), f"دروازه outbound حذف کرد: {len(tags)}"
        bad_t = [t for t in tags if core.BRAND_CHANNEL not in t]
        assert not bad_t, f"دروازهٔ sing-box ناوردا را اجرا نکرد: {bad_t}"

        # S-12: یکتاسازیِ نام پس از دروازه — پسوند باید *بعدِ* برند بیاید
        assert len(set(names)) == len(names), f"نام‌ها یکتا نشدند: {names}"
        assert len(set(tags)) == len(tags), f"تگ‌ها یکتا نشدند: {tags}"
    finally:
        converters._to_clash_proxy = orig_clash
        converters._to_singbox_outbound = orig_sing


def test_zz_c12_enforce_brand_is_idempotent_and_byte_preserving():
    """
    S-16 + G-12 — دروازه باید نقطهٔ ثابت باشد و نامِ برندشده را **بایت‌به‌بایت**
    دست‌نخورده بگذارد.

    چرا «بایت‌به‌بایت» مهم است: اگر دروازه `strip()` می‌زد یا نرمال‌سازی
    می‌کرد، نام‌هایی که امروز فاصلهٔ انتهایی دارند عوض می‌شدند و دلتای تغییر
    از «۱ نام» بزرگ‌تر می‌شد — یعنی سنجشِ پایه بی‌اعتبار می‌شد.
    """
    keep = [
        "DE 🇩🇪 | @Raydikalx | ABC123",
        "Global 🌐 | @Raydikalx | CFC895",
        " @Raydikalx ",                      # فاصلهٔ عمدی در دو سر
        "@Raydikalx",
        "x" * 300 + " @Raydikalx",
    ]
    for nm in keep:
        got = converters._enforce_brand(nm, "vmess")
        assert got == nm, f"نامِ برندشده تغییر کرد: {nm!r} → {got!r}"
        assert converters._enforce_brand(got, "vmess") == got, "خودتوان نیست"

    for nm in ("", None, "   ", _C12_FOREIGN, "🇮🇳TM (@AZARBAYJAB1)"):
        got = converters._enforce_brand(nm, "vmess")
        assert core.BRAND_CHANNEL in got, f"{nm!r} برنددار نشد: {got!r}"
        assert converters._enforce_brand(got, "vmess") == got, "خودتوان نیست"

    # سازگاریِ عقب‌رو: رفتارِ قدیمِ «نامِ تهی ⇒ fallback» باید عیناً حفظ شود
    for kind in ("vmess", "vless", "trojan", "ss", "ssr", "hysteria2", "tuic"):
        assert converters._enforce_brand("", kind) == \
            converters._branded_fallback(kind), f"رفتارِ تهی برای {kind} عوض شد"


def test_zz_c12_shared_adversarial_corpus_stayed_untouched():
    """
    S-15 — قفلِ تصمیمِ §۵ پلن.

    اگر کسی بعداً `_e4_corpus` را برای C12 گسترش دهد، دو تستِ بی‌ربط (شمارشِ
    ۵۶ و خروجیِ متنی) می‌شکنند و علتش روشن نخواهد بود. این تست تصمیم را
    صریح و اجراشدنی می‌کند.
    """
    corpus = _e4_corpus()
    assert len(corpus) == 56, (
        f"پیکرهٔ مشترک عوض شد ({len(corpus)}) — C12 عمداً آن را دست نزد؛ "
        "پیکرهٔ اختصاصیِ `_c12_vmess` را به کار ببر (پلن §۵)")
    kinds = {k for k, _ln in corpus}
    assert kinds == {"vmess-json", "vmess-uri", "vless", "trojan",
                     "ss-sip002", "hysteria2", "tuic"}, \
        f"خانواده‌های پیکرهٔ مشترک عوض شد: {sorted(kinds)}"

    # و رویهٔ C11 هم باید دست‌نخورده بماند (نامِ ssr از fragment می‌آید)
    tag = "Japan 🇯🇵 | @Raydikalx | ABC123"
    assert converters.parse_proxy(
        _c11_ssr(remarks="inner-ignored", frag=tag))["name"] == tag


# ──────────────────────────────────────────────────────────────────────────────
# فاز O4 — `ssr://` باید در `core.py` هم شناخته شود
#
# چرا این تست‌ها لازم‌اند: `core.endpoint_of` و `core.dedup_key` امروز `ssr://`
# را به شاخهٔ عمومیِ URI می‌فرستند و آن شاخه روی **بلوبِ base64** کار می‌کند.
# اندازه‌گیریِ واقعی روی ۳۳٬۰۶۶ خط: هر ۱۱۲ نودِ ssr برچسبِ `Global 🌐` گرفتند
# (چون مقصد، تکه‌ای از base64 است) و ۲۸ کانفیگِ متمایز به ۵۲ کلید تقسیم شدند،
# یعنی یکتاسازیِ ساختاری صفر. در خروجیِ منتشرشده هم هر ۲۸ نودِ ssr بی‌استثنا
# `Global 🌐 | @Raydikalx | ХХХХХХ` نام دارند.
#
# قاعدهٔ حاکم بر کلید: میدان هویت‌ساز است **اگر و تنها اگر** به مصنوعِ خروجی
# برسد. شاخهٔ ssrِ `converters.parse_proxy` این‌ها را امیت می‌کند:
#   server، port، cipher، password، obfs، protocol، obfs_param، protocol_param
# پس `remarks`/`group`/`#fragment` هویت **نمی‌سازند** و نامِ نود هم نه (برند
# بازنویسی‌اش می‌کند).
#
# ⚠️ عمداً روی مقادیرِ **خام** کلید ساخته می‌شود، نه پاک‌سازی‌شدهٔ
# `_sanitize_ssr`: پاک‌سازی چند مقدارِ متفاوت را به یکی می‌نشاند و کلیدسازی
# روی آن می‌توانست دو کانفیگِ متمایز را **ادغام** کند. قاعدهٔ مستندِ مخزن
# «در تردید، ادغام نکن» است، پس مقادیرِ خام = جهتِ تفکیک‌گرا = ایمن.
# ──────────────────────────────────────────────────────────────────────────────

#: امضای ساختاریِ کلیدِ نو. اگر این رشته در کلیدِ خطی باشد، یعنی شاخهٔ نوِ ssr
#: آن را تجزیه کرده. برای اثباتِ «طرح‌های دیگر لمس نمی‌شوند» لازم است.
_O4_MARK = ":op="


def _o4_valid(**kw) -> str:
    """یک ssrِ سالم با پیش‌فرض‌های صریح، تا هر تست فقط یک چیز را عوض کند."""
    kw.setdefault("host", "o4.example.com")
    kw.setdefault("port", 8388)
    kw.setdefault("proto", "auth_aes128_md5")
    kw.setdefault("method", "aes-256-cfb")
    kw.setdefault("obfs", "tls1.2_ticket_auth")
    kw.setdefault("pwd", "o4pass")
    return _c11_ssr(**kw)


def test_zz_o4_dedup_key_is_structural_not_the_base64_blob():
    """
    کلیدِ ssr باید از **محتوای رمزگشایی‌شده** ساخته شود، نه از بلوبِ base64.
    امروز کلید چیزی شبیهِ `ssr::@bzquzxhhbxbszs5jb206odm4odph…|ep=:?` است،
    یعنی میزبان و پورت و رمز همه در یک رشتهٔ بی‌ساختار گم شده‌اند.
    """
    ln = _o4_valid(host="Struct.Example.COM", port=4711)
    k = core.dedup_key(ln)
    assert k, "کلید تهی شد"
    assert "struct.example.com" in k, f"میزبانِ واقعی در کلید نیست: {k!r}"
    assert "4711" in k, f"پورتِ واقعی در کلید نیست: {k!r}"
    blob = ln[len("ssr://"):].split("#", 1)[0]
    assert blob.lower() not in k.lower(), f"کلید هنوز بلوبِ base64 است: {k!r}"


def test_zz_o4_padding_and_alphabet_variants_share_exactly_one_key():
    """
    یک کانفیگ، چهار نگارشِ base64 ⇒ باید **یک** کلید بدهد.
    این همان ۲۴ ادغامِ اندازه‌گیری‌شده است: منبع‌های مختلف عینِ یک نود را با
    padding یا الفبای متفاوت می‌نویسند. اگر کلید به نگارش حساس بماند، تکراری
    از فیلتر رد می‌شود و کاربر یک نود را چند بار می‌بیند.

    ⚠️ تلهٔ سنجش (این‌جا اندازه‌گیری و مشتق شد، حدس نیست): دو الفبای base64
    فقط وقتی متنِ **متفاوت** می‌دهند که خروجی `+` یا `/` داشته باشد. همهٔ
    بایت‌های بدنه ASCII‌اند (بیتِ ۷ صفر)، پس شاخصِ ۶۲/۶۳ تنها از **چهارمین**
    شش‌بیتی درمی‌آید: بایتی در جایگاهِ ≡۲ (پیمانهٔ ۳) که شش بیتِ کم‌ارزشش همه
    یک باشد — یعنی `?`(0x3F)→`/` یا `>`/`~`(0x3E/0x7E)→`+`. بدنه یک `?` دارد
    (جداکنندهٔ `/?`)، پس جایگاهش با طولِ میزبان تنظیم می‌شود: طولِ ۱۵ (≡۰
    پیمانهٔ ۳). و برای اینکه padding هم وجود داشته باشد، طولِ کلِ بدنه نباید
    ≡۰ پیمانهٔ ۳ باشد ⇒ `obfsparam="cd"` (توجه: `_c11_b64` پیش‌فرضش
    urlsafe و **بی‌padding** است، پس طولِ مقدارِ درونی هم روی این حساب اثر
    دارد — همین نکته اولین انتخابِ من را باطل کرد). با این دو شرط، هر چهار
    نگارش متنِ یکتا دارند و مبدل هر چهار را با **یک** مصنوعِ یکسان می‌پذیرد.
    """
    variants = [
        _o4_valid(host="hhh.example.com", obfsparam="cd"),
        _o4_valid(host="hhh.example.com", obfsparam="cd", pad=False),
        _o4_valid(host="hhh.example.com", obfsparam="cd", urlsafe=True),
        _o4_valid(host="hhh.example.com", obfsparam="cd", urlsafe=True, pad=False),
    ]
    assert len(set(variants)) == 4, "خطوطِ آزمون باید متنِ متفاوت داشته باشند"
    keys = {core.dedup_key(v) for v in variants}
    assert len(keys) == 1, f"چهار نگارشِ یک نود، {len(keys)} کلید گرفت: {keys}"
    # یک کلید تنها وقتی **بی‌زیان** است که مصنوعِ خروجیِ هر چهار یکی باشد؛
    # وگرنه ادغام یعنی حذفِ خاموشِ یک کانفیگِ متمایز.
    arts = set()
    for v in variants:
        p = converters.parse_proxy(v)
        assert p is not None, f"مبدل نگارشِ سالم را رد کرد: {v[:50]}"
        arts.add(json.dumps({k: val for k, val in p.items() if k != "name"},
                            sort_keys=True, ensure_ascii=False))
    assert len(arts) == 1, f"چهار نگارش، {len(arts)} مصنوعِ متمایز داد ⇒ ادغام پرزیان"


def test_zz_o4_fragment_and_inner_remarks_and_group_never_shift_the_key():
    """
    نامِ نود هویت نمی‌سازد. سه سطحِ نام‌گذاری باید بی‌اثر باشند: `#fragment`
    (که برند بازنویسی‌اش می‌کند)، `remarks=`ِ درونی، و `group=`. هیچ‌کدام به
    مصنوعِ خروجی نمی‌رسند.
    """
    same = [
        _o4_valid(host="name.example.com"),
        _o4_valid(host="name.example.com", frag="🇩🇪 Berlin"),
        _o4_valid(host="name.example.com", frag="totally-different"),
        _o4_valid(host="name.example.com", remarks="inner-name-A"),
        _o4_valid(host="name.example.com", remarks="inner-name-B"),
    ]
    keys = {core.dedup_key(x) for x in same}
    assert len(keys) == 1, f"نام‌گذاری کلید را جابه‌جا کرد: {keys}"
    # `group=` هم همان‌طور: در query هست ولی به خروجی نمی‌رسد.
    stem = ("name.example.com:8388:auth_aes128_md5:aes-256-cfb:"
            "tls1.2_ticket_auth:" + _c11_b64("o4pass"))
    g1 = _c11_ssr(body_override=stem + "/?group=" + _c11_b64("G1"))
    g2 = _c11_ssr(body_override=stem + "/?group=" + _c11_b64("G2"))
    assert g1 != g2, "دو خطِ آزمون باید متنِ متفاوت داشته باشند"
    assert core.dedup_key(g1) == core.dedup_key(g2), "group= کلید را عوض کرد"


def test_zz_o4_every_identity_bearing_field_splits_the_key():
    """
    قرینهٔ تستِ قبلی: هر میدانی که **به خروجی می‌رسد** باید کلید را جدا کند.
    اگر یکی از قلم بیفتد، دو کانفیگِ متمایز ادغام می‌شوند و یکی خاموش حذف
    می‌شود — همان «حذفِ خاموش»ی که فاز J مستندش کرد.
    """
    base = _o4_valid()
    k0 = core.dedup_key(base)
    cases = {
        "host": _o4_valid(host="other.example.com"),
        "port": _o4_valid(port=9999),
        "protocol": _o4_valid(proto="auth_chain_a"),
        "method": _o4_valid(method="chacha20-ietf"),
        "obfs": _o4_valid(obfs="http_simple"),
        "password": _o4_valid(pwd="different-pass"),
        "obfs_param": _o4_valid(obfsparam="cdn.example.org"),
        "protocol_param": _o4_valid(protoparam="64"),
    }
    seen = {k0: "baseline"}
    for field, ln in cases.items():
        k = core.dedup_key(ln)
        assert k != k0, f"تغییرِ «{field}» کلید را جدا نکرد ⇒ خطرِ ادغامِ داده‌کُش"
        assert k not in seen, f"«{field}» با «{seen[k]}» تصادم کرد: {k!r}"
        seen[k] = field


def test_zz_o4_obfs_and_protocol_params_are_distinguished_from_each_other():
    """
    `obfsparam` و `protoparam` دو میدانِ جدا در خروجی‌اند (`obfs-param` و
    `protocol-param` در clash). اگر کلید هر دو را در یک کاسه بریزد،
    جابه‌جاییِ مقدار بینشان دیده نمی‌شود.
    """
    a = _o4_valid(obfsparam="X", protoparam="Y")
    b = _o4_valid(obfsparam="Y", protoparam="X")
    assert a != b, "دو خطِ آزمون باید متنِ متفاوت داشته باشند"
    assert core.dedup_key(a) != core.dedup_key(b), \
        "جابه‌جاییِ obfsparam و protoparam کلیدِ یکسان داد"


def test_zz_o4_host_and_method_case_folds_but_password_does_not():
    """
    میزبان و نامِ الگوریتم بی‌حساسیت به حروف‌اند (DNS و mihomo هر دو کوچک
    می‌کنند)، ولی **رمز** حساس است: `PW` و `pw` دو رمزِ متفاوتند و ادغامشان
    یعنی از دست رفتنِ یک کانفیگِ کارآمد.
    """
    up = _o4_valid(host="CASE.Example.COM", method="AES-256-CFB")
    lo = _o4_valid(host="case.example.com", method="aes-256-cfb")
    assert core.dedup_key(up) == core.dedup_key(lo), \
        "حروفِ بزرگ/کوچکِ میزبان یا متد کلید را جدا کرد"
    assert core.dedup_key(_o4_valid(pwd="Secret")) != \
        core.dedup_key(_o4_valid(pwd="secret")), \
        "رمز نباید کوچک شود — دو رمزِ متفاوت یک کلید گرفت"


def test_zz_o4_endpoint_of_returns_the_real_host_and_matches_the_converter():
    """
    `endpoint_of` ⇒ کشور ⇒ **برچسبِ نامِ نود**. اگر مقصد تکه‌ای از base64
    باشد، GeoIP شکست می‌خورد و برچسب به `Global 🌐` می‌افتد — که همین حالا
    برای ۱۰۰٪ نودهای ssrِ منتشرشده رخ داده است.
    """
    for host in ("ep.example.com", "EP.Example.COM", "203.0.113.7"):
        ln = _o4_valid(host=host)
        ep = core.endpoint_of(ln)
        assert ep == host.lower(), f"مقصدِ {host!r} → {ep!r}"
        p = converters.parse_proxy(ln)
        assert p is not None, "مبدل خطِ سالم را رد کرد"
        assert ep == str(p["server"]).lower(), \
            f"مقصدِ core ({ep!r}) با serverِ مبدل ({p['server']!r}) نمی‌خواند"


def test_zz_o4_core_and_converters_never_diverge_on_host_and_port():
    """
    ★ درسِ K-L6: `core` نمی‌تواند `converters` را import کند (حلقهٔ واردات)،
    پس دو تجزیه‌کنندهٔ موازی داریم — و واگراییِ `_clean_sni` از همین آرایش
    زاد. این تست توافقشان را **قفل** می‌کند: هر خطی که مبدل بپذیرد، core باید
    همان میزبان و همان پورت را ببیند.

    عکسش الزام نیست: خطی که مبدل رد می‌کند (مثلاً رمزِ تهی) هرگز منتشر
    نمی‌شود، پس کلیدش بی‌اثر است.
    """
    matrix = []
    for host in ("a.example.com", "B.Example.NET", "198.51.100.9"):
        for port in (80, 8388, 65535):
            for kw in ({}, {"pad": False}, {"urlsafe": True},
                       {"obfsparam": "o"}, {"protoparam": "p"},
                       {"remarks": "r"}, {"frag": "F"}):
                matrix.append(_o4_valid(host=host, port=port, **kw))
    checked = 0
    for ln in matrix:
        p = converters.parse_proxy(ln)
        if not p:
            continue
        checked += 1
        assert core.endpoint_of(ln) == str(p["server"]).lower(), \
            f"واگراییِ میزبان روی {ln[:50]}"
        k = core.dedup_key(ln)
        assert str(p["port"]) in k, f"پورتِ مبدل در کلید نیست: {k!r}"
        assert str(p["server"]).lower() in k, f"میزبانِ مبدل در کلید نیست: {k!r}"
    assert checked >= 60, f"پیکرهٔ آزمون خیلی کوچک شد: {checked}"


def test_zz_o4_malformed_ssr_falls_back_without_raising_or_merging():
    """
    ورودیِ خراب نباید نه استثنا بدهد، نه ساختارِ نداشته را ادعا کند، نه با
    نگارشِ سالم ادغام شود. رفتارِ محافظه‌کارانه = عیناً وضعِ امروز. این تست
    باید **پیش و پس** از تغییر سبز باشد؛ اگر پیش از تغییر سرخ شود، یعنی
    فرضِ من از رفتارِ امروز غلط بوده، نه اینکه نقصی کشف شده.
    """
    k_good = core.dedup_key(_o4_valid(host="fb.example.com"))
    bad = {
        "base64 خراب": "ssr://" + "!!!not-base64!!!",
        "بدنهٔ تهی": "ssr://",
        "پنج بخش": _c11_ssr(
            main_override="fb.example.com:8388:origin:aes-256-cfb:plain"),
        "هفت بخش": _c11_ssr(main_override=(
            "fb.example.com:8388:origin:aes-256-cfb:plain:"
            + _c11_b64("pw") + ":extra")),
        "IPv6": _c11_ssr(main_override=(
            "2001:db8::1:8388:origin:aes-256-cfb:plain:" + _c11_b64("pw"))),
        "پورتِ غیرعددی": _c11_ssr(main_override=(
            "fb.example.com:http:origin:aes-256-cfb:plain:" + _c11_b64("pw"))),
        "میزبانِ تهی": _c11_ssr(main_override=(
            ":8388:origin:aes-256-cfb:plain:" + _c11_b64("pw"))),
    }
    for why, ln in bad.items():
        k = core.dedup_key(ln)              # نباید استثنا بدهد
        assert isinstance(k, str) and k, f"«{why}» کلیدِ تهی داد"
        assert k == core.dedup_key(ln), f"«{why}» کلیدِ ناپایدار داد"
        assert k != k_good, f"«{why}» با خطِ سالم ادغام شد"
        assert _O4_MARK not in k, \
            f"«{why}» ساختارِ تجزیه‌نشده را ادعا کرد: {k!r}"


def test_zz_o4_other_schemes_are_byte_identically_untouched():
    """
    ۳۲٬۹۵۴ خطِ غیر-ssr در پیکرهٔ سنجش، sha256ِ کلیدهایشان پیش و پس از تغییر
    یکی بود. این تست همان را روی پیکرهٔ اشتراکیِ مخزن قفل می‌کند: هیچ خطی از
    طرحِ دیگر نباید وارد مسیرِ نو شود.
    """
    corpus = _e4_corpus()
    assert len(corpus) == 56, f"پیکرهٔ اشتراکی عوض شده: {len(corpus)}"
    for kind, line in corpus:
        assert not line.startswith("ssr://"), "پیکرهٔ e4 نباید ssr داشته باشد"
        k = core.dedup_key(line)
        assert _O4_MARK not in k, f"خطِ {kind} وارد شاخهٔ نوِ ssr شد: {k!r}"
        assert not k.startswith("ssr:"), f"کلیدِ {kind} پیشوندِ ssr گرفت: {k!r}"
        assert isinstance(core.endpoint_of(line), str), f"مقصدِ {kind} رشته نیست"


def test_zz_o4_stable_label_is_deterministic_and_tracks_identity():
    """
    `stable_label = sha256(dedup_key)[:6]` (`core.py:514`)، پس تغییرِ کلید تگِ
    انتهای نام را عوض می‌کند — اندازه‌گیری‌شده: ۲۸ نودِ تولیدی. این تست الزام
    می‌کند تگ (الف) بی‌حالت و تکرارپذیر باشد، (ب) با نگارشِ base64 عوض نشود،
    (ج) با هویتِ واقعی عوض بشود.
    """
    ln = _o4_valid(host="tag.example.com")
    t1 = core.stable_label(ln)
    assert t1 == core.stable_label(ln), "تگِ ناپایدار بینِ دو فراخوان"
    assert len(t1) == 6 and t1 == t1.upper(), f"شکلِ تگ عوض شد: {t1!r}"
    assert core.stable_label(
        _o4_valid(host="tag.example.com", pad=False, frag="X")) == t1, \
        "نگارشِ base64 یا نام، تگ را عوض کرد"
    assert core.stable_label(_o4_valid(host="tag2.example.com")) != t1, \
        "میزبانِ متفاوت همان تگ را گرفت"


def test_zz_o4_the_measured_duplicate_family_collapses_to_one_key():
    """
    بازسازیِ عینیِ آنچه در پیکرهٔ واقعی دیدم: ۲۸ کانفیگِ متمایز که هرکدام
    **چهار** بار با نگارشِ متفاوت آمده بودند و امروز ۵۲ کلید می‌گرفتند
    (هیستوگرامِ گروه‌های پیشنهادی: `{4: 28}`). این تست همان الگو را
    کوچک‌شده می‌سازد و الزام می‌کند شمارِ گروه‌ها برابرِ شمارِ کانفیگ‌های
    واقعاً متمایز شود — نه بیشتر (تکراری) و نه کمتر (حذفِ خاموش).
    """
    families, lines = 5, []
    for i in range(families):
        h, pw = f"fam{i}.example.com", f"pw{i}"
        lines += [
            _o4_valid(host=h, pwd=pw),
            _o4_valid(host=h, pwd=pw, pad=False),
            _o4_valid(host=h, pwd=pw, urlsafe=True, frag=f"n{i}"),
            _o4_valid(host=h, pwd=pw, remarks=f"r{i}"),
        ]
    assert len(set(lines)) == families * 4, "خطوطِ آزمون باید متنِ یکتا باشند"
    keys = {core.dedup_key(x) for x in lines}
    assert len(keys) == families, \
        f"{families} کانفیگِ متمایز، {len(keys)} کلید گرفت"
    # و مصنوعِ خروجیِ هر خانواده هم باید یکی باشد ⇒ ادغام بی‌زیان است.
    arts = set()
    for x in lines:
        p = converters.parse_proxy(x)
        assert p is not None, "مبدل خطِ سالم را رد کرد"
        arts.add(json.dumps({k: v for k, v in p.items() if k != "name"},
                            sort_keys=True, ensure_ascii=False))
    assert len(arts) == families, \
        f"ادغام بی‌زیان نبود: {len(arts)} مصنوعِ متمایز برای {families} گروه"


def test_zz_o4_key_is_injective_under_delimiter_bearing_values():
    """
    کلید باید **یک‌به‌یک** باشد: دو چندگانهٔ هویتیِ متفاوت هرگز یک کلید نگیرند.

    این تست از جهش‌آزمایی زاده شد، نه از خیال. جهشِ M4 (نوشتنِ یک پیشوندِ
    مشترک برای هر دو پارامتر) جانِ سالم برد، و بررسیِ چراییِ آن نشان داد
    **خودِ پیادهٔ اولِ من هم** یک‌به‌یک نبود: سه جزءِ آخر (گذرواژه، obfsparam،
    protoparam) آزادمتن‌اند و می‌توانند «:» و «=» داشته باشند، پس مرزِ اجزا
    را جابه‌جا می‌کردند. دو خطِ واقعیِ زیر یک کلید می‌گرفتند:

        pwd="x:op=y", obfsparam=""      ⟶ …:x:op=y:op=:pp=
        pwd="x",      obfsparam="y:op=" ⟶ …:x:op=y:op=:pp=

    و `parse_proxy` هر دو را می‌پذیرد با مصنوعِ **متفاوت** (گذرواژه و
    obfs_paramِ متفاوت) ⇒ یکی خاموش حذف می‌شد. یعنی همان «ادغامِ داده‌کُش» که
    کلِ فاز O4 برای بستنش است، از راهِ دیگری برمی‌گشت.

    وصله: `urllib.parse.quote(..., safe="")` روی همان سه جزء.
    """
    # ── ۱) همان جفتِ اثبات‌شده نباید ادغام شود ────────────────────────────
    a = _o4_valid(host="inj.example.com", pwd="x:op=y", obfsparam="")
    b = _o4_valid(host="inj.example.com", pwd="x", obfsparam="y:op=")
    ka, kb = core.dedup_key(a), core.dedup_key(b)
    pa, pb = converters.parse_proxy(a), converters.parse_proxy(b)
    assert pa is not None and pb is not None, "مبدل باید هر دو را بپذیرد"
    assert pa["password"] != pb["password"] or \
        pa["obfs_param"] != pb["obfs_param"], "پیش‌شرطِ تست: مصنوع‌ها باید فرق کنند"
    assert ka != kb, (
        "دو کانفیگِ متمایز یک کلید گرفتند ⇒ ادغامِ داده‌کُش\n"
        f"  کلید = {ka!r}")

    # ── ۲) خانوادهٔ کاملِ مقادیرِ جداکننده‌دار ────────────────────────────
    #
    # هر چندگانهٔ متمایز باید کلیدِ متمایز بگیرد، و چندگانهٔ یکسان کلیدِ یکسان.
    # `%` هم آزموده می‌شود چون `quote` خودش `%` را می‌گریزاند؛ اگر نمی‌گریزاند،
    # مقدارِ «%3A» و مقدارِ «:» یکی می‌شدند — یعنی گریز، خودش تصادم می‌ساخت.
    tuples = [
        ("p", "", ""),
        ("p", "", "x"),
        ("x:op=y", "", ""),
        ("x", "y:op=", ""),
        ("a:pp=b", "", ""),
        ("a", "", "b"),
        (":", "", ""),
        ("%3A", "", ""),
        ("=", "=", "="),
        ("", ":op=:pp=", ""),
    ]
    seen: dict = {}
    for pwd, op, pp in tuples:
        ln = _o4_valid(host="inj2.example.com", pwd=pwd,
                       obfsparam=op, protoparam=pp)
        k = core.dedup_key(ln)
        assert k not in seen or seen[k] == (pwd, op, pp), (
            f"دو چندگانهٔ متفاوت یک کلید گرفتند: {seen.get(k)} و "
            f"{(pwd, op, pp)}\n  کلید = {k!r}")
        seen[k] = (pwd, op, pp)
    assert len(seen) == len(tuples), \
        f"{len(tuples)} چندگانهٔ متمایز، فقط {len(seen)} کلید داد"

    # ── ۳) و یک‌به‌یکی نباید به بهای «حساس‌شدن به نگارش» به‌دست آمده باشد ──
    # (وگرنه وصله، دستاوردِ اصلیِ فاز را خراب می‌کرد)
    same = _o4_valid(host="inj3.example.com", pwd="x:op=y")
    assert core.dedup_key(same) == core.dedup_key(
        _o4_valid(host="inj3.example.com", pwd="x:op=y", urlsafe=False)), \
        "گریزِ کلید، هم‌ارزیِ دو الفبای base64 را شکست"


def test_zz_o4_decoder_strictness_mirrors_the_converter_in_both_directions():
    """
    دیکودرِ `core` باید **به همان اندازهٔ** `converters` سخت‌گیر باشد — نه کمتر.

    این تست هم از جهش‌آزمایی زاده شد: جهشِ M9 (`errors="ignore"`) جانِ سالم
    برد، یعنی هیچ تستی سخت‌گیریِ دیکودر را نمی‌پایید.

    چرا سهل‌گیری خطرناک است (سنجشِ زنده، نه استدلال): گذرواژه‌ای که بایتِ
    نامعتبرِ UTF-8 دارد با دیکودرِ سهل‌گیر به گذرواژهٔ **مثله‌شده** بدل می‌شود.
    آن‌وقت خطِ خرابِ زیر و خطِ سالمِ زیر **یک کلید** می‌گیرند:

        pwd = b"pw\\xff"   ← `parse_proxy` ردش می‌کند (هرگز به خروجی نمی‌رسد)
        pwd = b"pw"        ← سالم و منتشرشدنی

    و چون یکتاسازی «نخستین دیده‌شده» را نگه می‌دارد، اگر خطِ خراب اول بیاید،
    **خطِ سالم به‌عنوانِ تکراری حذف می‌شود** و جایش کانفیگی می‌ماند که هیچ
    کلاینتی نمی‌تواند بسازد. یعنی سهل‌گیریِ دیکودر = از دست رفتنِ کانفیگِ
    کارآمد. این همان «گزینهٔ الف» است که مالک ردش کرد.
    """
    import base64 as _b64
    bad_pwd_b64 = _b64.b64encode(b"pw\xff").decode()      # UTF-8 نامعتبر
    good_pwd_b64 = _b64.b64encode(b"pw").decode()
    host = "utf.example.com"
    tail = "auth_aes128_md5:aes-256-cfb:tls1.2_ticket_auth"
    bad = _c11_ssr(main_override=f"{host}:8388:{tail}:{bad_pwd_b64}")
    good = _c11_ssr(main_override=f"{host}:8388:{tail}:{good_pwd_b64}")

    # جهتِ اول: چیزی که مبدل رد می‌کند، core هم باید رد کند.
    assert converters.parse_proxy(bad) is None, \
        "پیش‌شرطِ تست: مبدل باید گذرواژهٔ نامعتبر را رد کند"
    assert core._ssr_parts(bad) is None, \
        "core گذرواژهٔ نامعتبر را پذیرفت ⇒ دیکودرش از مبدل سهل‌گیرتر است"
    assert core._ssr_b64_text(bad_pwd_b64, allow_empty=True) is None, \
        "دیکودرِ core بایتِ نامعتبر را بی‌صدا خورد"

    # جهتِ دوم: چیزی که مبدل می‌پذیرد، core هم باید بفهمد (ضدِّ واگرایی).
    assert converters.parse_proxy(good) is not None
    assert core._ssr_parts(good) is not None

    # و پیامدِ ملموس: این دو هرگز نباید یک کلید بگیرند.
    kb, kg = core.dedup_key(bad), core.dedup_key(good)
    assert kb != kg, (
        "خطِ خرابِ منتشرنشدنی با خطِ سالم ادغام شد ⇒ کانفیگِ کارآمد قربانی "
        f"می‌شود\n  کلید = {kb!r}")
    assert _O4_MARK not in kb, \
        f"core ساختارِ تجزیه‌نشده را ادعا کرد: {kb!r}"
    assert _O4_MARK in kg, f"خطِ سالم کلیدِ ساختاری نگرفت: {kg!r}"


# ══════════════════════════════════════════════════════════════════════════════
# فاز P2 — بایتِ کنترلیِ خام در خروجیِ منتشرشده
# ══════════════════════════════════════════════════════════════════════════════
# نقصِ سنجیده: در کلِ پیکرهٔ منتشرشده (۵۰ فایل، ۳۷ مگابایت) **یک** کانفیگ حاوی
# بایتِ کنترلیِ خام بود و همان یک خط، شش بایت را به سه فایلِ متنی و سه نسخهٔ
# base64شان تزریق می‌کرد. علت: پارامترِ `prefix` در shadowsocks که عامدانه
# بایتِ خام (سرآیندِ TLS ClientHello) می‌گیرد.
#
# چرا این آزمون‌ها لازم‌اند: نقص «سبزِ توخالی» بود — همهٔ ۲۸۹ آزمونِ قبلی پاس
# می‌شدند و هیچ‌کدام بایتِ کنترلیِ خروجی را نمی‌سنجید. پس تنها راهِ جلوگیری از
# بازگشتِ نقص، آزمونی است که **مستقیماً همان بایت** را ببیند.

#: خطِ واقعیِ سنجیده‌شده از `all/configs.txt` (بایت‌ها عیناً همان‌اند).
_P2_REAL_LINE = (
    "ss://YWVzLTI1Ni1nY206WkdNNVpXWXlNakF6TlRka1pHWTFOV1JtTVRaaFltVTFZalEyWWpCag"
    "@37.32.27.224:9147?prefix=\x16\x03\x01\x00\xa8\x01\x01"
    "#IR \U0001F1EE\U0001F1F7 | @Raydikalx | 35E13F"
)

#: هر بایتِ کنترلی؛ برای تشخیصِ آلودگی در آزمون‌ها (مستقل از regexِ خودِ core،
#: تا آزمون، پیاده‌سازی را بازگو نکند بلکه بسنجد).
_P2_CTRL = frozenset(chr(c) for c in list(range(0x00, 0x20)) + [0x7F])


def _p2_has_ctrl(text: str) -> bool:
    return any(ch in _P2_CTRL for ch in text)


def test_zzz_p2_the_measured_corpus_line_is_repaired_without_losing_anything():
    """خطِ واقعیِ آلوده باید ترمیم شود، نه حذف — و هویتش تغییر نکند."""
    old = _P2_REAL_LINE
    assert _p2_has_ctrl(old), "پیش‌شرطِ آزمون: خطِ نمونه باید بایتِ کنترلی داشته باشد"

    new = core._repair_control_chars(old)
    assert new, "خطِ ترمیم‌پذیر دور انداخته شد ⇒ یک نودِ منتشرشده از دست می‌رفت"
    assert new != old, "ترمیم اتفاق نیفتاد"
    assert not _p2_has_ctrl(new), f"بایتِ کنترلی باقی ماند: {new!r}"

    # بی‌اتلاف: کلاینت با unquote دقیقاً همان بایتِ اصلی را بازمی‌سازد.
    assert urllib.parse.unquote(new) == urllib.parse.unquote(old), \
        "ترمیم بی‌اتلاف نبود ⇒ کانفیگ در کلاینت کار نمی‌کند"

    # idempotent: اجرای دوباره نباید `%` را دوباره encode کند.
    assert core._repair_control_chars(new) == new, \
        "ترمیم idempotent نیست ⇒ در هر دور خروجی می‌لرزد"

    # هویت و برچسب نباید عوض شوند ⇒ صفر ریزشِ قابلِ مشاهده برای کاربر.
    assert core.dedup_key(old) == core.dedup_key(new), \
        "dedup_key عوض شد ⇒ خطر ادغام/دوباره‌شماریِ ناخواسته"
    assert core.stable_label(old) == core.stable_label(new), \
        "stable_label عوض شد ⇒ نامِ نود در همهٔ کلاینت‌ها می‌پرد"
    assert core.endpoint_of(old) == core.endpoint_of(new)
    assert core.remark_of(old) == core.remark_of(new)

    # و همچنان یک کانفیگِ معتبرِ shadowsocks است.
    assert core.is_proxy_config(new)
    assert core.protocol_of(new) == "shadowsocks"


def test_zzz_p2_repair_rejects_control_bytes_before_the_query():
    """بایتِ کنترلی در scheme/authority یعنی خطِ خراب ⇒ باید دور انداخته شود.

    percent-encoding در این ناحیه خط را «قابلِ قبول» جلوه می‌دهد بی‌آنکه سالم
    کند؛ و بدتر، می‌توانست خطی را که پیش‌تر رد می‌شد به پذیرش برساند.
    """
    cases = {
        "host":     "ss://abc@ho\x00st:443?x=1#tag",
        "scheme":   "s\x01s://abc@host:443?x=1#tag",
        "userinfo": "ss://ab\x16c@host:443#tag",
        "port":     "ss://abc@host:4\x0343?x=1#tag",
        "no-query": "ss://abc@ho\x16st:443",
    }
    for where, line in cases.items():
        assert core._repair_control_chars(line) == "", \
            f"بایتِ کنترلی در {where} laundered شد به‌جای حذف: {line!r}"


def test_zzz_p2_repair_encodes_in_query_and_fragment_only():
    """در `query` و `fragment` ترمیم می‌کند و ساختار را نگه می‌دارد."""
    q = core._repair_control_chars("ss://abc@host:443?prefix=\x16\x03#tag")
    assert q == "ss://abc@host:443?prefix=%16%03#tag", q

    f = core._repair_control_chars("ss://abc@host:443#ta\x01g")
    assert f == "ss://abc@host:443#ta%01g", f

    # خطِ پاک باید **عیناً** همان شیءِ ورودی برگردد (مسیرِ سریع، بی‌هزینه).
    clean = "vless://uuid@host:443?security=tls#tag"
    assert core._repair_control_chars(clean) == clean


def test_zzz_p2_extract_valid_lines_never_emits_a_control_byte():
    """گلوگاهِ واحدِ ورودی: هیچ خطی با بایتِ کنترلی بیرون نمی‌آید."""
    blob = "\n".join([
        "vless://uuid@1.2.3.4:443?security=tls#clean",
        _P2_REAL_LINE,                              # ترمیم‌شدنی
        "ss://abc@ho\x00st:443#unrepairable",        # حذف‌شدنی
        "ss://def@5.6.7.8:8388#another-clean",
    ])
    got = core.extract_valid_lines(blob)

    assert all(not _p2_has_ctrl(g) for g in got), \
        f"بایتِ کنترلی از گلوگاه گذشت: {[g for g in got if _p2_has_ctrl(g)]!r}"
    # خطِ ترمیم‌شدنی حفظ می‌شود، خطِ خراب حذف.
    assert len(got) == 3, f"شمارشِ خروجی غیرمنتظره: {len(got)} — {got!r}"
    assert any("prefix=%16" in g for g in got), \
        "خطِ ترمیم‌شده در خروجی نیست ⇒ ترمیم به گلوگاه وصل نشده"
    assert not any("unrepairable" in g for g in got), \
        "خطِ خراب منتشر شد"


def test_zzz_p2_output_gate_forbids_every_c0_byte_except_newline():
    """آزمونِ جامع روی هر ۲۵۶ نقطه‌کد — گاردی که همه‌جا یا هیچ‌جا شلیک کند بی‌فایده است."""
    forbidden = set(range(0x00, 0x0A)) | set(range(0x0B, 0x20)) | {0x7F}
    assert len(forbidden) == 32, "پیش‌شرطِ آزمون: مجموعهٔ ممنوع باید ۳۲ عضو باشد"

    for cp in range(0x100):
        content = "prefix" + chr(cp) + "suffix"
        try:
            core.assert_no_control_bytes("t.txt", content)
            raised = False
        except core.ControlByteInOutput:
            raised = True
        assert raised == (cp in forbidden), (
            f"گارد روی 0x{cp:02X} اشتباه رفتار کرد: raised={raised}، "
            f"انتظار={cp in forbidden}")

    # LF باید مجاز بماند وگرنه هیچ فایلی نوشته نمی‌شود.
    core.assert_no_control_bytes("t.txt", "a\nb\n")


def test_zzz_p2_output_gate_is_wired_into_both_writers():
    """گارد باید در **هر دو** نویسنده فعال باشد و فایلِ نیمه‌نوشته نگذارد."""
    d = _tmpdir(prefix="p2gate_")

    p1 = os.path.join(d, "sub", "bad.txt")
    try:
        aggregate._write_text(p1, "ss://x\x00y\n")
        raise AssertionError("aggregate._write_text بایتِ کنترلی را نوشت")
    except core.ControlByteInOutput:
        pass
    assert not os.path.exists(p1), "فایلِ نیمه‌نوشته روی دیسک ماند"

    for label, header, lines in (("header", "# h\x01\n", ["ss://ok"]),
                                 ("body", "# h\n", ["ss://ok", "ss://b\x16d"])):
        p2 = os.path.join(d, f"pl_{label}.txt")
        try:
            pipeline._write_lines(p2, header, lines)
            raise AssertionError(f"pipeline._write_lines بایتِ کنترلی را در {label} نوشت")
        except core.ControlByteInOutput:
            pass
        assert not os.path.exists(p2), f"فایلِ نیمه‌نوشته ({label}) روی دیسک ماند"


def test_zzz_p2_output_gate_does_not_fire_on_legitimate_output():
    """ضدِّ مثبتِ کاذب: هر شکلِ واقعیِ خروجی باید بی‌مانع رد شود.

    این آزمون عمداً در جهتِ مخالفِ آزمونِ قبلی است. اگر روزی کسی گارد را
    سخت‌تر کند و LF را هم ممنوع کند، همه‌چیز «امن» ولی مخزن خالی می‌شود.
    """
    cases = {
        "configs.txt": ("# @Raydikalx — ALL — 2 unique configs\n"
                        "ss://abc@h:1#a\nvless://d@h:2#b\n"),
        "base64": core.encode_base64_subscription(["ss://abc@h:1#a"] * 3),
        "singbox.json": json.dumps({"tag": "IR \x16"}, ensure_ascii=False, indent=2),
        "clash.yaml": yaml.dump({"name": "IR \x16\t"}, allow_unicode=True,
                                default_flow_style=False),
        "empty": "",
        "emoji": "ss://x@h:1#IR \U0001F1EE\U0001F1F7 | @Raydikalx | 35E13F\n",
    }
    for name, content in cases.items():
        core.assert_no_control_bytes(name, content)  # نباید استثنا بیندازد


def test_zzz_p2_converters_output_is_identical_before_and_after_the_repair():
    """چرا ترمیم و نه حذف: مبدل‌ها `prefix` را دور می‌اندازند، پس این نود در
    clash/singbox حاضر است. حذفِ خط، نودی را کم می‌کرد که امروز منتشر می‌شود."""
    old = _P2_REAL_LINE
    new = core._repair_control_chars(old)

    assert converters.parse_proxy(old) == converters.parse_proxy(new), \
        "ترمیم، تجزیهٔ مبدل را عوض کرد"
    assert converters.build_clash_yaml([old]) == converters.build_clash_yaml([new]), \
        "خروجیِ clash عوض شد ⇒ ریزشِ قابلِ مشاهده برای کاربر"
    assert converters.build_singbox_json([old]) == converters.build_singbox_json([new]), \
        "خروجیِ sing-box عوض شد ⇒ ریزشِ قابلِ مشاهده برای کاربر"

    # و اثباتِ اینکه این نود واقعاً در خروجیِ مبدل هست (وگرنه آزمونِ بالا
    # می‌توانست با «هر دو خالی» هم پاس شود — سبزِ توخالی).
    y = converters.build_clash_yaml([new])
    assert "37.32.27.224" in y, \
        "نود در clash نیست ⇒ فرضِ «مبدل prefix را دور می‌اندازد ولی نود را نگه می‌دارد» غلط است"


# ══════════════════════════════════════════════════════════════════════════════
# فاز P3 — زنجیرهٔ تأمین: هر باینریِ دانلودشده باید checksum داشته باشد
# ══════════════════════════════════════════════════════════════════════════════
# pinِ نسخه تنها می‌گوید «کدام تگ»، نه «کدام بایت»؛ در GitHub می‌توان یک release
# را حذف و همان تگ را با محتوایِ دیگری منتشر کرد. sing-box و mihomo همان
# باینری‌هایی‌اند که خروجیِ منتشرشده را **اعتبارسنجی** می‌کنند، پس اگر جای‌شان
# چیزِ دیگری اجرا شود، همهٔ اعتبارسنجی‌های پایین‌دست بی‌معنا می‌شوند.
#
# این آزمون‌ها عمداً «قاعده‌محور»اند نه «فهرست‌محور»: هر دانلودِ **تازه‌ای** که در
# آینده افزوده شود و checksum نداشته باشد، همین‌جا می‌شکند.

#: بررسیِ sha256 بدونِ regex — ماژولِ `re` در این فایل import نشده است و
#: افزودنِ import سراسری برای یک بررسیِ ساده، تغییرِ بی‌دلیل است.
def _p3_is_sha256(value: str) -> bool:
    value = str(value)
    return len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _p3_download_steps() -> list:
    """(نام، بدنهٔ run)ِ هر گامی که از releases دانلود می‌کند — از YAMLِ پارس‌شده."""
    doc = yaml.safe_load(_workflow_text())
    found = []
    for job in doc.get("jobs", {}).values():
        for step in job.get("steps", []) or []:
            run = step.get("run") or ""
            if "releases/download/" in run:
                found.append((step.get("name") or "<unnamed>", run))
    return found


def test_zzz_p3_sha256_matcher_accepts_and_rejects_correctly():
    """خود-آزمونِ سنجه: سنجه‌ای که همه‌چیز را بپذیرد، چیزی نمی‌سنجد."""
    assert _p3_is_sha256("f48703461a15476951ac4967cdad339d986f4b8096b4eb3ff0829a500502d697")
    assert not _p3_is_sha256("F48703461A15476951AC4967CDAD339D986F4B8096B4EB3FF0829A500502D697"), \
        "حروفِ بزرگ باید رد شوند (sha256sum خروجیِ کوچک می‌دهد)"
    assert not _p3_is_sha256("abc123"), "طولِ کوتاه باید رد شود"
    assert not _p3_is_sha256("g" * 64), "کاراکترِ غیرِ hex باید رد شود"
    assert not _p3_is_sha256(""), "رشتهٔ خالی باید رد شود"


def test_zzz_p3_every_binary_download_in_the_workflow_is_checksum_verified():
    """هر گامی که باینری دانلود می‌کند باید sha256 را بسنجد و روی عدمِ تطابق بمیرد."""
    # خود-آزمونِ تشخیص‌دهنده: یک گامِ ساختگیِ بی‌checksum باید «مشکوک» شمرده شود.
    fake = "curl -fsSL https://x/releases/download/v1/foo.tgz -o /tmp/f\n"
    assert "releases/download/" in fake, "تشخیص‌دهندهٔ دانلود کار نمی‌کند"
    assert "sha256sum" not in fake, "پیش‌شرطِ خود-آزمون نقض شد"

    steps = _p3_download_steps()
    # اگر روزی این صفر شود، آزمون «همیشه سبز» می‌شد — سبزِ توخالی.
    assert len(steps) >= 2, \
        f"گامِ دانلودی پیدا نشد ⇒ آزمون بی‌اثر شده است (یافته‌ها: {len(steps)})"

    for name, run in steps:
        assert "sha256sum" in run, \
            f"گامِ «{name}» باینری دانلود می‌کند ولی checksum نمی‌سنجد"
        assert "exit 1" in run, \
            f"گامِ «{name}» checksum می‌سنجد ولی عدمِ تطابق را کشنده نکرده است"


def test_zzz_p3_installer_actually_uses_every_checksum_it_declares():
    """هر sha256ِ اعلام‌شده باید در بدنهٔ گام **استفاده** شود.

    یک hashِ اعلام‌شده و بی‌استفاده، کلاسیک‌ترین «سبزِ توخالی» است: در فایل
    دیده می‌شود، در عمل هیچ چیز را تأیید نمی‌کند.
    """
    doc = yaml.safe_load(_workflow_text())
    steps = [s for job in doc.get("jobs", {}).values()
             for s in (job.get("steps", []) or [])
             if any(k.endswith("_SHA256") for k in (s.get("env") or {}))]
    assert steps, "هیچ گامی sha256 اعلام نکرده است"

    for step in steps:
        run = step.get("run") or ""
        name = step.get("name") or "<unnamed>"
        declared = {k: v for k, v in step["env"].items() if k.endswith("_SHA256")}
        for key, value in declared.items():
            assert _p3_is_sha256(value), \
                f"{name}: {key} یک sha256ِ معتبرِ ۶۴رقمیِ کوچک نیست: {value!r}"
            assert f"${key}" in run or f"${{{key}}}" in run, \
                f"{name}: {key} اعلام شده ولی هرگز استفاده نمی‌شود"

        # آرشیو و باینری نباید یک hash داشته باشند (دامِ copy-paste).
        values = list(declared.values())
        assert len(set(values)) == len(values), \
            f"{name}: دو sha256ِ یکسان اعلام شده ⇒ احتمالاً copy-paste: {declared}"


def test_zzz_p3_singbox_and_mihomo_verify_archive_before_extract_and_binary_before_install():
    """ترتیب حیاتی است، نه فقط حضورِ checksum."""
    doc = yaml.safe_load(_workflow_text())
    step = next((s for job in doc.get("jobs", {}).values()
                 for s in (job.get("steps", []) or [])
                 if "sing-box" in (s.get("name") or "")), None)
    assert step is not None, "گامِ نصبِ sing-box/mihomo پیدا نشد"

    env, run = step.get("env") or {}, step.get("run") or ""
    for key in ("SING_BOX_TGZ_SHA256", "SING_BOX_BIN_SHA256",
                "MIHOMO_GZ_SHA256", "MIHOMO_BIN_SHA256"):
        assert key in env, f"{key} اعلام نشده است"

    # تأییدِ آرشیو باید **پیش از** استخراج بیاید: باز کردنِ آرشیوِ تأییدنشده
    # یعنی دادنِ ورودیِ نامعتمد به tar/gunzip.
    for archive_key, extract_cmd in (("SING_BOX_TGZ_SHA256", "tar -xzf"),
                                     ("MIHOMO_GZ_SHA256", "gunzip")):
        pos_verify, pos_extract = run.find(archive_key), run.find(extract_cmd)
        assert pos_verify != -1 and pos_extract != -1, \
            f"{archive_key} یا «{extract_cmd}» در بدنه نیست"
        assert pos_verify < pos_extract, (
            f"تأییدِ آرشیو ({archive_key}) **پس از** استخراج ({extract_cmd}) "
            "آمده ⇒ ورودیِ نامعتمد به استخراج‌کننده داده می‌شود")

    # و تأییدِ باینری باید پیش از install بیاید.
    for bin_key, tool in (("SING_BOX_BIN_SHA256", "sing-box"),
                          ("MIHOMO_BIN_SHA256", "mihomo")):
        pos_verify = run.find(bin_key)
        pos_install = run.find(f"$HOME/.local/bin/{tool}")
        assert pos_verify != -1 and pos_install != -1, \
            f"{bin_key} یا installِ {tool} در بدنه نیست"
        assert pos_verify < pos_install, \
            f"تأییدِ باینریِ {tool} پس از install آمده است"


# ══════════════════════════════════════════════════════════════════════════════
# فازِ HD — سازگاریِ Hiddify (۲۰۲۶-۰۸-۰۲)
# ══════════════════════════════════════════════════════════════════════════════
# گزارشِ میدانیِ مالکِ مخزن: «ساب top100 را روی گوشی با آخرین نسخهٔ Hiddify تست
# کردم، وصل نشد و ارورِ failed to start background core داد.»
#
# بازتولید و ریشه‌یابی با **خودِ باینریِ رسمیِ hiddify-core v4.1.0** (همان هسته‌ای
# که داخلِ اپ اجرا می‌شود) روی خروجیِ زندهٔ همین مخزن انجام شد. سه نقص پیدا شد و
# هر سه با اجرا — نه با استدلال — تأیید شدند:
#
#   ۱) `packetEncoding=none` در ۲۷ خطِ vless ⇒ `panic: unknown value` در
#      `protocol/vless/outbound.go:86` ⇒ **کلِ** پروفایل ساقط (exit 2).
#   ۲) دنبالهٔ `ssr://` در متنِ اشتراک ⇒ `spliter.go` آن را به تکهٔ قبلی می‌چسباند
#      و نامِ یک نودِ سالم را آلوده می‌کند (نقصِ خاموش، exit 0).
#   ۳) نودِ `ssr` در `clash.yaml` ⇒ `clash2singbox` خطا انباشته می‌کند و
#      `parser.go:102` آن را کشنده می‌گیرد ⇒ کلِ فایل ساقط (exit 1).
#
# تست‌های زیر هر سه قاعده را قفل می‌کنند. اعدادِ ذکرشده اندازه‌گیریِ واقعی‌اند.


def _hd_vless(query: str, frag: str = "T") -> str:
    return f"vless://uuid-1@example.com:443?{query}#{frag}"


def _hd_vmess(obj: dict, frag: str = "") -> str:
    enc = base64.b64encode(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    ).decode()
    return "vmess://" + enc + frag


def _hd_vmess_obj(line: str) -> dict:
    body = line[len("vmess://"):].split("#")[0]
    return json.loads(base64.b64decode(body + "=" * (-len(body) % 4)).decode())


# ── ۱) نرمال‌سازیِ packet_encoding ────────────────────────────────────────────

def test_zzz_hd_packet_encoding_none_is_stripped_from_vless():
    """`none` در sing-box وجود ندارد و باعثِ panic می‌شود ⇒ باید حذف شود."""
    got = core._normalize_packet_encoding(
        _hd_vless("type=ws&packetEncoding=none&sni=a.example"))
    assert got == _hd_vless("type=ws&sni=a.example")
    assert "packetEncoding" not in got


def test_zzz_hd_packet_encoding_supported_values_are_preserved_byte_for_byte():
    """`xudp` و `packetaddr` تنها مقادیرِ رسیدنی از راهِ URL‌اند و باید بمانند.

    اندازه‌گیریِ زنده: ۱۲۴ خط `packetEncoding=xudp` داشتند و هیچ‌کدام نباید
    تغییر کنند — churnِ بی‌دلیل یعنی بازنویسیِ فایل در هر دور.
    """
    for val in ("xudp", "packetaddr"):
        ln = _hd_vless(f"type=ws&packetEncoding={val}&sni=a")
        assert core._normalize_packet_encoding(ln) == ln, val


def test_zzz_hd_packet_encoding_key_normalisation_matches_ray2sing():
    """کلید در ray2sing `ToLower` + حذفِ `_` می‌شود، ولی **مقدار** عیناً می‌ماند.

    منبع: `ray2sing/url_schema.go::ParseUrl` →
        data.Params[strings.ReplaceAll(strings.ToLower(key), "_", "")] = …
    پس `PACKET_ENCODING` همان کلید است، ولی `XUDP` مقدارِ دیگری است و
    sing-box آن را نمی‌شناسد.
    """
    # کلید: هر املایی که به `packetencoding` نرمال شود
    for key in ("packetEncoding", "PacketEncoding", "PACKET_ENCODING",
                "packet_encoding", "p_a_c_k_e_t_e_n_c_o_d_i_n_g"):
        ln = _hd_vless(f"a=1&{key}=none&b=2")
        assert core._normalize_packet_encoding(ln) == _hd_vless("a=1&b=2"), key
    # مقدار: حساس به حروف ⇒ `XUDP` پشتیبانی‌شده نیست
    assert core._normalize_packet_encoding(
        _hd_vless("a=1&packetEncoding=XUDP")) == _hd_vless("a=1")
    # مقدارِ percent-encode شده باید decode و سپس داوری شود
    assert core._normalize_packet_encoding(
        _hd_vless("a=1&packetEncoding=%6eone")) == _hd_vless("a=1")
    assert core._normalize_packet_encoding(
        _hd_vless("a=1&packetEncoding=%78udp")) == _hd_vless(
            "a=1&packetEncoding=%78udp")


def test_zzz_hd_packet_encoding_repeated_keys_follow_go_join_semantics():
    """`url.Values` مقادیرِ یک کلید را با `,` می‌چسباند ⇒ نتیجه نامعتبر است.

    و وقتی دو املای مختلف به یک کلیدِ نرمال‌شده می‌رسند، ترتیبِ پیمایشِ mapِ Go
    تصادفی است؛ پس اگر **هر کدام** نامعتبر باشد، همه حذف می‌شوند تا نتیجه
    قطعی بماند.
    """
    assert core._normalize_packet_encoding(
        _hd_vless("packetEncoding=xudp&packetEncoding=none")) == \
        "vless://uuid-1@example.com:443#T"
    assert core._normalize_packet_encoding(
        _hd_vless("packetEncoding=xudp&packet_encoding=none")) == \
        "vless://uuid-1@example.com:443#T"
    # …ولی وقتی هر دو معتبرند، هیچ ابهامی نیست و دست نمی‌خورند.
    both_ok = _hd_vless("packetEncoding=xudp&packet_encoding=packetaddr")
    assert core._normalize_packet_encoding(both_ok) == both_ok


def test_zzz_hd_packet_encoding_go_parsequery_skips_are_left_untouched():
    """جفتی که Go اصلاً وارد map نمی‌کند، برای ray2sing نامرئی است ⇒ بی‌خطر.

    `net/url.parseQuery`: جفتِ حاویِ `;` را رد می‌کند و خطای `QueryUnescape`
    (مثلاً `%zz`) هم باعثِ `continue` می‌شود. چون این‌ها به هسته نمی‌رسند،
    دست‌کاری‌شان فقط churn است.
    """
    for q in ("a=1&packetEncoding=%zz", "a=1&packetEncoding=none;x",
              "a=1&packet%zzEncoding=none"):
        ln = _hd_vless(q)
        assert core._normalize_packet_encoding(ln) == ln, q


def test_zzz_hd_packet_encoding_only_in_query_not_in_fragment_or_other_schemes():
    """fragment نامِ نود است و هرگز پارامتر نیست؛ بقیهٔ scheme‌ها هم دست‌نخورده."""
    frag_only = "vless://uuid-1@example.com:443#packetEncoding=none"
    assert core._normalize_packet_encoding(frag_only) == frag_only
    # fragmentِ حاویِ `?` نباید کوئری تلقی شود
    assert core._normalize_packet_encoding(
        "vless://u@h:443?a=1&packetEncoding=none#tag?x=1") == \
        "vless://u@h:443?a=1#tag?x=1"
    for other in ("trojan://p@h:443?packetEncoding=none#T",
                  "ss://YWVzOnB3@h:443?packetEncoding=none#T",
                  "hysteria2://p@h:443?packetEncoding=none#T"):
        assert core._normalize_packet_encoding(other) == other, other


def test_zzz_hd_packet_encoding_vmess_uses_verbatim_json_key():
    """`ray2sing/vmess.go:61` کلید را **عیناً** (camelCase) از JSON می‌خواند.

    و `convertToStrings` هر مقدارِ غیررشته‌ای را با `fmt.Sprintf("%v")` به متن
    بدل می‌کند (`null` → `<nil>`)، پس فقط رشتهٔ دقیقِ xudp/packetaddr بی‌خطر است.
    اندازه‌گیریِ زنده: از ۳٬۲۵۷ خطِ vmess، **صفر** مورد این کلید را داشت ⇒ این
    شاخه امروز خاموش است و صفر churn تولید می‌کند؛ دفاعی نوشته شده است.
    """
    base_obj = {"v": "2", "ps": "n", "add": "h", "port": "443", "id": "u"}
    for bad in ("none", "", "NONE", None, 0, True):
        ln = _hd_vmess({**base_obj, "packetEncoding": bad})
        out = core._normalize_packet_encoding(ln)
        assert out != ln, bad
        obj = _hd_vmess_obj(out)
        assert "packetEncoding" not in obj, bad
        assert {k: obj[k] for k in base_obj} == base_obj, bad
    for good in ("xudp", "packetaddr"):
        ln = _hd_vmess({**base_obj, "packetEncoding": good})
        assert core._normalize_packet_encoding(ln) == ln, good
    # کلیدِ snake_case را ray2sing در vmess **نمی‌خواند** ⇒ نباید دست بخورد
    ln = _hd_vmess({**base_obj, "packet_encoding": "none"})
    assert core._normalize_packet_encoding(ln) == ln
    # fragment (اگر منبع گذاشته باشد) باید حفظ شود
    ln = _hd_vmess({**base_obj, "packetEncoding": "none"}, frag="#keep-me")
    assert core._normalize_packet_encoding(ln).endswith("#keep-me")
    # vmessِ غیر-JSON (سبکِ URI) از این مسیر رد نمی‌شود
    uri = "vmess://user@host:443?type=ws&packetEncoding=none#T"
    assert core._normalize_packet_encoding(uri) == uri


def test_zzz_hd_packet_encoding_runs_inside_the_single_ingestion_point():
    """قاعده باید در `extract_valid_lines` باشد — تنها دروازهٔ ورودیِ داده.

    اگر کسی آن را از زنجیرهٔ sanitizer بردارد، همین تست می‌شکند.
    """
    blob = "\n".join([
        _hd_vless("type=ws&packetEncoding=none&sni=a"),
        _hd_vless("type=ws&packetEncoding=xudp&sni=b", frag="U"),
        "trojan://p@h:443?packetEncoding=none#K",
    ])
    out = core.extract_valid_lines(blob)
    assert len(out) == 3
    assert "packetEncoding" not in out[0]
    assert "packetEncoding=xudp" in out[1]
    assert "packetEncoding=none" in out[2]      # trojan: بی‌ربط، دست‌نخورده
    # همان بلاب به شکلِ base64 هم باید همان نتیجه را بدهد
    b64 = base64.b64encode(blob.encode()).decode()
    assert core.extract_valid_lines(b64) == out


def test_zzz_hd_packet_encoding_is_identity_preserving_and_idempotent():
    """حذفِ پارامتر نباید هویت/برچسب/پروتکلِ نود را عوض کند.

    اندازه‌گیریِ زنده روی ۱۰٬۷۲۷ خط: ۲۷ خط تغییر کرد و در هر ۲۷ مورد
    `dedup_key`، `stable_label` و `protocol_of` **یکسان** ماندند ⇒ نه dedup
    به‌هم می‌ریزد، نه نامِ نود در هر دور جابه‌جا می‌شود.
    """
    src = _hd_vless("type=ws&packetEncoding=none&sni=a.example&fp=chrome")
    out = core._normalize_packet_encoding(src)
    assert out != src
    assert core.dedup_key(out) == core.dedup_key(src)
    assert core.stable_label(out) == core.stable_label(src)
    assert core.protocol_of(out) == core.protocol_of(src)
    assert core._normalize_packet_encoding(out) == out      # idempotent
    assert core._normalize_packet_encoding("") == ""


# ── ۲) سپرِ `#` برای scheme‌های خارج از prefixهای ray2sing ────────────────────

def test_zzz_hd_ray2sing_prefix_set_matches_the_pinned_source():
    """قفلِ مجموعهٔ prefix روی `ray2sing/convert.go` @ f58be84.

    اگر روزی کسی این مجموعه را دستکاری کند بی‌آنکه منبع را دوباره بخواند،
    سپر یا بیش‌ازحد شلیک می‌کند یا اصلاً نمی‌کند. پس عیناً تثبیت می‌شود.
    """
    expected = {
        # configTypes
        "vmess://", "vless://", "trojan://", "svmess://", "svless://",
        "strojan://", "ss://", "tuic://", "hysteria://", "hysteria2://",
        "hy2://", "ssh://", "naive://", "ssconf://", "direct://", "socks://",
        "phttp://", "phttps://", "http://", "https://", "xvmess://",
        "xvless://", "xtrojan://", "xdirect://", "mieru://", "mierus://",
        "psiphon://", "dnstt://",
        # endpointParsers
        "wg://", "wireguard://", "warp://", "awg://", "[Interface]",
    }
    assert set(core.RAY2SING_PREFIXES) == expected
    # `ssr://` عمداً بیرون است — sing-box از ۱.۶.۰ آن را حذف کرده.
    assert "ssr://" not in core.RAY2SING_PREFIXES
    # و `ss://` نجاتش نمی‌دهد، چون تطبیق عینی است.
    assert not core.is_ray2sing_prefixed("ssr://AAAA")
    assert core.is_ray2sing_prefixed("ss://AAAA")
    # تطبیق حساس به حروف است، دقیقاً مثلِ regexِ `(?m)^(?:…)`
    assert not core.is_ray2sing_prefixed("VLESS://x@h:443")


def test_zzz_hd_shield_is_inserted_once_per_maximal_run():
    """یک سپر برای هر **دنباله**، نه برای هر خط.

    چون تکهٔ `#` تا prefixِ بعدی ادامه دارد، یک سپر کلِ دنباله را می‌بلعد.
    """
    v = "vless://u@h:443#A"
    lines = [v, "ssr://a", "ssr://b", "ssr://c", v.replace("#A", "#B"),
             "ssr://d", v.replace("#A", "#C")]
    out = core.shield_unsupported_runs(lines)
    assert out.count(core.SHIELD_LINE) == 2
    assert out == [v, core.SHIELD_LINE, "ssr://a", "ssr://b", "ssr://c",
                   v.replace("#A", "#B"), core.SHIELD_LINE, "ssr://d",
                   v.replace("#A", "#C")]
    # هیچ خطی گم یا بازچینش نمی‌شود
    assert [ln for ln in out if ln != core.SHIELD_LINE] == lines


def test_zzz_hd_shield_is_idempotent_and_respects_existing_comments():
    """اگر خطِ پیشین از قبل `#`/`//` باشد، سپرِ اضافه لازم نیست.

    `expandDecodedConfig::add()` تکه‌ای را که با `#` یا `/` شروع شود دور
    می‌اندازد، پس سرآیندِ فایل خودش سپر است.
    """
    once = core.shield_unsupported_runs(["vless://u@h:443#A", "ssr://a"])
    assert core.shield_unsupported_runs(once) == once          # idempotent
    assert core.shield_unsupported_runs(["# header", "ssr://a"]) == \
        ["# header", "ssr://a"]
    assert core.shield_unsupported_runs(["// note", "ssr://a"]) == \
        ["// note", "ssr://a"]
    # خطِ تهی نه سپر می‌خواهد نه دنباله را می‌شکند
    assert core.shield_unsupported_runs(["vless://u@h:443#A", "", "ssr://a"]) \
        == ["vless://u@h:443#A", "", core.SHIELD_LINE, "ssr://a"]
    # ورودیِ بدونِ خطِ ناشناخته اصلاً تغییر نمی‌کند (صفر churn)
    clean = ["vless://u@h:443#A", "vmess://AAAA", "ss://BBBB"]
    assert core.shield_unsupported_runs(clean) == clean


def test_zzz_hd_shield_line_is_inert_for_line_based_clients():
    """سپر نباید در هیچ کلاینتی به‌عنوانِ کانفیگ خوانده شود.

    v2rayNG/v2rayN/mihomo هر سه خط‌به‌خط پارس می‌کنند و خطِ ناشناخته را رد
    می‌کنند؛ mihomo با `strings.Cut(line, "://")` تصمیم می‌گیرد، پس سپر
    عامدانه هیچ `://` ندارد.
    """
    s = core.SHIELD_LINE
    assert s.startswith("#")
    assert "://" not in s
    assert not core.is_proxy_config(s)
    assert core.protocol_of(s) in (None, "")
    assert s == s.strip() and "\n" not in s
    # و در سرِ خط، خودش یک prefixِ دورانداختنیِ ray2sing است
    assert s[0] in "#/"
    # از دروازهٔ ورودی هم رد نمی‌شود (اگر خروجیِ خودمان دوباره بلعیده شود)
    assert core.extract_valid_lines(s + "\nvless://u@h:443#A") == \
        ["vless://u@h:443#A"]


def test_zzz_hd_every_subscription_writer_applies_the_shield():
    """هیچ نویسنده‌ای نباید سپر را فراموش کند — تستِ سرتاسری روی خودِ نویسنده‌ها.

    این تست عمداً *فایلِ نوشته‌شده* را می‌خوانَد، نه تابعِ کمکی را: تنها
    چیزی که کاربر می‌بیند همان فایل است.
    """
    ssr = "ssr://" + base64.b64encode(
        b"h.example.com:8388:origin:aes-256-cfb:plain:cHcxMjM").decode()
    good = "vless://u@h.example.com:443?type=ws#A"
    lines = [good, ssr]

    def _assert_shielded(text, label):
        rows = [r for r in text.splitlines() if r.strip()]
        for i, row in enumerate(rows):
            if core.is_ray2sing_prefixed(row) or row.startswith(("#", "//")):
                continue
            assert i > 0 and rows[i - 1].startswith(("#", "//")), (label, rows)
        assert ssr in rows, label            # نود حذف نشده، فقط سپر خورده

    d = _tmpdir(prefix="hd_shield_")
    r = aggregate.CategoryResult()
    r.unique = list(lines)
    r.broken = list(lines)
    aggregate.write_category(d, "all", r)
    aggregate.write_archive(d, "all", r)
    aggregate.write_protocols(d, list(lines))

    for rel in ("all/configs.txt", "archive/all_broken.txt",
                "protocols/shadowsocksr.txt"):
        p = os.path.join(d, rel)
        assert os.path.exists(p), rel
        _assert_shielded(open(p, encoding="utf-8").read(), rel)

    # نسخهٔ base64 نباید از نسخهٔ متنی واگرا شود
    for rel in ("all/configs_base64.txt", "archive/all_broken_base64.txt",
                "protocols/shadowsocksr_base64.txt"):
        p = os.path.join(d, rel)
        assert os.path.exists(p), rel
        decoded = base64.b64decode(open(p, encoding="utf-8").read()).decode()
        _assert_shielded(decoded, rel)
        assert core.SHIELD_LINE in decoded, rel

    # و مسیرِ pipeline (سطل‌های verified/fast/secure + top100)
    d2 = _tmpdir(prefix="hd_shield2_")
    buckets = {c: list(lines) for c in pipeline.CATEGORIES}
    buckets["top"] = list(lines)
    buckets["stats"] = {
        "rounds": 1, "verified": len(lines), "fast": len(lines),
        "secure": len(lines), "flaky_pct": 0.0, "fast_threshold_ms": 500,
        "top_short_by": 0,
    }
    written = pipeline.write_buckets(d2, buckets)
    checked = 0
    for key, path in written.items():
        if not (path.endswith("configs.txt") or path.endswith("top100.txt")):
            continue
        _assert_shielded(open(path, encoding="utf-8").read(), key)
        checked += 1
    assert checked == len(pipeline.CATEGORIES) + 1, written


# ── ۳) ssr هرگز در clash.yaml ────────────────────────────────────────────────

def test_zzz_hd_clash_yaml_never_contains_ssr_and_neighbours_survive():
    """۲۸ نودِ ssr نباید ۲۲٬۱۹۱ نودِ سالم را گروگان بگیرند.

    ریشه: `clash2singbox/convert/convert.go` سطرِ `"ssr": "shadowsocksr"` را
    در `typeMap` کامنت کرده و برای نوعِ ناشناخته
    `jerr = errors.Join(jerr, …ErrNotSupportType…)` می‌گذارد؛
    `hiddify-core/v2/config/parser.go:102` هر خطای این تبدیل را کشنده
    می‌گیرد. اندازه‌گیریِ زنده: all/heavy/light هر سه exit 1 ⇒ پس از حذفِ ssr
    هر سه exit 0 با ۱۰٬۶۵۹ / ۹٬۰۰۹ / ۲٬۵۲۳ برون‌مسیر.
    """
    ssr = "ssr://" + base64.b64encode(
        b"h.example.com:8388:origin:aes-256-cfb:plain:cHcxMjM").decode()
    ss = ("ss://" + base64.urlsafe_b64encode(
        b"aes-256-gcm:pw@ss.example.com:8388").decode().rstrip("=") + "#SS")
    v = "vless://11111111-1111-1111-1111-111111111111@h.example.com:443?type=ws#V"
    doc = yaml.safe_load(converters.build_clash_yaml([ss, ssr, v]))
    kinds = [p["type"] for p in (doc.get("proxies") or [])]
    assert "ssr" not in kinds, kinds
    assert sorted(kinds) == ["ss", "vless"], kinds
    assert "ssr" not in converters.build_clash_yaml([ss, ssr, v])
    # و نودِ ssr همچنان در مسیرِ متنی منتشر می‌شود (mihomo آن را می‌فهمد)
    assert core.extract_valid_lines(ssr) == [ssr]
    assert core.protocol_of(ssr) == "shadowsocksr"


# ══════════════════════════════════════════════════════════════════════════════
# فازِ HDR — سرآیندِ درون‌فایلیِ Hiddify  +  تکمیلِ index.json
# ══════════════════════════════════════════════════════════════════════════════
# دو خواستهٔ مالک:
#   ۱) Hiddify باید عنوان/بازهٔ به‌روزرسانی/لینکِ پشتیبانی را از خودِ فایل بخواند.
#   ۲) index.json باید `verified`/`fast`/`secure`/`top100` را هم تبلیغ کند.
#
# هر ادعای زیر **اندازه‌گیری شده**، نه استدلال‌شده:
#   • یک replicaِ کلمه‌به‌کلمهٔ Go از `parseHeadersFromContent` + `Parse` ساخته
#     و اجرا شد ⇒ هر ۵ کلید خوانده می‌شوند؛ عنوان `@Raydikalx — ALL`؛
#     UpdateInterval = 3٬600٬000ms؛ SupportUrl و WebPageUrl هر دو پر.
#   • هستهٔ رسمیِ Hiddify روی ۷ جفت فایل (متن/base64/yaml، پیش و پس از سرآیند)
#     اجرا شد ⇒ شمارشِ برون‌مسیرها **دقیقاً برابر**: 10613/10613، 1045/1045،
#     628/628، 702/702، 100/100، 10613/10613، 10591/10591.
#   • `yaml.safe_load` پیش و پس از سرآیند برابر بود (۱۰٬۵۸۶ پروکسی).
#   • `json.loads(header + singbox.json)` می‌شکند ⇒ به همین دلیل singbox.json
#     سرآیند نمی‌گیرد.
#
# تابعِ زیر پورتِ **کلمه‌به‌کلمهٔ** الگوریتمِ Hiddify است. عمداً از اسکریپت‌های
# پروژه استفاده نمی‌کند تا اگر کسی فردا `hiddify_profile_header` را عوض کرد،
# این آزمون‌ها از دیدِ **خودِ Hiddify** شکست بخورند، نه از دیدِ خودمان.

#: ۲۳ کلیدِ `overridable:"true"` از `hcfull/v2/config/hiddify_option.go`.
#: هر کلیدی که سرآیندهای ما تولید می‌کنند باید **بیرونِ** این مجموعه باشد،
#: وگرنه ناخواسته تنظیماتِ کاربر را بازنویسی می‌کنیم.
_HD_OVERRIDABLE = frozenset("""
balancer-strategy block-ads connection-test-url connection-test-urls
direct-dns-address direct-dns-domain-strategy enable enable-fragment
enable-full-config enable-padding fragment-size fragment-sleep max-streams
mixed-sni-case mux padding padding-size protocol remote-dns-address
remote-dns-domain-strategy rules url-test-interval use-xray-core-when-possible
""".split())


def _hd_headers(content: str):
    """پورتِ کلمه‌به‌کلمهٔ `parseHeadersFromContent` (profile_parser.go:153-181).

    گام‌ها دقیقاً همان‌اند: `safeDecodeBase64` → `SplitN(.., "\\n", 30)` →
    حلقهٔ `i < len(lines)-1` (یعنی **آخرین** پاره نادیده گرفته می‌شود) →
    شرطِ `#`/`//` → `Index(":")` → ردِ `//` بعد از کولن → TrimPrefix/ToLower.
    """
    try:
        # ⚠️ دامِ سنجیده‌شده: `base64.StdEncoding.DecodeString`ِ Go کاراکترهای
        #    `\n` و `\r` را **نادیده می‌گیرد**، ولی `b64decode(validate=True)`ِ
        #    پایتون آن‌ها را خطا می‌داند. اگر این تفاوت جبران نشود، این پورت
        #    روی فایل‌های base64ِ دارای newlineِ انتهایی (که `_write_lines`
        #    می‌سازد) اشتباهاً می‌گوید «سرآیند ندارد».
        #    با یک هارنسِ Go اندازه‌گیری شد: هر چهار حالتِ بدون‌newline /
        #    `\n`ِ انتهایی / `\r\n`ِ انتهایی / `\n`ِ ابتدایی ⇒ decoded=true.
        cleaned = content.replace("\r", "").replace("\n", "")
        decoded = base64.b64decode(cleaned.encode("utf-8"),
                                   validate=True).decode("utf-8")
    except Exception:  # noqa: BLE001 — دقیقاً مثلِ Go: خطا ⇒ همان ورودی
        decoded = content
    out = {}
    parts = decoded.split("\n", 29)          # SplitN(n=30) ⇒ حداکثر ۳۰ پاره
    for line in parts[:-1]:                  # i < len(lines)-1
        if not (line.startswith("#") or line.startswith("//")):
            continue
        index = line.find(":")
        if index == -1:
            continue
        if len(line) <= index + 1 or line[index + 1] == "/":
            continue
        key = _hd_trim_prefix(line[:index], "#").lower().strip()
        key = _hd_trim_prefix(key, "//").strip()
        value = line[index + 1:].strip()
        if value != "":
            out[key] = value             # مثلِ Go: کلیدِ تکراری بازنویسی می‌شود
    return out


def _hd_trim_prefix(s: str, prefix: str) -> str:
    """معادلِ `strings.TrimPrefix` — فقط **یک** بار و فقط از ابتدا."""
    return s[len(prefix):] if s.startswith(prefix) else s


def test_zzz_hdr_block_has_exactly_the_five_documented_keys():
    """بلوک باید همان ۵ کلیدِ مستندشده را بدهد — نه کمتر، نه بیشتر."""
    blk = core.hiddify_profile_header("ALL")
    assert blk.endswith("\n"), "بلوک باید با newline تمام شود تا قابلِ چسباندن باشد"
    lines = blk.rstrip("\n").split("\n")
    assert len(lines) == 5, lines
    got = _hd_headers(blk + "vless://x@h:443#n\n")
    assert set(got) == set(core.HIDDIFY_HEADER_KEYS), (set(got), core.HIDDIFY_HEADER_KEYS)
    # ترتیبِ اعلام‌شده هم باید همان ترتیبِ واقعیِ خطوط باشد
    assert [ln.split(":", 1)[0].lstrip("#") for ln in lines] == list(core.HIDDIFY_HEADER_KEYS)


def test_zzz_hdr_values_are_what_hiddify_will_actually_show():
    """مقادیر از دیدِ خودِ Hiddify سنجیده می‌شوند، نه از دیدِ ما."""
    got = _hd_headers(core.hiddify_profile_header("TOP 100") + "x\n")
    assert got["profile-title"] == f"{core.BRAND_CHANNEL} — TOP 100", got
    # `Parse` مقدار را با ParseDuration(v+"h") می‌خواند ⇒ باید عددِ برهنه باشد
    iv = got["profile-update-interval"]
    assert float(iv) > 0, iv
    assert not iv.endswith(("h", "m", "s")), f"واحد نباید نوشته شود: {iv!r}"
    # `subscription-userinfo` دروازهٔ آن دو URL است (Parse خطوط ۸۰-۸۷)
    assert "subscription-userinfo" in got, got
    assert got["support-url"] == core.SUPPORT_URL
    assert got["profile-web-page-url"] == core.PROJECT_URL
    for u in (got["support-url"], got["profile-web-page-url"]):
        p = urllib.parse.urlparse(u)
        assert p.scheme in ("http", "https") and p.netloc, u


def test_zzz_hdr_total_and_expire_are_zero_meaning_unlimited():
    """`total=0`/`expire=0` در Hiddify به «نامحدود» نگاشت می‌شوند.

    اگر کسی عددِ واقعی بگذارد، کاربر سهمیه/انقضای دروغین می‌بیند — و این
    اشتراک نه سهمیه دارد نه انقضا.
    """
    info = _hd_headers(core.hiddify_profile_header("ALL") + "x\n")["subscription-userinfo"]
    kv = dict(p.strip().split("=", 1) for p in info.split(";") if "=" in p)
    assert kv["total"] == "0" and kv["expire"] == "0", kv
    assert set(kv) == {"upload", "download", "total", "expire"}, kv


def test_zzz_hdr_keys_never_collide_with_hiddify_overridable_options():
    """هیچ کلیدی نباید تنظیماتِ `overridable` کاربر را بازنویسی کند.

    `GetOverridableHiddifyOptions` تنها کلیدهای دارای تگِ `overridable:"true"`
    را می‌خواند؛ بقیه کاملاً بی‌اثرند. این آزمون تلاقی را ممنوع می‌کند.
    """
    assert not (set(core.HIDDIFY_HEADER_KEYS) & _HD_OVERRIDABLE)


def test_zzz_hdr_existing_comment_heads_are_inert_for_hiddify():
    """سرآیندهای توضیحیِ موجود (`# criterion:` و…) نباید معنی‌دار شوند.

    اندازه‌گیریِ زنده روی فایل‌های منتشرشده کلیدهای
    `criterion`/`measured`/`note`/`line between runs` را داد — هیچ‌کدام در
    فهرستِ overridable نیستند و هیچ‌کدام یکی از ۵ کلیدِ ما نیستند.
    """
    head = ("# @Raydikalx — SECURE — 3 configs\n"
            "# criterion: verified AND forward secrecy — the session key comes\n"
            "# note: this repo is PUBLIC. A pre-shared-key protocol such as\n"
            "# the median is used because configs cross this line between runs: 34.4%\n")
    got = _hd_headers(head + "vless://x@h:443#n\n")
    assert not (set(got) & _HD_OVERRIDABLE), got
    assert not (set(got) & set(core.HIDDIFY_HEADER_KEYS)), got


def test_zzz_hdr_survives_the_29_line_scan_window_in_every_output():
    """Hiddify فقط ۲۹ خطِ نخست را می‌بیند؛ بلوک باید همیشه داخلش بماند.

    اندازه‌گیری شد: با ۳۰ خط padding همهٔ سرآیندها ناپدید می‌شوند و با ۲۳ خط
    هنوز خوانده می‌شوند. پس این یک مرزِ واقعی است، نه احتیاطِ تزئینی.
    """
    blk = core.hiddify_profile_header("ALL")
    # مرزِ منفی: اگر بلوک را عقب بیندازیم واقعاً گم می‌شود
    assert _hd_headers("\n".join(["# pad"] * 30) + "\n" + blk + "x\n") == {}
    # و در جایگاهِ درست (خطِ اول) خوانده می‌شود
    assert set(_hd_headers(blk + "x\n")) == set(core.HIDDIFY_HEADER_KEYS)


def _hdr_sample_lines():
    return [
        "vless://11111111-1111-1111-1111-111111111111@h1.example.com:443?type=tcp#A | @Raydikalx | AAAAAA",
        "trojan://pw@h2.example.com:443?sni=h2.example.com#B | @Raydikalx | BBBBBB",
        "ss://" + base64.urlsafe_b64encode(b"aes-256-gcm:pw@h3.example.com:8388").decode().rstrip("=") + "#C | @Raydikalx | CCCCCC",
    ]


def test_zzz_hdr_aggregate_writes_headers_into_txt_b64_yaml_but_not_json():
    """مسیرِ aggregate: هر سه فرمتِ اشتراک سرآیند می‌گیرند، JSON نه."""
    import tempfile
    lines = _hdr_sample_lines()
    r = aggregate.CategoryResult()
    r.unique = list(lines)
    with tempfile.TemporaryDirectory() as d:
        aggregate.write_category(d, "all", r)

        txt = open(os.path.join(d, "all", "configs.txt"), encoding="utf-8").read()
        assert set(_hd_headers(txt)) >= set(core.HIDDIFY_HEADER_KEYS), _hd_headers(txt)
        assert txt.startswith("#profile-title:"), txt[:80]
        # سرآیندِ توضیحیِ قدیمی نباید حذف شده باشد (رگرسیون)
        assert "# @Raydikalx — ALL — 3 unique configs" in txt

        raw_b64 = open(os.path.join(d, "all", "configs_base64.txt"), encoding="utf-8").read()
        assert "#" not in raw_b64, "سرآیند باید *درونِ* payload باشد، نه بیرونش"
        assert set(_hd_headers(raw_b64)) >= set(core.HIDDIFY_HEADER_KEYS)
        decoded = base64.b64decode(raw_b64).decode("utf-8")
        assert decoded.startswith("#profile-title:"), decoded[:80]
        # base64 و متن نباید در کانفیگ‌ها واگرا شوند
        assert [ln for ln in decoded.split("\n")
                if ln.startswith(("vless://", "trojan://", "ss://"))] == lines

        y = open(os.path.join(d, "all", "clash.yaml"), encoding="utf-8").read()
        assert set(_hd_headers(y)) >= set(core.HIDDIFY_HEADER_KEYS)
        # و مهم‌تر: معنیِ YAML عوض نشده باشد
        assert yaml.safe_load(y) == yaml.safe_load(converters.build_clash_yaml(lines))

        sb_path = os.path.join(d, "all", "singbox.json")
        sb = open(sb_path, encoding="utf-8").read()
        assert not sb.lstrip().startswith("#"), "singbox.json نباید کامنت بگیرد"
        json.loads(sb)                      # باید JSONِ معتبر بماند
        assert _hd_headers(sb) == {}, _hd_headers(sb)


def test_zzz_hdr_protocol_files_get_headers_labelled_by_protocol():
    """فایل‌های `protocols/*` هم اشتراک‌اند و باید سرآیند بگیرند."""
    import tempfile
    lines = _hdr_sample_lines()
    with tempfile.TemporaryDirectory() as d:
        aggregate.write_protocols(d, lines)
        p = os.path.join(d, "protocols", "vless.txt")
        assert os.path.exists(p)
        got = _hd_headers(open(p, encoding="utf-8").read())
        assert set(got) >= set(core.HIDDIFY_HEADER_KEYS), got
        assert got["profile-title"].endswith("VLESS"), got["profile-title"]
        b = open(os.path.join(d, "protocols", "vless_base64.txt"), encoding="utf-8").read()
        assert "#" not in b
        assert set(_hd_headers(b)) >= set(core.HIDDIFY_HEADER_KEYS)


def test_zzz_hdr_archive_files_never_get_a_profile_header():
    """`archive/*` آرتیفکتِ عیب‌یابی است، نه اشتراک — نباید تبلیغ شود."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        r = aggregate.CategoryResult()
        r.broken = ["vmess://@@broken@@", "not-a-uri"]
        aggregate.write_archive(d, "all", r)
        for rel in ("archive/all_broken.txt", "archive/all_broken_base64.txt"):
            p = os.path.join(d, rel)
            if not os.path.exists(p):
                continue
            body = open(p, encoding="utf-8").read()
            assert not (set(_hd_headers(body)) & set(core.HIDDIFY_HEADER_KEYS)), rel


def _hdr_buckets(lines):
    b = {c: list(lines) for c in pipeline.CATEGORIES}
    b["top"] = list(lines)
    b["stats"] = {"rounds": 1, "verified": len(lines), "fast": len(lines),
                  "secure": len(lines), "flaky_pct": 0.0,
                  "fast_threshold_ms": 500, "top_short_by": 0}
    return b


def test_zzz_hdr_pipeline_buckets_and_top100_get_correct_labels():
    """هر سطلِ آبشاری برچسبِ **خودش** را بگیرد، نه برچسبِ سطلِ دیگر.

    ⚠️ ادعای دقیق: این آزمون **برچسبِ درست** را قفل می‌کند، ولی دامِ
    late-bindingِ lambda را نمی‌گیرد — چون آن lambdaها در همان تکرارِ حلقه
    اجرا می‌شوند و late-binding اصلاً بروز نمی‌کند. با mutation test سنجیده
    شد: حذفِ `head=hh[cat]` هیچ آزمونی را نمی‌شکند. آن default-argument
    دفاعِ آینده‌نگر است، نه رفعِ باگِ امروز.
    """
    import tempfile
    lines = _hdr_sample_lines()
    with tempfile.TemporaryDirectory() as d:
        pipeline.write_buckets(d, _hdr_buckets(lines))
        for cat in pipeline.CATEGORIES:
            txt = open(os.path.join(d, cat, "configs.txt"), encoding="utf-8").read()
            got = _hd_headers(txt)
            assert set(got) >= set(core.HIDDIFY_HEADER_KEYS), (cat, got)
            assert got["profile-title"].endswith(cat.upper()), (cat, got["profile-title"])
            assert txt.startswith("#profile-title:"), (cat, txt[:60])

            b = open(os.path.join(d, cat, "configs_base64.txt"), encoding="utf-8").read()
            assert "#" not in b, cat
            assert _hd_headers(b)["profile-title"].endswith(cat.upper()), cat

            y = open(os.path.join(d, cat, "clash.yaml"), encoding="utf-8").read()
            assert _hd_headers(y)["profile-title"].endswith(cat.upper()), cat
            assert yaml.safe_load(y) == yaml.safe_load(converters.build_clash_yaml(lines))

            sb = open(os.path.join(d, cat, "singbox.json"), encoding="utf-8").read()
            json.loads(sb)
            assert _hd_headers(sb) == {}, cat

        top = open(os.path.join(d, "top100.txt"), encoding="utf-8").read()
        assert _hd_headers(top)["profile-title"].endswith(f"TOP {len(lines)}"), top[:80]


def test_zzz_hdr_header_does_not_change_the_config_payload():
    """سرآیند نباید حتی یک کانفیگ را جابه‌جا/حذف کند (ناوردای بی‌اثری)."""
    import tempfile
    lines = _hdr_sample_lines()
    with tempfile.TemporaryDirectory() as d:
        pipeline.write_buckets(d, _hdr_buckets(lines))
        body = open(os.path.join(d, "verified", "configs.txt"), encoding="utf-8").read()
        payload = [ln for ln in body.split("\n") if ln and not ln.startswith("#")]
        assert payload == lines, payload


def test_zzz_hdr_project_and_support_urls_cannot_drift():
    """قفلِ واگرایی: URLها باید با ثابت‌های واقعیِ مخزن یکی بمانند.

    `core` نمی‌تواند `aggregate` را import کند (حلقهٔ import)، پس به‌جای
    اتصالِ کد، اینجا قفل می‌شود.
    """
    assert core.PROJECT_URL == f"https://github.com/{aggregate.GH_USER}/{aggregate.GH_REPO}", (
        core.PROJECT_URL, aggregate.GH_USER, aggregate.GH_REPO)
    assert core.SUPPORT_URL == "https://t.me/" + core.BRAND_CHANNEL.lstrip("@").lower(), (
        core.SUPPORT_URL, core.BRAND_CHANNEL)


# ── index.json: تبلیغِ دسته‌های آبشاری ────────────────────────────────────────

def _idx_seed(out_dir, *, primary="https://raw.example.com/u/r/main",
              mirror="https://cdn.example.com/gh/u/r@main"):
    """یک index.jsonِ کمینه، دقیقاً با کلیدهایی که `build_index` می‌نویسد."""
    doc = {
        "generated_at": "2026-01-01T00:00:00Z",
        "primary_base": primary,
        "mirror_base": mirror,
        "categories": {
            c: {"unique": 1, "broken": 0, "duplicates": 0,
                "files": {"configs_txt": f"{primary}/{c}/configs.txt"}}
            for c in ("all", "heavy", "light")
        },
    }
    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    return doc


def test_zzz_idx_merge_advertises_cascade_categories_and_top100():
    import tempfile
    lines = _hdr_sample_lines()
    with tempfile.TemporaryDirectory() as d:
        before = _idx_seed(d)
        buckets = _hdr_buckets(lines)
        pipeline.write_buckets(d, buckets)
        got = pipeline.merge_index(d, buckets)
        assert got == os.path.join(d, "index.json")
        idx = json.load(open(got, encoding="utf-8"))

        assert set(idx["cascade_categories"]) == set(pipeline.CATEGORIES), idx["cascade_categories"]
        for cat in pipeline.CATEGORIES:
            blk = idx["cascade_categories"][cat]
            assert blk["unique"] == len(lines), blk
            assert blk["criterion"], f"{cat} باید معیارِ خوانا داشته باشد"
            f = blk["files"]
            # هر ۴ فایل + ۴ آینه
            for key in ("configs_txt", "configs_base64", "clash_yaml", "singbox_json"):
                assert f[key] == f"{before['primary_base']}/{cat}/" + {
                    "configs_txt": "configs.txt", "configs_base64": "configs_base64.txt",
                    "clash_yaml": "clash.yaml", "singbox_json": "singbox.json"}[key], f
                assert f[key + "_mirror"].startswith(before["mirror_base"]), f

        assert idx["top100"]["count"] == len(lines)
        assert idx["top100"]["url"] == f"{before['primary_base']}/top100.txt"
        assert idx["top100"]["url_mirror"].startswith(before["mirror_base"])


def test_zzz_idx_categories_block_is_left_byte_identical():
    """`categories` نباید حتی یک بایت عوض شود.

    دلیل تزئینی نیست: `docs/index.html` روی `Object.entries(categories)` حلقه
    می‌زند و از هر بلوکِ `files` فهرستِ لینک می‌سازد؛ و گامِ آبشار در ورک‌فلو
    `continue-on-error: true` است. اگر دسته‌های آبشاری داخلِ `categories`
    می‌رفتند، صفحهٔ داکس می‌توانست لینکِ ۴۰۴ تبلیغ کند. خلاصهٔ ورک‌فلو هم روی
    همان سه‌تاییِ ثابت حلقه می‌زند.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        before = _idx_seed(d)
        buckets = _hdr_buckets(_hdr_sample_lines())
        pipeline.write_buckets(d, buckets)
        pipeline.merge_index(d, buckets)
        idx = json.load(open(os.path.join(d, "index.json"), encoding="utf-8"))
        assert idx["categories"] == before["categories"]
        assert set(idx["categories"]) == {"all", "heavy", "light"}
        # و دسته‌های آبشاری جای دیگری‌اند
        assert set(idx["categories"]) & set(idx["cascade_categories"]) == set()


def test_zzz_idx_never_advertises_a_file_that_does_not_exist():
    """قراردادِ همیشگیِ مخزن: هر URLِ تبلیغ‌شده باید فایلِ واقعی داشته باشد."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _idx_seed(d)
        buckets = _hdr_buckets(_hdr_sample_lines())
        pipeline.write_buckets(d, buckets)
        # یکی از فایل‌ها را عمداً حذف می‌کنیم
        os.remove(os.path.join(d, "secure", "clash.yaml"))
        os.remove(os.path.join(d, "top100.txt"))
        pipeline.merge_index(d, buckets)
        idx = json.load(open(os.path.join(d, "index.json"), encoding="utf-8"))
        assert "clash_yaml" not in idx["cascade_categories"]["secure"]["files"]
        assert "clash_yaml_mirror" not in idx["cascade_categories"]["secure"]["files"]
        assert "singbox_json" in idx["cascade_categories"]["secure"]["files"]
        assert "top100" not in idx, "top100.txt نبود ولی تبلیغ شد"

        # و هر چیزی که *هست* باید واقعاً روی دیسک باشد
        base = idx["primary_base"]
        for cat, blk in idx["cascade_categories"].items():
            for key, url in blk["files"].items():
                if key.endswith("_mirror"):
                    continue
                rel = url[len(base) + 1:]
                assert os.path.exists(os.path.join(d, rel)), url


def test_zzz_idx_urls_are_built_from_the_document_not_a_second_constant():
    """ریشهٔ URL از خودِ سند خوانده می‌شود ⇒ واگرایی از ریشه ناممکن است."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _idx_seed(d, primary="https://primary.test/base",
                  mirror="https://mirror.test/base")
        buckets = _hdr_buckets(_hdr_sample_lines())
        pipeline.write_buckets(d, buckets)
        pipeline.merge_index(d, buckets)
        idx = json.load(open(os.path.join(d, "index.json"), encoding="utf-8"))
        assert idx["top100"]["url"] == "https://primary.test/base/top100.txt"
        assert idx["cascade_categories"]["fast"]["files"]["configs_txt"] == \
            "https://primary.test/base/fast/configs.txt"
        assert idx["cascade_categories"]["fast"]["files"]["configs_txt_mirror"] == \
            "https://mirror.test/base/fast/configs.txt"


def test_zzz_idx_primary_links_are_raw_and_outnumber_mirrors_in_real_shape():
    """لینکِ اصلی باید raw باشد (jsDelivr فقط آینه است) — روی ریشهٔ واقعی."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _idx_seed(d, primary=aggregate.PRIMARY_BASE, mirror=aggregate.MIRROR_BASE)
        buckets = _hdr_buckets(_hdr_sample_lines())
        pipeline.write_buckets(d, buckets)
        pipeline.merge_index(d, buckets)
        idx = json.load(open(os.path.join(d, "index.json"), encoding="utf-8"))
        for cat, blk in idx["cascade_categories"].items():
            for key, url in blk["files"].items():
                if key.endswith("_mirror"):
                    assert "cdn.jsdelivr.net" in url, (cat, key, url)
                else:
                    assert "raw.githubusercontent.com" in url, (cat, key, url)
        assert "raw.githubusercontent.com" in idx["top100"]["url"]


def test_zzz_idx_merge_is_failsafe_and_never_raises():
    """مثلِ `merge_health`: نبود/خرابیِ فایل نباید کلِ آبشار را بشکند."""
    import contextlib
    import io
    import tempfile
    def _warned(fn):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            value = fn()
        return value, buf.getvalue()

    buckets = _hdr_buckets(_hdr_sample_lines())
    with tempfile.TemporaryDirectory() as d:
        # ۱) فایل نیست
        got, warn = _warned(lambda: pipeline.merge_index(d, buckets))
        assert got is None and warn.strip(), "باید هشدار بدهد، نه استثنا"
        # ۲) JSONِ خراب
        with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        got, warn = _warned(lambda: pipeline.merge_index(d, buckets))
        assert got is None and warn.strip()
        # ۳) JSONِ معتبر ولی نه شیء
        with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as fh:
            fh.write("[1, 2, 3]")
        got, warn = _warned(lambda: pipeline.merge_index(d, buckets))
        assert got is None and warn.strip()
        # ۴) شیء هست ولی primary_base ندارد
        with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as fh:
            json.dump({"categories": {}}, fh)
        got, warn = _warned(lambda: pipeline.merge_index(d, buckets))
        assert got is None and warn.strip()


def test_zzz_idx_write_is_atomic_and_leaves_no_tmp_behind():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _idx_seed(d)
        buckets = _hdr_buckets(_hdr_sample_lines())
        pipeline.write_buckets(d, buckets)
        pipeline.merge_index(d, buckets)
        assert not os.path.exists(os.path.join(d, "index.json.tmp"))
        json.load(open(os.path.join(d, "index.json"), encoding="utf-8"))


# ══════════════════════════════════════════════════════════════════════════════
# فاز F — دروازهٔ مبدل‌ها (F-8): شکستِ clash/singbox دیگر «بی‌صدا» نیست
# ══════════════════════════════════════════════════════════════════════════════
# پیش از این، استثنای مبدل فقط لاگ می‌شد و فایل نوشته نمی‌شد. چون این فایل‌ها
# در `main` ردگیری می‌شوند و ورک‌فلو با `actions/checkout` شروع می‌شود، نسخهٔ
# **دورِ قبل** روی دیسک می‌ماند و دوباره منتشر می‌شد: کهنگیِ خاموش، نه ۴۰۴.
# سه ناوردا اینجا قفل می‌شود: (۱) حذفِ فایلِ بایات، (۲) ثبتِ ماشین‌خوان در
# health.json، (۳) پوشش fail-closed برای هر شش خروجیِ مبدل در ورک‌فلو.

def _fgate_result(lines):
    """`CategoryResult` هیچ آرگومانی نمی‌گیرد؛ فیلدها بعد از ساخت پر می‌شوند."""
    r = aggregate.CategoryResult()
    r.unique = list(lines)
    r.total_seen = len(lines)
    r.active_sources = 1
    return r


class _FgateBoom:
    """جانشینِ موقتِ مبدل‌ها + بازگردانیِ تضمینی (حتی وقتی assert بشکند).

    چرا context-manager و نه جایگذاریِ ساده: اگر آزمون در میانه fail شود،
    جایگذاریِ دستی برنمی‌گردد و **بقیهٔ ۳۳۵ آزمون** با مبدلِ خراب اجرا
    می‌شوند — یک آزمونِ شکسته به آبشاری از شکست‌های دروغین بدل می‌شود.
    """

    def __init__(self, clash=True, singbox=True):
        self.clash, self.singbox = clash, singbox

    def __enter__(self):
        self._c = converters.build_clash_yaml
        self._s = converters.build_singbox_json
        if self.clash:
            def boom_c(*a, **k):
                raise RuntimeError("clash exploded")
            converters.build_clash_yaml = boom_c
        if self.singbox:
            def boom_s(*a, **k):
                raise ValueError("singbox exploded")
            converters.build_singbox_json = boom_s
        return self

    def __exit__(self, *exc):
        converters.build_clash_yaml = self._c
        converters.build_singbox_json = self._s
        return False


def _fgate_seed(d, cats=("all", "heavy", "light")):
    """فایلِ «دورِ قبل» را می‌کارد — همان چیزی که checkout بازمی‌گرداند."""
    for cat in cats:
        os.makedirs(os.path.join(d, cat), exist_ok=True)
        with open(os.path.join(d, cat, "clash.yaml"), "w", encoding="utf-8") as fh:
            fh.write("STALE-CLASH\n")
        with open(os.path.join(d, cat, "singbox.json"), "w", encoding="utf-8") as fh:
            fh.write('{"stale": true}\n')


def test_zzz_f8_converter_failure_prunes_the_stale_file_instead_of_republishing():
    """ناوردای ۱ — فایلِ بایات باید حذف شود؛ ۴۰۴ صادق‌تر از دادهٔ کهنه است."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _fgate_seed(d)
        aggregate.CONVERT_FAILURES.clear()
        try:
            with _FgateBoom():
                aggregate.write_category(d, "heavy", _fgate_result(["vless://u@1.2.3.4:443#x"]))
            assert not os.path.exists(os.path.join(d, "heavy", "clash.yaml")), \
                "clash.yamlِ بایات حذف نشد ⇒ دادهٔ کهنه دوباره منتشر می‌شود"
            assert not os.path.exists(os.path.join(d, "heavy", "singbox.json")), \
                "singbox.jsonِ بایات حذف نشد ⇒ دادهٔ کهنه دوباره منتشر می‌شود"
            # configs.txt مستقل است و **نباید** قربانیِ شکستِ مبدل شود.
            assert os.path.exists(os.path.join(d, "heavy", "configs.txt")), \
                "شکستِ مبدل، configs.txt را هم قربانی کرد"
            # دسته‌های دیگر دست‌نخورده می‌مانند (حذف باید هدف‌مند باشد).
            assert os.path.exists(os.path.join(d, "all", "clash.yaml")), \
                "حذف به دستهٔ دیگری سرریز کرد"
        finally:
            aggregate.CONVERT_FAILURES.clear()


def test_zzz_f8_converter_failure_is_machine_readable_in_health_json():
    """ناوردای ۲ — خرابی باید در health.json دیده شود، نه فقط در لاگ.

    سه‌حالتیِ عمدی: `{}` = سنجیده و سالم، غیرخالی = خرابی، کلیدِ غایب =
    نسخهٔ قدیمیِ فایل. پس این کلید **همیشه** dict است، نه None.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _fgate_seed(d, ("light",))
        aggregate.CONVERT_FAILURES.clear()
        try:
            with _FgateBoom(clash=True, singbox=False):
                aggregate.write_category(d, "light", _fgate_result(["vless://u@1.2.3.4:443#x"]))
            rep = aggregate.build_health_report(1.0)
            gate = rep.get("converter_gate")
            assert isinstance(gate, dict), \
                f"converter_gate باید همیشه dict باشد، بود: {type(gate).__name__}"
            assert "light/clash" in gate, f"شکستِ clash ثبت نشد: {gate!r}"
            assert "light/singbox" not in gate, \
                f"مبدلِ سالم به‌اشتباه خراب ثبت شد: {gate!r}"
            assert "RuntimeError" in gate["light/clash"], \
                f"نوعِ خطا در پیام نیست: {gate['light/clash']!r}"
            # گزارش نباید به نگاشتِ زندهٔ سراسری ارجاع بدهد (کپیِ سطحی).
            aggregate.CONVERT_FAILURES["injected/after"] = "x"
            assert "injected/after" not in gate, \
                "گزارش به CONVERT_FAILURESِ زنده ارجاع می‌دهد ⇒ از زیرِ پا تغییر می‌کند"
        finally:
            aggregate.CONVERT_FAILURES.clear()


def test_zzz_f8_a_later_successful_write_clears_the_failure_flag():
    """ناوردای ۲-ب — بازیابی: دورِ سالمِ بعدی نباید خرابیِ کهنه را نشان دهد.

    بی این، یک شکستِ گذرا برای همیشه در health.json می‌ماند و مانیتورینگ
    «همیشه خراب» می‌شود — یعنی عملاً بی‌فایده.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _fgate_seed(d, ("heavy",))
        aggregate.CONVERT_FAILURES.clear()
        try:
            r = _fgate_result(["vless://u@1.2.3.4:443#x"])
            with _FgateBoom():
                aggregate.write_category(d, "heavy", r)
            assert aggregate.CONVERT_FAILURES, "شکست ثبت نشد (پیش‌شرطِ آزمون)"
            aggregate.write_category(d, "heavy", r)          # دورِ سالم
            assert aggregate.CONVERT_FAILURES == {}, \
                f"پرچمِ خرابی پس از نوشتنِ موفق پاک نشد: {aggregate.CONVERT_FAILURES!r}"
            assert aggregate.build_health_report(1.0)["converter_gate"] == {}, \
                "health.json هنوز خرابیِ برطرف‌شده را گزارش می‌کند"
            assert os.path.exists(os.path.join(d, "heavy", "clash.yaml")), \
                "فایل در دورِ سالم بازنوشته نشد"
            assert os.path.exists(os.path.join(d, "heavy", "singbox.json")), \
                "فایل در دورِ سالم بازنوشته نشد"
        finally:
            aggregate.CONVERT_FAILURES.clear()


def test_zzz_f8_publish_gate_covers_every_converter_output_not_just_all():
    """ناوردای ۳ — گاردِ fail-closed باید هر شش خروجیِ مبدل را ببیند.

    پیش‌تر فقط `all/*` پوشش داشت، پس شکستِ heavy/light بی‌مانع منتشر می‌شد.
    ایمنیِ این افزودن اجرایی اثبات شد: در بدترین حالت (دستهٔ صفرکانفیگ)
    مبدل‌ها استثنا نمی‌دهند بلکه سندِ معتبرِ کوچک می‌سازند، پس `[ -s ]`
    رد نمی‌شود و انتشار برای همیشه قفل نمی‌گردد.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, ".github", "workflows", "aggregate.yml"),
              encoding="utf-8") as fh:
        wf = fh.read()
    i = wf.index('MUST_EXIST="')
    toks = wf[i + 12:wf.index('"', i + 12)].split()
    for cat in ("all", "heavy", "light"):
        for name in ("clash.yaml", "singbox.json"):
            assert f"{cat}/{name}" in toks, \
                f"{cat}/{name} در MUST_EXIST نیست ⇒ شکستش انتشار را متوقف نمی‌کند"


def test_zzz_f8_both_converters_survive_a_zero_config_category():
    """پشتوانهٔ ایمنیِ ناوردای ۳ — بی این، افزودن به MUST_EXIST خطرناک بود.

    اگر مبدل روی ورودیِ خالی استثنا می‌داد یا رشتهٔ خالی برمی‌گرداند،
    `[ -s ]` رد می‌شد و یک دستهٔ خالی، انتشار را **برای همیشه** قفل می‌کرد.
    """
    for fn in (converters.build_clash_yaml, converters.build_singbox_json):
        out = fn([])
        assert isinstance(out, str) and out.strip(), \
            f"{fn.__name__}([]) خروجیِ خالی داد ⇒ MUST_EXIST انتشار را قفل می‌کند"
    # و سندها باید واقعاً قابلِ پارس باشند، نه فقط غیرخالی.
    import yaml as _yaml
    assert isinstance(_yaml.safe_load(converters.build_clash_yaml([])), dict)
    assert isinstance(json.loads(converters.build_singbox_json([])), dict)


def test_zzz_f9_build_index_never_advertises_a_pruned_converter_file():
    """F-9 — تبلیغ باید به واقعیتِ دیسک گره بخورد، نه به نماینده‌ها.

    این باگ **پس از** F-8 زنده شد: تا وقتی clash/singbox «همیشه» نوشته
    می‌شدند، تبلیغِ بی‌قید درست بود. حالا که دروازهٔ مبدل‌ها فایلِ بایات را
    حذف می‌کند، تبلیغِ بی‌قید یعنی ۳ لینکِ ۴۰۴ (اندازه‌گیری شد) — نقضِ
    قراردادِ خودِ مخزن که `merge_index` از قبل رعایتش می‌کند.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _fgate_seed(d)
        aggregate.CONVERT_FAILURES.clear()
        try:
            results = {}
            for cat in ("all", "heavy", "light"):
                r = _fgate_result(["vless://u@1.2.3.4:443#x"])
                r.broken = ["vmess://bad"]
                results[cat] = r
            with _FgateBoom(clash=True, singbox=False):
                for cat, r in results.items():
                    aggregate.write_category(d, cat, r)
            for cat, r in results.items():
                aggregate.write_archive(d, cat, r)
            proto_counts = aggregate.write_protocols(d, results["all"].unique)

            idx = aggregate.build_index(results, proto_counts, 1.0, d)
            base = idx["primary_base"]
            ghosts = []
            for cat, blk in idx["categories"].items():
                for key, url in blk["files"].items():
                    if key.endswith("_mirror"):
                        continue
                    rel = url[len(base) + 1:]
                    if not os.path.exists(os.path.join(d, rel)):
                        ghosts.append(f"{cat}.{key}")
            assert not ghosts, f"index.json لینکِ ۴۰۴ تبلیغ کرد: {ghosts}"
            # و کلیدِ آینه هم باید همراهِ اصلی حذف شود (از همان فایل تغذیه می‌کند)
            for cat, blk in idx["categories"].items():
                assert "clash_yaml" not in blk["files"], cat
                assert "clash_yaml_mirror" not in blk["files"], \
                    f"کلیدِ آینه بی‌همراه ماند ⇒ ۴۰۴ از مسیرِ آینه ({cat})"
                assert "singbox_json" in blk["files"], \
                    f"فایلِ سالم به‌اشتباه حذف شد ({cat})"
        finally:
            aggregate.CONVERT_FAILURES.clear()


def test_zzz_f9_build_index_is_byte_identical_on_the_healthy_path():
    """ضدِّ رگرسیون: وقتی همه‌چیز سالم است، سند نباید **هیچ** تغییری بکند.

    بی این آزمون، گاردِ F-9 می‌توانست بی‌صدا کلیدی را جا بیندازد یا ترتیب را
    بازبچیند و هر دور یک diffِ پرنویز در تاریخِ git بسازد.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        results = {}
        for cat in ("all", "heavy", "light"):
            r = _fgate_result(["vless://u@1.2.3.4:443#x"])
            r.broken = ["vmess://bad"]
            results[cat] = r
        for cat, r in results.items():
            aggregate.write_category(d, cat, r)
            aggregate.write_archive(d, cat, r)
        proto_counts = aggregate.write_protocols(d, results["all"].unique)

        aware = aggregate.build_index(results, proto_counts, 1.0, d)
        legacy = aggregate.build_index(results, proto_counts, 1.0)
        for doc in (aware, legacy):
            for k in ("updated_at", "updated_at_unix", "next_update_eta",
                      "elapsed_seconds"):
                doc[k] = "<NORM>"
        assert json.dumps(aware, ensure_ascii=False) == \
            json.dumps(legacy, ensure_ascii=False), \
            "مسیرِ سالم تغییر کرد ⇒ سندِ منتشرشده بی‌دلیل عوض می‌شود"
        # و ترتیبِ کلیدها همان «اصلی‌ها، سپس آینه‌ها» بماند
        assert list(aware["categories"]["all"]["files"]) == [
            "configs_txt", "configs_base64", "clash_yaml", "singbox_json",
            "configs_txt_mirror", "configs_base64_mirror",
            "clash_yaml_mirror", "singbox_json_mirror",
        ], list(aware["categories"]["all"]["files"])


def test_zzz_f9_out_dir_none_stays_backward_compatible():
    """`out_dir=None` یعنی «از دیسک بی‌خبرم» و باید رفتارِ قبلی را نگه دارد.

    عمداً به `True` تفسیر می‌شود نه `False`: حذفِ لینک بر پایهٔ بی‌خبری،
    سندی ناقص‌تر از سندِ امروز می‌ساخت. چهار فراخوانیِ قدیمیِ همین فایل
    (خطوطِ ۴۵۴/۴۹۲/۵۴۷/۱۲۹۶) به همین سازگاری تکیه دارند.
    """
    results = {}
    for cat in ("all", "heavy", "light"):
        r = _fgate_result(["vless://x@1.2.3.4:443#a"])
        r.broken = ["vmess://bad"]
        results[cat] = r
    idx = aggregate.build_index(results, {"vless": 1}, 1.0)
    for cat in ("all", "heavy", "light"):
        assert len(idx["categories"][cat]["files"]) == 8, \
            f"سازگاریِ عقب‌رو شکست ({cat}): {idx['categories'][cat]['files']}"


def test_zzz_f8_gate_name_does_not_collide_with_the_control_byte_gate():
    """واژگانِ پروژه: «output gate» از قبل نامِ گاردِ بایتِ کنترلی است.

    اگر کلیدِ health.json هم `output_gate` بود، مانیتورینگ نمی‌فهمید خرابی از
    بایتِ کنترلی است یا از شکستِ مبدل. این آزمون آن ابهام را قفل می‌کند.
    """
    rep = aggregate.build_health_report(1.0)
    assert "converter_gate" in rep, "کلیدِ دروازهٔ مبدل‌ها در گزارش نیست"
    assert "output_gate" not in rep, \
        "نامِ مبهم `output_gate` در health.json ظاهر شد (متعلق به گاردِ بایتِ کنترلی است)"
    assert hasattr(core, "ControlByteInOutput"), \
        "گاردِ بایتِ کنترلی حذف شده؟ آن‌گاه استدلالِ نام‌گذاری باید بازبینی شود"


# ──────────────────────────────────────────────────────────────────────────────
# F-1 — پیچ‌های محیطیِ اعتبارسنجی‌نشده در `aggregate.py`
#
# دو نقص، هر دو با اجرا اثبات‌شده (نه با خواندن):
#   الف) `AGG_FETCH_RETRIES=0` ⇒ بدنهٔ حلقه اجرا نمی‌شد ⇒ `attempt` بی‌مقدار
#        می‌ماند ⇒ `UnboundLocalError` در همان تابع.
#   ب)  `AGG_MAX_WORKERS=0` ⇒ `ValueError: max_workers must be greater than 0`
#        پیش از واکشیِ **هیچ** منبعی.
#
# هر دو کشنده بودند چون گامِ «🚀 Run aggregator» در `aggregate.yml:328-330`
# هیچ `continue-on-error` ندارد؛ یعنی کلِ دور می‌مرد.
# ──────────────────────────────────────────────────────────────────────────────

def _f1_no_network(monkey):
    """`requests.get` را با خطایی شبیهِ شبکه جایگزین می‌کند — بدونِ شبکهٔ واقعی.

    چرا نه یک پورتِ بسته: آزمون نباید به پشتهٔ شبکهٔ سندباکس تکیه کند و نباید
    چند صد میلی‌ثانیه صرفِ timeout کند.
    """
    class _Boom(Exception):
        pass

    def _fake_get(*a, **kw):
        raise _Boom("simulated network failure")

    monkey.append((aggregate.requests, "get", aggregate.requests.get))
    aggregate.requests.get = _fake_get


def _f1_no_sleep(monkey):
    """`time.sleep` را می‌بلعد و مقادیرش را برمی‌گرداند (backoff واقعی نخوابد)."""
    calls = []
    monkey.append((aggregate.time, "sleep", aggregate.time.sleep))
    aggregate.time.sleep = lambda s: calls.append(s)
    return calls


def _f1_restore(monkey):
    for obj, attr, old in reversed(monkey):
        setattr(obj, attr, old)


def test_zzz_f1_fetch_source_survives_a_non_positive_retry_setting():
    """`AGG_FETCH_RETRIES=0` نباید `UnboundLocalError` بدهد (F-1، بندِ الف).

    اثباتِ نقص پیش از درمان — اجرای واقعی:
        FETCH_RETRIES = 0 → UnboundLocalError: cannot access local variable
                            'attempt' where it is not associated with a value
        FETCH_RETRIES = -1 → همان
        FETCH_RETRIES = 1/3 → سالم
    قاعدهٔ درست: هر مقدارِ ≤ ۰ باید **دقیقاً یک** تلاش بدهد (کلمپ به ۱)،
    سلامت را ثبت کند و لیستِ خالی برگرداند — نه استثنا.
    """
    monkey = []
    old_retries = aggregate.FETCH_RETRIES
    url = "http://f1.invalid/never"
    try:
        _f1_no_network(monkey)
        sleeps = _f1_no_sleep(monkey)
        for bad in (0, -1, -99):
            aggregate.FETCH_RETRIES = bad
            aggregate.SOURCE_HEALTH.pop(url, None)
            del sleeps[:]
            try:
                got_url, cfgs = aggregate.fetch_source(url)
            except BaseException as exc:  # noqa: BLE001
                raise AssertionError(
                    f"FETCH_RETRIES={bad} استثنا داد: "
                    f"{type(exc).__name__}: {exc}"
                ) from None
            assert got_url == url, got_url
            assert cfgs == [], f"FETCH_RETRIES={bad} کانفیگ از هوا ساخت: {cfgs}"
            h = aggregate.SOURCE_HEALTH.get(url)
            assert h, f"FETCH_RETRIES={bad}: سلامت ثبت نشد"
            # کلمپ به ۱، نه ۰ و نه عددِ منفی — این عدد در health.json منتشر می‌شود
            assert h["attempts"] == 1, \
                f"FETCH_RETRIES={bad}: attempts={h['attempts']!r} (باید ۱ باشد)"
            assert h["status"] == "fail", h
            # با یک تلاش، backoff بی‌معناست و نباید ثانیه‌ای هدر شود
            assert sleeps == [], \
                f"FETCH_RETRIES={bad}: با یک تلاش خوابید: {sleeps}"
    finally:
        aggregate.FETCH_RETRIES = old_retries
        aggregate.SOURCE_HEALTH.pop(url, None)
        _f1_restore(monkey)


def test_zzz_f1_positive_retry_settings_are_not_altered_by_the_clamp():
    """ضدِ رگرسیون: کلمپ نباید رفتارِ مقادیرِ **سالم** را عوض کند (F-1).

    بی این بند، یک «اصلاح» می‌توانست همه را به یک تلاش کلمپ کند و مقاومتِ
    واقعیِ واکشی را خاموش نابود کند — دقیقاً همان نوع باگِ خاموشی که این
    فایل برای جلوگیری از آن نوشته شده.
    """
    monkey = []
    old_retries = aggregate.FETCH_RETRIES
    url = "http://f1.invalid/never2"
    try:
        _f1_no_network(monkey)
        sleeps = _f1_no_sleep(monkey)
        # (تنظیم, تلاشِ منتظره, خواب‌های منتظره) — از اندازه‌گیریِ واقعی
        for setting, want_attempts, want_sleeps in (
            (1, 1, []),
            (2, 2, [aggregate.RETRY_BACKOFF * 1]),
            (3, 3, [aggregate.RETRY_BACKOFF * 1, aggregate.RETRY_BACKOFF * 2]),
        ):
            aggregate.FETCH_RETRIES = setting
            aggregate.SOURCE_HEALTH.pop(url, None)
            del sleeps[:]
            aggregate.fetch_source(url)
            h = aggregate.SOURCE_HEALTH[url]
            assert h["attempts"] == want_attempts, \
                f"FETCH_RETRIES={setting}: attempts={h['attempts']} " \
                f"(منتظره {want_attempts})"
            assert sleeps == want_sleeps, \
                f"FETCH_RETRIES={setting}: خواب‌ها {sleeps} " \
                f"(منتظره {want_sleeps}) — خوابِ پس از آخرین تلاش هدرِ زمان است"
    finally:
        aggregate.FETCH_RETRIES = old_retries
        aggregate.SOURCE_HEALTH.pop(url, None)
        _f1_restore(monkey)


def test_zzz_f1_fetch_all_survives_a_non_positive_worker_setting():
    """`AGG_MAX_WORKERS=0` نباید کلِ واکشی را پیش از شروع بکشد (F-1، بندِ ب).

    اثباتِ نقص پیش از درمان — اجرای واقعی:
        MAX_WORKERS = 0  → ValueError: max_workers must be greater than 0
        MAX_WORKERS = -1 → همان
    این بدتر از بندِ الف بود: نه یک منبع، بلکه **هیچ** منبعی واکشی نمی‌شد.
    همان اصطلاحِ `max(1, …)` که `geo.py:320` و `reachability.py:186` از قبل
    داشتند، این‌جا جا افتاده بود.
    """
    monkey = []
    old_workers = aggregate.MAX_WORKERS
    old_retries = aggregate.FETCH_RETRIES
    urls = ["http://f1.invalid/a", "http://f1.invalid/b"]
    try:
        _f1_no_network(monkey)
        _f1_no_sleep(monkey)
        aggregate.FETCH_RETRIES = 1
        for bad in (0, -1, -8):
            aggregate.MAX_WORKERS = bad
            for u in urls:
                aggregate.SOURCE_HEALTH.pop(u, None)
            try:
                res = aggregate.fetch_all(urls)
            except BaseException as exc:  # noqa: BLE001
                raise AssertionError(
                    f"MAX_WORKERS={bad} استثنا داد: "
                    f"{type(exc).__name__}: {exc}"
                ) from None
            # هر URL باید کلید داشته باشد — «کارگرِ صفر» نباید منبعی را بخورد
            assert sorted(res) == sorted(urls), \
                f"MAX_WORKERS={bad}: منابع گم شدند: {sorted(res)}"
            assert all(v == [] for v in res.values()), res
    finally:
        aggregate.MAX_WORKERS = old_workers
        aggregate.FETCH_RETRIES = old_retries
        for u in urls:
            aggregate.SOURCE_HEALTH.pop(u, None)
        _f1_restore(monkey)


def test_zzz_f1_fetch_all_still_reraises_a_programming_error():
    """`fut.result()` عمداً بی‌گارد است و باید بی‌گارد بماند (F-1، تصمیمِ ج).

    چرا این آزمون وجود دارد: «اصلاحِ» طبیعی به‌نظر می‌رسید که دورِ
    `fut.result()` یک `try/except` بگذاریم. آن کار نقص می‌سازد، نه رفع:

      • `fetch_source` خودش هر خطای شبکه‌ای را می‌گیرد و `(url, [])` می‌دهد،
        پس هر استثنایی که به `fetch_all` برسد یک **خطای برنامه‌نویسی** است.
      • گامِ «🚀 Run aggregator» (`aggregate.yml:328-330`) `continue-on-error`
        ندارد — در کلِ ورک‌فلو فقط دو گام دارند. پس استثنا ⇒ شکستِ بلندِ job
        ⇒ گامِ انتشار اجرا نمی‌شود ⇒ snapshotِ سالمِ قبلی حفظ می‌شود.
      • با گارد، خطای برنامه‌نویسی به «تجمیعِ ناقصِ خاموش» بدل می‌شد و چون
        سنجهٔ کمینه فقط ۱۰۰ خط است، همان خروجیِ لاغر **منتشر** می‌شد.

    پس این آزمون رفتارِ fail-closed را قفل می‌کند، نه یک باگ را.
    """
    monkey = []
    old_workers = aggregate.MAX_WORKERS
    try:
        monkey.append((aggregate, "fetch_source", aggregate.fetch_source))

        class _ProgrammingError(Exception):
            pass

        def _boom(url):
            raise _ProgrammingError("simulated programming error")

        aggregate.fetch_source = _boom
        aggregate.MAX_WORKERS = 2
        raised = None
        try:
            aggregate.fetch_all(["http://f1.invalid/x", "http://f1.invalid/y"])
        except _ProgrammingError as exc:
            raised = exc
        assert raised is not None, (
            "`fetch_all` خطای برنامه‌نویسی را بلعید ⇒ دور با داده‌های ناقص "
            "ادامه می‌دهد و خروجیِ لاغرشده منتشر می‌شود (fail-open). این "
            "رفتار باید fail-closed بماند."
        )
    finally:
        aggregate.MAX_WORKERS = old_workers
        _f1_restore(monkey)


# ──────────────────────────────────────────────────────────────────────────────
# F-4 — بررسی‌های ساختاریِ `validate.py` شکلِ سند را مفروض می‌گرفتند
#
# با اجرا (نه با خواندن) **۲۳** شکلِ متمایز پیدا شد که استثنا می‌دادند؛ گزارشِ
# اولیه فقط ۱۲ موردِ «سطحِ بالا dict نیست» را دیده بود. و چون هیچ‌کدام از دو
# فراخوانی (`check_singbox`/`check_clash`) گارد ندارند، استثنا **کلِ**
# `validate.py` را می‌کشت — یعنی به‌جای «یک فایلِ خراب = یک fail»، دروازهٔ
# اعتبارسنجی از کار می‌افتاد.
# ──────────────────────────────────────────────────────────────────────────────

def _f4_tmp(text: str, suffix: str) -> str:
    import tempfile
    fd, p = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


#: (برچسب, متنِ سند) — هر کدام پیش از درمان یک استثنای واقعی می‌داد.
_F4_SINGBOX_BAD = (
    # ── ۶ موردِ گزارش‌شده: سطحِ بالا شیء نیست ──
    ("top-level list", "[]", "AttributeError"),
    ("top-level list with items", '[{"tag":"a"}]', "AttributeError"),
    ("top-level string", '"hello"', "AttributeError"),
    ("top-level number", "42", "AttributeError"),
    ("top-level null", "null", "AttributeError"),
    ("top-level bool", "true", "AttributeError"),
    # ── ۶ موردِ کشف‌شده در همین دور (در گزارشِ اولیه نبودند) ──
    ("route is a string",
     '{"outbounds":[{"tag":"a","type":"direct"}],"route":"oops"}', "AttributeError"),
    ("route is a list",
     '{"outbounds":[{"tag":"a","type":"direct"}],"route":["oops"]}', "AttributeError"),
    ("route is a number",
     '{"outbounds":[{"tag":"a","type":"direct"}],"route":7}', "AttributeError"),
    ("selector.outbounds is a number",
     '{"outbounds":[{"tag":"s","type":"selector","outbounds":5}]}', "TypeError"),
    ("tag is a list (unhashable)",
     '{"outbounds":[{"tag":["a"],"type":"direct"}]}', "TypeError"),
    ("tag is a dict (unhashable)",
     '{"outbounds":[{"tag":{"x":1},"type":"direct"}]}', "TypeError"),
)

_F4_CLASH_BAD = (
    # ── گزارش‌شده ──
    ("top-level list", "- a\n- b\n", "AttributeError"),
    ("top-level string", "just a scalar\n", "AttributeError"),
    ("top-level number", "42\n", "AttributeError"),
    ("top-level null", "null\n", "AttributeError"),
    ("empty document", "", "AttributeError"),
    ("only a comment", "# nothing here\n", "AttributeError"),
    # ── کشف‌شده در همین دور ──
    ("proxy-groups is a list of scalars",
     "proxies:\n  - name: a\nproxy-groups:\n  - notadict\n", "AttributeError"),
    ("proxy-groups is a string",
     "proxies:\n  - name: a\nproxy-groups: oops\n", "AttributeError"),
    ("proxy-groups is a dict",
     "proxies:\n  - name: a\nproxy-groups:\n  k: v\n", "AttributeError"),
    ("group.proxies is a number",
     "proxies:\n  - name: a\nproxy-groups:\n  - name: g\n    proxies: 5\n", "TypeError"),
    ("proxy name is a list", "proxies:\n  - name: [a, b]\n", "TypeError"),
)


def test_zzz_f4_structural_checks_never_raise_on_a_malformed_document():
    """هیچ شکلی از سندِ بدشکل نباید استثنا بدهد — باید `fail` گزارش شود (F-4).

    این ۲۳ شکل، همه پیش از درمان با اجرا استثنا دادند (نوعِ استثنا در
    تاپل‌های بالا ثبت است). قاعدهٔ درست: یک **اعتبارسنج** روی ورودیِ نامعتبر
    نمی‌میرد؛ می‌گوید «نامعتبر».
    """
    for label, text, was in _F4_SINGBOX_BAD:
        p = _f4_tmp(text, ".json")
        try:
            try:
                ok, detail = validate._structural_singbox(p)
            except BaseException as exc:  # noqa: BLE001
                raise AssertionError(
                    f"singbox/{label}: استثنا داد ({type(exc).__name__}: {exc}) "
                    f"— پیش از درمان {was} بود و باید به `fail` بدل شود"
                ) from None
            assert ok is False, f"singbox/{label}: سندِ بدشکل قبول شد"
            assert isinstance(detail, str) and detail, \
                f"singbox/{label}: پیامِ خالی"
        finally:
            os.unlink(p)

    for label, text, was in _F4_CLASH_BAD:
        p = _f4_tmp(text, ".yaml")
        try:
            try:
                ok, detail = validate._structural_clash(p)
            except BaseException as exc:  # noqa: BLE001
                raise AssertionError(
                    f"clash/{label}: استثنا داد ({type(exc).__name__}: {exc}) "
                    f"— پیش از درمان {was} بود و باید به `fail` بدل شود"
                ) from None
            assert ok is False, f"clash/{label}: سندِ بدشکل قبول شد"
            assert isinstance(detail, str) and detail, f"clash/{label}: پیامِ خالی"
        finally:
            os.unlink(p)


def test_zzz_f4_a_malformed_file_becomes_a_reportable_fail_not_a_crash():
    """مسیرِ واقعیِ فراخوانی: `check_*` باید `status="fail"` بدهد، نه استثنا.

    شعاعِ انفجار همین‌جاست: `check_singbox:170` و `check_clash:183` هیچ گاردی
    ندارند، پس پیش از درمان استثنا از `validate_outputs` بیرون می‌زد و
    `validate.py` می‌مرد — کلِ دروازه، نه یک فایل.
    """
    for checker, text, sfx in (
        (validate.check_singbox, "[]", ".json"),
        (validate.check_clash, "- a\n", ".yaml"),
    ):
        p = _f4_tmp(text, sfx)
        try:
            try:
                res = checker(p, None)      # binary=None ⇒ مسیرِ ساختاری
            except BaseException as exc:  # noqa: BLE001
                raise AssertionError(
                    f"{checker.__name__} استثنا داد: {type(exc).__name__}: {exc}"
                ) from None
            assert res["status"] == "fail", \
                f"{checker.__name__}: وضعیت {res['status']!r} شد (باید fail باشد)"
        finally:
            os.unlink(p)


def test_zzz_f4_a_malformed_file_closes_the_publish_gate():
    """ناوردای fail-closed: فایلِ بدشکل باید `report["ok"]` را `False` کند.

    این مهم‌ترین بندِ F-4 است. تبدیلِ استثنا به `(False, …)` تنها در صورتی
    درست است که آن `False` واقعاً دروازه را ببندد؛ وگرنه ما یک کرشِ بلند را
    به یک شکستِ **خاموش** بدل کرده بودیم — بدتر از خودِ باگ.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        # سه دستهٔ اصلی، همه سالم
        for cat in validate.CORE_CATEGORIES:
            os.makedirs(os.path.join(root, cat))
            with open(os.path.join(root, cat, "singbox.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"outbounds": [{"type": "direct", "tag": "d"}]}, f)
            with open(os.path.join(root, cat, "clash.yaml"), "w",
                      encoding="utf-8") as f:
                yaml.safe_dump({"proxies": [{"name": "n", "type": "socks5",
                                             "server": "1.2.3.4", "port": 1080}]}, f)
        base = validate.validate_outputs(root)
        assert base["ok"] is True, f"پایهٔ سالم نباید بشکند: {base['summary']}"

        # حالا `all/singbox.json` را به یک سندِ بدشکل بدل کن
        with open(os.path.join(root, "all", "singbox.json"), "w",
                  encoding="utf-8") as f:
            f.write("[]")
        try:
            rep = validate.validate_outputs(root)
        except BaseException as exc:  # noqa: BLE001
            raise AssertionError(
                f"`validate_outputs` با یک فایلِ بدشکل مرد: "
                f"{type(exc).__name__}: {exc} — یعنی کلِ دروازه از کار افتاد"
            ) from None
        assert rep["results"]["all"]["singbox"]["status"] == "fail", \
            rep["results"]["all"]["singbox"]
        assert rep["summary"]["fail"] >= 1, rep["summary"]
        assert rep["ok"] is False, \
            "سندِ بدشکل دروازه را نبست ⇒ خروجیِ خراب بی‌صدا منتشر می‌شود"


def test_zzz_f4_healthy_documents_are_still_accepted_unchanged():
    """ضدِ رگرسیون: گاردهای نو نباید سندِ سالم را رد کنند (F-4).

    بی این بند، «سخت‌گیرترکردن» می‌توانست هر سه دسته را `fail` کند و انتشار
    را برای همیشه ببندد — یک رگرسیونِ فاجعه‌بار که آزمونِ بالا نمی‌گرفتش،
    چون آن فقط می‌خواهد بدشکل‌ها `False` شوند.
    """
    sb_ok = json.dumps({
        "outbounds": [
            {"tag": "a", "type": "direct"},
            {"tag": "sel", "type": "selector", "outbounds": ["a"]},
        ],
        "route": {"final": "sel"},
    })
    p = _f4_tmp(sb_ok, ".json")
    try:
        ok, detail = validate._structural_singbox(p)
        assert ok is True, f"سندِ سالمِ sing-box رد شد: {detail}"
        assert "structural ok" in detail, detail
    finally:
        os.unlink(p)

    cl_ok = ("proxies:\n"
             "  - name: a\n"
             "    type: socks5\n"
             "  - name: b\n"
             "    type: socks5\n"
             "proxy-groups:\n"
             "  - name: g\n"
             "    proxies:\n"
             "      - a\n"
             "      - b\n"
             "  - name: g2\n"
             "    proxies:\n"
             "      - g\n")
    p = _f4_tmp(cl_ok, ".yaml")
    try:
        ok, detail = validate._structural_clash(p)
        assert ok is True, f"سندِ سالمِ clash رد شد: {detail}"
        assert "structural ok" in detail, detail
    finally:
        os.unlink(p)
    # و پیام‌های تشخیصیِ قدیمی باید سرِ جایشان باشند (نه بلعیده‌شده)
    p = _f4_tmp(json.dumps({"outbounds": [
        {"tag": "s", "type": "selector", "outbounds": ["ghost"]}]}), ".json")
    try:
        ok, detail = validate._structural_singbox(p)
        assert ok is False and "dangling reference" in detail, detail
    finally:
        os.unlink(p)


def test_zzz_f4_the_total_wrapper_is_the_last_resort_not_the_first():
    """لفافِ کل باید *پشتوانه* باشد، نه جایگزینِ پیامِ خوانا (F-4).

    اگر همهٔ شکل‌های بدِ شناخته‌شده به پیامِ عمومیِ «unexpected document
    shape» می‌رسیدند، یعنی گاردهای دقیق کار نمی‌کنند و عیب‌یابی کور می‌شود.
    این آزمون آن فرق را قفل می‌کند.
    """
    generic = "unexpected document shape"
    for label, text, _ in _F4_SINGBOX_BAD:
        p = _f4_tmp(text, ".json")
        try:
            _, detail = validate._structural_singbox(p)
            assert generic not in detail, \
                f"singbox/{label}: به لفافِ عمومی افتاد ({detail!r}) — " \
                f"گاردِ دقیق برای این شکل لازم است"
        finally:
            os.unlink(p)
    for label, text, _ in _F4_CLASH_BAD:
        p = _f4_tmp(text, ".yaml")
        try:
            _, detail = validate._structural_clash(p)
            assert generic not in detail, \
                f"clash/{label}: به لفافِ عمومی افتاد ({detail!r})"
        finally:
            os.unlink(p)
    # و کنترلِ مثبت: لفاف واقعاً وجود دارد و کار می‌کند
    assert hasattr(validate._structural_singbox, "__wrapped__"), \
        "لفافِ کل حذف شده ⇒ شکلِ ناشناختهٔ آینده باز هم `validate.py` را می‌کشد"
    boom = validate._total_check(
        lambda _p: (_ for _ in ()).throw(RuntimeError("synthetic")))
    ok, detail = boom("/nonexistent")
    assert ok is False and generic in detail and "RuntimeError" in detail, detail

# ══════════════════════════════════════════════════════════════════════════
# F-7 — دروازهٔ تازگی باید به سمتِ «اجرا» fail-open کند
#
# چرا این تست‌ها بلوکِ شل را **اجرا** می‌کنند و نه فقط متنش را assert می‌کنند:
# تستِ متنی («فلان رشته در yml هست») با هر بازنویسیِ بی‌ضرر می‌شکند و — بدتر —
# با یک بازنویسیِ *مضر* که همان رشته را نگه دارد سبز می‌ماند. پس هدفِ درست
# رفتار است، نه بایت‌ها: بلوکِ تصمیم را از خودِ ورک‌فلو بیرون می‌کشیم و با
# `$AGE`های واقعی در bash می‌رانیم و `should_run`ِ واقعی را می‌سنجیم.
# ══════════════════════════════════════════════════════════════════════════

def _f7_gate_step() -> dict:
    """گامِ `id: gate` را از YAMLِ پارس‌شدهٔ ورک‌فلو برمی‌گرداند."""
    doc = yaml.safe_load(_workflow_text())
    job = doc["jobs"][next(iter(doc["jobs"]))]
    steps = [s for s in job["steps"] if s.get("id") == "gate"]
    assert len(steps) == 1, (
        f"باید دقیقاً یک گام با `id: gate` باشد، {len(steps)} پیدا شد")
    return steps[0]


def _f7_decision_block() -> str:
    """از `AGE_OK=1` تا آخرین `fi` — یعنی همان بخشی که تصمیم می‌گیرد."""
    run = _f7_gate_step()["run"]
    assert "AGE_OK=1" in run, (
        "گاردِ `AGE_OK` از دروازهٔ تازگی حذف شده ⇒ نقصِ F-7 برگشته: "
        "یک `$AGE`ِ ناخوانا باز هم کلِ دور را بی‌صدا رد می‌کند")
    i = run.index("AGE_OK=1")
    j = run.rindex("\nfi")
    return run[i:j + len("\nfi")]


def _f7_run_decision(age: str, gate_sec: str = "780",
                     gate_min: str = "13") -> tuple:
    """بلوکِ تصمیم را با مقادیرِ داده‌شده اجرا کن → (should_run, log, rc)."""
    # `re` در این فایل سراسری import نشده؛ قاعدهٔ جاری همین importِ درون‌تابعی
    # است (نمونه‌ها: سطرهای ۶۳۵، ۷۴۹، ۸۳۴ …). این را pyflakes گرفت، نه حدس.
    import re
    import shlex
    import subprocess
    import tempfile

    block = _f7_decision_block()
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "gh_output")
        open(out, "w").close()
        script = (
            "set -u\n"
            f"AGE={shlex.quote(age)}\n"
            f"GATE_SEC={shlex.quote(gate_sec)}\n"
            f"FRESHNESS_GATE_MINUTES={shlex.quote(gate_min)}\n"
            f"GITHUB_OUTPUT={shlex.quote(out)}\n" + block + "\n"
        )
        # `bash -e` = همان پوستهٔ پیش‌فرضِ GitHub Actions (`bash -e {0}`).
        p = subprocess.run(["bash", "-e", "-c", script],
                           capture_output=True, text=True, timeout=60)
        with open(out, encoding="utf-8") as f:
            vals = re.findall(r"should_run=(\w+)", f.read())
    return (vals[-1] if vals else None, (p.stdout + p.stderr), p.returncode)


def test_zzz_f7_an_unreadable_age_opens_the_gate_instead_of_skipping():
    """نقصِ اصلیِ F-7: `$AGE`ِ ناخوانا باید به «اجرا» منجر شود، نه «رد».

    ریشه با اجرا اثبات شد، نه با خواندنِ کد: `test` روی عملوندِ غیرصحیح
    کدِ **۲** می‌دهد (نه ۰/۱) و `if` هر ناصفری را «نادرست» می‌شمارد، پس
    `[ "" -ge 780 ]` مستقیم به `else` می‌رفت و `should_run=false` می‌شد —
    در حالی که heredocِ بالای همان بلوک نیتش را صریح نوشته است:
    `print(10**9)  # خطا → قدیمی فرض کن تا اجرا شود`.

    چرا مهم است: ۲۱ گامِ پایین‌دستی به این خروجی بسته‌اند، و چون خطای
    `test` داخلِ شرطِ `if` است `set -e` هم آن را نمی‌گیرد ⇒ گام «سبز»
    گزارش می‌شد. یعنی یک دورِ کاملاً پوچ، بی هیچ علامتِ خطا.
    """
    unreadable = [
        ("خالی (مفسر چیزی چاپ نکرد)", ""),
        ("فقط فاصله", "   "),
        ("متنِ غیرعددی", "abc"),
        ("اعشاری", "12.5"),
        ("Traceback", "Traceback (most recent call last):"),
        ("چندخطی: هشدار + عدد", "notice: something\n1000000000"),
        ("عدد با دنبالهٔ متنی", "1000abc"),
        ("عددِ علامت‌دار", "+1000"),
    ]
    for label, age in unreadable:
        got, log, rc = _f7_run_decision(age)
        assert rc == 0, (
            f"{label}: بلوکِ تصمیم خودش با rc={rc} شکست — "
            f"دروازه نباید گام را بکشد. log={log[-300:]!r}")
        assert got == "true", (
            f"{label}: AGE={age!r} ⇒ should_run={got!r}؛ باید 'true' باشد. "
            f"با 'false' هر ۲۱ گامِ بعدی بی‌صدا رد می‌شوند و دور پوچ "
            f"ولی «سبز» تمام می‌شود.")


def test_zzz_f7_a_future_timestamp_does_not_freeze_the_pipeline():
    """نیمهٔ دومِ F-7 که در گزارشِ اولیه نبود — با سنجش پیدا شد.

    `AGE = now - updated_at` و `updated_at_unix` از ساعتِ خودِ runner
    می‌آید (`aggregate.py` ← `datetime.now(utc)`). یک مُهرِ **آینده**
    (انحرافِ ساعت یا `index.json`ِ دستکاری‌شده) `$AGE`ِ منفی می‌سازد.

    ظرافتِ ماجرا: عددِ منفی «بدشکل» نیست. `[ -2591999 -ge 780 ]` تمیز
    rc=1 می‌دهد و بی هیچ خطایی به `else` می‌رود. پس این نیمه با گاردِ
    «فقط عدد باشد» گرفته نمی‌شد؛ الگو باید علامتِ منفی را هم رد کند.
    اندازه‌گیری‌شده: مُهرِ ۳۰ روز آینده ⇒ ۳۰ روز خوابِ کاملِ خط‌لوله.
    """
    for label, age in [("۱ ثانیه آینده", "-1"),
                       ("۱ ساعت آینده", "-3599"),
                       ("۳۰ روز آینده", "-2591999")]:
        got, log, rc = _f7_run_decision(age)
        assert rc == 0, f"{label}: rc={rc} log={log[-300:]!r}"
        assert got == "true", (
            f"{label}: AGE={age} ⇒ should_run={got!r}. یک مُهرِ آینده نباید "
            f"خط‌لوله را بخواباند؛ چون `index.json` هر دور بازنوشته می‌شود، "
            f"اجرا خودش مُهر را درمان می‌کند ولی رد کردن قفلش می‌کند.")


def test_zzz_f7_an_age_too_large_for_the_shell_still_opens_the_gate():
    """گاردِ «همه‌رقم» به‌تنهایی کافی نبود — سرریزِ عددِ ۶۴بیتی.

    مرز با اجرا پیدا شد، نه از مستندات:
        9223372036854775807 (۱۹ رقم) → rc=0  ✓
        9223372036854775808 (۱۹ رقم) → rc=2  ✗
    پس یک رشتهٔ «همه‌رقم» هم می‌تواند `test` را بشکند و همان نقص را از
    گارد رد کند. حالتِ فرضی نیست: `{"updated_at_unix": 1e300}` یک `$AGE`ِ
    ۳۰۲رقمی و `-1e30` یک ۳۱رقمی تولید کرد (هر دو اجرا شدند).
    """
    for label, age in [("int64 max + 1", "9223372036854775808"),
                       ("۳۱ رقم (از مُهرِ -1e30)", "1" + "0" * 30),
                       ("۳۰۲ رقم (از مُهرِ 1e300)", "9" * 302)]:
        got, log, rc = _f7_run_decision(age)
        assert rc == 0, f"{label}: rc={rc} log={log[-300:]!r}"
        assert got == "true", (
            f"{label}: AGE با طولِ {len(age)} ⇒ should_run={got!r}؛ "
            f"سرریزِ عددیِ شل هم باید fail-open شود.")

    # و مرزِ ایمن نباید قربانی شود: ۱۸ رقم باید *عادی* مقایسه شود.
    got, _, rc = _f7_run_decision("9" * 18)
    assert rc == 0 and got == "true", (
        f"۱۸ رقم (بزرگ و کهنه) باید true بدهد، داد {got!r}")


def test_zzz_f7_an_unusable_threshold_also_opens_the_gate():
    """اگر خودِ آستانه ناخوانا شد، باز هم باید اجرا کنیم.

    این شاخه واقعاً قابلِ رسیدن است — با اجرا سنجیده شد، نه فرض:
    `FRESHNESS_GATE_MINUTES=13.5` یا `=1e3` باعث خطای حسابیِ `$(( … ))`
    می‌شود، `GATE_SEC` را **خالی** می‌گذارد، و شگفت‌آور این‌که `set -e`
    هم گام را نمی‌کشد (rc=0). مقدارِ `-5` هم `-300` می‌سازد.
    """
    for label, gs in [("خالی", ""), ("غیرعددی", "abc"),
                      ("منفی", "-300"), ("۱۹رقمِ سرریز", "9" * 19)]:
        got, log, rc = _f7_run_decision("1000", gs)
        assert rc == 0, f"{label}: rc={rc} log={log[-300:]!r}"
        assert got == "true", (
            f"آستانهٔ {label} ({gs!r}) ⇒ should_run={got!r}؛ باید 'true' باشد.")


def test_zzz_f7_a_healthy_age_is_judged_exactly_as_before():
    """ضدِّ رگرسیون: مسیرِ سالم باید بایت‌به‌بایت مثلِ قبلِ درمان بماند.

    درمانِ fail-open بی‌ارزش است اگر دروازه را از کار بیندازد. پس نتیجهٔ
    بلوکِ جدید را با مقایسهٔ لختِ قدیمی (`[ "$AGE" -ge "$GATE_SEC" ]`) روی
    هر ورودیِ *سالم* می‌سنجیم و اصرار داریم یکی باشند — از جمله دو لبهٔ
    حساسِ ۷۷۹/۷۸۰ که تفاوتشان همان تصمیمِ دروازه است.
    """
    import re
    import shlex
    import subprocess
    import tempfile

    def _old(age: str, gs: str) -> str:
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "o")
            open(out, "w").close()
            script = (
                f"set -u\nAGE={shlex.quote(age)}\nGATE_SEC={shlex.quote(gs)}\n"
                f"GITHUB_OUTPUT={shlex.quote(out)}\n"
                'if [ "$AGE" -ge "$GATE_SEC" ]; then\n'
                '  echo "should_run=true" >> "$GITHUB_OUTPUT"\n'
                'else\n'
                '  echo "should_run=false" >> "$GITHUB_OUTPUT"\n'
                'fi\n')
            subprocess.run(["bash", "-e", "-c", script],
                           capture_output=True, text=True, timeout=60)
            with open(out, encoding="utf-8") as f:
                v = re.findall(r"should_run=(\w+)", f.read())
        return v[-1] if v else None

    healthy = ["0", "1", "13", "779", "780", "781", "1000", "999999",
               "1000000000", "008", "9" * 18]
    for age in healthy:
        for gs in ["780", "0", "60"]:
            new, _, rc = _f7_run_decision(age, gs)
            old = _old(age, gs)
            assert rc == 0, f"AGE={age} GATE={gs}: rc={rc}"
            assert new == old, (
                f"رگرسیون: AGE={age} GATE={gs} پیش‌تر {old!r} بود و "
                f"اکنون {new!r} است. درمانِ F-7 نباید قضاوتِ سالم را عوض کند.")

    # و دو لبهٔ حساس را صریح هم قید می‌کنیم تا اگر جدول عوض شد، معنا نپرد.
    assert _f7_run_decision("779", "780")[0] == "false", \
        "۷۷۹ < ۷۸۰ ⇒ تازه است ⇒ باید رد شود (صرفه‌جوییِ اصلیِ دروازه)"
    assert _f7_run_decision("780", "780")[0] == "true", \
        "۷۸۰ >= ۷۸۰ ⇒ کهنه است ⇒ باید اجرا شود"


def test_zzz_f7_the_gate_never_kills_the_job_and_says_why_out_loud():
    """دو شرطِ مکمل: (۱) مرگِ مفسر نباید jobِ تجمیع را بشکند،
    (۲) هر گریزِ fail-open باید در لاگ **بلند** اعلام شود.

    ① `AGE=$( … ) || AGE=""`
       این گام پیش از `🐍 Setup Python` اجرا می‌شود، پس `python`ِ این‌جا
       همان چیزی است که در تصویرِ runner هست. زیرِ `bash -e` یک انتسابِ
       ساده وضعیتِ خروجِ جانشینیِ فرمان را به ارث می‌برد؛ اندازه‌گیری شد:
       مفسرِ غایب → rc=127، مفسرِ `os._exit(1)` → rc=1، SIGKILL → rc=137.
       یعنی یک نقصِ محیطیِ گذرا در «خواندنِ سنِ فایل» کلِ دور را می‌شکست،
       بی آن‌که هیچ گامِ بعدی به آن `python` وابسته باشد.

    ② `::warning::`
       fail-open نباید به fail-silent بدل شود. اگر دروازه نتوانست سن را
       بخواند، باید در Actions دیده شود، وگرنه یک خرابیِ پایدارِ محیطی
       ماه‌ها زیرِ «همه‌چیز سبز» می‌ماند.
    """
    run = _f7_gate_step()["run"]
    assert '|| AGE=""' in run, (
        "پسوندِ `|| AGE=\"\"` حذف شده ⇒ زیرِ `set -e` مرگِ مفسرِ python "
        "کلِ jobِ تجمیع را با rc=127/1/137 می‌شکند، در حالی که هیچ گامِ "
        "بعدی به آن مفسر وابسته نیست.")

    # هشدارها باید واقعاً چاپ شوند (نه فقط در کامنت باشند).
    got, log, rc = _f7_run_decision("")
    assert got == "true" and rc == 0
    assert "::warning::" in log, (
        f"سنِ ناخوانا باید `::warning::` چاپ کند وگرنه fail-open به "
        f"fail-silent بدل می‌شود. log={log[-300:]!r}")

    got, log, rc = _f7_run_decision("1000", "abc")
    assert got == "true" and rc == 0
    assert "::warning::" in log, (
        f"آستانهٔ ناخوانا هم باید `::warning::` چاپ کند. log={log[-300:]!r}")

    # مسیرِ سالم نباید هشدار بدهد — وگرنه هشدارها بی‌معنا و نادیده می‌شوند.
    for age, gs in [("1000", "780"), ("10", "780")]:
        _, log, _ = _f7_run_decision(age, gs)
        assert "::warning::" not in log, (
            f"AGE={age} سالم است ولی هشدار داد ⇒ نویزِ هشدار. log={log!r}")


def test_zzz_f7_the_whole_gate_chain_agrees_with_a_real_index_json():
    """آزمونِ سرتاسری: فایل → heredocِ python → `$AGE` → تصمیم.

    تست‌های بالا `$AGE` را تزریق می‌کنند؛ این یکی خودِ heredoc را هم اجرا
    می‌کند. چرا لازم است: نقصِ F-7 دقیقاً یک **ناسازگاریِ میانِ دو لایه**
    بود (نیتِ fail-openِ پایتون در برابر تصمیمِ fail-closedِ شل). فقط
    آزمونِ زنجیرهٔ کامل می‌تواند ثابت کند آن دو دیگر با هم نمی‌جنگند.
    """
    import re
    import shlex
    import subprocess
    import tempfile
    import time

    run = _f7_gate_step()["run"]
    i = run.index("AGE=$(python")
    j = run.rindex("\nfi")
    chain = run[i:j + len("\nfi")]

    def _chain(index_text, python_name="python3"):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "o")
            open(out, "w").close()
            gi = os.path.join(td, "gate_index.json")
            if index_text is not None:
                with open(gi, "w", encoding="utf-8") as f:
                    f.write(index_text)
            snip = chain.replace("/tmp/gate_index.json", gi)
            snip = snip.replace("AGE=$(python ", f"AGE=$({python_name} ", 1)
            script = ("set -u\nFRESHNESS_GATE_MINUTES='13'\n"
                      f"GITHUB_OUTPUT={shlex.quote(out)}\n" + snip + "\n")
            p = subprocess.run(["bash", "-e", "-c", script],
                               capture_output=True, text=True, timeout=120)
            with open(out, encoding="utf-8") as f:
                v = re.findall(r"should_run=(\w+)", f.read())
        return (v[-1] if v else None, p.returncode, p.stdout + p.stderr)

    # مُهرِ زمان **به‌ازای هر مورد** و در لحظهٔ مصرف ساخته می‌شود، نه یک بار
    # برای همه. چرا: نسخهٔ نخستِ این تست `now` را یک بار می‌گرفت و بعد ۱۰
    # زیرفرآیند (bash + python) اجرا می‌کرد؛ تا رسیدن به موردِ «لبه ۷۷۹» چند
    # ثانیهٔ واقعی گذشته بود، پس سنِ محاسبه‌شده ۷۸۰ می‌شد و دروازه —
    # به‌درستی — `true` می‌داد، ولی تست انتظارِ `false` داشت. این را در
    # عمل دیدم: `age: 780s | gate: 780s` در حالی که لبهٔ ۷۷۹ سنجیده می‌شد.
    # محصول سالم بود؛ **تست** شکننده بود. اندازه‌گیری: در ماشینِ بی‌بار رانش
    # ۰ ثانیه است (پس سبز می‌ماند و شکنندگی پنهان می‌شود) و زیرِ بار از یک
    # ثانیه می‌گذرد. لبهٔ ۷۷۹ تنها یک ثانیه از آستانه فاصله دارد، پس هیچ
    # حاشیه‌ای برای رانش ندارد. تستِ شکننده در CI از نبودِ تست بدتر است.
    def _stamp(delta):
        """مُهرِ نسبی، در همین لحظه ⇒ بی‌رانش."""
        return json.dumps({"updated_at_unix": int(time.time()) + delta})

    # `want=None` یعنی «انتظارِ ثابت نداریم؛ تصمیم باید با همان سنی که خودِ
    # زنجیره محاسبه کرده سازگار باشد». این برای لبه‌های یک‌ثانیه‌ای لازم است:
    # هر انتظارِ ثابتی آن‌جا به ساعتِ دیوار گره می‌خورد و شکننده می‌شود، ولی
    # سنجشِ *سازگاری* (`decision == (age >= gate)`) قطعی است و همان چیزی را
    # می‌گیرد که F-7 درباره‌اش بود: نجنگیدنِ لایهٔ پایتون با لایهٔ شل.
    # لبهٔ دقیقِ ۷۷۹/۷۸۰ جای دیگری به‌صورت قطعی قفل شده است — در
    # `test_zzz_f7_a_healthy_age_is_judged_exactly_as_before` که `$AGE` را
    # مستقیم تزریق می‌کند و هیچ ساعتی در آن دخیل نیست.
    cases = [
        # (برچسب، سازندهٔ محتوا، مفسر، انتظار)
        ("تازه (۶۰ ثانیه)", lambda: _stamp(-60), "python3", "false"),
        ("کهنه (۲۰ دقیقه)", lambda: _stamp(-1200), "python3", "true"),
        ("لبه ۷۸۰", lambda: _stamp(-780), "python3", None),
        ("لبه ۷۷۹", lambda: _stamp(-779), "python3", None),
        ("ISO fallback",
         lambda: json.dumps({"updated_at": "2020-01-01T00:00:00+00:00"}),
         "python3", "true"),
        ("JSONِ خراب", lambda: "{not json", "python3", "true"),
        ("JSONِ تهی", lambda: "{}", "python3", "true"),
        ("مُهرِ آینده (۳۰ روز)", lambda: _stamp(86400 * 30), "python3", "true"),
        ("مُهرِ 1e300", lambda: json.dumps({"updated_at_unix": 1e300}),
         "python3", "true"),
        ("مفسرِ python غایب", lambda: _stamp(-60),
         "definitely_not_a_python_zz", "true"),
    ]
    for label, make, py, want in cases:
        got, rc, log = _chain(make(), py)
        assert rc == 0, (
            f"{label}: زنجیره با rc={rc} شکست — دروازه هرگز نباید گام را "
            f"بکشد. log={log[-400:]!r}")
        m = re.search(r"age: (\d+)s \| gate: (\d+)s", log)
        if want is None:
            assert m, (
                f"{label}: سنِ محاسبه‌شده در لاگ نبود، پس سازگاری را "
                f"نمی‌توان سنجید. log={log[-400:]!r}")
            age, gate_sec = int(m.group(1)), int(m.group(2))
            want = "true" if age >= gate_sec else "false"
            assert got == want, (
                f"{label}: زنجیره سن را {age}s و آستانه را {gate_sec}s "
                f"محاسبه کرد ولی تصمیمش {got!r} بود؛ با همین اعدادِ خودش "
                f"باید {want!r} می‌بود ⇒ لایهٔ پایتون و لایهٔ شل ناسازگارند "
                f"(همان چیزی که F-7 بود). log={log[-400:]!r}")
            # و لبه باید همان‌جایی باشد که سن نشان می‌دهد، نه یکی آن‌سوتر.
            assert (age >= gate_sec) == (got == "true"), f"{label}: ناسازگاری"
        else:
            assert got == want, (
                f"{label}: should_run={got!r} ولی انتظار {want!r} بود "
                f"(سنِ محاسبه‌شده={m.group(1) if m else '?'}). "
                f"log={log[-400:]!r}")

# ══════════════════════════════════════════════════════════════════════════
# F-12 — جست‌وجوی DNS نباید تایم‌اوتِ سراسریِ سوکت را نشت بدهد
#
# `socket.setdefaulttimeout` سراسریِ *کلِ فرآیند* است، نه رشته‌ای (سنجیده شد:
# مقدارِ تنظیم‌شده در رشتهٔ اصلی را هر سه رشتهٔ دیگر هم می‌دیدند). پیش‌تر
# `geo.resolve_all` آن را می‌گذاشت و هرگز برنمی‌گرداند، پس هر سوکتی که پس از
# نخستین جست‌وجوی DNS ساخته می‌شد تایم‌اوتِ ما را ارث می‌برد.
# ══════════════════════════════════════════════════════════════════════════

def test_zzz_f12_a_dns_lookup_does_not_leak_the_global_socket_timeout():
    """پس از هر مسیرِ DNSِ `geo`، تایم‌اوتِ سراسری باید دست‌نخورده بماند.

    اندازه‌گیریِ پیش از درمان: `None` → `4.0`، و از آن پس هر سوکتِ تازه‌ای
    در همین فرآیند تایم‌اوت‌دار متولد می‌شد. امروز هیچ فراخوانیِ شبکه‌ایِ
    این مخزن از این نشت آسیب نمی‌دید چون همه `timeout=` صریح دارند — این
    را بزرگ‌نمایی نمی‌کنیم — ولی نتیجهٔ اجرا **وابسته به ترتیب** می‌شد و
    وضعیتِ مشترکِ مفسر از داخلِ استخرِ رشته دست‌کاری می‌شد.
    """
    import socket

    try:
        import geo
    except Exception:
        return

    prev = socket.getdefaulttimeout()
    try:
        for label, fn in [
            ("resolve_all", lambda: geo.resolve_all("f12-t1-zz.invalid")),
            ("country_for_host",
             lambda: geo.country_for_host("f12-t2-zz.invalid")),
            ("warm_up", lambda: geo.warm_up(["f12-t3-zz.invalid", "8.8.8.8"])),
        ]:
            socket.setdefaulttimeout(None)
            fn()
            got = socket.getdefaulttimeout()
            assert got is None, (
                f"{label} تایم‌اوتِ سراسری را روی {got!r} رها کرد؛ از این پس "
                f"هر سوکتِ تازه‌ای در این فرآیند همین را ارث می‌برد.")
    finally:
        socket.setdefaulttimeout(prev)


def test_zzz_f12_resolve_all_itself_never_touches_the_global_timeout():
    """`resolve_all` — که کارگرِ استخر است — نباید وضعیتِ سراسری را دست بزند.

    این تست پیش‌تر عنوانِ «بازگردانیِ مقدارِ فراخوان» را داشت و ادعا می‌کرد
    قراردادِ set/restore را می‌سنجد. جهش‌آزمایی نشان داد آن ادعا **نادرست**
    بود: پس از درمانِ F-12، `resolve_all` هیچ‌گاه وارد بازهٔ تایم‌اوت نمی‌شود
    (اندازه‌گیری‌شده: ۰ بار ورود)، پس مقدارِ سراسری «به هر حال» دست‌نخورده
    می‌ماند و جهشِ خراب‌کردنِ `finally` از این تست جانِ سالم می‌بُرد.
    سنجشِ قراردادِ بازگردانی به
    `test_zzz_f12_the_scoped_helper_restores_the_exact_previous_value`
    منتقل شد، که مستقیماً خودِ مدیرِ زمینه را می‌آزماید.

    آن‌چه این تست *واقعاً* و به‌درستی پاس می‌دارد، همان بی‌اثریِ کارگر است:
    `resolve_all` از داخلِ `ThreadPoolExecutor` صدا زده می‌شود، پس هر نوشتنی
    روی وضعیتِ مشترکِ مفسر از این‌جا مسابقه‌دار است.
    """
    import socket

    try:
        import geo
    except Exception:
        return

    prev = socket.getdefaulttimeout()
    try:
        for value in (11.5, 0.25, None):
            socket.setdefaulttimeout(value)
            geo._HOST_ADDRS.clear()
            geo.resolve_all("f12-restore-zz.invalid")
            got = socket.getdefaulttimeout()
            assert got == value, (
                f"`resolve_all` تایم‌اوتِ سراسری را از {value!r} به {got!r} "
                f"تغییر داد؛ این تابع کارگرِ استخر است و نباید وضعیتِ مشترکِ "
                f"مفسر را بنویسد (مهارِ زمان کارِ `_dns_timeout` است).")
    finally:
        socket.setdefaulttimeout(prev)


def test_zzz_f12_the_timeout_is_still_actually_enforced_during_lookup():
    """درمانِ نشت نباید مهارِ زمان را بردارد.

    چرا این تست لازم است: آسان‌ترین راهِ «رفعِ» نشت این است که
    `setdefaulttimeout` را کاملاً حذف کنیم — و آن‌وقت یک DNSِ کند می‌تواند
    دورِ تجمیع را بی‌نهایت معطل کند. `socket.getaddrinfo` پارامترِ
    `timeout` ندارد (با اجرا بررسی شد)، پس تنها مهارِ ممکن همین تنظیمِ
    سراسری در بازهٔ محدود است. این‌جا می‌سنجیم که کارگرهای استخر واقعاً
    آن مقدار را می‌بینند.
    """
    import socket

    try:
        import geo
    except Exception:
        return

    prev = socket.getdefaulttimeout()
    seen = []
    original = geo.resolve_all

    def _spy(h):
        seen.append(socket.getdefaulttimeout())
        return original(h)

    try:
        # داخلِ بازه باید برقرار باشد
        socket.setdefaulttimeout(None)
        with geo._dns_timeout():
            assert socket.getdefaulttimeout() == geo.DNS_TIMEOUT, (
                "داخلِ `_dns_timeout` تایم‌اوت برقرار نیست ⇒ مهارِ زمان "
                "برداشته شده و یک DNSِ کند می‌تواند دور را معطل کند")
        assert socket.getdefaulttimeout() is None, "بعد از بازه بازنگشت"

        # و در مسیرِ واقعیِ استخر
        geo.resolve_all = _spy
        socket.setdefaulttimeout(None)
        geo._HOST_CC.clear()
        geo._HOST_FAILED.clear()
        geo._HOST_ADDRS.clear()
        geo.warm_up(["f12-spy-1-zz.invalid", "f12-spy-2-zz.invalid"])
    finally:
        geo.resolve_all = original
        socket.setdefaulttimeout(prev)

    if seen:                    # استخر فقط با پایگاهِ داده اجرا می‌شود
        assert all(v == geo.DNS_TIMEOUT for v in seen), (
            f"کارگرهای DNS تایم‌اوت را ندیدند: {seen!r}")


def test_zzz_f12_the_pool_path_does_not_leak_under_concurrency():
    """مرزِ set/restore باید *بیرونِ* استخر باشد، نه داخلِ کارگر.

    وسوسهٔ طبیعی، گذاشتنِ prev/finally داخلِ خودِ `resolve_all` است. آن
    **غلط** است و با اجرا رد شد: چون همهٔ کارگرها همان مقدار را می‌گذارند،
    `prev`ِ خوانده‌شده توسط یک کارگر می‌تواند مقدارِ کارگرِ دیگر باشد و همان
    بازگردانده شود. سنجش: الگویِ درون‌کارگری در ۶ آزمایشِ ۲۴کاره با ۸ رشته
    **۶ از ۶** نشت داد؛ همان الگو دورِ استخر **۰ از ۶**. این تست همان فشار
    را بازتولید می‌کند تا کسی درمان را به داخلِ کارگر برنگرداند.
    """
    import socket

    try:
        import geo
    except Exception:
        return

    prev = socket.getdefaulttimeout()
    leaks = []
    try:
        for _ in range(6):
            socket.setdefaulttimeout(None)
            geo._HOST_CC.clear()
            geo._HOST_FAILED.clear()
            geo._HOST_ADDRS.clear()
            geo.warm_up([f"f12-stress-{i}-zz.invalid" for i in range(24)])
            if socket.getdefaulttimeout() is not None:
                leaks.append(socket.getdefaulttimeout())
    finally:
        socket.setdefaulttimeout(prev)
    assert not leaks, (
        f"زیرِ همروندی نشت کرد ({len(leaks)} از ۶): {leaks!r} — نشانهٔ آن‌که "
        f"set/restore به داخلِ کارگر برگشته است.")


def test_zzz_f12_geo_and_reachability_agree_about_global_state():
    """دو تابعِ هم‌کار باید یک رفتار با وضعیتِ سراسری داشته باشند.

    `reachability.resolve_hosts` از قبل prev/finally را دورِ استخر داشت و
    `geo.resolve_all` نداشت. این ناهمگونی خودش نقص است: خواننده حق دارد
    فرض کند دو تابعِ هم‌نقش یک قرارداد دارند.
    """
    import socket

    try:
        import geo
    except Exception:
        return

    prev = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(None)
        reachability.resolve_hosts(["f12-cmp-a-zz.invalid"])
        r = socket.getdefaulttimeout()
        socket.setdefaulttimeout(None)
        geo.resolve_all("f12-cmp-b-zz.invalid")
        g = socket.getdefaulttimeout()
    finally:
        socket.setdefaulttimeout(prev)
    assert r == g is None, (
        f"ناهمگونی: reachability → {r!r} ولی geo → {g!r}؛ هر دو باید وضعیتِ "
        f"سراسری را دست‌نخورده بگذارند.")


def test_zzz_f12_resolve_all_still_returns_exactly_what_it_used_to():
    """ضدِّ رگرسیون: درمان نباید خروجیِ تابع را عوض کند."""
    import socket

    try:
        import geo
    except Exception:
        return

    prev = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(None)
        assert geo.resolve_all("8.8.8.8") == ("8.8.8.8",), \
            "IPِ خام باید بی‌شبکه و بی‌تغییر برگردد"
        assert geo.resolve_all("") == (), "رشتهٔ تهی باید تاپلِ تهی بدهد"
        assert geo.resolve_all("   ") == (), "فقط فاصله هم باید تهی بدهد"
        assert geo.resolve_all("f12-nx-zz.invalid") == (), \
            "میزبانِ ناموجود باید تاپلِ تهی بدهد، نه استثنا"
        st = geo.stats()
        assert isinstance(st, dict) and "dns_failed" in st, \
            f"شکلِ stats() عوض شده: {sorted(st)}"
    finally:
        socket.setdefaulttimeout(prev)


def test_zzz_f12_the_scoped_helper_restores_the_exact_previous_value():
    """`_dns_timeout` باید *مقدارِ پیشین* را برگرداند، نه `None` را.

    چرا این تست جدا از تستِ مسیرها لازم است (درسِ جهش‌آزمایی)
    ────────────────────────────────────────────────────────────
    نسخهٔ نخستِ این تست، `geo.resolve_all` را صدا می‌زد تا بازگردانی را
    بسنجد. آن **پوچ** بود: پس از درمانِ F-12، خودِ `resolve_all` هرگز وارد
    بازهٔ تایم‌اوت نمی‌شود (اندازه‌گیری‌شده: ۰ بار ورود)، پس مقدارِ سراسری
    «به هر حال» دست‌نخورده می‌ماند — حتی اگر `finally` را به
    `setdefaulttimeout(None)` خراب کنیم. جهشِ M2 دقیقاً از همین شکاف زنده
    ماند (سنجش: با M2 هم `resolve_all` مقدارِ ۱۱٫۵ را حفظ می‌کرد).

    درمان: قرارداد را روی *خودِ* مدیرِ زمینه بسنج، که تنها جایی است که
    بازگردانی در آن رخ می‌دهد.
    """
    import socket

    try:
        import geo
    except Exception:
        return

    prev = socket.getdefaulttimeout()
    try:
        for value in (11.5, 0.25, 4.0, None):
            socket.setdefaulttimeout(value)
            with geo._dns_timeout():
                pass
            got = socket.getdefaulttimeout()
            assert got == value, (
                f"`_dns_timeout` مقدارِ فراخوان {value!r} را به {got!r} "
                f"تبدیل کرد؛ بازگردانی باید عیناً مقدارِ پیشین باشد، نه صفر "
                f"شدن یا مقدارِ ثابت.")

        # و اگر داخلِ بازه استثنا رخ دهد هم باید برگردد.
        socket.setdefaulttimeout(7.25)
        try:
            with geo._dns_timeout():
                raise RuntimeError("f12-boom")
        except RuntimeError:
            pass
        got = socket.getdefaulttimeout()
        assert got == 7.25, (
            f"پس از استثنا مقدار {got!r} شد، نه ۷٫۲۵ ⇒ بازگردانی در مسیرِ "
            f"خطا انجام نمی‌شود.")
    finally:
        socket.setdefaulttimeout(prev)


def test_zzz_f12_no_worker_thread_ever_writes_the_global_timeout():
    """هیچ رشتهٔ کارگری نباید `setdefaulttimeout` را صدا بزند.

    چرا این آشکارساز، و نه سنجشِ نشت (درسِ جهش‌آزمایی)
    ────────────────────────────────────────────────────
    جهشِ M3 — بردنِ set/restore به داخلِ `resolve_all`، یعنی داخلِ کارگرِ
    استخر — یک *مسابقه* است، پس سنجشِ «آیا مقدار نشت کرد؟» احتمالی است و
    می‌تواند سبز بماند. اندازه‌گیریِ مستقیم:
        نشتِ پس از warm_up : درمان‌شده ۰/۳۰ ، M3 ۲۹/۳۰   ← احتمالی
        رشتهٔ کارگرِ نویسنده: درمان‌شده [۰×۵] ، M3 [۸×۵]  ← قطعی
    پس این‌جا به‌جای *پیامدِ* مسابقه، خودِ *علت* را می‌سنجیم: نوشتنِ وضعیتِ
    مشترکِ مفسر از داخلِ استخرِ رشته. این سنجش جبری است، نه بختی.
    """
    import socket
    import threading

    try:
        import geo
    except Exception:
        return

    if geo._get_reader() is None:
        return                  # مسیرِ استخر بی‌پایگاهِ داده اجرا نمی‌شود

    prev = socket.getdefaulttimeout()
    real_set = socket.setdefaulttimeout
    main = threading.current_thread()
    offenders = set()

    def _spy(v):
        if threading.current_thread() is not main:
            offenders.add(threading.current_thread().name)
        return real_set(v)

    try:
        socket.setdefaulttimeout = _spy
        try:
            geo._HOST_CC.clear()
            geo._HOST_FAILED.clear()
            geo._HOST_ADDRS.clear()
            geo.warm_up([f"f12-wt-{i}-zz.invalid" for i in range(16)])
        finally:
            socket.setdefaulttimeout = real_set
    finally:
        socket.setdefaulttimeout(prev)

    assert not offenders, (
        f"{len(offenders)} رشتهٔ کارگر تایم‌اوتِ سراسری را نوشتند "
        f"({sorted(offenders)[:4]}…) — یعنی مهارِ زمان به داخلِ کارگر "
        f"برگشته است. آن الگو مسابقه‌دار است: `prev`ِ یک کارگر می‌تواند "
        f"مقدارِ کارگرِ دیگر باشد. مرزِ درست بیرونِ استخر است "
        f"(`with _dns_timeout():` دورِ `ThreadPoolExecutor`).")


def test_zzz_f12_every_dns_entry_point_enforces_the_time_bound():
    """هر سه ورودیِ DNS باید جست‌وجو را زیرِ مهارِ زمان انجام دهند.

    چرا (درسِ جهش‌آزمایی): جهشِ M5 — برداشتنِ `with _dns_timeout()` از
    `country_for_host` — هیچ نشتی ایجاد نمی‌کند، پس همهٔ تست‌های «نشت»
    سبز می‌مانند؛ ولی مهارِ زمان را بی‌صدا برمی‌دارد و یک DNSِ کند می‌تواند
    دور را معطل کند. اندازه‌گیری هنگامِ جست‌وجو:
        درمان‌شده → [4.0]   ،   M5 → [None]
    پس به‌جای نشت، *برقرار بودنِ مهار در لحظهٔ جست‌وجو* را می‌سنجیم — و
    برای هر مسیر جداگانه، تا برداشتنِ مهار از یکی، از چشمِ تست دور نماند.
    """
    import socket

    try:
        import geo
    except Exception:
        return

    if geo._get_reader() is None:
        return

    prev = socket.getdefaulttimeout()
    original = geo.resolve_all

    def _probe(fn):
        """تایم‌اوتی که *در لحظهٔ* getaddrinfo برقرار است."""
        seen = []

        def _spy(h):
            seen.append(socket.getdefaulttimeout())
            return original(h)

        geo.resolve_all = _spy
        try:
            geo._HOST_CC.clear()
            geo._HOST_FAILED.clear()
            geo._HOST_ADDRS.clear()
            socket.setdefaulttimeout(None)
            fn()
        finally:
            geo.resolve_all = original
        return seen

    try:
        for label, fn in [
            ("country_for_host",
             lambda: geo.country_for_host("f12-eb-a-zz.invalid")),
            ("warm_up",
             lambda: geo.warm_up(["f12-eb-b-zz.invalid",
                                  "f12-eb-c-zz.invalid"])),
        ]:
            seen = _probe(fn)
            assert seen, (
                f"{label} هیچ‌گاه به جست‌وجو نرسید ⇒ این تست پوچ شده است؛ "
                f"آشکارساز را درست کن، نه این‌که سبز بمانی.")
            assert all(v == geo.DNS_TIMEOUT for v in seen), (
                f"{label} جست‌وجو را با تایم‌اوتِ {seen!r} انجام داد، نه "
                f"{geo.DNS_TIMEOUT!r}. `socket.getaddrinfo` پارامترِ "
                f"`timeout` ندارد، پس تنها مهارِ ممکن همین است؛ برداشتنش "
                f"یعنی یک DNSِ کند می‌تواند دورِ تجمیع را معطل کند.")
    finally:
        socket.setdefaulttimeout(prev)


def test_zzz_f12_the_sequential_fallback_also_enforces_the_time_bound():
    """مسیرِ *پشتیبانِ* `warm_up` هم باید زیرِ مهارِ زمان باشد.

    چرا این تست جدا لازم است
    ────────────────────────
    `warm_up` دو مسیر دارد: استخرِ رشته، و اگر استخر بترکد، اجرای ترتیبی در
    `except Exception:`. یک نقصِ نیمه‌پنهان می‌تواند فقط در همان نیمهٔ کم‌رفت
    بنشیند و از چشمِ همهٔ تست‌های مسیرِ اصلی دور بماند — همان درسی که در
    F-13 گرفتم (نقص دو نیمه داشت و نیمهٔ دوم فقط با آزمونِ مستقیم پیدا شد).

    اندازه‌گیری (با ترکاندنِ عمدیِ استخر):
        درمان‌شده → تایم‌اوتِ هنگامِ جست‌وجو [4.0, 4.0]
        بی‌مهار   → [None, None]
    پس تفاوت قطعی و دیدنی است؛ این تست بختی نیست.
    """
    import socket

    try:
        import geo
    except Exception:
        return

    if geo._get_reader() is None:
        return                  # مسیرِ نامی بی‌پایگاهِ داده اجرا نمی‌شود

    prev = socket.getdefaulttimeout()
    seen = []
    orig_resolve = geo.resolve_all
    real_pool = geo.ThreadPoolExecutor

    def _spy(h):
        seen.append(socket.getdefaulttimeout())
        return orig_resolve(h)

    class _Boom:
        """استخر را می‌ترکاند تا مسیرِ پشتیبان اجرا شود."""

        def __init__(self, *a, **k):
            raise RuntimeError("f12-pool-boom")

    try:
        geo.ThreadPoolExecutor = _Boom
        geo.resolve_all = _spy
        geo._HOST_CC.clear()
        geo._HOST_FAILED.clear()
        geo._HOST_ADDRS.clear()
        socket.setdefaulttimeout(None)
        geo.warm_up(["f12-fb-a-zz.invalid", "f12-fb-b-zz.invalid"])
    finally:
        geo.ThreadPoolExecutor = real_pool
        geo.resolve_all = orig_resolve
        leaked = socket.getdefaulttimeout()
        socket.setdefaulttimeout(prev)

    assert seen, (
        "مسیرِ پشتیبان اجرا نشد ⇒ این تست پوچ است؛ آشکارساز را درست کن، "
        "نه این‌که سبز بمانی.")
    assert all(v == geo.DNS_TIMEOUT for v in seen), (
        f"مسیرِ پشتیبانِ `warm_up` جست‌وجو را با {seen!r} انجام داد، نه "
        f"{geo.DNS_TIMEOUT!r} ⇒ مهارِ زمان فقط روی مسیرِ اصلی گذاشته شده و "
        f"نیمهٔ دوم بی‌مهار مانده است.")
    assert leaked is None, (
        f"مسیرِ پشتیبان تایم‌اوتِ سراسری را روی {leaked!r} رها کرد.")


#: سرستونِ سنجیده‌شدهٔ CSVِ xray-knife — همان قراردادِ ۱۵ستونیِ
#: `realtest.parse_csv`. اگر این با محصول ناهمگام شود، خودِ محصول بلند
#: می‌شکند (`MalformedCsv`)، پس شیم نمی‌تواند بی‌صدا کهنه بماند.
_F3_HEADER = ("link,status,reason,tls,ip,delay,code,download,upload,"
              "location,ttfb,connect_time,success,total,endpoints")
_F3_ROW = ("vless://f3@1.2.3.4:443?type=tcp#f3,passed,,tls,1.2.3.4,120,200,"
           "0,0,DE,40,30,1,1,1")

#: هر شیم یک‌بار ساخته می‌شود و بازاستفاده؛ ساختنِ فایل در هر فراخوانی خودش
#: منبعِ نشت می‌شد — دقیقاً همان اشتباهی که این تست‌ها شکارش می‌کنند.
#: بی‌حاشیه‌نویسیِ typing نوشته شده‌اند: `Dict`/`List` در سطحِ ماژولِ این
#: سوئیت وارد نشده‌اند (سنجیده شد با AST: هیچ‌کدام در نام‌های سطحِ بالا نیست).
_F3_BINS = {}
_F3_INPUT = []


def _f3_fake_xray_knife(kind: str = "good") -> str:
    """
    یک شیمِ اجراییِ جای xray-knife که رفتارِ سنجیده‌شدهٔ آن را بازمی‌سازد.

    چرا شیم و نه ابزارِ واقعی: این تست‌ها دربارهٔ *پاک‌سازیِ فایلِ موقت*اند،
    نه دربارهٔ شبکه. با ابزارِ واقعی، تست به نصب‌بودنِ آن و به اینترنت گره
    می‌خورد و روی ماشینِ بی‌ابزار **پوچ** سبز می‌شد. شیم مسیرِ کاملِ کد را
    اجرا می‌کند: آرگومانِ `-o` را می‌خواند و همان‌جا CSV می‌نویسد.

    گونه‌ها: good | rcbad | nofile | malformed | hangs
    """
    import stat as _stat

    if kind in _F3_BINS:
        return _F3_BINS[kind]

    find_out = (
        "import sys\n"
        "a = sys.argv[1:]\n"
        "out = None\n"
        "for i, v in enumerate(a):\n"
        "    if v in ('-o', '--out') and i + 1 < len(a):\n"
        "        out = a[i + 1]\n"
        "if out is None:\n"
        "    sys.exit(9)\n"
    )
    bodies = {
        "good": (f"open(out, 'w', encoding='utf-8')"
                 f".write({_F3_HEADER!r} + '\\n' + {_F3_ROW!r} + '\\n')\n"
                 "print('Results have been saved to ' + out)\n"),
        # rc≠۰ ولی فایل را هم نوشته: بدترین حالت برای نشت.
        "rcbad": (f"open(out, 'w', encoding='utf-8')"
                  f".write({_F3_HEADER!r} + '\\n')\n"
                  "sys.exit(7)\n"),
        "nofile": "print('Results have been saved to ' + out)\n",
        "malformed": ("open(out, 'w', encoding='utf-8')"
                      ".write('totally,wrong,header\\n1,2,3\\n')\n"),
        "hangs": "import time\ntime.sleep(600)\n",
    }
    if kind not in bodies:
        raise AssertionError(f"unknown f3 shim kind: {kind!r}")

    path = os.path.join(_tmpdir(prefix="f3_bin_"), f"xk_{kind}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("#!/usr/bin/env python3\n" + find_out + bodies[kind])
    os.chmod(path, os.stat(path).st_mode | _stat.S_IEXEC | _stat.S_IXGRP
             | _stat.S_IXOTH)

    # سلامتِ خودِ شیم را می‌سنجیم تا تستی که روی شیمِ خراب سبز می‌شود نداشته
    # باشیم (درسِ «آینهٔ ناوفادار» در F-12: پیش‌شرط باید *اثبات* شود).
    if kind == "good":
        import subprocess as _sp
        probe = os.path.join(os.path.dirname(path), "probe.csv")
        rc = _sp.run([path, "-o", probe], stdout=_sp.DEVNULL,
                     stderr=_sp.DEVNULL).returncode
        assert rc == 0 and os.path.isfile(probe), (
            f"شیمِ f3 کار نمی‌کند (rc={rc}) ⇒ هر تستی که رویش بنا شود پوچ است")
        os.remove(probe)

    _F3_BINS[kind] = path
    return path


class _F3PrivateTemp:
    """
    `tempfile.tempdir` را فقط در طولِ فراخوانیِ سنجیده‌شده به یک پوشهٔ خصوصی
    می‌برد و بعد برمی‌گرداند.

    ناپایداریِ سنجیده‌شده: تست‌های F-3 قبلاً `l3_*` را در **پوشهٔ مشترکِ سیستم**
    (`gettempdir()`) می‌شمردند؛ هر فرآیندِ دیگری که هم‌زمان `l3_*` بسازد (اجرای
    موازیِ همین سوئیت، یا خودِ pipeline) تست را بی‌تقصیر قرمز می‌کرد. بازتولید:
    یک حلقهٔ پس‌زمینه که هر ۰.۱ ثانیه `/tmp/l3_noiseXXXX` می‌سازد ⇒
    `test_zzz_f3_a_full_l3_round_leaves_no_temp_file_behind` شکست (۴۷۰/۴۷۱).
    `mkstemp` بی‌آرگومانِ `dir` همیشه از `tempfile.tempdir` پیروی می‌کند، پس
    حساسیت به نشتِ واقعی دست‌نخورده می‌ماند و فقط نویزِ بیرونی حذف می‌شود.

    شیم و ورودیِ کش‌شده باید **پیش از** ورود ساخته شوند، وگرنه داخلِ همین
    پوشه می‌افتند و با پاک‌شدنش کش خراب می‌شود.
    """

    def __enter__(self) -> "_F3PrivateTemp":
        import tempfile as _tf
        self._saved = _tf.tempdir
        self.path = _tf.mkdtemp(prefix="f3_private_")
        _tf.tempdir = self.path
        return self

    def leftovers(self, pattern: str = "l3_*") -> list:
        import glob as _glob
        return sorted(os.path.basename(p) for p in
                      _glob.glob(os.path.join(self.path, pattern)))

    def __exit__(self, *exc) -> None:
        import shutil as _shutil
        import tempfile as _tf
        _tf.tempdir = self._saved
        _shutil.rmtree(self.path, ignore_errors=True)


def _f3_input_file() -> str:
    """یک فایلِ ورودیِ ناتهیِ بازاستفاده‌شدنی برای L3."""
    if not _F3_INPUT:
        path = os.path.join(_tmpdir(prefix="f3_in_"), "in.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("vless://f3@1.2.3.4:443?type=tcp#f3\n")
        _F3_INPUT.append(path)
    return _F3_INPUT[0]


def test_zzz_f3_an_auto_created_result_file_is_not_left_behind() -> None:
    """
    L3 وقتی خودش فایلِ خروجی را می‌سازد، باید خودش هم پاکش کند (F-3).

    نقصِ سنجیده‌شده: `run_test` با `tempfile.mkstemp(prefix="l3_", suffix=".csv")`
    یک CSV می‌ساخت و هیچ‌جا پاکش نمی‌کرد. اندازه‌گیریِ پیش از درمان با یک
    باینریِ شبیه‌سازِ xray-knife:
        هر فراخوانیِ بی‌`out_path` → ۱ فایلِ `l3_*.csv` جامانده
    و چون `pipeline.run_l3_round` به‌طورِ پیش‌فرض ۳ دور اجرا می‌کند
    (`L3_ROUNDS=3`)، هر اجرایِ CI سه فایل جا می‌گذاشت — خاموش و انباشتی.

    این تست به **رفتار** نگاه می‌کند نه به متنِ کد: می‌شمارد که در TMPDIR
    چند فایلِ تازهٔ `l3_*.csv` مانده است.
    """
    binary = _f3_fake_xray_knife()
    in_path = _f3_input_file()

    with _F3PrivateTemp() as box:
        res = realtest.run_test(in_path, binary=binary)
        new = box.leftovers("l3_*.csv")
        # نگهبانِ پوچی: اگر فایل جای دیگری ساخته شود، شمردنِ پوشهٔ خصوصی بی‌معناست.
        assert os.path.dirname(os.path.abspath(res["out_path"])) == box.path, (
            f"فایلِ خودساخته باید در پوشهٔ خصوصی ساخته شود وگرنه سنجش پوچ است؛ "
            f"شد {res['out_path']!r}")

    assert not new, (
        f"L3 فایلِ موقتِ خودش را جا گذاشت: {new}. "
        f"پیش از درمان هر فراخوانی ۱ فایل جا می‌گذاشت و `run_l3_round` سه‌تا.")

    # قرارداد نباید شکسته باشد: کلید هست، ولی فایل روی دیسک نیست.
    assert "out_path" in res, "کلیدِ out_path باید برای سازگاری باقی بماند"
    assert not os.path.exists(res["out_path"]), (
        f"فایلِ خودساخته باید حذف شده باشد، ولی هست: {res['out_path']!r}")


def test_zzz_f3_a_caller_supplied_result_file_is_never_deleted() -> None:
    """
    نیمهٔ دیگرِ قرارداد: اگر فراخوان مسیر بدهد، فایل **مالِ اوست**.

    این تست نگهبانِ افراطِ درمان است: راهِ آسانِ رفعِ نشت این بود که همیشه
    فایل را پاک کنیم؛ آن، دادهٔ فراخوان را نابود می‌کرد. هر شش فراخوانیِ
    `run_test` در همین سوئیت `out_path=` می‌دهند، پس چنین اشتباهی مستقیماً
    داده از دست می‌داد.
    """
    import tempfile as _tf

    binary = _f3_fake_xray_knife()
    work = _tf.mkdtemp(prefix="f3_owned_")
    try:
        mine = os.path.join(work, "caller_owned.csv")
        res = realtest.run_test(_f3_input_file(), binary=binary,
                                out_path=mine)
        assert os.path.isfile(mine), (
            "فایلی که فراخوان نامش را داده باید دست‌نخورده بماند؛ درمانِ F-3 "
            "نباید به «همیشه پاک کن» تبدیل شود.")
        assert res["out_path"] == mine, (
            f"out_path باید همان مسیرِ فراخوان باشد، شد {res['out_path']!r}")
    finally:
        import shutil as _shutil
        _shutil.rmtree(work, ignore_errors=True)


def test_zzz_f3_every_failure_path_also_cleans_the_temp_file() -> None:
    """
    پاک‌سازی باید در **هر** مسیرِ خروج بیفتد، نه فقط مسیرِ خوش‌بین.

    درسِ F-13: نقص در نیمهٔ کم‌ترددِ کد پنهان می‌شود. پس همهٔ شاخه‌های
    استثنایِ `run_test` جدا سنجیده می‌شوند. اندازه‌گیریِ پیش از درمان:
        موفق=۱ نشت، rc≠۰=۱ نشت، CSVِ بدشکل=۱ نشت،
        «فایل نوشته نشد»=۰، مهلت=۰، باینریِ غایب=۰، ورودیِ تهی=۰
    یعنی ۳ مسیر از ۷ نشت داشتند. پس از درمان باید هر هفت مسیر ۰ باشد،
    **و** نوعِ استثنا هم عوض نشده باشد.
    """
    import tempfile as _tf

    good_in = _f3_input_file()

    cases = [
        ("rc!=0", _f3_fake_xray_knife("rcbad"), realtest.XrayKnifeFailed, {}),
        ("no output file", _f3_fake_xray_knife("nofile"),
         realtest.OutputNotWritten, {}),
        ("malformed csv", _f3_fake_xray_knife("malformed"),
         realtest.MalformedCsv, {}),
        ("hangs", _f3_fake_xray_knife("hangs"),
         realtest.XrayKnifeFailed, {"hard_timeout": 2}),
        ("binary missing", "definitely_not_a_binary_f3_zz",
         realtest.XrayKnifeMissing, {}),
    ]

    checked = 0
    for label, binary, want_exc, extra in cases:
        with _F3PrivateTemp() as box:
            try:
                realtest.run_test(good_in, binary=binary, **extra)
            except want_exc:
                checked += 1
            except Exception as exc:                   # noqa: BLE001
                raise AssertionError(
                    f"{label}: انتظار {want_exc.__name__} بود، "
                    f"{type(exc).__name__} آمد ⇒ رفتار عوض شده است") from exc
            else:
                raise AssertionError(
                    f"{label}: باید {want_exc.__name__} می‌داد ولی نداد")
            new = box.leftovers("l3_*.csv")
        assert not new, (
            f"{label}: مسیرِ استثنا فایلِ موقت جا گذاشت: {new}")

    assert checked == len(cases), (
        f"فقط {checked} از {len(cases)} مسیرِ استثنا آزموده شد ⇒ این تست پوچ است")

    # ورودیِ تهی: پیش از ساختِ فایلِ موقت می‌شکند، ولی باید ۰ نشت بدهد.
    empty_dir = _tf.mkdtemp(prefix="f3_empty_")
    try:
        empty = os.path.join(empty_dir, "in.txt")
        with open(empty, "w", encoding="utf-8") as fh:
            fh.write("\n  \n")
        fake = _f3_fake_xray_knife()
        with _F3PrivateTemp() as box:
            try:
                realtest.run_test(empty, binary=fake)
            except realtest.EmptyInput:
                pass
            else:
                raise AssertionError("ورودیِ تهی باید EmptyInput بدهد")
            new = box.leftovers("l3_*.csv")
        assert not new, f"مسیرِ ورودیِ تهی فایلِ موقت جا گذاشت: {new}"
    finally:
        import shutil as _shutil
        _shutil.rmtree(empty_dir, ignore_errors=True)


def test_zzz_f3_a_full_l3_round_leaves_no_temp_file_behind() -> None:
    """
    سنجشِ سرتاسری: همان کاری که خطِ لولهٔ واقعی می‌کند.

    `pipeline.run_l3_round` به‌طورِ پیش‌فرض `L3_ROUNDS=3` بار `test_lines` را
    صدا می‌زند. اندازه‌گیریِ پیش از درمان: **۳ فایل** جامانده در یک دور.
    این تست همان مسیر را با باینریِ شبیه‌ساز می‌پیماید تا نشتِ انباشتیِ CI
    دیگر برنگردد.
    """
    binary = _f3_fake_xray_knife()

    with _F3PrivateTemp() as box:
        res = pipeline.run_l3_round(
            ["vless://f3@1.2.3.4:443?type=tcp#f3"], rounds=3, binary=binary)
        new = box.leftovers("l3_*")

    assert res.get("rounds") == 3, (
        f"سنجش باید سه دور باشد وگرنه پوچ است؛ شد {res.get('rounds')!r}")
    assert not new, (
        f"یک دورِ کاملِ L3 این‌ها را جا گذاشت: {new} (پیش از درمان: ۳ فایل)")


# ============================================================================
# F-6 — پاک‌سازیِ پوشه‌های موقتِ خودِ سوئیت
# ============================================================================

def test_zzz_f6_the_temp_helper_registers_and_really_removes_its_dirs() -> None:
    """
    نقصِ سنجیده‌شده (F-6): از ۱۷ فراخوانیِ ساختِ منبعِ موقت در این فایل،
    ۱۳ مورد هیچ پاک‌سازی‌ای نداشتند. با یک `TMPDIR`ِ اختصاصی و اجرای کاملِ
    سوئیت اندازه‌گیری شد: **۱۹ پوشه، ۱۸۳٬۰۹۲ بایت (۱۷۸.۸ کیلوبایت)** جا
    می‌ماند — و چون `/tmp` اینجا یک tmpfs است، نشت به رَم بود نه دیسک.

    این تست خودِ سازوکار را می‌سنجد، نه یک متنِ کد: پوشه‌ای می‌سازد، وجودش
    را تأیید می‌کند، سپس پاک‌سازیِ ثبت‌شده را صدا می‌زند و نبودش را تأیید
    می‌کند. عددِ بازگشتیِ `_tmpdir_cleanup` هم بررسی می‌شود تا تستِ
    تشریفاتی نشود (اگر تابع هیچ کاری نکند، عدد صفر می‌ماند و تست می‌شکند).
    """
    saved = list(_TMP_DIRS)
    try:
        del _TMP_DIRS[:]
        first = _tmpdir(prefix="f6_probe_a_")
        second = _tmpdir(prefix="f6_probe_b_")

        assert os.path.isdir(first) and os.path.isdir(second), (
            "کمکی باید واقعاً پوشه بسازد")
        assert first in _TMP_DIRS and second in _TMP_DIRS, (
            f"هر پوشه باید ثبت شود تا در پایان پاک شود؛ ثبت‌شده‌ها: {_TMP_DIRS}")

        # یک فایل درونش بگذار: `rmtree` باید پوشهٔ غیرخالی را هم بردارد.
        with open(os.path.join(first, "payload.txt"), "w",
                  encoding="utf-8") as handle:
            handle.write("x" * 128)

        removed = _tmpdir_cleanup()
        assert removed == 2, (
            f"باید هر ۲ پوشه پاک شود، ولی گزارش شد: {removed}")
        assert not os.path.exists(first), f"پوشهٔ غیرخالی باقی ماند: {first!r}"
        assert not os.path.exists(second), f"پوشه باقی ماند: {second!r}"
        assert not _TMP_DIRS, f"فهرست باید تخلیه شود، ولی: {_TMP_DIRS}"
    finally:
        del _TMP_DIRS[:]
        _TMP_DIRS.extend(saved)


def test_zzz_f6_cleanup_is_idempotent_and_never_raises() -> None:
    """
    پاک‌سازیِ پایانِ کار هرگز نباید علتِ خطا یا تغییرِ کدِ خروج شود.

    سه حالتِ خطرناک آزموده می‌شود:
      ۱) فراخوانیِ دوباره روی فهرستِ خالی
      ۲) پوشه‌ای که تستِ دیگری خودش پیش‌تر پاک کرده (مسیرِ ناموجود)
      ۳) مسیری که پوشه نیست بلکه فایل است
    هیچ‌کدام نباید استثنا بدهد؛ وگرنه یک سوئیتِ سبز می‌توانست با کدِ خروجِ
    غلط تمام شود.
    """
    saved = list(_TMP_DIRS)
    try:
        del _TMP_DIRS[:]

        assert _tmpdir_cleanup() == 0, "روی فهرستِ خالی باید صفر برگردد"
        assert _tmpdir_cleanup() == 0, "فراخوانیِ دوباره هم باید بی‌خطر باشد"

        gone = _tmpdir(prefix="f6_gone_")
        import shutil as _shutil
        _shutil.rmtree(gone)                     # حالتِ ۲
        assert not os.path.exists(gone)

        holder = _tmpdir(prefix="f6_hold_")
        as_file = os.path.join(holder, "not_a_dir")
        with open(as_file, "w", encoding="utf-8") as handle:
            handle.write("f")
        _TMP_DIRS.append(as_file)                # حالتِ ۳

        removed = _tmpdir_cleanup()              # نباید استثنا بدهد
        assert removed >= 1, (
            f"پوشهٔ واقعی باید پاک شده باشد؛ گزارش: {removed}")
        assert not os.path.exists(holder), "پوشهٔ واقعی باید رفته باشد"
        assert not _TMP_DIRS, "فهرست باید در هر حالت تخلیه شود"
    finally:
        del _TMP_DIRS[:]
        _TMP_DIRS.extend(saved)


def test_zzz_f6_the_atexit_hook_really_fires_at_process_exit() -> None:
    """
    قلابِ `atexit` باید **واقعاً** در پایانِ فرآیند اجرا شود.

    ★ چرا این تست وجود دارد (شکافی که جهش‌سنجی لو داد، نه حدس): در
    جهش‌سنجیِ F-6، جهشِ M5 — یعنی «ثبتِ `atexit` را حذف کن» — **زنده ماند**
    و سوئیت ۳۷۹/۳۷۹ سبز شد، در حالی که همان اجرا **۱۹ پوشه** جا گذاشت.
    دلیلش روشن بود: سه تستِ دیگر `_tmpdir_cleanup()` را **مستقیم** صدا
    می‌زنند، پس هیچ‌کدام نمی‌سنجید که قلاب خودش نصب شده است یا نه.

    تنها راهِ صادقِ سنجش، اجرای یک **فرآیندِ جدا** است: پوشه‌ای بساز، فقط
    بگذار فرآیند تمام شود، و از بیرون ببین پوشه رفته است یا نه. هیچ
    فراخوانیِ دستیِ پاک‌سازی در کار نیست.
    """
    import shutil as _shutil
    import subprocess as _sub
    import sys as _sys
    import tempfile as _tf

    box = _tf.mkdtemp(prefix="f6_atexit_")
    try:
        # فرآیندِ فرزند: مسیرِ پوشه را چاپ می‌کند و بعد طبیعی تمام می‌شود.
        code = (
            "import os, sys\n"
            f"sys.path.insert(0, {os.path.dirname(os.path.abspath(__file__))!r})\n"
            "import test_pipeline as T\n"
            "d = T._tmpdir(prefix='f6_child_')\n"
            "open(os.path.join(d, 'payload.txt'), 'w').write('x' * 64)\n"
            "assert os.path.isdir(d)\n"
            "print(d)\n"
        )
        env = dict(os.environ)
        env["TMPDIR"] = box
        proc = _sub.run([_sys.executable, "-c", code], capture_output=True,
                        text=True, env=env, timeout=300)
        assert proc.returncode == 0, (
            f"فرزند باید طبیعی تمام شود؛ rc={proc.returncode}\n"
            f"{proc.stderr[-600:]}")

        made = proc.stdout.strip().splitlines()[-1]
        # ضدِ-تشریفات: مسیر باید واقعاً درونِ همان جعبه ساخته شده باشد،
        # وگرنه «نبودنش» چیزی را ثابت نمی‌کند.
        assert made.startswith(box), (
            f"پوشهٔ فرزند باید در {box!r} باشد، ولی گزارش شد {made!r}")
        assert os.path.basename(made).startswith("f6_child_"), made

        assert not os.path.exists(made), (
            f"قلابِ atexit کار نکرد: {made!r} پس از پایانِ فرآیند باقی مانده "
            "است. (جهشِ M5 دقیقاً همین حالت بود و ۱۹ پوشه جا می‌گذاشت.)")
        assert not os.listdir(box), (
            f"جعبه باید کاملاً خالی بماند، ولی: {os.listdir(box)}")
    finally:
        _shutil.rmtree(box, ignore_errors=True)


def test_zzz_f6_no_test_creates_an_unregistered_temp_dir() -> None:
    """
    نگهبانِ بازگشت (regression guard): هر `mkdtemp`/`mkstemp`ِ تازه‌ای که کسی
    در آینده اضافه کند باید یا از `_tmpdir` بگذرد یا پاک‌سازیِ خودش را داشته
    باشد. نشتِ پوشه در یک اجرای واحد بی‌صداست و هیچ خطایی تولید نمی‌کند، پس
    تنها راهِ دیدنش شمردنِ محل‌های ساخت است.

    ★ درسِ سنجیده‌شده در نوشتنِ همین تست: نسخهٔ اولِ این نگهبان **دو موردِ
    بی‌گناه** را متهم کرد، چون تحلیلگرش فقط توابعِ سطحِ-بالا را می‌دید:
      • `_FakeXk.__enter__` (خطِ ۳۱۶۳) — یک متدِ کلاس است، و پاک‌سازی‌اش در
        `__exit__` همان کلاس با `rmtree` انجام می‌شود.
      • `_f4_tmp` (خطِ ۱۰۰۷۳) — یک کمکی است که مسیر را **برمی‌گرداند** و هر
        ۹ فراخوانش در فراخوان `os.unlink(p)` دارند.
    اندازه‌گیریِ واقعی هم همین را تأیید کرد: در اجرای پیش از درمان **صفر
    فایل** جا نمانده بود (۱۹ پوشه، ولی هیچ فایلی). پس این تست باید
    «مالکیتِ کلاسی» و «جفتِ کمکی/فراخوان» را بفهمد، وگرنه خودش باگ دارد.
    """
    import ast as _ast

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "test_pipeline.py")
    with open(path, encoding="utf-8") as handle:
        tree = _ast.parse(handle.read())

    # ── مالکیت: هر خط به نزدیک‌ترین «واحدِ پاک‌سازی» نسبت داده می‌شود.
    #    برای متدهای یک کلاس، واحد = خودِ کلاس (چون `__exit__` جای دیگری است).
    owner = {}
    for node in _ast.walk(tree):
        if isinstance(node, _ast.ClassDef):
            for line in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                owner[line] = "class:" + node.name
    for node in _ast.walk(tree):
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            for line in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                owner.setdefault(line, "func:" + node.name)
                if not owner[line].startswith("class:"):
                    owner[line] = "func:" + node.name

    # واحدهایی که در خودشان پاک‌سازی دارند
    cleaners = set()
    for node in _ast.walk(tree):
        if (isinstance(node, _ast.Call)
                and isinstance(node.func, _ast.Attribute)
                and node.func.attr in ("rmtree", "remove", "unlink")):
            unit = owner.get(node.lineno)
            if unit:
                cleaners.add(unit)

    # کمکی‌هایی که مسیر می‌سازند و برمی‌گردانند، ولی فراخوانشان پاک می‌کند:
    # اگر نامِ کمکی در تابعی صدا زده شود که همان‌جا پاک‌سازی دارد، بی‌گناه است.
    returning_helpers = set()
    for node in tree.body:
        if isinstance(node, _ast.FunctionDef):
            makes = any(isinstance(c, _ast.Call)
                        and isinstance(c.func, _ast.Attribute)
                        and c.func.attr in ("mkdtemp", "mkstemp")
                        for c in _ast.walk(node))
            returns = any(isinstance(r, _ast.Return) and r.value is not None
                          for r in _ast.walk(node))
            if makes and returns:
                returning_helpers.add(node.name)

    helper_is_cleaned = {}
    for name in returning_helpers:
        callers_cleaning = 0
        callers_total = 0
        for node in _ast.walk(tree):
            if (isinstance(node, _ast.Call) and isinstance(node.func, _ast.Name)
                    and node.func.id == name):
                unit = owner.get(node.lineno)
                if unit and unit != "func:" + name:
                    callers_total += 1
                    if unit in cleaners:
                        callers_cleaning += 1
        helper_is_cleaned[name] = (callers_total > 0
                                   and callers_cleaning == callers_total)

    offenders = []
    for node in _ast.walk(tree):
        if (isinstance(node, _ast.Call)
                and isinstance(node.func, _ast.Attribute)
                and node.func.attr in ("mkdtemp", "mkstemp")):
            unit = owner.get(node.lineno, "<module>")
            if unit == "func:_tmpdir":            # خودِ کمکیِ ثبت‌کننده
                continue
            if unit in cleaners:                  # خودش پاک‌سازی دارد
                continue
            bare = unit.split(":", 1)[-1]
            if helper_is_cleaned.get(bare):       # فراخوان‌هایش پاک می‌کنند
                continue
            offenders.append((node.lineno, unit))

    assert not offenders, (
        "این محل‌ها منبعِ موقت می‌سازند ولی نه از `_tmpdir` استفاده می‌کنند، "
        f"نه خودشان و نه فراخوان‌هایشان پاکش می‌کنند: {offenders}. "
        "پیش از درمانِ F-6 اینجا ۱۳ محل بود و هر اجرا ۱۹ پوشه / "
        "۱۸۳٬۰۹۲ بایت (۱۷۸.۸ کیلوبایت) جا می‌گذاشت.")

    # ضدِ-تشریفات: تحلیلگر باید واقعاً چیزی دیده باشد. اگر روزی الگوها عوض
    # شوند و هیچ محلی پیدا نشود، تست الکی سبز می‌ماند — این assert جلویش را
    # می‌گیرد.
    #
    # ★ این assert در همان نوبتِ نوشتن، یک اشتباهِ خودم را گرفت: آستانه را
    # روی «≥۱۵ محلِ `mkdtemp`» گذاشته بودم، ولی پس از درمان ۱۳ محل به
    # `_tmpdir(...)` تبدیل شده‌اند که در AST یک `Name` است نه `Attribute`،
    # پس شمارش به ۵ افتاد و تست شکست. عددِ درست باید **هر دو سبک** را
    # بشمارد. سنجیده‌شده پس از درمان: ۵ محلِ خام + ۱۷ فراخوانیِ `_tmpdir`
    # = ۲۲ محلِ ساختِ منبعِ موقت.
    raw = [n for n in _ast.walk(tree)
           if isinstance(n, _ast.Call) and isinstance(n.func, _ast.Attribute)
           and n.func.attr in ("mkdtemp", "mkstemp")]
    viaHelper = [n for n in _ast.walk(tree)
                 if isinstance(n, _ast.Call) and isinstance(n.func, _ast.Name)
                 and n.func.id == "_tmpdir"]
    assert len(raw) + len(viaHelper) >= 18, (
        f"تحلیلگر فقط {len(raw)} محلِ خام و {len(viaHelper)} فراخوانیِ "
        "`_tmpdir` دید؛ انتظار مجموعاً ≥۱۸ بود. یعنی الگوی جست‌وجو دیگر با "
        "کد جور نیست و تست توخالی شده است.")
    assert len(viaHelper) >= 13, (
        f"فقط {len(viaHelper)} فراخوانیِ `_tmpdir` دیده شد؛ ۱۳ محلِ نشتیِ "
        "اصلی باید از آن بگذرند، وگرنه درمانِ F-6 عقب‌گرد کرده است.")


class _f5_argv:
    """`sys.argv` را موقتاً جانشین می‌کند و **همیشه** برمی‌گرداند.

    لازم است چون `validate.main()` از `argparse` استفاده می‌کند و آن هم
    `sys.argv` را می‌خواند. اگر بازگردانی در `__exit__` نباشد، هر آزمونِ
    بعدی که به argv نگاه کند به‌شکلِ مرموزی می‌شکند — درست همان دستهٔ
    باگی که این مخزن مکرراً ثبت کرده است.

    ⚠️ چرا کلاس و نه `@contextlib.contextmanager`: `contextlib` در سطحِ
       ماژولِ این فایل import نشده (سنجیده شد: تنها base64/json/os/sys/
       urllib.parse) و افزودنِ یک importِ سطحِ ماژولِ تازه، سیاستِ
       importهای این فایل را عوض می‌کرد. یک کلاسِ ۴ خطی همان کار را
       بی‌هیچ وابستگیِ تازه می‌کند.
    """

    def __init__(self, argv):
        self._argv = list(argv)
        self._saved = None

    def __enter__(self):
        self._saved = sys.argv
        sys.argv = self._argv
        return self

    def __exit__(self, *_exc):
        sys.argv = self._saved
        return False


def _f5_healthy_tree(root: str) -> None:
    """یک درختِ خروجیِ سالم و *ساختاراً معتبر* می‌سازد (سه دستهٔ اصلی).

    عمداً حداقلی است: هدفِ این تست‌ها منطقِ دروازه است، نه غنای فیکسچر.
    """
    for cat in validate.CORE_CATEGORIES:
        os.makedirs(os.path.join(root, cat), exist_ok=True)
        with open(os.path.join(root, cat, "singbox.json"), "w",
                  encoding="utf-8") as handle:
            json.dump({"outbounds": [{"type": "direct", "tag": "d"}]}, handle)
        with open(os.path.join(root, cat, "clash.yaml"), "w",
                  encoding="utf-8") as handle:
            yaml.safe_dump({"proxies": [{"name": "n", "type": "socks5",
                                         "server": "1.2.3.4", "port": 1080}]},
                           handle)


def test_zzz_f5_an_unrecognised_status_closes_the_gate() -> None:
    """
    نقصِ سنجیده‌شده (F-5): `report["ok"]` یک **فهرستِ سیاه** بود
    (`fail == 0 and missing == 0`). هر وضعیتِ تازه‌ای که یک `check_*`
    برمی‌گرداند در `summary` شمرده می‌شد ولی در هیچ‌یک از دو شرط نمی‌آمد،
    پس دروازه سبز می‌ماند. با اجرا اندازه‌گیری شد، نه با خواندنِ کد:

        summary = {'pass': 0, 'fail': 0, 'skipped': 3, 'missing': 0, 'error': 3}
        ok      = True        ← سه موردِ خطا، و دروازه باز!

    این «باگِ خاموش» است: امروز بی‌اثر است چون هر چهار وضعیتِ تولیدشدنی
    پوشش داده شده، ولی `_run` دو کدِ اختصاصیِ ۱۲۴ (timeout) و ۱۲۵
    (استثنا) دارد و افزودنِ وضعیتِ `"timeout"` وسوسهٔ واقعی و کم‌هزینه‌ای
    است؛ آن روز، دروازه **بی‌صدا** باز می‌شد.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as root:
        _f5_healthy_tree(root)

        original = validate.check_singbox
        try:
            validate.check_singbox = (
                lambda path, binary: {"status": "error", "detail": "simulated"})
            rep = validate.validate_outputs(root)
        finally:
            validate.check_singbox = original

        # ضدِ-تشریفات: اگر وضعیتِ جعلی اصلاً وارد `summary` نشده باشد،
        # سبز/قرمزِ دروازه هیچ چیزی را ثابت نمی‌کند.
        assert rep["summary"].get("error") == 3, (
            f"فیکسچر باید سه وضعیتِ 'error' تولید کند: {rep['summary']}")
        assert rep["summary"]["fail"] == 0 and rep["summary"]["missing"] == 0, (
            "شرطِ پیشین باید در این حالت *راضی* باشد، وگرنه تست چیزِ دیگری "
            f"را می‌سنجد: {rep['summary']}")

        assert rep["ok"] is False, (
            "وضعیتِ ناشناخته باید دروازه را ببندد (fail-closed)؛ "
            f"summary={rep['summary']}")
        assert rep["offending"] == {"error": 3}, rep.get("offending")


def test_zzz_f5_the_gate_is_an_allowlist_not_a_denylist() -> None:
    """
    شکلِ ساختاریِ درمان مهم است، نه فقط نتیجه‌اش: افزودنِ `and error == 0`
    به شرطِ پیشین هم تستِ بالا را سبز می‌کرد ولی نقص را حل نمی‌کرد — چون
    وضعیتِ *بعدی* باز هم جا می‌افتاد. پس این‌جا خودِ ناوردا سنجیده می‌شود:
    «هر وضعیتی که صریحاً قابل‌قبول اعلام نشده، دروازه را می‌بندد.»

    با چهار نامِ وضعیتِ ساختگیِ متفاوت آزموده می‌شود تا مطمئن شویم درمان
    به یک نامِ خاص گره نخورده است.
    """
    import tempfile

    for bogus in ("timeout", "crashed", "unknown", "partial"):
        with tempfile.TemporaryDirectory() as root:
            _f5_healthy_tree(root)
            original = validate.check_clash
            try:
                validate.check_clash = (
                    lambda path, binary, _s=bogus: {"status": _s, "detail": "x"})
                rep = validate.validate_outputs(root)
            finally:
                validate.check_clash = original

            assert rep["summary"].get(bogus) == 3, (
                f"{bogus}: فیکسچر کار نکرد: {rep['summary']}")
            assert rep["ok"] is False, (
                f"وضعیتِ {bogus!r} باید دروازه را ببندد: {rep['summary']}")
            assert bogus in rep["offending"], rep["offending"]


def test_zzz_f5_the_fix_changes_no_verdict_for_real_statuses() -> None:
    """
    اثباتِ «صفر رگرسیون» — و این مهم‌ترین نیمهٔ کار است.

    اگر درمان، دروازه را در حالت‌های *واقعی* هم سخت‌تر می‌کرد، انتشار را
    می‌شکست. پس روی هر ترکیبِ شمارشِ چهار وضعیتِ واقعاً تولیدشدنی
    (`pass`/`fail`/`skipped`/`missing`، هر یک ۰..۲ → ۸۱ حالت) شکلِ پیشین
    و شکلِ کنونی مقایسه می‌شوند و باید در **همهٔ** موارد هم‌نظر باشند.

    توجه: این مقایسه روی *منطق* است، نه روی متنِ کد؛ پس اگر کسی فردا
    شکلِ شرط را عوض کند و رفتار را بشکند، همین‌جا دیده می‌شود.

    ⚠️ دامی که با آزمونِ جهش (mutation testing) گرفته شد و اینجا ثبت می‌شود
       تا تکرار نشود: نسخهٔ پیشینِ همین آزمون فهرستِ سفید را با
       `set(validate.ACCEPTABLE_STATUSES) if hasattr(validate,
       "ACCEPTABLE_STATUSES") else {"pass", "skipped"}` می‌گرفت. آن زمان
       `ACCEPTABLE_STATUSES` یک متغیرِ **محلیِ** `validate_outputs` بود، پس
       `hasattr` همیشه False می‌شد و آزمون در واقع رونوشتِ درون-تستیِ خودش
       را می‌سنجید، نه تولید را. اندازه‌گیریِ اجرایی: با گشاد‌کردنِ فهرستِ
       سفیدِ تولید به `("pass","skipped","fail","missing")` — دروازهٔ کاملاً
       fail-open — هر ۵ آزمونِ F-5 **سبز ماندند**. درمان: نام به سطحِ ماژول
       رفت و این‌جا **بی‌قید و شرط** خوانده می‌شود؛ اگر روزی حذف شود،
       `AttributeError` بلند می‌شکند و خاموش عقب‌نشینی نمی‌کند.
    """
    import itertools

    real = ("pass", "fail", "skipped", "missing")
    # ★ بی‌`hasattr` و بی‌جانشین: تنها منبعِ حقیقت، خودِ تولید است.
    acceptable = set(validate.ACCEPTABLE_STATUSES)
    assert acceptable == {"pass", "skipped"}, (
        "فهرستِ سفیدِ تولید عوض شده است. اگر عمدی است، اثرش را روی دروازه "
        f"بسنجید و این آزمون را با دلیلِ اندازه‌گیری‌شده به‌روز کنید: {acceptable}")

    disagreements = []
    for counts in itertools.product(range(3), repeat=len(real)):
        summary = dict(zip(real, counts))
        legacy = summary["fail"] == 0 and summary["missing"] == 0
        current = not {s for s, c in summary.items()
                       if c > 0 and s not in acceptable}
        if legacy != current:
            disagreements.append((summary, legacy, current))

    assert not disagreements, (
        "درمان نباید هیچ حکمی را برای وضعیت‌های واقعی عوض کند، ولی "
        f"{len(disagreements)} اختلاف پیدا شد؛ نمونه: {disagreements[:3]}")
    # ضدِ-تشریفات: مطمئن شو حلقه واقعاً اجرا شده و همهٔ حالت‌ها را دیده.
    assert len(list(itertools.product(range(3), repeat=4))) == 81


def test_zzz_f5_skipped_still_passes_because_that_is_the_documented_design() -> None:
    """
    مرزِ درمان، صریح و آزموده: `skipped` **باید** از دروازه بگذرد.

    وسوسهٔ «سخت‌گیریِ بیشتر» این بود که `pass > 0` هم شرط شود. سنجیده شد
    که این یک **رگرسیون** بود نه بهبود: سه تستِ موجود در همین فایل
    (`test_validate_optional_category_absence_does_not_break_the_gate`،
    تستِ دروازهٔ خروجیِ pipeline، و تستِ زنجیرهٔ F-7) در همین سندباکسِ
    بی‌باینری اجرا می‌شوند و `ok is True` را انتظار دارند. سندِ بالای
    `validate.py` هم صریح می‌گوید در نبودِ باینری، بررسیِ ساختاری جانشین
    می‌شود و «هرگز به‌دروغ pass گزارش نمی‌شود».

    چرا این نرم‌کردن خطرناک نیست: بررسیِ ساختاری اگر ایراد ببیند `fail`
    می‌دهد نه `skipped`؛ و در CI گامِ نصبِ باینری‌ها fail-closed است
    (`set -euo pipefail` + چهار checksum، بدونِ `continue-on-error`)، پس
    رسیدن به `skipped` در CI یعنی آن گام پیش‌تر کلِ job را شکسته است.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as root:
        _f5_healthy_tree(root)
        rep = validate.validate_outputs(root)

        # ضدِ-تشریفات: این ماشین واقعاً باید بی‌باینری باشد، وگرنه حالتِ
        # موردِ نظر (`skipped`) اصلاً ساخته نمی‌شود و تست پوچ است.
        assert rep["summary"]["skipped"] == 6, (
            "این تست به مسیرِ ساختاری نیاز دارد؛ اگر باینری نصب است "
            f"معنایش عوض می‌شود: {rep['summary']}")
        assert rep["summary"]["pass"] == 0, rep["summary"]
        assert rep["ok"] is True, (
            "خروجیِ سالمِ سنجیده‌شدهٔ ساختاری نباید انتشار را ببندد: "
            f"{rep['summary']}")


def test_zzz_f5_a_run_that_proved_nothing_is_visible_not_silent() -> None:
    """
    نیمهٔ شفافیت: «طبقِ طراحی» به‌معنای «نامرئی» نیست.

    پیش از این، از بیرون هیچ راهی نبود که بفهمیم یک اجرا با کلاینتِ
    واقعی سنجیده شده یا فقط ساختاری — و `validation.json` هم که در CI
    آپلود می‌شود این را نمی‌گفت. پرچمِ `real_validation` این را صریح
    می‌کند، بدونِ آنکه حکمِ دروازه را عوض کند.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as root:
        _f5_healthy_tree(root)

        rep = validate.validate_outputs(root)
        assert rep["real_validation"] is False, (
            "با نبودِ باینری، این پرچم باید False باشد: "
            f"pass={rep['summary']['pass']}")
        assert rep["ok"] is True, "پرچم نباید دروازه را عوض کند"

        # و وقتی اعتبارسنجیِ واقعی رخ دهد، True می‌شود.
        sb_orig, cl_orig = validate.check_singbox, validate.check_clash
        try:
            validate.check_singbox = (
                lambda path, binary: {"status": "pass", "detail": "real"})
            validate.check_clash = (
                lambda path, binary: {"status": "pass", "detail": "real"})
            rep2 = validate.validate_outputs(root)
        finally:
            validate.check_singbox, validate.check_clash = sb_orig, cl_orig

        assert rep2["summary"]["pass"] == 6, rep2["summary"]
        assert rep2["real_validation"] is True, rep2["summary"]
        assert rep2["ok"] is True


def test_zzz_f5_the_strict_exit_code_is_what_ci_actually_gates_on() -> None:
    """
    ★ بستنِ شکافِ **قرارداد خروج** — نقصی که با آزمونِ جهش کشف شد.

    همهٔ پنج آزمونِ F-5 روی `validate_outputs()` (تابعِ کتابخانه‌ای) کار
    می‌کنند و `report["ok"]` را می‌سنجند. ولی چیزی که انتشار را واقعاً
    می‌بندد، **کدِ خروجِ** فرآیند است:

        aggregate.yml:665
          run: python scripts/validate.py --out . --strict --json validation.json

    و این گام `continue-on-error` **ندارد** (سنجیده شد) ⇒ اگر rc≠0 باشد،
    کلِ job می‌شکند و commit نمی‌شود. پس مسیرِ `main()` → `--strict` → rc
    خودِ دروازه است، نه یک تشریفاتِ چاپی.

    اندازه‌گیریِ اجراییِ شکاف (mutation testing):
      • جهشِ `if args.strict and not rep["ok"]:` به
        `if False and args.strict and not rep["ok"]:` — یعنی حذفِ کاملِ
        دروازه — روی درختی با یک فایلِ خراب اجرا شد:
            پیش از جهش : rc=1 ، ok=False ، offending={'fail': 1}
            پس از جهش  : rc=0 ، ok=False ، offending={'fail': 1}
      • هیچ‌یک از ۳۹۳ آزمون آن را ندید (survived).
      • دلیلش با شمارش تأیید شد: ۵۱ ارجاع به `validate.*` در این فایل
        وجود دارد ولی **صفر** ارجاع به `validate.main`.

    این آزمون همان قرارداد را قفل می‌کند و عمداً `main()` را **در فرآیند**
    صدا می‌زند (نه subprocess): سریع‌تر است و به مفسرِ بیرونی وابسته نیست.
    """
    import contextlib
    import io
    import tempfile

    with tempfile.TemporaryDirectory() as root:
        _f5_healthy_tree(root)

        # ۱) درختِ سالم + --strict ⇒ rc باید ۰ باشد، وگرنه انتشارِ سالم را
        #    می‌شکستیم (همان رگرسیونی که در سندِ F-5 هشدار داده شده).
        argv = ["validate.py", "--out", root, "--strict"]
        with _f5_argv(argv), contextlib.redirect_stdout(io.StringIO()):
            rc_ok = validate.main()
        assert rc_ok == 0, (
            f"درختِ سالمِ ساختاری باید rc=0 بدهد، وگرنه CI انتشار را "
            f"بی‌دلیل می‌بندد: rc={rc_ok}")

        # ۲) همان درخت، یک فایل خراب ⇒ status می‌شود `fail` و rc باید ۱ شود.
        broken = os.path.join(root, validate.CORE_CATEGORIES[0], "singbox.json")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("{ this is not json")

        buf = io.StringIO()
        with _f5_argv(argv), contextlib.redirect_stdout(buf):
            rc_bad = validate.main()

        # ضدِ-تشریفات: مطمئن شو فیکسچر واقعاً وضعیتِ `fail` ساخته است،
        # وگرنه rc=1 می‌توانست از چیزِ دیگری بیاید و آزمون چیزی را ثابت نکند.
        rep = validate.validate_outputs(root)
        assert rep["offending"].get("fail", 0) >= 1, (
            f"فیکسچر باید حداقل یک `fail` بسازد: {rep['summary']}")
        assert rc_bad == 1, (
            f"خروجیِ خراب باید rc=1 بدهد وگرنه گامِ CI موفق می‌شود و خروجیِ "
            f"خراب commit می‌شود: rc={rc_bad}, offending={rep['offending']}")

        # ۳) و پیام باید بلند باشد، نه خاموش — وگرنه عیب‌یابی کور می‌شود.
        out = buf.getvalue()
        assert "Validation gate FAILED" in out, (
            f"دروازهٔ بسته باید دلیلش را چاپ کند: {out[-300:]!r}")

        # ۴) بدونِ `--strict` همان درختِ خراب باید rc=0 بدهد (گزارش‌گری
        #    محض). این مرزْ عمدی است و اگر عوض شود، کاربردهای غیرِ CI
        #    بی‌صدا می‌شکنند.
        with _f5_argv(["validate.py", "--out", root]), \
                contextlib.redirect_stdout(io.StringIO()):
            rc_soft = validate.main()
        assert rc_soft == 0, (
            f"بدونِ --strict باید فقط گزارش بدهد، نه شکست: rc={rc_soft}")




# ══════════════════════════════════════════════════════════════════════════════
# P6 — کدِ مرده و توضیحاتِ کهنه
#
# سه نامِ سطحِ ماژول حذف شد (`core.VALID_PREFIXES`, `geo.DBIP_URL_TEMPLATE`,
# `geo.UNKNOWN`) به‌علاوهٔ سه importِ بی‌مصرفِ `typing`. آزمون‌های زیر دو کارِ
# متفاوت می‌کنند و هیچ‌کدام جانشینِ دیگری نیست:
#
#   • آزمونِ نقطه‌ای: همان سه نام برنگردند.
#   • آزمونِ الگو (`_p6_zero_external_names`): **هر** نامِ سطحِ ماژولِ تازه‌ای
#     که صفر مصرف‌کننده داشته باشد گرفته شود. بدونِ این، فردا نامِ مردهٔ
#     چهارم بی‌صدا اضافه می‌شود و آزمونِ نقطه‌ای سبز می‌ماند.
#
# ⚠️ نکتهٔ روش: `vulture` هر فایل را جدا می‌بیند، پس هر سمبلِ میان‌ماژولی را
#    «بی‌مصرف (۶۰٪)» گزارش می‌کند — ۲۱ مثبتِ کاذب فقط در `core.py`+`state.py`.
#    این آزمون به‌جای آن، ارجاعِ **کلِ مخزن** را می‌شمارد و خطِ تعریف را کنار
#    می‌گذارد، پس مثبتِ کاذب نمی‌دهد.
# ══════════════════════════════════════════════════════════════════════════════

_P6_PROD_MODULES = ("core.py", "geo.py", "state.py", "filters.py",
                    "reachability.py", "realtest.py", "pipeline.py",
                    "aggregate.py", "validate.py", "sources.py",
                    "converters.py")

#: نام‌هایی که در P6 حذف شدند. هیچ‌یک نباید برگردد.
_P6_REMOVED = (
    ("core", "VALID_PREFIXES"),
    ("geo", "DBIP_URL_TEMPLATE"),
    ("geo", "UNKNOWN"),
)


def _p6_scripts_dir() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _p6_module_level_names(path: str):
    """(name, lineno) برای هر انتسابِ سطحِ ماژول — با AST، نه با جست‌وجویِ متن.

    جست‌وجویِ متنی روی توضیحات مثبتِ کاذب می‌دهد؛ درسِ ثبت‌شدهٔ همین مخزن
    (تستِ E-9). این تابع فقط `body`ِ سطحِ اولِ درخت را می‌بیند، پس نام‌های
    داخلِ تابع/کلاس را نمی‌شمارد.
    """
    import ast as _ast
    with open(path, "r", encoding="utf-8") as fh:
        tree = _ast.parse(fh.read())
    out = []
    for node in tree.body:
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef,
                             _ast.ClassDef)):
            out.append((node.name, node.lineno))
        elif isinstance(node, _ast.Assign):
            for t in node.targets:
                if isinstance(t, _ast.Name):
                    out.append((t.id, node.lineno))
        elif isinstance(node, _ast.AnnAssign):
            if isinstance(node.target, _ast.Name):
                out.append((node.target.id, node.lineno))
    return out


def _p6_repo_root() -> str:
    return os.path.dirname(_p6_scripts_dir())


def _p6_source_files():
    """همهٔ فایل‌هایی که ممکن است یک نام را مصرف کنند — بی‌سنگینیِ node_modules."""
    root = _p6_repo_root()
    skip_dirs = {".git", "node_modules", ".pytest_cache", ".ruff_cache",
                 ".cache", "archive"}
    keep_ext = {".py", ".yml", ".yaml", ".md", ".json", ".html", ".js",
                ".ts", ".tsx", ".css", ".sh", ".txt", ".cff", ".toml"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fn in filenames:
            if os.path.splitext(fn)[1] in keep_ext:
                yield os.path.join(dirpath, fn)


def _p6_reference_map(names):
    """{name: [(relpath, lineno), …]} — ارجاعِ واژه‌مرزیِ کلِ مخزن.

    یک‌بار همهٔ فایل‌ها را می‌خواند (نه یک‌بار به‌ازای هر نام)، وگرنه با ۳۲۴
    نام و ~۱۵۰ فایل، ۴۸٬۶۰۰ بار I/O می‌شد.
    """
    import re as _re
    if not names:
        return {}
    pat = _re.compile(r"\b(" + "|".join(_re.escape(n) for n in names) + r")\b")
    hits = {n: [] for n in names}
    root = _p6_repo_root()
    for path in _p6_source_files():
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                for i, line in enumerate(fh, 1):
                    for m in pat.finditer(line):
                        hits[m.group(1)].append(
                            (os.path.relpath(path, root), i))
        except OSError:
            continue
    return hits


def test_zzz_p6_the_names_removed_as_dead_code_did_not_come_back():
    """آزمونِ نقطه‌ای: هر سه نامِ حذف‌شده باید غایب بمانند.

    چرا نقطه‌ای هم لازم است: آزمونِ الگویِ بعدی «صفر مصرف‌کننده» را می‌گیرد.
    اگر کسی `VALID_PREFIXES` را برگرداند **و** یک‌جا مصرفش کند، آزمونِ الگو
    ساکت می‌ماند ولی همان allowlistِ متضاد با `is_proxy_config()` برگشته
    است. این آزمون آن حالت را هم می‌بندد.
    """
    for mod_name, attr in _P6_REMOVED:
        mod = sys.modules.get(mod_name)
        if mod is None:
            __import__(mod_name)
            mod = sys.modules[mod_name]
        assert not hasattr(mod, attr), (
            f"`{mod_name}.{attr}` برگشته است. این نام در P6 حذف شد چون صفر "
            f"مصرف‌کننده داشت و توضیحش هم غلط بود؛ اگر واقعاً لازم شده، اول "
            f"مصرف‌کننده‌اش را بنویسید و این آزمون را با دلیلِ سنجیده به‌روز کنید.")


def test_zzz_p6_no_module_level_name_in_scripts_has_zero_consumers():
    """آزمونِ الگو: هیچ نامِ سطحِ ماژولی نباید صفر ارجاعِ بیرونی داشته باشد.

    «ارجاعِ بیرونی» = هر مورد جز خطِ تعریفِ خودش. نامِ صفرارجاع یا کدِ مرده
    است یا API‌ای که هیچ‌کس صدا نمی‌زند؛ هر دو بدهی‌اند.

    ضدِپوچی درونِ خودِ آزمون: اگر شمارشِ کل صفر شود یعنی پیمایش شکسته و
    آزمون بی‌معنا سبز می‌ماند، پس کرانِ پایین هم بررسی می‌شود.

    ⚠️ دامی که اندازه‌گیری شد و عمداً از آن پرهیز شده: وسوسه‌انگیز است که
       خودِ همین فایلِ آزمون را از «جهانِ ارجاع» بیرون بگذاریم تا سنجه
       سخت‌گیرتر شود. اندازه‌گیریِ واقعی (روی همین ۳۱۴ نام) نشان داد آن کار
       **چهار مثبتِ کاذب** می‌سازد، چون این چهار نام عمداً فقط برای آزمون
       وجود دارند و کدِ مرده نیستند:
         • core.reset_country_cache  (قلابِ پاک‌سازیِ کش، ۱۴ ارجاعِ آزمونی)
         • core.HIDDIFY_HEADER_KEYS  (سنجهٔ سرصفحه، ۱۳ ارجاع)
         • sources.all_sources       (۳ ارجاع)
         • converters._SINGBOX_TRANSPORTS (۱ ارجاع)
       پس «ارجاع از آزمون هم ارجاع است». هزینه‌اش این است که اگر کسی نامِ
       مرده‌ای را فقط داخلِ همین فایل به‌صورت رشته بنویسد، این آزمون آن را
       نمی‌گیرد؛ درست به همین دلیل آزمونِ نقطه‌ایِ بالا جدا نگه داشته شده و
       جانشین‌پذیر نیست.
    """
    scripts = _p6_scripts_dir()
    decl = {}                      # name -> set of (relfile, lineno)
    for fn in _P6_PROD_MODULES:
        path = os.path.join(scripts, fn)
        assert os.path.exists(path), f"ماژولِ تولیدیِ «{fn}» پیدا نشد"
        for name, lineno in _p6_module_level_names(path):
            if name.startswith("__"):
                continue
            decl.setdefault(name, set()).add(
                (os.path.join("scripts", fn), lineno))

    assert len(decl) > 250, (
        f"فقط {len(decl)} نامِ سطحِ ماژول دیده شد؛ اندازه‌گیریِ زمانِ نوشتنِ این "
        f"آزمون ۳۱۴ بود ⇒ پیمایش شکسته و آزمون پوچ است")

    refs = _p6_reference_map(list(decl))
    orphans = []
    for name, decl_sites in decl.items():
        external = [(f, ln) for f, ln in refs.get(name, [])
                    if (f, ln) not in decl_sites]
        if not external:
            sites = ", ".join(f"{f}:{ln}" for f, ln in sorted(decl_sites))
            orphans.append(f"{name} ({sites})")

    assert not orphans, (
        "نامِ سطحِ ماژول با صفر مصرف‌کننده در کلِ مخزن ⇒ کدِ مرده:\n  "
        + "\n  ".join(sorted(orphans))
        + "\n(اگر عمدی است، مصرف‌کننده بنویسید یا نام را حذف کنید؛ "
          "«شاید بعداً لازم شود» بدهی است نه طراحی.)")


def test_zzz_p6_the_accept_gate_is_a_denylist_so_new_protocols_pass():
    """قفلِ طراحی: پذیرشِ کانفیگ باید فهرستِ سیاه باشد، نه سفید.

    `VALID_PREFIXES` یک allowlistِ ۲۰تایی بود کنارِ `is_proxy_config()` که
    فهرستِ سیاه است. اندازه‌گیری نشان داد آن تاپل از قبل پوسیده بود: نسبت به
    `PROTOCOL_ORDER` هفت نامِ غیرcanonical داشت (`hy`, `hy2`, `socks5`, `ss`,
    `ssr`, `warp`, `wg`) و `shadowsocksr` را جا انداخته بود. این آزمون همان
    اشتباه را می‌بندد: پروتکلی که امروز وجود ندارد هم باید پذیرفته شود.

    ⚠️ این آزمون **عمداً** به F-5 شبیه است ولی جهتش برعکس است: آن‌جا دروازهٔ
       *اعتبارسنجی* باید سفید باشد (چیزِ ناشناس = خطا)، این‌جا دروازهٔ
       *پذیرشِ پروتکل* باید سیاه باشد (پروتکلِ ناشناس = فرصت). فرقشان در
       هزینهٔ خطاست، نه در سلیقه.
    """
    future = [
        "brandnewproto://user@example.com:443?sni=a#node",
        "quicthing://aaaa@1.2.3.4:8443/path",
        "xyz2://Zm9vOmJhcg@10.0.0.1:9000",
    ]
    for line in future:
        assert core.is_proxy_config(line) is True, (
            f"پروتکلِ ناشناختهٔ «{line}» رد شد ⇒ دروازهٔ پذیرش به فهرستِ سفید "
            f"برگشته و هر پروتکلِ تازه بی‌صدا حذف می‌شود")

    # و ضدِپوچی: دروازه باید هنوز چیزهای واقعاً نامربوط را رد کند، وگرنه
    # آزمونِ بالا با یک `return True` هم سبز می‌شود.
    for bad in ("http://example.com", "https://example.com/sub",
                "ws://a.b/c", "not a config at all", "", "vless://"):
        assert core.is_proxy_config(bad) is False, (
            f"«{bad}» نباید کانفیگِ پروکسی شمرده شود")


def test_zzz_p6_geo_module_has_no_second_source_of_truth_for_the_download_url():
    """`geo.py` نباید نشانیِ دانلودِ پایگاهِ داده را تکرار کند.

    نشانی در گامِ «Download GeoIP database»ِ ورک‌فلو ساخته می‌شود. نسخهٔ دومِ
    خاموش در ماژول، اگر روزی نشانی عوض شود، به‌روز نمی‌شد و خواننده را به
    بیراهه می‌برد — و چون هیچ کدی آن را صدا نمی‌زد، هیچ آزمونی هم نمی‌شکست.

    آزمون روی **کدِ اجرایی** است نه توضیحات: توضیحِ همین حذف حق دارد نامِ
    db-ip را ببرد (همان درسی که در تستِ MaxMind ثبت شد).
    """
    import ast as _ast
    import inspect as _inspect
    import geo as _geo

    tree = _ast.parse(_inspect.getsource(_geo))
    offenders = []
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Constant) and isinstance(node.value, str):
            if "db-ip.com" in node.value or "dbip-country-lite-{" in node.value:
                offenders.append(f"خط {node.lineno}: {node.value[:60]!r}")
    assert not offenders, (
        "نشانیِ دانلودِ DB-IP دوباره داخلِ geo.py رشته‌ای شده است ⇒ منبعِ "
        f"حقیقتِ دوم: {offenders}. منبعِ حقیقت گامِ ورک‌فلو است.")

    # ضدِپوچی: خودِ ورک‌فلو باید همان نشانی را داشته باشد، وگرنه این آزمون
    # فقط ثابت می‌کند «هیچ‌جا نشانی نیست» که وضعِ خرابی است نه سالم.
    wf = _workflow_run_text()
    assert "download.db-ip.com" in wf, (
        "گامِ اجراییِ ورک‌فلو دیگر DB-IP را دانلود نمی‌کند ⇒ یا نشانی جابه‌جا "
        "شده یا این آزمون سنجهٔ خود را از دست داده است")


def test_zzz_p6_geo_reports_unknown_country_as_none_not_as_a_placeholder():
    """قفلِ رفتاری برای حذفِ `geo.UNKNOWN`.

    آن تاپل صفر مصرف‌کننده داشت، ولی وجودش این توهم را می‌ساخت که توابعِ
    `geo` در حالتِ ناشناس یک برچسبِ جانشین برمی‌گردانند. اندازه‌گیریِ AST روی
    هر سه تابع نشان داد همه `None` می‌دهند. این آزمون همان قرارداد را قفل
    می‌کند، چون `country_for_endpoint` در `core.py` بر پایهٔ «None یعنی
    نمی‌دانم» تصمیم می‌گیرد؛ اگر یک روز تاپل برگردانده شود، آن منطق بی‌صدا
    برچسبِ «Global» را حقیقتِ سنجیده‌شده می‌پندارد.
    """
    import geo as _geo

    # میزبانی که هرگز حل نمی‌شود ⇒ مسیرِ «نمی‌دانم»
    res = _geo.country_for_host("no-such-host.invalid")
    assert res is None, (
        f"میزبانِ حل‌نشدنی باید None بدهد نه جانشین؛ شد {res!r}")

    # نشانیِ رزروشدهٔ مستندسازی (RFC 5737) ⇒ در پایگاهِ داده کشوری ندارد
    assert _geo.country_of_addrs([]) is None, "فهرستِ خالی باید None بدهد"

    # و قراردادِ خروجی: هر مقدارِ غیرِNone باید تاپلِ (کد, پرچم) باشد، نه رشته
    ok = _geo.country_for_host("8.8.8.8")
    if ok is not None:
        assert isinstance(ok, tuple) and len(ok) == 2, (
            f"قراردادِ خروجیِ country_for_host شکسته: {ok!r}")
        assert ok[0] != "Global", (
            "برچسبِ جانشینِ «Global» از geo برگشت ⇒ همان چیزی که حذفِ UNKNOWN "
            "قرار بود جلویش را بگیرد")




# ── F-2 ─────────────────────────────────────────────────────────────────────
# «امضایی که دروغ می‌گوید» — پارامترِ پیش‌فرض‌ِ None با نوعِ ناپذیرندهٔ None
# ────────────────────────────────────────────────────────────────────────────

_F2_PROD_MODULES = (
    "core.py", "geo.py", "state.py", "filters.py", "reachability.py",
    "realtest.py", "pipeline.py", "aggregate.py", "validate.py",
    "sources.py", "converters.py",
)


def _f2_scripts_dir() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _f2_admits_none(node) -> bool:
    """
    آیا این حاشیه‌نویسیِ نوع، `None` را می‌پذیرد؟

    این تابع **همان** منطقِ سرشماری است که تصمیمِ F-2 بر آن سوار شد؛ عمداً
    اینجا تکرار شده تا آزمون به هیچ ابزارِ بیرونی (ruff/mypy) وابسته نباشد.
    نکته‌های سنجیده‌شده که هرکدام یک مثبتِ کاذب را حذف می‌کنند:
      • `Optional[X]`            → می‌پذیرد
      • `Union[X, None]`         → می‌پذیرد (باید داخلِ tuple را گشت)
      • `X | None`               → می‌پذیرد (BinOp/BitOr، سبکِ PEP 604)
      • `Any` و `object`         → هر چیزی، پس `None` هم
      • حاشیه‌نویسیِ رشته‌ای     → باید **بازگشتی** تجزیه شود، وگرنه
        `"Optional[int]"` به‌اشتباه «ناپذیرنده» شمرده می‌شد
    """
    import ast as _ast
    if node is None:
        return True
    if isinstance(node, _ast.Constant) and node.value is None:
        return True
    if isinstance(node, _ast.Name):
        return node.id in ("Any", "object")
    if isinstance(node, _ast.Attribute):
        return node.attr in ("Any",)
    if isinstance(node, _ast.BinOp) and isinstance(node.op, _ast.BitOr):
        return (_f2_admits_none(node.left)
                or _f2_admits_none(node.right))
    if isinstance(node, _ast.Subscript):
        base = node.value
        name = (base.id if isinstance(base, _ast.Name)
                else getattr(base, "attr", ""))
        if name == "Optional":
            return True
        if name == "Union":
            sl = node.slice
            elts = sl.elts if isinstance(sl, _ast.Tuple) else [sl]
            return any(_f2_admits_none(e) for e in elts)
        return False
    if isinstance(node, _ast.Constant) and isinstance(node.value, str):
        try:
            inner = _ast.parse(node.value, mode="eval").body
        except SyntaxError:
            return False
        return _f2_admits_none(inner)
    return False


def _f2_implicit_optional_sites(path: str):
    """
    فهرستِ `(نامِ تابع، نامِ پارامتر، شمارهٔ خط)` برای هر پارامتری که
    پیش‌فرضش literal `None` است ولی نوعش `None` را نمی‌پذیرد.

    سه دامِ اندازه‌گیری‌شده که این پیاده‌سازی از آن‌ها پرهیز می‌کند:
      ۱) توابعِ **تودرتو** هم باید دیده شوند ⇒ `ast.walk` نه `tree.body`
      ۲) `posonlyargs`/`args`/`kwonlyargs` هر یک فهرستِ پیش‌فرضِ خودشان را
         دارند و ترتیبِ چیدنشان یکسان نیست؛ `defaults` از **انتها** تراز
         می‌شود ولی `kw_defaults` هم‌طولِ `kwonlyargs` است و می‌تواند
         `None` (یعنی «پیش‌فرض ندارد») داشته باشد
      ۳) پارامترِ بی‌حاشیه‌نویسی (`x=None`) موضوعِ F-2 نیست — دروغی گفته
         نشده، فقط چیزی گفته نشده
    """
    import ast as _ast
    with open(path, encoding="utf-8") as handle:
        tree = _ast.parse(handle.read())
    out = []
    for fn in _ast.walk(tree):
        if not isinstance(fn, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            continue
        arguments = fn.args
        groups = []
        positional = list(arguments.posonlyargs) + list(arguments.args)
        if arguments.defaults:
            groups.append((positional[len(positional) - len(arguments.defaults):],
                           arguments.defaults))
        if arguments.kwonlyargs:
            groups.append((arguments.kwonlyargs, arguments.kw_defaults))
        for args, defaults in groups:
            for arg, default in zip(args, defaults):
                if default is None:
                    continue
                if not (isinstance(default, _ast.Constant)
                        and default.value is None):
                    continue
                if arg.annotation is None:
                    continue
                if _f2_admits_none(arg.annotation):
                    continue
                out.append((fn.name, arg.arg, arg.lineno))
    return out


def test_zzz_f2_no_production_signature_lies_about_accepting_none() -> None:
    """
    ★ ناوردای F-2: هیچ امضای تولیدی نباید بگوید «`int` می‌گیرم» و بعد
    `None` را پیش‌فرض بگذارد.

    این چرا **باگ** است و نه سلیقه: PEP 484 میان‌بُرِ «Optional ضمنی» را
    صریحاً پس گرفت. امروز `def f(x: int = None)` یعنی «تنها `int`»، و
    پیش‌فرضی که خودش `None` است نوعِ اعلام‌شده را **نقض** می‌کند. اثرِ
    اجراییِ حاشیه‌نویسی صفر است، پس این یک نقصِ **مستندسازی** است — ولی
    نقصی که هم mypy (`--no-implicit-optional`) هم ruff (`RUF013`) آن را
    خطا می‌شمارند و هم خواننده را به این باور می‌رساند که «این پارامتر
    هرگز None نیست»، در حالی که پیش‌فرضش همان None است.

    اندازه‌گیریِ پیش از درمان (۲۰ مورد، هر سه با ruff هم تأیید شد):
        reachability.py  ۳   |   realtest.py  ۱۱   |   pipeline.py  ۶
    و هشت ماژولِ دیگر صفر.

    ⚠️ دامی که در همین آزمون گرفته شد و ثبت می‌شود تا تکرار نشود: نسخهٔ
       اولِ این ناوردا آستانهٔ ضدِ خالی‌بودن را «> ۲۵۰ تابع» گذاشته بود —
       عددی که **حدس** بود نه اندازه‌گیری. اجرای آزمایشی همان‌جا شکست و
       عددِ واقعی را داد. اندازه‌گیریِ سنجیده‌شدهٔ همین یازده ماژول:
           توابع (با ast.walk، شاملِ تودرتوها) = ۱۷۹
           توابعِ سطحِ ماژول                    = ۱۶۹
           پارامترهای دارای پیش‌فرض             = ۴۲   ← چیزی که سرشماری
                                                        واقعاً روی آن حلقه
                                                        می‌زند
       پس آستانه بر پایهٔ **هر دو** سنجه بسته می‌شود و با فاصلهٔ ایمن زیرِ
       مقدارِ اندازه‌گیری‌شده، تا اگر سرشماری روزی از کار بیفتد (مثلاً
       `tree.body` جای `ast.walk`) بلند بشکند، نه خاموش سبز بماند.
    """
    import ast as _ast
    scripts = _f2_scripts_dir()
    seen_functions = 0
    seen_defaults = 0
    module_level_functions = 0
    offenders = {}
    for name in _F2_PROD_MODULES:
        path = os.path.join(scripts, name)
        assert os.path.isfile(path), f"production module missing: {name}"
        with open(path, encoding="utf-8") as handle:
            tree = _ast.parse(handle.read())
        module_level_functions += sum(
            1 for node in tree.body
            if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)))
        for node in _ast.walk(tree):
            if not isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                continue
            seen_functions += 1
            seen_defaults += len(node.args.defaults)
            seen_defaults += sum(1 for d in node.args.kw_defaults
                                 if d is not None)
        sites = _f2_implicit_optional_sites(path)
        if sites:
            offenders[name] = sites

    # ضدِ خالی‌بودن — با اعدادِ **اندازه‌گیری‌شده** (۱۷۹ تابع، ۴۲ پیش‌فرض)،
    # نه با عددِ دلخواه. آستانه‌ها با فاصلهٔ ایمن زیرِ آن‌ها بسته شده‌اند.
    assert seen_functions >= 150, (
        f"anti-vacuity: only {seen_functions} functions scanned across "
        f"{len(_F2_PROD_MODULES)} modules (measured 179 when written); "
        f"the census must have broken")
    assert seen_defaults >= 30, (
        f"anti-vacuity: only {seen_defaults} parameters-with-a-default were "
        f"examined (measured 42 when written); the census loop that F-2 "
        f"depends on must have broken")

    # ★ آستانهٔ **نسبی** — و دلیلِ اندازه‌گیری‌شدهٔ وجودش:
    #
    # سندِ بالا ادعا می‌کرد اگر سرشماری از `ast.walk` به `tree.body` تنزل
    # کند، آستانه‌های مطلقِ بالا «بلند می‌شکنند». با آزمونِ جهش سنجیده شد
    # که این ادعا **غلط** بود:
    #     ast.walk  → ۱۷۹ تابع / ۴۲ پیش‌فرض
    #     tree.body → ۱۶۹ تابع / ۴۱ پیش‌فرض
    # و هر دو از ۱۵۰ و ۳۰ بزرگ‌ترند ⇒ جهش **زنده می‌ماند** و ناوردا خاموش
    # کور می‌شد (۱۰ تابعِ تودرتو، شاملِ `converters.record` که خودش پارامترِ
    # پیش‌فرض-None دارد، از پیمایش می‌افتادند).
    #
    # این ادعا با یک سنجهٔ **نسبی** به دندانِ واقعی تبدیل می‌شود: پیمایشِ
    # درست باید *اکیداً* بیش از توابعِ سطحِ ماژول ببیند، چون تودرتوها وجود
    # دارند. زیرِ `tree.body` دو عدد برابر می‌شوند و این خطْ بلند می‌شکند.
    assert module_level_functions >= 140, (
        f"anti-vacuity: only {module_level_functions} module-level functions "
        f"(measured 169 when written); the traversal must have broken")
    assert seen_functions > module_level_functions, (
        f"the census saw {seen_functions} functions but {module_level_functions} "
        f"are module-level; a correct ast.walk MUST see strictly more (measured "
        f"179 > 169, i.e. 10 nested functions). Equality means the traversal "
        f"degraded to `tree.body` and nested definitions are no longer checked")

    assert not offenders, (
        "implicit-Optional signatures are back (PEP 484 revoked that "
        "shorthand; ruff RUF013 / mypy --no-implicit-optional flag it): "
        + "; ".join(f"{mod}: " + ", ".join(
            f"{fn}({arg}) @L{ln}" for fn, arg, ln in sites)
            for mod, sites in sorted(offenders.items())))


def test_zzz_f2_the_site_detector_itself_is_proven_not_assumed() -> None:
    """
    ★ گواهیِ **مثبت** برای `_f2_implicit_optional_sites` — رفعِ نقصی که با
    آزمونِ جهش کشف شد (mutant F2-M7).

    مسئله (اندازه‌گیری‌شده، نه حدس): همهٔ آزمون‌های F-2 تشخیص‌دهنده را تنها
    به‌شکلِ **منفی** به کار می‌گیرند — «هیچ متخلفی نباید پیدا شود». اما یک
    تشخیص‌دهندهٔ **کاملاً کور** هم همین شرط را برمی‌آورد! پس آن آزمون‌ها
    نسبت به شکستنِ خودِ تشخیص‌دهنده پوچ‌اند.

    سنجهٔ عددی: با تغییرِ `_ast.walk(tree)` به `tree.body` در همین
    تشخیص‌دهنده، هر ۳۹۵ آزمونِ مخزن **سبز ماندند** (mutant survived). دلیلش
    هم اندازه‌گیری شد: روی هر ۱۳ فایلِ پایتونِ فعلیِ مخزن، هر دو نسخهٔ
    درست و شکسته خروجیِ یکسانِ «صفر متخلف» می‌دهند — یعنی روی کدِ امروز
    یک «جهشِ هم‌ارز» است. اما به محضِ آنکه کسی فردا یک امضای دروغینِ
    **تودرتو** بنویسد، نسخهٔ شکسته آن را نمی‌بیند و ناوردا خاموش رد می‌شود.

    درمان: تشخیص‌دهنده را روی یک نمونهٔ ساختگی با پاسخِ **از پیش معلوم**
    اجرا می‌کنیم. این هر سه دامی را که داک‌استرینگِ خودش ادعا می‌کند
    می‌سنجد: تابعِ تودرتو، متدِ داخلِ کلاسِ تودرتو، و اینکه امضاهای درست
    به‌غلط متخلف شمرده نشوند.
    """
    import tempfile

    # ⚠️ چرا `TemporaryDirectory` و نه `_tmpdir`: نگهبانِ نشتیِ F-6 تنها
    #    `mkdtemp`/`mkstemp` را می‌شمارد؛ این context manager خودش پاک
    #    می‌کند، پس نه نشتی می‌سازد و نه شمارشِ آن نگهبان را می‌آشوبد.
    sample = (
        "from typing import Optional\n"
        "\n"
        "\n"
        "def outer_ok(a: Optional[int] = None) -> None:\n"
        "    def nested_liar(b: int = None) -> None:\n"
        "        return None\n"
        "\n"
        "    class Inner:\n"
        "        def method_liar(self, c: str = None) -> None:\n"
        "            return None\n"
        "\n"
        "        def method_ok(self, d: Optional[str] = None) -> None:\n"
        "            return None\n"
        "    return None\n"
        "\n"
        "\n"
        "def module_liar(e: float = None) -> None:\n"
        "    return None\n")

    with tempfile.TemporaryDirectory() as room:
        probe = os.path.join(room, "f2_detector_probe.py")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write(sample)
        found = _f2_implicit_optional_sites(probe)

    got = {(fn, arg) for fn, arg, _ in found}

    # ۱) امضایِ دروغینِ سطحِ ماژول باید دیده شود (کمینه‌ترین توقع).
    assert ("module_liar", "e") in got, (
        f"detector missed a module-level implicit-Optional signature: {got}")

    # ۲) ★ تابعِ **تودرتو** — همان چیزی که `tree.body` نمی‌بیند. این تنها
    #    اثباتی است که پیمایش واقعاً بازگشتی است.
    assert ("nested_liar", "b") in got, (
        "detector missed a NESTED implicit-Optional signature; the traversal "
        "has degraded from `ast.walk` to a shallow `tree.body` scan. Measured "
        "consequence: real offenders like `converters.py:record(proto: "
        f"Optional[str] = None)` live at nested depth. got={got}")

    # ۳) متدِ داخلِ کلاسِ تودرتو — عمقِ دو، برای اطمینان از اینکه پیمایش در
    #    اولین لایه متوقف نمی‌شود.
    assert ("method_liar", "c") in got, (
        f"detector missed a method inside a nested class (depth 2): {got}")

    # ۴) ضدِ مثبتِ کاذب: امضاهای **درست** نباید متخلف شمرده شوند، وگرنه
    #    تشخیص‌دهنده پرحرف می‌شود و ناوردا به‌ناچار خفه خواهد شد.
    honest = {("outer_ok", "a"), ("method_ok", "d")}
    assert not (got & honest), (
        f"detector falsely flagged correctly-annotated Optional signature(s): "
        f"{got & honest}")

    # ۵) و دقیقاً همان سه مورد، نه بیشتر — تا هیچ رفتارِ ناخواستهٔ تازه‌ای
    #    بی‌صدا وارد نشود.
    assert got == {("module_liar", "e"), ("nested_liar", "b"),
                   ("method_liar", "c")}, (
        f"detector output changed unexpectedly; expected exactly the three "
        f"planted liars, got {got}")


def test_zzz_f2_the_invariant_covers_every_python_file_not_just_eleven() -> None:
    """
    ★ بستنِ **شکافِ دامنهٔ** F-2 — نقصی که با آزمونِ جهش کشف شد.

    ناوردای اصلیِ F-2 فقط `_F2_PROD_MODULES` (یازده ماژولِ تولیدی) را
    می‌گردد. اندازه‌گیریِ اجرایی نشان داد این یک شکافِ واقعی است: با
    تزریقِ `def probe(x: int = None)` داخلِ همین فایلِ آزمون، **هیچ‌یک**
    از ۳۹۳ آزمونِ مخزن آن را ندید (mutant survived).

    چرا این «سلیقه» نیست: همان اشتباهِ RUF013 در فایلِ ۱۲٬۴۰۰ خطیِ آزمون
    هم دقیقاً همان دروغِ امضاست، و در فاز lint (۲۰۲۶-۰۸-۰۴) یک نمونهٔ
    واقعی از آن در همین فایل پیدا و رفع شد
    (`_StubL3.__init__(csv_text: str = None)`) — یعنی این شکاف فرضی نبود،
    یک بار **واقعاً** رخ داده بود.

    چرا فقط به ruff تکیه نمی‌کنیم (اندازه‌گیری‌شده، نه فرض):
      • `ruff check .` با پیکربندیِ مخزن RUF013 را روی همین فایل هم
        می‌گیرد (با یک فایلِ کاوشگر تأیید شد: rc=1)
      • ولی `grep -nE "ruff|flake8|mypy" .github/workflows/*.yml` **خالی**
        است ⇒ CI هیچ linter اجرا نمی‌کند. تنها دروازهٔ خودکار همین
        `test_pipeline.py` است. پس ناوردا باید خودش بسنجد، وگرنه محافظت
        به یک گامِ اختیاریِ محلی وابسته می‌ماند.

    دامنه: هر فایلِ پایتونِ نوشته‌شده به‌دستِ آدم در مخزن —
    `scripts/*.py` + `assets/*.py` — نه فقط آن یازده ماژول.
    """
    import glob as _glob

    scripts = _f2_scripts_dir()
    repo_root = os.path.dirname(scripts)
    targets = sorted(
        _glob.glob(os.path.join(scripts, "*.py"))
        + _glob.glob(os.path.join(repo_root, "assets", "*.py")))

    # ضدِ خالی‌بودن: اندازه‌گیریِ زمانِ نوشتن ۱۳ فایل بود (۱۲ در scripts/ و
    # ۱ در assets/). اگر الگو بشکند و صفر فایل پیدا شود، آزمون پوچ می‌ماند.
    assert len(targets) >= 12, (
        f"only {len(targets)} python files found (measured 13 when written); "
        f"the glob must have broken: {[os.path.basename(t) for t in targets]}")

    # و باید *فراتر* از یازده ماژولِ ناوردای اصلی برود، وگرنه این آزمون
    # چیزِ تازه‌ای نمی‌سنجد و تنها تکرارِ تشریفاتیِ آن است.
    extra = [os.path.basename(t) for t in targets
             if os.path.basename(t) not in _F2_PROD_MODULES]
    assert extra, (
        "this test must cover files beyond _F2_PROD_MODULES, otherwise it "
        "adds no coverage over the primary F-2 invariant")

    offenders = {}
    for path in targets:
        sites = _f2_implicit_optional_sites(path)
        if sites:
            offenders[os.path.relpath(path, repo_root)] = sites

    assert not offenders, (
        "implicit-Optional signature(s) outside the eleven production "
        "modules — PEP 484 revoked that shorthand and CI runs no linter, so "
        "this invariant is the only automated guard: "
        + "; ".join(f"{mod}: " + ", ".join(
            f"{fn}({arg}) @L{ln}" for fn, arg, ln in sites)
            for mod, sites in sorted(offenders.items())))


def test_zzz_f2_optional_is_imported_wherever_it_is_used() -> None:
    """
    درمانِ F-2 نامِ `Optional` را به سه فایل اضافه کرد؛ اگر روزی کسی
    importِ `typing` را «تمیز» کند، همهٔ آن حاشیه‌نویسی‌ها به نامِ ناموجود
    ارجاع می‌دهند.

    چرا این سکوت می‌کند و نه بلند: هر سه ماژول
    `from __future__ import annotations` دارند (سنجیده شد)، پس حاشیه‌نویسی
    **تنبل** است و در زمانِ تعریفِ تابع ارزیابی نمی‌شود — یعنی حذفِ
    `Optional` هیچ خطایی در import نمی‌دهد و تنها زمانی می‌شکند که کسی
    `typing.get_type_hints` بزند. پس ناوردا باید ایستا سنجیده شود.
    """
    import ast as _ast
    scripts = _f2_scripts_dir()
    for name in _F2_PROD_MODULES:
        path = os.path.join(scripts, name)
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        tree = _ast.parse(source)
        uses_optional = any(
            isinstance(n, _ast.Subscript)
            and isinstance(n.value, _ast.Name)
            and n.value.id == "Optional"
            for n in _ast.walk(tree))
        if not uses_optional:
            continue
        imported = set()
        for node in tree.body:
            if isinstance(node, _ast.ImportFrom) and node.module == "typing":
                imported.update(a.asname or a.name for a in node.names)
        assert "Optional" in imported, (
            f"{name} annotates with Optional[...] but does not import it "
            f"from typing (imported: {sorted(imported)})")


def test_zzz_f2_the_defaults_are_normalised_not_merely_annotated() -> None:
    """
    ★ مهم‌ترین آزمونِ F-2، و دلیلِ اینکه این بند «تغییرِ آرایشی» نیست.

    حاشیه‌نویسی در پایتون هیچ اثرِ اجرایی ندارد؛ پس عوض‌کردنِ `int` به
    `Optional[int]` به‌تنهاییِ خود هیچ چیزی را ایمن نمی‌کند. پرسشی که
    واقعاً اهمیت دارد این است: «اگر با پیش‌فرض صدا زده شود، بدنه با آن
    `None` چه می‌کند؟»

    پیش از تغییر، هر ۲۰ مورد اجرا شد (نه خوانده شد):
      • ۱۴ مورد در بدنه با `is None` / `is not None` / `or` عادی‌سازی
        می‌شوند ⇒ حاشیه‌نویسی تنها **دروغ** می‌گفت
      • ۶ مورد صرفاً به تابعِ دیگری **پاس** داده می‌شوند؛ هر شش گیرنده
        خودش عادی‌سازی می‌کند:
            resolve_binary  → `name = binary or XK_BIN`
            build_argv      → `... if x is not None else <default>`
            run_l3_round    → `if rounds is None: rounds = L3_ROUNDS`
            build_buckets   → `if fast_ms is None: ...` / `if top_n is None: ...`
      • صفر مورد `TypeError`/`AttributeError` داد

    این آزمون همان را **رفتاری** قفل می‌کند: با پیش‌فرض صدا می‌زند و
    می‌خواهد استثنا از جنسِ *دامنه* باشد، نه `TypeError`. اگر روزی کسی
    نگهبانِ `is None` را بردارد، `None` به `int()`/مقایسه/`argv` می‌رسد و
    این آزمون بلند می‌شکند.
    """
    # ۱) توابعِ خالص: باید بی‌استثنا کار کنند
    assert reachability.headroom_warning(None) is None or isinstance(
        reachability.headroom_warning(None), str), (
        "headroom_warning(None) must normalise concurrency, not crash")

    empty_l2 = reachability.check_endpoints([], None, None)
    assert isinstance(empty_l2, dict) and "open" in empty_l2, (
        "check_endpoints([], None, None) must normalise both defaults")

    empty_round = {"delays": {}, "tls": {}, "stable": [], "ever_ok": [],
                   "rounds": 1, "per_run_ok": [0], "flaky_pct": 0.0}
    buckets = pipeline.build_buckets(dict(empty_round), None, None)
    assert isinstance(buckets, dict) and "stats" in buckets, (
        "build_buckets(round, None, None) must normalise fast_ms/top_n")

    # ۲) `run_l3_round` با ورودیِ تهی: استثنا باید `EmptyInput` باشد.
    #    اگر عادی‌سازیِ `rounds` برداشته شود، `rounds < 1` روی `None`
    #    اول `TypeError` می‌دهد — یعنی *هویتِ* استثنا سنجهٔ ما است.
    try:
        pipeline.run_l3_round([], None)
    except realtest.EmptyInput:
        pass
    except TypeError as exc:                      # pragma: no cover
        raise AssertionError(
            f"rounds=None reached the comparison unnormalised: {exc}") from exc
    else:                                         # pragma: no cover
        raise AssertionError("run_l3_round([]) must raise EmptyInput")

    # ۳) `build_argv` با هر چهار پیش‌فرض: هیچ `None` نباید به خطِ فرمان برسد
    argv = realtest.build_argv("in.txt", "out.csv", binary="xk",
                               test_url=None, threads=None,
                               mdelay_ms=None, timeout_ms=None)
    assert all(isinstance(token, str) for token in argv), (
        f"a non-str leaked into argv: {argv}")
    assert not [t for t in argv if "None" in t], (
        f"a literal 'None' leaked into the command line: {argv}")
    # ضدِ خالی‌بودن: پرچم‌ها باید واقعاً با مقدارِ پیش‌فرض پر شده باشند
    for flag in ("-t", "-d", "--timeout", "-u"):
        assert flag in argv, f"{flag} missing from argv: {argv}"
        value = argv[argv.index(flag) + 1]
        assert value and value != "None", (
            f"{flag} got an empty/None value: {value!r}")

    # ۴) `resolve_binary(None)` باید به `XK_BIN` برگردد، نه `TypeError`
    try:
        realtest.resolve_binary(None)
    except realtest.XrayKnifeMissing as exc:
        assert "None" not in str(exc), (
            f"binary=None was not normalised before the lookup: {exc}")
    except TypeError as exc:                      # pragma: no cover
        raise AssertionError(
            f"resolve_binary(None) must normalise via `or XK_BIN`: {exc}"
        ) from exc


# ══════════════════════════════════════════════════════════════════════════════
# رگرسیونِ حادثهٔ ۲۰۲۶-۰۸-۲۴ — `%`ِ تنها در `path` کلِ خروجی را زمین می‌زد
# ══════════════════════════════════════════════════════════════════════════════
#
# چه شد: ۹ اجرای پشت‌سرهم fail شد و مخزن ۱ ساعت و ۲۴ دقیقه به‌روزرسانی نشد،
# چون **یک** نود از ۸٬۷۷۵ نود `path=%` داشت و sing-box کلِ سند را رد می‌کرد:
#     FATAL initialize outbound[6284]: create client transport:
#           ws: parse path: invalid URL escape "%"
# در Go هر `%` که دو رقمِ hex در پی نداشته باشد، `url.Parse` را می‌شکند؛ و چون
# این خطا در **بارگذاری** رخ می‌دهد، ۸٬۷۷۴ نودِ سالمِ دیگر هم گروگان می‌شدند.


def test_zzz_incident_20260824_lone_percent_in_path_cannot_sink_the_document():
    """`%`ِ ناقص باید ترمیم شود (نه نودِ سالم را با خود ببرد)، در هر دو خروجی."""
    # ── ۱) ترمیم بی‌اتلاف و idempotent است ──────────────────────────────────
    for raw, want in (
        ("%", "%25"),            # همان حادثهٔ واقعی
        ("/a%", "/a%25"),
        ("/a%2", "/a%252"),      # escapeِ نصفه
        ("%%", "%25%25"),
        ("100%", "100%25"),
        ("/50%off", "/50%25off"),
        ("/a%GG", "/a%25GG"),    # دو نویسهٔ غیرِ hex
        # escapeهای **معتبر** باید بایت‌به‌بایت دست‌نخورده بمانند
        ("%25", "%25"), ("%2F", "%2F"), ("%41", "%41"), ("/a%20b", "/a%20b"),
        ("/a%2fb", "/a%2fb"), ("/", "/"), ("", ""), ("/ws?ed=2048", "/ws?ed=2048"),
    ):
        got = converters._safe_transport_path(raw)
        assert got == want, f"{raw!r} → {got!r}، انتظار {want!r}"
        assert converters._safe_transport_path(got) == got, \
            f"ترمیم idempotent نیست: {raw!r} → {got!r} → " \
            f"{converters._safe_transport_path(got)!r}"
    # ورودیِ غیرِ رشته نباید استثنا بدهد
    assert converters._safe_transport_path(None) == ""

    # ── ۲) هیچ transportِ sing-boxی نباید `%`ِ ناقص بیرون بدهد ──────────────
    for net in ("ws", "websocket", "httpupgrade", "h2", "http"):
        tr = converters._singbox_transport({"network": net, "path": "%"})
        assert tr, f"{net} → {tr!r}"
        paths = tr["path"] if isinstance(tr["path"], list) else [tr["path"]]
        for pv in paths:
            assert not _BAD_PCT.search(pv), f"{net} مسیرِ خراب داد: {pv!r}"

    # ── ۳) قرینهٔ Clash: mihomo این را در `-t` قبول می‌کند ولی هنگامِ اتصال
    #      «parse url % error: invalid URL escape» می‌دهد ⇒ نودِ بی‌صدا مرده.
    for net, key in (("ws", "ws-opts"), ("httpupgrade", "ws-opts"),
                     ("h2", "h2-opts"), ("http", "http-opts")):
        out: dict = {}
        converters._clash_transport_opts({"network": net, "path": "%"}, out)
        pv = out[key]["path"]
        for one in (pv if isinstance(pv, list) else [pv]):
            assert not _BAD_PCT.search(one), f"clash/{net} مسیرِ خراب داد: {one!r}"

    # ── ۴) آزمونِ سرتاسری روی همان خطِ واقعیِ حادثه ─────────────────────────
    # منبعِ بالادست `path=%25` می‌فرستد و `parse_qs` آن را به `%` decode می‌کند —
    # یعنی این خط بی‌هیچ دست‌کاری، دقیقاً همان بحران را بازتولید می‌کند.
    line = ("vless://f798a2c4-c51b-409d-b349-ca8455b36796@188.114.97.4:8443"
            "?type=ws&security=tls&sni=chopin.adaspoloandco.com&path=%25"
            "#CA%20%F0%9F%87%A8%F0%9F%87%A6%20%7C%20%40Raydikalx")
    doc = json.loads(converters.build_singbox_json([line]))
    ws_paths = [o["transport"]["path"] for o in doc["outbounds"]
                if isinstance(o.get("transport"), dict)
                and "path" in o["transport"]]
    assert ws_paths, "نودِ حادثه از خروجیِ sing-box افتاد — نباید حذف شود"
    for pv in ws_paths:
        assert not _BAD_PCT.search(pv), f"مسیرِ خراب به sing-box رسید: {pv!r}"
    # و نود باید در Clash هم حاضر و سالم باشد (نه حذف، نه خراب)
    clash = yaml.safe_load(converters.build_clash_yaml([line]))
    ws_nodes = [px for px in clash["proxies"] if px.get("network") == "ws"]
    assert ws_nodes, "نودِ حادثه از خروجیِ Clash افتاد — نباید حذف شود"
    for px in ws_nodes:
        assert not _BAD_PCT.search(px["ws-opts"]["path"]), \
            f"مسیرِ خراب به Clash رسید: {px['ws-opts']['path']!r}"


#: همان قاعدهٔ Go: `%` که دو رقمِ hex در پی ندارد. عامدانه این‌جا **مستقل** از
#: پیاده‌سازی بازنویسی شده تا اگر رجکسِ `converters` روزی سهواً شل شود، آزمون
#: همراهش شل نشود (یک آزمون که از خودِ کدِ زیرِ آزمون قرض بگیرد، هیچ نمی‌سنجد).
_BAD_PCT = re.compile(r"%(?![0-9A-Fa-f]{2})")


# ──────────────────────────────────────────────────────────────────────────────
# 🌍 `Countries/` — تفکیکِ کانفیگ‌های تأییدشده بر پایهٔ کشور
# ──────────────────────────────────────────────────────────────────────────────
# چرا این بخش این‌قدر تست دارد: `Countries/` تنها خروجی‌ای در این مخزن است که
# **تعدادِ فایل‌هایش متغیر** است. بقیهٔ پوشه‌ها همیشه همان چهار فایل را دارند،
# ولی این‌جا مجموعهٔ فایل‌ها با هر دور عوض می‌شود — و ماشینِ انتشار (که درخت را
# از ANCHOR می‌سازد و بعد `git add -A` می‌زند) فایلی را که این دور نوشته نشود
# **تا ابد** بازمنتشر می‌کند. پس «نوشتنِ درست» کافی نیست؛ «نوشتنِ درست + حذفِ
# درست» باید قفل شود.


def _cty_line(code: str, ip: str = "1.2.3.4", port: int = 443,
              tag: str = "AAA111") -> str:
    """یک سطرِ برندشدهٔ نمونه با برچسبِ کشورِ دلخواه.

    شکلِ برچسب عیناً همان است که `core` می‌سازد (`core.py` ۱۲۷۳/۱۲۹۶):
    `CODE FLAG | @Raydikalx | tag`.
    """
    flag = geo.flag_of(code) if code != "Global" else "🌐"
    return (f"ss://YWVzLTI1Ni1nY206cGFzcw==@{ip}:{port}"
            f"#{code} {flag} | {core.BRAND_CHANNEL} | {tag}")


def test_zzz_cty_reads_the_country_from_the_remark_not_from_the_network() -> None:
    """کدِ کشور از برچسبِ خودِ سطر خوانده می‌شود، نه با پرس‌وجویِ شبکه.

    چرا این قاعده مهم است: `aggregate.py` پیش از `pipeline.py` اجرا می‌شود
    (گامِ ۴۴۴ در برابرِ ۶۵۴ ورک‌فلو) و برچسب را نوشته. اگر این‌جا مکان را
    از نو می‌سنجیدیم، یک جابه‌جاییِ DNS بینِ دو گام می‌توانست کانفیگی را
    در `all/` آلمان و در `Countries/` فرانسه نشان دهد — و کاربر هرگز
    نمی‌فهمید کدام درست است.
    """
    assert countries.country_code_of(_cty_line("DE")) == "DE"
    assert countries.country_code_of(_cty_line("Global")) == "Global"
    # میزبانی که DNS‌اش قطعاً به آلمان نمی‌رسد، ولی برچسبش DE است:
    # خروجی باید DE بماند، یعنی شبکه پرسیده نشده.
    line = _cty_line("DE", ip="203.0.113.7")   # TEST-NET-3، مسیریابی‌نشدنی
    assert countries.country_code_of(line) == "DE"


def test_zzz_cty_label_parser_rejects_everything_that_is_not_a_country() -> None:
    """هر برچسبِ ناجور باید `None` شود — این خطِ دفاعیِ نامِ فایل است.

    این رشته در نهایت به `os.path.join` می‌رسد. اگر تجزیه‌کننده شل باشد،
    یک remarkِ خصمانه می‌تواند به نامِ فایل تبدیل شود. همهٔ این موارد روی
    دادهٔ واقعی هم سنجیده شدند (۲۰٬۷۵۵ سطر، صفر موردِ تجزیه‌نشده).
    """
    bad = [
        "ss://x@1.2.3.4:1#../../etc/passwd | @Raydikalx | t",
        "ss://x@1.2.3.4:1#DE/../.. | @Raydikalx | t",
        "ss://x@1.2.3.4:1#de 🇩🇪 | @Raydikalx | t",      # حروفِ کوچک
        "ss://x@1.2.3.4:1#DEU 🇩🇪 | @Raydikalx | t",     # سه‌حرفی
        "ss://x@1.2.3.4:1#ＤＥ 🇩🇪 | @Raydikalx | t",     # یونیکدِ تمام‌عرض
        "ss://x@1.2.3.4:1#DE 🇩🇪",                        # بی‌جداکننده
        "ss://x@1.2.3.4:1#",                              # فرگمنتِ خالی
        "ss://x@1.2.3.4:1",                               # بی‌فرگمنت
        "",
        "# a comment",
    ]
    for line in bad:
        got = countries.country_code_of(line)
        assert got is None, f"برچسبِ ناجور پذیرفته شد: {line!r} → {got!r}"


def test_zzz_cty_slug_can_never_escape_the_output_directory() -> None:
    """`slug_for` لیستِ سفید است، نه لیستِ سیاه — پس فرار از پوشه ناممکن است.

    لیستِ سیاه («این کاراکترها را حذف کن») همیشه سوراخ دارد؛ لیستِ سفید
    («تنها این کاراکترها بمانند») ندارد. سنجش روی هر ۲۵۱ نامِ انگلیسیِ
    پایگاه‌داده: صفر نامِ ناایمن، صفر برخوردِ نام.
    """
    hostile = ["../../etc/passwd", "..", "/", "C:\\Windows", "Germany/../../x",
               "\x00evil", "  ", "日本", "a/b/c", "....//....//x"]
    for name in hostile:
        s = countries.slug_for(name)
        assert "/" not in s and "\\" not in s, f"جداکننده در slug ماند: {s!r}"
        assert ".." not in s, f"پیمایشِ مسیر در slug ماند: {s!r}"
        assert countries.is_safe_slug(s) or s == "", \
            f"slugِ ناایمن ولی پذیرفته‌شده: {s!r}"
    # نام‌های واقعیِ پایگاه‌داده که شکل عوض می‌کنند — هر سه باید خوانا بمانند
    assert countries.slug_for("Guinea-Bissau") == "Guinea_Bissau"
    assert countries.slug_for("U.S. Virgin Islands") == "U_S_Virgin_Islands"
    assert countries.slug_for("Bonaire, Saint Eustatius and Saba ") == \
        "Bonaire_Saint_Eustatius_and_Saba"
    # نامِ لاتینِ با نشانه باید ASCII شود، نه حذف
    assert countries.slug_for("Åland Islands") == "Aland_Islands"


def test_zzz_cty_grouping_keeps_every_config_exactly_once() -> None:
    """گروه‌بندی نه کانفیگی گم می‌کند و نه تکراری می‌سازد.

    این حساب باید سر برسد، وگرنه کاربرِ یک کشور کانفیگی را نمی‌بیند که
    در `verified/` هست. روی دادهٔ زندهٔ ۱۲۴۶ سطری سنجیده شد: ۱۲۴۶ ورودی،
    ۱۲۴۶ خروجی، صفر گم‌شده، صفر تکراری.
    """
    lines = ([_cty_line("DE", ip=f"1.1.1.{i}") for i in range(5)] +
             [_cty_line("FR", ip=f"2.2.2.{i}") for i in range(3)] +
             [_cty_line("US", ip="3.3.3.3")])
    groups = countries.group_by_country(lines)
    assert sorted(groups) == ["DE", "FR", "US"]
    assert [len(groups[c]) for c in ("DE", "FR", "US")] == [5, 3, 1]
    flat = [x for c in groups for x in groups[c]]
    assert len(flat) == len(lines), "گروه‌بندی تعداد را عوض کرد"
    assert len(set(flat)) == len(set(lines)), "گروه‌بندی تکراری ساخت"


def test_zzz_cty_global_never_becomes_a_country_file() -> None:
    """«Global» یک کشور نیست و فایلی به نامِ کشور نمی‌سازد.

    روی `verified/` عملاً صفر موردِ Global هست (چون کانفیگی که واقعاً وصل
    شده، نشانیِ قابلِ مکان‌یابی دارد) — ولی این تست آن واقعیت را به
    *قاعده* تبدیل می‌کند، تا اگر روزی منبع عوض شد، `Global.txt` بی‌صدا
    ظاهر نشود.
    """
    groups = countries.group_by_country(
        [_cty_line("Global"), _cty_line("Global", ip="9.9.9.9"),
         _cty_line("DE")])
    assert "Global" not in groups
    assert sorted(groups) == ["DE"]

    out = _tmpdir("cty_glob_")
    countries.write_countries(out, [_cty_line("Global")])
    base = os.path.join(out, countries.COUNTRIES_DIR)
    present = sorted(os.listdir(base)) if os.path.isdir(base) else []
    assert "Global.txt" not in present
    assert not [p for p in present if p.endswith(".txt")], \
        f"از ورودیِ تماماً Global فایل ساخته شد: {present}"


def test_zzz_cty_every_config_survives_a_real_write() -> None:
    """نوشتنِ واقعی: ورودی و مجموعِ فایل‌ها باید دقیقاً برابر باشند."""
    lines = ([_cty_line("DE", ip=f"5.5.5.{i}") for i in range(7)] +
             [_cty_line("JP", ip=f"6.6.6.{i}") for i in range(2)])
    out = _tmpdir("cty_write_")
    stats = countries.write_countries(out, lines)
    assert stats["countries"] == 2, stats
    assert stats["configs"] == 9, stats
    assert stats["failed"] == {}, stats

    base = os.path.join(out, countries.COUNTRIES_DIR)
    written = []
    for name in sorted(os.listdir(base)):
        if not name.endswith(".txt"):
            continue
        with open(os.path.join(base, name), encoding="utf-8") as fh:
            written += [ln.rstrip("\n") for ln in fh
                        if ln.strip() and not ln.startswith("#")]
    assert len(written) == len(lines), \
        f"ورودی {len(lines)} ولی خروجی {len(written)}"
    assert set(written) == set(lines), "محتوا در نوشتن عوض شد"


def test_zzz_cty_header_is_inside_the_hiddify_window() -> None:
    """سرآیند باید در ۲۹ خطِ نخست جا شود و بلوکِ Hiddify **اول** باشد.

    Hiddify تنها ۲۹ خطِ نخستِ فایل را برای یافتنِ کلیدهای پروفایل
    می‌خواند؛ اگر بلوک پایین‌تر بیفتد، عنوان و بازهٔ به‌روزرسانی خوانده
    نمی‌شود و کاربر یک اشتراکِ بی‌نام می‌بیند.
    """
    if not geo.database_available():
        return          # نامِ کشورها از پایگاه می‌آید؛ نبودش نباید انتشار را نگه دارد
    out = _tmpdir("cty_hdr_")
    countries.write_countries(out, [_cty_line("DE")])
    path = os.path.join(out, countries.COUNTRIES_DIR, "Germany.txt")
    assert os.path.isfile(path), os.listdir(
        os.path.join(out, countries.COUNTRIES_DIR))
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    assert lines[0].startswith("#profile-title:"), lines[0]
    assert core.BRAND_CHANNEL in lines[0]
    for key in ("#profile-update-interval:", "#subscription-userinfo:",
                "#support-url:", "#profile-web-page-url:"):
        hits = [i for i, ln in enumerate(lines[:29]) if ln.startswith(key)]
        assert hits, f"کلیدِ {key} در پنجرهٔ ۲۹ خطیِ Hiddify نیست"
    first_cfg = next(i for i, ln in enumerate(lines)
                     if ln and not ln.startswith("#"))
    assert first_cfg < 29, f"نخستین کانفیگ در خطِ {first_cfg} — بیرونِ پنجره"
    # معیار باید **در خودِ فایل** توضیح داده شده باشد، نه فقط در README:
    # کاربری که فقط لینک را دارد باید بداند این فهرست چه چیزی را تضمین می‌کند.
    head = "\n".join(lines[:29])
    assert "verified" in head, "منبعِ داده در سرآیند توضیح داده نشده"


def test_zzz_cty_a_vanished_country_is_swept_not_republished() -> None:
    """★ فایلِ کشوری که این دور تولید نمی‌شود باید **حذف** شود.

    این مهم‌ترین تستِ این بخش است. ماشینِ انتشار درخت را از ANCHOR
    می‌سازد و بعد `git add -A` می‌زند، و `actions/checkout` فایل‌های دورِ
    قبل را روی دیسک برگردانده — پس فایلی که این دور نوشته نشود تا ابد
    بازمنتشر می‌شود و کاربر دادهٔ **کهنه** را تازه می‌پندارد.

    و این خطر نظری نیست: سنجش نشان داد ۲۳ کد در `all/` هستند که در
    `verified/` نیستند، یعنی مجموعهٔ کشورها واقعاً بینِ دورها می‌چرخد.
    """
    if not geo.database_available():
        return          # نامِ کشورها از پایگاه می‌آید؛ نبودش نباید انتشار را نگه دارد
    out = _tmpdir("cty_sweep_")
    countries.write_countries(out, [_cty_line("DE"), _cty_line("KE")])
    base = os.path.join(out, countries.COUNTRIES_DIR)
    before = set(os.listdir(base))
    assert "Kenya.txt" in before, before

    # دورِ دوم: کنیا از verified/ بیرون رفته
    stats = countries.write_countries(out, [_cty_line("DE")])
    after = set(os.listdir(base))
    assert "Kenya.txt" not in after, "فایلِ کشورِ رفته باقی ماند (بازانتشارِ کهنه)"
    assert "Germany.txt" in after
    assert "Kenya.txt" in stats["pruned"], stats["pruned"]


def test_zzz_cty_sweep_only_touches_its_own_txt_files() -> None:
    """جارو نباید چیزی بیرون از قلمروِ خودش را لمس کند.

    یک تابعِ حذف‌کننده که دامنه‌اش دقیق نباشد، خطرناک‌تر از فایلِ کهنه
    است. این تست هم فایلِ غیر-txt در همان پوشه و هم پوشه‌های منبع را
    می‌گذارد و بررسی می‌کند دست‌نخورده بمانند.
    """
    out = _tmpdir("cty_scope_")
    base = os.path.join(out, countries.COUNTRIES_DIR)
    os.makedirs(base, exist_ok=True)
    keep_md = os.path.join(base, "NOTES.md")
    with open(keep_md, "w", encoding="utf-8") as fh:
        fh.write("keep me\n")
    subdir = os.path.join(base, "sub")
    os.makedirs(subdir, exist_ok=True)
    nested = os.path.join(subdir, "Nested.txt")
    with open(nested, "w", encoding="utf-8") as fh:
        fh.write("nested\n")
    src_dir = os.path.join(out, "verified")
    os.makedirs(src_dir, exist_ok=True)
    src_file = os.path.join(src_dir, "configs.txt")
    with open(src_file, "w", encoding="utf-8") as fh:
        fh.write("source must survive\n")

    countries.write_countries(out, [_cty_line("DE")])

    assert os.path.isfile(keep_md), "فایلِ غیر-txt حذف شد"
    assert os.path.isfile(nested), "جارو بازگشتی عمل کرد — نباید"
    with open(src_file, encoding="utf-8") as fh:
        assert fh.read().strip() == "source must survive", "پوشهٔ منبع لمس شد"


def test_zzz_cty_an_empty_round_prunes_everything_including_the_index() -> None:
    """دورِ بی‌کانفیگ: همه‌چیز جارو می‌شود و فهرست هم می‌رود.

    چرا فهرست هم باید برود: اگر بماند، به فایل‌هایی اشاره می‌کند که همین
    حالا حذف شده‌اند و کاربر برای هر کشور یک ۴۰۴ می‌گیرد.

    و چرا «حذف» و نه «فایلِ خالی» — همان استدلالِ
    `aggregate._remove_if_exists`: پاسخِ ۲۰۰ با بدنهٔ خالی باعث می‌شود
    کلاینتِ اشتراک لیستش را با «هیچ» جانشین کند، ولی ۴۰۴ باعث می‌شود
    لیستِ قبلی را نگه دارد.
    """
    out = _tmpdir("cty_empty_")
    countries.write_countries(out, [_cty_line("DE"), _cty_line("FR")])
    base = os.path.join(out, countries.COUNTRIES_DIR)
    assert countries.INDEX_NAME in os.listdir(base)

    stats = countries.write_countries(out, [])
    assert stats["countries"] == 0 and stats["configs"] == 0, stats
    left = sorted(os.listdir(base)) if os.path.isdir(base) else []
    assert not [p for p in left if p.endswith(".txt")], f"فایلِ txt ماند: {left}"
    assert countries.INDEX_NAME not in left, "فهرستِ کهنه ماند"
    # و هیچ فایلِ خالی‌ای هم جایش نوشته نشده باشد
    for name in left:
        full = os.path.join(base, name)
        if os.path.isfile(full):
            assert os.path.getsize(full) > 0, f"فایلِ خالی منتشر شد: {name}"


def test_zzz_cty_repeated_runs_are_byte_identical() -> None:
    """دو اجرا روی یک ورودی باید فایل‌های یکسان بدهند (بی‌تعیّنی ممنوع).

    چرا: هر بایتِ تغییرکرده یک blobِ تازه در تاریخِ git است و این خروجی
    روزی ۹۶ بار منتشر می‌شود. اگر ترتیبِ سطرها یا نامِ فایل‌ها بینِ دو
    اجرا بلرزد، مخزن بی‌دلیل باد می‌کند.
    """
    lines = [_cty_line("DE", ip=f"7.7.7.{i}") for i in range(4)] + \
            [_cty_line("NL", ip=f"8.8.8.{i}") for i in range(3)]
    out = _tmpdir("cty_idem_")

    def snapshot() -> dict:
        base = os.path.join(out, countries.COUNTRIES_DIR)
        snap = {}
        for name in sorted(os.listdir(base)):
            if name == countries.INDEX_NAME:      # مُهرِ زمانی دارد
                continue
            with open(os.path.join(base, name), encoding="utf-8") as fh:
                snap[name] = fh.read()
        return snap

    countries.write_countries(out, lines)
    first = snapshot()
    countries.write_countries(out, lines)
    assert snapshot() == first, "اجرای دوم فایل‌های متفاوتی داد"
    assert first, "هیچ فایلی نوشته نشد"


def test_zzz_cty_index_only_advertises_files_that_exist() -> None:
    """`Countries/index.json` تنها فایلِ **موجود** را تبلیغ می‌کند.

    همان قراردادی که `aggregate.build_index` و `pipeline.merge_index`
    دارند: تبلیغِ فایلِ ناموجود یعنی ۴۰۴ در دستِ کاربر.
    """
    lines = [_cty_line("DE"), _cty_line("FR", ip="4.4.4.4"),
             _cty_line("FR", ip="4.4.4.5")]
    out = _tmpdir("cty_idx_")
    countries.write_countries(out, lines)
    base = os.path.join(out, countries.COUNTRIES_DIR)
    with open(os.path.join(base, countries.INDEX_NAME), encoding="utf-8") as fh:
        doc = json.load(fh)

    assert doc["source"] == "verified", doc.get("source")
    assert doc["stats"]["configs"] == 3, doc["stats"]
    assert doc["stats"]["countries"] == 2, doc["stats"]
    for entry in doc["countries"]:
        rel = entry["file"]
        assert os.path.isfile(os.path.join(out, rel)), \
            f"فهرست فایلِ ناموجود را تبلیغ کرد: {rel}"
        assert entry["count"] > 0
        assert entry["code"] and entry["flag"]
    # مرتب‌سازی: پرشمارترین کشور اول — کاربر معمولاً همان را می‌خواهد
    counts = [e["count"] for e in doc["countries"]]
    assert counts == sorted(counts, reverse=True), counts
    # جمعِ فهرست باید با جمعِ فایل‌ها بخواند
    assert sum(counts) == doc["stats"]["configs"]


def test_zzz_cty_falls_back_to_iso_codes_when_the_database_is_missing() -> None:
    """بی پایگاه‌دادهٔ GeoIP هم باید کار کند — با نامِ کدِ ISO.

    این حالت **واقعاً ممکن** است و نه فرضی: گامِ «Verify GeoIP» ورک‌فلو
    warn-only است (هشدار می‌دهد و با `SystemExit(0)` رد می‌شود)، پس یک
    اجرا با پایگاه‌دادهٔ غایب می‌تواند رخ دهد. در آن حالت باید
    `Countries/DE.txt` بسازیم — کم‌تر خوانا ولی درست — نه این‌که کلِ
    قابلیت بی‌صدا ناپدید شود.
    """
    out = _tmpdir("cty_nodb_")
    saved_path = geo.MMDB_PATH
    saved_reader = getattr(geo, "_reader", None)
    saved_tried = getattr(geo, "_reader_tried", None)
    try:
        geo.MMDB_PATH = os.path.join(out, "definitely-absent.mmdb")
        geo.reset()
        if hasattr(geo, "_reader"):
            geo._reader = None
        if hasattr(geo, "_reader_tried"):
            geo._reader_tried = False
        assert not geo.database_available(), "پایگاه‌داده باید غایب باشد"
        stats = countries.write_countries(
            out, [_cty_line("DE"), _cty_line("FR", ip="4.4.4.4")])
    finally:
        geo.MMDB_PATH = saved_path
        if saved_reader is not None or hasattr(geo, "_reader"):
            geo._reader = saved_reader
        if saved_tried is not None or hasattr(geo, "_reader_tried"):
            geo._reader_tried = saved_tried
        geo.reset()

    assert stats["countries"] == 2, stats
    base = os.path.join(out, countries.COUNTRIES_DIR)
    txts = sorted(p for p in os.listdir(base) if p.endswith(".txt"))
    assert txts == ["DE.txt", "FR.txt"], txts
    assert stats["named_from_db"] == 0, stats


def test_zzz_cty_name_scan_respects_its_time_budget() -> None:
    """اسکنِ نام باید بودجهٔ زمانی داشته باشد، وگرنه دور را کند می‌کند.

    اگر کدی در پایگاه‌داده **نباشد**، زودخروج هرگز رخ نمی‌دهد و اسکن تا
    ته می‌رود. سنجش با کدِ ساختگیِ `QQ`: ۱۰٫۷۰ ثانیه و ۱٬۳۷۲٬۲۴۸ گام —
    برای خطِ لوله‌ای که روزی ۹۶ بار اجرا می‌شود پذیرفتنی نیست. این تست
    وجودِ سقف را قفل می‌کند، نه یک عددِ زمانیِ خاص را (که روی ماشینِ
    کندتر می‌لرزد).
    """
    assert countries.NAME_SCAN_BUDGET > 0, "بودجه باید مثبت باشد"

    class _NeverEndingReader:
        """پایگاه‌دادهٔ بی‌پایان: اگر سقف کار نکند، این تست هرگز تمام نمی‌شود."""

        def __init__(self) -> None:
            self.steps = 0

        def __iter__(self):
            while True:
                self.steps += 1
                yield ("0.0.0.0/0", {"country": {"iso_code": "XX",
                                                 "names": {"en": "Nowhere"}}})

    reader = _NeverEndingReader()
    found = countries._scan_names(["QQ"], reader, budget=0.01)
    assert found == {}, found
    assert reader.steps > 0, "اسکن اصلاً اجرا نشد"
    assert reader.steps < 10_000_000, "سقفِ زمانی عمل نکرد"

    # و برای کدی که واقعاً هست، زودخروج باید بزند (نه اسکنِ کامل)
    reader2 = _NeverEndingReader()
    found2 = countries._scan_names(["XX"], reader2, budget=5.0)
    assert found2 == {"XX": "Nowhere"}, found2
    assert reader2.steps == 1, f"زودخروج نزد: {reader2.steps} گام"


def test_zzz_cty_a_wrong_geoip_record_never_produces_a_wrong_name() -> None:
    """★ گاردِ `iso_code == code` — بی آن، نامِ فایل غلط می‌شود.

    این با سنجش کشف شد نه با حدس: روی دادهٔ زنده، هدف‌گیریِ بی‌گارد ۴
    نامِ غلط داد (`AE`→«United States»، `IR`→«Poland»، `PT`→«France»،
    `SC`→«Netherlands»)، چون برچسبِ سطر با پایگاه‌دادهٔ ماهِ قبلِ کش‌شدهٔ
    CI نوشته شده بود و نشانی در نسخهٔ تازه کشورش عوض شده.

    یعنی «فایلِ AE.txt» می‌توانست «United_States.txt» نام بگیرد و با
    فایلِ واقعیِ آمریکا قاطی شود. گارد باید رکوردِ ناهمخوان را **رد** کند.
    """
    class _LyingReader:
        def get(self, ip):                     # noqa: D401
            # هر پرس‌وجو کشورِ غلط برمی‌گرداند
            return {"country": {"iso_code": "US",
                                "names": {"en": "United States"}}}

        def __iter__(self):
            return iter(())                    # اسکنِ پشتیبان هیچ نمی‌یابد

    groups = {"AE": [_cty_line("AE", ip="1.2.3.4")]}
    got = countries._targeted_names(groups, _LyingReader())
    assert got == {}, f"رکوردِ ناهمخوان پذیرفته شد: {got}"

    # و در مسیرِ کامل، نتیجه باید به کدِ ISO برگردد نه نامِ غلط
    names = {}
    names.update(countries._targeted_names(groups, _LyingReader()))
    for code in groups:
        names.setdefault(code, code)
    assert names == {"AE": "AE"}, names
    assert countries.slug_for(names["AE"]) == "AE"


def test_zzz_cty_filename_collisions_never_overwrite_another_country() -> None:
    """دو کشور با یک slug نباید فایلِ همدیگر را بازنویسی کنند.

    روی ۲۵۱ نامِ پایگاه‌دادهٔ امروز صفر برخورد سنجیده شد — ولی
    «سنجیده‌شده صفر» با «ناممکن» یکی نیست: نسخهٔ آیندهٔ پایگاه‌داده
    می‌تواند دو نام بدهد که به یک slug برسند. آن‌وقت یک کشور بی‌صدا
    کانفیگ‌های کشورِ دیگر را نشان می‌دهد — بدترین نوعِ باگ: خاموش.
    """
    out = _tmpdir("cty_coll_")
    real = countries.resolve_names

    def _same_name(groups):
        return {code: "Same Name" for code in groups}

    countries.resolve_names = _same_name          # type: ignore[assignment]
    try:
        stats = countries.write_countries(
            out, [_cty_line("DE"), _cty_line("FR", ip="4.4.4.4")])
    finally:
        countries.resolve_names = real            # type: ignore[assignment]

    base = os.path.join(out, countries.COUNTRIES_DIR)
    txts = sorted(p for p in os.listdir(base) if p.endswith(".txt"))
    assert len(txts) == 2, f"برخوردِ نام یک فایل را خورد: {txts}"
    assert stats["countries"] == 2, stats
    assert stats["configs"] == 2, stats
    # و محتوای دو فایل نباید یکی باشد
    bodies = []
    for name in txts:
        with open(os.path.join(base, name), encoding="utf-8") as fh:
            bodies.append([ln for ln in fh if ln.strip()
                           and not ln.startswith("#")])
    assert bodies[0] != bodies[1], "دو کشور محتوای یکسان گرفتند"


def test_zzz_cty_output_lines_carry_no_forbidden_control_bytes() -> None:
    """همان گاردِ بایتِ کنترلیِ بقیهٔ خروجی‌ها این‌جا هم برقرار است.

    یک بایتِ کنترلی در فایلِ اشتراک باعث می‌شود کلاینت کلِ فایل را رد
    کند — خرابیِ خاموشِ کلاسیک.
    """
    out = _tmpdir("cty_ctl_")
    countries.write_countries(out, [_cty_line("DE"), _cty_line("FR",
                                                              ip="4.4.4.4")])
    base = os.path.join(out, countries.COUNTRIES_DIR)
    for name in sorted(os.listdir(base)):
        path = os.path.join(base, name)
        with open(path, encoding="utf-8") as fh:
            core.assert_no_control_bytes(path, fh.read())
    # و فایلِ موقت نباید جا مانده باشد
    assert not [p for p in os.listdir(base) if p.endswith(".tmp")], \
        os.listdir(base)


def test_zzz_cty_is_registered_in_the_publish_machinery() -> None:
    """★ `Countries` باید در **هر دو** جای ورک‌فلو ثبت شده باشد.

    این تست یک قفلِ ساختاری است، نه تشریفات. گامِ انتشار مسیرهای
    تغییرکردهٔ ANCHOR..TIP را با `is_output_path` می‌سنجد و اگر مسیری رد
    شود، کلِ دور را **لغو** می‌کند. شبیه‌سازی در یک مخزنِ gitِ واقعی:
    بی این ثبت، هر سه فایلِ کشوری «تغییرِ منبع» شمرده شدند و انتشار
    قفل شد. پس نبودِ این دو خط، قابلیت را «نیمه‌کاره» نمی‌کرد — کلِ
    انتشار را می‌شکست.

    و `MUST_EXIST` عامدانه دست‌نخورده می‌ماند: مجموعهٔ کشورها ثابت نیست
    (۲۳ کد در `all/` از `verified/` غایب‌اند) و گامِ آبشار
    `continue-on-error` است، پس دوری که هیچ فایلِ کشوری ندارد **مجاز**
    است. آوردنِ `Countries` در آن فهرست، یک حالتِ طبیعی را به خرابیِ
    انتشار تبدیل می‌کرد.
    """
    wf = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "..", ".github", "workflows", "aggregate.yml")
    with open(wf, encoding="utf-8") as fh:
        src = fh.read()

    m = re.search(r'OUTPUT_PATHS="([^"]+)"', src)
    assert m, "OUTPUT_PATHS پیدا نشد"
    assert countries.COUNTRIES_DIR in m.group(1).split(), \
        f"{countries.COUNTRIES_DIR} در OUTPUT_PATHS نیست: {m.group(1)}"

    body = re.search(r"is_output_path\(\)\s*\{(.*?)\n          \}", src, re.S)
    assert body, "بدنهٔ is_output_path پیدا نشد"
    assert f"{countries.COUNTRIES_DIR}/*" in body.group(1), \
        "شاخهٔ Countries/* در is_output_path نیست ⇒ انتشار قفل می‌شود"

    # و **نباید** در MUST_EXIST باشد
    must = re.search(r'MUST_EXIST="([^"]*)"', src, re.S)
    assert must, "MUST_EXIST پیدا نشد"
    assert countries.COUNTRIES_DIR not in must.group(1), \
        "Countries در MUST_EXIST آمده ⇒ دورِ بی‌کشور، انتشار را می‌شکند"


def test_zzz_cty_the_shell_function_really_classifies_countries_paths() -> None:
    """بدنهٔ واقعیِ `is_output_path` را **اجرا** می‌کند، نه فقط می‌خواند.

    خواندنِ متن ثابت نمی‌کند shell همان‌طور تفسیرش می‌کند. این تست همان
    تابع را از فایل بیرون می‌کشد و زیرِ `bash` اجرا می‌کند — شاملِ
    حساسیت به بزرگی/کوچکیِ حرف، که در نامِ `Countries` عمدی است.
    """
    import subprocess

    wf = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "..", ".github", "workflows", "aggregate.yml")
    with open(wf, encoding="utf-8") as fh:
        src = fh.read()
    body = re.search(r"is_output_path\(\)\s*\{(.*?)\n          \}", src, re.S)
    assert body, "بدنهٔ is_output_path پیدا نشد"
    func = "is_output_path() {" + body.group(1) + "\n}"

    cases = [
        ("Countries/Germany.txt", 0),
        ("Countries/index.json", 0),
        ("Countries/United_States.txt", 0),
        ("all/configs.txt", 0),
        ("verified/configs.txt", 0),
        ("index.json", 0),
        # این‌ها **نباید** خروجی شمرده شوند:
        ("scripts/countries.py", 1),
        ("README.md", 1),
        ("countries/Germany.txt", 1),      # حرفِ کوچک ⇒ مسیرِ دیگری است
        (".github/workflows/aggregate.yml", 1),
    ]
    script = func + "\n" + "\n".join(
        f'is_output_path "{p}"; printf "%s\\n" "$?"' for p, _ in cases)
    proc = subprocess.run(["bash", "-c", script], capture_output=True,
                          text=True)
    assert proc.returncode == 0, proc.stderr
    got = [int(x) for x in proc.stdout.split()]
    want = [rc for _, rc in cases]
    assert got == want, f"طبقه‌بندیِ نادرست: {list(zip(cases, got))}"


def test_zzz_cty_pipeline_wires_it_between_buckets_and_index() -> None:
    """`pipeline` باید `Countries/` را بنویسد و از سبدِ `verified` بخورد.

    ترتیب اهمیت دارد: ورودی‌اش در `write_buckets` ساخته می‌شود و
    `merge_index` باید آمارش را ببیند. این تست جای فراخوانی را در متنِ
    منبع قفل می‌کند، چون یک جابه‌جاییِ بی‌دقت آن را بی‌صدا از کار
    می‌اندازد (آمار خالی می‌ماند و هیچ خطایی هم چاپ نمی‌شود).
    """
    src_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pipeline.py")
    with open(src_path, encoding="utf-8") as fh:
        src = fh.read()

    assert "import countries" in src, "pipeline ماژول را وارد نکرده"
    i_write = src.index("paths = write_buckets(")
    i_cty = src.index("countries.write_countries(")
    i_idx = src.index("index = merge_index(")
    assert i_write < i_cty < i_idx, \
        "فراخوانیِ Countries باید بینِ write_buckets و merge_index باشد"
    assert 'buckets["verified"]' in src[i_cty - 200:i_cty + 200], \
        "Countries از سبدِ verified تغذیه نمی‌شود"

    # و باید در `try` باشد: این قابلیت افزوده است و نباید انتشارِ
    # ۸۵۰۰ کانفیگ را زمین بزند.
    window = src[max(0, i_cty - 400):i_cty]
    assert "try:" in window, "فراخوانی محافظتِ try ندارد"


def test_zzz_cty_index_advert_never_outlives_the_files() -> None:
    """تبلیغِ `Countries` در `index.json` با واقعیتِ دیسک هم‌گام است.

    دو نیمه دارد و هر دو لازم است: وقتی فایل‌ها هستند تبلیغ باید بیاید،
    و وقتی نیستند باید **برود**. نیمهٔ دوم همان باگی است که کاربر
    می‌بیند: `index.json` آدرسی می‌دهد که ۴۰۴ است.

    هم‌چنین `categories` نباید لمس شود — آن یک «جهانِ بسته» است که
    تستِ دیگری همین فایل قید کرده است.
    """
    out = _tmpdir("cty_advert_")
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as fh:
        json.dump({"primary_base": "https://cdn.example/b",
                   "mirror_base": "https://mirror.example/b",
                   "categories": {"all": {}, "heavy": {}, "light": {}}}, fh)

    lines = [_cty_line("DE"), _cty_line("FR", ip="4.4.4.4")]
    stats = countries.write_countries(out, lines)
    buckets = {"verified": lines, "fast": [], "secure": [], "top": [],
               "stats": {"countries": stats}}
    assert pipeline.merge_index(out, buckets)
    with open(os.path.join(out, "index.json"), encoding="utf-8") as fh:
        doc = json.load(fh)

    assert set(doc["categories"]) == {"all", "heavy", "light"}, \
        "کلیدِ categories دست‌کاری شد"
    block = doc.get("countries")
    assert block, "تبلیغِ Countries نوشته نشد"
    assert block["count"] == 2 and block["configs"] == 2, block
    assert block["source"] == "verified", block
    rel = block["index"].split("/b/", 1)[1]
    assert os.path.isfile(os.path.join(out, rel)), \
        f"تبلیغ به فایلِ ناموجود اشاره کرد: {rel}"

    # دورِ بعد هیچ کشوری ندارد ⇒ تبلیغ باید حذف شود
    stats2 = countries.write_countries(out, [])
    buckets2 = {"verified": [], "fast": [], "secure": [], "top": [],
                "stats": {"countries": stats2}}
    assert pipeline.merge_index(out, buckets2)
    with open(os.path.join(out, "index.json"), encoding="utf-8") as fh:
        doc2 = json.load(fh)
    assert "countries" not in doc2, "تبلیغِ کهنه ماند ⇒ کاربر ۴۰۴ می‌گیرد"
    assert set(doc2["categories"]) == {"all", "heavy", "light"}


def test_zzz_cty_a_broken_country_never_breaks_the_whole_round() -> None:
    """خرابیِ نوشتنِ یک کشور، بقیه را زمین نمی‌زند و فایلِ نیم‌نوشته نمی‌گذارد.

    همان سیاستِ `write_buckets` برای مبدل‌های شکسته. اگر یک فایل خطا
    داد، بقیهٔ کشورها باید نوشته شوند و خطا در آمار ثبت شود — نه این‌که
    کلِ `Countries/` بی‌صدا غیب شود.
    """
    if not geo.database_available():
        return          # نامِ کشورها از پایگاه می‌آید؛ نبودش نباید انتشار را نگه دارد
    out = _tmpdir("cty_partial_")
    real = countries._write_text
    calls = {"n": 0}

    def _flaky(path, content):
        calls["n"] += 1
        if os.path.basename(path) == "France.txt":
            raise OSError("simulated disk failure")
        return real(path, content)

    countries._write_text = _flaky                # type: ignore[assignment]
    try:
        stats = countries.write_countries(
            out, [_cty_line("DE"), _cty_line("FR", ip="4.4.4.4"),
                  _cty_line("JP", ip="5.5.5.5")])
    finally:
        countries._write_text = real              # type: ignore[assignment]

    base = os.path.join(out, countries.COUNTRIES_DIR)
    present = sorted(p for p in os.listdir(base) if p.endswith(".txt"))
    assert "Germany.txt" in present and "Japan.txt" in present, present
    assert "France.txt" not in present, "فایلِ نیم‌نوشته باقی ماند"
    assert "FR" in stats["failed"], stats["failed"]
    assert stats["countries"] == 2, stats
    assert calls["n"] >= 3


def test_zzz_cty_the_live_verified_bucket_splits_cleanly() -> None:
    """روی دادهٔ **واقعیِ** همین مخزن: هیچ سطرِ کشورداری نباید گم شود.

    این تست ادعاهای بالا را به دادهٔ زنده گره می‌زند، نه به نمونهٔ
    ساختگی. اگر `verified/configs.txt` نبود (مخزنِ تازه‌کلون یا اجرای
    محلی پیش از اولین دور)، تست بی‌صدا رد می‌شود — چون نبودنِ خروجی یک
    وضعیتِ مجاز است، نه خرابی.

    ★ حادثهٔ ۲۰۲۶-۰۸-۳۱ — چرا تراز با «سطرهای کشوردار» است، نه «همهٔ
      سطرها». نسخهٔ نخستِ این تست `sum(groups) == len(lines)` را ادعا
      می‌کرد؛ یعنی ضمناً فرض می‌گرفت هیچ سطرِ `verified/` هرگز برچسبِ
      «Global» نمی‌گیرد. آن فرض با **قراردادِ مستندِ خودِ مخزن** در
      تضاد بود و ۱۹٫۲۵ ساعت خط‌لولهٔ تولید را خواباند:

        · `core.detect_country_from_remark` عامدانه `("Global", "🌐")`
          برمی‌گرداند وقتی میزبان در DNS حل نمی‌شود یا GeoIP نشانی‌اش را
          ندارد — یعنی «هنوز نمی‌دانیم»، نه خرابی.
          `core.country_for_endpoint` هم همین را تأیید می‌کند: «Global»
          را در حافظه **قفل نمی‌کند** تا بعداً قابلِ ارتقا بماند.
        · `group_by_country` هم عامدانه برای «Global» گروه نمی‌سازد
          (تصمیمِ سومِ docstringِ خودش) — چون «Global» یک کشور نیست.

      پس کنار گذاشتنِ آن سطرها **رفتارِ درست** است و تراز هم باید همان
      را بازتاب دهد. اندازه‌گیریِ نرخِ پایه روی دادهٔ زندهٔ همان روز نشان
      داد این یک «بدشانسی» نبود بلکه بمبِ ساعتی بود:

          all/configs.txt        ۱۱۴۸۰ سطر · ۲۴۶ سطرِ Global · ۲٫۱۴٪
          verified/configs.txt   ۲۶۱۴ سطر  ·   ۱ سطرِ Global · ۰٫۰۴٪

      با نرخِ ۲٫۱٪ در `all/`، رسیدنِ دست‌کم یک سطرِ Global به `verified/`
      قطعی بود؛ فقط زمانش معلوم نبود. ۲۴ کامیتِ پیشین صفر Global داشتند
      و سبز بودند، و نخستین کامیتی که یک سطر آورد (`081be802`) سوئیت را
      روی `442/443` نشاند. چون مرحلهٔ ۱۲ (تست‌ها) سرخ می‌شد، مرحلهٔ ۲۱
      (انتشار) skip می‌شد، پس همان دادهٔ ناسازگار روی `main` می‌ماند و
      دورِ بعد دوباره همان را می‌خواند: یک **قفلِ خودپایدار** که ۸۱
      اجرای پیوسته را برد و بی دخالتِ دستی باز نمی‌شد.

      نکتهٔ سنجیده‌شده: در همان داده، خودِ محصول سالم بود —
      `write_countries` روی `081be802` داد «۴۹ کشور · ۲۶۱۳ کانفیگ ·
      failed={}» و هیچ `.tmp`ِ یتیمی نگذاشت. یعنی تنها ادعای تست غلط
      بود، نه کدِ تولید؛ پس درمان هم فقط در همین تست است.

      این تراز با آزمونِ جهش سنجیده شد تا مطمئن شویم سست‌تر نشده: هر هفت
      جهشِ واقعی (گم‌شدنِ یک سطرِ کشوردار، گم‌شدنِ کلِ یک کشور، ساختنِ
      گروهِ «Global»، کدِ کشورِ نامعتبر، سطرِ تکراری، خروجیِ تهی، و سطرِ
      بی‌برچسب) **گرفته می‌شوند**.
    """
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    path = os.path.join(root, "verified", "configs.txt")
    if not os.path.isfile(path):
        # در CI گامِ «Stash last-known-good» پیش از آزمون‌ها `verified/` را کنار
        # می‌گذارد؛ همان فایلِ منتشرشده آن‌جاست و پوششِ این آزمون نباید گم شود.
        path = os.path.join(root, ".cache", "lkg", "cascade", "files", "verified", "configs.txt")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as fh:
        lines = [ln.strip() for ln in fh
                 if ln.strip() and not ln.startswith("#")]
    if not lines:
        return

    unlabelled = [ln for ln in lines if countries.country_code_of(ln) is None]
    assert not unlabelled, (
        f"{len(unlabelled)} سطرِ verified/ برچسبِ کشور ندارد؛ "
        f"نمونه: {unlabelled[0][:80]!r}")

    # افرازِ سطرها به «کشوردار» و «بی‌مکان». «Global» یک وضعیتِ مجاز و
    # مستند است (بالا توضیح داده شد)، پس نه ممنوع می‌شود و نه در تراز
    # به‌حساب می‌آید.
    located = [ln for ln in lines
               if countries.country_code_of(ln) != countries.GLOBAL_CODE]
    unlocated = [ln for ln in lines
                 if countries.country_code_of(ln) == countries.GLOBAL_CODE]
    assert len(located) + len(unlocated) == len(lines), \
        f"افراز کامل نیست: {len(located)} + {len(unlocated)} != {len(lines)}"

    groups = countries.group_by_country(lines)
    assert groups, "هیچ گروهی ساخته نشد"
    # ناوردایِ اصلی: هیچ سطرِ کشورداری گم یا تکرار نمی‌شود. این تراز —
    # برخلافِ نسخهٔ پیشین — به نرخِ «Global»ِ دادهٔ زنده وابسته نیست، پس
    # با نوسانِ DNS/GeoIP سبز و سرخ نمی‌شود.
    assert sum(len(v) for v in groups.values()) == len(located), (
        f"جمعِ گروه‌ها با تعدادِ سطرهای کشوردار نمی‌خواند: "
        f"{sum(len(v) for v in groups.values())} != {len(located)} "
        f"(کل {len(lines)}، بی‌مکان {len(unlocated)})")
    # `group_by_country` هرگز نباید گروهی به نامِ «Global» بسازد؛ «Global»
    # یک کشور نیست و فایلی به نامِ کشور نمی‌گیرد.
    assert countries.GLOBAL_CODE not in groups, \
        "گروهِ Global ساخته شد — فرضِ طراحیِ group_by_country نقض شد"
    for code in groups:
        assert re.fullmatch(r"[A-Z]{2}", code), f"کدِ نامعتبر: {code!r}"


# ══════════════════════════════════════════════════════════════════════════════
# فاز C15 — `Countries/`: سه نقصِ سنجیده‌شده در بازبینیِ خط‌به‌خط
# ══════════════════════════════════════════════════════════════════════════════
# این بلوک سه نقص را قفل می‌کند که هیچ‌کدام «خطا نمی‌دادند» — همان الگویِ
# آشنای این مخزن: خروجی تولید می‌شد، فایل حجم داشت، سوئیت سبز بود.
#
#   نقصِ ۱ — شمارشِ سرآیند: `write_countries` عدد را از لیستِ **سپرخورده**
#            می‌گرفت. `core.shield_unsupported_runs` پیش از هر دنبالهٔ
#            scheme‌های ناپشتیبان یک خطِ `#` اضافه می‌کند، پس `len(body)` به
#            اندازهٔ تعدادِ سپرها از تعدادِ واقعیِ کانفیگ‌ها بیشتر بود. یعنی
#            سرآیندِ فایل و `count`ِ همان کشور در `index.json` — که از
#            `len(group)` می‌آید — دو عددِ مختلف می‌دادند. سنجش روی دادهٔ
#            زندهٔ همین مخزن: تنها سرآیند متورم بود؛ `index.json` و آمار
#            درست بودند، پس تناقض واقعی بود، نه دو-خطایِ همسان.
#            قراردادِ رسمیِ مخزن در `aggregate.write_category` نوشته شده:
#            «شمارشِ سرآیند عمداً از `r.unique` گرفته می‌شود، نه از لیستِ
#            سپرخورده — سپر «کانفیگ» نیست.» اصلاح، همین قرارداد را رعایت
#            می‌کند. آزمونِ جهش (M9) نشان داد پیش از این تست‌ها هیچ آزمونی
#            این عدد را نمی‌دید.
#
#   نقصِ ۲ — `*.tmp`ِ یتیم: `_write_text` با «بنویس در `.tmp` سپس
#            `os.replace`» کار می‌کند. اگر دور وسطِ کار کشته شود (تایم‌اوتِ
#            ۱۵ دقیقه‌ایِ ورک‌فلو، ENOSPC، SIGKILL) یا `os.replace` شکست
#            بخورد، یک `.tmp`ِ نیمه‌نوشته می‌ماند. جاروی ماژول فقط `*.txt`
#            را می‌دید. و مرحلهٔ انتشار با `git add -A -- $PATHS` (خطِ ۱۰۸۶
#            در `aggregate.yml`) کلِ پوشه را stage می‌کند — با اجرای
#            **الگوریتمِ واقعیِ انتشار** در یک مخزنِ یک‌بارمصرف دیده شد که
#            `Countries/Germany.txt.tmp` وارد درختِ منتشرشده می‌شود.
#
#   نقصِ ۳ — متغیرهای محیطی: `COUNTRIES_NAME_BUDGET` و `COUNTRIES_MIN`
#            بی هیچ اعتبارسنجی خوانده می‌شدند. `nan` و `inf` بی‌صدا گاردِ
#            زمانی را **خاموش** می‌کنند، چون گارد `(time.time() - started) >
#            budget` است و در پایتون هر مقایسه با `nan` نتیجهٔ `False` دارد و
#            هیچ عددی از `inf` بزرگ‌تر نیست. اندازه‌گیریِ واقعی روی کدِ
#            ناموجودِ `QQ`: budget=2.0 → ۲٫۰۳s ولی budget=nan → ۱۱٫۰۶s،
#            یعنی ۵٫۴ برابر کندتر. `int("abc")` هم یک `ValueError`ِ درست
#            وسطِ importِ ماژول می‌داد و کلِ خط‌لوله را زمین می‌زد.


def _cty_scheme_line(code: str, ip: str, tag: str, scheme: str) -> str:
    """مثلِ `_cty_line` ولی با scheme دلخواه — برای ساختنِ خطِ سپرخورده.

    `ssr://` عامدانه انتخاب شده و با اجرا تأیید شد: بیرونِ
    `core.RAY2SING_PREFIXES` است (پس سپر می‌خورد) ولی
    `countries.country_code_of` برچسبش را کامل می‌خواند (پس در گروهِ
    کشور می‌نشیند). این ترکیب همان چیزی است که نقصِ ۱ را آشکار می‌کند.
    """
    flag = geo.flag_of(code) if code != "Global" else "🌐"
    return (f"{scheme}://YWVzLTI1Ni1nY206cGFzcw==@{ip}:443"
            f"#{code} {flag} | {core.BRAND_CHANNEL} | {tag}")


def _cty_header_count(text: str) -> int:
    """عددِ نوشته‌شده در خطِ شمارشِ سرآیند را بیرون می‌کشد."""
    m = re.search(r"—\s+(\d+)\s+configs", text)
    assert m, f"خطِ شمارش در سرآیند پیدا نشد: {text[:200]!r}"
    return int(m.group(1))


def _cty_read(out: str, stats: dict, code: str) -> str:
    """متنِ فایلِ یک کشور را از راهِ `stats["files"]` می‌خواند.

    چرا نه با نامِ حدسی مثل `"Germany.txt"`: نامِ فایل به وجودِ
    پایگاه‌دادهٔ GeoIP بسته است. `.cache/` در `.gitignore` است (خطِ
    ۲۳)، پس در یک کلونِ تازه یا CIِ بی‌کش، نامِ فایل به کدِ ISO
    برمی‌گردد و می‌شود `DE.txt`. این دام در همین بازبینی واقعاً
    گرفتار شد: نسخهٔ اولِ این تست‌ها بی پایگاه‌داده با
    `FileNotFoundError` می‌مرد — یعنی به‌جای سنجشِ آن‌چه ادعا کرده،
    خطای محیط را گزارش می‌کرد. `stats["files"]` با **کدِ ISO** کلید
    خورده و از این وابستگی آزاد است.
    """
    rel = stats["files"].get(code)
    assert rel, f"کشورِ {code} نوشته نشد: {stats.get('files')}"
    with open(os.path.join(out, rel), encoding="utf-8") as fh:
        return fh.read()


def _cty_config_lines(text: str) -> list:
    """سطرهایی که واقعاً کانفیگ‌اند: ناتهی، **بی‌کامنت**، دارای `://`.

    قیدِ «بی‌کامنت» از یک اشتباهِ واقعیِ همین بازبینی درس گرفته شده:
    شمارشِ سادهٔ `"://" in line` خطوطِ `#support-url: https://t.me/...` و
    `#profile-web-page-url: https://github.com/...` را هم می‌شمرد و
    نتیجه‌اش یک «نقصِ» کاذب بود که بعد باید باطل می‌شد.
    """
    return [ln for ln in text.splitlines()
            if ln.strip() and not ln.lstrip().startswith("#") and "://" in ln]


def test_zzz_cty_the_header_count_excludes_the_shield_line() -> None:
    """سرآیند تعدادِ **کانفیگ** را می‌گوید، نه تعدادِ سطرهای فایل.

    نقصِ ۱، کوچک‌ترین بازتولیدِ ممکن: یک کشور با یک `ss://` (پشتیبان) و
    یک `ssr://` (ناپشتیبان). سپر یک خط اضافه می‌کند، پس اگر عدد از
    لیستِ سپرخورده گرفته شود «۳» می‌شود، در حالی که کاربر فقط ۲
    کانفیگ دارد.
    """
    out = _tmpdir("cty_hdr_shield_")
    stats = countries.write_countries(out, [
        _cty_line("DE"),
        _cty_scheme_line("DE", "2.2.2.2", "BBB222", "ssr"),
    ])
    text = _cty_read(out, stats, "DE")
    assert core.SHIELD_LINE in text, \
        "سپر اعمال نشد ⇒ این تست دیگر نقصِ ۱ را نمی‌سنجد"
    assert _cty_header_count(text) == 2, (
        f"سرآیند {_cty_header_count(text)} گفت ولی ۲ کانفیگ هست ⇒ "
        f"عدد از لیستِ سپرخورده گرفته شده")
    assert len(_cty_config_lines(text)) == 2
    assert stats["configs"] == 2, stats


def test_zzz_cty_the_header_count_survives_many_shield_runs() -> None:
    """با چند دنبالهٔ ناپشتیبان هم عدد نباید تکان بخورد.

    چرا فقط یک سپر بس نیست: `shield_unsupported_runs` برای **هر
    دنباله** یک خط می‌گذارد، نه یکی برای کلِ فایل. با اجرا سنجیده شد
    که چیدمانِ ss/ssr/ssr/ss/ssr دو سپر می‌سازد (۵ ⇒ ۷ سطر). اگر
    اصلاح ناقص بود، خطا این‌جا ۲ واحد می‌شد و نه ۱ — پس این تست
    تفاوتِ «عدد ثابت» و «عدد کمی کمتر» را هم می‌گیرد.
    """
    out = _tmpdir("cty_hdr_runs_")
    group = [
        _cty_line("DE"),
        _cty_scheme_line("DE", "2.2.2.2", "T2", "ssr"),
        _cty_scheme_line("DE", "3.3.3.3", "T3", "ssr"),
        _cty_scheme_line("DE", "4.4.4.4", "T4", "ss"),
        _cty_scheme_line("DE", "5.5.5.5", "T5", "ssr"),
    ]
    stats = countries.write_countries(out, group)
    text = _cty_read(out, stats, "DE")
    assert text.count(core.SHIELD_LINE) == 2, (
        f"{text.count(core.SHIELD_LINE)} سپر دیده شد؛ این تست بر پایهٔ ۲ "
        f"سپر ساخته شده ⇒ فرضش باید بازبینی شود")
    assert _cty_header_count(text) == 5, (
        f"سرآیند {_cty_header_count(text)} گفت، انتظار ۵")
    assert len(_cty_config_lines(text)) == 5


def test_zzz_cty_the_header_count_matches_the_index_and_the_disk() -> None:
    """سه خروجیِ رسمی باید **یک** عدد بدهند: سرآیند، `index.json`، دیسک.

    این همان تناقضی است که نقصِ ۱ می‌ساخت: `index.json` عدد را از
    `len(group)` می‌گرفت و سرآیند از لیستِ سپرخورده، پس دو سندِ رسمیِ
    یک پروژه دو عددِ مختلف اعلام می‌کردند و کاربر نمی‌فهمید کدام درست
    است. چهار سناریو پوشش داده می‌شود: بی‌سپر، یک‌سپر، دوسپر، و
    کشوری که **همهٔ** کانفیگ‌هایش ناپشتیبان‌اند (بدترین حالت).
    """
    out = _tmpdir("cty_hdr_index_")
    lines = [
        # DE: بی سپر
        _cty_line("DE"), _cty_line("DE", ip="1.1.1.2", tag="D2"),
        # FR: یک سپر
        _cty_line("FR", ip="3.3.3.1", tag="F1"),
        _cty_scheme_line("FR", "3.3.3.2", "F2", "ssr"),
        # JP: دو سپر
        _cty_scheme_line("JP", "5.5.5.1", "J1", "ssr"),
        _cty_line("JP", ip="5.5.5.2", tag="J2"),
        _cty_scheme_line("JP", "5.5.5.3", "J3", "ssr"),
        # NL: همه ناپشتیبان
        _cty_scheme_line("NL", "6.6.6.1", "N1", "ssr"),
        _cty_scheme_line("NL", "6.6.6.2", "N2", "ssr"),
    ]
    stats = countries.write_countries(out, lines)
    base = os.path.join(out, countries.COUNTRIES_DIR)
    with open(os.path.join(base, countries.INDEX_NAME), encoding="utf-8") as fh:
        index = json.load(fh)
    assert index["countries"], "فهرست تهی است"
    total = 0
    for entry in index["countries"]:
        text = open(os.path.join(out, entry["file"]), encoding="utf-8").read()
        header = _cty_header_count(text)
        disk = len(_cty_config_lines(text))
        assert header == entry["count"] == disk, (
            f"{entry['file']}: سرآیند={header} · index={entry['count']} · "
            f"دیسک={disk} ⇒ سه عدد یکی نیستند")
        total += disk
    assert total == stats["configs"] == len(lines), (
        f"جمعِ دیسک={total} · آمار={stats['configs']} · ورودی={len(lines)}")


def test_zzz_cty_an_orphan_tmp_never_survives_the_round() -> None:
    """`*.tmp`ِ جامانده از دورِ کشته‌شده باید جارو شود، حتی وقتی کشور رفته.

    ★ چرا «حتی وقتی کشور رفته» قیدِ حیاتیِ این تست است: اگر همان کشور
    این دور هم نوشته شود، `_write_text` خودش همان مسیرِ `.tmp` را
    می‌سازد و بی‌درنگ با `os.replace` مصرف می‌کند — پس یتیم بی‌صدا ناپدید
    می‌شود و تست **کاذباً** سبز می‌ماند. این دام در همین بازبینی واقعاً
    گرفتار شد: نسخهٔ اول سناریو با `Germany` نوشته شده بود و نقص را
    بازتولید نکرد. این نسخه کشورِ یتیم را از ورودی حذف می‌کند.

    اهمیتِ عملی: `git add -A -- $PATHS` در گامِ انتشار کلِ پوشه را stage
    می‌کند، پس یک `.txt.tmp`ِ نیمه‌نوشته عیناً منتشر می‌شود و کلاینتِ
    اشتراک می‌تواند آن را بخواند.
    """
    out = _tmpdir("cty_orphan_")
    base = os.path.join(out, countries.COUNTRIES_DIR)
    os.makedirs(base, exist_ok=True)
    for name, body in (("Germany.txt.tmp", "ss://half-written"),
                       ("Germany.txt", "# stale round\n"),
                       ("Freedonia.txt.tmp", "ss://never-completed")):
        with open(os.path.join(base, name), "w", encoding="utf-8") as fh:
            fh.write(body)
    # آلمان عامدانه در ورودی **نیست**.
    stats = countries.write_countries(out, [_cty_line("US", ip="9.9.9.9")])
    left = sorted(os.listdir(base))
    assert not [f for f in left if f.endswith(".tmp")], (
        f"`.tmp`ِ یتیم زنده ماند ⇒ منتشر می‌شود: {left}")
    assert "Germany.txt" not in left, "فایلِ کهنهٔ آلمان جارو نشد"
    assert "US" in stats["files"], stats.get("files")
    for name in ("Germany.txt.tmp", "Germany.txt", "Freedonia.txt.tmp"):
        assert name in stats["pruned"], (name, stats["pruned"])


def test_zzz_cty_the_sweep_only_touches_txt_and_tmp() -> None:
    """جارو نباید از قلمروِ خودش بیرون بزند.

    حذفِ بی‌قیدِ `.tmp` تنها وقتی بی‌خطر است که دامنه‌اش تنگ بماند. اگر
    روزی کسی جارو را به «هر چیزی که این دور نوشته نشد» گشاد کند،
    `index.json` (که **پس از** جارو نوشته می‌شود) و هر فایلِ دستیِ
    مالک قربانی می‌شوند. این تست آن مرز را قفل می‌کند.
    """
    out = _tmpdir("cty_scope_")
    base = os.path.join(out, countries.COUNTRIES_DIR)
    os.makedirs(base, exist_ok=True)
    keepers = ("README.md", "Germany.txt.bak", "notes.json", "LICENSE")
    for name in keepers:
        with open(os.path.join(base, name), "w", encoding="utf-8") as fh:
            fh.write("owner content\n")
    stats = countries.write_countries(out, [_cty_line("US", ip="9.9.9.9")])
    left = set(os.listdir(base))
    for name in keepers:
        assert name in left, f"جارو «{name}» را خورد — بیرون از قلمروش"
        assert name not in stats["pruned"], (name, stats["pruned"])
    assert countries.INDEX_NAME in left, "فهرست پس از جارو نوشته نشد"


def test_zzz_cty_write_text_never_abandons_its_tmp() -> None:
    """اگر `os.replace` شکست بخورد، `.tmp` نباید رها شود.

    ریشهٔ نقصِ ۲ همین‌جاست: پیش از اصلاح، `_write_text` هیچ
    `try/except`ی گردِ نوشتن نداشت، پس خطای `os.replace` (مثلاً
    EXDEV یا EACCES) فایلِ موقت را برای همیشه روی دیسک می‌گذاشت — و
    گامِ انتشار آن را stage می‌کرد.
    """
    out = _tmpdir("cty_wt_replace_")
    path = os.path.join(out, countries.COUNTRIES_DIR, "X.txt")
    real = os.replace

    def _boom(src, dst):
        raise OSError("simulated replace failure")

    os.replace = _boom                            # type: ignore[assignment]
    try:
        raised = False
        try:
            countries._write_text(path, "ss://payload\n")
        except OSError:
            raised = True
    finally:
        os.replace = real                         # type: ignore[assignment]
    assert raised, "خطا باید بالا برود — پنهان‌کردنش فایلِ ناقص می‌سازد"
    parent = os.path.dirname(path)
    left = sorted(os.listdir(parent)) if os.path.isdir(parent) else []
    assert not [f for f in left if f.endswith(".tmp")], \
        f"`.tmp` رها شد: {left}"
    assert not os.path.exists(path), "فایلِ نهایی نباید ساخته شده باشد"


def test_zzz_cty_write_text_cleans_up_on_base_exception_too() -> None:
    """پاک‌سازی با `BaseException` بسته می‌شود، نه با `Exception`.

    چرا این تفاوت واقعی است: تایم‌اوتِ ۱۵ دقیقه‌ایِ ورک‌فلو و
    `KeyboardInterrupt` هیچ‌کدام زیرِ `Exception` نمی‌آیند. اگر بندِ
    پاک‌سازی `except Exception` بود، دقیقاً در سناریویی که این اصلاح
    برای آن نوشته شده (کشته‌شدنِ دور) کار نمی‌کرد.
    """
    out = _tmpdir("cty_wt_base_")
    path = os.path.join(out, "Y.txt")
    real = os.replace

    def _interrupt(src, dst):
        raise KeyboardInterrupt()

    os.replace = _interrupt                       # type: ignore[assignment]
    try:
        raised = False
        try:
            countries._write_text(path, "ss://payload\n")
        except KeyboardInterrupt:
            raised = True
    finally:
        os.replace = real                         # type: ignore[assignment]
    assert raised, "`KeyboardInterrupt` باید بالا برود، نه بلعیده شود"
    assert not [f for f in os.listdir(out) if f.endswith(".tmp")], \
        f"`.tmp` پس از وقفه رها شد: {sorted(os.listdir(out))}"


def test_zzz_cty_a_control_byte_leaves_no_tmp_behind() -> None:
    """گاردِ بایتِ کنترلی پیش از ساختنِ `.tmp` شلیک می‌کند.

    این مسیر عمداً جدا سنجیده می‌شود: خطا این‌جا **پیش از** `open`
    رخ می‌دهد، پس شرطِ درستی «هیچ `.tmp`ی ساخته نشود» است، نه
    «`.tmp` پاک شود». اگر روزی ترتیبِ این دو عوض شود، فایلِ موقتِ
    حاوی بایتِ کنترلی می‌تواند منتشر شود.
    """
    out = _tmpdir("cty_wt_ctrl_")
    path = os.path.join(out, "Z.txt")
    raised = False
    try:
        countries._write_text(path, "ss://ok\nbad\x00byte\n")
    except core.ControlByteInOutput:
        raised = True
    assert raised, "گاردِ بایتِ کنترلی شلیک نکرد"
    assert sorted(os.listdir(out)) == [], \
        f"چیزی روی دیسک ماند: {sorted(os.listdir(out))}"


def test_zzz_cty_invalid_env_values_never_raise() -> None:
    """ورودیِ بدِ محیطی هرگز استثنا نمی‌دهد؛ به پیش‌فرض برمی‌گردد.

    نقصِ ۳ پیش از اصلاح: `int(os.environ[...])` روی `"abc"` یک
    `ValueError` می‌داد **وسطِ importِ ماژول**، و چون `pipeline.py`
    این ماژول را در سطحِ بالا import می‌کند، کلِ خط‌لوله زمین می‌خورد.
    یک قابلیتِ فرعی حق ندارد انتشار را متوقف کند.

    نکتهٔ سنجیده‌شده که در فهرست **نیست**: رقم‌های عربی‑هندی تنها به
    نظر نامعتبرند. `int("١٢")` در پایتون واقعاً `12` می‌دهد (سنجیده شد)
    چون `int`/`float` هر رقمی با `Unicode Nd` را می‌پذیرند. پس آن‌ها
    ورودیِ **معتبر**اند و ادعای «باید به پیش‌فرض برگردند» غلط بود؛
    این‌جا فقط رشته‌هایی می‌آیند که واقعاً تجزیه نمی‌شوند.
    """
    keys = ("COUNTRIES_TEST_I", "COUNTRIES_TEST_F")
    saved = {k: os.environ.get(k) for k in keys}
    try:
        for raw in ("abc", "3.7", "", "   ", "0x10", "nan", "inf",
                    "1,5", "١٢٣abc", "12 34", "None", "true"):
            os.environ["COUNTRIES_TEST_I"] = raw
            assert countries._int_env("COUNTRIES_TEST_I", 7, 1) in (7, 1), raw
        for raw in ("abc", "", "  ", "1,5", "1.2.3", "None", "٣x"):
            os.environ["COUNTRIES_TEST_F"] = raw
            assert countries._float_env("COUNTRIES_TEST_F", 2.0, 0.1) == 2.0, raw
        # متغیرِ تعریف‌نشده هم باید بی‌صدا پیش‌فرض بدهد.
        for k in keys:
            os.environ.pop(k, None)
        assert countries._int_env("COUNTRIES_TEST_I", 7, 1) == 7
        assert countries._float_env("COUNTRIES_TEST_F", 2.0, 0.1) == 2.0
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_zzz_cty_a_non_finite_budget_is_rejected() -> None:
    """`nan`/`inf` بودجهٔ زمانی را **خاموش** می‌کنند، پس رد می‌شوند.

    این با اندازه‌گیری ثابت شد، نه با استدلال: گارد به‌شکلِ
    `(time.time() - started) > budget` است؛ در پایتون هر مقایسه با
    `nan` نتیجهٔ `False` می‌دهد و هیچ عددی از `inf` بزرگ‌تر نیست، پس
    هر دو گارد را کاملاً بی‌اثر می‌کنند. سنجشِ واقعی روی کدِ ناموجودِ
    `QQ`: budget=2.0 → ۲٫۰۳s در برابر budget=nan → ۱۱٫۰۶s (۵٫۴ برابر).
    `1e400` هم افزوده شده چون `float()` آن را بی خطا به `inf` می‌برد —
    یعنی راهی برای دورزدنِ همین گارد با یک رشتهٔ ظاهراً عددی.
    """
    key = "COUNTRIES_TEST_NF"
    saved = os.environ.get(key)
    try:
        for raw in ("nan", "NaN", "-nan", "inf", "-inf", "Infinity",
                    "-Infinity", "1e400", "-1e400"):
            os.environ[key] = raw
            value = countries._float_env(key, 2.0, 0.1)
            assert value == 2.0, f"{raw!r} → {value!r} به‌جای پیش‌فرض"
            assert value == value, f"{raw!r} یک nan رد کرد"
            assert value not in (float("inf"), float("-inf")), raw
    finally:
        if saved is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = saved
    # و ثابتِ زندهٔ ماژول هم باید همیشه متناهی باشد.
    budget = countries.NAME_SCAN_BUDGET
    assert budget == budget and budget not in (float("inf"), float("-inf")), \
        f"NAME_SCAN_BUDGET نامتناهی است: {budget!r}"
    assert budget >= 0.1, budget
    assert isinstance(countries.MIN_PER_COUNTRY, int)
    assert countries.MIN_PER_COUNTRY >= 1, countries.MIN_PER_COUNTRY


def test_zzz_cty_out_of_range_env_values_are_clamped() -> None:
    """مقدارِ خارج از بازه به کرانه بریده می‌شود، نه پذیرفته.

    چرا بریدن و نه پذیرفتن: `COUNTRIES_MIN=0` یا منفی همان خروجیِ `1`
    را می‌دهد (چون شرط `len(v) < MIN` است) ولی عددِ بی‌معنایش در
    `stats["min_per_country"]` و از آن‌جا در `index.json` منتشر
    می‌شد. و `COUNTRIES_NAME_BUDGET=0` گاردِ زمانی را در همان اولین
    نگاه به ساعت می‌بُراند، پس نامِ **هیچ** کشوری از پایگاه‌داده در
    نمی‌آمد — یک خروجیِ بی‌صدا خراب، که از خطا بدتر است.
    """
    ikey, fkey = "COUNTRIES_TEST_LOW_I", "COUNTRIES_TEST_LOW_F"
    saved = {ikey: os.environ.get(ikey), fkey: os.environ.get(fkey)}
    try:
        for raw in ("0", "-1", "-999"):
            os.environ[ikey] = raw
            assert countries._int_env(ikey, 5, 1) == 1, raw
        for raw in ("0", "0.0", "-3", "0.05"):
            os.environ[fkey] = raw
            assert countries._float_env(fkey, 2.0, 0.1) == 0.1, raw
        # درونِ بازه دست‌نخورده می‌ماند.
        os.environ[ikey] = "12"
        assert countries._int_env(ikey, 5, 1) == 12
        os.environ[fkey] = "0.1"
        assert countries._float_env(fkey, 2.0, 0.1) == 0.1
        os.environ[fkey] = "7.5"
        assert countries._float_env(fkey, 2.0, 0.1) == 7.5
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_zzz_cty_an_invalid_env_value_warns_instead_of_being_silent() -> None:
    """ورودیِ بد باید **هشدار** بدهد؛ بی‌صدا رد شدن بدترین حالت است.

    ‌`sys.stderr` عامدانه به‌کار می‌رود و نه `log()`: این توابع در
    خطوطِ ~۱۱۲ تا ~۱۶۰ اجرا می‌شوند و `log` پایین‌تر (خطِ ~۲۳۶) تعریف
    شده، پس آن‌جا هنوز وجود ندارد. این تست هم همان قرارداد را قفل
    می‌کند و هم اثبات می‌کند هشدار قابلِ گرفتن است (`file=sys.stderr`
    در زمانِ فراخوانی ارزیابی می‌شود، پس جانشین‌کردنِ `sys.stderr`
    کار می‌کند).
    """
    import io

    key = "COUNTRIES_TEST_WARN"
    saved = os.environ.get(key)
    real_err = sys.stderr
    try:
        os.environ[key] = "not-a-number"
        buf = io.StringIO()
        sys.stderr = buf
        try:
            value = countries._int_env(key, 4, 1)
        finally:
            sys.stderr = real_err
        assert value == 4, value
        out = buf.getvalue()
        assert key in out and "not-a-number" in out, repr(out)
        # هشدار نباید روی stdout برود: خروجیِ استاندارد جای دادهٔ ماشین‌خوان است.
        buf2 = io.StringIO()
        sys.stderr = buf2
        try:
            os.environ[key] = "-40"
            countries._int_env(key, 4, 2)
        finally:
            sys.stderr = real_err
        assert "minimum" in buf2.getvalue(), repr(buf2.getvalue())
    finally:
        sys.stderr = real_err
        if saved is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = saved


def test_zzz_cty_env_overrides_really_reach_the_module_constants() -> None:
    """اعتبارسنجی باید در **زمانِ import** هم کار کند، نه فقط در تابع.

    چرا فرآیندِ جدا لازم است: `NAME_SCAN_BUDGET` و `MIN_PER_COUNTRY`
    ثابت‌های سطحِ ماژول‌اند و تنها یک بار — هنگامِ import — ارزیابی
    می‌شوند. تستِ درون‌فرآیندی هرگز آن مسیر را نمی‌بیند، و دقیقاً همان
    مسیری است که پیش از اصلاح می‌توانست کلِ `pipeline.py` را با یک
    `ValueError` زمین بزند. پس یک فرآیندِ تازه با محیطِ آلوده اجرا
    می‌شود و ادعا این است: کدِ خروج صفر باشد و مقادیر بریده/سالم.
    """
    import subprocess

    here = os.path.dirname(os.path.abspath(__file__))
    probe = (
        "import countries as c\n"
        "b = c.NAME_SCAN_BUDGET\n"
        "print(repr(b), b == b and b not in (float('inf'), float('-inf')),\n"
        "      repr(c.MIN_PER_COUNTRY))\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = here + os.pathsep + env.get("PYTHONPATH", "")
    cases = {
        # مقدارِ محیطی → (بودجهٔ انتظاری، کمینهٔ انتظاری)
        ("nan", "abc"): (2.0, 1),
        ("inf", "0"): (2.0, 1),
        ("1e400", "-9"): (2.0, 1),
        ("0", "3"): (0.1, 3),
        ("0.5", "2"): (0.5, 2),
    }
    for (budget_raw, min_raw), (want_budget, want_min) in cases.items():
        env["COUNTRIES_NAME_BUDGET"] = budget_raw
        env["COUNTRIES_MIN"] = min_raw
        proc = subprocess.run([sys.executable, "-c", probe], env=env,
                              capture_output=True, text=True, timeout=120)
        assert proc.returncode == 0, (
            f"importِ ماژول با COUNTRIES_NAME_BUDGET={budget_raw!r} "
            f"COUNTRIES_MIN={min_raw!r} شکست ⇒ کلِ خط‌لوله زمین می‌خورد:\n"
            f"{proc.stderr[-800:]}")
        parts = proc.stdout.strip().split()
        assert len(parts) == 3, repr(proc.stdout)
        got_budget, finite, got_min = float(parts[0]), parts[1], int(parts[2])
        assert finite == "True", f"بودجهٔ نامتناهی از سرِ import گذشت: {parts}"
        assert got_budget == want_budget, (budget_raw, got_budget, want_budget)
        assert got_min == want_min, (min_raw, got_min, want_min)


def test_zzz_cty_a_hostile_env_still_produces_a_correct_round() -> None:
    """با محیطِ کاملاً آلوده، یک دورِ واقعی باید سالم و درست تمام شود.

    آزمونِ سرجمعِ سه اصلاح: محیط بدترین مقادیر را دارد
    (`COUNTRIES_MIN=abc`، `COUNTRIES_NAME_BUDGET=nan`)، پوشه یک
    `.tmp`ِ یتیم دارد، و ورودی کانفیگِ سپرخورده دارد. انتظار: نه
    استثنا، نه `.tmp`ِ جامانده، و سرآیند/فهرست/دیسک هر سه یک عدد.
    """
    import subprocess

    here = os.path.dirname(os.path.abspath(__file__))
    out = _tmpdir("cty_hostile_")
    base = os.path.join(out, countries.COUNTRIES_DIR)
    os.makedirs(base, exist_ok=True)
    with open(os.path.join(base, "Freedonia.txt.tmp"), "w",
              encoding="utf-8") as fh:
        fh.write("ss://orphan-from-a-killed-round")
    lines = [
        _cty_line("DE"),
        _cty_scheme_line("DE", "2.2.2.2", "T2", "ssr"),
        _cty_line("FR", ip="3.3.3.3", tag="T3"),
    ]
    script = (
        "import json, os, re, sys\n"
        "import countries\n"
        "out = sys.argv[1]\n"
        "lines = json.loads(sys.argv[2])\n"
        "stats = countries.write_countries(out, lines)\n"
        "print(json.dumps(stats, ensure_ascii=False))\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = here + os.pathsep + env.get("PYTHONPATH", "")
    env["COUNTRIES_MIN"] = "abc"
    env["COUNTRIES_NAME_BUDGET"] = "nan"
    proc = subprocess.run(
        [sys.executable, "-c", script, out, json.dumps(lines)],
        env=env, capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, f"دور با محیطِ آلوده شکست:\n{proc.stderr[-800:]}"
    stats = json.loads(proc.stdout.strip().splitlines()[-1])
    assert stats["min_per_country"] == 1, stats["min_per_country"]
    assert stats["countries"] == 2, stats
    assert stats["configs"] == 3, stats
    left = sorted(os.listdir(base))
    assert not [f for f in left if f.endswith(".tmp")], left
    assert "Freedonia.txt.tmp" in stats["pruned"], stats["pruned"]
    with open(os.path.join(base, countries.INDEX_NAME), encoding="utf-8") as fh:
        index = json.load(fh)
    for entry in index["countries"]:
        text = open(os.path.join(out, entry["file"]), encoding="utf-8").read()
        assert _cty_header_count(text) == entry["count"] == \
            len(_cty_config_lines(text)), entry


# ─────────────────────────────────────────────────────────────────────
# نقصِ ۳ — عبور از symlink روی مسیرِ `.tmp`
#
# ریشه، سنجیده‌شده و نه حدسی: `_sweep` با `os.path.isfile` تصمیم
# می‌گرفت، و `isfile` symlink را **دنبال می‌کند**. برای یک symlinkِ
# **معلق** (هدفش وجود ندارد) پاسخ `False` است، پس آن لینک از جارو جان
# سالم می‌برد؛ بعد `_write_text` با `open(f"{path}.tmp", "w")` از همان
# لینک **عبور می‌کرد** و محتوا **بیرون از `Countries/`** نوشته می‌شد.
# جدولِ سنجیده‌شده روی همین کرنل:
#
#   نوعِ مسیر            isfile  exists  lexists  islink
#   symlinkِ زنده→فایل    True    True    True     True
#   symlinkِ معلق         False   False   True     True
#   فایلِ معمولی          True    True    True     False
#
# دو جایگاهِ فرار پیدا شد و نه یکی: `<Country>.txt.tmp` و
# `index.json.tmp`. اصلاح سه لایه دارد و هر سه مستقل‌اند:
#   ۱) `_remove_if_exists`: `exists` → `lexists`
#   ۲) `_sweep`: `isfile` → `islink or isfile`
#   ۳) `_write_text`: `open(...,"w")` → `os.open(..., O_NOFOLLOW)`
# لایهٔ سوم لازم است چون لایه‌های ۱ و ۲ حالتِ TOCTOU را نمی‌بندند: اگر
# لینک **پس از** جارو ساخته شود، تنها هسته با `ELOOP` جلویش را می‌گیرد
# (سنجیده شد: بی این لایه، فرار رخ می‌دهد).
#
# پنج تستِ زیر پیش از نوشتن روی **هر دو** نسخه اجرا شدند و هر پنج روی
# نسخهٔ اصلاح‌نشده شکست می‌خورند و روی نسخهٔ اصلاح‌شده قبول می‌شوند —
# یعنی هیچ‌کدام گاردِ توخالی نیست.
# ─────────────────────────────────────────────────────────────────────


def _cty_filename_for(code: str) -> str:
    """نامِ فایلی که یک دورِ واقعی برای این کد **می‌سازد**.

    عمداً از همان کمک‌تابع‌های عمومیِ `countries` استفاده می‌کند که
    خودِ `write_countries` به کار می‌برد. اگر پایگاهِ GeoIP حاضر باشد
    `DE` به `Germany.txt` می‌رسد و اگر نباشد به `DE.txt` — پس تست در
    هر دو حالت نامِ **درست** را می‌گیرد.

    چرا مهم است: نسخهٔ اولِ همین تست لینک را روی `DE.txt.tmp` کاشت،
    ولی دورِ واقعی `Germany.txt` می‌نوشت، پس لینک هرگز سرِ راه نبود و
    تست روی نسخهٔ **اصلاح‌نشده** هم قبول می‌شد — یک گاردِ توخالی.
    """
    names = countries.resolve_names({code: ["x"]})
    return countries.slug_for(names.get(code, code)) + ".txt"


def test_zzz_cty_the_sweep_sees_a_dangling_symlink() -> None:
    """جارو باید symlinkِ معلق را هم ببیند، نه فقط فایلِ معمولی را.

    این دقیقاً همان تصمیمی است که نقص را می‌ساخت: `isfile` روی
    symlinkِ معلق `False` می‌دهد. docstringِ خودِ `_sweep` می‌گوید
    «هر `.tmp` بی‌قید حذف می‌شود» — پیش از اصلاح، این حرف با
    اندازه‌گیری نقض می‌شد.
    """
    out = _tmpdir("cty_symsweep_")
    base = os.path.join(out, countries.COUNTRIES_DIR)
    os.makedirs(base, exist_ok=True)
    link = os.path.join(base, "Germany.txt.tmp")
    os.symlink(os.path.join(out, "NOWHERE.txt"), link)
    assert not os.path.isfile(link), "پیش‌فرضِ تست: لینک باید معلق باشد"
    assert os.path.lexists(link), "پیش‌فرضِ تست: لینک باید موجود باشد"

    pruned = countries._sweep(base, keep={"Germany.txt"})

    assert "Germany.txt.tmp" in pruned, \
        f"symlinkِ معلق از جارو جان سالم برد: pruned={pruned}"
    assert not os.path.lexists(link), "لینک هنوز سرِ جایش است"


def test_zzz_cty_remove_if_exists_sees_a_dangling_symlink() -> None:
    """`_remove_if_exists` نباید با `exists` کور شود.

    `exists` symlink را دنبال می‌کند، پس لینکِ معلق را «نبود» می‌دید و
    یتیم رهایش می‌کرد — و گامِ انتشار با `git add -A` همان یتیم را
    منتشر می‌کرد.
    """
    out = _tmpdir("cty_symrm_")
    link = os.path.join(out, "L.txt")
    os.symlink(os.path.join(out, "NOWHERE"), link)

    assert countries._remove_if_exists(link) is True, \
        "`_remove_if_exists` symlinkِ معلق را ندید"
    assert not os.path.lexists(link), "لینک پاک نشد"


def test_zzz_cty_remove_if_exists_never_follows_a_live_symlink() -> None:
    """حذفِ لینک باید **خودِ لینک** را بردارد، نه هدفش را.

    مکملِ تستِ قبلی است: اگر روزی کسی برای «دیدنِ» لینکِ معلق سراغِ
    باز کردن یا خالی‌کردنِ هدف برود، دادهٔ مالک قربانی می‌شود.
    """
    out = _tmpdir("cty_symrm2_")
    target = os.path.join(out, "TARGET.txt")
    with open(target, "w", encoding="utf-8") as fh:
        fh.write("owner data\n")
    link = os.path.join(out, "L.txt")
    os.symlink(target, link)

    assert countries._remove_if_exists(link) is True
    assert not os.path.lexists(link), "لینک پاک نشد"
    assert os.path.isfile(target), "هدفِ لینک پاک شد — نباید می‌شد"
    with open(target, encoding="utf-8") as fh:
        assert fh.read() == "owner data\n", "هدفِ لینک دست خورد"


def test_zzz_cty_write_text_refuses_to_follow_a_symlink() -> None:
    """`_write_text` حتی اگر لینک **پس از** جارو کاشته شود باید رد کند.

    این حالتِ TOCTOU است و تنها لایهٔ `O_NOFOLLOW` می‌بندد؛ اصلاحِ
    شرطِ جارو به‌تنهایی این‌جا کاری نمی‌تواند بکند. انتظار: خطای
    `OSError`ِ هسته (`ELOOP`) و **دست‌نخوردگیِ** فایلِ قربانی.
    """
    out = _tmpdir("cty_symwt_")
    base = os.path.join(out, countries.COUNTRIES_DIR)
    os.makedirs(base, exist_ok=True)
    victim = os.path.join(out, "VICTIM.txt")
    with open(victim, "w", encoding="utf-8") as fh:
        fh.write("owner data\n")
    path = os.path.join(base, "X.txt")
    os.symlink(victim, path + ".tmp")

    raised = False
    try:
        countries._write_text(path, "ss://payload\n")
    except OSError:
        raised = True

    assert raised, "`_write_text` از symlink عبور کرد و خطا نداد"
    with open(victim, encoding="utf-8") as fh:
        assert fh.read() == "owner data\n", "فایلِ قربانی بازنویسی شد"
    assert not os.path.exists(path), "فایلِ نهایی نباید ساخته شده باشد"


def test_zzz_cty_a_round_never_writes_through_a_planted_symlink() -> None:
    """آزمونِ سرجمع: یک دورِ کامل با لینک‌های کاشته‌شده روی مسیرِ `.tmp`.

    هر دو جایگاهِ فرارِ سنجیده‌شده هم‌زمان پوشش داده می‌شود:
    `<Country>.txt.tmp` (یکی معلق و یکی زنده) و `index.json.tmp`.
    انتظار: نه فایلی بیرون از `Countries/` ساخته شود، نه دادهٔ مالک
    بازنویسی شود، و دور همچنان خروجیِ درست بدهد.
    """
    out = _tmpdir("cty_symround_")
    base = os.path.join(out, countries.COUNTRIES_DIR)
    os.makedirs(base, exist_ok=True)
    victim = os.path.join(out, "VICTIM.txt")
    with open(victim, "w", encoding="utf-8") as fh:
        fh.write("owner data\n")

    de = _cty_filename_for("DE")
    fr = _cty_filename_for("FR")
    os.symlink(os.path.join(out, "ESCAPED.txt"),
               os.path.join(base, de + ".tmp"))            # معلق
    os.symlink(victim, os.path.join(base, fr + ".tmp"))     # زنده
    os.symlink(os.path.join(out, "IDX_ESCAPED.json"),
               os.path.join(base, countries.INDEX_NAME + ".tmp"))

    stats = countries.write_countries(out, [
        _cty_line("DE"),
        _cty_line("FR", ip="3.3.3.3", tag="T3"),
    ])

    assert not os.path.exists(os.path.join(out, "ESCAPED.txt")), \
        f"نوشتن از دلِ symlinkِ معلق بیرون زد (نام: {de})"
    assert not os.path.exists(os.path.join(out, "IDX_ESCAPED.json")), \
        "نوشتنِ فهرست از دلِ symlink بیرون زد"
    with open(victim, encoding="utf-8") as fh:
        assert fh.read() == "owner data\n", "فایلِ قربانی بازنویسی شد"
    assert sorted(os.listdir(out)) == [countries.COUNTRIES_DIR,
                                       "VICTIM.txt"], \
        f"چیزی بیرون از Countries/ ساخته شد: {sorted(os.listdir(out))}"
    left = sorted(os.listdir(base))
    assert not [f for f in left if f.endswith(".tmp")], \
        f"`.tmp` رها شد: {left}"
    assert stats["countries"] == 2, stats
    assert stats["configs"] == 2, stats



# ══════════════════════════════════════════════════════════════════════════════
# منابعِ غیرفعال‌شده — گزارش باید صادق باشد، نه گمراه‌کننده
# ══════════════════════════════════════════════════════════════════════════════
#
# نقصِ اندازه‌گیری‌شده (۱۳ سپتامبر ۲۰۲۶): `health.json` می‌گفت
#     summary = {"total": 19, "ok": 8, "empty": 0, "fail": 0}
# یعنی ۱۱ منبع در **هیچ** سطلی شمرده نمی‌شدند و در فهرست با برچسبِ
# `unknown` و بدونِ `http_code`/`latency_ms` می‌آمدند. خوانندهٔ گزارش این را
# «۱۱ منبعِ مرده» می‌خواند.
#
# کاوشِ مستقیم خلافش را ثابت کرد: هر ۱۹ منبع در سه دورِ متوالی HTTP 200 با
# بدنهٔ غیرخالی دادند. واقعیت این بود که حافظهٔ بین‌دوره‌ای آن ۱۱ را عمداً
# خاموش کرده بود، و اندازه‌گیریِ بازده نشان داد همه‌شان با هم فقط ۲۳ کانفیگِ
# یکتا (۰.۲۰٪ روی ۱۱٬۷۶۲) اضافه می‌کنند — پس آن تصمیم درست بود و تنها
# **گزارشش** غلط بود.


def test_zzz_dis_disabled_sources_are_labelled_not_called_unknown() -> None:
    """منبعی که حافظه خاموش کرده باید `disabled` باشد، نه `unknown`."""
    saved = dict(aggregate.SOURCE_HEALTH)
    try:
        aggregate.SOURCE_HEALTH.clear()
        url = aggregate.LIGHT_SOURCES[0]
        rep = aggregate.build_health_report(1.0, disabled={url: "zero unique yield"})
        row = next(r for r in rep["sources"] if r["url"] == url)
        assert row["status"] == "disabled", row
        assert row["reason"] == "zero unique yield", row
        other = next(r for r in rep["sources"] if r["url"] != url)
        assert other["status"] == "unknown", other
        assert "reason" not in other, other
    finally:
        aggregate.SOURCE_HEALTH.clear()
        aggregate.SOURCE_HEALTH.update(saved)


def test_zzz_dis_summary_buckets_add_up_to_total() -> None:
    """جمعِ سطل‌ها باید دقیقاً `total` شود — هیچ منبعی بی‌صدا گم نشود.

    همان ناوردایی که پیش از این نقض می‌شد: ok+empty+fail = ۸ بود در حالی
    که total = ۱۹.
    """
    saved = dict(aggregate.SOURCE_HEALTH)
    try:
        aggregate.SOURCE_HEALTH.clear()
        allsrc = aggregate.LIGHT_SOURCES + aggregate.HEAVY_SOURCES
        for url in allsrc[:3]:
            aggregate.SOURCE_HEALTH[url] = {
                "name": url.rsplit("/", 1)[-1], "status": "ok", "count": 5,
                "http_code": 200, "attempts": 1, "latency_ms": 10,
            }
        dis = {u: "zero unique yield" for u in allsrc[3:7]}
        rep = aggregate.build_health_report(1.0, disabled=dis)
        s = rep["summary"]
        parts = s["ok"] + s["empty"] + s["fail"] + s["disabled"] + s["unknown"]
        assert parts == s["total"], f"سطل‌ها {parts} != total {s['total']}: {s}"
        assert s["total"] == len(allsrc), s
        assert s["ok"] == 3, s
        assert s["disabled"] == 4, s
        assert s["unknown"] == len(allsrc) - 7, s
    finally:
        aggregate.SOURCE_HEALTH.clear()
        aggregate.SOURCE_HEALTH.update(saved)


def test_zzz_dis_a_fetched_source_is_never_relabelled_disabled() -> None:
    """اگر منبعی واقعاً واکشی شده، برچسبِ سلامتِ واقعی‌اش برنده است.

    حتی اگر نگاشتِ `disabled` اشتباهاً نامش را ببرد؛ وگرنه یک باگ در حافظه
    می‌توانست یک منبعِ سالم را در گزارش خاموش نشان دهد.
    """
    saved = dict(aggregate.SOURCE_HEALTH)
    try:
        aggregate.SOURCE_HEALTH.clear()
        url = aggregate.HEAVY_SOURCES[0]
        aggregate.SOURCE_HEALTH[url] = {
            "name": "x", "status": "ok", "count": 42,
            "http_code": 200, "attempts": 1, "latency_ms": 7,
        }
        rep = aggregate.build_health_report(1.0, disabled={url: "should be ignored"})
        row = next(r for r in rep["sources"] if r["url"] == url)
        assert row["status"] == "ok", row
        assert row["count"] == 42, row
        assert row.get("reason") != "should be ignored", row
        assert rep["summary"]["ok"] == 1, rep["summary"]
        assert rep["summary"]["disabled"] == 0, rep["summary"]
    finally:
        aggregate.SOURCE_HEALTH.clear()
        aggregate.SOURCE_HEALTH.update(saved)


def test_zzz_dis_report_is_backward_compatible_without_the_new_arg() -> None:
    """امضای تازه نباید هیچ مصرف‌کنندهٔ قبلی را بشکند."""
    saved = dict(aggregate.SOURCE_HEALTH)
    try:
        aggregate.SOURCE_HEALTH.clear()
        rep = aggregate.build_health_report(1.0)          # بدونِ آرگومانِ تازه
        s = rep["summary"]
        for k in ("total", "ok", "empty", "fail", "disabled", "unknown"):
            assert k in s, f"کلیدِ {k} در خلاصه نیست: {s}"
        assert s["disabled"] == 0, s
        assert s["unknown"] == s["total"], s
        assert all(r["status"] == "unknown" for r in rep["sources"]), \
            "بدونِ نگاشتِ disabled، رفتار باید دقیقاً مثلِ قبل باشد"
    finally:
        aggregate.SOURCE_HEALTH.clear()
        aggregate.SOURCE_HEALTH.update(saved)


def test_zzz_dis_main_feeds_the_real_reasons_into_the_report() -> None:
    """`main` باید علتِ واقعیِ ثبت‌شده در حافظه را به گزارش بدهد — با AST.

    grep کافی نیست: کامنتی که کلمهٔ `disabled` دارد می‌تواند grep را سبز
    کند. کامنت‌ها در درختِ نحوی وجود ندارند، پس AST تنها اثباتِ اجرایی است.
    """
    import ast
    import inspect
    import textwrap

    tree = ast.parse(textwrap.dedent(inspect.getsource(aggregate.main)))
    fn = tree.body[0]
    calls = [n for n in ast.walk(fn)
             if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name)
             and n.func.id == "build_health_report"]
    assert calls, "main دیگر build_health_report را صدا نمی‌زند"
    kw = {k.arg for c in calls for k in c.keywords}
    assert "disabled" in kw, f"آرگومانِ disabled پاس نمی‌شود: {kw}"
    names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
    assert "disabled_reasons" in names, "متغیرِ علت‌ها در main ساخته نمی‌شود"
    assert "memory" in names, "علت‌ها باید از ماژولِ حافظه بیایند، نه از جای دیگر"

    # ★ فقط وجودِ نام کافی نیست. یک جهشِ عمدی که انتساب را به
    #   `disabled_reasons = {}` عوض می‌کرد **زنده ماند**، چون نام هنوز آنجا
    #   بود ولی نگاشت همیشه خالی می‌شد و همهٔ منابعِ خاموش باز `unknown`
    #   برچسب می‌خوردند. پس باید ثابت شود مقدارش از `disabled_reasons_for`
    #   می‌آید، نه از یک ثابتِ خالی.
    assigns = [n for n in ast.walk(fn) if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == "disabled_reasons"
                       for t in n.targets)]
    assert assigns, "هیچ انتسابی به disabled_reasons پیدا نشد"
    fed_by_call = [
        a for a in assigns
        if isinstance(a.value, ast.Call)
        and isinstance(a.value.func, ast.Name)
        and a.value.func.id == "disabled_reasons_for"
    ]
    assert fed_by_call, (
        "disabled_reasons از disabled_reasons_for پر نمی‌شود ⇒ "
        "نگاشت می‌تواند همیشه خالی بماند و گزارش بی‌صدا به unknown برگردد")
    assert len(fed_by_call) == len(assigns), (
        "یک انتسابِ دیگر به disabled_reasons هست که از تابعِ علت‌ها نمی‌آید ⇒ "
        "ممکن است مقدارِ درست را زیرنویس کند")


def test_zzz_dis_the_signature_really_accepts_the_new_keyword() -> None:
    """امضا با inspect سنجیده می‌شود، نه با خواندنِ متن."""
    import inspect
    sig = inspect.signature(aggregate.build_health_report)
    assert "disabled" in sig.parameters, sig
    p = sig.parameters["disabled"]
    assert p.default is None, f"پیش‌فرض باید None باشد تا سازگارِ عقب‌رو بماند: {p}"


def test_zzz_dis_reasons_survive_a_corrupt_or_missing_memory_file() -> None:
    """حافظهٔ خراب/غایب نباید گزارش را بشکند — فقط سطلِ disabled صفر شود."""
    saved = dict(aggregate.SOURCE_HEALTH)
    try:
        aggregate.SOURCE_HEALTH.clear()
        for bad in (None, {}, {"": ""}):
            rep = aggregate.build_health_report(1.0, disabled=bad)
            s = rep["summary"]
            total = s["ok"] + s["empty"] + s["fail"] + s["disabled"] + s["unknown"]
            assert total == s["total"], f"disabled={bad!r} حساب را به‌هم زد: {s}"
    finally:
        aggregate.SOURCE_HEALTH.clear()
        aggregate.SOURCE_HEALTH.update(saved)



def test_zzz_dis_reasons_for_extracts_the_recorded_reason() -> None:
    """`disabled_reasons_for` باید علتِ واقعی را از حافظه بیرون بکشد.

    این آزمون از یک جهشِ زندهٔ ماندگار زاده شد: وقتی همین منطق یک حلقهٔ
    درجا در `main` بود، جهشی که بدنه را با `pass` عوض می‌کرد **زنده ماند**
    چون هیچ آزمونی نگاشتِ پرشده را نمی‌سنجید — فقط وجودِ نام را.
    """
    mem = {"sources": {
        "k1": {"url": "https://a/x.txt", "reason": "zero unique yield", "disabled_since": "t"},
        "k2": {"url": "https://b/y.txt", "reason": "another reason", "disabled_since": "t"},
        "k3": {"url": "https://c/z.txt", "reason": "not skipped this round"},
    }}
    out = aggregate.disabled_reasons_for(mem, ["https://a/x.txt", "https://b/y.txt"])
    assert out == {"https://a/x.txt": "zero unique yield",
                   "https://b/y.txt": "another reason"}, out
    assert "https://c/z.txt" not in out, "منبعی که این دور رد نشده نباید بیاید"


def test_zzz_dis_reasons_for_falls_back_when_the_reason_is_missing() -> None:
    """رکوردِ بدونِ `reason` نباید نگاشت را خالی بگذارد."""
    mem = {"sources": {"k": {"url": "https://a/x.txt", "disabled_since": "t"}}}
    out = aggregate.disabled_reasons_for(mem, ["https://a/x.txt"])
    assert out == {"https://a/x.txt": "disabled by memory"}, out
    for empty in ("", None, 0):
        mem2 = {"sources": {"k": {"url": "https://a/x.txt", "reason": empty}}}
        got = aggregate.disabled_reasons_for(mem2, ["https://a/x.txt"])
        assert got["https://a/x.txt"] == "disabled by memory", (empty, got)


def test_zzz_dis_reasons_for_is_total_over_malformed_memory() -> None:
    """هر شکلِ بدِ حافظه باید به نگاشتِ خالی برسد، نه به استثنا."""
    for bad in (None, {}, {"sources": None}, {"sources": {}},
                {"sources": {"k": None}}, {"sources": {"k": "string"}},
                {"sources": {"k": {"url": 123}}}, {"sources": {"k": {}}},
                {"sources": []}, "not a dict", 42, []):
        out = aggregate.disabled_reasons_for(bad, ["https://a/x.txt"])
        assert out == {}, f"mem={bad!r} -> {out!r}"
    # و اگر skipped خالی باشد، حتی با حافظهٔ سالم هم چیزی برنگردد
    mem = {"sources": {"k": {"url": "https://a/x.txt", "reason": "r"}}}
    assert aggregate.disabled_reasons_for(mem, []) == {}


def test_zzz_dis_the_round_end_to_end_labels_the_real_disabled_sources() -> None:
    """زنجیرهٔ کامل: حافظه → علت‌ها → گزارش، با شکلِ واقعیِ state.json.

    شکلِ ورودی از `state.json`ِ زندهٔ ریپو گرفته شده (کلیدهای `url`،
    `reason`، `disabled_since`, `tier`, `rounds`).
    """
    saved = dict(aggregate.SOURCE_HEALTH)
    try:
        aggregate.SOURCE_HEALTH.clear()
        allsrc = aggregate.LIGHT_SOURCES + aggregate.HEAVY_SOURCES
        off = allsrc[:2]
        mem = {"round": 4100, "sources": {
            f"k{i}": {"url": u, "tier": "light", "rounds": 21,
                      "disabled_since": "2026-07-30T19:23:41Z",
                      "reason": "zero unique yield in the last 10 of 21 rounds, "
                                "and zero again this round"}
            for i, u in enumerate(off)}}
        skipped = [u for u in aggregate.state.disabled_urls(mem) if u in allsrc] \
            if hasattr(aggregate, "state") else off
        reasons = aggregate.disabled_reasons_for(mem, skipped or off)
        assert set(reasons) == set(off), reasons
        rep = aggregate.build_health_report(1.0, disabled=reasons)
        rows = {r["url"]: r for r in rep["sources"]}
        for u in off:
            assert rows[u]["status"] == "disabled", rows[u]
            assert "zero unique yield" in rows[u]["reason"], rows[u]
            assert "http_code" not in rows[u], \
                "منبعِ خاموش واکشی نشده، پس نباید http_code داشته باشد"
        s = rep["summary"]
        assert s["disabled"] == 2, s
        assert s["ok"] + s["empty"] + s["fail"] + s["disabled"] + s["unknown"] == s["total"], s
    finally:
        aggregate.SOURCE_HEALTH.clear()
        aggregate.SOURCE_HEALTH.update(saved)


def test_xhttp_unimplemented_mode_cannot_burn_the_whole_clash_document():
    """`mode`ِ ناشناخته را mihomo در بارگذاری رد می‌کند و **کلِ** clash.yaml
    از کار می‌افتد — همان کلاسِ حادثهٔ `scy` در vmess. پس نوشته نمی‌شود."""
    out: dict = {}
    converters._clash_transport_opts({"network": "xhttp", "path": "/x", "mode": "gun"}, out)
    assert out["network"] == "xhttp"
    assert out["xhttp-opts"]["path"] == "/x"
    assert "mode" not in out["xhttp-opts"], out["xhttp-opts"]


def test_xhttp_mode_is_normalized_before_the_whitelist():
    """mihomo حساس به حروف است («AUTO» رد می‌شود)؛ نرمال‌سازی نودِ درست را نجات می‌دهد."""
    for raw in ("AUTO", " packet-up ", "Stream-One"):
        out: dict = {}
        converters._clash_transport_opts({"network": "xhttp", "path": "/x", "mode": raw}, out)
        assert out["xhttp-opts"]["mode"] in converters.XHTTP_MODES, (raw, out["xhttp-opts"])


def test_every_implemented_xhttp_mode_still_reaches_the_clash_document():
    """سنجش با mihomo v1.19.29: هر چهار حالتِ زیر rc=0 دادند."""
    for mode in sorted(converters.XHTTP_MODES):
        out: dict = {}
        converters._clash_transport_opts({"network": "xhttp", "path": "/x", "mode": mode}, out)
        assert out["xhttp-opts"]["mode"] == mode, (mode, out["xhttp-opts"])


def test_no_emitted_clash_proxy_advertises_an_unimplemented_xhttp_mode():
    """سرتاسری: نودِ خراب باید بماند ولی `mode`ِ خرابش ننویسد."""
    u = "d0f1e2a3-b4c5-6789-abcd-ef0123456789"
    lines = [
        f"vless://{u}@203.0.113.21:443?type=xhttp&security=tls&sni=a.example&mode=gun#a",
        f"vless://{u}@203.0.113.22:443?type=xhttp&security=tls&sni=b.example&mode=stream-one#b",
    ]
    proxies = yaml.safe_load(converters.build_clash_yaml(lines, limit=20))["proxies"]
    assert len(proxies) == 2, proxies
    for proxy in proxies:
        mode = (proxy.get("xhttp-opts") or {}).get("mode")
        assert mode is None or mode in converters.XHTTP_MODES, (proxy.get("name"), mode)



# ══════════════════════════════════════════════════════════════════════════════
# دروازهٔ سازگاریِ mihomo — «یک خطِ بد، کلِ اشتراک را خالی می‌کند»
# ══════════════════════════════════════════════════════════════════════════════
# هر حکمِ زیر با باینریِ واقعیِ mihomo v1.19.29 (همان نسخهٔ پین‌شدهٔ CI) و با
# الگوی «دو خطِ سالم + خطِ مورد آزمون» سنجیده شد: FATAL یعنی provider صفر نود
# برگرداند، نه فقط آن خط. نسخهٔ v1.19.32 هم روی پیکرهٔ زنده همان رفتار را داشت.

import mihomo_compat  # noqa: E402

_MC_UUID = "3a02129b-0bf6-4e26-854a-e317d54b4fa9"
_MC_PBK = "BjG7XoEMR2uxHbBk_rtkR7P_S_luG2VcvQlvZ4YHzH8"


def _mc_b64(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def _mc_vmess(**kw) -> str:
    o = {"v": "2", "ps": "t", "add": "1.2.3.4", "port": "443", "id": _MC_UUID,
         "aid": "0", "net": "tcp"}
    o.update(kw)
    return "vmess://" + base64.b64encode(json.dumps(o).encode()).decode()


#: (برچسب، خط، آیا mihomo کلِ اشتراک را رد کرد؟) — حکم‌ها **سنجیده** شده‌اند.
def _mc_xhttp(extra: object, more: str = "") -> str:
    text = extra if isinstance(extra, str) else json.dumps(extra)
    return (f"vless://{_MC_UUID}@1.2.3.4:443?type=xhttp&security=tls{more}"
            f"&extra={urllib.parse.quote(text, safe='')}#t")


_MC_MEASURED = (
    ("ss chacha20-poly1305", f"ss://{_mc_b64('chacha20-poly1305:abc')}@1.2.3.4:443#t", True),
    ("ss chacha20-ietf-poly1305", f"ss://{_mc_b64('chacha20-ietf-poly1305:abc')}@1.2.3.4:443#t", False),
    ("ss UPPER method", f"ss://{_mc_b64('AES-128-GCM:x')}@1.2.3.4:443#t", True),
    ("ss plain UPPER", "ss://AES-128-GCM:pw@1.2.3.4:443#t", True),
    ("ss legacy bad method", "ss://" + _mc_b64("chacha20-poly1305:x@1.2.3.4:443") + "#t", True),
    ("ss legacy ok", "ss://" + _mc_b64("aes-128-gcm:x@1.2.3.4:443") + "#t", False),
    ("ss 2022 bad key", f"ss://{_mc_b64('2022-blake3-aes-128-gcm:abc')}@1.2.3.4:443#t", True),
    ("ss empty password", f"ss://{_mc_b64('aes-128-gcm:')}@1.2.3.4:443#t", True),
    ("ss none + empty password", f"ss://{_mc_b64('none:')}@1.2.3.4:443#t", False),
    ("ss obfs grpc", f"ss://{_mc_b64('aes-128-gcm:x')}@1.2.3.4:443/?plugin=obfs-local%3Bobfs%3Dgrpc#t", True),
    ("ss v2ray-plugin quic", f"ss://{_mc_b64('aes-128-gcm:x')}@1.2.3.4:443/?plugin=v2ray-plugin%3Bmode%3Dquic#t", True),
    ("ss v2ray-plugin websocket", f"ss://{_mc_b64('none:x')}@1.2.3.4:443/?plugin=v2ray-plugin%3Bmode%3Dwebsocket#t", False),
    ("ss junk after port (skipped, not fatal)", f"ss://{_mc_b64('aes-128-gcm:x')}@1.2.3.4:443freenet#t", False),
    ("vless reality ok", f"vless://{_MC_UUID}@1.2.3.4:443?security=reality&pbk={_MC_PBK}&sid=27e5#t", False),
    ("vless realityJUNK + pbk", f"vless://{_MC_UUID}@1.2.3.4:443?security=realityJUNK&pbk={_MC_PBK}#t", True),
    ("vless none + pbk", f"vless://{_MC_UUID}@1.2.3.4:443?security=none&pbk={_MC_PBK}#t", True),
    ("vless Reality (case-insensitive)", f"vless://{_MC_UUID}@1.2.3.4:443?security=Reality&pbk={_MC_PBK}#t", False),
    ("vless bad pbk", f"vless://{_MC_UUID}@1.2.3.4:443?security=reality&pbk=short#t", True),
    ("vless padded pbk", f"vless://{_MC_UUID}@1.2.3.4:443?security=reality&pbk={_MC_PBK}%3D#t", True),
    ("vless sid odd", f"vless://{_MC_UUID}@1.2.3.4:443?security=reality&pbk={_MC_PBK}&sid=abc#t", True),
    ("vless sid 16 hex", f"vless://{_MC_UUID}@1.2.3.4:443?security=reality&pbk={_MC_PBK}&sid=0123456789abcdef#t", False),
    ("vless encryption mlk", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&encryption=mlk#t", True),
    ("vless encryption NONE", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&encryption=NONE#t", True),
    ("vless encryption mlkem ok", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&encryption=mlkem768x25519plus.native.0rtt.0Vh97j6xS7KWSt0KJUlPGDqvOnB6YEWo0xWQ3HQgYm4#t", False),
    ("vless encryption mlkem no key", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&encryption=mlkem768x25519plus.native.0rtt.short#t", True),
    ("vless xhttp mode junk", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&type=xhttp&mode=junk#t", True),
    ("vless xhttp mode Auto", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&type=xhttp&mode=Auto#t", True),
    ("vless no port (skipped)", f"vless://{_MC_UUID}@1.2.3.4?security=tls#t", False),
    ("vmess scy junk", _mc_vmess(scy="junkcipher"), True),
    ("vmess scy AES-128-GCM", _mc_vmess(scy="AES-128-GCM"), False),
    ("vmess scy ' auto'", _mc_vmess(scy=" auto"), True),
    ("vmess port abc", _mc_vmess(port="abc"), True),
    ("vmess port empty", _mc_vmess(port=""), True),
    ("vmess port int", _mc_vmess(port=443), False),
    ("vmess aid abc", _mc_vmess(aid="abc"), True),
    ("vmess aid null", _mc_vmess(aid=None), False),
    ("trojan no port", "trojan://pw@1.2.3.4#t", True),
    ("trojan port abc (skipped)", "trojan://pw@1.2.3.4:abc#t", False),
    ("trojan broken bracket (skipped)", "trojan://8r<[9'l6hAO#t", False),
    ("tuic no port", f"tuic://{_MC_UUID}:pw@1.2.3.4#t", True),
    ("hysteria no port", "hysteria://1.2.3.4?auth=x#t", True),
    ("hy2 obfs without password", "hysteria2://pw@1.2.3.4:443?obfs=salamander#t", True),
    ("hy2 obfs junk", "hysteria2://pw@1.2.3.4:443?obfs=junk&obfs-password=x#t", True),
    ("hy2 obfs gecko", "hysteria2://pw@1.2.3.4:443?obfs=gecko&obfs-password=x#t", False),
    ("hy2 port hopping", "hysteria2://pw@1.2.3.4:443,1000-2000?sni=a.b#t", False),
    # پورت با `strconv.ParseInt(s, 0, 64)` خوانده می‌شود: صفرِ ابتدا یعنی مبنای ۸.
    ("ss port 0443", f"ss://{_mc_b64('aes-128-gcm:x')}@1.2.3.4:0443#t", False),
    ("ss port 0080", f"ss://{_mc_b64('aes-128-gcm:x')}@1.2.3.4:0080#t", True),
    ("ss legacy port 0080", "ss://" + _mc_b64("aes-128-gcm:x@1.2.3.4:0080") + "#t", True),
    ("ss no server (skipped)", f"ss://{_mc_b64('aes-128-gcm:x')}@#t", False),
    ("ss port 0080, login with %3A (skipped)", "ss://aes-128-gcm%3Ax@1.2.3.4:0080#t", False),
    ("ss port 0080, stray ] in the host", f"ss://{_mc_b64('aes-128-gcm:x')}@a]:0080#t", True),
    ("ss port 0080, odd letter in the host", f"ss://{_mc_b64('aes-128-gcm:x')}@a℀b:0080#t", True),
    ("ss legacy port 0080, stray ] in the host", "ss://" + _mc_b64("aes-128-gcm:x@a]:0080") + "#t", True),
    ("ss legacy port 0080 before a #", "ss://" + _mc_b64("aes-128-gcm:x@1.2.3.4:0080#a") + "#t", True),
    ("ss legacy, bad plugin inside", "ss://" + _mc_b64("aes-128-gcm:x@1.2.3.4:443?plugin=obfs-local%3Bobfs%3Dgrpc") + "#t", True),
    ("ss legacy, bad plugin outside (not read)", "ss://" + _mc_b64("aes-128-gcm:x@1.2.3.4:443") + "?plugin=obfs-local%3Bobfs%3Dgrpc#t", False),
    ("ss plugin, the first obfs counts", f"ss://{_mc_b64('aes-128-gcm:x')}@1.2.3.4:443?plugin=obfs-local%3Bobfs%3Dtls%3Bobfs%3Dgrpc#t", False),
    ("vless flow twice, Go drops the first", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&flow=a;b&flow=xtls-rprx-direct#t", True),
    ("vless flow twice, the first counts", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&flow=&flow=xtls-rprx-direct#t", False),
    ("trojan brackets instead of a port (skipped)", "trojan://pw@1.2.3.4:[1]?security=tls#t", False),
    ("trojan no port, broken escape (skipped)", "trojan://pw@h/%zz?security=tls#t", False),
    ("ss legacy with a control character (skipped)", "ss://" + _mc_b64("aes-128-gcm:x@/\x01") + "#t", False),
    ("ss legacy no port", "ss://" + _mc_b64("aes-128-gcm:x@1.2.3.4") + "#t", True),
    # "/" ِ الفبای استاندارد authority را وسطِ یک نویسه می‌بُرد؛ Go اعتبارِ UTF-8 را نمی‌سنجد.
    ("ss legacy cut at / inside a character", "ss://YWVzLTI1Ni1nY206cHdA77+/OjQwOTUx#t", True),
    ("ss legacy with padding (skipped)", "ss://" + base64.b64encode(b"aes-128-gcm:x@1.2.3.4:0080").decode() + "#t", False),
    ("ss port 99999 and a bad method", f"ss://{_mc_b64('junk:x')}@1.2.3.4:99999#t", True),
    ("hy2 port hopping from 0080", "hysteria2://pw@1.2.3.4:0080,1000-2000?sni=a.b#t", True),
    ("hy2 port hopping 3 spans", "hysteria2://pw@1.2.3.4:443,,1000,2000-3000?sni=a.b#t", False),
    ("hy2 port hopping open span", "hysteria2://pw@1.2.3.4:443,1000-?sni=a.b#t", True),
    ("hy2 port hopping above 65535", "hysteria2://pw@1.2.3.4:443,1000-70000?sni=a.b#t", False),
    ("hy2 port hopping 28 spans", f"hysteria2://pw@1.2.3.4:443{',1000' * 27}?sni=a.b#t", False),
    ("hy2 port hopping 29 spans", f"hysteria2://pw@1.2.3.4:443{',1000' * 28}?sni=a.b#t", True),
    ("hy2 port 0", "hysteria2://pw@1.2.3.4:0?sni=a.b#t", True),
    ("hy2 no port", "hysteria2://pw@1.2.3.4?sni=a.b#t", False),
    ("hy2+realm", "hy2+realm://token@1.2.3.4:443/id?obfs=salamander&obfs-password=x#t", False),
    ("hy2+realm no obfs password", "hy2+realm://token@1.2.3.4:443/id?obfs=salamander#t", True),
    ("hysteria2+realm bad pin", "hysteria2+realm://token@1.2.3.4:443/id?pinSHA256=abcd#t", True),
    ("hy2+realm port hopping", "hy2+realm://token@1.2.3.4:443,444/id#t", True),
    ("hy2+realm port 0", "hy2+realm://token@1.2.3.4:0/id#t", True),
    ("mieru two ports", "mierus://u:p@1.2.3.4?port=443&protocol=TCP&port=5000-6000&protocol=UDP&multiplexing=MULTIPLEXING_LOW&handshake-mode=HANDSHAKE_NO_WAIT#t", False),
    ("mieru tcp", "mierus://u:p@1.2.3.4?port=443&protocol=tcp#t", True),
    ("mieru bad second port", "mierus://u:p@1.2.3.4?port=443&protocol=TCP&port=65536&protocol=TCP#t", True),
    ("mieru port 0", "mierus://u:p@1.2.3.4?port=0&protocol=TCP#t", True),
    ("mieru open range", "mierus://u:p@1.2.3.4?port=1-&protocol=TCP#t", True),
    ("mieru range 2-1", "mierus://u:p@1.2.3.4?port=2-1&protocol=TCP#t", True),
    ("mieru port without protocol (skipped)", "mierus://u@1.2.3.4?port=443#t", False),
    ("mieru no password", "mierus://u@1.2.3.4?port=443&protocol=TCP#t", True),
    ("mieru no user", "mierus://:p@1.2.3.4?port=443&protocol=TCP#t", True),
    ("mieru bad multiplexing", "mierus://u:p@1.2.3.4?port=443&protocol=TCP&multiplexing=LOW#t", True),
    ("mieru bad handshake", "mierus://u:p@1.2.3.4?port=443&protocol=TCP&handshake-mode=0#t", True),
    ("mieru bad traffic pattern", "mierus://u:p@1.2.3.4?port=443&protocol=TCP&traffic-pattern=x#t", True),
    ("vless pbk with colons", f"vless://{_MC_UUID}@1.2.3.4:443?security=reality&pbk={_MC_PBK[:9]}:{_MC_PBK[9:]}#t", True),
    ("vless port 99999", f"vless://{_MC_UUID}@1.2.3.4:99999?security=tls#t", False),
    ("vless port 2^63", f"vless://{_MC_UUID}@1.2.3.4:9223372036854775808?security=tls#t", True),
    ("vmess link port 2^63", f"vmess://{_MC_UUID}@1.2.3.4:9223372036854775808?type=tcp#t", True),
    ("trojan port ends with ::", "trojan://pw@1.2.3.4::#t", True),
    ("trojan empty host", "trojan://pw@#t", True),
    ("trojan text after ] (skipped)", "trojan://pw@[::1]x#t", False),
    ("vless flow direct", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&flow=xtls-rprx-direct#t", True),
    ("vless flow VISION-UDP443", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&flow=XTLS-RPRX-VISION-UDP443#t", False),
    ("vless flow 15 letters", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&flow={'x' * 15}#t", False),
    ("vless flow broken % (Go drops the pair)", f"vless://{_MC_UUID}@1.2.3.4:443?security=tls&flow=xtls-rprx-direct%zz#t", False),
    ("hy2 pin with ; (Go drops the pair)", "hysteria2://pw@1.2.3.4:443?pinSHA256=ab;cd#t", False),
    ("hy2 obfs password broken %", "hysteria2://pw@1.2.3.4:443?obfs=salamander&obfs-password=a%#t", True),
    ("hy2 pin with colons", f"hysteria2://pw@1.2.3.4:443?pinSHA256={':'.join(['AB'] * 32)}#t", False),
    ("hy2 pin short", "hysteria2://pw@1.2.3.4:443?pinSHA256=abcd#t", True),
    ("hysteria speeds", "hysteria://1.2.3.4:443?auth=x&upmbps=10&downmbps=50#t", False),
    ("hysteria speed with unit", "hysteria://1.2.3.4:443?auth=x&up=10%20Mbps&down=1Gbps#t", False),
    ("hysteria no speeds", "hysteria://1.2.3.4:443?auth=x#t", True),
    ("hysteria speed 0", "hysteria://1.2.3.4:443?auth=x&upmbps=0&downmbps=50#t", True),
    ("hysteria speed 7bps", "hysteria://1.2.3.4:443?auth=x&up=7bps&down=50#t", True),
    ("hysteria speed 2^64", "hysteria://1.2.3.4:443?auth=x&up=18446744073709551616bps&down=50#t", False),
    ("hysteria speed wraps to 0", "hysteria://1.2.3.4:443?auth=x&up=288230376151711744&down=50#t", True),
    ("vmess port 0080", _mc_vmess(port="0080"), True),
    ("vmess port true", _mc_vmess(port=True), True),
    ("vmess aid list", _mc_vmess(aid=[1]), True),
    ("vmess add list", _mc_vmess(add=["1.2.3.4"]), True),
    ("vmess id number", _mc_vmess(id=5), False),
    ("vmess grpc path object", _mc_vmess(net="grpc", path={"a": 1}), True),
    ("vmess ws path object", _mc_vmess(net="ws", path={"a": 1}), False),
    ("ss 2022 no padding", f"ss://{_mc_b64('2022-blake3-aes-128-gcm:' + 'A' * 22)}@1.2.3.4:443#t", True),
    ("ss 2022 aes, two keys", f"ss://{_mc_b64('2022-blake3-aes-128-gcm:' + ':'.join(['A' * 22 + '=='] * 2))}@1.2.3.4:443#t", False),
    ("ss 2022 chacha, two keys", f"ss://{_mc_b64('2022-blake3-chacha20-poly1305:' + ':'.join(['A' * 43 + '='] * 2))}@1.2.3.4:443#t", True),
    # `extra`ِ xhttp: عددها و بازه‌هایی که mihomo همان هنگامِ بارگذاری می‌سنجد.
    ("extra usual", _mc_xhttp({"xPaddingBytes": "100-1000", "scMaxEachPostBytes": 1000000, "headers": {}, "xmux": {"maxConcurrency": "16-32", "hKeepAlivePeriod": 0}}), False),
    ("extra post bytes 0", _mc_xhttp({"scMaxEachPostBytes": 0}), True),
    ("extra post bytes '0' (text is ignored)", _mc_xhttp({"scMaxEachPostBytes": "0"}), False),
    ("extra post bytes 2^63", _mc_xhttp({"scMaxEachPostBytes": 2 ** 63}), True),
    ("extra interval 0.5", _mc_xhttp({"scMinPostsIntervalMs": 0.5}), True),
    ("extra session 10^9", _mc_xhttp({"sessionIDTable": "number", "sessionIDLength": 9}), True),
    ("extra session 10^10", _mc_xhttp({"sessionIDTable": "number", "sessionIDLength": "10"}), False),
    ("extra session own table", _mc_xhttp({"sessionIDTable": "abcdefghij"}), False),
    ("extra session from 0", _mc_xhttp({"sessionIDTable": "hex", "sessionIDLength": "0-32"}), True),
    ("extra session 5-4", _mc_xhttp({"sessionIDTable": "hex", "sessionIDLength": "5-4"}), True),
    ("extra session uuid", _mc_xhttp({"sessionIDTable": "uuid", "sessionIDLength": "0"}), False),
    ("extra session not ASCII", _mc_xhttp({"sessionIDTable": "é" * 40}), True),
    ("extra xmux -1", _mc_xhttp({"xmux": {"cMaxReuseTimes": -1}}), True),
    ("extra xmux 30-10", _mc_xhttp({"xmux": {"maxConcurrency": "30-10"}}), True),
    ("extra xmux 1-2-3", _mc_xhttp({"xmux": {"maxConnections": "1-2-3"}}), True),
    ("extra download", _mc_xhttp({"downloadSettings": {"address": "a.b", "port": 443}}), False),
    ("extra download, stream-one", _mc_xhttp({"downloadSettings": {"port": 443}}, "&mode=stream-one"), True),
    ("extra download with nothing to copy, stream-one", _mc_xhttp({"downloadSettings": {"network": "xhttp", "port": "443"}}, "&mode=stream-one"), False),
    ("extra download reality", _mc_xhttp({"downloadSettings": {"security": "Reality", "realitySettings": {"publicKey": _MC_PBK, "shortId": "ab"}}}), False),
    ("extra download reality, bad key", _mc_xhttp({"downloadSettings": {"security": "REALITY", "realitySettings": {"publicKey": "abc"}}}), True),
    ("extra download reality, no key", _mc_xhttp({"downloadSettings": {"security": "reality", "realitySettings": {"shortId": "ab"}}}), True),
    ("extra download tls, bad reality key (ignored)", _mc_xhttp({"downloadSettings": {"security": "tls", "realitySettings": {"publicKey": "abc"}}}), False),
    ("extra download header list", _mc_xhttp({"downloadSettings": {"xhttpSettings": {"headers": {"A": [1]}}}}), True),
    ("extra download header number", _mc_xhttp({"downloadSettings": {"xhttpSettings": {"headers": {"A": 1}}}}), False),
    ("extra download xmux bad, alone (ignored)", _mc_xhttp({"downloadSettings": {"xhttpSettings": {"extra": {"xmux": {"maxConnections": "x"}}}}}), False),
    ("extra download xmux bad", _mc_xhttp({"xmux": {"hKeepAlivePeriod": 1}, "downloadSettings": {"xhttpSettings": {"extra": {"xmux": {"maxConnections": "x"}}}}}), True),
    ("extra cut off (ignored)", _mc_xhttp('{"scMaxEachPostBytes":0'), False),
    ("extra NaN (ignored)", _mc_xhttp('{"scMaxEachPostBytes":0,"a":NaN}'), False),
    ("extra 1e400 (ignored)", _mc_xhttp('{"scMaxEachPostBytes":0,"a":1e400}'), False),
    ("extra list (ignored)", _mc_xhttp('[{"scMaxEachPostBytes":0}]'), False),
    ("extra with a raw ; (Go drops the pair)", _mc_xhttp({"scMaxEachPostBytes": 0, "a": ";"}).replace("%3B", ";"), False),
    ("extra on ws (ignored)", _mc_xhttp({"scMaxEachPostBytes": 0}).replace("type=xhttp", "type=ws"), False),
    ("extra on a vmess link (ignored)", _mc_xhttp({"scMaxEachPostBytes": 0}).replace("vless://", "vmess://"), False),
)


def test_mihomo_gate_matches_every_measured_verdict_of_the_real_binary():
    """هر حکمِ `fatal_reason` باید با حکمِ سنجیده‌شدهٔ mihomo یکی باشد — دوسویه.

    منفیِ کاذب یعنی کلِ `all/configs.txt` برای کاربرِ Clash Verge/FlClash خالی
    می‌ماند (وضعیتی که از ۲۰۲۶-۰۷-۲۹ تا امروز برقرار بود). مثبتِ کاذب یعنی نودِ
    سالم بی‌دلیل حذف می‌شود. هر دو جهت قفل می‌شوند.
    """
    wrong = [(label, expect, mihomo_compat.fatal_reason(line))
             for label, line, expect in _MC_MEASURED
             if bool(mihomo_compat.fatal_reason(line)) != expect]
    assert not wrong, f"دروازه با باینریِ واقعی ناسازگار است: {wrong}"


def test_mihomo_gate_follows_the_newer_client_where_it_is_stricter() -> None:
    """v1.19.29 این خط‌ها را نمی‌خواند یا رد می‌شود؛ v1.19.35 می‌خواند (هر دو سنجیده)."""
    hop = "hysteria2://pw@[2001:db8::1]:%s?sni=a.b#t"
    for line, fatal in (
            *((_mc_xhttp({"headers": {"A": value}}), fatal) for value, fatal in (
                ("a", False), (1, False), (None, True), (True, True), (["a"], True))),
            (hop % "443,1000-2000", False), (hop % "443,1-2-3", True), (hop % "443-", True),
            ("hy2+realm://token@[2001:db8::1]:443,444/id#t", True)):
        assert (mihomo_compat.fatal_reason(line) is not None) == fatal, line


def test_mihomo_gate_is_total_and_never_raises():
    """گزاره باید روی هر ورودیِ خصمانه None یا یک دلیل بدهد، هرگز استثنا."""
    hostile = ["", "ss://", "vmess://", "vmess://!!!", "vless://@:", "trojan://[",
               "ss://%ZZ@1.2.3.4:443", "hysteria2://?obfs=", "x" * 5000,
               "ss://" + "A" * 4001 + "@1.2.3.4:443", None]
    for h in hostile:
        r = mihomo_compat.fatal_reason(h)  # type: ignore[arg-type]
        assert r is None or isinstance(r, str), (h, r)


def test_mihomo_fatal_lines_never_reach_the_published_text_outputs():
    """سرتاسری: خطِ مرگبار در `process_category` حذف و در گزارش شمرده شود.

    و — مهم‌تر — همزادِ سالمِ آن (کلیدِ یکتاسازیِ یکسان) نباید به‌عنوانِ
    «تکراری» قربانی شود؛ برای همین دروازه **پیش از** یکتاسازی است.
    """
    bad = f"ss://{_mc_b64('AES-128-GCM:pw')}@198.51.100.7:443#bad"
    good = f"ss://{_mc_b64('aes-128-gcm:pw')}@198.51.100.7:443#good"
    assert core.dedup_key(bad) == core.dedup_key(good), "پیش‌فرضِ آزمون نقض شد"
    r = aggregate.process_category({"u": [bad, good]}, ["u"])
    assert len(r.unique) == 1, r.unique
    assert mihomo_compat.fatal_reason(r.unique[0]) is None, r.unique
    assert r.mihomo_fatal == {mihomo_compat.REASON_SS_METHOD: 1}, r.mihomo_fatal
    health = aggregate.build_health_report(0.0, None, {"all": r})
    assert health["mihomo_gate"]["all"]["dropped"] == 1, health["mihomo_gate"]


# ══════════════════════════════════════════════════════════════════════════════
# پارسرِ Shadowsocks — چهار نقصِ سنجیده‌شده روی پیکرهٔ زنده (۲۰۲۶-۱۰-۱۵)
# ══════════════════════════════════════════════════════════════════════════════

def test_ss_at_sign_in_query_no_longer_destroys_the_endpoint():
    """`?note=@Channel` پیش از این host را «Channel» و port را ۰ می‌کرد."""
    line = f"ss://{_mc_b64('chacha20-ietf-poly1305:7c31a67b41b18c26')}@89.223.88.33:11201?note=@FreeOnlineVPN#MX"
    p = converters.parse_proxy(line)
    assert p and (p["server"], p["port"]) == ("89.223.88.33", 11201), p
    assert p["cipher"] == "chacha20-ietf-poly1305" and p["password"] == "7c31a67b41b18c26", p


def test_ss_port_followed_by_a_slash_is_parsed():
    """`host:443/?plugin=` شکلِ استانداردِ SIP002 است؛ `_safe_int("443/")` صفر بود."""
    p = converters.parse_proxy(f"ss://{_mc_b64('aes-128-gcm:x')}@1.2.3.4:443/?type=tcp#t")
    assert p and p["port"] == 443, p


def test_ss_plaintext_userinfo_is_not_mistaken_for_base64():
    """SIP002 userinfoِ متنی را مجاز می‌داند؛ پیش از این «r\\x16…» رمز می‌شد."""
    p = converters.parse_proxy("ss://chacha20-ietf-poly1305:oZIoA69Q8yhcQV8ka3Pa3A@193.29.139.188:8080#NL")
    assert p and p["cipher"] == "chacha20-ietf-poly1305", p
    assert p["password"] == "oZIoA69Q8yhcQV8ka3Pa3A", p


def test_ss_percent_encoded_base64_userinfo_keeps_the_exact_password():
    """اول percent-decode، بعد base64 — وگرنه گذرواژه مثله می‌شد (۲۰ نودِ زنده)."""
    pw = "https://t.me/WangCai2\U0001F1E8\U0001F1F3"
    ui = urllib.parse.quote(base64.b64encode(f"none:{pw}".encode()).decode().rstrip("="), safe="")
    p = converters.parse_proxy(f"ss://{ui}@112.163.229.82:10909#KR")
    assert p and p["password"] == pw, (p or {}).get("password")
    p2 = converters.parse_proxy("ss://YWVzLTI1Ni1nY206M2VPRmVOc3NkZTdQWVlNdg%3D%3D@84.247.155.196:80#FR")
    assert p2 and p2["password"] == "3eOFeNssde7PYYMv", (p2 or {}).get("password")


def test_ss_plugin_reaches_clash_and_singbox_instead_of_being_dropped():
    """نودِ `v2ray-plugin` بی‌افزونه «معتبر به‌نظر می‌رسد ولی هرگز وصل نمی‌شود»."""
    line = ("ss://bm9uZTo1OWZjNWY4Yy01Njk3LTRlYjgtYWNmMi04YWUzNjNmMjAzYTI=@132.145.91.181:8443"
            "?plugin=v2ray-plugin%3Bmode%3Dwebsocket%3Bpath%3D%2Fp%2F%3Fed%5C%3D2560"
            "%3Bhost%3Dexample.pages.dev%3Btls#KR")
    clash = yaml.safe_load(converters.build_clash_yaml([line]))["proxies"]
    assert len(clash) == 1 and clash[0]["plugin"] == "v2ray-plugin", clash
    assert clash[0]["plugin-opts"] == {"mode": "websocket", "host": "example.pages.dev",
                                       "path": "/p/?ed=2560", "tls": True}, clash[0]
    sb = [o for o in json.loads(converters.build_singbox_json([line]))["outbounds"]
          if o.get("type") == "shadowsocks"]
    assert len(sb) == 1 and sb[0]["plugin"] == "v2ray-plugin", sb
    assert sb[0]["plugin_opts"] == "mode=websocket;host=example.pages.dev;path=/p/?ed\\=2560;tls", sb[0]


def test_ss_plugin_that_no_client_can_run_drops_the_node():
    """kcptun (sing-box: plugin not found) و حالت‌های نامعتبر نباید بیان شوند."""
    for q in ("plugin=kcptun%3Bkey%3Dx", "plugin=v2ray-plugin%3Bmode%3Dquic",
              "plugin=obfs-local%3Bobfs%3Dgrpc"):
        assert converters.parse_proxy(f"ss://{_mc_b64('aes-128-gcm:x')}@1.2.3.4:443/?{q}#t") is None, q
    # افزونه بدونِ `;` (فقط نام) را mihomo نادیده می‌گیرد؛ این‌جا هم.
    p = converters.parse_proxy(f"ss://{_mc_b64('aes-128-gcm:x')}@1.2.3.4:443/?plugin=v2ray-plugin#t")
    assert p and "plugin" not in p, p


# ══════════════════════════════════════════════════════════════════════════════
# auto-disable — دو آینهٔ کامل نباید در یک دور با هم خاموش شوند
# ══════════════════════════════════════════════════════════════════════════════

def test_auto_disable_never_switches_off_every_copy_of_mirrored_content():
    """بازتولیدِ دقیقِ نقص: دو آینهٔ ۲۰۰ کانفیگی، هر دو «یکتای صفر»، هر دو در دورِ
    دهم با هم غیرفعال می‌شدند و آن ۲۰۰ کانفیگ از خروجی پاک می‌شد. حالا یکی
    می‌ماند، و چون پس از آن صاحبِ محتوای یکتا است، **هرگز** خاموش نمی‌شود.
    """
    d = _tmpdir(prefix="mirror_")
    path = os.path.join(d, "state.json")
    mirror = [f"vless://{_MC_UUID}@198.51.100.{i}:443?security=tls#m" for i in range(200)]
    urls = [f"https://example.com/s{i}.txt" for i in range(8)] + \
           ["https://example.com/A.txt", "https://example.com/B.txt"]
    st = state.empty_state()
    for _ in range(state.MIN_ROUNDS + 6):
        per = {u: [f"trojan://p@203.0.113.{j}:{1000 + k}#y" for k in range(5)]
               for j, u in enumerate(urls[:8])}
        per["https://example.com/A.txt"] = list(mirror)
        per["https://example.com/B.txt"] = list(mirror)
        st = aggregate.advance_memory(st, per, urls, path)
    off = state.disabled_urls(st)
    assert len(off) == 1 and off[0] in urls[8:], off
    # و فراخوانِ قدیمی (بدونِ keys_by_url) بایت‌به‌بایت رفتارِ پیشین را دارد:
    legacy = state.disable_candidates(st, {u: 0 for u in urls}, 1)
    assert isinstance(legacy, dict)


# ============================================================================
# بارگذاریِ واقعیِ اشتراک‌های متنی در mihomo (validate.check_subscriptions)
# ============================================================================
#
# سطرِ لاگ زیر **کپیِ بایت‌به‌بایتِ** خروجیِ mihomo v1.19.29 است (باینریِ
# pin‌شدهٔ CI) برای یک provider با یک سطرِ ss با روشِ chacha20-poly1305 —
# نه نوشتهٔ دست. اگر قالبِ لاگ در نسخه‌ای عوض شود، این تست باید عوض شود.
_SUB_REAL_LOG = (
    'time="2026-10-16T00:19:37.782965304+03:30" level=error msg="initial proxy '
    'provider p000 error: proxy 0 error: ss 1.2.3.4:8446 cipher: '
    'chacha20-poly1305 initialize error: unknown method: chacha20-poly1305"\n'
    'time="2026-10-16T00:19:37.784825813+03:30" level=info msg="Start initial '
    'provider zz_load_sentinel"\n')


def test_subscription_error_parser_reads_the_real_mihomo_log_line():
    errs = validate._parse_provider_errors(_SUB_REAL_LOG)
    assert set(errs) == {"p000"}, errs
    assert errs["p000"].startswith("proxy 0 error: ss 1.2.3.4:8446"), errs
    assert errs["p000"].endswith("unknown method: chacha20-poly1305"), (
        f"گیومهٔ پایانی نباید در متن بماند: {errs['p000']!r}")
    # نگهبانِ «تمام شد» همان رشته‌ای است که در لاگِ واقعی آمده.
    assert f"Start initial provider {validate._SENTINEL}" in _SUB_REAL_LOG
    # سطرِ info/خطای rule-provider نباید خطای proxy-provider شمرده شود.
    assert validate._parse_provider_errors(
        'level=error msg="initial rule provider zz error: x"\n') == {}


def test_subscription_relevance_reads_plain_and_base64_like_mihomo():
    plain = ("#profile-title: x\n# comment\nvless://u@1.2.3.4:443#a\n"
             "SS://YWVzLTEyOC1nY206cA@1.2.3.4:1#b\nhapp://crypt5/zz\n")
    assert validate._mihomo_relevant_lines(plain.encode()) == 2, \
        "طرح‌ها باید بی‌حساس به حروف شمرده شوند (mihomo: strings.ToLower)"
    b64 = base64.b64encode(plain.encode())
    assert validate._mihomo_relevant_lines(b64) == 2, \
        "فایلِ _base64 باید مثلِ DecodeBase64ِ mihomo باز شود"
    # base64ِ بی‌padding و شکسته در چند سطر — mihomo هر دو را می‌پذیرد.
    raw = base64.b64encode(plain.encode()).rstrip(b"=")
    assert validate._mihomo_relevant_lines(raw[:40] + b"\n" + raw[40:]) == 2
    only_happ = b"#profile-title: x\nhapp://crypt5/abc\nslipnet-enc://zz\n"
    assert validate._mihomo_relevant_lines(only_happ) == 0
    assert validate._mihomo_relevant_lines(base64.b64encode(only_happ)) == 0
    assert validate._mihomo_relevant_lines(b"") == 0
    assert validate._mihomo_relevant_lines(b"\xff\xfe\x00garbage") == 0


def test_subscription_verdicts_never_report_zero_proxies_as_pass():
    c = validate._classify_subscription
    assert c(10, 10, None)["status"] == "pass"
    r = c(12103, 0, "proxy 595 error: …")
    assert r["status"] == "fail" and r["detail"].startswith("proxy 595"), r
    r = c(5, 0, None)
    assert r["status"] == "fail", f"صفر پروکسی بی‌خطا هم شکست است: {r}"
    # فایلی که mihomo اصلاً طرحش را نمی‌شناسد خراب نیست، نامربوط است —
    # حتی اگر mihomo رویش خطا بدهد (protocols/happ.txt در خروجیِ زنده).
    r = c(0, 0, "yaml: unmarshal errors")
    assert r["status"] == "n/a" and "yaml" in r["detail"], r
    assert c(0, 0, None)["status"] == "n/a"
    # یک خطا حتی با پروکسی‌های بارگذاری‌شده (نباید رخ دهد) باز هم fail است.
    assert c(3, 3, "boom")["status"] == "fail"


def test_subscription_file_list_covers_every_published_text_subscription():
    root = _tmpdir(prefix="sub_list_")
    for rel in ("all/configs.txt", "all/configs_base64.txt", "light/configs.txt",
                "verified/configs.txt", "protocols/vless.txt",
                "protocols/vless_base64.txt", "Countries/Germany.txt",
                "top100.txt", "all/clash.yaml", "Countries/index.json"):
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "w", encoding="utf-8") as fh:
            fh.write("x\n")
    got = validate._subscription_files(root, ["all", "heavy", "light", "verified"])
    assert got == sorted(got) and len(got) == len(set(got)), got
    assert got == ["Countries/Germany.txt", "all/configs.txt",
                   "all/configs_base64.txt", "light/configs.txt",
                   "protocols/vless.txt", "protocols/vless_base64.txt",
                   "top100.txt", "verified/configs.txt"], got


def test_subscription_check_without_binary_is_skipped_and_never_raises():
    root = _tmpdir(prefix="sub_nobin_")
    r = validate.check_subscriptions(root, None)
    assert r["status"] == "skipped", r
    # باینریِ ناموجود/غیرقابل‌اجرا: هرگز استثنا، همیشه fail با توضیح.
    os.makedirs(os.path.join(root, "all"))
    with open(os.path.join(root, "all", "configs.txt"), "w") as fh:
        fh.write("vless://u@1.2.3.4:443#a\n")
    with _F3PrivateTemp() as box:
        r = validate.check_subscriptions(root, "/definitely/not/mihomo_zz")
        left = box.leftovers("mh_sub_*")
    assert r["status"] == "fail" and "FileNotFoundError" in r["detail"], r
    assert not left, f"پوشهٔ کاریِ موقت باید در مسیرِ خطا هم پاک شود: {left}"


def test_subscription_result_never_changes_the_existing_gate_verdict():
    """
    `subscriptions` عمداً بیرونِ `summary`/`ok` است: حکمِ دروازهٔ قبلی برای
    `--strict` باید بیت‌به‌بیت همان بماند و بستنِ انتشار فقط با
    `--strict-subscriptions`. هر دو جهت سنجیده می‌شود، از جمله کدِ خروجِ
    واقعیِ `main()` که CI به آن تکیه دارد.
    """
    root = _tmpdir(prefix="sub_gate_")
    _f5_healthy_tree(root)
    orig = validate.check_subscriptions
    argv = sys.argv
    try:
        validate.check_subscriptions = lambda *a, **k: {
            "status": "fail", "files": {"all/configs.txt": {
                "lines": 3, "loaded": 0, "status": "fail", "detail": "boom"}},
            "failed": ["all/configs.txt"], "detail": "1 of 1"}
        rep = validate.validate_outputs(root)
        assert rep["ok"] is True and rep["subscriptions"]["status"] == "fail", rep
        assert "fail" not in rep["offending"], rep["offending"]
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            sys.argv = ["validate.py", "--out", root, "--strict"]
            rc_default = validate.main()
            sys.argv = ["validate.py", "--out", root, "--strict",
                        "--strict-subscriptions"]
            rc_strict = validate.main()
        assert rc_default == 0, "پیش‌فرض فقط هشدار است، نه بستنِ انتشار"
        assert rc_strict == 1, "--strict-subscriptions باید انتشار را ببندد"
        validate.check_subscriptions = lambda *a, **k: {
            "status": "pass", "files": {}, "failed": [], "detail": "ok"}
        with contextlib.redirect_stdout(io.StringIO()):
            assert validate.main() == 0
    finally:
        validate.check_subscriptions = orig
        sys.argv = argv


def test_subscription_check_with_the_real_mihomo_binary():
    """
    سرتاسری با **باینریِ واقعی** — فقط وقتی `MIHOMO_BIN` صریحاً داده شود
    (عمداً نه از PATH: تست‌های F-5 به نبودِ باینری در PATH تکیه دارند).
    بی‌آن، این تست هیچ ادعایی نمی‌کند و فقط برمی‌گردد.
    """
    binary = os.environ.get("MIHOMO_BIN", "")
    if not binary:
        return
    root = _tmpdir(prefix="sub_real_")
    good = "trojan://p@1.2.3.4:443?security=tls&sni=a.com#ok\n"
    bad = "ss://" + base64.b64encode(b"chacha20-poly1305:pw").decode() + "@1.2.3.4:8446#bad\n"
    files = {"all/configs.txt": good + bad, "heavy/configs.txt": good,
             "light/configs.txt": good * 1,
             "light/configs_base64.txt": base64.b64encode((good + bad).encode()).decode(),
             "protocols/happ.txt": "#profile-title: x\nhapp://crypt5/zz\n"}
    for rel, body in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "w", encoding="utf-8") as fh:
            fh.write(body)
    r = validate.check_subscriptions(root, binary,
                                     categories=["all", "heavy", "light"])
    st = {k: v["status"] for k, v in r["files"].items()}
    assert st == {"all/configs.txt": "fail", "heavy/configs.txt": "pass",
                  "light/configs.txt": "pass", "light/configs_base64.txt": "fail",
                  "protocols/happ.txt": "n/a"}, r
    assert "chacha20-poly1305" in r["files"]["all/configs.txt"]["detail"], r
    assert r["files"]["heavy/configs.txt"]["loaded"] == 1, r
    assert r["status"] == "fail" and r["failed"] == [
        "all/configs.txt", "light/configs_base64.txt"], r


# ══════════════════════════════════════════════════════════════════════════════
# فاز VC — cacheِ آرشیوهای اعتبارسنج (sing-box / mihomo) — ۲۰۲۶-۱۱-۰۸
# ══════════════════════════════════════════════════════════════════════════════
# اجرای 42469466498 و شش اجرای دیگرِ همان روز در گامِ «🧰 Install sing-box &
# mihomo» شکستند؛ لاگِ شش‌تایشان شش بار `curl: (22) … error: 504` دارد و
# هفتمی یک تلاشِ ۱۲۰ ثانیه‌ای. در کلِ تاریخِ ورک‌فلو این گام ۱۵ بار و هر بار
# در دانلود شکسته است. راه‌حل: دانلود از مسیرِ هر اجرا بیرون برود (cache)،
# بی‌آنکه تأییدِ sha256 در هیچ مسیری حذف شود.
#
# آزمون‌های رفتاریِ زیر **همان بدنهٔ `run:`ِ ورک‌فلو** را با bash اجرا
# می‌کنند و فقط curl جعلی است (آرشیوهای ساختگی با چیدمانِ واقعیِ انتشارها)،
# پس هر تغییری در منطقِ گام — نه فقط در متنش — این‌جا دیده می‌شود.

_VC_PATH = ".cache/validators"
_VC_RUN_SUFFIX = "${{ github.run_id }}-${{ github.run_attempt }}"

#: curlِ جعلی: هر فراخوانی را ثبت می‌کند و به‌جای شبکه از پوشهٔ assets سرو
#: می‌کند. `hang` با `exec` می‌خوابد تا `timeout` خودِ همان فرآیند را بکشد و
#: فرزندِ یتیمی لوله‌های خروجی را باز نگه ندارد.
_VC_FAKE_CURL = r'''#!/usr/bin/env bash
printf '%s\n' "$*" >> "$VC_CURL_LOG"
out=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift 2; continue ;;
    https://*) url="$1" ;;
  esac
  shift
done
case "${VC_CURL_MODE:-serve}" in
  fail)   echo "curl: (22) The requested URL returned error: 504" >&2; exit 22 ;;
  tamper) printf 'not the release asset' > "$out"; exit 0 ;;
  hang)   exec sleep 30 ;;
esac
cp "$VC_ASSETS/${url##*/}" "$out"
'''


def _vc_steps() -> tuple:
    """(steps, restore, install, save) — سه گامِ اعتبارسنج، از YAMLِ پارس‌شده.

    گامِ نصب با کلیدِ env‌اش پیدا می‌شود، نه با نام: نامِ گامِ restore هم
    می‌توانست «sing-box» داشته باشد و آزمونِ P3 (که با نام می‌گردد) را به گامِ
    اشتباه بفرستد؛ به همین دلیل نامِ گام‌های cache عمداً «validator» است.
    """
    doc = yaml.safe_load(_workflow_text())
    steps = doc["jobs"]["aggregate"]["steps"]
    install = [i for i, s in enumerate(steps)
               if "SING_BOX_TGZ_SHA256" in (s.get("env") or {})]
    assert len(install) == 1, f"باید دقیقاً یک گامِ نصبِ sing-box/mihomo باشد: {install}"
    caches = [i for i, s in enumerate(steps)
              if str(s.get("uses", "")).split("@", 1)[0].startswith("actions/cache")
              and _VC_PATH in str((s.get("with") or {}).get("path", ""))]
    kinds = {i: str(steps[i]["uses"]).split("@", 1)[0] for i in caches}
    restore = [i for i, k in kinds.items() if k == "actions/cache/restore"]
    save = [i for i, k in kinds.items() if k == "actions/cache/save"]
    assert len(caches) == 2 and len(restore) == 1 and len(save) == 1, (
        f"برای {_VC_PATH} دقیقاً یک restore و یک save لازم است؛ یافته‌ها: "
        f"{sorted(kinds.values())}")
    return steps, restore[0], install[0], save[0]


def _vc_key_problems(prefix: str, env: dict) -> list:
    """کدام pinِ گامِ نصب در پیشوندِ کلید نیامده؟ لیستِ خالی یعنی سالم."""
    return [k for k in ("SING_BOX_VERSION", "SING_BOX_TGZ_SHA256",
                        "MIHOMO_VERSION", "MIHOMO_GZ_SHA256")
            if str(env.get(k, "\0")) not in prefix]


def _vc_fixture(root: str) -> tuple:
    """آرشیوهای ساختگی با نام و چیدمانِ واقعیِ انتشارها → (envِ گام، پوشهٔ assets).

    envِ واقعیِ گام خوانده می‌شود (نسخه‌ها و FETCH_BUDGET_SECONDS)؛ فقط چهار
    sha256 با مقدارِ فایل‌های ساختگی جایگزین می‌شوند.
    """
    import gzip
    import hashlib
    import io
    import tarfile

    def sha(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    steps, _, i, _ = _vc_steps()
    env = {k: str(v) for k, v in steps[i]["env"].items()}
    sbv, mhv = env["SING_BOX_VERSION"], env["MIHOMO_VERSION"]
    assets = os.path.join(root, "assets")
    os.makedirs(assets)
    sb_bin = f"#!/bin/sh\necho 'sing-box version {sbv}'\n".encode()
    mh_bin = f"#!/bin/sh\necho 'Mihomo Meta {mhv}'\n".encode()
    tgz = os.path.join(assets, f"sing-box-{sbv}-linux-amd64.tar.gz")
    with tarfile.open(tgz, "w:gz") as tf:
        info = tarfile.TarInfo(f"sing-box-{sbv}-linux-amd64/sing-box")
        info.size, info.mode = len(sb_bin), 0o755
        tf.addfile(info, io.BytesIO(sb_bin))
    gz = os.path.join(assets, f"mihomo-linux-amd64-{mhv}.gz")
    with gzip.open(gz, "wb") as fh:
        fh.write(mh_bin)
    with open(tgz, "rb") as fh:
        tgz_sha = sha(fh.read())
    with open(gz, "rb") as fh:
        gz_sha = sha(fh.read())
    env.update(SING_BOX_TGZ_SHA256=tgz_sha, MIHOMO_GZ_SHA256=gz_sha,
               SING_BOX_BIN_SHA256=sha(sb_bin), MIHOMO_BIN_SHA256=sha(mh_bin))
    return env, assets


def _vc_urls(env: dict) -> list:
    sbv, mhv = env["SING_BOX_VERSION"], env["MIHOMO_VERSION"]
    return [f"https://github.com/SagerNet/sing-box/releases/download/v{sbv}/"
            f"sing-box-{sbv}-linux-amd64.tar.gz",
            f"https://github.com/MetaCubeX/mihomo/releases/download/{mhv}/"
            f"mihomo-linux-amd64-{mhv}.gz"]


def _vc_run(root: str, env_step: dict, assets: str, mode: str = "serve",
            **override: str) -> dict:
    """بدنهٔ واقعیِ `run:`ِ گامِ نصب را با bash اجرا کن.

    workspace، HOME و TMPDIR همه زیرِ `root` اند، پس فراخوانیِ دوم روی همان
    `root` همان چیزی را می‌بیند که restoreِ cache در CI می‌گذارد: پوشهٔ
    `.cache/validators`ِ اجرای قبل.
    """
    import subprocess

    steps, _, i, _ = _vc_steps()
    fakebin, ws, home, tmp = (os.path.join(root, d) for d in ("bin", "ws", "home", "tmp"))
    for d in (fakebin, ws, home, tmp):
        os.makedirs(d, exist_ok=True)
    curl = os.path.join(fakebin, "curl")
    with open(curl, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_VC_FAKE_CURL)
    os.chmod(curl, 0o755)
    log, out = os.path.join(root, "curl.log"), os.path.join(root, "github_output")
    with open(log, "a", encoding="utf-8"):
        pass
    with open(log, encoding="utf-8") as fh:
        before = len(fh.read().splitlines())
    with open(out, "w", encoding="utf-8"):
        pass
    env = dict(os.environ)
    env.update(env_step)
    env.update({k: str(v) for k, v in override.items()})
    env.update(HOME=home, TMPDIR=tmp, PATH=fakebin + os.pathsep + env.get("PATH", ""),
               GITHUB_OUTPUT=out, GITHUB_PATH=os.path.join(root, "github_path"),
               VC_CURL_LOG=log, VC_ASSETS=assets, VC_CURL_MODE=mode)
    p = subprocess.run(["bash", "-e", "-c", steps[i]["run"]], cwd=ws, env=env,
                       capture_output=True, text=True, timeout=90)
    with open(log, encoding="utf-8") as fh:
        calls = fh.read().splitlines()[before:]
    with open(out, encoding="utf-8") as fh:
        outputs = fh.read()
    cache = os.path.join(ws, _VC_PATH)
    return {"rc": p.returncode, "log": p.stdout + p.stderr, "calls": calls,
            "outputs": outputs, "cache": cache,
            "files": sorted(os.listdir(cache)) if os.path.isdir(cache) else [],
            "bin": os.path.join(home, ".local", "bin")}


def _vc_sha_of(path: str) -> str:
    import hashlib
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def test_zzz_vc_validator_archives_are_cached_under_a_key_that_carries_every_pin():
    """کلیدِ cache باید با هر pin عوض شود و restore/save دقیقاً یک کلید بسازند.

    اگر کلید نسخه یا sha256ِ یکی از آرشیوها را نداشته باشد، بالا بردنِ pin
    آرشیوِ قدیمی را از cache برمی‌گرداند، گامِ نصب هر بار آن را دور می‌ریزد و
    دوباره دانلود می‌کند — یعنی همان وابستگیِ هر‌اجرا به GitHub که این فاز حذف
    کرد، این بار بی‌صدا.
    """
    steps, r, i, s = _vc_steps()
    restore, install, save = steps[r], steps[i], steps[s]
    env = install["env"]

    # ① ترتیب: بازیابی پیش از نصب، ذخیره پس از آن.
    assert r < i < s, f"ترتیب باید restore({r}) < install({i}) < save({s}) باشد"
    # ② هر دو زیرِ دروازهٔ تازگی‌اند، مثلِ بقیهٔ گام‌های سنگین.
    for st in (restore, save):
        assert "steps.gate.outputs.should_run == 'true'" in str(st.get("if", "")), st.get("name")

    rkey, skey = str(restore["with"]["key"]), str(save["with"]["key"])
    assert rkey == skey, f"کلیدِ restore و save باید یکی باشد:\n{rkey}\n{skey}"
    # ③ کلید در هر اجرا یکتاست (ورودیِ خراب با ذخیرهٔ بعدی کنار می‌رود) و
    #    restore-keys دقیقاً پیشوندِ آن است.
    assert rkey.endswith(_VC_RUN_SUFFIX), f"کلید باید با {_VC_RUN_SUFFIX} تمام شود: {rkey}"
    prefix = rkey[: -len(_VC_RUN_SUFFIX)]
    rkeys = [k.strip() for k in str(restore["with"].get("restore-keys", "")).splitlines()
             if k.strip()]
    assert rkeys == [prefix], f"restore-keys باید دقیقاً پیشوندِ کلید باشد: {rkeys!r}"
    assert prefix.endswith("-"), "پیشوند باید با «-» تمام شود"

    # ④ پیشوند همهٔ pinها را دارد — و خودِ سنجه می‌تواند سرخ شود.
    assert not _vc_key_problems(prefix, env), _vc_key_problems(prefix, env)
    mutated = prefix.replace(str(env["MIHOMO_GZ_SHA256"]), "0" * 64)
    assert _vc_key_problems(mutated, env) == ["MIHOMO_GZ_SHA256"], "سنجهٔ کلید جهش را نگرفت"

    # ⑤ قاعدهٔ خودِ اکشن (`checkKey` در bundleِ v6.1.0): ≤۵۱۲ نویسه و بی‌ویرگول.
    #    کلیدِ نامعتبر تنها خطایی است که گامِ cache را می‌کشد.
    realistic = rkey.replace(_VC_RUN_SUFFIX, "99999999999-99")
    assert len(realistic) <= 512 and "," not in realistic, len(realistic)

    # ⑥ ذخیره فقط پس از دانلودِ همین اجرا، و بدونِ تابعِ وضعیت (یعنی ضمناً
    #    `success()`): آرشیوِ تأییدنشده هرگز cache نمی‌شود.
    cond = str(save.get("if", ""))
    assert f"steps.{install.get('id')}.outputs.downloaded == 'true'" in cond, cond
    assert not re.search(r"\b(always|failure|cancelled)\s*\(", cond), cond
    assert "downloaded=" in install["run"] and "GITHUB_OUTPUT" in install["run"]
    assert _VC_PATH in install["run"], "گامِ نصب باید از همان مسیرِ cache بخواند"

    # ⑦ بازیابیِ معلق و کلِ گام هر دو کرانمندند.
    assert str((restore.get("env") or {}).get("SEGMENT_DOWNLOAD_TIMEOUT_MINS", "")).isdigit()
    budget = int(env["FETCH_BUDGET_SECONDS"])
    assert 0 < budget <= 300, budget
    assert int(install["timeout-minutes"]) * 60 > budget, "سقفِ گام باید از بودجهٔ دانلود بزرگ‌تر باشد"


def test_zzz_vc_cold_cache_downloads_each_pinned_archive_once_and_keeps_both():
    """cacheِ خالی: هر آرشیو یک بار از همان URLِ pinشده، و هر دو در cache بمانند.

    دامی که این آزمون می‌بندد: نسخهٔ پیشین `gunzip -f` داشت که آرشیوِ mihomo را
    پاک می‌کرد؛ با cache یعنی ورودی‌ای بی‌mihomo و دانلودِ همیشگیِ آن.
    """
    import tempfile

    with tempfile.TemporaryDirectory(prefix="vc_") as root:
        env, assets = _vc_fixture(root)
        r = _vc_run(root, env, assets)
        assert r["rc"] == 0, r["log"]
        urls = [next(t for t in c.split() if t.startswith("https://")) for c in r["calls"]]
        assert urls == _vc_urls(env), urls
        assert "downloaded=true" in r["outputs"], r["outputs"]
        want = dict(zip((u.rsplit("/", 1)[1] for u in _vc_urls(env)),
                        (env["SING_BOX_TGZ_SHA256"], env["MIHOMO_GZ_SHA256"])))
        assert r["files"] == sorted(want), f"هر دو آرشیو باید در cache بمانند: {r['files']}"
        for name, digest in want.items():
            assert _vc_sha_of(os.path.join(r["cache"], name)) == digest, name
        for tool in ("sing-box", "mihomo"):
            assert os.access(os.path.join(r["bin"], tool), os.X_OK), tool


def test_zzz_vc_warm_cache_installs_with_the_network_down():
    """ریشهٔ 42469466498: با cacheِ گرم، شبکهٔ مرده (504) گام را نمی‌شکند.

    اجرای دوم روی همان workspace با curlی اجرا می‌شود که همیشه کدِ ۲۲ می‌دهد؛
    گام باید سبز شود، **هیچ** درخواستی نفرستد و `downloaded=false` بنویسد تا
    گامِ ذخیره بی‌دلیل اجرا نشود.
    """
    import tempfile

    with tempfile.TemporaryDirectory(prefix="vc_") as root:
        env, assets = _vc_fixture(root)
        assert _vc_run(root, env, assets)["rc"] == 0
        r = _vc_run(root, env, assets, mode="fail")
        assert r["rc"] == 0, r["log"]
        assert r["calls"] == [], f"با cacheِ گرم نباید هیچ دانلودی رخ دهد: {r['calls']}"
        assert "downloaded=false" in r["outputs"], r["outputs"]
        assert r["log"].count("restored from cache") == 2, r["log"]
        # تأیید روی cache هم حذف نشده است: هر چهار sha256 سنجیده شده‌اند.
        assert r["log"].count("sha256 verified") == 4, r["log"]


def test_zzz_vc_a_corrupt_cached_archive_is_replaced_and_marked_for_saving():
    """ورودیِ خرابِ cache کشنده نیست: هشدار، یک دانلود، و `downloaded=true`.

    `downloaded=true` همان چیزی است که گامِ ذخیره را روشن می‌کند؛ چون کلید در
    هر اجرا یکتاست، ورودیِ سالم کنارِ ورودیِ خراب می‌نشیند و restore-keys از
    اجرای بعد تازه‌ترین را برمی‌دارد — یعنی cache خودش را درمان می‌کند.
    """
    import tempfile

    with tempfile.TemporaryDirectory(prefix="vc_") as root:
        env, assets = _vc_fixture(root)
        first = _vc_run(root, env, assets)
        sb_name = _vc_urls(env)[0].rsplit("/", 1)[1]
        with open(os.path.join(first["cache"], sb_name), "wb") as fh:
            fh.write(b"corrupted in the cache")
        r = _vc_run(root, env, assets)
        assert r["rc"] == 0, r["log"]
        assert len(r["calls"]) == 1 and _vc_urls(env)[0] in r["calls"][0], r["calls"]
        assert "::warning::sing-box archive in the cache does not match the pin" in r["log"]
        assert "downloaded=true" in r["outputs"], r["outputs"]
        assert _vc_sha_of(os.path.join(r["cache"], sb_name)) == env["SING_BOX_TGZ_SHA256"]


def test_zzz_vc_a_failed_download_on_a_cold_cache_still_fails_closed():
    """بدونِ cache و بدونِ شبکه، گام باید مثلِ قبل بشکند — و چیزی جا نگذارد.

    اعتبارسنجی بدونِ این دو باینری معنا ندارد، پس fail-closed درست است. ولی
    نباید فایلِ نیمه‌ای زیرِ نامِ نهایی بماند و نباید `downloaded` نوشته شود.
    """
    import tempfile

    with tempfile.TemporaryDirectory(prefix="vc_") as root:
        env, assets = _vc_fixture(root)
        r = _vc_run(root, env, assets, mode="fail")
        assert r["rc"] == 22, (r["rc"], r["log"])
        assert "::error::sing-box archive: download failed (exit 22" in r["log"], r["log"]
        assert r["files"] == [], f"هیچ فایلی (حتی .part) نباید بماند: {r['files']}"
        assert "downloaded=" not in r["outputs"], r["outputs"]
        assert not os.path.exists(os.path.join(r["bin"], "sing-box"))


def test_zzz_vc_a_tampered_download_is_rejected_and_never_reaches_the_cache():
    """دانلودِ دست‌کاری‌شده با کدِ ۱ رد می‌شود و از cache بیرون می‌ماند."""
    import tempfile

    with tempfile.TemporaryDirectory(prefix="vc_") as root:
        env, assets = _vc_fixture(root)
        r = _vc_run(root, env, assets, mode="tamper")
        assert r["rc"] == 1, (r["rc"], r["log"])
        assert "sing-box archive checksum mismatch" in r["log"], r["log"]
        assert r["files"] == [], r["files"]
        assert "downloaded=" not in r["outputs"], r["outputs"]


def test_zzz_vc_binary_digests_are_enforced_even_on_a_cache_hit():
    """cache تنها آرشیو را می‌آورد؛ sha256ِ باینریِ استخراج‌شده همچنان کشنده است."""
    import tempfile

    with tempfile.TemporaryDirectory(prefix="vc_") as root:
        env, assets = _vc_fixture(root)
        assert _vc_run(root, env, assets)["rc"] == 0
        r = _vc_run(root, dict(env, MIHOMO_BIN_SHA256="0" * 64), assets, mode="fail")
        assert r["rc"] == 1, (r["rc"], r["log"])
        assert "mihomo binary checksum mismatch" in r["log"], r["log"]
        assert r["calls"] == [], r["calls"]


def test_zzz_vc_a_hung_download_is_cut_at_the_budget():
    """دانلودِ معلق در `FETCH_BUDGET_SECONDS` بسته می‌شود (کدِ ۱۲۴ از `timeout`).

    curl به‌تنهایی این تضمین را نمی‌دهد: روی سرورِ ساختگی با
    `--retry-max-time 40` آخرین تلاش در ثانیهٔ ۶۳ رخ داد، چون پیش از آخرین
    وقفه فقط زمانِ گذشته سنجیده می‌شود.
    """
    import tempfile
    import time

    with tempfile.TemporaryDirectory(prefix="vc_") as root:
        env, assets = _vc_fixture(root)
        t0 = time.monotonic()
        r = _vc_run(root, env, assets, mode="hang", FETCH_BUDGET_SECONDS="2")
        took = time.monotonic() - t0
        assert r["rc"] == 124, (r["rc"], r["log"])
        assert took < 20, f"بودجهٔ ۲ ثانیه‌ای {took:.1f} ثانیه طول کشید"
        assert "124 = budget" in r["log"], r["log"]
        assert r["files"] == [], r["files"]


def test_zzz_vc_downloads_use_the_measured_retry_policy():
    """هر فراخوانیِ curl همان سیاستِ سنجیده‌شده را دارد.

    • بی `--retry-delay`: فاصلهٔ ثابتِ ۲ ثانیه شش تلاش را در ده ثانیه تمام
      می‌کرد (عینِ لاگِ 42469466498، روی سرورِ ساختگی بازتولید شد).
    • `--max-time` ≤ ۱۸۰ ولی کم‌تر از آن نه وقتی بودجه هست: یک تلاشِ موفق در
      42475970459 ۱۱۳ ثانیه طول کشید.
    • `--retry-max-time` ≤ بودجه، و `--retry-all-errors` برای 5xx و reset.
    """
    import tempfile

    with tempfile.TemporaryDirectory(prefix="vc_") as root:
        env, assets = _vc_fixture(root)
        r = _vc_run(root, env, assets)
        assert r["rc"] == 0 and len(r["calls"]) == 2, (r["rc"], r["calls"])
        budget = int(env["FETCH_BUDGET_SECONDS"])
        for call in r["calls"]:
            toks = call.split()
            assert "--retry-delay" not in toks, call
            assert "--retry-all-errors" in toks and "--connect-timeout" in toks, call
            mt = int(toks[toks.index("--max-time") + 1])
            rmt = int(toks[toks.index("--retry-max-time") + 1])
            assert min(budget - 5, 180) <= mt <= 180, call
            assert 0 < rmt <= budget, call



# ══════════════════════════════════════════════════════════════════════════════
# Google Ready — `googleready.py` (لایهٔ پس از آبشار)
# ══════════════════════════════════════════════════════════════════════════════
# هر آزمونِ زیر به یک سنجشِ زنده (۲۰۲۶-۱۱-۱۶، ۱٬۱۷۶ کانفیگِ verified، ۳ دور،
# xray-knife 10.1.1) یا به یک خواندنِ سورسِ همان نسخه گره خورده است؛ شرحِ کامل
# در docstringِ `scripts/googleready.py`.

import googleready  # noqa: E402
import lkg  # noqa: E402

#: سطرِ واقعیِ ستونِ `endpoints` که xray-knife 10.1.1 روی همین پنل نوشت
#: (کپیِ عینی از خروجیِ سنجش؛ برچسب‌ها و قالب از خودِ ابزار آمده‌اند).
_GR_REAL_EP = ("cp.cloudflare.com=ok(318ms); gstatic.com=slow(5898ms); "
               "youtube.com=ok(363ms); play.google.com=ok(322ms); "
               "dl.google.com=status404; gemini.google.com=ok(90ms)")
_GR_ALL_OK = ("cp.cloudflare.com=ok(300ms); gstatic.com=ok(310ms); "
              "youtube.com=ok(320ms); play.google.com=ok(330ms); "
              "dl.google.com=ok(340ms); gemini.google.com=ok(90ms)")
_GR_LINKS = (
    "vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443?security=tls"
    "&type=tcp&sni=a.example.com#a",
    "trojan://pw@5.6.7.8:443?security=tls&sni=b.example.com#b",
    "vless://22222222-2222-2222-2222-222222222222@9.9.9.9:443?security=tls"
    "&type=tcp&sni=c.example.com#c",
)


def _gr_ep(**over: str) -> str:
    """یک ستونِ `endpoints` که همه ok است، با بازنویسیِ برخی مقصدها."""
    labels = googleready.LABELS
    parts = []
    for name, _, _ in googleready.PANEL:
        parts.append(f"{labels[name]}={over.get(name, 'ok(300ms)')}")
    return "; ".join(parts)


def _gr_tree(root: str, links=_GR_LINKS) -> None:
    os.makedirs(os.path.join(root, "verified"), exist_ok=True)
    with open(os.path.join(root, "verified", "configs.txt"), "w", encoding="utf-8") as fh:
        fh.write("#profile-title: x\n# @Raydikalx — VERIFIED\n#\n")
        fh.write("\n".join(links) + "\n")
    with open(os.path.join(root, "health.json"), "w", encoding="utf-8") as fh:
        json.dump({"brand": "@Raydikalx", "cascade": {"buckets": {}}}, fh)
    with open(os.path.join(root, "index.json"), "w", encoding="utf-8") as fh:
        json.dump({"primary_base": "https://p/x", "mirror_base": "https://m/x",
                   "categories": {"all": {}, "heavy": {}, "light": {}},
                   "cascade_categories": {"verified": {"unique": 3}}}, fh)


def _gr_ref_ok():
    return {"ok": True, "endpoints": {}}


def _gr_rounds(*per_round):
    """هر آرگومان: dict از لینک→ستونِ endpoints برای یک دور."""
    seq = list(per_round)

    def fn(lines, limit):
        cur = seq.pop(0)
        return {L: {"endpoints": cur[L]} for L in lines if L in cur}
    return fn


#: آغازِ واقعیِ پاسخِ `www.youtube.com/sw.js_data` (کپیِ عینیِ خروجیِ سنجش از
#: سرورِ آلمان؛ IP عمداً با نشانیِ مستندسازیِ RFC 3849 جایگزین شد).
_GR_SW_BODY = (b')]}\'\n\n[["yt.sw.adr",null,[[["de","DE",null,"2001:db8::a",null,'
               b'null,null,null,null,null,null,"Robot","Bot or Crawler"')


def _gr_geo(by_link=None, default="US"):
    """جایگزینِ `geo_fn`: کشورِ هر لینک از `by_link`، وگرنه `default`."""
    by_link = dict(by_link or {})

    def fn(links, deadline_epoch, clock):
        out = {}
        for L in links:
            gl = by_link.get(L, default)
            out[L] = {"gl": gl, "why": "ok" if gl else "fetch_failed", "tries": 1}
        return out
    return fn


def test_zzz_gr_l3_command_line_is_byte_identical_without_test_urls() -> None:
    """افزودنِ پنل نباید حتی یک پرچمِ L3 را عوض کند (L3 دست‌نخورده می‌ماند)."""
    base = realtest.build_argv("in", "out", binary="xk")
    assert base == realtest.build_argv("in", "out", binary="xk", test_urls=None)
    assert base[-2:] == ["-u", realtest.TEST_URL], base
    assert "--test-urls" not in base


def test_zzz_gr_panel_uses_test_urls_and_drops_u() -> None:
    urls = [u for _, u, _ in googleready.PANEL]
    argv = realtest.build_argv("in", "out", binary="xk", test_urls=urls)
    assert "-u" not in argv, argv
    assert argv[argv.index("--test-urls") + 1] == ",".join(urls)
    assert urls[0] == "https://cp.cloudflare.com/generate_204", \
        "the control endpoint must be first"


def test_zzz_gr_bad_test_urls_are_refused_loudly() -> None:
    for bad in ([], [""], ["https://a/x,y"], ["ftp://a/x"]):
        try:
            realtest.build_argv("in", "out", binary="xk", test_urls=bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad!r}")


def test_zzz_gr_labels_match_what_xray_knife_actually_wrote() -> None:
    parsed = googleready.parse_endpoints(_GR_REAL_EP)
    assert set(parsed) == set(googleready.LABELS.values()), parsed
    assert parsed == {"cp.cloudflare.com": "ok", "gstatic.com": "slow",
                      "youtube.com": "ok", "play.google.com": "ok",
                      "dl.google.com": "status404",
                      "gemini.google.com": "ok"}, parsed
    assert googleready.xk_label("https://www.gstatic.com/generate_204") == "gstatic.com"


def test_zzz_gr_unknown_endpoint_token_breaks_loudly() -> None:
    for bad in ("gstatic.com=ok(12)", "gstatic.com=fine", "x"):
        try:
            googleready.parse_endpoints(bad)
        except googleready.UnparsedEndpoints:
            continue
        raise AssertionError(f"silently accepted {bad!r}")
    assert googleready.parse_endpoints("") == {}


def test_zzz_gr_semi_passed_with_every_endpoint_ok_is_still_ok() -> None:
    """دامِ خوانده‌شده از سورس: شکستِ `--rip` وضعیت را `semi-passed` می‌کند."""
    row = {"status": "semi-passed", "reason": "ip_info_failed",
           "endpoints": _GR_ALL_OK}
    v = googleready.judge_row(row)
    assert all(x == "ok" for x in v.values()), v


def test_zzz_gr_missing_or_unparsable_row_is_never_ok() -> None:
    for row in (None, {"endpoints": "garbage"}):
        v = googleready.judge_row(row)
        assert not any(x == "ok" for x in v.values()), (row, v)


def test_zzz_gr_ready_needs_every_service_in_every_round() -> None:
    a, b, c = _GR_LINKS
    r1 = {a: _gr_ep(), b: _gr_ep(), c: _gr_ep()}
    r2 = {a: _gr_ep(), b: _gr_ep(maven="status404"), c: _gr_ep(control="error")}
    rows = [{L: {"endpoints": ep} for L, ep in r.items()} for r in (r1, r2)]
    v = googleready.classify_rounds([a, b, c], rows)
    assert v["ready"] == [a], v
    assert v["fail"] == [b], v
    assert v["unknown"] == [c], "a control failure must never be blamed on Google"
    mv = v["per_service"]["maven"]
    assert (mv["all_ok"], mv["all_fail"], mv["mixed"]) == (1, 0, 1), mv
    assert mv["fail_outcomes"] == {"status404": 1}, mv


def test_zzz_gr_a_control_that_refuses_still_proves_the_connection() -> None:
    """از ۲۰۲۶-۱۲-۲۷ کنترل به بیش از نیمی از سرورهای سالم 403 می‌دهد؛ گوگل خودش جواب داده است."""
    a, b, c = _GR_LINKS
    r1 = {a: _gr_ep(control="status403"), b: _gr_ep(control="status403", play="error"), c: _gr_ep()}
    r2 = {a: _gr_ep(), b: _gr_ep(), c: _gr_ep(control="slow(5898ms)")}
    v = googleready.classify_rounds([a, b, c], [{L: {"endpoints": ep} for L, ep in r.items()} for r in (r1, r2)])
    assert (v["ready"], v["fail"], v["unknown"], v["refused"]) == ([a], [b], [c], [a, b]), v
    for outcome, want in (("ok", True), ("status403", True), ("status503", True), ("status-1", False),
                          ("error", False), ("slow", False), ("missing", False), ("absent", False)):
        assert googleready.reached(outcome) is want, outcome


def test_zzz_gr_the_runner_itself_may_be_refused_by_the_control() -> None:
    """وگرنه روزی که Cloudflare رانر را هم رد کند، هر دو دسته یک‌جا ناپدید می‌شوند."""
    control, page = googleready.CONTROL[1], lambda proxy, url, timeout: _MR_PAGE

    def fetch(code, other=0):
        def fn(url, timeout):
            if url == control:
                if code is None:
                    raise OSError("reset")
                return code, b""
            if other and url.endswith("/robots.txt"):
                return other, b""
            if "maven2" in url:
                return 200, b"<project><artifactId>annotation</artifactId></project>"
            if url == googleready.GEO_URL:
                return 200, _GR_SW_BODY
            return (204, b"") if url.endswith("204") else (200, b"User-agent: *\nDisallow: /app/\n")
        return fn
    for check in (googleready.reference_check, lambda f: metaready.reference_check(f, page)):
        assert check(fetch(204))["ok"] is True and check(fetch(403))["ok"] is True
        assert check(fetch(None))["endpoints"]["control"]["ok"] is False
        assert check(fetch(204, other=403))["ok"] is False, "a service that refuses is still a failure"


def test_zzz_gr_ready_keeps_the_verified_order() -> None:
    links = list(reversed(_GR_LINKS))
    v = googleready.classify_rounds(links, [{L: {"endpoints": _gr_ep()} for L in links}])
    assert v["ready"] == links


def test_zzz_gr_reference_rejects_captive_200_and_wrong_maven_body() -> None:
    good_pom = b"<project><artifactId>annotation</artifactId></project>"
    robots = (b"User-agent: *\nAllow: /app/download\nDisallow: /app/\n"
              b"Disallow: /chat/\n")

    def fetch_factory(table):
        def fetch(url, timeout):
            res = table(url)
            if isinstance(res, Exception):
                raise res
            return res
        return fetch

    def ok_table(url):
        if "maven2" in url:
            return (200, good_pom)
        if url.endswith("/robots.txt"):
            return (200, robots)
        if url == googleready.GEO_URL:
            return (200, _GR_SW_BODY)
        return (204, b"")
    assert googleready.reference_check(fetch_factory(ok_table))["ok"] is True

    def captive(url):
        return (200, b"<html>portal</html>")
    rep = googleready.reference_check(fetch_factory(captive))
    assert rep["ok"] is False and rep["endpoints"]["gstatic"]["ok"] is False

    def bad_body(url):
        return (200, b"<html>hi</html>") if "maven2" in url else ok_table(url)
    rep = googleready.reference_check(fetch_factory(bad_body))
    assert rep["ok"] is False and rep["endpoints"]["maven"]["ok"] is False, rep

    calls = {"n": 0}

    def flaky(url):
        if url == "https://www.youtube.com/generate_204":
            calls["n"] += 1
            if calls["n"] == 1:
                return OSError("reset")
        return ok_table(url)
    assert googleready.reference_check(fetch_factory(flaky))["ok"] is True
    assert calls["n"] == 2, "one transient error must be retried exactly once"


def test_zzz_gr_publish_writes_four_files_and_advertises_them() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="gr_") as root:
        _gr_tree(root)
        a, b, c = _GR_LINKS
        rounds = _gr_rounds({a: _gr_ep(), b: _gr_ep(), c: _gr_ep(youtube="error")},
                            {a: _gr_ep(), b: _gr_ep(), c: _gr_ep()})
        block = googleready.run(root, rounds=2, geo_fn=_gr_geo(), reference=_gr_ref_ok, round_fn=rounds)
        assert block["status"] == "published", block
        assert (block["ready"], block["fail"], block["unknown"]) == (2, 1, 0), block
        gdir = os.path.join(root, "google")
        assert sorted(os.listdir(gdir)) == ["clash.yaml", "configs.txt",
                                            "configs_base64.txt", "singbox.json"]
        assert not os.path.exists(os.path.join(root, "google.tmp"))
        body = open(os.path.join(gdir, "configs.txt"), encoding="utf-8").read()
        assert "GOOGLE READY — 2 configs" in body and a in body and b in body
        assert c not in body
        json.load(open(os.path.join(gdir, "singbox.json"), encoding="utf-8"))
        idx = json.load(open(os.path.join(root, "index.json"), encoding="utf-8"))
        g = idx["cascade_categories"]["google"]
        assert g["unique"] == 2 and g["files"]["configs_txt"] == "https://p/x/google/configs.txt"
        assert idx["cascade_categories"]["verified"] == {"unique": 3}, "must not clobber siblings"
        assert set(idx["categories"]) == {"all", "heavy", "light"}
        h = json.load(open(os.path.join(root, "health.json"), encoding="utf-8"))
        assert h["google"]["status"] == "published" and "cascade" in h


def test_zzz_gr_stale_google_dir_is_removed_when_the_round_cannot_judge() -> None:
    """گامِ انتشار از پوشهٔ کاری (= انتشارِ قبلی) می‌سازد ⇒ حذفِ اولیه حیاتی است."""
    import tempfile
    cases = (
        dict(cascade_outcome="failure"),
        dict(reference=lambda: {"ok": False, "endpoints": {}}),
        dict(round_fn=lambda lines, limit: (_ for _ in ()).throw(
            realtest.XrayKnifeFailed("boom"))),
        dict(round_fn=_gr_rounds({}, {})),     # هیچ سطری ⇒ empty
    )
    for kw in cases:
        with tempfile.TemporaryDirectory(prefix="gr_") as root:
            _gr_tree(root)
            os.makedirs(os.path.join(root, "google"))
            with open(os.path.join(root, "google", "configs.txt"), "w") as fh:
                fh.write("STALE\n")
            idx_path = os.path.join(root, "index.json")
            doc = json.load(open(idx_path, encoding="utf-8"))
            doc["cascade_categories"]["google"] = {"unique": 9}
            json.dump(doc, open(idx_path, "w", encoding="utf-8"))
            kw.setdefault("reference", _gr_ref_ok)
            kw.setdefault("round_fn", _gr_rounds({}, {}))
            block = googleready.run(root, rounds=2, geo_fn=_gr_geo(), **kw)
            assert block["status"] in ("skipped", "failed", "empty"), (kw, block)
            assert not os.path.exists(os.path.join(root, "google")), kw
            idx = json.load(open(idx_path, encoding="utf-8"))
            assert "google" not in idx.get("cascade_categories", {}), (kw, idx)
            h = json.load(open(os.path.join(root, "health.json"), encoding="utf-8"))
            assert h["google"]["status"] == block["status"] and h["google"]["reason"]


def test_zzz_gr_no_round_starts_without_the_time_budget() -> None:
    import tempfile
    calls = []

    def round_fn(lines, limit):
        calls.append(limit)
        return {L: {"endpoints": _gr_ep()} for L in lines}
    with tempfile.TemporaryDirectory(prefix="gr_") as root:
        _gr_tree(root)
        now = 1_000_000.0
        block = googleready.run(root, rounds=2, geo_fn=_gr_geo(), reference=_gr_ref_ok, round_fn=round_fn,
                                deadline_epoch=now + 100, clock=lambda: now)
        assert block["status"] == "skipped" and "time budget" in block["reason"], block
        assert calls == [] and not os.path.exists(os.path.join(root, "google"))
    with tempfile.TemporaryDirectory(prefix="gr_") as root:
        _gr_tree(root)
        block = googleready.run(root, rounds=2, geo_fn=_gr_geo(), reference=_gr_ref_ok, round_fn=round_fn,
                                deadline_epoch=now + 400, clock=lambda: now)
        assert block["status"] == "published", block
        # سقفِ هر دور هرگز از بودجهٔ باقی‌مانده بیشتر نیست
        assert calls and all(c <= 400 - googleready.WRITE_RESERVE_SECONDS for c in calls), calls


def test_zzz_gr_a_converter_crash_leaves_no_half_written_category() -> None:
    """`validate --strict` دستهٔ حاضرِ ناقص را رد می‌کند ⇒ یا هر چهار فایل یا هیچ."""
    import tempfile
    orig = converters.build_singbox_json

    def boom(lines, *a, **k):
        raise RuntimeError("converter crashed")
    converters.build_singbox_json = boom
    try:
        with tempfile.TemporaryDirectory(prefix="gr_") as root:
            _gr_tree(root)
            rounds = _gr_rounds({L: _gr_ep() for L in _GR_LINKS},
                                {L: _gr_ep() for L in _GR_LINKS})
            block = googleready.run(root, rounds=2, geo_fn=_gr_geo(), reference=_gr_ref_ok, round_fn=rounds)
            assert block["status"] == "failed", block
            assert not os.path.exists(os.path.join(root, "google"))
            assert not os.path.exists(os.path.join(root, "google.tmp"))
    finally:
        converters.build_singbox_json = orig


def test_zzz_gr_reads_verified_without_headers_or_shield_lines() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="gr_") as root:
        _gr_tree(root, links=[_GR_LINKS[0], "#", "// x", _GR_LINKS[1], _GR_LINKS[0]])
        got = googleready.read_source_lines(os.path.join(root, "verified", "configs.txt"))
        assert got == [_GR_LINKS[0], _GR_LINKS[1]], got


def test_zzz_gr_end_to_end_through_realtest_with_a_fake_binary() -> None:
    """مسیرِ واقعیِ `default_round` → `realtest` → شیم ⇒ همان پنل و همان تجزیه."""
    a, b = _GR_LINKS[:2]
    csv_text = _l3_csv(
        _l3_row(link=a, status="semi-passed", reason="ip_info_failed",
                success="5", total="5", endpoints=_gr_ep()),
        _l3_row(link=b, status="semi-passed", success="4", total="5",
                endpoints=_gr_ep(maven="status404")))
    with _FakeXk(csv_text=csv_text) as fx:
        old = realtest.XK_BIN
        realtest.XK_BIN = fx.binary
        try:
            rows = googleready.default_round([a, b], 60)
        finally:
            realtest.XK_BIN = old
        argv = fx.argv()
    assert argv[argv.index("--test-urls") + 1] == ",".join(u for _, u, _ in googleready.PANEL)
    assert "-u" not in argv
    v = googleready.classify_rounds([a, b], [rows])
    assert v["ready"] == [a] and v["fail"] == [b], v


def test_zzz_gr_a_failed_cascade_never_tests_the_stale_verified_list() -> None:
    """آبشارِ شکسته ⇒ `verified/` همان انتشارِ قبلی است ⇒ نباید آزموده شود.

    rounds عمداً «همه ok» برمی‌گرداند: اگر نگهبان نباشد، این آزمون انتشار را
    می‌بیند (آزمونِ پیشین این جهش را نمی‌گرفت، چون rounds تهی بود).
    """
    import tempfile
    calls = []

    def round_fn(lines, limit):
        calls.append(len(lines))
        return {L: {"endpoints": _gr_ep()} for L in lines}
    for outcome in ("failure", "cancelled", "skipped", ""):
        with tempfile.TemporaryDirectory(prefix="gr_") as root:
            _gr_tree(root)
            block = googleready.run(root, rounds=2, geo_fn=_gr_geo(), reference=_gr_ref_ok,
                                    round_fn=round_fn, cascade_outcome=outcome)
            assert block["status"] == "skipped", (outcome, block)
            assert not os.path.exists(os.path.join(root, "google")), outcome
    assert calls == [], calls


def test_zzz_gr_gemini_is_in_the_panel_as_robots_txt() -> None:
    """robots.txt (۱۱۶ بایت) با /app (۹۳۰ کیلوبایت) در ۵۰۱/۵۲۵ هم‌خوان بود."""
    names = {n: (u, e) for n, u, e in googleready.SERVICES}
    assert names["gemini"] == ("https://gemini.google.com/robots.txt", 200), names
    assert googleready.LABELS["gemini"] == "gemini.google.com"


def test_zzz_gr_a_blocked_or_captcha_gemini_is_never_ready() -> None:
    """403 = IP مسدود؛ 404 = CAPTCHAی google.com/sorry (هر دو با curl دیده شد)."""
    a, b, c = _GR_LINKS
    rows = [{a: {"endpoints": _gr_ep()},
             b: {"endpoints": _gr_ep(gemini="status403")},
             c: {"endpoints": _gr_ep(gemini="status404")}}]
    v = googleready.classify_rounds([a, b, c], rows)
    assert v["ready"] == [a] and v["fail"] == [b, c], v
    assert v["per_service"]["gemini"]["fail_outcomes"] == {"status403": 1, "status404": 1}


def test_zzz_gr_geo_parser_reads_googles_country_only() -> None:
    assert googleready.parse_geo(_GR_SW_BODY) == "DE"
    for bad in (b"", b"garbage", b'[["yt.sw.adr",null,[[["de","de"',
                b'[["other",null,[[["de","DE"', b"<html>Error 404</html>"):
        assert googleready.parse_geo(bad) is None, bad


def test_zzz_gr_gemini_country_allowlist_invariants() -> None:
    """فهرستِ سفید از صفحهٔ رسمی (۲۴۲ نام → ۲۴۱ کد؛ «Mainland China (Workspace
    only)» عمداً بیرون). کشورهایی که در آن صفحه **نیستند** نباید بیایند."""
    codes = googleready.GEMINI_COUNTRIES
    assert len(codes) == 241 and all(re.fullmatch(r"[A-Z]{2}", c) for c in codes)
    for absent in ("RU", "IR", "CN", "BY", "CU", "SY", "KP"):
        assert absent not in codes, absent
    for present in ("US", "DE", "TR", "HK", "AE", "IQ", "CZ", "KZ", "GB", "XK"):
        assert present in codes, present


def test_zzz_gr_only_gemini_supported_countries_are_published() -> None:
    """کشورِ ناپشتیبان و کشورِ نامعلوم هر دو حذف می‌شوند (نامعلوم = سمتِ امن)."""
    import tempfile
    a, b, c = _GR_LINKS
    with tempfile.TemporaryDirectory(prefix="gr_") as root:
        _gr_tree(root)
        rounds = _gr_rounds({L: _gr_ep() for L in _GR_LINKS}, {L: _gr_ep() for L in _GR_LINKS})
        block = googleready.run(root, rounds=2, reference=_gr_ref_ok, round_fn=rounds,
                                geo_fn=_gr_geo({a: "US", b: "RU", c: None}))
        assert block["status"] == "published", block
        assert (block["panel_ready"], block["ready"]) == (3, 1), block
        g = block["geo"]
        assert g["kept_by_country"] == {"US": 1}, g
        assert g["dropped_unsupported_country"] == {"RU": 1}, g
        assert g["dropped_unknown"] == {"fetch_failed": 1}, g
        body = open(os.path.join(root, "google", "configs.txt"), encoding="utf-8").read()
        assert a in body and b not in body and c not in body
    with tempfile.TemporaryDirectory(prefix="gr_") as root:
        _gr_tree(root)
        rounds = _gr_rounds({L: _gr_ep() for L in _GR_LINKS}, {L: _gr_ep() for L in _GR_LINKS})
        block = googleready.run(root, rounds=2, reference=_gr_ref_ok, round_fn=rounds,
                                geo_fn=_gr_geo(default="RU"))
        assert block["status"] == "empty" and block["ready"] == 0, block
        assert not os.path.exists(os.path.join(root, "google"))


def test_zzz_gr_the_next_update_asks_only_for_what_it_does_not_know_yet() -> None:
    """پنل در هر دور زنده سنجیده می‌شود؛ فقط کشور از دفتر می‌آید."""
    import tempfile
    a, b, c = _GR_LINKS
    asked: list = []
    quota = googleready.GEO_REFRESH

    def update(now, answers, ip="1.1.1.1", **ep):
        row = {L: {"endpoints": _gr_ep(**ep.get(n, {})), "ip": ip} for n, L in zip("abc", _GR_LINKS)}
        return googleready.run(root, rounds=2, reference=_gr_ref_ok, clock=lambda: now,
                               round_fn=lambda lines, limit: row, geo_fn=_rb_reader(answers, asked))
    with tempfile.TemporaryDirectory(prefix="gr_") as root:
        _gr_tree(root)
        try:
            googleready.GEO_REFRESH = 0
            block = update(_MR_NOW, {a: "US", b: "RU"})
            assert (block["ready"], block["geo"]["read_now"]) == (1, 2), block
            block = update(_MR_NOW + 900, {a: "US", b: "US", c: "MX"})
            assert asked == [[a, b, c], [c]], "known answers, good or bad, are not asked again"
            assert (block["status"], block["ready"]) == ("published", 2), block
            assert block["geo"]["dropped_unsupported_country"] == {"RU": 1}, block
            body = open(os.path.join(root, "google", "configs.txt"), encoding="utf-8").read()
            assert a in body and b not in body and c in body and "within the last 24 hours" in body
            block = update(_MR_NOW + 1800, {}, a={"youtube": "error"})
            assert (block["ready"], asked[-1]) == (1, [c]), "a known country never saves a config that fails the panel"
            googleready.GEO_REFRESH = 1
            update(_MR_NOW + 2700, {a: "US", c: "MX"})
            assert asked[-1] == [a], "the oldest good answer is read again"
            googleready.GEO_REFRESH = 0
            assert update(_MR_NOW + 3600, {a: "US"}, ip="2.2.2.2")["ready"] == 1
            assert asked[-1] == [a, c], "a new exit IP needs a new answer"
        finally:
            googleready.GEO_REFRESH = quota


def test_zzz_gr_no_geo_phase_without_time_for_it() -> None:
    import tempfile
    called = []

    def geo(links, deadline, clock):
        called.append(1)
        return {}
    with tempfile.TemporaryDirectory(prefix="gr_") as root:
        _gr_tree(root)
        now = [1_000_000.0]

        def clock():
            return now[0]

        def round_fn(lines, limit):
            now[0] += 200          # هر دور ۲۰۰ ثانیه «طول می‌کشد»
            return {L: {"endpoints": _gr_ep()} for L in lines}
        block = googleready.run(root, rounds=2, reference=_gr_ref_ok, round_fn=round_fn,
                                geo_fn=geo, deadline_epoch=now[0] + 420, clock=clock)
        assert block["status"] == "skipped" and "Gemini region" in block["reason"], block
        assert called == [] and not os.path.exists(os.path.join(root, "google"))


def test_zzz_gr_geo_phase_retries_failures_once_with_fewer_workers() -> None:
    seen = {}

    def probe(link, port):
        seen.setdefault(link, []).append(port)
        if link == "flaky" and len(seen[link]) == 1:
            return None, "fetch_failed"
        if link == "dead":
            return None, "inbound_not_ready"
        return "US", "ok"
    r = googleready.geo_phase(["ok", "flaky", "dead"], probe=probe, workers=3, retry_workers=1)
    assert r["ok"] == {"gl": "US", "why": "ok", "tries": 1}, r
    assert r["flaky"] == {"gl": "US", "why": "ok", "tries": 2}, r
    assert r["dead"]["gl"] is None and r["dead"]["tries"] == 2, r
    assert all(googleready.GEO_PORT_BASE <= p < googleready.GEO_PORT_BASE + 3
               for ports in seen.values() for p in ports), seen


def test_zzz_gr_geo_phase_never_starts_work_past_the_deadline() -> None:
    calls = []

    def probe(link, port):
        calls.append(link)
        return "US", "ok"
    now = 1_000_000.0
    r = googleready.geo_phase(["a", "b"], probe=probe, deadline_epoch=now + 5,
                              clock=lambda: now)
    assert calls == [] and all(v["why"] == "deadline" and v["gl"] is None
                               for v in r.values()), r


def test_zzz_gr_geo_probe_cleans_up_its_inbound_process() -> None:
    """پروسهٔ inbound در هر مسیر بسته می‌شود؛ پروسهٔ مرده ⇒ نامعلوم، نه کشور."""
    import socket as _socket
    import stat
    import tempfile
    with tempfile.TemporaryDirectory(prefix="gr_geo_") as d:
        pidfile = os.path.join(d, "pid")
        alive = os.path.join(d, "xk_alive")
        with open(alive, "w", encoding="utf-8") as fh:
            fh.write(
                "#!" + sys.executable + "\n"
                "import os, socket, sys, time, re\n"
                "port = int(re.search(r':(\\d+)#', sys.argv[sys.argv.index('-I') + 1]).group(1))\n"
                f"open({pidfile!r}, 'w').write(str(os.getpid()))\n"
                "s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
                "s.bind(('127.0.0.1', port)); s.listen(5)\n"
                "time.sleep(60)\n")
        dead = os.path.join(d, "xk_dead")
        with open(dead, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        for p in (alive, dead):
            os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
        probe_s = _socket.socket()
        probe_s.bind(("127.0.0.1", 0))
        port = probe_s.getsockname()[1]
        probe_s.close()
        got = {}

        def fetch(proxy_url, url, timeout):
            got["proxy"], got["url"] = proxy_url, url
            return _GR_SW_BODY
        code, why = googleready.geo_probe("vless://x@1.2.3.4:443#a", port, binary=alive,
                                          password="pw", fetch=fetch)
        assert (code, why) == ("DE", "ok"), (code, why)
        assert got["url"] == googleready.GEO_URL
        assert got["proxy"] == f"socks5h://gr:pw@127.0.0.1:{port}", got
        pid = int(open(pidfile).read())
        try:
            os.kill(pid, 0)
            raise AssertionError("the inbound process outlived the probe")
        except ProcessLookupError:
            pass
        # پروسهٔ مرده باید **فوراً** دیده شود، نه پس از پایانِ مهلت: هر ثانیه از
        # بودجهٔ ۷۵۰ ثانیه‌ای کم می‌شود. مهلت عمداً ۳۰ ثانیه است.
        import time as _time
        t0 = _time.monotonic()
        code, why = googleready.geo_probe("vless://x@1.2.3.4:443#a", port, binary=dead,
                                          password="pw", fetch=fetch, ready_timeout=30)
        took = _time.monotonic() - t0
        assert (code, why) == (None, "inbound_not_ready"), (code, why)
        assert took < 5, f"a dead inbound took {took:.1f}s to detect (timeout was 30s)"


def test_zzz_gr_reference_needs_gemini_content_and_a_readable_runner_country() -> None:
    robots = b"User-agent: *\nDisallow: /app/\n"
    pom = b"<project><artifactId>annotation</artifactId></project>"

    def table(robots_body, sw_body):
        def fetch(url, timeout):
            if "maven2" in url:
                return 200, pom
            if url.endswith("/robots.txt"):
                return 200, robots_body
            if url == googleready.GEO_URL:
                return 200, sw_body
            return 204, b""
        return fetch
    assert googleready.reference_check(table(robots, _GR_SW_BODY))["ok"] is True
    rep = googleready.reference_check(table(b"<html>portal</html>", _GR_SW_BODY))
    assert rep["ok"] is False and rep["endpoints"]["gemini"]["ok"] is False, rep
    rep = googleready.reference_check(table(robots, b"<html>changed</html>"))
    assert rep["ok"] is False and rep["endpoints"]["geo"]["ok"] is False, rep


def test_zzz_gr_any_unsupported_reading_drops_the_config() -> None:
    """سنجش: یک سرور از IPv4 «US» و از IPv6 «RU» دیده می‌شد، در هر اتصال متفاوت."""
    J = googleready.judge_readings
    assert J(["US", "US", "US"]) == ("US", "ok")
    assert J(["US", "RU", "US"]) == ("RU", "ok")       # یک خواندنِ بد کافی است
    assert J(["RU"]) == ("RU", "ok")
    assert J(["US", None, None]) == (None, "too_few_readings")
    assert J([None, None, None]) == (None, "too_few_readings")
    assert J(["DE", "US", "DE"]) == ("DE", "ok")       # هر دو پشتیبانی‌شده‌اند


def test_zzz_gr_geo_probe_reads_three_times_and_stops_at_the_first_bad_one() -> None:
    import socket as _socket
    import stat
    import tempfile
    with tempfile.TemporaryDirectory(prefix="gr_geo_") as d:
        alive = os.path.join(d, "xk_alive")
        with open(alive, "w", encoding="utf-8") as fh:
            fh.write(
                "#!" + sys.executable + "\n"
                "import socket, sys, time, re\n"
                "port = int(re.search(r':(\\d+)#', sys.argv[sys.argv.index('-I') + 1]).group(1))\n"
                "s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
                "s.bind(('127.0.0.1', port)); s.listen(5)\n"
                "time.sleep(60)\n")
        os.chmod(alive, os.stat(alive).st_mode | stat.S_IEXEC)

        def free_port():
            t = _socket.socket(); t.bind(("127.0.0.1", 0)); p = t.getsockname()[1]; t.close()
            return p

        def body(code):
            return _GR_SW_BODY.replace(b'"de","DE"', b'"en","' + code.encode() + b'"')

        def scripted(seq):
            calls = []

            def fetch(proxy_url, url, timeout):
                calls.append(url)
                item = seq[len(calls) - 1]
                return None if item is None else body(item)
            return fetch, calls
        fetch, calls = scripted(["US", "US", "US"])
        assert googleready.geo_probe("x", free_port(), binary=alive, password="pw",
                                     fetch=fetch) == ("US", "ok")
        assert len(calls) == googleready.GEO_READINGS == 3
        fetch, calls = scripted(["US", "RU", "US"])
        assert googleready.geo_probe("x", free_port(), binary=alive, password="pw",
                                     fetch=fetch) == ("RU", "ok")
        assert len(calls) == 2, "must stop at the first unsupported reading"
        fetch, calls = scripted([None, None, None])
        assert googleready.geo_probe("x", free_port(), binary=alive, password="pw",
                                     fetch=fetch) == (None, "fetch_failed")
        fetch, calls = scripted(["US", None, None])
        assert googleready.geo_probe("x", free_port(), binary=alive, password="pw",
                                     fetch=fetch) == (None, "too_few_readings")


def test_zzz_gr_too_few_geo_readings_are_clamped_not_fatal() -> None:
    """`GR_GEO_READINGS=1` می‌توانست بی‌صدا هر کانفیگی را «نامعلوم» کند."""
    import subprocess as _sp
    here = os.path.dirname(os.path.abspath(__file__))
    out = _sp.run([sys.executable, "-c", "import googleready as g; print(g.GEO_READINGS)"],
                  cwd=here, env=dict(os.environ, GR_GEO_READINGS="1"),
                  capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == str(googleready.GEO_MIN_READABLE), out.stdout
    assert "GR_GEO_READINGS=1" in out.stderr


def test_zzz_gr_geo_parser_accepts_language_tags_with_digits() -> None:
    """بازبینیِ پس از انتشار: از ۵۳۷ پاسخِ واقعی دقیقاً یکی تجزیه نمی‌شد —
    `"es-419","MX"` (BCP-47 رقم دارد). آن کانفیگِ سالمِ مکزیک هر دور حذف می‌شد.
    آغازِ پاسخِ واقعی، با IPِ مستندسازیِ RFC 5737 به‌جای IPِ اصلی."""
    real = (b')]}\'\n\n[["yt.sw.adr",null,[[["es-419","MX",null,"192.0.2.30",null,null,'
            b'null,null,null,null,null,"Robot","Bot or Crawler"')
    assert googleready.parse_geo(real) == "MX"
    for tag, cc in (("zh-Hant-TW", "TW"), ("sr-Latn", "RS"), ("en", "US"), ("", "DE")):
        body = b'[["yt.sw.adr",null,[[["' + tag.encode() + b'","' + cc.encode() + b'"'
        assert googleready.parse_geo(body) == cc, tag
    for bad in (b'[["yt.sw.adr",null,[[["es-419","mx"', b'[["yt.sw.adr",null,[[["es-419","MEX"'):
        assert googleready.parse_geo(bad) is None, bad


def _gr_purge_script() -> str:
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    run = [s for s in steps if (s.get("name") or "").startswith("🧹 Purge")][0]["run"]
    return re.search(r"python - <<'PY'\n(.*?)\nPY", run, re.S).group(1)


def test_zzz_gr_purge_refreshes_cascade_mirrors_in_a_separate_request() -> None:
    """آینهٔ jsDelivr برای `verified/` ۵٫۸ ساعت و برای `google/` یک دور عقب بود،
    چون تنها `all/heavy/light` پاک می‌شد. درخواستِ اول باید دست‌نخورده بماند و
    شکستِ درخواستِ دوم هرگز به آن یا به بقیهٔ گام نرسد."""
    import contextlib
    import io as _io
    import tempfile
    import urllib.request as _ur
    src = _gr_purge_script()
    ast_mod = __import__("ast")
    ast_mod.parse(src)

    def run_once(fail_second: bool, weird_second: bool = False):
        calls = []

        class _R(_io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake(req, timeout=None):
            url = req if isinstance(req, str) else req.full_url
            if url == "https://purge.jsdelivr.net/":
                paths = json.loads(req.data)["path"]
                calls.append(paths)
                if fail_second and len(calls) == 2:
                    raise OSError("simulated outage")
                if weird_second and len(calls) == 2:
                    # پاسخِ موفق ولی با شکلِ نامنتظر: `paths` مقدارِ غیرِ dict دارد
                    return _R(json.dumps({"id": "j", "status": "finished",
                                          "paths": {q: "odd" for q in paths}}).encode())
                return _R(json.dumps({"id": "j", "status": "finished", "paths": {
                    q: {"throttled": False, "providers": {"a": True}} for q in paths}}).encode())
            return _R(b"x")
        with tempfile.TemporaryDirectory(prefix="gr_purge_") as d:
            cwd = os.getcwd()
            os.chdir(d)
            try:
                json.dump({"protocols": {}, "cascade_categories": {"google": {}, "secure": {}}},
                          open("index.json", "w"))
                os.makedirs("google")
                for f in ("configs.txt", "configs_base64.txt", "clash.yaml", "singbox.json"):
                    open(os.path.join("google", f), "w").write("x")
                old, _ur.urlopen = _ur.urlopen, fake
                out = _io.StringIO()
                try:
                    with contextlib.redirect_stdout(out):
                        exec(compile(src, "purge_step", "exec"), {"__name__": "__main__"})
                finally:
                    _ur.urlopen = old
            finally:
                os.chdir(cwd)
        return calls, out.getvalue()
    calls, out = run_once(False)
    assert len(calls) == 2, calls
    assert not any("/google/" in q for q in calls[0]), "first request must stay unchanged"
    assert sorted(q.rsplit("@main/", 1)[1] for q in calls[1]) == sorted(
        f"google/{f}" for f in ("configs.txt", "configs_base64.txt", "clash.yaml", "singbox.json")), calls[1]
    assert "mirror google/configs.txt" in out, "google mirror freshness must be measured"
    calls_f, out_f = run_once(True)
    assert calls_f[0] == calls[0] and "cascade purge failed" in out_f, out_f
    assert "mirror agreement" in out_f, "a failed second request must not stop the step"
    calls_w, out_w = run_once(False, weird_second=True)
    assert calls_w[0] == calls[0] and "cascade purge aborted" in out_w, out_w
    assert "mirror agreement" in out_w, "a malformed purge reply must not stop the step"


def test_zzz_lkg_workflow_stashes_early_and_settles_always() -> None:
    """آخرین‌خروجیِ‌سالم در ورک‌فلو: stash پیش از aggregate (که index/health را از
    نو می‌سازد)، هیچ حذفی پیش از آبشار، settle با `always()` پس از هر تولیدکننده،
    و تورِ ایمنیِ shell که مسیرِ غایب را از stash برمی‌گرداند."""
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    names = [x["name"] for x in steps]
    ids = [x.get("id") for x in steps]
    st = next(i for i, n in enumerate(names) if n.startswith("🗄️ Stash"))
    py = next(i for i, n in enumerate(names) if n.startswith("🐍 Setup Python"))
    agg = next(i for i, n in enumerate(names) if n.startswith("🚀 Run aggregator"))
    assert py < st < agg, (py, st, agg)
    stash_run = steps[st]["run"]
    assert "lkg.py stash --set cascade" in stash_run and "lkg.py stash --set google" in stash_run
    assert steps[st].get("continue-on-error") is True
    casc = steps[ids.index("cascade")]
    assert "rm -rf" not in casc["run"], "deleting before the cascade loses the last-known-good"
    sc, gi, sg = ids.index("settle_cascade"), ids.index("google"), ids.index("settle_google")
    vi = next(i for i, x in enumerate(steps) if "validate.py" in (x.get("run") or ""))
    assert ids.index("cascade") + 1 == sc and sc < gi and gi + 1 == sg and sg < vi, (sc, gi, sg, vi)
    for k in (sc, sg):
        assert "always()" in steps[k]["if"], steps[k]["if"]
        assert steps[k].get("continue-on-error") is True
        assert ".cache/lkg/" in steps[k]["run"] and "mv " in steps[k]["run"], "shell safety net missing"
    assert steps[sc]["env"]["CASCADE_OUTCOME"] == "${{ steps.cascade.outcome }}"
    pub = [x for x in steps if x["name"].startswith("🚀 Publish")][0]["run"]
    out_paths = re.search(r'OUTPUT_PATHS="([^"]+)"', pub).group(1).split()
    for name, spec in lkg.SETS.items():
        assert set(spec["paths"]) <= set(out_paths), (name, spec["paths"])
    assert not any(p.startswith(".cache") for p in out_paths), "the stash must never be published"
    assert set(lkg.SETS["cascade"]["paths"]) == (
        set(pipeline.CATEGORIES) | {pipeline.IRAN, "top100.txt", countries.COUNTRIES_DIR,
                                     tunnels.TUNNELS_DIR})


def _gr_workflow():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                     ".github", "workflows", "aggregate.yml")
    return yaml.safe_load(open(p, encoding="utf-8"))


def test_zzz_gr_workflow_runs_google_after_cascade_and_before_the_gate() -> None:
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    ids = [s.get("id") for s in steps]
    gi, ci = ids.index("google"), ids.index("cascade")
    vi = [i for i, s in enumerate(steps) if "validate.py" in (s.get("run") or "")][0]
    assert ci < gi < vi, (ci, gi, vi)
    g = steps[gi]
    assert g.get("continue-on-error") is True
    # گوگل تنها روی `verified/`ِ **تازه** آزمون می‌زند: تصمیم از settleِ آبشار
    # می‌آید (نه از outcomeِ خامِ آبشار، که «موفق با فهرستِ تهی» را هم success می‌داند).
    assert g["env"]["CASCADE_OUTCOME"] == (
        "${{ steps.settle_cascade.outputs.cascade_fresh == 'true' && 'success' || 'stale' }}"), g["env"]
    assert "--cascade-outcome" in g["run"] and "--deadline-epoch" in g["run"]
    # `google/`ِ دورِ قبل نباید در shell پاک شود: آخرین‌سالم است و settle به آن
    # نیاز دارد (پیش از این، همین سطر آن را برای همیشه از دست می‌داد).
    run_lines = [ln.strip() for ln in g["run"].splitlines() if ln.strip() and not ln.strip().startswith("#")]
    assert not any(re.match(r"rm -rf .*\bgoogle\b(?!\.tmp)", ln) for ln in run_lines), run_lines
    # بودجه (سنجیده): پس از مهلتِ گام باید جا برای validate + publish + دو
    # درخواستِ purge بماند (۹ + ۱ + ۱۱ + ۶۵ ثانیه و درخواستِ دوم ⇒ دست‌کم ۱۲۰ ثانیه)،
    # و سقفِ خودِ گام نباید گام را **پیش از** مهلت بکشد (زودترین آغاز: ۳۲۶ ثانیه).
    job_cap = int(_gr_workflow()["jobs"]["aggregate"]["timeout-minutes"]) * 60
    offset = int(re.search(r"JOB_STARTED_EPOCH \+ (\d+)", g["run"]).group(1))
    assert job_cap - offset >= 120, (job_cap, offset)
    assert 300 + int(g["timeout-minutes"]) * 60 >= offset, "the step cap would fire before its deadline"
    assert int(g["timeout-minutes"]) * 60 + 300 <= job_cap + 60, "step cap far beyond the job cap"
    first = steps[0]
    assert "JOB_STARTED_EPOCH" in (first.get("run") or ""), "job clock must start first"


def test_zzz_gr_workflow_publishes_and_classifies_google_as_output() -> None:
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    pub = [s for s in steps if (s.get("name") or "").startswith("🚀 Publish")][0]["run"]
    m = re.search(r'OUTPUT_PATHS="([^"]+)"', pub)
    assert m and "google" in m.group(1).split(), "google/ would be silently dropped"
    assert "google/*) return 0" in pub, \
        "google/* counted as source would loop the publish retry"


def test_zzz_gr_validate_gate_knows_google_as_optional() -> None:
    assert "google" in validate.OPTIONAL_CATEGORIES
    assert "google" not in validate.CORE_CATEGORIES


# ══════════════════════════════════════════════════════════════════════════════
# آخرین خروجیِ سالم — `lkg.py`
# ══════════════════════════════════════════════════════════════════════════════
# بازتولید (۲۰۲۶-۱۱-۱۷): با پاک‌سازیِ پیش از آبشار، سه شکستِ پیاپی این شش مسیر را
# از دورِ اول به بعد برای همیشه از انتشار بیرون می‌برد. سنجش: فهرستِ verifiedِ
# ۲۴ ساعته هنوز ۸۲٫۳٪ کار می‌کرد. آزمون‌های زیر هر سناریوی شکست را قفل می‌کنند.

import datetime as _lkg_dt  # noqa: E402

_LKG_T0 = _lkg_dt.datetime(2026, 11, 17, 10, 0, tzinfo=_lkg_dt.timezone.utc)
_LKG_ALL = ("verified", "fast", "secure", "top100.txt", "Countries", "google", "meta")


def _lkg_round(root: str, tag: str, n: int, tested, *, countries_on=True) -> None:
    """خروجیِ یک دورِ موفقِ آبشار + گوگل + Meta را می‌سازد (همان مسیرها و کلیدها)."""
    tl = lkg.tested_line(tested)
    for cat in ("verified", "fast", "secure", "google", "meta"):
        d = os.path.join(root, cat)
        os.makedirs(d, exist_ok=True)
        lines = [f"vless://{tag}-{cat}-{i}@1.2.3.{i % 250}:443#x" for i in range(n)]
        with open(os.path.join(d, "configs.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"# @Raydikalx — {cat.upper()} — {n} configs\n" + tl
                     + "\n".join(lines) + ("\n" if lines else ""))
        for f in ("configs_base64.txt", "clash.yaml", "singbox.json"):
            with open(os.path.join(d, f), "w", encoding="utf-8") as fh:
                fh.write(f"{tag}:{cat}:{f}\n")
    with open(os.path.join(root, "top100.txt"), "w", encoding="utf-8") as fh:
        fh.write("# TOP\n" + tl + f"vless://{tag}-top@1.1.1.1:443#t\n")
    if countries_on:
        os.makedirs(os.path.join(root, "Countries"), exist_ok=True)
        with open(os.path.join(root, "Countries", "DE.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"{tag}-de\n")
        with open(os.path.join(root, "Countries", "index.json"), "w", encoding="utf-8") as fh:
            json.dump({"generated_at": tag}, fh)
    idx = {"primary_base": "https://p/x", "categories": {"all": {}, "heavy": {}, "light": {}},
           "cascade_categories": {c: {"unique": n, "files": {"configs_txt": f"https://p/x/{c}/configs.txt"}}
                                  for c in ("verified", "fast", "secure", "google", "meta")},
           "top100": {"count": 1}}
    if countries_on:
        idx["countries"] = {"count": 1, "configs": 1}
    with open(os.path.join(root, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(idx, fh)
    with open(os.path.join(root, "health.json"), "w", encoding="utf-8") as fh:
        json.dump({"checked_at": tested.isoformat(),
                   "cascade": {"buckets": {"verified": n, "fast_threshold_ms": 800}},
                   "google": {"status": "published", "ready": n},
                   "meta": {"status": "published", "ready": n}}, fh)


def _lkg_aggregate(root: str) -> None:
    """کارِ aggregate.py: index.json/health.json را **از نو** می‌سازد (بی بلوکِ آبشار)."""
    with open(os.path.join(root, "index.json"), "w", encoding="utf-8") as fh:
        json.dump({"primary_base": "https://p/x", "categories": {"all": {}, "heavy": {}, "light": {}}}, fh)
    with open(os.path.join(root, "health.json"), "w", encoding="utf-8") as fh:
        json.dump({"checked_at": "2026-11-17T12:00:00+00:00"}, fh)


def _lkg_tree_md5(root: str, paths) -> dict:
    import hashlib
    out = {}
    for p in paths:
        full = os.path.join(root, p)
        if os.path.isdir(full):
            for dp, _dn, fns in os.walk(full):
                for f in fns:
                    fp = os.path.join(dp, f)
                    out[os.path.relpath(fp, root)] = hashlib.md5(open(fp, "rb").read()).hexdigest()
        elif os.path.isfile(full):
            out[p] = hashlib.md5(open(full, "rb").read()).hexdigest()
    return out


def test_zzz_lkg_fresh_round_keeps_fresh_output_and_stamps_it() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_") as r:
        _lkg_round(r, "old", 5, _LKG_T0)
        lkg.stash(r, "cascade")
        assert not any(os.path.exists(os.path.join(r, p)) for p in lkg.SETS["cascade"]["paths"])
        _lkg_aggregate(r)
        t1 = _LKG_T0 + _lkg_dt.timedelta(minutes=15)
        _lkg_round(r, "new", 7, t1)
        b = lkg.settle(r, "cascade", producer_ok=True, now=t1 + _lkg_dt.timedelta(minutes=5))
        assert b["state"] == "fresh" and b["tested_at"] == lkg.stamp(t1) and b["age_minutes"] == 5, b
        assert "new-verified-0" in open(os.path.join(r, "verified", "configs.txt")).read()
        assert not os.path.exists(os.path.join(r, lkg.STASH_ROOT, "cascade")), "stash must be cleaned"
        h = json.load(open(os.path.join(r, "health.json")))
        assert h["freshness"]["cascade"]["state"] == "fresh"


def test_zzz_lkg_failed_round_restores_previous_output_byte_for_byte() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_") as r:
        _lkg_round(r, "old", 5, _LKG_T0)
        before = _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"])
        lkg.stash(r, "cascade")
        _lkg_aggregate(r)
        # آبشار وسطِ کار مُرد: verified نیمه‌نوشته، بقیه ساخته نشد
        os.makedirs(os.path.join(r, "verified"))
        open(os.path.join(r, "verified", "configs.txt"), "w").write("vless://partial@9.9.9.9:443#p\n")
        now = _LKG_T0 + _lkg_dt.timedelta(minutes=40)
        b = lkg.settle(r, "cascade", producer_ok=False, reason="cascade outcome: 'failure'", now=now)
        assert b["state"] == "stale" and b["tested_at"] == lkg.stamp(_LKG_T0) and b["age_minutes"] == 40, b
        assert _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"]) == before, "must be byte-identical"
        idx = json.load(open(os.path.join(r, "index.json")))
        for c in ("verified", "fast", "secure"):
            assert idx["cascade_categories"][c]["stale"] is True, idx
            assert idx["cascade_categories"][c]["unique"] == 5
        assert idx["top100"]["stale"] is True and idx["countries"]["stale"] is True
        assert set(idx["categories"]) == {"all", "heavy", "light"}, "closed categories untouched"
        h = json.load(open(os.path.join(r, "health.json")))
        assert h["cascade"]["stale"] is True and h["cascade"]["buckets"]["fast_threshold_ms"] == 800
        assert h["freshness"]["cascade"]["state"] == "stale"


def test_zzz_lkg_success_with_an_empty_list_is_not_fresh() -> None:
    """«موفق ولی تهی» (مثلاً شبکهٔ رانر خراب) هرگز جای فهرستِ سالم را نمی‌گیرد."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_") as r:
        _lkg_round(r, "old", 5, _LKG_T0)
        before = _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"])
        lkg.stash(r, "cascade")
        _lkg_aggregate(r)
        _lkg_round(r, "empty", 0, _LKG_T0 + _lkg_dt.timedelta(minutes=15))
        b = lkg.settle(r, "cascade", producer_ok=True, now=_LKG_T0 + _lkg_dt.timedelta(minutes=20))
        assert b["state"] == "stale" and "no configs" in b["reason"], b
        assert _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"]) == before



def test_zzz_lkg_a_failed_producer_never_wins_even_with_complete_looking_files() -> None:
    """گامِ کشته‌شده/لغوشده ممکن است همهٔ فایل‌ها را نوشته باشد ولی سنجش را تمام
    نکرده باشد (مثلاً merge_index/Countries). چیزی که outcomeِ موفق ندارد تازه نیست."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_") as r:
        _lkg_round(r, "old", 5, _LKG_T0)
        before = _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"])
        lkg.stash(r, "cascade")
        _lkg_aggregate(r)
        _lkg_round(r, "killed", 9, _LKG_T0 + _lkg_dt.timedelta(minutes=15))
        b = lkg.settle(r, "cascade", producer_ok=False, reason="cascade outcome: 'cancelled'")
        assert b["state"] == "stale", b
        assert _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"]) == before

def test_zzz_lkg_first_run_failure_without_previous_output_does_not_crash() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_") as r:
        _lkg_aggregate(r)
        meta = lkg.stash(r, "cascade")
        assert meta["moved"] == [] and meta["tested_at"] is None
        b = lkg.settle(r, "cascade", producer_ok=False, reason="x")
        assert b["state"] == "missing" and b["restored"] == [], b


def test_zzz_lkg_without_a_stash_the_previous_output_stays_and_is_dated() -> None:
    """اگر گامِ stash نتوانسته باشد اجرا شود، خروجیِ قبلی سرِ جایش می‌ماند و سنش
    از سطرِ `# tested:` خوانده می‌شود — نه «missing» و نه حذف."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_") as r:
        _lkg_round(r, "old", 5, _LKG_T0)
        before = _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"])
        b = lkg.settle(r, "cascade", producer_ok=False, reason="x",
                       now=_LKG_T0 + _lkg_dt.timedelta(minutes=30))
        assert b["state"] == "stale" and b["tested_at"] == lkg.stamp(_LKG_T0) and b["age_minutes"] == 30, b
        assert _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"]) == before


def test_zzz_lkg_fresh_round_without_countries_keeps_the_previous_countries() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_") as r:
        _lkg_round(r, "old", 5, _LKG_T0)
        old_de = open(os.path.join(r, "Countries", "DE.txt")).read()
        lkg.stash(r, "cascade")
        _lkg_aggregate(r)
        _lkg_round(r, "new", 6, _LKG_T0 + _lkg_dt.timedelta(minutes=15), countries_on=False)
        b = lkg.settle(r, "cascade", producer_ok=True)
        assert b["state"] == "fresh" and b.get("restored_optional") == ["Countries"], b
        assert open(os.path.join(r, "Countries", "DE.txt")).read() == old_de
        assert "new-verified-0" in open(os.path.join(r, "verified", "configs.txt")).read()
        assert json.load(open(os.path.join(r, "index.json")))["countries"]["stale"] is True


def test_zzz_lkg_google_keeps_previous_tier_when_the_step_did_not_publish() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_") as r:
        _lkg_round(r, "old", 4, _LKG_T0)
        before = _lkg_tree_md5(r, ["google"])
        lkg.stash(r, "google")
        _lkg_aggregate(r)
        hl = json.load(open(os.path.join(r, "health.json")))
        hl["google"] = {"status": "skipped", "reason": "time budget"}       # گزارشِ همین دور
        json.dump(hl, open(os.path.join(r, "health.json"), "w"))
        b = lkg.settle(r, "google", producer_ok=False, reason="google step status: 'skipped'")
        assert b["state"] == "stale", b
        h = json.load(open(os.path.join(r, "health.json")))
        assert h["google_attempt"] == {"status": "skipped", "reason": "time budget"}, \
            "this round's own report must not be hidden by the restored one"
        assert _lkg_tree_md5(r, ["google"]) == before
        idx = json.load(open(os.path.join(r, "index.json")))
        assert idx["cascade_categories"]["google"]["stale"] is True
        assert json.load(open(os.path.join(r, "health.json")))["google"]["stale"] is True


def test_zzz_lkg_corrupt_index_and_health_never_block_the_file_restore() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_") as r:
        _lkg_round(r, "old", 3, _LKG_T0)
        before = _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"])
        lkg.stash(r, "cascade")
        for f in ("index.json", "health.json"):
            open(os.path.join(r, f), "w").write("{not json")
        b = lkg.settle(r, "cascade", producer_ok=False, reason="x")
        assert b["state"] == "stale" and _lkg_tree_md5(r, lkg.SETS["cascade"]["paths"]) == before


def test_zzz_lkg_multi_round_simulation_never_loses_a_tier() -> None:
    """S F F S ⇒ تهی ⇒ F، با «انتشار» = کپیِ مسیرهای خروجی به checkoutِ دورِ
    بعد، دقیقاً مثلِ CI. در هیچ دوری هیچ‌یک از مسیرها نباید غایب شود، و سنِ
    خروجیِ کهنه باید از زمانِ آزمونِ **واقعی** بیاید، نه از دورِ شکسته."""
    import shutil as _sh
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_sim_") as base:
        published = os.path.join(base, "main")
        os.makedirs(published)
        plan = [("S", 6), ("F", 0), ("F", 0), ("S", 8), ("E", 0), ("F", 0)]
        last_good, last_good_t = None, None
        for k, (kind, n) in enumerate(plan):
            now = _LKG_T0 + _lkg_dt.timedelta(minutes=15 * k)
            ws = os.path.join(base, f"round{k}")
            _sh.copytree(published, ws)                       # checkout = آخرین انتشار
            for name in lkg.SETS:
                lkg.stash(ws, name)
            _lkg_aggregate(ws)
            if kind == "S":
                _lkg_round(ws, f"r{k}", n, now)
                last_good, last_good_t = f"r{k}", now
            elif kind == "E":
                _lkg_round(ws, f"r{k}", 0, now)               # موفقِ ظاهری، فهرستِ تهی
            ok = kind == "S"
            bc = lkg.settle(ws, "cascade", producer_ok=kind in ("S", "E"), reason=kind, now=now)
            if ok:
                hl = json.load(open(os.path.join(ws, "health.json")))
                hl["google"] = {"status": "published"}
                json.dump(hl, open(os.path.join(ws, "health.json"), "w"))
            bg = lkg.settle(ws, "google", producer_ok=ok, reason=kind, now=now)
            bm = lkg.settle(ws, "meta", producer_ok=ok, reason=kind, now=now)
            for p in _LKG_ALL:
                assert os.path.exists(os.path.join(ws, p)), (k, kind, p)
            body = open(os.path.join(ws, "verified", "configs.txt")).read()
            assert f"{last_good}-verified-0" in body, (k, kind)
            assert bc["tested_at"] == lkg.stamp(last_good_t), (k, bc)
            assert bg["tested_at"] == bm["tested_at"] == lkg.stamp(last_good_t), (k, bg, bm)
            assert bc["state"] == ("fresh" if ok else "stale"), (k, bc)
            # «انتشار»: تنها مسیرهای خروجی به درختِ بعدی می‌روند (پوشهٔ .cache نه)
            _sh.rmtree(published)
            os.makedirs(published)
            for p in _LKG_ALL + ("index.json", "health.json"):
                src = os.path.join(ws, p)
                (_sh.copytree if os.path.isdir(src) else _sh.copy2)(src, os.path.join(published, p))
            assert not os.path.exists(os.path.join(published, ".cache"))


def test_zzz_lkg_cli_reports_state_and_escalates_after_a_day() -> None:
    import contextlib
    import io as _io
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_cli_") as r:
        _lkg_round(r, "old", 3, lkg.utc_now() - _lkg_dt.timedelta(hours=30))
        gh_out = os.path.join(r, "gh_output")
        assert lkg._main(["stash", "--set", "cascade", "--out", r]) == 0
        _lkg_aggregate(r)
        buf = _io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = lkg._main(["settle", "--set", "cascade", "--out", r, "--outcome", "failure",
                            "--github-output", gh_out])
        assert rc == 0
        assert "::error title=Last-known-good cascade is over 24h old::" in buf.getvalue(), buf.getvalue()
        assert "cascade_fresh=false" in open(gh_out).read()
    with tempfile.TemporaryDirectory(prefix="lkg_cli_") as r:
        _lkg_round(r, "old", 3, lkg.utc_now() - _lkg_dt.timedelta(minutes=20))
        gh_out = os.path.join(r, "gh_output")
        lkg._main(["stash", "--set", "cascade", "--out", r])
        buf = _io.StringIO()
        with contextlib.redirect_stdout(buf):
            lkg._main(["settle", "--set", "cascade", "--out", r, "--outcome", "cancelled",
                       "--github-output", gh_out])
        assert "::warning title=Serving last-known-good cascade::" in buf.getvalue(), buf.getvalue()


def test_zzz_lkg_headers_carry_the_test_time() -> None:
    """سنِ واقعیِ خروجیِ برگشتی از خودِ فایل خوانده می‌شود."""
    assert re.fullmatch(r"# tested: \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC\n", lkg.tested_line())
    assert lkg.TESTED_RE.search(googleready._header(3, 2))
    import tempfile
    with tempfile.TemporaryDirectory(prefix="lkg_hdr_") as r:
        stats = {"rounds": 3, "flaky_pct": 1.0, "fast_threshold_ms": 800, "verified": 1, "fast": 1,
                 "secure": 1, "top_short_by": 0}
        link = ("vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443?security=tls"
                "&type=tcp&sni=a.example.com#a")
        pipeline.write_buckets(r, {"verified": [link], "fast": [link], "secure": [link], "top": [link],
                                   "stats": stats})
        for p in ("verified/configs.txt", "fast/configs.txt", "secure/configs.txt", "top100.txt"):
            assert lkg._header_tested(os.path.join(r, p)), p


# ── اجرای صف‌کشیده: هم‌گام‌سازیِ خروجی‌ها با تازه‌ترین انتشار ─────────────────
#
# `actions/checkout` کامیتِ لحظهٔ رویداد را می‌گیرد. اجرای 43994010849 (۴۳۲
# ثانیه در صف) روی ab75ec3 نشست در حالی که نوکِ main خروجیِ تازه‌تری داشت؛ با
# شکستِ آبشار، lkg همان خروجیِ کهنه‌تر را برمی‌گرداند و انتشار آن را روی
# خروجیِ تازه force-push می‌کرد (بازتولیدشده با دادهٔ واقعی: VERIFIED 1492 ⇐
# 1381، دو ساعت عقب‌گرد). این آزمون‌ها خودِ shellِ گام را روی مخزن‌های git
# واقعی اجرا می‌کنند — همان فرمان‌های fetch/checkoutِ actions/checkout.

def _sync_step() -> dict:
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    return next(s for s in steps if s.get("id") == "sync_outputs")


def _sync_env() -> dict:
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid",
               GIT_TERMINAL_PROMPT="0")
    for k in ("GITHUB_OUTPUT", "GH_TOKEN", "GITHUB_TOKEN"):
        env.pop(k, None)
    return env


def _sync_git(cwd: str, *args: str) -> str:
    import subprocess
    p = subprocess.run(["git", *args], cwd=cwd, env=_sync_env(), capture_output=True, text=True,
                       timeout=60)
    assert p.returncode == 0, f"git {args}: {p.stderr}"
    return p.stdout.strip()


def _sync_write(root: str, files: dict) -> None:
    import shutil
    for rel, body in files.items():
        full = os.path.join(root, rel)
        if body is None:
            shutil.rmtree(full) if os.path.isdir(full) else os.remove(full)
            continue
        os.makedirs(os.path.dirname(full) or root, exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(body)


def _sync_fixture(td: str, *, newer: dict, newer_source: dict | None = None) -> tuple:
    """origin: S (سورس) ← O1 (خروجیِ قدیمی، [auto-output]). کار‌فضا مثلِ actions/checkout
    روی O1 ساخته می‌شود؛ سپس origin به‌جای O1 نوکِ تازه‌تر می‌گیرد (force-push، مثلِ
    گامِ انتشار): O2 روی S، یا — با `newer_source` — S2 ← O3. خروجی: (ws, o1, tip)."""
    author, origin, ws = (os.path.join(td, n) for n in ("author", "origin.git", "ws"))
    os.makedirs(author)
    _sync_git(author, "init", "-q", "-b", "main")
    _sync_write(author, {"scripts/a.py": "print(1)\n", "README.md": "readme\n"})
    _sync_git(author, "add", "-A")
    _sync_git(author, "commit", "-q", "-m", "source")
    _sync_write(author, _SYNC_O1)
    _sync_git(author, "add", "-A")
    _sync_git(author, "commit", "-q", "-m", "chore: update configs [auto-output]")
    o1 = _sync_git(author, "rev-parse", "HEAD")
    _sync_git(td, "init", "-q", "--bare", origin)
    _sync_git(author, "push", "-q", origin, "HEAD:refs/heads/main")
    # actions/checkout (لاگِ اجرای 43994010849، سطرهای ۱۲۲ تا ۱۳۵)
    os.makedirs(ws)
    _sync_git(ws, "init", "-q")
    _sync_git(ws, "remote", "add", "origin", "file://" + origin)
    _sync_git(ws, "-c", "protocol.version=2", "fetch", "-q", "--no-tags", "--prune",
              "--no-recurse-submodules", "--depth=1", "origin", f"+{o1}:refs/remotes/origin/main")
    _sync_git(ws, "checkout", "-q", "--force", "-B", "main", "refs/remotes/origin/main")
    # در صف: اجرای دیگری منتشر می‌کند.
    _sync_git(author, "reset", "-q", "--hard", "HEAD~1")
    if newer_source:
        _sync_write(author, newer_source)
        _sync_git(author, "add", "-A")
        _sync_git(author, "commit", "-q", "-m", "owner change")
    _sync_write(author, _SYNC_O1)       # یک دورِ کامل: خروجی‌های O1 با تغییراتِ `newer`
    _sync_write(author, newer)
    _sync_git(author, "add", "-A")
    _sync_git(author, "commit", "-q", "-m", "chore: update configs [auto-output]")
    tip = _sync_git(author, "rev-parse", "HEAD")
    _sync_git(author, "push", "-q", "--force", origin, "HEAD:refs/heads/main")
    return ws, o1, tip


def _sync_run(ws: str) -> tuple:
    """گام را همان‌گونه اجرا کن که Actions می‌کند: `bash -eo pipefail` + envِ سطحِ بالا."""
    import subprocess
    env = _sync_env()
    env["PUBLISH_BRANCH"] = str(_gr_workflow()["env"]["PUBLISH_BRANCH"])
    p = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", _sync_step()["run"]],
                       cwd=ws, env=env, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout + p.stderr


_SYNC_O1 = {"verified/configs.txt": "old\n", "Countries/A.txt": "a\n", "state.json": '{"round": 1}\n',
            "index.json": "{}\n", "top100.txt": "old top\n"}
_SYNC_NEWER = {"verified/configs.txt": "new\n", "Countries/A.txt": None, "Countries/B.txt": "b\n",
               "state.json": '{"round": 2}\n', "top100.txt": "new top\n"}


def _sync_read(ws: str, rel: str):
    full = os.path.join(ws, rel)
    return open(full, encoding="utf-8").read() if os.path.exists(full) else None


def test_zzz_lkg_sync_runs_after_the_gate_and_before_the_stash() -> None:
    """جای گام: پس از دروازه، پیش از stash و aggregate؛ هم‌شرطِ دروازه؛ و **بدونِ**
    continue-on-error — resetِ نیمه‌کاره باید کار را بکشد تا چیزی منتشر نشود."""
    wf = _gr_workflow()
    steps = wf["jobs"]["aggregate"]["steps"]
    names = [x["name"] for x in steps]
    ids = [x.get("id") for x in steps]
    sy = ids.index("sync_outputs")
    gate = ids.index("gate")
    st = next(i for i, n in enumerate(names) if n.startswith("🗄️ Stash"))
    agg = next(i for i, n in enumerate(names) if n.startswith("🚀 Run aggregator"))
    assert gate < sy < st < agg, (gate, sy, st, agg)
    s = steps[sy]
    assert s["if"] == steps[st]["if"] == "steps.gate.outputs.should_run == 'true'", s.get("if")
    assert "continue-on-error" not in s, "a half-applied reset must fail the job, not be ignored"
    cap = s.get("timeout-minutes")
    assert isinstance(cap, int) and 0 < cap <= int(wf["jobs"]["aggregate"]["timeout-minutes"]), cap
    assert re.search(r"git reset -q --hard \"\$TIP\"", s["run"]), "the sync must move to the tip"


def test_zzz_lkg_sync_output_paths_are_the_publish_steps_own() -> None:
    """فهرستِ خروجی‌ها یکی است: هر مسیری که sync «خروجی» می‌داند، انتشار هم خروجی
    می‌داند (وگرنه sync می‌تواند فایلی را عوض کند که انتشار سورس می‌شمارد)."""
    import subprocess
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    pub = next(x for x in steps if x["name"].startswith("🚀 Publish"))["run"]
    sync_paths = re.search(r'OUTPUT_PATHS="([^"]+)"', _sync_step()["run"]).group(1)
    pub_paths = re.search(r'OUTPUT_PATHS="([^"]+)"', pub).group(1)
    assert sync_paths == pub_paths, (sync_paths, pub_paths)
    m = re.search(r"is_output_path\(\)\s*\{(.*?)\n\s*\}\s*\n", pub, re.S)
    assert m, "is_output_path not found in the publish step"
    probes = []
    for p in pub_paths.split():
        probes.append(p if "." in p else f"{p}/x.txt")
    script = ("is_output_path() {" + m.group(1) + "\n}\n"
              'for p in "$@"; do is_output_path "$p" && echo "OUT $p" || echo "SRC $p"; done\n')
    out = subprocess.run(["bash", "-c", script, "bash", *probes], capture_output=True, text=True).stdout
    assert all(ln.startswith("OUT ") for ln in out.strip().splitlines()) and len(out.strip().splitlines()) == len(probes), out


def test_zzz_lkg_sync_brings_a_queued_checkout_to_the_newest_publish() -> None:
    """هستهٔ اصلاح: کار‌فضا دقیقاً درختِ نوک می‌شود — فایلِ حذف‌شده در نوک از دیسک
    هم می‌رود، فایلِ تازه می‌آید، state.json جلو می‌رود، سورس دست نمی‌خورد."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="sync_q_") as td:
        ws, o1, tip = _sync_fixture(td, newer=_SYNC_NEWER)
        assert _sync_read(ws, "verified/configs.txt") == "old\n"
        rc, out = _sync_run(ws)
        assert rc == 0, out
        assert "outputs synced" in out and "source identical" in out, out
        assert _sync_git(ws, "rev-parse", "HEAD^{tree}") == _sync_git(ws, "rev-parse", f"{tip}^{{tree}}")
        assert _sync_git(ws, "status", "--porcelain") == "", "worktree must equal the tip exactly"
        assert _sync_read(ws, "verified/configs.txt") == "new\n"
        assert _sync_read(ws, "top100.txt") == "new top\n"
        assert _sync_read(ws, "state.json") == '{"round": 2}\n', "state memory must not go back a round"
        assert _sync_read(ws, "Countries/A.txt") is None, "a file the tip dropped must not survive"
        assert _sync_read(ws, "Countries/B.txt") == "b\n"
        assert _sync_read(ws, "scripts/a.py") == "print(1)\n"


def test_zzz_lkg_sync_keeps_the_checkout_when_the_source_changed() -> None:
    """کد هم عوض شده ⇒ خروجی‌ها با کدِ همین اجرا هم‌خوان می‌مانند (رفتارِ پیشین)."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="sync_s_") as td:
        ws, o1, tip = _sync_fixture(td, newer=_SYNC_NEWER, newer_source={"scripts/a.py": "print(2)\n"})
        rc, out = _sync_run(ws)
        assert rc == 0, out
        assert "::notice title=Output sync skipped::source changed" in out and "scripts/a.py" in out, out
        assert _sync_git(ws, "rev-parse", "HEAD") == o1
        assert _sync_git(ws, "status", "--porcelain") == ""
        assert _sync_read(ws, "verified/configs.txt") == "old\n"
        assert _sync_read(ws, "scripts/a.py") == "print(1)\n"


def test_zzz_lkg_sync_is_a_no_op_when_the_run_was_not_queued() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="sync_n_") as td:
        ws, o1, tip = _sync_fixture(td, newer=_SYNC_NEWER)
        _sync_git(ws, "fetch", "-q", "--depth=1", "origin", f"+{tip}:refs/remotes/origin/main")
        _sync_git(ws, "checkout", "-q", "--force", "-B", "main", "refs/remotes/origin/main")
        rc, out = _sync_run(ws)
        assert rc == 0 and "nothing to sync" in out, out
        assert _sync_git(ws, "rev-parse", "HEAD") == tip


def test_zzz_lkg_sync_fails_open_when_the_fetch_fails() -> None:
    """شبکه/origin در دسترس نیست ⇒ هشدار و همان رفتارِ پیشین، نه شکستِ دور."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="sync_f_") as td:
        ws, o1, tip = _sync_fixture(td, newer=_SYNC_NEWER)
        _sync_git(ws, "remote", "set-url", "origin", "file://" + os.path.join(td, "missing.git"))
        rc, out = _sync_run(ws)
        assert rc == 0, out
        assert "::warning title=Output sync skipped::could not fetch" in out, out
        assert _sync_git(ws, "rev-parse", "HEAD") == o1
        assert _sync_read(ws, "verified/configs.txt") == "old\n"


def test_zzz_lkg_sync_fails_the_job_when_the_reset_fails() -> None:
    """resetِ نیمه‌کاره نباید منتشر شود: گام شکست می‌خورد ⇒ انتشار اجرا نمی‌شود و
    شاخه همان خروجیِ تازه را نگه می‌دارد."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="sync_r_") as td:
        ws, o1, tip = _sync_fixture(td, newer=_SYNC_NEWER)
        open(os.path.join(ws, ".git", "index.lock"), "w").close()
        rc, out = _sync_run(ws)
        assert rc != 0, out
        assert "outputs synced" not in out, out


# ══════════════════════════════════════════════════════════════════════════════
# 🧱 issue #44 — یک schemeِ بیش‌ازحد بلند نباید کلِ دور را متوقف کند
# ══════════════════════════════════════════════════════════════════════════════
# نامِ پروتکل از خطِ فید می‌آید و عیناً نامِ فایل می‌شود. پیش از سقفِ
# `core.MAX_SCHEME_LEN`، یک خط با schemeِ ۲۴۵ حرفی یا بلندتر `write_protocols` را با
# OSError 36 می‌شکست؛ استثنا از `main()` بیرون می‌زد و گامِ انتشار اجرا نمی‌شد.

_I44_GOOD = [
    "vless://11111111-1111-1111-1111-111111111111@8.8.8.8:443?security=tls&type=tcp#a",
    "trojan://secret@1.1.1.1:443?security=tls&sni=example.com#b",
]


def _i44_line(scheme: str) -> str:
    return f"{scheme}://user:pass@8.8.4.4:443?security=tls#x"


def test_zzz_i44_an_overlong_scheme_is_noise_in_every_feed_shape() -> None:
    """خطِ بد رد می‌شود و هیچ خطِ سالمی با آن از دست نمی‌رود — در فیدِ متنی و
    base64، و هر جای فید (خطِ نخست تعیین می‌کند فید base64 شمرده شود یا نه)."""
    cap = core.MAX_SCHEME_LEN
    assert core.protocol_of(_i44_line("a" * cap)) == "a" * cap
    bad = [_i44_line(s) for s in (
        "a" * (cap + 1), "a" * 245, "A" * 300, "a" + ".-+" * 100, "a" * 5000,
        # حرف‌های غیر-ASCII که `[a-z]` با IGNORECASE می‌پذیرفت
        "vle\u017f\u017f", "\u017f" * 130, "\u212a" * 300, "\u0130" * 100)]
    for line in bad:
        assert core.is_proxy_config(line) is False, line[:40]
        assert core.protocol_of(line) is None, line[:40]
        for pos in range(len(_I44_GOOD) + 1):
            feed = "\n".join(_I44_GOOD[:pos] + [line] + _I44_GOOD[pos:]) + "\n"
            packed = base64.b64encode(feed.encode("utf-8")).decode("ascii")
            assert core.extract_valid_lines(feed) == _I44_GOOD, (pos, line[:40])
            assert core.extract_valid_lines(packed) == _I44_GOOD, (pos, line[:40])


def test_zzz_i44_the_longest_accepted_scheme_still_gets_both_files() -> None:
    """پروتکل‌های تازه همچنان خودکار فایل می‌گیرند، و بلندترین نامِ پذیرفتنی در
    سقفِ ۲۵۵ بایتیِ نامِ فایل جا می‌شود."""
    import tempfile
    longest = "a" * core.MAX_SCHEME_LEN
    assert len(f"{longest}_base64.txt".encode("utf-8")) <= 255
    want = {"vless", "trojan", longest, "naive+https", "new-proto.2"}
    with tempfile.TemporaryDirectory(prefix="i44_") as td:
        counts = aggregate.write_protocols(td, _I44_GOOD + [
            _i44_line(s) for s in (longest, "naive+https", "new-proto.2", "a" * 300)])
        assert {p for p, n in counts.items() if n} == want, counts
        assert set(os.listdir(os.path.join(td, "protocols"))) == {
            p + suffix for p in want for suffix in (".txt", "_base64.txt")}


def test_zzz_i44_one_bad_feed_line_does_not_stop_the_round() -> None:
    """کلِ `main()` با شبکهٔ ساختگی: پیش از اصلاح، همین یک خط دور را پیش از نوشتنِ
    `index.json` می‌کشت. حالا دور تمام می‌شود و خط در هیچ خروجی‌ای نیست."""
    import contextlib
    import io
    import tempfile
    import types
    bad = "a" * 300
    body = "\n".join(_I44_GOOD + [_i44_line(bad)])
    saved_get, saved_argv = aggregate.requests.get, sys.argv
    saved_health = dict(aggregate.SOURCE_HEALTH)
    with tempfile.TemporaryDirectory(prefix="i44_main_") as td:
        try:
            aggregate.requests.get = lambda url, **kw: types.SimpleNamespace(
                status_code=200, text=body)
            sys.argv = ["aggregate.py", "--out", td]
            with contextlib.redirect_stdout(io.StringIO()):
                rc = aggregate.main()
        finally:
            aggregate.requests.get, sys.argv = saved_get, saved_argv
            aggregate.SOURCE_HEALTH.clear()
            aggregate.SOURCE_HEALTH.update(saved_health)
        assert rc == 0, rc
        with open(os.path.join(td, "index.json"), encoding="utf-8") as f:
            protocols = json.load(f)["protocols"]
        assert {p for p, n in protocols.items() if n} == {"vless", "trojan"}, protocols
        for root, _dirs, files in os.walk(td):
            for name in files:
                with open(os.path.join(root, name), encoding="utf-8") as f:
                    assert bad not in name and bad not in f.read(), name



# ══════════════════════════════════════════════════════════════════════════════
# 🧱 هم‌خانوادهٔ #44 — هیچ **یک** خطِ فید نباید انتشار را بند بیاورد
# ══════════════════════════════════════════════════════════════════════════════
# هر خطِ ناسالمِ چهار آزمونِ نخست، به‌تنهایی، همهٔ به‌روزرسانی‌ها را می‌بست: یا اسکریپت
# می‌مرد، یا singbox.json نوشته نمی‌شد، یا کلاینتِ واقعی کلِ فایل را در گامِ اعتبارسنجی رد
# می‌کرد (تک‌تک با کدِ پیشین، sing-box 1.13.14 و mihomo 1.19.29 آزموده شد).

_ONE_U = "11111111-1111-1111-1111-111111111111"


def _one_vmess(**fields: object) -> str:
    obj = {"v": "2", "ps": "x", "add": "9.9.9.9", "port": "443", "id": _ONE_U,
           "aid": "0", "net": "ws", "path": "/a", "tls": "tls", "host": "a.example"}
    obj.update(fields)
    return "vmess://" + base64.b64encode(json.dumps(obj).encode("ascii")).decode("ascii")


def _one_ss(tail: str, userinfo: str = "aes-128-gcm:pw") -> str:
    return "ss://" + base64.b64encode(userinfo.encode()).decode() + "@9.9.9.9:" + tail + "#x"


def _one_bad_line_round(line: str) -> tuple:
    """دو خطِ سالم + این خط، از ورودی تا نوشتنِ فایل‌ها → (نودهای sing-box، نودهای Clash)."""
    import contextlib
    import io
    import tempfile
    import yaml
    saved = dict(aggregate.CONVERT_FAILURES)
    aggregate.CONVERT_FAILURES.clear()
    try:
        with tempfile.TemporaryDirectory(prefix="one_") as td, \
                contextlib.redirect_stdout(io.StringIO()):
            feed = core.extract_valid_lines("\n".join(_I44_GOOD + [line]))
            result = aggregate.process_category({"u": feed}, ["u"], {})
            aggregate.write_category(td, "all", result)
            assert not aggregate.CONVERT_FAILURES, (line, aggregate.CONVERT_FAILURES)
            with open(os.path.join(td, "all", "singbox.json"), encoding="utf-8") as f:
                nodes = [o for o in json.load(f)["outbounds"] if "server_port" in o]
            with open(os.path.join(td, "all", "clash.yaml"), encoding="utf-8") as f:
                proxies = yaml.safe_load(f)["proxies"]
    finally:
        aggregate.CONVERT_FAILURES.clear()
        aggregate.CONVERT_FAILURES.update(saved)
    good = {"8.8.8.8", "1.1.1.1"}
    assert good <= {o["server"] for o in nodes}, (line, nodes)
    assert good <= {o["server"] for o in proxies}, (line, proxies)
    return ([o for o in nodes if o["server"] not in good],
            [o for o in proxies if o["server"] not in good])


def test_zzz_one_line_that_no_client_can_use_is_left_out() -> None:
    """مقدارِ ناممکن ⇒ فقط همان نود کنار می‌رود، نه کلِ فایل."""
    vless = f"vless://{_ONE_U}@9.9.9.9:443?type=quic"
    tuic = "tuic://%s:pw@9.9.9.9:443?sni=a.example#x"
    for line in (
            _one_vmess(port=65536), _one_vmess(port="99999"), _one_vmess(port=-1),
            _one_vmess(port=10 ** 30), _one_ss("65536"), _one_ss("9" * 40),
            vless + "#x", vless + "&security=none#x", _one_vmess(net="quic", tls=""),
            tuic % _ONE_U[:-1], tuic % ("g" + _ONE_U[1:]), tuic % (_ONE_U + "%20"),
            tuic % "1111111-11111-1111-1111-111111111111", tuic % "user"):
        assert _one_bad_line_round(line)[0] == [], line
    # عددی که در int64 جا نشود clash.yaml را هم می‌شکست.
    for line in (_one_vmess(port=10 ** 30), _one_vmess(port=int("9" * 400)), _one_ss("9" * 400)):
        assert _one_bad_line_round(line) == ([], []), line
    # همان شکل‌ها با مقدارِ درست می‌مانند.
    for line, want in ((_one_vmess(port="65535"), 65535), (_one_ss("1"), 1),
                       (vless + "&security=tls&sni=a.example#x", 443),
                       (tuic % _ONE_U, 443), (tuic % _ONE_U.replace("-", ""), 443),
                       (tuic % _ONE_U.upper(), 443)):
        assert [o["server_port"] for o in _one_bad_line_round(line)[0]] == [want], line


def test_zzz_one_line_with_an_odd_character_keeps_its_node() -> None:
    """نویسهٔ عجیب ⇒ نود با همان داده در هر دو فایل می‌ماند."""
    q = "@9.9.9.9:443?security=tls&sni=a.example"
    for line, key, want in (
            (f"trojan://pa%7Fss{q}#x", "password", "pa\x7fss"),
            (_one_ss("443", "aes-128-gcm:pa\x7fss"), "password", "pa\x7fss"),
            (f"vless://{_ONE_U}{q}&type=ws&path=%2Fa%7Fb#x", "path", "/a\x7fb"),
            (f"vless://{_ONE_U}{q}&type=grpc&serviceName=a%7Fb#x", "service_name", "a\x7fb"),
            (_one_vmess(path="/a\x7fb"), "path", "/a\x7fb"),
            (_one_vmess(path="/a\ud83c"), "path", "/a\ufffd"),
            (_one_vmess(path="/\U0001F1E9"), "path", "/\U0001F1E9")):
        nodes, proxies = _one_bad_line_round(line)
        assert len(nodes) == len(proxies) == 1, (line, nodes, proxies)
        assert {**nodes[0], **nodes[0].get("transport", {})}[key] == want, (line, nodes)
    # `%`ِ ناقص در مسیرِ v2ray-plugin: Go آن را «invalid URL escape» می‌داند.
    plugin = "443/?plugin=v2ray-plugin%3Bmode%3Dwebsocket%3Bpath%3D%2Fa%25zz"
    node, = _one_bad_line_round(_one_ss(plugin))[0]
    assert node["plugin_opts"] == "mode=websocket;path=/a%25zz", node


def test_zzz_one_ss2022_key_is_written_the_way_both_clients_read_it() -> None:
    """کلیدِ بی‌`=`، یا دو کلید با chacha20، کلِ هر دو فایل را رد می‌کرد."""
    aes, chacha = "2022-blake3-aes-256-gcm", "2022-blake3-chacha20-poly1305"
    key = base64.b64encode(bytes(range(32))).decode("ascii")
    bare = urllib.parse.quote(key.rstrip("="), safe="")
    nodes, proxies = _one_bad_line_round(f"ss://{aes}%3A{bare}@9.9.9.9:443#x")
    assert [o["password"] for o in nodes + proxies] == [key, key], (nodes, proxies)
    assert converters._sanitize_ss(aes, f"{key.rstrip('=')}:{key}") == (aes, f"{key}:{key}")
    assert converters._sanitize_ss(chacha, key) == (chacha, key)
    assert converters._sanitize_ss(chacha, f"{key}:{key}") is None
    for bad in (key + "=", " " + key, key[:-1] + "!", key[:20] + "-" + key[21:]):
        assert converters._sanitize_ss(aes, bad) is None, bad


def test_zzz_one_huge_alter_id_stays_inside_what_both_clients_read() -> None:
    for aid, want in ((10 ** 30, 65535), (1e308, 65535), (-(10 ** 30), 0), (64, 64), ("1", 1)):
        nodes, proxies = _one_bad_line_round(_one_vmess(aid=aid))
        assert [o["alter_id"] for o in nodes] == [want], (aid, nodes)
        assert [o["alterId"] for o in proxies] == [want], (aid, proxies)


def test_zzz_one_half_emoji_does_not_kill_the_script() -> None:
    """`"\\ud83c"`ِ تنها در هر فیلدِ vmess: پیش از اصلاح add/id/path/net اسکریپت را با
    UnicodeEncodeError می‌کشت. جفتِ سالم و `\\\\ud83c` باید دست‌نخورده بمانند."""
    for field in ("ps", "add", "id", "path", "net", "host", "sni", "type", "scy", "fp",
                  "alpn", "tls", "aid", "port", "mode", "extra"):
        for bad in ("\ud83c", "a\udde9b", "\udde9\ud83c"):
            line = _one_vmess(**{field: bad})
            _one_bad_line_round(line)
            # بدنه‌ای با نویسهٔ بیرون از الفبا را فقط مبدل (سهل‌گیر) می‌خواند، نه core.
            _one_bad_line_round(line.replace("vmess://", "vmess://!"))
    # `extra`ِ xhttp یک JSONِ جداست که فقط برای Clash خوانده می‌شود.
    extra = "%7B%22xPaddingBytes%22%3A%22%5Cud83c%22%7D"
    proxy, = _one_bad_line_round(f"vless://{_ONE_U}@9.9.9.9:443?type=xhttp&security=tls"
                                 f"&sni=a.example&path=%2Fa&extra={extra}#x")[1]
    assert proxy["xhttp-opts"]["x-padding-bytes"] == "\ufffd", proxy
    for text, want in ((r'"\ud83c\udde9"', r'"\ud83c\udde9"'), (r'"\\ud83c"', r'"\\ud83c"'),
                       (r'"\uD83C"', r'"\ufffd"'), (r'"\\\ud83c"', r'"\\\ufffd"'),
                       (r'"\udde9\ud83c\udde9"', r'"\ufffd\ud83c\udde9"'), ("x", "x")):
        assert core.fix_lone_surrogates(text) == want, text



# ══════════════════════════════════════════════════════════════════════════════
# Meta Ready — `metaready.py` (Muse و سرویس‌های Meta، کنارِ گامِ گوگل)
# ══════════════════════════════════════════════════════════════════════════════
# پایهٔ هر آزمون یک سنجشِ زنده (۲۰۲۶-۱۲-۲۲/۲۳) یا یک راهِ شکستِ واقعی است؛
# شرح در docstringِ `scripts/metaready.py`.

import metaready  # noqa: E402
import musebook  # noqa: E402

#: برشِ واقعیِ `www.whatsapp.com/contact` (کپیِ عینی؛ شناسهٔ نشست عوض شده).
_MR_PAGE = (b'7234],["MDCAutoLogging",[],{sessionId:"0abcDEFghij",origHttpReferrer:null,'
            b'origRequestUri:"https://www.whatsapp.com/contact",rtwIp:"",delocalizedUrl:null,'
            b'ipCountry:"DE"},7749],["cr:844180",["TimeSpentImmediateActiveSecondsL')
_MR_NOW = 1_800_000_000.0
#: دفتری که خروجیِ همهٔ آزمون‌های این بخش را راه می‌دهد؛ آزمون‌های `mb` رأی‌ها را می‌سنجند.
_MR_OPEN = musebook.build("2026-12-28", {"9.9.9.0/24": [1, 0], "8.8.8.0/24": [1, 0]})


def _mr_ep(**over: str) -> str:
    return "; ".join(f"{googleready.xk_label(u)}={over.get(n, 'ok(300ms)')}"
                     for n, u, _ in metaready.PANEL)


def _mr_rounds(*per_round, ip="9.9.9.9"):
    """مثلِ `_gr_rounds`، با ستونِ `ip`ِ واقعیِ `--rip`."""
    seq = list(per_round)

    def fn(lines, limit):
        cur = seq.pop(0)
        return {L: {"endpoints": cur[L], "ip": ip} for L in lines if L in cur}
    return fn


def _mr_all_ok(n: int = 2, **kw):
    return _mr_rounds(*[{L: _mr_ep() for L in _GR_LINKS}] * n, **kw)


def _mr_test(root: str, **kw):
    """`metaready.test` بی شبکه: همه‌چیز سالم است مگر آنچه `kw` عوض کند."""
    kw.setdefault("reference", _gr_ref_ok)
    kw.setdefault("round_fn", _mr_all_ok())
    kw.setdefault("region_fn", _gr_geo())
    kw.setdefault("muse", _MR_OPEN)
    kw.setdefault("clock", lambda: _MR_NOW)
    return metaready.test(root, os.path.join(root, metaready.WORK_DIR), **kw)


def _mr_finish(root: str, **kw):
    kw.setdefault("alive", lambda work: False)
    return metaready.finish(root, os.path.join(root, metaready.WORK_DIR), **kw)


def _mr_json(root: str, name: str) -> dict:
    with open(os.path.join(root, name), encoding="utf-8") as fh:
        return json.load(fh)


def test_zzz_mr_panel_is_a_control_and_five_robots_files() -> None:
    """robots.txt تنها فایلی است که هر سایت برای برنامه‌های خودکار می‌گذارد."""
    names = [n for n, _, _ in metaready.PANEL]
    assert names == ["control", "muse", "meta_ai", "facebook", "instagram", "whatsapp"], names
    assert metaready.PANEL[0] is googleready.CONTROL, "the control must be probed first"
    assert all(u.startswith("https://") and u.endswith("/robots.txt")
               for _, u, _ in metaready.SERVICES), metaready.SERVICES
    labels = [googleready.xk_label(u) for _, u, _ in metaready.PANEL]
    assert len(set(labels)) == len(labels) and "muse.ai" in labels, labels


def test_zzz_mr_end_to_end_through_realtest_with_a_fake_binary() -> None:
    """پنلِ Meta (نه گوگل) به ابزار می‌رسد و با برچسب‌های خودش داوری می‌شود."""
    a, b, c = _GR_LINKS
    csv_text = _l3_csv(_l3_row(link=a, endpoints=_mr_ep()),
                       _l3_row(link=b, endpoints=_mr_ep(muse="status403")),
                       _l3_row(link=c, endpoints=_gr_ep()))      # پاسخِ پنلِ گوگل
    with _FakeXk(csv_text=csv_text) as fx:
        old, realtest.XK_BIN = realtest.XK_BIN, fx.binary
        try:
            rows = metaready.default_round([a, b, c], 60)
        finally:
            realtest.XK_BIN = old
        argv = fx.argv()
    assert argv[argv.index("--test-urls") + 1] == ",".join(u for _, u, _ in metaready.PANEL)
    v = googleready.classify_rounds([a, b, c], [rows], panel=metaready.PANEL)
    assert v["ready"] == [a] and v["fail"] == [b, c], v
    assert v["per_service"]["muse"]["fail_outcomes"] == {"status403": 1, "absent": 1}, v


def test_zzz_mr_region_parser_reads_metas_country_only() -> None:
    P = metaready.parse_region
    assert P(_MR_PAGE) == "DE"
    assert P(_MR_PAGE + _MR_PAGE) == "DE"
    assert P(b'{"ipCountry": "BR"}') == "BR"
    assert P(_MR_PAGE + b',ipCountry:"US"') is None, "two different answers are no answer"
    for bad in (b"", b"<html>blocked</html>", b"ipCountry:null", b'ipCountry:"de"',
                b'ipCountry:"DEU"', b'ipCountry:""', b'shipCountry:"US"'):
        assert P(bad) is None, bad


def test_zzz_mr_muse_country_allowlist_invariants() -> None:
    """۴۹ کشورِ صفحهٔ رسمیِ Meta (۲۰۲۶-۱۲-۱۰) و اسرائیل (۲۰۲۶-۱۲-۱۷)."""
    codes = metaready.MUSE_COUNTRIES
    eu = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split())
    assert len(codes) == 50 and all(re.fullmatch(r"[A-Z]{2}", c) for c in codes)
    assert len(eu) == 27 and eu < codes
    for present in ("US", "CA", "MX", "BR", "GB", "CH", "JP", "KR", "SG", "HK", "TW", "AE", "SA", "IL"):
        assert present in codes, present
    for absent in ("IR", "RU", "CN", "BY", "UA", "TR", "PH", "TH", "VN", "ZA", "IN"):
        assert absent not in codes, absent


def test_zzz_mr_region_page_is_fetched_compressed_with_its_own_size_limit() -> None:
    """۳۴ به‌جای ۱۹۰ کیلوبایت؛ و سقفِ ۲۵۶ کیلوبایتیِ گوگل برای این صفحه تنگ است."""
    import stat
    import tempfile
    with tempfile.TemporaryDirectory(prefix="mr_curl_") as d:
        fake = os.path.join(d, "curl")
        with open(fake, "w", encoding="utf-8") as fh:
            fh.write('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        old, os.environ["PATH"] = os.environ["PATH"], d + os.pathsep + os.environ["PATH"]
        try:
            region = metaready._fetch_region("socks5h://p", metaready.REGION_URL, 20).decode().split("\n")
            google = googleready._curl_fetch("socks5h://p", googleready.GEO_URL, 20).decode().split("\n")
        finally:
            os.environ["PATH"] = old
    assert "--compressed" in region and region[region.index("-x") + 1] == "socks5h://p", region
    last = len(region) - 1 - region[::-1].index("--max-filesize")
    assert int(region[last + 1]) >= 500_000, "curl uses the last limit"
    assert google[:-1] == ["-s", "--max-time", "20", "--max-filesize", "262144", "-x", "socks5h://p",
                           googleready.GEO_URL], "the Google request must stay as it was"


def test_zzz_mr_probe_stops_after_two_equal_answers_and_forgives_one_failure() -> None:
    """از ۶۰۰ کانفیگ، ۷۲ تا فقط یکی از دو خواندنشان موفق بود؛ دو خواندنِ موفق
    هرگز با هم اختلاف نداشتند (۰ از ۵۱۰)."""
    import socket as _socket
    import stat
    import tempfile
    with tempfile.TemporaryDirectory(prefix="mr_probe_") as d:
        alive = os.path.join(d, "xk_alive")
        with open(alive, "w", encoding="utf-8") as fh:
            fh.write("#!" + sys.executable + "\n"
                     "import socket, sys, time, re\n"
                     "port = int(re.search(r':(\\d+)#', sys.argv[sys.argv.index('-I') + 1]).group(1))\n"
                     "s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
                     "s.bind(('127.0.0.1', port)); s.listen(5)\n"
                     "time.sleep(60)\n")
        os.chmod(alive, os.stat(alive).st_mode | stat.S_IEXEC)

        def ask(*answers):
            seen = []

            def fetch(proxy_url, url, timeout):
                assert url == metaready.REGION_URL and proxy_url.endswith(f":{port}"), (url, port)
                seen.append(1)
                cc = answers[len(seen) - 1]
                return None if cc is None else _MR_PAGE.replace(b'"DE"', b'"' + cc.encode() + b'"')
            old = metaready._fetch_region, realtest.XK_BIN, metaready.REGION_PORT_BASE
            with _socket.socket() as t:
                t.bind(("127.0.0.1", 0))
                port = t.getsockname()[1]
            metaready._fetch_region, realtest.XK_BIN, metaready.REGION_PORT_BASE = fetch, alive, port
            try:
                got = metaready.read_regions(["vless://x@1.2.3.4:443#a"], 0.0, lambda: _MR_NOW)
            finally:
                metaready._fetch_region, realtest.XK_BIN, metaready.REGION_PORT_BASE = old
            return got["vless://x@1.2.3.4:443#a"]["gl"], len(seen)
        assert ask("US", "US", "RU") == ("US", 2), "two good answers are enough"
        assert ask("US", None, "US") == ("US", 3), "one lost answer must not drop the config"
        assert ask("TR", "US", "US") == ("TR", 1), "one country without Muse decides, Gemini or not"
    google = range(googleready.GEO_PORT_BASE, googleready.GEO_PORT_BASE + googleready.GEO_WORKERS)
    assert metaready.REGION_PORT_BASE not in google and googleready.GEO_PORT_BASE not in range(
        metaready.REGION_PORT_BASE, metaready.REGION_PORT_BASE + metaready.REGION_WORKERS), \
        "both steps run at the same time"


def test_zzz_mr_only_muse_countries_are_published_and_unknown_is_left_out() -> None:
    import tempfile
    a, b, c = _GR_LINKS
    with tempfile.TemporaryDirectory(prefix="mr_") as root:
        _gr_tree(root)
        block = _mr_test(root, region_fn=_gr_geo({a: "US", b: "RU", c: None}))
        assert (block["status"], block["panel_ready"], block["ready"]) == ("published", 3, 1), block
        g = block["geo"]
        assert (g["kept_by_country"], g["dropped_unsupported_country"], g["dropped_unknown"],
                g["not_read"]) == ({"US": 1}, {"RU": 1}, {"fetch_failed": 1}, {"fetch_failed": 1}), g
        assert _mr_finish(root)["status"] == "published"
        mdir = os.path.join(root, "meta")
        assert sorted(os.listdir(mdir)) == ["clash.yaml", "configs.txt", "configs_base64.txt", "singbox.json"]
        body = open(os.path.join(mdir, "configs.txt"), encoding="utf-8").read()
        assert a in body and b not in body and c not in body
        assert "META READY — 1 configs" in body and "https://muse.ai/robots.txt" in body
        assert "does NOT" in body and "18+" in body, "the limits belong in the file itself"
        assert lkg._header_tested(os.path.join(mdir, "configs.txt")), "the real test time is part of the header"
        idx = _mr_json(root, "index.json")
        assert idx["cascade_categories"]["meta"]["unique"] == 1
        assert idx["cascade_categories"]["meta"]["files"]["clash_yaml"] == "https://p/x/meta/clash.yaml"
        assert idx["cascade_categories"]["verified"] == {"unique": 3}, "must not touch its siblings"
        h = _mr_json(root, "health.json")
        assert h["meta"]["ready"] == 1 and "cascade" in h and "google" not in h


def test_zzz_mb_the_measured_book_is_sound() -> None:
    """دادهٔ واقعیِ مخزن: شبکه‌های یکتا و نرمال، شمارشِ درست، و تاریخی که خوانده می‌شود."""
    import datetime
    import ipaddress
    with open(musebook.PATH, encoding="utf-8") as fh:
        doc = json.load(fh)
    nets = doc["networks"]
    assert sorted(doc) == ["addresses", "exact", "let_in", "measured_at", "networks"]
    assert datetime.date.fromisoformat(doc["measured_at"]) >= datetime.date(2026, 12, 28)
    assert sum(a + b for a, b in nets.values()) == doc["addresses"] >= 500
    assert sum(a for a, _ in nets.values()) == doc["let_in"] >= 100
    for net, (good, bad) in nets.items():
        parsed = ipaddress.ip_network(net)
        assert str(parsed) == net and parsed.is_global, net
        assert parsed.prefixlen == {4: 24, 6: 48}[parsed.version], net
        assert min(good, bad) >= 0 and good + bad > 0, net
    own: dict = {}
    for ip, yes in doc["exact"].items():
        assert str(ipaddress.ip_address(ip)) == ip and yes in (0, 1), ip
        own.setdefault(musebook._prefix(ip, 48 if ":" in ip else 24), [0, 0])[1 - yes] += 1
    assert own == {net: rows for net, rows in nets.items() if all(rows)}, \
        "every address of a divided network has its own answer, and nobody else needs one"
    book = musebook.load()
    assert book.measured_at == doc["measured_at"]
    assert {musebook.lets_in(n.split("/")[0], book) for n in nets} == {True, False}
    assert all(musebook.lets_in(ip, book) is bool(yes) for ip, yes in doc["exact"].items())


def test_zzz_mb_the_nearest_measured_network_decides() -> None:
    book = musebook.build("d", {
        "20.0.0.0/24": [1, 0], "20.0.1.0/24": [0, 1], "20.0.2.0/24": [3, 2], "20.0.3.0/24": [1, 1],
        "20.0.64.0/24": [2, 0], "20.0.66.0/24": [1, 1], "20.0.96.0/24": [1, 0],
        "2a01:10:20::/48": [1, 0], "2a01:10:21::/48": [0, 1]})
    for ip, want, why in (
            ("20.0.0.77", True, "a measured neighbour is enough inside a /24"),
            ("20.0.1.77", False, "the /24 outranks the friendlier /20 around it"),
            ("20.0.2.9", True, "3 of 5 is the lowest share that still counts"),
            ("20.0.3.9", False, "an even split is not enough"),
            ("20.0.4.9", False, "/20: 5 of 9 is below three quarters"),
            ("20.0.65.9", True, "/20: 3 of 4, added up over two networks, is just enough"),
            ("20.0.97.9", None, "/20: one address is not enough"),
            ("21.0.0.9", None, "never measured"),
            ("2a01:10:20:ffff::1", True, "IPv6 is judged by its /48"),
            ("2a01:10:21::1", False, "IPv6 waitlist"), ("2a01:10:22::1", None, "IPv6 neighbour"),
            ("null", None, "xray-knife could not see the exit"), ("", None, "no exit")):
        assert musebook.lets_in(ip, book) is want, (ip, why)


def test_zzz_mb_a_measured_address_outranks_its_network() -> None:
    """بازهٔ خوب هم خروجیِ بد دارد: ۴۸ از ۵۹۷ پیش‌بینی همین‌طور غلط از آب درآمد."""
    book = musebook.build("d", {"20.0.0.0/24": [9, 1], "2a01:10:20::/48": [2, 1]},
                          {"20.0.0.7": 0, "20.0.0.8": 1, "2a01:10:20::7": 0})
    for ip, want in (("20.0.0.7", False), ("20.0.0.8", True), ("20.0.0.9", True), ("2a01:10:20::7", False),
                     ("2A01:0010:0020:0::7", False), ("2a01:10:20::8", True)):
        assert musebook.lets_in(ip, book) is want, ip


def test_zzz_mb_select_keeps_the_order_and_counts_every_reason() -> None:
    book = musebook.build("2026-12-28", {"20.0.0.0/24": [2, 0], "20.0.1.0/24": [0, 2]})
    links = ["e", "a", "b", "c", "d", "f", "g"]
    ips = {"a": ["20.0.0.1"], "b": ["20.0.1.1"], "c": ["20.0.0.1", "20.0.1.1"], "d": ["99.0.0.1"],
           "e": ["20.0.0.2", "20.0.0.3"], "f": [], "x": ["20.0.0.1"]}
    kept, report = musebook.select(links, ips, book)
    assert kept == ["e", "a"], "the order of the input stays, and every seen exit must be let in"
    assert report == {"measured_at": "2026-12-28", "let_in": 2, "left_out_waitlist": 2,
                      "left_out_not_measured": 3}
    assert musebook.select(["h"], {"h": ["20.0.0.1", "99.0.0.1"]}, book)[1]["left_out_not_measured"] == 1


def test_zzz_mb_meta_lists_only_networks_past_the_waitlist() -> None:
    import tempfile
    a, b, c = _GR_LINKS
    exits = {a: "20.0.0.5", b: "20.0.1.5", c: "20.0.0.6"}

    def rounds(lines, limit):
        return {L: {"endpoints": _mr_ep(), "ip": exits[L]} for L in lines}
    book = musebook.build("2026-12-28", {"20.0.0.0/24": [1, 0], "20.0.1.0/24": [0, 1]})
    with tempfile.TemporaryDirectory(prefix="mr_") as root:
        _gr_tree(root)
        block = _mr_test(root, round_fn=rounds, muse=book)
        assert (block["status"], block["ready"]) == ("published", 2), block
        assert block["geo"]["kept_by_country"] == {"US": 3}, "the country alone would have kept all three"
        assert _mr_finish(root)["status"] == "published"
        body = open(os.path.join(root, "meta", "configs.txt"), encoding="utf-8").read()
        assert body.index(a) < body.index(c) and b not in body
        assert "waitlist" in body and "(measured 2026-12-28)" in body, "the reader learns how old the answer is"
        assert _mr_json(root, "health.json")["meta"]["muse_sign_up"] == {
            "measured_at": "2026-12-28", "let_in": 2, "left_out_waitlist": 1, "left_out_not_measured": 0}
    import inspect
    assert "musebook.load()" in inspect.getsource(metaready.test), "without an injected book the measured one is used"


def test_zzz_mb_a_refusal_by_the_control_has_no_say_in_the_muse_verdict() -> None:
    """Cloudflare بیش از نیمی از خروجی‌ها را رد می‌کند؛ از همان‌ها ۶۷٪ به Muse راه می‌دادند، از بقیه ۳۵٪."""
    import tempfile
    links = [f"trojan://pw@192.0.2.{i}:443?security=tls&sni=s{i}.example.com#n{i}" for i in range(8)]
    good = {L: _mr_ep() for L in links}
    refused = dict(good, **{L: _mr_ep(control="status403") for L in links[:6]})
    exits = {L: f"20.0.{i % 2}.{i + 1}" for i, L in enumerate(links)}
    seq = [good, refused]

    def rounds(lines, limit):
        cur = seq.pop(0)
        return {L: {"endpoints": cur[L], "ip": exits[L]} for L in lines}
    book = musebook.build("2026-12-28", {"20.0.0.0/24": [3, 0], "20.0.1.0/24": [0, 3]})
    with tempfile.TemporaryDirectory(prefix="mr_") as root:
        _gr_tree(root, links)
        block = _mr_test(root, round_fn=rounds, muse=book)
        assert (block["status"], block["ready"], block["unknown"]) == ("published", 4, 0), block
        assert block["refused_by_control"] == 6 and block["panel_ready"] == block["judged"] == 8, block
        assert block["muse_sign_up"]["left_out_waitlist"] == 4, "the network decides, not Cloudflare"


def test_zzz_mr_the_background_test_writes_only_in_its_own_folder() -> None:
    """هم‌زمان با گامِ گوگل اجرا می‌شود: یک بایت هم از خروجی‌ها نباید عوض شود."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="mr_") as root:
        _gr_tree(root)
        os.makedirs(os.path.join(root, "google"))
        open(os.path.join(root, "google", "configs.txt"), "w").write("x\n")
        everything = ["verified", "google", "index.json", "health.json"]
        before = _lkg_tree_md5(root, everything)
        assert _mr_test(root)["status"] == "published"
        assert _lkg_tree_md5(root, everything) == before
        assert sorted(os.listdir(root)) == [".cache", "google", "health.json", "index.json", "verified"]
        assert sorted(os.listdir(os.path.join(root, metaready.WORK_DIR))) == [
            metaready.BOOK_NAME, metaready.RESULT_NAME]


def test_zzz_mr_the_next_round_reads_only_what_it_does_not_know_yet() -> None:
    import tempfile
    a, b, c = _GR_LINKS
    asked: list = []
    quota = metaready.REGION_REFRESH
    assert 0 < quota <= 100, "a slow background test would hold up the whole update"
    with tempfile.TemporaryDirectory(prefix="mr_") as root:
        _gr_tree(root)
        try:
            metaready.REGION_REFRESH = 0
            first = _mr_test(root, region_fn=_rb_reader({a: "US", b: "RU"}, asked))
            again = [_mr_test(root, region_fn=_rb_reader({a: "US", b: "US", c: "JP"}, asked), clock=lambda t=t: t)
                     for t in (_MR_NOW + 900, _MR_NOW + 1800)]
            assert asked == [[a, b, c], [c]], "known answers, good or bad, are not asked again"
            assert [r["ready"] for r in [first] + again] == [1, 2, 2]
            metaready.REGION_REFRESH = 1
            assert _mr_test(root, region_fn=_rb_reader({a: "US"}, asked),
                            clock=lambda: _MR_NOW + 2700)["ready"] == 2 and asked[-1] == [a], "the oldest good answer"
            metaready.REGION_REFRESH = 0
            assert _mr_test(root, region_fn=_rb_reader({a: "US"}, asked), round_fn=_mr_all_ok(ip="8.8.8.8"),
                            clock=lambda: _MR_NOW + 3600)["ready"] == 1 and asked[-1] == [a, c], \
                "a new exit IP needs a new answer"
        finally:
            metaready.REGION_REFRESH = quota


def test_zzz_mr_whatever_goes_wrong_nothing_is_published_and_the_reason_is_told() -> None:
    import tempfile

    def boom(*a, **k):
        raise realtest.XrayKnifeFailed("boom")
    cases = (
        (dict(cascade_outcome="stale"), "skipped", "cascade outcome"),
        (dict(reference=lambda: {"ok": False, "endpoints": {}}), "skipped", "reference check"),
        (dict(round_fn=boom), "failed", "round 1"),
        (dict(round_fn=_mr_rounds({}, {})), "skipped", "control failed for 3 of 3"),
        (dict(round_fn=_mr_rounds(*[{L: _mr_ep(muse="error") for L in _GR_LINKS}] * 2)),
         "empty", "no config passed every endpoint"),
        (dict(region_fn=boom), "failed", "region phase"),
        (dict(region_fn=_gr_geo(default="IR")), "empty", "Muse region"),
        (dict(region_fn=_gr_geo(default=None)), "empty", "Muse region"),
        (dict(deadline_epoch=_MR_NOW + 60), "skipped", "time budget"),
        (dict(muse=musebook.build("x", {"9.9.9.0/24": [0, 1]})), "empty", "past Muse's waitlist"),
        (dict(muse=musebook.Book("x", None, {})), "failed", "muse networks"),
    )
    for kw, status, reason in cases:
        with tempfile.TemporaryDirectory(prefix="mr_") as root:
            _gr_tree(root)
            os.makedirs(os.path.join(root, "meta"))
            open(os.path.join(root, "meta", "configs.txt"), "w").write("STALE\n")
            idx = _mr_json(root, "index.json")
            idx["cascade_categories"]["meta"] = {"unique": 9}
            json.dump(idx, open(os.path.join(root, "index.json"), "w", encoding="utf-8"))
            assert _mr_test(root, **kw)["status"] == status, (kw, status)
            block = _mr_finish(root)
            assert block["status"] == status and reason in block["reason"], (reason, block)
            assert not os.path.exists(os.path.join(root, "meta")), reason
            assert "meta" not in _mr_json(root, "index.json")["cascade_categories"], reason
            assert _mr_json(root, "health.json")["meta"]["reason"], reason


def test_zzz_mr_a_starved_runner_never_shrinks_the_list() -> None:
    """کنترلِ ناموفق برای بیش از یک‌چهارمِ کانفیگ‌ها نشانهٔ ماشین است، نه کانفیگ‌ها."""
    import tempfile
    links = [f"trojan://pw@192.0.2.{i}:443?security=tls&sni=s{i}.example.com#n{i}" for i in range(8)]
    for bad, status, ready in ((2, "published", 6), (3, "skipped", 0)):
        with tempfile.TemporaryDirectory(prefix="mr_") as root:
            _gr_tree(root, links)
            good = {L: _mr_ep() for L in links}
            starved = dict(good, **{L: _mr_ep(control="error") for L in links[:bad]})
            block = _mr_test(root, round_fn=_mr_rounds(good, starved))
            assert (block["status"], block["ready"], block["unknown"]) == (status, ready, bad), block
            assert ("control failed" in block["reason"]) == (status == "skipped"), block["reason"]


def test_zzz_mr_finish_waits_for_the_test_and_never_hangs() -> None:
    import tempfile
    for case, status, reason, naps in (("late", "published", "", 3), ("dead", "failed", "without a result", 0),
                                       ("slow", "failed", "in time", 5), ("corrupt", "failed", "be read", 0)):
        with tempfile.TemporaryDirectory(prefix="mr_") as root:
            _gr_tree(root)
            result = os.path.join(root, metaready.WORK_DIR, metaready.RESULT_NAME)
            _mr_test(root)
            parked = result + ".parked"
            os.replace(result, parked)
            if case == "corrupt":
                open(result, "w").write("{half")
            now = [_MR_NOW]
            slept = []

            def sleep(seconds):
                slept.append(seconds)
                now[0] += seconds
                if case == "late" and len(slept) == 3:
                    os.replace(parked, result)
            block = _mr_finish(root, alive=lambda work: case in ("late", "slow"), sleep=sleep,
                               clock=lambda: now[0], deadline_epoch=_MR_NOW + 5)
            assert block["status"] == status and reason in block.get("reason", ""), (case, block)
            assert len(slept) == naps, (case, slept)
            assert os.path.isdir(os.path.join(root, "meta")) == (status == "published"), case


def test_zzz_mr_the_result_of_an_earlier_run_is_never_published() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="mr_") as root:
        _gr_tree(root)
        assert _mr_test(root)["status"] == "published"

        def killed(lines, limit):
            raise KeyboardInterrupt                 # پروسه وسطِ آزمون کشته شد
        try:
            _mr_test(root, round_fn=killed)
        except KeyboardInterrupt:
            pass
        assert _mr_finish(root)["status"] == "failed"
        assert not os.path.exists(os.path.join(root, "meta"))


def test_zzz_mr_a_real_background_process_is_seen_alive_and_then_gone() -> None:
    import subprocess as _sp
    import tempfile
    with tempfile.TemporaryDirectory(prefix="mr_") as work:
        assert metaready._alive(work) is False
        p = _sp.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=_sp.PIPE)
        try:
            open(os.path.join(work, metaready.PID_NAME), "w").write(str(p.pid))
            assert metaready._alive(work) is True
        finally:
            p.communicate()
        assert metaready._alive(work) is False


def test_zzz_mr_reference_needs_every_service_and_a_readable_country() -> None:
    def table(body=b"User-agent: *\n", code=200, broken=()):
        failed = []

        def fetch(url, timeout):
            if url in broken and url not in failed:
                failed.append(url)
                raise OSError("reset")
            return (204, b"") if url.endswith("generate_204") else (code, body)
        return fetch
    R = metaready.reference_check
    page = (lambda proxy, url, timeout: _MR_PAGE)
    muse = metaready.SERVICES[0][1]
    assert R(table(), page)["ok"] is True
    assert R(table(broken=(muse,)), page)["ok"] is True, "one reset is retried"
    assert R(table(broken=(muse,)), page, attempts=1)["endpoints"]["muse"]["ok"] is False
    assert R(table(code=429), page)["ok"] is False
    assert R(table(body=b"<html>portal</html>"), page)["ok"] is False
    for body in (None, b"<html>changed</html>"):
        rep = R(table(), lambda proxy, url, timeout: body)
        assert rep["ok"] is False and rep["endpoints"]["region"]["ok"] is False, rep


def test_zzz_mr_cli_reports_failure_by_exit_code() -> None:
    import contextlib
    import io as _io
    import tempfile
    with tempfile.TemporaryDirectory(prefix="mr_") as root:
        _gr_tree(root)
        work = os.path.join(root, "w")
        with contextlib.redirect_stdout(_io.StringIO()):
            rc = metaready._main(["test", "--out", root, "--work", work, "--cascade-outcome", "stale"])
            assert rc == 0 and not os.path.exists(os.path.join(work, metaready.PID_NAME))
            assert metaready._main(["finish", "--out", root, "--work", work]) == 0
            assert _mr_json(root, "health.json")["meta"]["status"] == "skipped"
            assert metaready._main(["finish", "--out", root, "--work", os.path.join(root, "none")]) == 1


def test_zzz_mr_lkg_settles_meta_by_its_own_report() -> None:
    """فایل‌ها در هر دو حالت کامل‌اند؛ تنها گزارشِ خودِ Meta داور است، نه گزارشِ گوگل."""
    import contextlib
    import io as _io
    import tempfile
    for status, state in (("published", "fresh"), ("failed", "stale")):
        with tempfile.TemporaryDirectory(prefix="mr_lkg_") as r:
            _lkg_round(r, "old", 4, lkg.utc_now() - _lkg_dt.timedelta(minutes=30))
            before = _lkg_tree_md5(r, ["meta"])
            with contextlib.redirect_stdout(_io.StringIO()):
                assert lkg._main(["stash", "--set", "meta", "--out", r]) == 0
                assert not os.path.exists(os.path.join(r, "meta")) and os.path.isdir(os.path.join(r, "google"))
                _lkg_round(r, "new", 5, lkg.utc_now())
                h = _mr_json(r, "health.json")
                h["meta"], h["google"] = {"status": status, "reason": "x"}, {"status": "published"}
                json.dump(h, open(os.path.join(r, "health.json"), "w"))
                assert lkg._main(["settle", "--set", "meta", "--out", r, "--github-output", ""]) == 0
            h = _mr_json(r, "health.json")
            assert h["freshness"]["meta"]["state"] == state, h["freshness"]
            assert (_lkg_tree_md5(r, ["meta"]) == before) == (state == "stale")
            assert ("meta_attempt" in h) == (state == "stale"), h


def test_zzz_mr_workflow_tests_beside_google_and_publishes_after_it() -> None:
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    ids = [s.get("id") for s in steps]
    at = ids.index
    save = next(i for i, s in enumerate(steps) if s["name"] == "🗺️ Save Meta region readings")
    load = next(i for i, s in enumerate(steps) if s["name"] == "🗺️ Restore Meta region readings")
    gate = next(i for i, s in enumerate(steps) if "validate.py" in (s.get("run") or ""))
    order = [at("settle_cascade"), load, at("meta_test"), at("google"), at("settle_google"), at("meta"),
             at("settle_meta"), save, gate]
    assert order == sorted(order) and at("meta") + 1 == at("settle_meta"), order
    for i in order[1:3] + order[5:8]:
        assert steps[i].get("continue-on-error") is True, steps[i]["name"]
    bg = steps[at("meta_test")]
    assert bg["env"]["CASCADE_OUTCOME"] == steps[at("google")]["env"]["CASCADE_OUTCOME"]
    assert "nohup nice -n 19 python scripts/metaready.py test " in bg["run"], "must yield the CPU to Google"
    offset = {k: int(re.search(r"JOB_STARTED_EPOCH \+ (\d+)", steps[at(k)]["run"]).group(1))
              for k in ("meta_test", "google", "meta")}
    assert offset["meta_test"] < offset["google"] == offset["meta"], offset
    # `finish` باید پیش از مهلتِ خودِ گام تمام شود، و فقط یک نویسنده در کار باشد
    assert 300 + int(steps[at("meta")]["timeout-minutes"]) * 60 >= offset["meta"]
    assert "metaready.py finish" in steps[at("meta")]["run"]
    settle = steps[at("settle_meta")]
    assert "always()" in settle["if"] and ".cache/lkg/meta/files/meta" in settle["run"]
    assert any("lkg.py stash --set meta" in (s.get("run") or "") for s in steps)


def test_zzz_mr_workflow_start_step_returns_at_once_and_names_the_running_test() -> None:
    """
    متنِ واقعیِ گام اجرا می‌شود، با برنامه‌ای به‌جای پایتون که فقط زنده می‌ماند.

    رخ داده در تمرین: آبشارِ ناموفق ⇒ گامِ گوگل نیم‌ثانیه‌ای تمام شد و `finish` پیش
    از آن رسید که آزمون شناسه‌اش را بنویسد؛ «skipped» به‌غلط «failed» گزارش شد.
    """
    import signal
    import subprocess as _sp
    import tempfile
    import time as _time
    step = next(s for s in _gr_workflow()["jobs"]["aggregate"]["steps"] if s.get("id") == "meta_test")
    with tempfile.TemporaryDirectory(prefix="mr_") as d:
        fake = os.path.join(d, "bin", "python")
        os.makedirs(os.path.dirname(fake))
        with open(fake, "w", encoding="utf-8") as fh:
            fh.write('#!/bin/sh\necho "$@" > args.tmp && mv args.tmp args\nexec sleep 60\n')
        os.chmod(fake, 0o755)
        env = dict(os.environ, PATH=os.path.dirname(fake) + os.pathsep + os.environ["PATH"],
                   CASCADE_OUTCOME="stale", JOB_STARTED_EPOCH="1000")
        _sp.run(["bash", "-e", "-c", step["run"]], cwd=d, env=env, check=True, timeout=30)
        work = os.path.join(d, metaready.WORK_DIR)
        assert metaready._alive(work), "finish must know at once that a test is on its way"
        pid = int(open(os.path.join(work, metaready.PID_NAME), encoding="ascii").read())
        try:
            args = os.path.join(d, "args")
            until = _time.monotonic() + 20
            while not os.path.exists(args) and _time.monotonic() < until:
                _time.sleep(0.02)
            assert open(args, encoding="utf-8").read().split() == [
                "scripts/metaready.py", "test", "--out", ".", "--cascade-outcome", "stale",
                "--deadline-epoch", "1960"]
            assert _sp.run(["ps", "-o", "ni=", "-p", str(pid)], capture_output=True,
                           text=True).stdout.strip() == "19", "the recorded pid is the test itself"
        finally:
            os.kill(pid, signal.SIGKILL)


def test_zzz_rb_workflow_keeps_both_books_between_runs() -> None:
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    ids = [s.get("id") for s in steps]
    for tier, path, reads, settled in (
            ("Google", googleready.BOOK_PATH, "google", "settle_google"),
            ("Meta", f"{metaready.WORK_DIR}/{metaready.BOOK_NAME}", "meta_test", "settle_meta")):
        at = {verb: next(i for i, s in enumerate(steps) if s["name"] == f"🗺️ {verb} {tier} region readings")
              for verb in ("Restore", "Save")}
        assert at["Restore"] < ids.index(reads) < ids.index(settled) < at["Save"], (tier, at)
        load, save = steps[at["Restore"]], steps[at["Save"]]
        assert load.get("continue-on-error") is save.get("continue-on-error") is True, tier
        assert load["with"]["path"] == save["with"]["path"] == path, "only the book, never another working file"
        key = save["with"]["key"]
        assert "github.run_id" in key and "github.run_attempt" in key, "cache keys can never be written twice"
        assert key.startswith(load["with"]["restore-keys"].strip()) and key.startswith(tier.lower())
        assert load["uses"].startswith("actions/cache/restore@") and save["uses"].startswith("actions/cache/save@")
        assert path in save["if"], "no book, nothing to save"


def test_zzz_mr_workflow_publishes_and_classifies_meta_as_output() -> None:
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    pub = [s for s in steps if (s.get("name") or "").startswith("🚀 Publish")][0]["run"]
    assert "meta" in re.search(r'OUTPUT_PATHS="([^"]+)"', pub).group(1).split(), \
        "meta/ would be silently dropped"
    assert "meta/*) return 0" in pub, "meta/* counted as source would loop the publish retry"
    assert "meta" in validate.OPTIONAL_CATEGORIES and "meta" not in validate.CORE_CATEGORIES


def test_zzz_mr_job_summary_tells_the_state_of_both_service_tiers() -> None:
    import subprocess as _sp
    import tempfile
    code = _summary_cascade_snippet()
    per = {"muse": {"all_ok": 7, "all_fail": 0, "mixed": 1, "fail_outcomes": {"error": 1}}}
    full = {"status": "published", "judged": 8, "ready": 6, "ready_pct_of_judged": 75.0, "fail": 1,
            "unknown": 2, "input": 10, "panel_ready": 7, "per_service": per, "seconds": 3.5,
            "per_round_seconds": [1.0, 2.0]}
    meta = dict(full, geo={"dropped_unsupported_country": {"RU": 1}, "dropped_unknown": 0, "read_now": 4,
                           "seconds": 1},
                muse_sign_up={"measured_at": "2026-12-28", "let_in": 6, "left_out_waitlist": 3,
                              "left_out_not_measured": 2})
    google = dict(full, geo={"dropped_unsupported_country": {}, "dropped_unknown": {"deadline": 3},
                             "retried": 2, "seconds": 1})

    def show(doc):
        with tempfile.TemporaryDirectory(prefix="mr_sum_") as d:
            json.dump(doc, open(os.path.join(d, "health.json"), "w"))
            p = _sp.run([sys.executable, "-c", code], cwd=d, capture_output=True, text=True, timeout=60)
            assert p.returncode == 0, p.stderr
            return p.stdout
    out = show({"google": google, "meta": meta})
    assert "🟢 Google Ready — published" in out and "🔵 Meta Ready — published" in out, out
    assert "| muse | 7 | 0 | 1 |" in out and "read now 4" in out and "retried 2" in out, out
    assert out.count("Muse sign-up") == 1, "only the Meta tier has it"
    assert "exits let in 6 · waitlist 3 · not measured 2 (networks measured 2026-12-28)" in out, out
    out = show({"meta": dict(meta, stale=True, tested_at="T"), "meta_attempt": {"status": "failed", "reason": "why"}})
    assert "serving last-known-good (tested T) · this round: failed (why)" in out and "Google" not in out, out
    assert "Meta Ready — skipped (r)" in show({"meta": {"status": "skipped", "reason": "r"}})



# ══════════════════════════════════════════════════════════════════════════════
# دفترِ کشورها — `regionbook.py` (مشترکِ Google Ready و Meta Ready)
# ══════════════════════════════════════════════════════════════════════════════

import regionbook  # noqa: E402

_RB_SOURCE = "https://who.example/"
_RB_ALLOWED = frozenset({"US", "JP"})


def _rb_reader(answers, asked):
    """خواننده‌ای که پرسش‌ها را در `asked` نگه می‌دارد؛ کشورِ نبوده ⇒ خواندنِ ناموفق."""
    def read(links, deadline_epoch, clock):
        asked.append(list(links))
        return {L: {"gl": answers.get(L), "why": "ok" if answers.get(L) else "fetch_failed", "tries": 1}
                for L in links}
    return read


def _rb_resolve(root: str, links, answers, asked, *, now: float = _MR_NOW, ip: str = "1.1.1.1", refresh: int = 0):
    """`resolve` بی شبکه: همهٔ کانفیگ‌ها در هر دو دور از `ip` بیرون رفته‌اند."""
    return regionbook.resolve(
        list(links), [{L: {"ip": ip} for L in links}] * 2, path=os.path.join(root, "deep", "book.json"),
        source=_RB_SOURCE, allowed=_RB_ALLOWED, refresh=refresh, read=_rb_reader(answers, asked),
        deadline_epoch=0.0, clock=lambda: now)


def test_zzz_rb_a_reading_is_reused_until_it_expires_or_the_exit_ip_is_new() -> None:
    now, key, limit = _MR_NOW, regionbook.config_key, regionbook.MAX_AGE_SECONDS
    assert 0 < limit <= 24 * 3600, "never longer than what was measured"

    def entry(age, cc="US", ips=("1.1.1.1",)):
        return {"cc": cc, "at": now - age, "ips": list(ips)}
    book = {key(n): e for n, e in {
        "fresh": entry(60), "old": entry(limit - 60), "expired": entry(limit + 1), "future": entry(-5),
        "moved": entry(60, ips=("2.2.2.2",)), "unseen": entry(60, ips=()),
        "bad": entry(limit - 1, "RU"), "bad moved": entry(60, "RU", ("2.2.2.2",)),
        "bad expired": entry(limit + 1, "RU")}.items()}
    links = ["fresh", "old", "new", "expired", "moved", "future", "unseen", "bad", "bad moved", "bad expired"]
    ips = {n: ["1.1.1.1"] for n in links}
    missing = ["new", "expired", "moved", "future", "unseen", "bad expired"]
    assert regionbook.plan(links, ips, book, _RB_ALLOWED, 0, now) == missing
    assert regionbook.plan(links, ips, book, _RB_ALLOWED, 1, now) == missing + ["old"], "then the oldest good one"
    assert regionbook.plan(links, ips, book, _RB_ALLOWED, 9, now) == missing + ["old", "fresh"], \
        "a wrong country is not asked again before it expires"
    assert regionbook.plan(["fresh"], {"fresh": []}, book, _RB_ALLOWED, 0, now) == [], \
        "no exit IP seen this round is no reason to read again"
    assert key("vless://a@h:1?x=1#one") == key("vless://a@h:1?x=1#two") != key("vless://a@h:1?x=2#one"), \
        "the display name changes every round, the config does not"
    rounds = [{"a": {"ip": "null"}}, {"a": {"ip": "3.3.3.3"}}, {"a": {}}, {}, {"a": {"ip": "1.1.1.1"}}]
    assert regionbook.exit_ips("a", rounds) == ["1.1.1.1", "3.3.3.3"], "xray-knife writes null when it saw none"


def test_zzz_rb_every_update_refreshes_a_fixed_share_and_new_configs_never_wait() -> None:
    """بی سهمیه، همهٔ رأی‌های هم‌سن در یک دور تازه می‌شدند و همان یک دور دوباره کُند می‌شد."""
    old, new = [f"old{i}" for i in range(500)], [f"new{i}" for i in range(400)]
    book = {regionbook.config_key(L): {"cc": "US", "at": _MR_NOW - 5000 + i, "ips": []} for i, L in enumerate(old)}
    todo = regionbook.plan(old + new, {}, book, _RB_ALLOWED, 120, _MR_NOW)
    assert todo == new + old[:120], (len(todo), todo[:2], todo[-2:])
    for tier, quota in (("google", googleready.GEO_REFRESH), ("meta", metaready.REGION_REFRESH)):
        updates = regionbook.MAX_AGE_SECONDS / 900      # هر ۱۵ دقیقه یک دور
        assert quota * updates >= 1.5 * 4000, f"{tier}: a list of today's size would expire before its turn"


def test_zzz_rb_one_wrong_country_keeps_a_config_out_for_a_day() -> None:
    """
    سنجش: همان کانفیگ در یک نشست `PL RU PL` و نیم ساعت بعد `PL PL PL` داد (دو IPِ
    خروجی). بی این قاعده، بختِ سه خواندنِ خوب آن را ساعت‌ها در فهرست نگه می‌داشت.
    """
    import tempfile
    asked: list = []
    with tempfile.TemporaryDirectory(prefix="rb_") as root:
        assert _rb_resolve(root, ["x"], {"x": "RU"}, asked)[0] == []
        for hours, ip in ((1, "1.1.1.1"), (12, "2.2.2.2"), (24, "1.1.1.1")):
            ready, geo = _rb_resolve(root, ["x"], {"x": "US"}, asked, now=_MR_NOW + hours * 3600, ip=ip, refresh=9)
            assert ready == [] and geo["dropped_unsupported_country"] == {"RU": 1}, (hours, geo)
        assert asked == [["x"]]
        assert _rb_resolve(root, ["x"], {"x": "US"}, asked, now=_MR_NOW + 86401)[0] == ["x"], "not for ever"
        assert _rb_resolve(root, ["x"], {"x": "RU"}, asked, now=_MR_NOW + 90000, refresh=9)[0] == [], \
            "a good answer never protects against a later bad one"


def test_zzz_rb_a_failed_refresh_keeps_the_reading_until_it_expires() -> None:
    import tempfile
    asked: list = []
    with tempfile.TemporaryDirectory(prefix="rb_") as root:
        assert _rb_resolve(root, "abc", {"a": "US", "b": "RU"}, asked)[0] == ["a"]
        ready, geo = _rb_resolve(root, "abcd", {"d": "JP"}, asked, now=_MR_NOW + 7200, refresh=9)
        assert asked[-1] == ["c", "d", "a"] and ready == ["a", "d"], (asked, geo)
        assert (geo["kept_by_country"], geo["dropped_unsupported_country"], geo["dropped_unknown"]) == (
            {"JP": 1, "US": 1}, {"RU": 1}, {"fetch_failed": 1}), geo
        assert (geo["read_now"], geo["not_read"], geo["oldest_reading_minutes"]) == (1, {"fetch_failed": 2}, 120), geo
        ready, geo = _rb_resolve(root, "abc", {}, asked, now=_MR_NOW + regionbook.MAX_AGE_SECONDS + 1)
        assert ready == [] and geo["dropped_unknown"] == {"fetch_failed": 3}, "an expired reading is no reading"


def test_zzz_rb_a_damaged_book_is_an_empty_book_and_an_unwritable_one_costs_nothing() -> None:
    import contextlib
    import io
    import tempfile
    with tempfile.TemporaryDirectory(prefix="rb_") as d:
        path = os.path.join(d, "sub", "regions.json")
        good = {"cc": "US", "at": _MR_NOW - 60, "ips": []}
        assert regionbook.load(path, _RB_SOURCE) == {}
        regionbook.save(path, _RB_SOURCE,
                        {"a": good, "b": dict(good, at=_MR_NOW - regionbook.MAX_AGE_SECONDS - 1)}, _MR_NOW)
        assert regionbook.load(path, _RB_SOURCE) == {"a": good}, "expired readings must not pile up"
        assert regionbook.load(path, "https://other/") == {}, "one service's answer says nothing about another"
        for text in ("{not json", "[]", '{"entries": {"a": {"cc": "US", "at": 1, "ips": []}}}',
                     json.dumps({"source": _RB_SOURCE, "entries": [good]})):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            assert regionbook.load(path, _RB_SOURCE) == {}, text
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"source": _RB_SOURCE, "entries": {
                "a": good, "b": 1, "c": dict(good, cc=None), "d": {"cc": "US"},
                "e": dict(good, ips=[["1.2.3.4"]]), "f": dict(good, at="1"), "g": dict(good, ips=None)}}, fh)
        assert regionbook.load(path, _RB_SOURCE) == {"a": good}
        with open(os.path.join(d, "deep"), "w") as fh:       # یک فایل جای پوشهٔ دفتر
            fh.write("in the way")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            assert _rb_resolve(d, "ab", {"a": "US"}, [])[0] == ["a"]
        assert "could not be written" in err.getvalue()


# ══════════════════════════════════════════════════════════════════════════════
# یک سرور، یک خط · از ایران باز · خروجیِ کلاینت‌ها (۲۰۲۶-۱۲-۲۴)
# ══════════════════════════════════════════════════════════════════════════════
import identity  # noqa: E402
import iranready  # noqa: E402
import exits  # noqa: E402
import tunnels  # noqa: E402

_ID_U = "0b2dd0a8-2f0e-4c0a-9f59-6d6f3a5b1c11"
_ID_PBK = "SbVKOEMjK0sIlbwg4akyBg5mL5KZwwB-ed4eEE7YnRc"


def _id_vmess(**over) -> str:
    obj = {"v": "2", "ps": "x", "add": "1.2.3.4", "port": "1270", "id": _ID_U, "aid": "0",
           "scy": "auto", "net": "tcp", "type": "none", "host": "", "path": "", "tls": "tls",
           "sni": "a.example.com"}
    obj.update(over)
    return "vmess://" + base64.b64encode(json.dumps(obj).encode()).decode()


def _id_vless(query: str, host: str = "5.6.7.8", port: int = 443, uid: str = _ID_U) -> str:
    return f"vless://{uid}@{host}:{port}?{query}"


_ID_REAL = f"security=reality&type=tcp&sni=www.example.com&pbk={_ID_PBK}&sid=ab"


def test_zzz_id_parameters_without_effect_do_not_make_a_second_connection() -> None:
    """پارامتری که هیچ کلاینتی نمی‌فرستد نباید یک سرور را دو بار منتشر کند."""
    same = [
        [_id_vmess(), _id_vmess(host="a.example.com"), _id_vmess(path="/"), _id_vmess(net="raw"),
         _id_vmess(scy="none"), _id_vmess(fp="chrome"), _id_vmess(ps="y"), _id_vmess(insecure="0")],
        [_id_vmess(tls="", sni=""), _id_vmess(tls="none", sni="b.example.com"),
         _id_vmess(tls="", sni="", host="c.example.com")],
        [_id_vless(_ID_REAL), _id_vless(_ID_REAL + "&host=cloudflare.com&headerType=none"),
         _id_vless(_ID_REAL + "&fp=random&spx=%2F&path=%2F#other"),
         _id_vless(_ID_REAL.replace("type=tcp", "type=raw") + "&encryption=none")],
        [_id_vless("security=tls&type=ws&host=h.example.com&path=%2Fws&sni=h.example.com"),
         _id_vless("security=tls&type=ws&host=h.example.com&path=%2Fws%3Fed%3D2048&sni=h.example.com"),
         _id_vless("security=tls&type=ws&host=H.example.com&path=ws&sni=h.example.com&alpn=http%2F1.1")],
        ["ss://YWVzLTEyOC1nY206cHc@9.9.9.9:8388#a", "ss://YWVzLTEyOC1nY206cHc=@9.9.9.9:8388#b"],
    ]
    for group in same:
        keys = {identity.connection_key(ln) for ln in group}
        assert len(keys) == 1 and None not in keys, (len(keys), group)


def test_zzz_id_everything_that_may_matter_keeps_connections_apart() -> None:
    """هر تفاوتی که شاید اثر داشته باشد خط را جدا نگه می‌دارد؛ اشتباه یعنی گم‌شدنِ سرور."""
    ws = "security=tls&type=ws&host=h.example.com&path=%2Fws&sni=h.example.com"
    apart = [
        [_id_vmess(), _id_vmess(port="1271"), _id_vmess(add="1.2.3.5"), _id_vmess(sni="b.example.com"),
         _id_vmess(tls=""), _id_vmess(id=_ID_U.replace("0b2d", "0b2e")), _id_vmess(type="http"),
         _id_vmess(net="ws"), _id_vmess(insecure="1"), _id_vmess(alpn="h2")],
        [_id_vless(_ID_REAL), _id_vless(_ID_REAL.replace("sid=ab", "sid=cd")),
         _id_vless(_ID_REAL.replace("www.example", "ww2.example")),
         _id_vless(_ID_REAL + "&flow=xtls-rprx-vision"), _id_vless(_ID_REAL + "&headerType=http"),
         _id_vless(_ID_REAL + "&encryption=mlkem768x25519plus.native.0rtt.x")],
        [_id_vless(ws), _id_vless(ws.replace("%2Fws", "%2FWS")), _id_vless(ws + "&fm=%7B%7D"),
         _id_vless(ws.replace("host=h.", "host=i.")), _id_vless(ws.replace("%2Fws", "%2Fws%3Fa%3D1"))],
        ["ss://YWVzLTEyOC1nY206cHc@9.9.9.9:8388", "ss://YWVzLTEyOC1nY206UFc@9.9.9.9:8388"],
        ["hysteria2://p@h.example.com:443?sni=a.example.com",
         "hysteria2://p@h.example.com:443?sni=a.example.com&obfs=salamander&obfs-password=z",
         "hysteria2://p@h.example.com:443?sni=a.example.com&mport=2000-3000"],
    ]
    for group in apart:
        keys = [identity.connection_key(ln) for ln in group]
        assert len(set(keys)) == len(group) and None not in keys, keys
    assert identity.connection_key("vless://broken") is None and identity.connection_key("") is None


def test_zzz_id_one_line_per_server_even_when_a_name_hides_the_address() -> None:
    """گزارشِ مالک: «مخصوصاً IP و پورت» تکراری است. نامی که به همان IP می‌رسد هم همان سرور است."""
    ip = "ss://YWVzLTEyOC1nY206cHc@82.153.62.190:19999#ip"
    name = "ss://YWVzLTEyOC1nY206cHc@leviko.example.ir:19999#name"
    pool = "ss://YWVzLTEyOC1nY206cHc@pool.example.ir:19999#pool"
    other = _id_vmess(add="82.153.62.190", port="11371")
    dns = {"leviko.example.ir": ("82.153.62.190",), "pool.example.ir": ("82.153.62.190", "82.153.62.191")}
    lines = [name, pool, ip, other, "nonsense://x"]
    got = identity.one_per_server(lines, dns)
    assert got == [pool, ip, other, "nonsense://x"], got
    assert [ln for ln in lines if ln in got] == got, "the input order must survive"
    assert len(identity.one_per_server(lines)) == 5, "without DNS a name stays its own server"
    # همان نماینده، با هر ترتیبی از ورودی: دفترهای کشورِ گوگل و Meta با لینک کلید می‌خورند
    twins = [_id_vless(_ID_REAL + x) for x in ("&host=/@Ad", "", "&fp=chrome", "&allowInsecure=1")]
    assert {tuple(identity.one_per_server(o)) for o in (twins, twins[::-1], twins[2:] + twins[:2])} == {(twins[1],)}


def test_zzz_id_cloudflare_edges_are_not_servers() -> None:
    """پشتِ یک IPِ لبه سرورهای زیادی هست، و یک سرور از لبه‌های زیادی پیداست."""
    def edge(ip: str, host: str, path: str = "%2Fa", uid: str = _ID_U) -> str:
        return _id_vless(f"security=tls&type=ws&host={host}&path={path}&sni={host}", ip, 443, uid)
    assert identity.is_edge("104.17.1.1") and identity.is_edge("2606:4700::1")
    assert not identity.is_edge("8.8.8.8") and not identity.is_edge("104.17.example.com")
    two = [edge("104.17.1.1", "a.example.com"), edge("104.17.1.1", "b.example.com")]
    assert identity.one_per_server(two) == two, "two sites behind one edge address are two servers"
    users = [edge("104.17.1.1", "a.example.com", uid=_ID_U[:-1] + str(i)) for i in range(6)]
    assert len(identity.one_per_server(users)) == 1, "six user IDs on one site are one server"
    doors = [edge("104.17.1.1", "a.example.com", p) for p in ("%2Fa", "%2Fb", "%252F")]
    assert len(identity.one_per_server(doors)) == 1, "and so are three paths"
    many = [edge(f"104.17.1.{i}", "a.example.com") for i in range(1, 9)]
    assert len(identity.one_per_server(many)) == identity.MAX_EDGES
    best = identity.one_per_server(many, prefer=lambda ln: 0 if "104.17.1.8" in ln else 1)
    assert many[7] in best, "the caller's preference (reachable from Iran) chooses the edges"
    raw = _id_vless(_ID_REAL, "104.17.1.1")
    assert identity.describe(raw).backend is None, "only web transports go through an edge"


def test_zzz_id_spread_takes_operators_and_networks_in_turn() -> None:
    """۹۹ از ۱۰۰ خطِ Top 100 مالِ یک گرداننده بود. نوبتی، ولی هرگز به بهای خالی‌ماندن."""
    def ss(ip: str, pw: str, port: int = 1) -> str:
        return "ss://" + base64.b64encode(f"aes-128-gcm:{pw}".encode()).decode() + f"@{ip}:{port}"
    farm = [ss(f"10.0.{i}.1", "farm") for i in range(6)]
    block = [ss(f"20.0.0.{i}", f"own{i}") for i in range(1, 4)]
    lone = [ss("30.0.0.1", "x"), ss("40.0.0.1", "y")]
    lines = farm + block + lone
    who = {ln: identity.describe(ln) for ln in lines}
    got = identity.spread(lines, who, 5)
    assert got == [farm[0], block[0], *lone, farm[1]], got
    assert identity.spread(lines, who, 99)[-1] == farm[5] and len(identity.spread(lines, who, 99)) == 11
    assert identity.spread(farm, who, 6) == farm, "one operator alone still fills the list, best first"
    again = [ss("30.0.0.1", "z")]                     # همان نشانی و پورت، رمزِ دیگر
    who[again[0]] = identity.describe(again[0])
    assert again[0] not in identity.spread(lines + again, who, 99), "an address:port never appears twice"
    assert identity.spread(["odd"], {"odd": None}, 3) == ["odd"]
    assert identity.network_of("a.x.workers.dev") != identity.network_of("a.y.workers.dev"), \
        "a shared domain is not one owner"
    assert identity.network_of("n1.shop.example.ir") == identity.network_of("n2.shop.example.ir") == "shop.example.ir"
    assert identity.network_of("example.ir") == "example.ir" and identity.network_of("1.2.3.4") == "1.2.3.0/24"


# ── دستهٔ all: همان اتصال، یک بار ─────────────────────────────────────────────

def test_zzz_id_aggregate_keeps_the_readable_twin() -> None:
    """از خط‌های هم‌ارز مرتب‌ترین می‌ماند، نه اولینِ رسیده؛ بقیه در بایگانیِ تکراری‌ها."""
    ugly = _id_vless(_ID_REAL + "&fp=chrome&host=cloudflare.com&headerType=none")
    clean = _id_vless(_ID_REAL)
    alone = _id_vless(_ID_REAL, "7.7.7.7")
    r = aggregate.process_category({"u": [ugly, alone, clean]}, ["u"], {})
    cores = {ln.split("#")[0] for ln in r.unique}
    assert cores == {clean, alone}, cores
    assert r.duplicates == [ugly] and r.total_seen == 3
    out: list = []
    assert aggregate._one_per_connection(["bad://1", "bad://2"], out) == ["bad://1", "bad://2"] and out == []


# ── ترمیمِ لینکِ بدنوشته ───────────────────────────────────────────────────────

def test_zzz_rl_a_badly_written_link_becomes_readable_and_nothing_else_changes() -> None:
    body = base64.b64encode(json.dumps({"add": "1.2.3.44", "port": 1, "id": _ID_U}).encode()).decode()
    assert body.endswith("="), "the sample needs padding"
    b64 = base64.b64encode(b"aes-128-gcm:pw12").decode()
    assert b64.endswith("==")
    fixed = {
        f"vmess://{body}vless#n": f"vmess://{body}#n",
        f"ss://{b64.replace('=', '%3D')}@1.2.3.4:1#n": f"ss://{b64}@1.2.3.4:1#n",
        "ss://2022-blake3-aes-256-gcm:a/b+c=:d/e=@1.2.3.4:1?x=@y":
            "ss://2022-blake3-aes-256-gcm:a%2Fb%2Bc%3D:d%2Fe%3D@1.2.3.4:1?x=@y",
        _id_vless(_ID_REAL + "&host=cloudflare.com/?TELEGRAM--x&fp=chrome"):
            _id_vless(_ID_REAL + "&host=cloudflare.com&fp=chrome"),
        _id_vless(_ID_REAL + "&host=%252F%253FTELEGRAM--x&fp=chrome"): _id_vless(_ID_REAL + "&fp=chrome"),
        _id_vless("sni=https%3A%2F%2Ft.me%2Fchannel&type=ws"): _id_vless("type=ws"),
        _id_vless("host=join_us@Channel&type=ws"): _id_vless("type=ws"),
        _id_vless("security=false&type=tcp"): _id_vless("security=none&type=tcp"),
    }
    for bad, good in fixed.items():
        assert core._repair_link(bad) == good, (bad, core._repair_link(bad))
        assert core._repair_link(good) == good, "a repaired link must be stable"
        assert core.extract_valid_lines(bad) == [good], "the repair runs where links enter"
    for ok in (f"vmess://{body}", f"vmess://{body.rstrip('=')}", "vmess://not=base64", _id_vless(_ID_REAL),
               _id_vless("type=ws&host=a.com,b.com&path=%2Fx%2Fy&sni=copy_ad_6.example.com"),
               _id_vless("type=ws&host=a.com:443"), f"ss://{b64}@1.2.3.4:1?plugin=a%2Fb",
               "ss://aes-128-gcm:plain@1.2.3.4:1", "ss://aes-128-gcm:p%2fw@1.2.3.4:1", "trojan://p%2Fw@h.example.com:443?sni=h.example.com",
               "hysteria2://a/b@h.example.com:1", "ss://%zz@1.2.3.4:1", "vless://"):
        assert core._repair_link(ok) == ok, (ok, core._repair_link(ok))


# ── خروجیِ Clash و sing-box: هر قاعده با سرورِ زنده اثبات شد ─────────────────

def _cv(line: str):
    return (converters._to_clash_proxy(converters.parse_proxy(line)),
            converters._to_singbox_outbound(converters.parse_proxy(line)))


def test_zzz_cv_the_http_header_reaches_both_clients() -> None:
    clash, box = _cv(_id_vmess(type="http", tls="", sni="", host="a.example.com, b.example.com", path="/x,/y"))
    assert clash["network"] == "http", clash
    assert clash["http-opts"] == {"method": "GET", "path": ["/x", "/y"],
                                  "headers": {"Host": ["a.example.com", "b.example.com"]}}
    assert box["transport"] == {"type": "http", "method": "GET", "path": "/x",
                                "host": ["a.example.com", "b.example.com"]}
    clash, box = _cv(_id_vless("type=tcp&headerType=http"))
    assert clash["http-opts"] == {"method": "GET", "path": ["/"]} and "host" not in box["transport"]
    clash, box = _cv(_id_vless(_ID_REAL + "&headerType=http&host=a.example.com"))
    assert clash["network"] == "http" and clash["reality-opts"]["short-id"] == "ab"
    assert box is None, "with TLS sing-box's http transport is HTTP/2, a different protocol"
    clash, box = _cv(_id_vless(_ID_REAL + "&headerType=none"))
    assert clash["network"] == "tcp" and "transport" not in box
    assert _cv(_id_vmess(net="ws", type="http"))[0]["network"] == "ws", "the header exists on plain TCP only"


def test_zzz_cv_vless_encryption_is_written_or_the_node_is_left_out() -> None:
    key = base64.urlsafe_b64encode(b"k" * 32).decode().rstrip("=")
    good = f"mlkem768x25519plus.native.0rtt.{key}"
    clash, box = _cv(_id_vless(f"type=tcp&encryption={good}"))
    assert clash["encryption"] == good and box is None, "sing-box has no VLESS encryption"
    assert _cv(_id_vless("type=tcp&encryption=mlkem768x25519plus.bad"))[0] is None, \
        "a malformed value makes mihomo refuse the whole file"
    clash, box = _cv(_id_vless("type=tcp&encryption=none"))
    assert "encryption" not in clash and box is not None


def test_zzz_cv_early_data_queries_and_the_final_dot() -> None:
    def ws(path: str, host: str = "h.example.com", net: str = "ws") -> tuple:
        c, b = _cv(_id_vmess(net=net, path=path, host=host, tls="", sni=""))
        return c["ws-opts"], b["transport"]
    clash, box = ws("/ws?ed=2048")
    assert clash["path"] == "/ws?ed=2048", "mihomo reads ed itself"
    assert (box["path"], box["max_early_data"], box["early_data_header_name"]) == (
        "/ws", 2048, "Sec-WebSocket-Protocol")
    clash, box = ws("/x?ed#Telegram---AD")
    assert clash["path"] == box["path"] == "/x" and "max_early_data" not in box
    clash, box = ws("/a?b=1&ed=99999999999")
    assert clash["path"] == "/a?b=1&ed=65535" and (box["path"], box["max_early_data"]) == ("/a", 65535), \
        "a number beyond uint32 makes sing-box refuse the whole file"
    clash, box = ws("/?TELEGRAM--AD")
    assert clash["path"] == "/?TELEGRAM--AD" and box["path"] == "/"
    clash, box = ws("", "a.b.example.ir.")
    assert clash["headers"]["Host"] == box["headers"]["Host"] == "a.b.example.ir."
    clash, box = ws("/p?ed=1", "a.b.example.ir.", "httpupgrade")
    assert clash["v2ray-http-upgrade"] is True and box == {"type": "httpupgrade", "path": "/p", "host": "a.b.example.ir."}
    c, b = _cv(_id_vless("security=tls&type=ws&host=a.example.ir.&sni=a.example.ir."))
    assert c["servername"] == b["tls"]["server_name"] == "a.example.ir", "SNI never carries the final dot"


def test_zzz_cv_grpc_without_a_service_name_is_left_out() -> None:
    q = _ID_REAL.replace("type=tcp", "type=grpc")
    assert _cv(_id_vless(q)) == (None, None)
    clash, box = _cv(_id_vless(q + "&serviceName=s"))
    assert clash["grpc-opts"] == {"grpc-service-name": "s"} and box["transport"]["service_name"] == "s"
    doc = yaml.safe_load(converters.build_clash_yaml([_id_vless(q), _id_vless(q + "&serviceName=s")]))
    assert len(doc["proxies"]) == 1 and converters.drop_stats()["clash"]["by_reason"] == {"not_expressible": 1}


# ── L2 و secure ───────────────────────────────────────────────────────────────

def test_zzz_l2_udp_protocols_are_not_judged_by_a_tcp_handshake() -> None:
    """Hysteria2 و TUIC روی UDP گوش می‌دهند؛ L2 پیش‌تر سرورِ سالمشان را حذف می‌کرد."""
    monkey: list = []
    try:
        _patch_dns(monkey, {"udp.example": ("203.0.113.1",), "shut.example": ("203.0.113.2",)})
        probed: list = []

        def connect(ip, port):
            probed.append((ip, port))
            return ConnectionRefusedError(111, "x")
        _patch_connect(monkey, connect)
        hy, gone = "hysteria2://p@udp.example:443?sni=a.example.com", "hy2://p@missing.example:443"
        tcp_too = "trojan://p@udp.example:443"
        res = reachability.check_lines([hy, gone, tcp_too, "trojan://p@shut.example:443"])
        assert res["kept_open"] == [hy] and res["line_delay"] == [None], res["kept_open"]
        assert res["stats"]["configs_udp"] == res["stats"]["configs_open"] == 1
        assert ("203.0.113.1", 443) in probed, "the TCP config on the same port is still probed"
        probed.clear()
        assert reachability.check_lines([hy])["kept_open"] == [hy] and probed == []
        assert reachability.check_lines([hy])["addrs"]["udp.example"] == ("203.0.113.1",)
    finally:
        _unpatch(monkey)


def test_zzz_sec_vmess_flags_inside_the_json_are_read() -> None:
    """۳۰ کانفیگِ vmess با `skip-cert-verify: true` در `secure/` بودند."""
    for over in ({"skip-cert-verify": True}, {"insecure": "1"}, {"allowInsecure": True}, {"allowinsecure": "1"}):
        assert pipeline.declares_insecure(_id_vmess(**over)), over
        assert not pipeline.is_secure(_id_vmess(**over), "tls"), over
    for over in ({}, {"insecure": "0"}, {"skip-cert-verify": False}, {"allowInsecure": ""}):
        assert pipeline.is_secure(_id_vmess(**over), "tls"), over


# ── از ایران باز است؟ ─────────────────────────────────────────────────────────

_IR_NOW = 1_800_000_000


def _ir_target(host: str = "1.1.1.1", mode: str = "tcp", name: str = "", net: str = "") -> "iranready.Target":
    return iranready.Target(host, 443, mode, name, net or identity.network_of(host))


def _ir_votes(good: int, bad: int, at: int = _IR_NOW - 60, ms: int = 90) -> dict:
    return {f"AS{i}": [at, ms if i < good else -1] for i in range(good + bad)}


def _ir_book(**parts) -> dict:
    book = iranready._empty()
    for k, v in parts.items():
        book[k] = v
    return book


def test_zzz_ir_targets_ask_for_what_the_filter_sees_and_nothing_secret() -> None:
    def target(line: str, dns=None):
        return iranready.target_of(line, identity.describe(line, dns))
    t = target(_id_vless(_ID_REAL.replace("www.", "WWW.")))
    assert t == ("5.6.7.8", 443, "tls", "www.example.com", "5.6.7.0/24"), t
    t = target(_id_vless("type=ws&host=Site.example.ir.&security=none", "9.9.9.9", 80))
    assert (t.mode, t.name) == ("http", "site.example.ir"), t
    assert target(_id_vmess(tls="", sni="", type="http", host="a.example.com,b.example.com")).name == "a.example.com"
    assert target("ss://YWVzLTEyOC1nY206cHc@9.9.9.9:8388").mode == "tcp"
    assert target(_id_vmess(sni="1.2.3.4")).mode == "tcp", "an IP address is not an SNI"
    t = target("ss://YWVzLTEyOC1nY206cHc@n.example.ir:8388", {"n.example.ir": ("82.1.2.3",)})
    assert (t.host, t.network) == ("n.example.ir", "82.1.2.0/24"), "asked by name, judged by range"
    assert target("hysteria2://p@9.9.9.9:443") is None and iranready.target_of("x", None) is None
    assert not any(_ID_U in str(f) for f in target(_id_vless(_ID_REAL)))


def test_zzz_ir_judgement() -> None:
    """بازِ TCP بس نیست، یک نقطهٔ کم‌فیلتر «باز» نیست، و بی‌رأی نه باز است نه بسته."""
    t, key = _ir_target(mode="tls", name="s.example.com"), "1.1.1.1|443"
    home = f"{key}|tls|s.example.com"

    def state(tcp=None, at_home=None, shut=None):
        book = _ir_book(tcp={key: tcp} if tcp else {}, home={home: at_home} if at_home else {})
        return iranready.judge(t, book, shut or {}, _IR_NOW)
    assert state().state == "unknown" and state(shut={t.network: 1}).state == "blocked"
    assert state(_ir_votes(1, 6)).state == "blocked" and state(_ir_votes(6, 1)).state == "open"
    assert state(_ir_votes(2, 0)).state == "unknown", "two answers are too few"
    assert state(_ir_votes(7, 0), _ir_votes(0, 3)).state == "blocked", "the handshake with its SNI dies"
    assert state(_ir_votes(7, 0), _ir_votes(0, 1)).state == "open", "one provider alone cannot veto"
    full, part, none = (state(_ir_votes(7, 0), h).score for h in (_ir_votes(3, 0), _ir_votes(1, 2), None))
    assert (full, part, none) == (1.0, round((1 + 2 / 3) / 3, 3), 0.6), (full, part, none)
    assert state(None, _ir_votes(2, 0)).state == "open" and state(None, _ir_votes(0, 2)).state == "blocked"
    old = _IR_NOW - iranready.OPEN_SECONDS - 60
    assert state(_ir_votes(7, 0, old)).state == "unknown", "an open reading lives for a day"
    assert state(_ir_votes(0, 7, old)).state == "blocked", "a blocked one for two"
    assert state(_ir_votes(0, 7, _IR_NOW - iranready.BLOCKED_SECONDS - 60)).state == "unknown"
    assert state(_ir_votes(7, 0, ms=140)).ms == 140 and iranready.judge(None, _ir_book(), {}, _IR_NOW).state == "unknown"


def test_zzz_ir_a_blocked_address_speaks_for_its_range_an_open_one_does_not() -> None:
    a, b, c = _ir_target("9.9.9.1"), _ir_target("9.9.9.2"), _ir_target("8.8.8.1")
    book = _ir_book(tcp={"9.9.9.1|443": _ir_votes(0, 7), "8.8.8.1|443": _ir_votes(7, 0)})
    shut = iranready.blocked_networks(book, [a, b, c], _IR_NOW)
    assert set(shut) == {"9.9.9.0/24"} and iranready.judge(b, book, shut, _IR_NOW).state == "blocked"
    book["tcp"]["9.9.9.3|443"] = _ir_votes(6, 1)
    assert iranready.blocked_networks(book, [a, b, c], _IR_NOW) == {}, "one open server opens the question again"
    named = _ir_target("n.example.ir", net="7.7.7.0/24")
    book = _ir_book(tcp={"n.example.ir|443": _ir_votes(0, 7)})
    assert set(iranready.blocked_networks(book, [named], _IR_NOW)) == {"7.7.7.0/24"}


def test_zzz_ir_the_plan_asks_neighbours_of_open_servers_first_and_blocked_ranges_not_at_all() -> None:
    hosts = ("1.0.0.1", "1.0.0.2", "2.0.0.1", "3.0.0.1", "3.0.0.2", "4.0.0.1", "5.0.0.1")
    t = {h: _ir_target(h) for h in hosts}
    stale = _IR_NOW - iranready.REFRESH_SECONDS - 60
    book = _ir_book(tcp={"3.0.0.1|443": _ir_votes(7, 0), "4.0.0.1|443": _ir_votes(0, 7, stale),
                         "5.0.0.1|443": _ir_votes(7, 0, stale)})
    got = [x.host for x in iranready.plan_tcp(list(t.values()) + [t["1.0.0.1"]], book, _IR_NOW)]
    assert got == ["3.0.0.2", "5.0.0.1", "1.0.0.1", "2.0.0.1", "1.0.0.2"], got
    book["skip"] = {"2.0.0.1|443": _IR_NOW - 60, "1.0.0.2|443": _IR_NOW - iranready.OPEN_SECONDS - 60}
    got = [x.host for x in iranready.plan_tcp(list(t.values()), book, _IR_NOW)]
    assert got == ["3.0.0.2", "5.0.0.1", "1.0.0.1", "1.0.0.2"], "an address the service refused waits a day"
    home = [x.host for x in iranready.plan_home(list(t.values()), book, _IR_NOW)]
    assert home == ["3.0.0.1", "5.0.0.1"], "only servers whose TCP is open are worth a home test"
    for late, want in ((stale, []), (_IR_NOW - iranready.HOME_REFRESH_SECONDS - 60, ["5.0.0.1"])):
        book["home"] = {"3.0.0.1|443|tcp|": _ir_votes(3, 0), "5.0.0.1|443|tcp|": _ir_votes(3, 0, late)}
        assert [x.host for x in iranready.plan_home(list(t.values()), book, _IR_NOW)] == want
    assert iranready.REFRESH_SECONDS < iranready.HOME_REFRESH_SECONDS < iranready.OPEN_SECONDS, "asked again before it expires"


class _IrNet:
    """check-host و Globalpingِ ساختگی؛ هر درخواست ثبت می‌شود."""

    def __init__(self, open_hosts=(), home=None, ch_code=200, gp_code=202, latency=0.0) -> None:
        self.open, self.home, self.ch_code, self.gp_code = set(open_hosts), home or {}, ch_code, gp_code
        self.open |= set(iranready.CONTROLS)
        self.now, self.log, self.ids, self.born = float(_IR_NOW), [], {}, {}
        self.latency = latency
        self.cut = lambda point, second: False      # آیا این نقطه در این ثانیه از دنیا جداست؟
        self.busy: set = set()                      # مقصدهایی که سرویس می‌گوید «بعداً»

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        if threading.current_thread() is threading.main_thread():   # خواننده‌ها کنارِ هم صبر می‌کنند
            self.now += seconds

    def http(self, url, payload=None, timeout=20.0):
        self.sleep(self.latency)
        self.log.append((url, payload))
        if url.endswith("/nodes/hosts"):
            if self.ch_code == 0:
                return 0, None
            return 200, {"nodes": {f"n{i}.x": {"location": ["ir" if i < 7 else "de", "", ""], "asn": f"AS{i}"}
                                   for i in range(9)}}
        if "/check-tcp?" in url:
            if self.ch_code != 200:
                return self.ch_code, None
            host = urllib.parse.unquote(re.search(r"host=([^&]+)", url).group(1)).rsplit(":", 1)[0]
            if host.startswith("refuse"):
                return 200, {"error": "invalid_url"}
            if host in self.busy:
                return 200, {"error": "limit_exceeded"}
            self.ids[str(len(self.ids))] = host
            self.born[str(len(self.ids) - 1)] = self.now
            return 200, {"ok": 1, "request_id": str(len(self.ids) - 1)}
        if "/check-result/" in url:
            if self.now < self.born[url.rsplit("/", 1)[1]] + 8:      # سرویس هنوز می‌سنجد
                return 200, {f"n{i}.x": None for i in range(7)}
            asked = url.rsplit("/", 1)[1]
            good = self.ids[asked] in self.open
            yes, no = [{"time": 0.09, "address": "x"}], [{"error": "Connection timed out"}]
            row = {f"n{i}.x": yes if good and not self.cut(i, self.born[asked] - _IR_NOW) else no for i in range(6)}
            return 200, {**row, "n6.x": None, "n8.x": [{"time": 0.01}]}
        if payload is not None:
            if self.gp_code != 202:
                return self.gp_code, None
            if payload["target"].startswith("refuse"):
                return 400, None
            self.ids[f"g{len(self.ids)}"] = payload
            return 202, {"id": f"g{len(self.ids) - 1}", "probesCount": payload["limit"]}
        asked = self.ids[url.rsplit("/", 1)[1]]
        rows = [{"probe": {"asn": 100 + i}, "result": r} for i, r in enumerate(self.home.get(asked["target"], []))]
        return 200, {"status": "finished", "results": rows}


def test_zzz_ir_check_host_answers_land_in_the_book() -> None:
    def ask(net, hosts, book, deadline=900, **kw):
        return iranready.ask_tcp([_ir_target(h) for h in hosts], book, deadline=_IR_NOW + deadline, clock=net.clock,
                                 sleep=net.sleep, http=net.http, **kw)
    net, book = _IrNet(open_hosts=["1.0.0.1"]), iranready._empty()
    assert iranready.ch_nodes(net.http) == {f"n{i}.x": f"AS{i}" for i in range(7)}, "only the points in Iran"
    got = ask(net, ["1.0.0.1", "2.0.0.1", "refuse.example.ir"], book)
    assert {k: v for k, v in got.items() if v} == {"asked": 3, "answered": 2, "refused": 1}, got
    assert set(book["tcp"]) == {"1.0.0.1|443", "2.0.0.1|443"} and set(book["skip"]) == {"refuse.example.ir|443"}
    assert [v[1] for v in book["tcp"]["1.0.0.1|443"].values()] == [90] * 6, "a silent point is no vote"
    assert [v[1] for v in book["tcp"]["2.0.0.1|443"].values()] == [-1] * 6
    urls = [u for u, _ in net.log if "check-tcp" in u]
    assert "n8.x" not in urls[0] and urls[0].count("node=") == 7
    many = [f"1.0.{i}.1" for i in range(30)]
    net = _IrNet(ch_code=403)
    got = ask(net, many, book)
    assert 0 < got["asked"] < iranready.GIVE_UP_AFTER and got["down"] == 1, "a service that refuses is left alone"
    assert set(book["skip"]) == {"refuse.example.ir|443"}, "an error of the service is not the address's fault"
    net = _IrNet(ch_code=0)
    assert ask(net, many, book)["down"] == 1 and not [u for u, _ in net.log if "check-tcp" in u], \
        "without the list of Iranian points it would ask the whole world"
    # سرعت: هیچ دو درخواستی نزدیک‌تر از CH_GAP نیستند، نه آغازها و نه خواندنِ نتیجه‌ها
    net, saves = _IrNet(open_hosts=many), []
    at: list = []
    plain = net.http
    net.http = lambda url, payload=None, timeout=20.0: at.append(net.now) or plain(url, payload, timeout)
    got = ask(net, many, iranready._empty(), checkpoint=lambda: saves.append(1))
    assert got["answered"] == 30 and len(at) == 61 + 4 * iranready.CONTROLS_ENOUGH and len(saves) == 3
    assert min(b - a for a, b in zip(at, at[1:])) >= iranready.CH_GAP - 1e-6 and iranready.CH_GAP >= 1.5
    assert net.now - _IR_NOW < len(at) * iranready.CH_GAP + iranready.CH_WAIT + 5, "it asks on while answers ripen"
    # ۴۲۹ یعنی صبر و دوباره، نه از دست رفتنِ پاسخ
    net, busy, rest = _IrNet(open_hosts=many), [0, -1.0], []
    plain = net.http

    def crowded(url, payload=None, timeout=20.0):
        busy[0] += 1
        if busy[1] >= 0:
            rest.append(net.now - busy[1])
            busy[1] = -1.0
        if busy[0] % 7 == 0:
            busy[1] = net.now
            return 429, None
        return plain(url, payload, timeout)
    net.http = crowded
    got = ask(net, many, iranready._empty())
    assert got["answered"] == 30 and got["slowed"] >= 9 and got["down"] == 0, got
    assert min(rest) >= iranready.CH_BACKOFF, "after a 429 it waits"
    net = _IrNet(ch_code=429)
    assert ask(net, many, iranready._empty())["asked"] <= iranready.GIVE_UP_AFTER, "refused for good: stop"
    for latency in (0.0, 0.7):
        for deadline in range(5, 135, 5):
            net, book = _IrNet(latency=latency), iranready._empty()
            got = ask(net, many, book, deadline=deadline)
            assert got["asked"] == got["answered"] == len(book["tcp"]) and got["unsure"] == 0, \
                f"no question without time to read it and the known sites after it: {deadline} s, {got}"
            assert net.now <= _IR_NOW + deadline, (deadline, net.now - _IR_NOW)
            assert got["asked"] == 0 if deadline <= 25 else got["asked"] > 0 or deadline < 35, (deadline, got)


def test_zzz_ir_a_cut_off_country_is_not_a_blocked_server() -> None:
    """بسته‌بودن ۴۸ ساعت می‌ماند و به همسایه‌ها می‌رسد؛ پس فقط وقتی که خودِ نقطه به دنیا وصل است."""
    hosts = [f"1.0.{i}.1" for i in range(40)]
    half = set(hosts[::2])

    def run(cut, open_hosts=half, **kw):
        net, book = _IrNet(open_hosts=open_hosts, **kw), iranready._empty()
        net.cut = cut
        return iranready.ask_tcp([_ir_target(h) for h in hosts], book, deadline=_IR_NOW + 900, clock=net.clock,
                                 sleep=net.sleep, http=net.http), book, net
    got, book, _ = run(lambda point, second: False)
    assert got["answered"] == len(book["tcp"]) == 40 and got["down"] == got["unsure"] == 0
    got, book, net = run(lambda point, second: True)
    assert book == iranready._empty() and got["down"] == 1 and got["asked"] < 10, "cut off from the start: stop"
    got, book, _ = run(lambda point, second: second > 60)
    assert got["unsure"] > 20 and 5 < len(book["tcp"]) < 20 and {k.split("|")[0] for k in book["tcp"]} <= half, \
        "cut off half-way: what was reached stays, what was not reached is not believed"
    old = {"1.0.0.1|443": _ir_votes(6, 0)}
    net, book = _IrNet(), _ir_book(tcp=dict(old))
    net.cut = lambda point, second: second > 12
    iranready.ask_tcp([_ir_target("1.0.0.1")], book, deadline=_IR_NOW + 900, clock=net.clock, sleep=net.sleep, http=net.http)
    assert book["tcp"] == old, "an earlier good reading survives"
    # یک نقطه که راهش میانِ کار قطع شد، رأیِ «نه» ندارد؛ بقیه دارند
    got, book, _ = run(lambda point, second: point == 0 and second > 60)
    assert got["unsure"] == 0 and len(book["tcp"]) == 40
    votes = {k: v for k, v in book["tcp"].items() if k.split("|")[0] not in half}
    assert votes and all(set(v) == {f"AS{i}" for i in range(1, 6)} for v in votes.values()), votes
    got, book, _ = run(lambda point, second: point == 0 and second < 40)
    assert len(book["tcp"]) == 40 and all("AS0" not in v for v in book["tcp"].values()), \
        "a point that was cut off at the start has no say in this round"
    got, book, _ = run(lambda point, second: point < 4)
    assert got["down"] == 1 and not book["tcp"], "two points are too few"
    got, book, _ = run(lambda point, second: point < 4 and second > 60, open_hosts=())
    assert got["down"] == 0 and got["unsure"] == 40 and not book["tcp"], "too few points left at the end"
    # یک شاهدِ بسته یا شلوغ کافی نیست که همه‌چیز بایستد
    known = iranready.CONTROLS
    assert len(known) > iranready.CONTROLS_ENOUGH >= 2
    for shut, busy, down in ((known[:1], (), 0), ((), known[:1], 0), ((), known[:2], 0), ((), known, 1)):
        net, book = _IrNet(open_hosts=half), iranready._empty()
        net.open -= set(shut)
        net.busy = set(busy)
        got = iranready.ask_tcp([_ir_target(h) for h in hosts], book, deadline=_IR_NOW + 900, clock=net.clock,
                                sleep=net.sleep, http=net.http)
        assert got["down"] == down and len(book["tcp"]) == (0 if down else 40), (shut, busy, got)
        assert not set(known) & {k.split("|")[0] for k in book["tcp"]}, "known sites are not servers"


def test_zzz_ir_a_busy_service_costs_a_question_not_a_day() -> None:
    """سنجشِ ۲۰۲۶-۱۲-۲۴: `limit_exceeded` با کدِ ۲۰۰ می‌آید و گاهی پاسخی اصلاً نمی‌رسد."""
    hosts = [f"1.0.{i}.1" for i in range(12)]

    def ask(net, book):
        return iranready.ask_tcp([_ir_target(h) for h in hosts], book, deadline=_IR_NOW + 900, clock=net.clock,
                                 sleep=net.sleep, http=net.http)
    net, book = _IrNet(open_hosts=hosts), iranready._empty()
    net.busy = {"1.0.3.1"}
    got = ask(net, book)
    assert got["limited"] == 1 and got["refused"] == 0 and got["answered"] == 11 and not book["skip"], got
    assert [t.host for t in iranready.plan_tcp([_ir_target(h) for h in hosts], book, net.now)] == ["1.0.3.1"]
    # بی‌پاسخ: یک بارِ دیگر، و مهلتِ هر درخواست کوتاه است
    net, book, waits, lose = _IrNet(open_hosts=hosts), iranready._empty(), [], {5, 9, 14, 20}
    plain, count = net.http, [0]

    def lossy(url, payload=None, timeout=20.0):
        count[0] += 1
        waits.append(timeout)
        if count[0] in lose:
            net.now += timeout
            return 0, None
        return plain(url, payload, timeout)
    net.http = lossy
    got = ask(net, book)
    assert got["lost"] == 4 and got["answered"] == 12 and got["refused"] == 0 and got["down"] == 0, got
    assert set(waits) == {iranready.CH_TIMEOUT} and iranready.CH_TIMEOUT <= 10
    assert got["longest_ms"] == int(1000 * iranready.CH_TIMEOUT), "the report shows how slow the service was"
    net, book, lose, count[0] = _IrNet(open_hosts=hosts), iranready._empty(), set(range(12, 999)), 0
    plain, net.http = net.http, lossy
    got = ask(net, book)
    assert got["down"] == 1 and got["lost"] == 2 * iranready.GIVE_UP_AFTER, "a service that vanished is left alone"


def test_zzz_ir_home_networks_are_asked_the_right_question_within_the_hourly_limit() -> None:
    timing = {"timings": {"tcp": 80}}
    net = _IrNet(home={
        "1.0.0.1": [{"status": "finished", "tls": {"protocol": "TLSv1.3"}, "statusCode": 404, **timing},
                    {"status": "failed", "tls": None, "rawOutput": "Request timed out during the TLS handshake."},
                    {"status": "in-progress"}],
        "2.0.0.1": [{"status": "finished", "tls": None, "statusCode": 400, "rawBody": "", **timing},
                    {"status": "finished", "statusCode": 403, "rawBody": '<iframe src="http://10.10.34.35?type=x">'}],
        "3.0.0.1": [{"status": "finished", "stats": {"rcv": 2, "avg": 120.6}}, {"status": "finished", "stats": {"rcv": 0}}]})
    book = iranready._empty()
    targets = [_ir_target("1.0.0.1", "tls", "s.example.com"), _ir_target("2.0.0.1", "http", "h.example.ir"),
               _ir_target("3.0.0.1"), _ir_target("refuse.example.ir")]
    got = iranready.ask_home(targets, book, deadline=_IR_NOW + 900, clock=net.clock, sleep=net.sleep, http=net.http)
    assert got == {"asked": 4, "answered": 3, "refused": 1, "tests": 9}, got
    ask = {p["target"]: p for _, p in net.log if p}
    assert ask["1.0.0.1"]["type"] == "http" and ask["1.0.0.1"]["measurementOptions"] == {
        "protocol": "HTTPS", "port": 443, "request": {"host": "s.example.com", "path": "/", "method": "HEAD"}}
    assert ask["2.0.0.1"]["measurementOptions"]["protocol"] == "HTTP"
    assert ask["2.0.0.1"]["measurementOptions"]["request"]["method"] == "GET"
    assert ask["3.0.0.1"]["type"] == "ping" and ask["3.0.0.1"]["measurementOptions"]["protocol"] == "TCP"
    assert all(p["locations"] == [{"country": "IR", "tags": ["eyeball-network"]}] for p in ask.values())
    votes = {k.split("|")[0]: sorted(v[1] for v in rows.values()) for k, rows in book["home"].items()}
    assert votes == {"1.0.0.1": [-1, 80], "2.0.0.1": [-1, 80], "3.0.0.1": [-1, 120]}, votes
    assert list(book["skip"]) == ["refuse.example.ir|443|tcp|"]
    # سقفِ ساعتی از روی دفتر است، چون هر رانر IPِ دیگری دارد
    many = [_ir_target(f"9.0.{i}.1") for i in range(99)]
    book["spent"] = [[_IR_NOW - 1800, iranready.GP_PER_HOUR - 10], [_IR_NOW - 4000, 500]]
    net = _IrNet()
    assert iranready.ask_home(many, book, deadline=_IR_NOW + 900, clock=net.clock, sleep=net.sleep,
                              http=net.http)["asked"] == 10 // iranready.GP_PROBES
    assert book["spent"][-1][1] == 9
    net, book = _IrNet(), iranready._empty()
    assert iranready.ask_home(many, book, deadline=_IR_NOW + 900, clock=net.clock, sleep=net.sleep,
                              http=net.http)["tests"] == iranready.GP_PER_RUN // 3 * 3
    net, book = _IrNet(gp_code=429), iranready._empty()
    assert iranready.ask_home(many, book, deadline=_IR_NOW + 900, clock=net.clock, sleep=net.sleep,
                              http=net.http)["asked"] == 1, "429 means stop at once"
    net, book = _IrNet(gp_code=422), iranready._empty()
    assert iranready.ask_home(many, book, deadline=_IR_NOW + 900, clock=net.clock, sleep=net.sleep,
                              http=net.http)["asked"] == iranready.GIVE_UP_AFTER and not book["skip"], \
        "422: no point is online in Iran, which is not the address's fault"
    assert iranready.GP_PER_RUN * 4 <= iranready.GP_PER_HOUR <= 250, "the service allows 250 tests an hour"


def test_zzz_ir_a_whole_check_fills_the_book_and_sends_no_secret() -> None:
    import tempfile
    lines = [_id_vless(_ID_REAL, f"1.0.{i}.1") for i in range(3)] + ["ss://YWVzLTEyOC1nY206c2VjcmV0@2.0.0.1:443"]
    targets = [iranready.target_of(ln, identity.describe(ln)) for ln in lines]
    with tempfile.TemporaryDirectory(prefix="ir_") as d:
        assert iranready.check(d, clock=_IrNet().clock)["servers"] == 0, "no cascade output, nothing to do"
        iranready.write_servers(d, targets)
        assert iranready.read_servers(d) == targets
        net = _IrNet(open_hosts=["1.0.1.1", "2.0.0.1"])
        res = iranready.check(d, clock=net.clock, sleep=net.sleep, http=net.http)
        assert (res["open"], res["blocked"], res["unknown"], res["waiting"]) == (2, 2, 0, 0), res
        assert (res["check_host"]["asked"], res["globalping"]["asked"], res["globalping"]["tests"]) == (4, 2, 6), \
            "what turned out open is asked from home networks in the same round"
        with open(os.path.join(d, iranready.CACHE_DIR, iranready.BOOK_NAME), encoding="utf-8") as fh:
            stored = fh.read()
        sent = json.dumps(net.log) + stored
        for secret in (_ID_U, _ID_PBK, "c2VjcmV0", "secret"):
            assert secret not in sent, f"{secret} left the pipeline"
        before = len(net.log)
        assert iranready.check(d, clock=net.clock, sleep=net.sleep, http=net.http)["open"] == 2
        assert not [u for u, _ in net.log[before:] if "check-tcp" in u], "fresh answers are not asked again"
        keep, net = iranready.CH_CHECKS, _IrNet(open_hosts=["1.0.1.1"])
        net.now += iranready.BLOCKED_SECONDS * 2
        try:
            iranready.CH_CHECKS = 2
            assert iranready.check(d, clock=net.clock, sleep=net.sleep, http=net.http)["check_host"]["asked"] == 2
        finally:
            iranready.CH_CHECKS = keep
        many = [_ir_target(f"7.0.{i}.1") for i in range(200)]
        iranready.write_servers(d, many)
        keep, net = iranready.CH_CHECKS, _IrNet(open_hosts=[t.host for t in many], latency=0.6)
        net.now += iranready.BLOCKED_SECONDS * 3
        began = net.now
        try:
            iranready.CH_CHECKS = 200
            res = iranready.check(d, clock=net.clock, sleep=net.sleep, http=net.http)
        finally:
            iranready.CH_CHECKS = keep
        assert net.now - began <= iranready.ROUND_SECONDS and res["check_host"]["asked"] > 60, (net.now - began, res)
        assert res["globalping"]["asked"] == iranready.GP_PER_RUN // 3, "the homes get their turn in a full round"
        iranready.write_servers(d, targets)
        net = _IrNet(ch_code=0, gp_code=0)
        net.now += iranready.BLOCKED_SECONDS * 6
        res = iranready.check(d, clock=net.clock, sleep=net.sleep, http=net.http)
        assert res["unknown"] == 4 and res["check_host"]["answered"] == 0, "both services down costs nothing but age"
        assert iranready.report(d) is False, "no health.json yet"
        health = os.path.join(d, "health.json")
        with open(health, "w", encoding="utf-8") as fh:
            json.dump({"cascade": 1}, fh)
        assert iranready.report(d) is True
        with open(health, encoding="utf-8") as fh:
            got = json.load(fh)
        assert got["cascade"] == 1 and got["iran_check"]["unknown"] == 4 and got["iran_check"]["check_host"]["down"] == 1
        os.unlink(os.path.join(d, iranready.CACHE_DIR, "report.json"))
        assert iranready.report(d) is False
        with open(health, encoding="utf-8") as fh:
            assert json.load(fh)["iran_check"] == {"status": "no report this round"}, "silence must be visible"


def test_zzz_ir_a_damaged_book_is_an_empty_book() -> None:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="ir_") as d:
        path = os.path.join(d, "x", "reach.json")
        assert iranready.load(path) == iranready._empty()
        book = _ir_book(tcp={"a|1": _ir_votes(1, 1), "old|1": _ir_votes(1, 0, _IR_NOW - 10 ** 6)},
                        seen={"p": [3.0, 4.0], "gone": [0.01, 9.0]}, skip={"s": _IR_NOW, "t": 1.0},
                        spent=[[_IR_NOW, 3], [_IR_NOW - 9999, 5]])
        iranready.save(path, book, _IR_NOW)
        got = iranready.load(path)
        assert set(got["tcp"]) == {"a|1"} and got["seen"] == {"p": [3.0, 4.0]}, got
        assert got["skip"] == {"s": _IR_NOW} and got["spent"] == [[_IR_NOW, 3]]
        for text in ("{", "[]", '{"schema": 99, "tcp": {"a|1": {"AS1": [1, 2]}}}'):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            assert iranready.load(path) == iranready._empty(), text
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"schema": 1, "tcp": {"a": {"AS1": [1, "2"], "AS2": [1, True], "AS3": [1, 2]}, "b": 3, "c": {}},
                       "home": [], "skip": {"x": "1"}, "seen": {"p": [1, 0], "q": 1}, "spent": [[1], "x"]}, fh)
        assert iranready.load(path) == _ir_book(tcp={"a": {"AS3": [1, 2]}})


def test_zzz_ir_steady_servers_outrank_newcomers() -> None:
    book = iranready._empty()
    for n in range(12):
        iranready.remember(book, ["always"] + (["flicker"] if n % 2 else []))
    iranready.remember(book, ["always", "new"])
    always, new, flicker = (iranready.steadiness(book, p) for p in ("always", "new", "flicker"))
    assert always > new > flicker and iranready.steadiness(book, "never seen") == 0.5, (always, new, flicker)
    openly = iranready.Reach("open", 1.0, 100)
    ranks = [iranready.rank(openly, always, 900), iranready.rank(openly, new, 50),
             iranready.rank(openly._replace(score=0.4), always, 10), iranready.rank(iranready.Reach("unknown", 0, 0), always, 1),
             iranready.rank(iranready.Reach("blocked", 0, 0), always, 1)]
    assert ranks == sorted(ranks), "open by reach and steadiness, then unknown, then blocked"


# ── دسته‌ها با رأیِ ایران ──────────────────────────────────────────────────────

def _ir_round(hosts, delays=None):
    lines = {h: _id_vless(_ID_REAL, h) for h in hosts}
    delays = delays or {h: 100 + i for i, h in enumerate(hosts)}
    return lines, {"rounds": 3, "per_run_ok": [len(hosts)] * 3, "stable": set(lines.values()),
                   "ever_ok": set(lines.values()), "delays": {lines[h]: delays[h] for h in hosts},
                   "tls": {ln: "reality" for ln in lines.values()}, "flaky_pct": 0.0}


def test_zzz_ir_buckets_put_iran_first_and_never_a_blocked_server_in_the_top() -> None:
    hosts = ("1.0.0.1", "2.0.0.1", "3.0.0.1", "4.0.0.1", "5.0.0.1")
    lines, rr = _ir_round(hosts)
    book = _ir_book(tcp={"1.0.0.1|443": _ir_votes(0, 7), "3.0.0.1|443": _ir_votes(7, 0),
                         "5.0.0.1|443": _ir_votes(7, 0, ms=40)})
    b = pipeline.build_buckets(rr, top_n=4, book=book, now=_IR_NOW)
    order = [ln.split("@")[1].split(":")[0] for ln in b["verified"]]
    assert order == ["5.0.0.1", "3.0.0.1", "2.0.0.1", "4.0.0.1", "1.0.0.1"], order
    assert b["iran"] == [lines["5.0.0.1"], lines["3.0.0.1"]]
    assert b["top"] == b["verified"][:4] and lines["1.0.0.1"] not in b["top"]
    assert pipeline.build_buckets(rr, top_n=9, book=book, now=_IR_NOW)["stats"]["top_short_by"] == 5, \
        "a blocked server never fills an empty place"
    st = b["stats"]
    assert st["iran"] == {"open": 2, "blocked": 1, "unknown": 2, "carried_traffic": None, "published": 2,
                          "home_tested": 0, "in_top": 2}
    # رأیِ یک خانه هنوز «آزموده» نیست؛ دو تا هست
    home = {h: iranready._home_key(iranready.target_of(lines[h], identity.describe(lines[h]))) for h in hosts}
    asked_home = dict(book, home={home["5.0.0.1"]: _ir_votes(2, 1), home["3.0.0.1"]: _ir_votes(1, 0),
                                  home["2.0.0.1"]: _ir_votes(1, 0)})
    assert pipeline.build_buckets(rr, top_n=4, book=asked_home, now=_IR_NOW)["stats"]["iran"]["home_tested"] == 1
    # آزمونِ ترافیک: فقط سرورهای باز، و «انجام نشد» یعنی کسی حذف نمی‌شود
    asked: list = []
    b = pipeline.build_buckets(rr, top_n=4, book=book, now=_IR_NOW,
                               carries=lambda L: asked.append(list(L)) or {lines["3.0.0.1"]})
    assert asked == [[lines["5.0.0.1"], lines["3.0.0.1"]]] and b["iran"] == [lines["3.0.0.1"]]
    assert lines["5.0.0.1"] in b["verified"] and lines["5.0.0.1"] not in b["top"]
    assert len(pipeline.build_buckets(rr, book=book, now=_IR_NOW, carries=lambda L: None)["iran"]) == 2
    plain = pipeline.build_buckets(rr)
    assert plain["verified"] == [lines[h] for h in hosts] and plain["iran"] == [], "no readings: by delay, as before"


def test_zzz_ir_the_same_server_is_published_once_in_every_bucket() -> None:
    lines, rr = _ir_round(("1.0.0.1", "2.0.0.1"))
    twin = lines["1.0.0.1"] + "&fp=random&host=cloudflare.com"
    for part in ("stable", "ever_ok"):
        rr[part].add(twin)
    rr["delays"][twin], rr["tls"][twin] = 1, "reality"
    b = pipeline.build_buckets(rr)
    for cat in ("verified", "fast", "secure", "top"):
        assert sorted(b[cat]) == sorted(lines.values()), (cat, b[cat])
    assert b["stats"]["same_server"] == 1 and b["stats"]["stable"] == 3


def test_zzz_l3_later_rounds_test_only_the_survivors() -> None:
    """مرده‌ها گران‌ترین‌اند (هر کدام تا سرِ مهلت) و پس از یک شکست هرگز پایدار نمی‌شوند."""
    good, late, dead = (_id_vless(_ID_REAL, f"1.0.{i}.1") for i in range(3))
    rounds = [[_pl_row(good, delay=300), _pl_row(late), _pl_row(dead, status="failed", code=-1, success=0)],
              [_pl_row(good, delay=100), _pl_row(late, status="failed", code=-1, success=0), _pl_row(dead)],
              [_pl_row(good, delay=200), _pl_row(late), _pl_row(dead)]]
    with _StubL3(rounds) as stub:
        res = pipeline.run_l3_round([good, late, dead, good], rounds=3)
    assert stub.seen_lines == [[good, late, dead, good], [good, late, good], [good, good]], stub.seen_lines
    assert res["stable"] == {good} and res["ever_ok"] == {good, late} and res["per_run_ok"] == [2, 1, 1], res
    assert res["delays"] == {good: 200} and res["flaky_pct"] == 50.0


class _PagesXk:
    """
    xray-knifeِ قلابی که هر صفحه را جدا جواب می‌دهد: `answers[نشانی][لینک]` یکی از
    `ok`، `status403` و… یا `error` است. هر فراخوانی در `calls` می‌ماند.
    """

    def __init__(self, answers: dict, crash_on: str = "") -> None:
        self.answers, self.crash_on = answers, crash_on

    def __enter__(self) -> "_PagesXk":
        self.dir = _tmpdir(prefix="pagesxk_")
        self.binary, self.log = (os.path.join(self.dir, n) for n in ("xray-knife", "calls.jsonl"))
        with open(self.binary, "w", encoding="utf-8") as fh:
            fh.write(f"#!{sys.executable} -I\n" + "import json, sys\n"
                     f"A, CRASH, LOG = {self.answers!r}, {self.crash_on!r}, {self.log!r}\n" + '''
v = sys.argv; val = lambda f: v[v.index(f) + 1] if f in v else None
urls = (val("--test-urls") or val("-u")).split(","); links = [x.strip() for x in open(val("-f"), encoding="utf-8") if x.strip()]
open(LOG, "a").write(json.dumps([urls, links]) + "\\n")
if CRASH and CRASH in urls: sys.exit(3)
with open(val("-o"), "w", encoding="utf-8") as out:
    out.write("link,status,reason,tls,ip,delay,code,download,upload,location,ttfb,connect_time,success,total,endpoints\\n")
    for link in dict.fromkeys(links):
        got = [A.get(u, {}).get(link, "ok") for u in urls]; good = got.count("ok"); bad = next((g for g in got if g != "ok"), "")
        code = 204 if good == len(urls) else int(bad[6:]) if bad.startswith("status") else -1
        eps = "; ".join(u.split("/")[2].removeprefix("www.") + "=" + ("ok(120ms)" if g == "ok" else g) for u, g in zip(urls, got))
        out.write(f"{link},{'passed' if good == len(urls) else 'failed'},,tls,{'9.9.9.9' if code == 204 else 'null'},{120 if code == 204 else -1},{code},0,0,US,1,1,{good},{len(urls)},{eps}\\n")
''')
        os.chmod(self.binary, 0o755)
        self._old, realtest.XK_BIN = realtest.XK_BIN, self.binary
        return self

    def __exit__(self, *exc: object) -> None:
        realtest.XK_BIN = self._old

    @property
    def calls(self) -> list:
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(ln) for ln in fh]


_PG = [f"trojan://pw@192.0.2.{i}:443#{n}" for i, n in enumerate(("fine", "refused", "dead", "refused-twice"))]
_PG_ONE, _PG_TWO = realtest.TEST_URLS
_PG_WORLD = {_PG_ONE: {_PG[1]: "status403", _PG[2]: "error", _PG[3]: "status403"}, _PG_TWO: {_PG[3]: "status429"}}


def test_zzz_pg_a_refused_server_is_asked_on_the_next_page_and_a_dead_one_is_not() -> None:
    """۲۰۲۶-۱۲-۲۷: یک صفحه به خروجی‌ها 403 داد و بیش از نیمی از سرورهای سالم از فهرست افتادند."""
    with _PagesXk(_PG_WORLD) as xk:
        res = realtest.test_on_pages(_PG, threads=3)
        assert xk.calls == [[[_PG_ONE], _PG], [[_PG_TWO], [_PG[1], _PG[3]]]], xk.calls
    assert res["ok"] == _PG[:2] and sorted(res["failed"]) == sorted(_PG[2:]) and not res["broken"], res
    assert res["stats"]["pages"] == [{"url": _PG_ONE, "asked": 4, "ok": 1, "refused": 2},
                                     {"url": _PG_TWO, "asked": 2, "ok": 1, "refused": 1}], res["stats"]
    assert (res["stats"]["rows"], res["stats"]["ok"], res["stats"]["threads"], res["partial"]) == (4, 2, 3, False)
    assert res["rows"][_PG[1]]["ip"] == "9.9.9.9", "the row of the page that let it in is the one that counts"
    with _PagesXk({}) as xk:
        assert realtest.test_on_pages(_PG)["ok"] == _PG and len(xk.calls) == 1, "nobody refused: one page is enough"


def test_zzz_pg_only_an_http_answer_counts_as_a_refusal() -> None:
    for status, endpoints, want in (
            ("failed", "gstatic.com=status403", True), ("failed", "gstatic.com=status503", True),
            ("semi-passed", "gstatic.com=ok(9ms); speed.cloudflare.com=status403", True),
            ("failed", "gstatic.com=error", False), ("failed", "gstatic.com=slow(5898ms)", False),
            ("failed", "gstatic.com=status-1", False), ("broken", "", False), ("failed", None, False)):
        row = dict(_pl_row("x", status, code=403, success=0), endpoints=endpoints)
        assert realtest.was_refused(row) is want, (status, endpoints)
    assert realtest.was_refused(_pl_row("x")) is False


def test_zzz_pg_a_crash_on_the_second_page_keeps_the_answer_of_the_first() -> None:
    import contextlib
    import io
    with _PagesXk(_PG_WORLD, crash_on=_PG_TWO), contextlib.redirect_stderr(io.StringIO()) as err:
        res = realtest.test_on_pages(_PG)
    assert res["ok"] == _PG[:1] and len(res["stats"]["pages"]) == 1 and "2 refused configs" in err.getvalue()
    with _PagesXk(_PG_WORLD, crash_on=_PG_ONE):
        try:
            realtest.test_on_pages(_PG)
        except realtest.XrayKnifeFailed:
            return
    raise AssertionError("without the first page there is no answer at all: that must be loud")


def test_zzz_pg_a_caller_with_its_own_page_gets_only_that_page() -> None:
    world = {"https://a.example/x": {_PG[0]: "status403"}}
    for own in ({"test_url": "https://a.example/x"}, {"test_urls": ["https://a.example/x", _PG_ONE]}):
        with _PagesXk(world) as xk:
            assert realtest.test_on_pages(_PG, **own)["ok"] == _PG[1:]
            assert [urls for urls, _ in xk.calls] == [own.get("test_urls") or [own["test_url"]]], xk.calls


def test_zzz_pg_a_refusal_costs_nobody_the_place_in_verified() -> None:
    with _PagesXk(_PG_WORLD) as xk:
        res = pipeline.run_l3_round(_PG, rounds=3)
        assert [len(links) for _, links in xk.calls] == [4, 2, 2, 1, 2, 1], "every round forgives a refusal"
    assert res["stable"] == set(_PG[:2]) and res["per_run_ok"] == [2, 2, 2] and res["flaky_pct"] == 0.0, res
    assert res["exits"][_PG[1]] == ["9.9.9.9"] * 3 and res["delays"][_PG[1]] == 120
    assert res["pages"] == [{"url": _PG_ONE, "asked": 4, "ok": 1, "refused": 2},
                            {"url": _PG_TWO, "asked": 2, "ok": 1, "refused": 1}], "the first round is the full list"


def test_zzz_pg_a_page_that_turns_against_the_servers_is_reported() -> None:
    import contextlib
    import io
    page = lambda ok, refused: {"url": _PG_ONE, "asked": 9000, "ok": ok, "refused": refused}  # noqa: E731
    for pages, told in (([page(324, 373)], 1), ([page(4000, 60)], 0), ([page(2, 40)], 0), ([page(400, 45)], 0),
                        ([page(400, 50), page(0, 50)], 2), ([], 0)):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            assert len(pipeline.warn_refusals(pages)) == told, pages
        assert out.getvalue().count("::warning title=") == told and (told or not out.getvalue()), out.getvalue()


def test_zzz_pg_the_half_megabyte_has_a_second_host() -> None:
    first, second = (page["test_urls"][1] for page in pipeline.CARRY_PAGES)
    assert str(pipeline.CARRY_BYTES) in first and first.split("/")[2] != second.split("/")[2]
    refused = {link: "status403" for link in _PG[:3]}
    with _PagesXk({first: refused, second: {_PG[2]: "error"}}) as xk:
        assert pipeline.carry_traffic(_PG) == {_PG[0], _PG[1], _PG[3]}, "judged after both hosts, not after the first"
        assert [links for _, links in xk.calls] == [_PG, _PG[:3]]


def test_zzz_pg_tunnels_get_the_second_page_too() -> None:
    with _PagesXk(_PG_WORLD) as xk:
        assert tunnels.default_probe(_PG)["ok"] == _PG[:2] and len(xk.calls) == 2


def test_zzz_pg_the_files_and_the_website_name_the_real_pages() -> None:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    page = _PG_ONE.split("//www.")[1]
    for name in ("docs-src/template.html", "docs-src/i18n/en.json", "docs-src/i18n/fa.json"):
        with open(os.path.join(root, name), encoding="utf-8") as fh:
            text = fh.read()
        assert page in text and "GET</b> cp.cloudflare.com" not in text, name
    lines, rr = _ir_round(("1.0.0.1",))
    out = _tmpdir(prefix="pg_out_")
    pipeline.write_buckets(out, pipeline.build_buckets(rr))
    with open(os.path.join(out, "verified", "configs.txt"), encoding="utf-8") as fh:
        head = [ln for ln in fh if ln.startswith("# ")]
    assert all(any(url in ln for ln in head) for url in realtest.TEST_URLS), head


def test_zzz_ir_the_traffic_test_never_empties_the_list() -> None:
    lines = [f"l{i}" for i in range(4)]
    calls: list = []
    orig = realtest.test_lines
    try:
        def fake(rows, **kw):
            calls.append(kw)
            if ok is None:
                raise realtest.XrayKnifeFailed("x")
            return realtest.classify([_pl_row(L) if L in ok else _pl_row(L, "failed", code=-1, success=0)
                                      for L in rows])
        realtest.test_lines = fake
        for ok, want in ((lines[:3], set(lines[:3])), (lines[:2], set(lines[:2])), (lines[:1], None), (None, None)):
            assert pipeline.carry_traffic(lines, threads=7) == want, ok
        assert calls[0]["test_urls"] == pipeline.CARRY_PAGES[0]["test_urls"] and calls[0]["threads"] == 7
        assert len(calls) == 4, "a server that gave no answer is not asked on the second host"
        assert calls[0]["mdelay_ms"] == pipeline.CARRY_MS < calls[0]["timeout_ms"], \
            "a download cut at the deadline must count as too slow, not as finished"
    finally:
        realtest.test_lines = orig


def test_zzz_ir_files_and_index_appear_only_with_readings() -> None:
    lines, rr = _ir_round(("1.0.0.1", "2.0.0.1"))
    out = _tmpdir(prefix="ir_out_")
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as fh:
        json.dump({"primary_base": "https://p", "mirror_base": "https://m", "categories": {}}, fh)

    def index() -> dict:
        with open(os.path.join(out, "index.json"), encoding="utf-8") as fh:
            return json.load(fh)["cascade_categories"]
    b = pipeline.build_buckets(rr)
    pipeline.write_buckets(out, b)
    pipeline.merge_index(out, b)
    assert not os.path.exists(os.path.join(out, "iran")) and "iran" not in index()
    os.makedirs(os.path.join(out, "iran"))               # بازمانده‌ای از پیش، بی رأیِ این دور
    with open(os.path.join(out, "iran", "configs.txt"), "w", encoding="utf-8") as fh:
        fh.write("old\n")
    pipeline.merge_index(out, b)
    assert "iran" not in index(), "a leftover folder is not this round's list"
    b = pipeline.build_buckets(rr, book=_ir_book(tcp={"1.0.0.1|443": _ir_votes(7, 0)}), now=_IR_NOW)
    pipeline.write_buckets(out, b)
    pipeline.merge_index(out, b)
    assert sorted(os.listdir(os.path.join(out, "iran"))) == ["clash.yaml", "configs.txt", "configs_base64.txt", "singbox.json"]
    with open(os.path.join(out, "iran", "configs.txt"), encoding="utf-8") as fh:
        text = fh.read()
    assert "IRAN READY — 1 configs" in text and lines["1.0.0.1"] in text and lines["2.0.0.1"] not in text
    assert "Tried so far: 0 of 1." in text, "no claim about a test that has not happened yet"
    assert index()["iran"]["unique"] == 1 and index()["iran"]["files"]["clash_yaml"] == "https://p/iran/clash.yaml"
    with open(os.path.join(out, "top100.txt"), encoding="utf-8") as fh:
        head = fh.read()
    assert "1 of them were reached from networks inside Iran" in head and "sorted by median delay" not in head


def test_zzz_ir_the_cascade_hands_over_targets_and_remembers_servers() -> None:
    lines, rr = _ir_round(("1.0.0.1", "2.0.0.1"))
    out = _tmpdir(prefix="ir_run_")
    keep = (reachability.check_lines, pipeline.exit_country)
    rows = [_pl_row(ln, tls="reality") for ln in lines.values()]
    try:
        reachability.check_lines = lambda L: {
            "kept_open": list(lines.values()), "addrs": {}, "stats": {
                "configs_in": 2, "configs_open": 2, "configs_open_pct": 100.0, "dns_failed": 0, "dns_s": 0, "tcp_s": 0,
                "fd_before": 1, "fd_after": 1}}
        pipeline.exit_country = lambda: None
        for n in (1, 2):
            with _StubL3([rows] * 3):
                pipeline.run_pipeline(list(lines.values()), out)
    finally:
        reachability.check_lines, pipeline.exit_country = keep
    assert {t.host for t in iranready.read_servers(out)} == {"1.0.0.1", "2.0.0.1"}
    book = iranready.load(os.path.join(out, iranready.CACHE_DIR, iranready.BOOK_NAME))
    assert book["seen"]["1.0.0.1|443"] == [1.9, 1.9], book["seen"]


def test_zzz_ir_an_old_list_from_iran_outlives_a_round_without_readings() -> None:
    """`iran/` اختیاری است: اگر این دور ساخته نشود نسخهٔ قبلی با `stale` می‌ماند."""
    out = _tmpdir(prefix="ir_lkg_")

    def put(cats) -> None:
        for c in cats:
            os.makedirs(os.path.join(out, c), exist_ok=True)
            for f in ("configs.txt", "configs_base64.txt", "clash.yaml", "singbox.json"):
                with open(os.path.join(out, c, f), "w") as fh:
                    fh.write("# tested: 2026-12-24 01:00 UTC\nvless://x\n")
        with open(os.path.join(out, "top100.txt"), "w") as fh:
            fh.write("vless://x\n")

    def doc(name, value=None):
        path = os.path.join(out, name)
        if value is not None:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(value, fh)
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    put(("verified", "fast", "secure", "iran"))
    doc("index.json", {"cascade_categories": {"iran": {"unique": 7}, "verified": {"unique": 9}}})
    doc("health.json", {})
    lkg.stash(out, "cascade")
    assert not os.path.exists(os.path.join(out, "iran"))
    put(("verified", "fast", "secure"))
    doc("index.json", {"cascade_categories": {"verified": {"unique": 5}}})
    block = lkg.settle(out, "cascade", producer_ok=True,
                       now=_lkg_dt.datetime(2026, 12, 24, 3, 0, tzinfo=_lkg_dt.timezone.utc))
    assert block["state"] == "fresh" and block["restored_optional"] == ["iran"], block
    cats = doc("index.json")["cascade_categories"]
    assert cats["iran"] == {"unique": 7, "stale": True} and cats["verified"] == {"unique": 5}, cats
    assert os.path.isfile(os.path.join(out, "iran", "configs.txt"))


def test_zzz_ir_workflow_reads_before_and_asks_after_the_cascade() -> None:
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    names = [x["name"] for x in steps]
    at = {k: next(i for i, n in enumerate(names) if n.startswith(k)) for k in (
        "🗺️ Restore the readings from Iran", "🧬 Verify", "🧯 Settle cascade", "🇮🇷 Ask", "🇮🇷 Collect",
        "🗺️ Save the readings from Iran", "🔍 Validate", "🚀 Publish")}
    assert list(at.values()) == sorted(at.values()), at
    restore, ask, collect, save = (steps[at[k]] for k in (
        "🗺️ Restore the readings from Iran", "🇮🇷 Ask", "🇮🇷 Collect", "🗺️ Save the readings from Iran"))
    path = "/".join((iranready.CACHE_DIR, iranready.BOOK_NAME))
    assert restore["with"]["path"] == save["with"]["path"] == path
    assert restore["with"]["key"] == save["with"]["key"] and restore["with"]["restore-keys"].strip() == "iran-reach-"
    assert all(x["continue-on-error"] is True for x in (restore, ask, collect, save)), "never blocks publishing"
    assert "iranready.py" in ask["run"] and ask["run"].rstrip().endswith("> .cache/iranready/pid") and "nohup" in ask["run"]
    assert "cascade_fresh == 'true'" in ask["if"]
    wait = int(re.search(r"seq (\d+)", collect["run"]).group(1))
    assert 231 + wait >= iranready.ROUND_SECONDS and wait <= 90 and collect["timeout-minutes"] <= 3, \
        "the round must end by itself before it is stopped"
    assert "iranready.py report" in collect["run"].splitlines()[-1]


# ── خروجیِ واقعی، و تونل‌ها ───────────────────────────────────────────────────

class _GeoTable:
    """`geo.country_of_ip` از یک جدول؛ آزمون به پایگاهِ دادهٔ ماه وابسته نمی‌شود."""

    def __init__(self, **by_code) -> None:
        self.table = {ip: cc for cc, ips in by_code.items() for ip in ips}

    def __enter__(self) -> "_GeoTable":
        self.keep, geo.country_of_ip = geo.country_of_ip, self.table.get
        return self

    def __exit__(self, *exc: object) -> None:
        geo.country_of_ip = self.keep


def _tu_line(host: str, name: str = "RU 🇷🇺", port: int = 443, uid: str = _ID_U) -> str:
    return f"{_id_vless(_ID_REAL, host, port, uid)}#{name} | @Raydikalx | 000000"


def test_zzz_ex_the_exit_country_is_what_most_rounds_saw() -> None:
    with _GeoTable(DE=["1.1.1.1", "1.1.1.2"], NL=["2.2.2.2"]):
        assert exits.country(["2.2.2.2", "1.1.1.1", "1.1.1.2"]) == "DE"
        assert exits.country(["2.2.2.2", "1.1.1.1"]) == "NL", "a tie goes to the first seen, always the same way"
        assert exits.country(["7.7.7.7"]) is None and exits.country([]) is None
        assert exits.country(["7.7.7.7", "2.2.2.2"]) == "NL"


def test_zzz_ex_a_new_name_is_the_same_connection() -> None:
    lines = [_id_vless(_ID_REAL), _id_vmess(), _id_vmess(name="old"), "trojan://p@1.2.3.4:443?sni=a.example.com",
             "ss://YWVzLTI1Ni1nY206cA==@1.2.3.4:443", "hysteria2://p@1.2.3.4:443?sni=a.example.com",
             f"vmess://{_ID_U}@1.2.3.4:443?type=ws"]
    for raw in lines:
        line = core.brand_remark(raw)
        for code, via, want in (("DE", "", "DE 🇩🇪 | @Raydikalx | "), ("DE", "IR", "DE 🇩🇪 | @Raydikalx | IR➜DE "),
                                ("IR", "IR", "IR 🇮🇷 | @Raydikalx | ")):
            new = core.rename(line, code, via)
            name = core.remark_of(new)
            assert name == want + core.stable_label(raw), (raw[:20], name)
            assert identity.connection_key(new) == identity.connection_key(raw)
            assert countries.country_code_of(new) == code and core.is_branded(new)
            assert core.rename(new, code, via) == new, "naming twice changes nothing"
            assert new.count("#") <= 1 and "old" not in name
            if raw == lines[2]:
                obj = json.loads(base64.b64decode(new[8:]))
                assert obj["name"] == obj["ps"] == name, "some clients show the second field"


def test_zzz_ex_a_round_is_renamed_by_its_exits() -> None:
    lines, rr = _ir_round(("1.0.0.1", "2.0.0.1", "3.0.0.1"))
    a, b, c = (f"{lines[h]}#RU 🇷🇺 | @Raydikalx | x" for h in ("1.0.0.1", "2.0.0.1", "3.0.0.1"))
    rr = dict(rr, stable={a, b, c}, ever_ok={a, b, c, "gone"}, delays={a: 1, b: 2, c: 3}, tls={a: "reality", "gone": "x"},
              exits={a: ["8.8.8.8"], b: ["9.9.9.9"], c: ["7.7.7.7"]})
    with _GeoTable(DE=["8.8.8.8"], RU=["9.9.9.9"]):
        new, stats = exits.name_by_exit(rr, None, {"1.0.0.1": "RU", "2.0.0.1": "RU"})
    names = {core.remark_of(ln).rsplit(" ", 1)[0]: ln for ln in new["stable"]}
    assert set(names) == {"DE 🇩🇪 | @Raydikalx | RU➜DE", "RU 🇷🇺 | @Raydikalx |"}, names
    assert c in new["stable"] and c not in new["exits"], "what was not seen keeps its name and claims nothing"
    assert len(new["exits"]) == 2 and set(new["exits"]) <= new["stable"]
    assert sorted(new["delays"].values()) == [1, 2, 3] and set(new["delays"]) == new["stable"]
    assert "gone" in new["ever_ok"] and "gone" in new["tls"] and len(new["ever_ok"]) == 4
    assert stats == {"known": 2, "unknown": 1, "not_the_server_country": 1, "through_a_tunnel": 1}, stats
    with _GeoTable(DE=["8.8.8.8"]):
        assert exits.name_by_exit(rr)[1]["through_a_tunnel"] == 0, "without proof there is no arrow"


def test_zzz_ex_the_rounds_keep_the_exit_addresses() -> None:
    a, b = _id_vless(_ID_REAL, "1.0.0.1"), _id_vless(_ID_REAL, "2.0.0.1")
    rows = [[dict(_pl_row(a), ip=ip), dict(_pl_row(b), ip="null")] for ip in ("5.5.5.5", "null", "6.6.6.6")]
    with _StubL3(rows):
        rr = pipeline.run_l3_round([a, b], rounds=3)
    assert rr["exits"] == {a: ["5.5.5.5", "6.6.6.6"]}, rr["exits"]


def test_zzz_ex_countries_are_where_the_traffic_comes_out() -> None:
    """گزارشِ مالک: از فهرستِ «Iran» کانفیگی گرفت که در آلمان بیرون می‌آمد."""
    lines, _ = _ir_round(("1.0.0.1", "2.0.0.1", "3.0.0.1"))
    named = [f"{ln}#IR 🇮🇷 | @Raydikalx | x" for ln in lines.values()]
    out = _tmpdir(prefix="ex_run_")
    os.makedirs(os.path.join(out, tunnels.CACHE_DIR))
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as fh:
        json.dump({"primary_base": "https://p", "categories": {}}, fh)
    with open(os.path.join(out, "health.json"), "w", encoding="utf-8") as fh:
        json.dump({}, fh)
    book = dict(tunnels._empty(), stands={"1.0.0.1": [int(time.time()), "IR", 1], "2.0.0.1": [int(time.time()), "IR", 0]})
    tunnels.save(os.path.join(out, tunnels.CACHE_DIR, tunnels.BOOK_NAME), book, time.time())
    keep = (reachability.check_lines, pipeline.exit_country, pipeline.carry_traffic)
    rows = [dict(_pl_row(named[0], tls="reality"), ip="8.8.8.8"), dict(_pl_row(named[1], tls="reality"), ip="8.8.8.8"),
            dict(_pl_row(named[2], tls="reality"), ip="null")]
    try:
        reachability.check_lines = lambda L: {
            "kept_open": named, "addrs": {}, "stats": {
                "configs_in": 3, "configs_open": 3, "configs_open_pct": 100.0, "dns_failed": 0, "dns_s": 0, "tcp_s": 0,
                "fd_before": 1, "fd_after": 1}}
        pipeline.exit_country = lambda: None
        with _StubL3([rows] * 3), _GeoTable(DE=["8.8.8.8"], IR=["1.0.0.1", "2.0.0.1", "3.0.0.1"]):
            pipeline.run_pipeline(named, out)
    finally:
        reachability.check_lines, pipeline.exit_country, pipeline.carry_traffic = keep
    with open(os.path.join(out, "Countries", "index.json"), encoding="utf-8") as fh:
        doc = json.load(fh)
    assert [(c["code"], c["count"]) for c in doc["countries"]] == [("DE", 2)], doc["countries"]
    assert "exit address" in doc["location_method"]
    with open(os.path.join(out, "verified", "configs.txt"), encoding="utf-8") as fh:
        names = sorted(core.remark_of(ln.strip())[:34] for ln in fh if "://" in ln and not ln.startswith("#"))
    assert [n.split("| ")[-1][:6] for n in names if n.startswith("DE")].count("IR➜DE ") == 1, names
    assert sum(n.startswith("IR 🇮🇷") for n in names) == 1, "an unseen exit keeps the server's country, outside Countries/"
    with open(os.path.join(out, "health.json"), encoding="utf-8") as fh:
        assert json.load(fh)["cascade"]["exits"] == {
            "known": 2, "unknown": 1, "not_the_server_country": 2, "through_a_tunnel": 1}
    head = countries.header_for("Germany", "DE", 2)
    assert "comes OUT" in head and "SERVER is" not in head and head.count("\n") == 9


def test_zzz_tu_a_server_stands_where_it_is_nearest() -> None:
    """عددها سنجیده‌اند (۲۰۲۶-۱۲-۲۴)، از نقطه‌های همان کشور و از آلمان."""
    yes = ([1.3, 1.45], 77), ([55.7, 66.6], 92.7), ([65.9, 71.8], 114.8), ([6.6, None], 147.3), ([46.7, 58.3], 84.6), ([4.1, 4.7], 28.1)
    no = ([None, 94.6], 5.9), ([17.0, 16.3], 6.9), ([1.28, 8.8], 11.5), ([28.6, None], 26.9)
    assert all(tunnels.stands_in(a, b) is True for a, b in yes) and all(tunnels.stands_in(a, b) is False for a, b in no)
    assert tunnels.stands_in([None, None], 80) is None and tunnels.stands_in([], 80) is None
    assert tunnels.stands_in([2.0], None) is None, "half an answer is no answer"
    assert tunnels.stands_in([73.6, None], 74.1) is None, "far from both: one odd route must not hide a real tunnel"


class _TuNet:
    """Globalpingِ ساختگی: زمانِ اتصال از هر کشور به هر نشانی."""

    def __init__(self, times=None, code: int = 202) -> None:
        self.times, self.code, self.asked, self.now = times or {}, code, [], float(_IR_NOW)

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def http(self, url, payload=None, timeout=20.0):
        if payload is not None:
            self.asked.append(payload)
            return (self.code, {"id": str(len(self.asked) - 1), "probesCount": 3}) if self.code == 202 else (self.code, None)
        p = self.asked[int(url.rsplit("/", 1)[1])]
        cc = p["locations"][0]["country"]
        near, far = self.times.get(p["target"], (None, None))
        row = lambda c, ms: {"probe": {"country": c}, "result": {"stats": {"min": ms}}}
        return 200, {"status": "finished", "results": [row(cc, near), row(cc, None), row("DE", far)]}


def test_zzz_tu_the_location_question_is_small_and_within_the_hourly_limit() -> None:
    net = _TuNet({"1.0.0.1": (2, 80), "2.0.0.1": (90, 5)})
    book = tunnels._empty()
    ask = lambda want: tunnels.locate(book, want, deadline=net.now + 900, clock=net.clock, sleep=net.sleep, http=net.http)
    assert ask([("1.0.0.1", 443, "IR"), ("1.0.0.1", 80, "IR"), ("2.0.0.1", 443, "IR"), ("3.0.0.1", 443, "IR")]) == 3
    assert [book["stands"][f"{i}.0.0.1"][1:] for i in (1, 2, 3)] == [["IR", 1], ["IR", 0], ["IR", None]]
    assert net.asked[0] == {"type": "ping", "target": "1.0.0.1", "measurementOptions": {
        "protocol": "TCP", "port": 443, "packets": 3}, "locations": [{"country": "IR", "limit": 2}, {"country": "DE", "limit": 1}]}
    three = [(f"{i}.0.0.1", 443, "IR") for i in (1, 2, 3)]
    net.now += tunnels.ASK_AGAIN_SECONDS + 60
    assert ask(three) == 1, "only the unclear one is asked again so soon"
    net.now += tunnels.NOT_HERE_SECONDS
    assert ask(three) == 2, "a 'no' is checked again after a day, a 'yes' after a week"
    assert tunnels.ASK_AGAIN_SECONDS < tunnels.NOT_HERE_SECONDS < tunnels.STANDS_SECONDS
    many = [(f"9.0.{i}.1", 443, "RU") for i in range(99)]
    assert ask(many) == tunnels.GP_PER_RUN // tunnels.GP_TESTS
    for _ in range(9):
        ask(many)
    assert sum(n for at, n in book["spent"] if net.now - at <= 3600) <= tunnels.GP_PER_HOUR
    assert iranready.GP_PER_HOUR + tunnels.GP_PER_HOUR <= 250, "both modules together stay under the service's limit"
    for code, marked in ((422, 1), (400, 1), (429, 0), (0, 0)):
        net, book = _TuNet(code=code), tunnels._empty()
        ask([("1.0.0.1", 443, "TM")])
        assert len(book["stands"]) == marked and not book["spent"], (code, book)


def test_zzz_tu_the_plan_and_the_patient_test() -> None:
    now = float(_IR_NOW)
    book = dict(tunnels._empty(), lines={"works": [now - 900, now - 900, 3, 4], "old": [now - 9000, 0, 0, 1],
                                         "older": [now - 99000, now - 99000, 1, 2], "worked": [now - 60, now - 3600, 1, 2]})
    assert tunnels.plan(["old", "new", "works", "older", "worked"], book, now) == ["works", "worked", "new", "older", "old"]
    good = {"always": "yyy", "twice": "yny", "late": "nyy", "once": "ynn", "never": "nnn"}
    asked: list = []

    def probe(lines):
        asked.append(sorted(lines))
        ok = [ln for ln in lines if good[ln][len(asked) - 1] == "y"]
        return {"ok": ok, "rows": {ln: {"ip": "5.5.5.5" if ln != "twice" else "null", "delay": str(len(asked) * 100)} for ln in ok}}
    clock = lambda: now
    got = tunnels.works(list(good), frozenset(), probe, deadline=now + 900, clock=clock)
    assert set(got) == {"always", "twice"} and got["always"] == ([100, 200], ["5.5.5.5"] * 2) and got["twice"][1] == []
    assert asked == [sorted(good), ["always", "once", "twice"], ["once", "twice"]], asked
    asked.clear()
    assert set(tunnels.works(list(good), frozenset({"late"}), probe, deadline=now + 900, clock=clock)) == {"always", "twice", "late"}
    asked.clear()
    assert tunnels.works(list(good), frozenset(), probe, deadline=now + 10, clock=clock) == {} and not asked, "no time, no claim"
    assert tunnels.PATIENCE_MS >= 3 * realtest.MDELAY_MS, "the detour is ours, not the user's"


def _tu_run(net, out, *, good=(), extra=(), exits_=None, is_open=None):
    """یک دورِ کاملِ `tunnels.test` با شبکهٔ ساختگی."""
    seen: dict = {"dialled": [], "tested": []}

    def dial(lines):
        seen["dialled"] += lines
        return {"kept_open": [ln for ln in lines if is_open is None or any(h in ln for h in is_open)],
                "addrs": {"n1.example.com": ("4.0.0.1",)}}

    def probe(lines):
        seen["tested"] += lines
        seen.setdefault("sizes", []).append(len(lines))
        ok = [ln for ln in lines if any(h in ln for h in good)]
        return {"ok": ok, "rows": {ln: {"ip": next((ip for h, ip in (exits_ or {}).items() if h in ln), "8.8.8.8"),
                                        "delay": "900"} for ln in ok}}
    res = tunnels.test(out, clock=net.clock, sleep=net.sleep, http=net.http, probe=probe, dial=dial,
                       extra=lambda urls: list(extra))
    return res, seen


def _tu_out(all_lines, verified=()) -> str:
    out = _tmpdir(prefix="tu_")
    for cat, lines in (("all", all_lines), ("verified", verified)):
        os.makedirs(os.path.join(out, cat))
        with open(os.path.join(out, cat, "configs.txt"), "w", encoding="utf-8") as fh:
            fh.write("# head\n" + "\n".join(lines) + "\n")
    for name, doc in (("index.json", {"primary_base": "https://p", "mirror_base": "https://m"}), ("health.json", {"cascade": 1})):
        with open(os.path.join(out, name), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
    return out


def test_zzz_tu_only_proven_tunnels_are_published() -> None:
    lines = [_tu_line("1.0.0.1"), _tu_line("2.0.0.1", "IR 🇮🇷"), _tu_line("3.0.0.1", "IR 🇮🇷"), _tu_line("5.0.0.1"),
             _tu_line("6.0.0.1"), _tu_line("7.0.0.1", "DE 🇩🇪"), _tu_line("8.0.0.1")]
    passed = [core.rename(lines[0], "DE"), core.rename(lines[5], "NL"), _tu_line("6.0.0.1")]
    out = _tu_out(lines, passed)
    net = _TuNet({"1.0.0.1": (3, 40), "2.0.0.1": (1, 77), "3.0.0.1": (95, 6), "9.0.0.1": (60, 95)})
    extra = [_tu_line("9.0.0.1"), _tu_line("7.7.7.7", "US 🇺🇸")]
    with _GeoTable(TR=["8.8.8.8"], RU=["6.6.6.6"], FI=["7.7.7.1"]):
        res, seen = _tu_run(net, out, good=("2.0.0.1", "3.0.0.1", "5.0.0.1", "9.0.0.1"), extra=extra,
                            exits_={"5.0.0.1": "6.6.6.6", "9.0.0.1": "7.7.7.1"})
        dialled = {ln.split("@")[1].split(":")[0] for ln in seen["dialled"]}
        assert dialled == {"2.0.0.1", "3.0.0.1", "5.0.0.1", "8.0.0.1", "9.0.0.1"}, \
            "verified ones have been tested already, other countries are no candidates"
        got = {(t["entry"], t["exit"], t["line"].split("@")[1].split(":")[0], t["verified"]) for t in res["tunnels"]}
        assert got == {("RU", "DE", "1.0.0.1", True), ("IR", "TR", "2.0.0.1", False), ("RU", "FI", "9.0.0.1", False)}, got
        st = res["stats"]
        assert (st["stand_elsewhere"], st["location_unknown"], st["in_verified"], st["come_out_abroad"]) == (1, 0, 2, 4), st
        assert all("6.0.0.1" not in t["line"] and "5.0.0.1" not in t["line"] for t in res["tunnels"]), "exit at home is no tunnel"
        stats = tunnels.finish(out, clock=net.clock)
    assert stats["countries"] == 2 and sorted(os.listdir(os.path.join(out, "Tunnels")))[-1] == "index.json"
    with open(os.path.join(out, "Tunnels", "index.json"), encoding="utf-8") as fh:
        doc = json.load(fh)
    assert {c["code"]: (c["count"], c["exits"]) for c in doc["countries"]} == {"RU": (2, {"DE": 1, "FI": 1}), "IR": (1, {"TR": 1})}
    iran = next(c for c in doc["countries"] if c["code"] == "IR")["file"]
    with open(os.path.join(out, iran), encoding="utf-8") as fh:
        text = fh.read()
    assert "TR 🇹🇷 | @Raydikalx | IR➜TR " in text and "# tested: " in text and "THAT country" in text and "1 configs" in text
    with open(os.path.join(out, "index.json"), encoding="utf-8") as fh:
        block = json.load(fh)["tunnels"]
    assert (block["count"], block["configs"], block["index"]) == (2, 3, "https://p/Tunnels/index.json"), block
    with open(os.path.join(out, "health.json"), encoding="utf-8") as fh:
        health = json.load(fh)
    assert health["cascade"] == 1 and health["tunnels"]["published"] == {"IR": 1, "RU": 2}
    assert not any(ln.split("#")[0] in json.dumps(health) + json.dumps(net.asked) for ln in lines), "no config leaves by the side door"
    assert tunnels.proven(out, now=net.now) == {"1.0.0.1": "RU", "2.0.0.1": "IR", "9.0.0.1": "RU"}


def test_zzz_tu_turns_are_shared_and_remembered() -> None:
    lines = [_tu_line(f"1.0.{i}.1") for i in range(30)]
    out, net = _tu_out(lines), _TuNet({f"1.0.{i}.1": (3, 40) for i in range(30)})
    keep = tunnels.TESTS, tunnels.DIALS
    try:
        tunnels.TESTS, tunnels.DIALS = 10, 20
        with _GeoTable(DE=["8.8.8.8"]):
            seen_all: list = []
            for turn in range(4):
                res, seen = _tu_run(net, out, good=("1.0.3.1:",), is_open=[f"1.0.{i}.1:" for i in range(0, 30, 2)] + ["1.0.3.1:"])
                assert len(seen["dialled"]) <= 20
                seen_all += seen["tested"]
                net.now += 900
    finally:
        tunnels.TESTS, tunnels.DIALS = keep
    assert {ln.split("@")[1].split(":")[0] for ln in seen_all} == {f"1.0.{i}.1" for i in range(0, 30, 2)} | {"1.0.3.1"}, \
        "every open server gets its turn"
    assert res["stats"]["never_tested"] == 0 and [t["line"].split("@")[1][:7] for t in res["tunnels"]] == ["1.0.3.1"]
    book = tunnels.load(os.path.join(out, tunnels.CACHE_DIR, tunnels.BOOK_NAME))
    assert len(book["lines"]) == 30 and tunnels.steadiness(book, tunnels.line_key(lines[3])) > 0.6 > \
        tunnels.steadiness(book, tunnels.line_key(lines[4]))


def test_zzz_tu_an_open_server_that_had_no_turn_is_still_new() -> None:
    lines = [_tu_line(f"1.0.{i}.1") for i in range(30)]
    out, net = _tu_out(lines), _TuNet()
    keep = tunnels.TESTS
    try:
        tunnels.TESTS = 4
        with _GeoTable(DE=["8.8.8.8"]):
            res, seen = _tu_run(net, out, is_open=[f"1.0.{i}.1:" for i in range(16)])
    finally:
        tunnels.TESTS = keep
    assert seen["sizes"] == [4] and res["stats"]["open"] == 16, seen["sizes"]
    assert res["stats"]["never_tested"] == 12, "14 closed and 4 tested ones are done, the other 12 come first next time"


def test_zzz_tu_one_line_per_server_even_by_name_and_address() -> None:
    lines = [_tu_line("4.0.0.1"), _tu_line("n1.example.com")]
    out, net = _tu_out(lines), _TuNet({"4.0.0.1": (3, 40)})
    with _GeoTable(DE=["8.8.8.8"]):
        res, _ = _tu_run(net, out, good=("4.0.0.1", "n1.example.com"))
    assert len(res["tunnels"]) == 1 and len(net.asked) == 1, res["tunnels"]


def test_zzz_tu_a_failed_or_old_test_publishes_nothing_new() -> None:
    out, net = _tu_out([_tu_line("1.0.0.1")]), _TuNet({"1.0.0.1": (3, 40)})
    assert tunnels.finish(out, clock=net.clock) is None and not os.path.exists(os.path.join(out, "Tunnels"))
    with open(os.path.join(out, "health.json"), encoding="utf-8") as fh:
        assert json.load(fh) == {"cascade": 1, "tunnels": {"status": "no fresh result this round"}}
    with _GeoTable(DE=["8.8.8.8"]):
        _tu_run(net, out, good=("1.0.0.1",))
        assert tunnels.finish(out, clock=net.clock)["configs"] == 1
        net.now += 3600
        assert tunnels.finish(out, clock=net.clock) is None, "a result of an earlier round is not fresh"
        assert os.path.isfile(os.path.join(out, "Tunnels", "index.json")), "and what is published stays"
        _tu_run(net, out, good=())
        assert tunnels.finish(out, clock=net.clock)["configs"] == 0
    assert os.listdir(os.path.join(out, "Tunnels")) == [], "a tunnel that no longer works is not advertised"
    with open(os.path.join(out, "index.json"), encoding="utf-8") as fh:
        assert "tunnels" not in json.load(fh)

    def broken(urls):
        raise OSError("no network")
    with _GeoTable(DE=["8.8.8.8"]):
        res = tunnels.test(out, clock=net.clock, sleep=net.sleep, http=net.http, extra=broken,
                           probe=lambda L: {"ok": [], "rows": {}}, dial=lambda L: {"kept_open": L, "addrs": {}})
    assert res["stats"]["tested"] == 1, "the extra sources never stop the round"


def test_zzz_tu_a_damaged_book_is_an_empty_book() -> None:
    out = _tmpdir(prefix="tu_book_")
    path = os.path.join(out, tunnels.CACHE_DIR, tunnels.BOOK_NAME)
    assert tunnels.load(path) == tunnels._empty() and tunnels.proven(out) == {}
    good = dict(tunnels._empty(), lines={"a": [1.0, 1.0, 1.0, 1.0]}, stands={"1.1.1.1": [1, "IR", 1]}, spent=[[1.0, 3]])
    bad = dict(good, lines={"a": [1.0, 1.0, 1.0, 1.0], "b": [1], "c": "x", "d": [1, 2, 3, None]},
               stands={"1.1.1.1": [1, "IR", 1], "2.2.2.2": [1, 5, 1], "3.3.3.3": "x"}, spent=[[1.0, 3], 7])
    for doc, want in ((bad, good), (dict(bad, schema=9), tunnels._empty()), ([], tunnels._empty()), ({"schema": 1}, tunnels._empty())):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        assert tunnels.load(path) == want, doc
    now = float(_IR_NOW)
    tunnels.save(path, dict(tunnels._empty(), lines={"old": [now - tunnels.FORGET_SECONDS - 9, 0, 0, 1], "new": [now, 0, 0, 1]},
                            stands={"1.1.1.1": [now - tunnels.STANDS_SECONDS - 9, "IR", 1]}, spent=[[now - 9999, 3]]), now)
    book = tunnels.load(path)
    assert list(book["lines"]) == ["new"] and not book["stands"] and not book["spent"]


def test_zzz_tu_the_extra_sources_feed_nothing_else() -> None:
    urls = sources.TUNNEL_SOURCES
    assert len(urls) == len(set(urls)) == 6 and not set(urls) & set(sources.all_sources())
    assert all(re.match(r"https://raw\.githubusercontent\.com/[^/]+/[^/]+/.+[^/]$", u) for u in urls), urls
    calls: list = []
    keep = aggregate.fetch_all, tunnels.EXTRA_LINES
    try:
        aggregate.fetch_all = lambda L: calls.append(L) or {urls[0]: [
            "vless://00000000-0000-0000-0000-000000000000@0.0.0.0:443#App not supported",
            _id_vless(_ID_REAL, "1.0.0.1") + "#ad @spam", _id_vless(_ID_REAL, "1.0.0.1") + "#again"]}
        got = tunnels.more_lines(urls)
        tunnels.EXTRA_LINES = 1
        assert tunnels.more_lines(urls) == [], "a source that suddenly grows does not slow the round down"
        calls.pop()
    finally:
        aggregate.fetch_all, tunnels.EXTRA_LINES = keep
    assert calls == [urls] and len(got) == 1 and core.is_branded(got[0]) and "spam" not in got[0]
    assert tunnels.more_lines([]) == []
    assert {"IR", "RU", "CN"} <= tunnels.ENTRY and not {"DE", "US", "NL"} & tunnels.ENTRY


def test_zzz_tu_workflow_order_and_paths() -> None:
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    names = [x["name"] for x in steps]
    at = [next(i for i, n in enumerate(names) if n.startswith(k)) for k in (
        "🗺️ Restore the tunnel book", "🧬 Verify", "🧯 Settle cascade", "🚇 Test the tunnels", "🟢 Google Ready", "🧯 Settle Meta",
        "🚇 Collect the tunnels", "🗺️ Save the tunnel book", "🔍 Validate", "🚀 Publish")]
    assert at == sorted(at), at
    restore, ask, collect, save = (steps[at[i]] for i in (0, 3, 6, 7))
    path = "/".join((tunnels.CACHE_DIR, tunnels.BOOK_NAME))
    assert restore["with"]["path"] == save["with"]["path"] == path and restore["with"]["key"] == save["with"]["key"]
    assert restore["with"]["restore-keys"].strip() == "tunnel-book-"
    assert all(x["continue-on-error"] is True for x in (restore, ask, collect, save)), "never blocks publishing"
    assert "tunnels.py test" in ask["run"] and "nohup" in ask["run"] and "cascade_fresh == 'true'" in ask["if"]
    assert "rm -f .cache/tunnels/result.json" in ask["run"] and ask["run"].rstrip().endswith("> .cache/tunnels/pid")
    wait = int(re.search(r"seq (\d+)", collect["run"]).group(1))
    assert 200 + wait >= tunnels.TEST_SECONDS + 40 and wait <= 90 and collect["timeout-minutes"] <= 3
    assert "tunnels.py finish" in collect["run"].splitlines()[-1]
    text = "\n".join(x.get("run", "") for x in steps)
    assert all(tunnels.TUNNELS_DIR in m.split() for m in re.findall(r'OUTPUT_PATHS="([^"]+)"', text)) and "Tunnels/*" in text
    assert "Tunnels" in lkg.SETS["cascade"]["optional"] and lkg.OPTIONAL_INDEX["tunnels"] == "Tunnels"


def test_zzz_lkg_an_optional_folder_is_not_kept_for_ever() -> None:
    """سازنده‌ای که یک روز ساکت بوده: ادعای درونِ فایل دیگر درست نیست، پس پوشه می‌رود."""
    now = _lkg_dt.datetime(2026, 12, 24, 12, 0, tzinfo=_lkg_dt.timezone.utc)
    for hours, stays in ((2, True), (23, True), (25, False)):
        out = _tmpdir(prefix="tu_lkg_")
        made = now - _lkg_dt.timedelta(hours=hours)

        def put(cats) -> None:
            for c in cats:
                os.makedirs(os.path.join(out, c), exist_ok=True)
                for f in ("configs.txt", "configs_base64.txt", "clash.yaml", "singbox.json"):
                    with open(os.path.join(out, c, f), "w") as fh:
                        fh.write(f"# tested: {made:%Y-%m-%d %H:%M} UTC\nvless://x\n")
            with open(os.path.join(out, "top100.txt"), "w") as fh:
                fh.write("vless://x\n")
        put(("verified", "fast", "secure", "iran"))
        for d in ("Countries", "Tunnels"):
            os.makedirs(os.path.join(out, d))
            with open(os.path.join(out, d, "index.json"), "w") as fh:
                json.dump({"generated_at": f"{made:%Y-%m-%dT%H:%M:%SZ}"}, fh)
        for name, doc in (("index.json", {"tunnels": {"count": 1}, "countries": {"count": 2}}), ("health.json", {})):
            with open(os.path.join(out, name), "w") as fh:
                json.dump(doc, fh)
        lkg.stash(out, "cascade")
        put(("verified", "fast", "secure"))
        with open(os.path.join(out, "index.json"), "w") as fh:
            json.dump({}, fh)
        block = lkg.settle(out, "cascade", producer_ok=True, now=now)
        with open(os.path.join(out, "index.json")) as fh:
            index = json.load(fh)
        assert sorted(block.get("restored_optional", [])) == (["Countries", "Tunnels", "iran"] if stays else []), (hours, block)
        assert ("tunnels" in index) is stays and os.path.exists(os.path.join(out, "Tunnels")) is stays, (hours, index)


# ══════════════════════════════════════════════════════════════════════════════
# بازبینیِ کامل ۲۰۲۶-۱۲-۲۸: هر آزمون یک خرابیِ بازتولیدشده است، نه یک احتمال
# ══════════════════════════════════════════════════════════════════════════════

def _au_published(lines: list) -> tuple:
    """خطِ منبع ⇒ (کانفیگ‌های `all`، خط‌های بارِ فایلِ نوشته‌شده، بایگانیِ خراب‌ها)."""
    import contextlib
    import io
    out = _tmpdir("au_")
    with contextlib.redirect_stdout(io.StringIO()):
        r = aggregate.process_category({"u": core.extract_valid_lines("\n".join(lines))}, ["u"])
        aggregate.write_category(out, "all", r)
    with open(os.path.join(out, "all", "configs.txt"), encoding="utf-8") as fh:
        return r.unique, [ln for ln in fh.read().splitlines() if ln and not ln.startswith("#")], r.broken


def test_zzz_au_one_source_line_can_neither_stop_nor_split_the_output() -> None:
    """`%00` در نامِ رمزِ یک لینک نوشتنِ همهٔ خروجی‌ها را می‌شکست و `%0A` یک خطِ دلخواه در فهرست می‌کاشت."""
    fine = "trojan://pw@94.140.0.1:443#ok"
    codes = [f"%{n:02X}" for n in (*range(32), 127)] + ["%C2%85", "%E2%80%A8", "%E2%80%A9", "%E2%80%AE"]
    for code in codes:
        for where in ("ss://aes-256-gcm{}x:p/w@94.140.0.113:8388", "ss://aes-256-gcm:p/{}w@94.140.0.113:8388",
                      "ss://YWVzLTI1Ni1nY206cHc{}%3D@94.140.0.113:8388", "vless://u@94.140.0.2:443?host=a{}/b&sni={}",
                      "trojan://p{}w@94.140.0.3:443?host=%2561%250Ab"):
            unique, payload, _ = _au_published([where.replace("{}", code) + "#x", fine])
            assert len(payload) == len(unique) >= 1, (code, where, payload)
            assert not any(core._CTRL_CHAR_RE.search(ln) for ln in payload), (code, where)
    assert core.extract_valid_lines("ss://aes-256-gcm:p/w+x@94.140.0.113:8388#x") == [
        "ss://aes-256-gcm:p%2Fw%2Bx@94.140.0.113:8388#x"], "the repair itself still works"


def test_zzz_au_links_nobody_can_use_go_to_the_archive() -> None:
    def vmess(text: str) -> str:
        return "vmess://" + base64.b64encode(text.encode()).decode()
    junk = [vmess('{"v": "2", "ps": [DE]t.me/ConfigsHub", "add": "188.114.96.1", "port": "443", "id": "x"}'),
            vmess('{"add":"67.220.95.3","ps":"@NexGozar | 11","port":"18000","id":"x","ne') , "vmess://eyJhZGQiOiI2OC4yMzMu",
            "ss://YWVzLTI1Ni1nY206MTIzNDU2@2.6.8.0:0#x", "ss://eyJhZGQiOiI2Ny4yMjAuODUuNDYiLCJh#x", "trojan://8r<[9'l6hAO#x",
            "vless://50414e45-4c5f-5a45-5553-b0c3c66a5901@0.0.0.0:1?encryption=none#x",
            "vless://ba3aa71a-cecb-45af-860a-7d785a953a24@127.0.0.1:40443#x", "vless://c890cd6d-45dc-4389-bffd-d1e8fe4d2852@aa:33468#x"]
    good = ["vmess://afb659e0-ffab-471e-b682-696f8c5b3c47@172.232.173.175:8881?type=ws#x", "socks://dTpw@94.194.166.52:42000#x",
            "hysteria2://letmein@example.net/?insecure=1#x", "hy2://pw@example.net:443,20000-30000#x", "tuic://broken@example.net:443#x",
            "wireguard://key@188.114.97.6:7281#x", "newproto://anything-at-all#x", vmess('{"add":"94.140.0.5","port":443,"id":"x","ps":"x"}'),
            "vless://u@[2a01:4f8::1]:443#x", "ss://" + base64.b64encode(b"aes-256-gcm:pw@94.140.0.6:8388").decode() + "#x",
            "ss://YWVzLTI1Ni1nY206cHc@94.140.0.7:8388/?plugin=v2ray-plugin%3Bmode%3Dwebsocket#x"]
    unique, _, broken = _au_published(junk + good)
    assert broken == junk, [ln for ln in junk if ln not in broken] + [ln for ln in broken if ln not in junk]
    assert len(unique) == len(good), unique


def test_zzz_au_a_protocol_that_left_takes_its_files_along() -> None:
    """`happ.txt` و `slipnet-enc.txt` پس از رفتنِ آخرین کانفیگشان هفته‌ها منتشر می‌ماندند."""
    import contextlib
    import io
    out = _tmpdir("au_proto_")
    with contextlib.redirect_stdout(io.StringIO()):
        aggregate.write_protocols(out, ["happ://crypt5/abc#x", "slipnet-enc://abcdef#x", "trojan://pw@94.140.0.1:443#x"])
        base = os.path.join(out, "protocols")
        assert sorted(os.listdir(base)) == ["happ.txt", "happ_base64.txt", "slipnet-enc.txt", "slipnet-enc_base64.txt",
                                            "trojan.txt", "trojan_base64.txt"]
        with open(os.path.join(base, "notes.md"), "w", encoding="utf-8") as fh:
            fh.write("not ours")
        counts = aggregate.write_protocols(out, ["slipnet-enc://abcdef#x", "vless://u@94.140.0.1:443#x"])
    assert sorted(os.listdir(base)) == ["notes.md", "slipnet-enc.txt", "slipnet-enc_base64.txt", "vless.txt", "vless_base64.txt"]
    assert counts["slipnet-enc"] == 1 and "happ" not in counts, "a protocol that left is not counted either"


def test_zzz_au_a_vmess_body_that_is_not_an_object_is_no_config() -> None:
    for body in ('"x"', "1", "[]", "null", "true", "{}"):
        line = "vmess://" + base64.b64encode(body.encode()).decode()
        assert converters._b64_json(line[8:]) in (None, {}) and converters.parse_proxy(line) is None, body
        assert identity.params(line) == {} and identity.describe(line) is None and identity.tidiness(line), body


def test_zzz_au_clash_offers_the_key_exchange_that_new_reality_servers_want() -> None:
    """۸۶ سرورِ REALITY با لینک کار می‌کردند و در Clash هرگز؛ mihomo کلیدِ پساکوانتومی را نمی‌فرستاد."""
    key = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")
    link = "vless://57ba2ab1-a283-42eb-82ee-dc3561a805b8@94.140.0.1:443?security={}&pbk=" + key + "&sid=ab&sni=a.example.net&type={}{}"
    for fp in ("", "&fp=firefox", "&fp=chrome", "&fp=nonsense"):
        for net in ("tcp", "grpc&serviceName=x", "xhttp"):
            real = converters._to_clash_proxy(converters.parse_proxy(link.format("reality", net, fp)))
            assert real["reality-opts"] == {"public-key": key, "short-id": "ab", "support-x25519mlkem768": True}, real
            assert real["client-fingerprint"] == "chrome", "no other disguise of mihomo carries that key"
    plain = converters._to_clash_proxy(converters.parse_proxy(link.format("tls", "tcp", "&fp=firefox")))
    assert plain["client-fingerprint"] == "firefox" and "reality-opts" not in plain, "plain TLS keeps its own disguise"


def test_zzz_au_a_normal_update_is_never_called_late() -> None:
    """سایت ۵۱٪ِ وقت «با تأخیر» می‌نوشت، چون هیچ‌کس زمانِ خودِ به‌روزرسانی را نشمرده بود."""
    import datetime
    empty = {cat: aggregate.CategoryResult() for cat in ("all", "heavy", "light")}
    index = aggregate.build_index(empty, {}, 1.0)
    made, due = (datetime.datetime.fromisoformat(index[k]) for k in ("updated_at", "next_update_eta"))
    every = index["update_interval_minutes"]
    oldest = every + aggregate.PUBLISH_LAG_MIN
    assert due - made == datetime.timedelta(minutes=oldest) and aggregate.PUBLISH_LAG_MIN >= 8
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for name, rule in (("docs/app.js", r"age > ivMs \* ([\d.]+) \? 'broken' : \(age > ivMs \* ([\d.]+) \? 'stale'"),
                       ("dashboard-src/src/App.tsx", r"interval \* ([\d.]+)\) fresh = 'broken';\s+else if \(ageMs > interval \* ([\d.]+)\) fresh = 'stale'"),
                       ("docs/status/index.html", r'v>([\d.]+)\*k\?"broken":v>([\d.]+)\*k\?"stale"')):
        with open(os.path.join(root, name), encoding="utf-8") as fh:
            broken, stale = map(float, re.search(rule, fh.read()).groups())
        assert oldest + 5 < stale * every < oldest + every, f"{name}: late means that one update was missed"
        assert broken * every > oldest + 2 * every, f"{name}: stalled means that several were"


def test_zzz_au_no_event_text_is_pasted_into_a_script() -> None:
    """`${{ github.event.… }}` درونِ `run` متنِ ورودی را به کدِ پوسته بدل می‌کند؛ از راهِ `env` متن می‌ماند."""
    steps = _gr_workflow()["jobs"]["aggregate"]["steps"]
    pasted = {s["name"]: found for s in steps if (found := re.findall(
        r"\$\{\{\s*(?:github\.(?:event|head_ref|ref_name|actor)|inputs)\b[^}]*", s.get("run", "")))}
    assert not pasted, pasted
    gate = next(s for s in steps if s.get("id") == "gate")
    assert "inputs.force" in gate["env"]["FORCE"] and '"$FORCE"' in gate["run"] and "GITHUB_EVENT_NAME" in gate["run"]


if __name__ == "__main__":
    sys.exit(_run_all())
