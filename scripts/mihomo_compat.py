# -*- coding: utf-8 -*-
"""
mihomo_compat.py — the "one bad line sinks the whole subscription" gate.

Why this module exists (measured, not assumed)
──────────────────────────────────────────────
mihomo / Clash.Meta — and every app built on it (Clash Verge Rev, FlClash,
Clash Meta for Android, Mihomo Party, …) — loads a plain-text or base64
subscription through `adapter/provider/provider.go`:

    for idx, mapping := range schema.Proxies {
        proxy, err := adapter.ParseProxy(mapping, …)
        if err != nil {
            return nil, fmt.Errorf("proxy %d error: %w", idx, err)   // ← whole file
        }
    }

A single proxy that fails `ParseProxy` makes the provider return **zero**
proxies. Measured with the pinned CI binary (mihomo v1.19.29) and the latest
release (v1.19.32) on the 2026-10-15 output of this repository:

    verified/configs.txt   798 lines →   798 loaded
    all/configs.txt      12107 lines →     0 loaded   (proxy 598: unknown method: chacha20-poly1305)
    heavy/configs.txt     9457 lines →     0 loaded
    light/configs.txt     3300 lines →     0 loaded   (proxy 211: REALITY requires TLS)
    protocols/vless.txt   4702 lines →     0 loaded
    protocols/shadowsocks.txt 1003 →     0 loaded

Removing the **6** fatal lines out of 12,107 makes the same `all/configs.txt`
load 11,651 proxies. Historical outputs back to 2026-07-29 show the same
failure (then caused by `hysteria2 … missing obfs password`).

CI never saw this because `validate.py` only runs `mihomo -t` on
`clash.yaml`; `mihomo -t` does not load file providers, so the `.txt` /
`_base64.txt` files were never exercised.

Design
──────
* Every rule below reproduces one concrete `return error` path in the mihomo
  source at tag v1.19.29 (commit e26714a1), and every rule was confirmed by
  loading a crafted line next to two healthy lines with the real binary. The
  rule fires **only** when the real binary would reject the line; it is not a
  style filter. The exception is a line broken in two ways, which mihomo may
  merely skip; no client can use those.
* Where v1.19.35 refuses more than v1.19.29, the gate follows the newer one: the
  top-level `headers` of an xhttp `extra`, and port hopping after "[IPv6]:".
* Lines that mihomo's *converter* merely skips (`continue` in
  `common/convert/converter.go`) are **not** reported: they cost nothing in
  mihomo and dropping them would be a policy change, not a fix. The one
  exception is a port that is not a number in a branch that passes
  `url.Port()` straight through (trojan / tuic / hysteria, and vmess JSON):
  there the empty / non-numeric port reaches `strconv.ParseInt` and IS fatal.
  In every branch a port is read with base 0: "0080" is bad octal and fatal.
* C1 control characters (U+0080–U+009F) were suspected and then **ruled out**
  by measurement: 59 such lines added to 500 healthy lines still load all 468
  loadable proxies. They are deliberately not a rule here.
* The gate is a *predicate* (`fatal_reason(line) -> Optional[str]`). Callers
  decide what to do; `aggregate.py` drops the line from the published text
  outputs and counts the drop in `health.json`.
* No network, no subprocess, pure function — cheap enough for the whole pool.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

# ──────────────────────────────────────────────────────────────────────────────
# Accepted value sets — each one was enumerated against the real binary.
# ──────────────────────────────────────────────────────────────────────────────

#: Shadowsocks methods mihomo accepts, case-sensitive (measured: "AES-128-GCM"
#: is rejected with "unknown method"). This is deliberately the intersection
#: the project already ships in `converters.SS_CIPHERS`; values that only one
#: client accepts (e.g. `chacha20`, `aes-128-gcm-siv`) are excluded so that the
#: text output stays loadable in both mihomo and sing-box based clients.
SS_METHODS = frozenset({
    "aes-128-gcm", "aes-192-gcm", "aes-256-gcm",
    "chacha20-ietf-poly1305", "xchacha20-ietf-poly1305",
    "2022-blake3-aes-128-gcm", "2022-blake3-aes-256-gcm",
    "2022-blake3-chacha20-poly1305",
    "aes-128-cfb", "aes-192-cfb", "aes-256-cfb",
    "aes-128-ctr", "aes-192-ctr", "aes-256-ctr",
    "rc4-md5", "chacha20-ietf", "xchacha20", "none",
})

#: SIP022 key length per method (base64 of exactly this many bytes, per part).
SS2022_KEY_BYTES: Dict[str, int] = {
    "2022-blake3-aes-128-gcm": 16,
    "2022-blake3-aes-256-gcm": 32,
    "2022-blake3-chacha20-poly1305": 32,
}

#: VMess `cipher` values mihomo accepts. Case-insensitive (measured: "AUTO",
#: "NONE", "AES-128-GCM" all load) but **not** whitespace-tolerant
#: (" auto" is rejected). "aes-256-gcm" is rejected.
VMESS_CIPHERS = frozenset({
    "auto", "none", "zero", "aes-128-gcm", "aes-128-cfb", "chacha20-poly1305",
})

#: xhttp modes implemented by `transport/xhttp/client.go::NewClient`.
#: Case-sensitive (measured: "Auto" is rejected).
XHTTP_MODES = frozenset({"auto", "stream-one", "stream-up", "packet-up"})

#: hysteria2 obfs types (`adapter/outbound/hysteria2.go`). Case-sensitive.
HY2_OBFS = frozenset({"salamander", "gecko"})

#: `adapter/outbound/shadowsocks.go` — the only modes accepted per plugin.
_SS_OBFS_MODES = frozenset({"tls", "http"})
_SS_V2RAY_MODES = frozenset({"websocket"})

#: `tlsC.RealityMaxShortIDLen` — 8 bytes ⇒ at most 16 hex digits.
_REALITY_MAX_SID_HEX = 16

_HEX = frozenset("0123456789abcdefABCDEF")

#: Schemes whose converter branch hands `url.Port()` on as text. `ss` does too, but
#: only after it could read the login, so `_ss_reason` looks at its port itself.
_HY2_SCHEMES = frozenset({"hysteria2", "hy2", "hysteria2+realm", "hy2+realm"})
_PORT_SCHEMES = _HY2_SCHEMES | {
    "vless", "vmess", "trojan", "tuic", "hysteria",
    "socks", "socks5", "socks5h", "anytls",
}

# Reasons — stable strings, they end up in health.json.
REASON_SS_METHOD = "ss_unknown_method"
REASON_SS_KEY = "ss_bad_key"
REASON_SS_PLUGIN = "ss_bad_plugin_mode"
REASON_REALITY_NO_TLS = "reality_without_tls"
REASON_REALITY_KEY = "reality_bad_public_key"
REASON_REALITY_SID = "reality_bad_short_id"
REASON_VLESS_ENC = "vless_bad_encryption"
REASON_XHTTP_MODE = "xhttp_bad_mode"
REASON_XHTTP_EXTRA = "xhttp_bad_extra"
REASON_VMESS_CIPHER = "vmess_bad_cipher"
REASON_VMESS_INT = "vmess_non_integer_field"
REASON_HY2_OBFS = "hysteria2_bad_obfs"
REASON_PORT = "missing_port"
REASON_PORT_NUMBER = "unparsable_port"
REASON_VLESS_FLOW = "vless_bad_flow"
REASON_CERT_PIN = "bad_certificate_pin"
REASON_HY1_SPEED = "hysteria_bad_speed"
REASON_VMESS_TYPE = "vmess_bad_field_type"
REASON_MIERU = "mieru_bad_option"

_GO_INT_RE = re.compile(r"[+-]?(?:0[0-7]*|[1-9][0-9]*)")
_HY1_RATE_RE = re.compile(r"([0-9]+)[\t\n\f\r ]*([KMGT]?)([Bb])ps")
_CERT_PIN_RE = re.compile(r"[0-9a-fA-F]{64}")


def _query_pairs(head: str) -> List[Tuple[str, str]]:
    """Go's `url.ParseQuery`: a pair with ";" or a malformed escape is dropped."""
    unquote = urllib.parse.unquote_plus
    return [(unquote(key), unquote(value)) for key, _, value in (
        pair.partition("=") for pair in head.partition("?")[2].split("&")
        if not re.search(r";|%(?![0-9a-fA-F]{2})", pair))]


def _query(head: str) -> Dict[str, str]:
    """First value of each query key, mirroring Go's `url.Values.Get`."""
    return dict(reversed(_query_pairs(head)))


def _b64_raw_url(s: str) -> Optional[bytes]:
    """Go's `base64.RawURLEncoding.DecodeString`: url alphabet, NO padding."""
    if not re.fullmatch(r"[A-Za-z0-9_-]*", s):
        return None
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except (binascii.Error, ValueError):
        return None


def _authority(head: str) -> str:
    """`userinfo@host:port` of a URI, cut where Go's `url.Parse` cuts it.

    Not `urlsplit`: that raises on a host like "a]" or "a℀", which Go accepts.
    """
    return re.split(r"[/?]", head.partition("://")[2], maxsplit=1)[0]


def _authority_port(head: str) -> Optional[str]:
    """Text after the last ":" of the authority, "" when there is none, None when Go's
    `net/url` rejects the brackets (parseHost).
    """
    hostport = _authority(head).rpartition("@")[2]
    if "[" in hostport:
        tail = hostport.rpartition("]")[2]                # all of it when "]" is missing
        fine = hostport.rfind("[") == 0 and (not tail or tail.startswith(":"))
        return tail[1:] if fine else None
    return hostport.rpartition(":")[2] if ":" in hostport else ""


#: `_port_verdict`: the converter skips the line, so it cannot be fatal.
_SKIPPED = ""
#: `url.Parse` fails on these before the query (a control character, a broken escape).
_GO_BAD_URL_RE = re.compile(r"[\x00-\x1f\x7f]|%(?![0-9a-fA-F]{2})")


def _port_verdict(head: str, required: bool = False, hops: bool = False) -> Optional[str]:
    """None: the port loads. `_SKIPPED`: Go's url.Parse fails first and the converter
    `continue`s (measured: "trojan://pw@h:abc", "trojan://8r<[9'l6hAO"). Else the reason.
    """
    port = _authority_port(head)
    if port is None or _GO_BAD_URL_RE.search(head.partition("?")[0]):
        return _SKIPPED
    if hops and re.match(r"[0-9]+[,-]", port):             # "443,5000-6000": NewUnsignedRanges
        spans = port.split(",")
        if len(spans) > 28 or not all(
                re.fullmatch(r"(?:[0-9]{1,19}(?:-[0-9]{1,19})?)?", span) for span in spans):
            return REASON_PORT_NUMBER
        port = re.split(r"[,-]", port, maxsplit=1)[0]
    elif hops and re.fullmatch(r"0+", port):               # "invalid port"
        return REASON_PORT_NUMBER
    if not re.fullmatch(r"[0-9]*", port):
        return _SKIPPED
    if port == "":
        return REASON_PORT if required else None
    return None if _go_int_ok(port) else REASON_PORT_NUMBER


def _go_int_ok(s: str) -> bool:
    """Does `strconv.ParseInt(s, 0, 64)` accept the digits `s`? (decodeInt)

    Base 0 makes a leading zero octal: "0443" loads, "0080" is fatal.
    """
    return bool(_GO_INT_RE.fullmatch(s)) and len(s) < 80 and abs(int(s)) < 2 ** 63


def _hy1_speed_ok(s: str) -> bool:
    """Is `utils.StringToBps(s)` above zero? (common/utils/mbps.go, in wrapping uint64)"""
    if re.fullmatch(r"\+?[0-9]{1,19}", s) and int(s) < 2 ** 63:
        s = s.lstrip("+") + " Mbps"            # a bare number means Mbps
    m = _HY1_RATE_RE.fullmatch(s)
    if not m:
        return False
    value = min(int(m.group(1).lstrip("0")[:21] or 0), 2 ** 64 - 1)
    rate = value * 1000 ** " KMGT".index(m.group(2) or " ") % 2 ** 64
    return rate >= (8 if m.group(3) == "b" else 1)


def _reality_reason(q: Dict[str, str]) -> Optional[str]:
    """`adapter/outbound/reality.go::RealityOptions.Parse` + vless.go:556."""
    pbk = q.get("pbk", "")
    if not pbk:
        return None
    sec = q.get("security", "").lower()
    # common/convert/v.go: tls is set only when security ends with "tls" or is
    # exactly "reality"; reality-opts is set whenever pbk is non-empty.
    if not (sec.endswith("tls") or sec == "reality"):
        return REASON_REALITY_NO_TLS
    key = _b64_raw_url(pbk)
    if key is None or len(key) != 32:
        return REASON_REALITY_KEY
    sid = q.get("sid", "")
    if len(sid) > _REALITY_MAX_SID_HEX or len(sid) % 2 or any(c not in _HEX for c in sid):
        return REASON_REALITY_SID
    return None


def _xhttp_reason(q: Dict[str, str]) -> Optional[str]:
    if q.get("type", "").lower() != "xhttp":
        return None
    mode = q.get("mode", "")
    if mode and mode not in XHTTP_MODES:
        return REASON_XHTTP_MODE
    return None


#: `transport/xhttp/config.go::predefinedTable`, as the number of characters.
_XHTTP_TABLES = {"ALPHABET": 26, "Alphabet": 52, "BASE36": 36, "Base62": 62, "HEX": 16,
                 "alphabet": 26, "base36": 36, "hex": 16, "number": 10}
_XMUX_RANGES = ("maxConnections", "maxConcurrency", "cMaxReuseTimes",
                "hMaxRequestTimes", "hMaxReusableSecs")


def _go_float(text: str) -> float:
    """In Go every JSON number is a float64; NaN, Infinity and 1e400 are errors."""
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(text)
    return value


def _xhttp_range(value: Any, default: str) -> Optional[Tuple[int, int]]:
    """`ParseRange` ("16" or "16-32") of a text or number; None when it is an error."""
    text = str(int(value)) if isinstance(value, float) else value
    if not isinstance(text, str) or not text.strip():
        text = default
    parts = [part.strip() for part in text.split("-")]
    if len(parts) > 2 or not all(re.fullmatch(r"\+?[0-9]{1,18}", part) for part in parts):
        return None
    low, high = int(parts[0]), int(parts[-1])
    return (low, high) if low <= high else None


def _xhttp_reuse_ok(xmux: Any) -> Optional[bool]:
    """None without reuse settings, else: can `NewReuseManager` read every range?"""
    get = xmux.get if isinstance(xmux, dict) else {}.get
    given = [v for v in map(get, _XMUX_RANGES) if isinstance(v, float) or isinstance(v, str) and v]
    if not given and not isinstance(get("hKeepAlivePeriod"), float):
        return None
    return all(_xhttp_range(v, "0") for v in given)


def _xhttp_headers_ok(headers: Any) -> bool:
    return not isinstance(headers, dict) or all(
        isinstance(v, (str, float)) for v in headers.values())


def _xhttp_extra_ok(extra: Dict[str, Any], mode: str) -> bool:
    """What `parseXHTTPExtra` (common/convert/v.go) copies out of `extra`, against what
    `NewVless` and `xhttp.NewClient` refuse at load. Top-level `headers`: since v1.19.35.
    """
    for key in ("scMaxEachPostBytes", "scMinPostsIntervalMs"):
        if isinstance(extra.get(key), float) and not 1 <= extra[key] < 2 ** 63:
            return False                   # "must be greater than zero"; text is ignored
    table = extra.get("sessionIDTable")
    if isinstance(table, str) and table not in ("", "uuid"):
        span = _xhttp_range(extra.get("sessionIDLength"), "16-32")
        if span is None or span[0] < 1 or not table.isascii():
            return False
        size = _XHTTP_TABLES.get(table, len(table))
        if sum(size ** min(n, 31) for n in range(span[0], min(span[1], span[0] + 31) + 1)) < 2 ** 31:
            return False                   # "session-table or session-length is too small"
    reuse = _xhttp_reuse_ok(extra.get("xmux"))
    if reuse is False or not _xhttp_headers_ok(extra.get("headers")):
        return False

    down = extra.get("downloadSettings")
    if not isinstance(down, dict):
        return True
    text = lambda d, key: d[key] if isinstance(d.get(key), str) else ""   # noqa: E731
    security = text(down, "security").lower()
    xhttp = down.get("xhttpSettings")
    xhttp = xhttp if isinstance(xhttp, dict) else {}
    inner = xhttp.get("extra")
    down_reuse = _xhttp_reuse_ok(inner.get("xmux") if isinstance(inner, dict) else None)
    if not (text(down, "address") or isinstance(down.get("port"), float)
            or security in ("tls", "reality") or text(xhttp, "path") or text(xhttp, "host")
            or isinstance(xhttp.get("headers"), dict) and xhttp["headers"]
            or down_reuse is not None):
        return True                        # nothing copied ⇒ no download-settings at all
    if mode == "stream-one" or not _xhttp_headers_ok(xhttp.get("headers")):
        return False
    if reuse and down_reuse is False:      # read only when `extra.xmux` is set too
        return False
    keys = down.get("realitySettings")
    if security == "reality" and isinstance(keys, dict):
        pbk, sid = text(keys, "publicKey"), text(keys, "shortId")
        if sid and not pbk or _reality_reason({"security": security, "pbk": pbk, "sid": sid}):
            return False
    return True


def _xhttp_extra_reason(q: Dict[str, str]) -> Optional[str]:
    if q.get("type", "").lower() != "xhttp":
        return None
    try:
        extra = json.loads(q.get("extra", ""), parse_float=_go_float, parse_int=_go_float,
                           parse_constant=_go_float)
    except ValueError:
        return None                        # not JSON for Go either: ignored, not fatal
    if isinstance(extra, dict) and not _xhttp_extra_ok(extra, q.get("mode", "")):
        return REASON_XHTTP_EXTRA
    return None


def _vless_encryption_reason(q: Dict[str, str]) -> Optional[str]:
    """`transport/vless/encryption/factory.go::NewClient` (case-sensitive)."""
    enc = q.get("encryption", "")
    if enc in ("", "none"):
        return None
    parts = enc.split(".")
    if len(parts) < 4 or parts[0] != "mlkem768x25519plus":
        return REASON_VLESS_ENC
    if parts[1] not in ("native", "xorpub", "random") or parts[2] not in ("1rtt", "0rtt"):
        return REASON_VLESS_ENC
    keys = 0
    for r in parts[3:]:
        if len(r) < 20:
            continue                       # padding spec, not a key
        raw = _b64_raw_url(r)
        if raw is None or len(raw) not in (32, 1184):
            return REASON_VLESS_ENC
        keys += 1
    if keys == 0:                          # "failed to use encryption: empty nfsPKeysBytes"
        return REASON_VLESS_ENC
    return None


def _ss_reason(head: str, q: Dict[str, str]) -> Optional[str]:
    """Mirror of the `case "ss"` branch in common/convert/converter.go."""
    verdict = _port_verdict(head)
    if _authority_port(head) == "":
        # Legacy form: the whole authority is base64(method:pass@host:port).
        host_enc = _authority(head).rpartition("@")[2]
        try:
            dec = base64.b64decode(host_enc + "=" * (-len(host_enc) % 4), validate=True)
        except ValueError:                 # the converter skips it, not fatal
            return None
        head = ("ss://" + dec.decode("utf-8", errors="replace")).split("#", 1)[0]
        q = _query(head)                   # the outer query is not read any more
        verdict = _port_verdict(head, required=True)
        if verdict and "=" in host_enc:
            return None                    # RawStdEncoding: a padded one is skipped too
    userinfo, login, _ = _authority(head).rpartition("@")
    if verdict == _SKIPPED or not login:
        return None
    user, colon, password = userinfo.partition(":")
    if colon:
        method = urllib.parse.unquote(user)
        password = urllib.parse.unquote(password)
    else:
        raw = urllib.parse.unquote(user)
        dec = None
        for cand in (raw, raw + "=" * (-len(raw) % 4)):
            for fn in (base64.urlsafe_b64decode, base64.b64decode):
                try:
                    dec = fn(cand).decode("utf-8", errors="replace")
                    break
                except (binascii.Error, ValueError):
                    continue
            if dec is not None:
                break
        if dec is None or ":" not in dec:
            return None                    # converter `continue`s
        method, password = dec.split(":", 1)
    if verdict:                            # only now: without a login it is skipped
        return verdict
    if method not in SS_METHODS:
        return REASON_SS_METHOD
    need = SS2022_KEY_BYTES.get(method)
    if need is not None:
        parts = password.split(":")
        if len(parts) > 1 and "-aes-" not in method:       # "EIH … only … in AES ciphers"
            return REASON_SS_KEY
        for part in parts:
            try:
                if len(base64.b64decode(part, validate=True)) != need:
                    return REASON_SS_KEY
            except (binascii.Error, ValueError):
                return REASON_SS_KEY
    elif method != "none" and password == "":
        return REASON_SS_KEY
    plugin = q.get("plugin", "")
    if ";" in plugin:
        info = _query("?pluginName=" + plugin.replace(";", "&"))
        name = info.get("pluginName", "")
        if "obfs" in name:
            if info.get("obfs", "") not in _SS_OBFS_MODES:
                return REASON_SS_PLUGIN
        elif "v2ray-plugin" in name:
            mode = info.get("mode") or info.get("obfs", "")
            if mode not in _SS_V2RAY_MODES:
                return REASON_SS_PLUGIN
    return None


_MIERU_LEVELS = frozenset({"", "MULTIPLEXING_DEFAULT", "MULTIPLEXING_OFF", "MULTIPLEXING_LOW",
                           "MULTIPLEXING_MIDDLE", "MULTIPLEXING_HIGH"})
_MIERU_HANDSHAKES = frozenset({"", "HANDSHAKE_DEFAULT", "HANDSHAKE_STANDARD", "HANDSHAKE_NO_WAIT"})


def _mieru_reason(head: str, q: Dict[str, str]) -> Optional[str]:
    """`adapter/outbound/mieru.go::validateMieruOption`, for every port/protocol pair.

    `traffic-pattern` is protobuf inside base64. We cannot judge that, so it is refused.
    """
    pairs = _query_pairs(head)
    ports = [value for key, value in pairs if key == "port"]
    protocols = [value for key, value in pairs if key == "protocol"]
    if not ports or len(ports) != len(protocols):
        return None                        # converter `continue`s
    for port in ports:
        span = re.fullmatch(r"([0-9]{1,9})(?:-([0-9]{1,9}))?", port)
        if not span or not 1 <= int(span[1]) <= int(span[2] or span[1]) <= 65535:
            return REASON_MIERU
    user, _, password = _authority(head).rpartition("@")[0].partition(":")
    fine = (user and password and set(protocols) <= {"TCP", "UDP"}
            and q.get("multiplexing", "") in _MIERU_LEVELS
            and q.get("handshake-mode", "") in _MIERU_HANDSHAKES
            and not q.get("traffic-pattern"))
    return None if fine else REASON_MIERU


def _vmess_json_reason(body: str) -> Optional[str]:
    b = body.strip()
    try:
        raw = base64.b64decode(b + "=" * (-len(b) % 4))
    except (binascii.Error, ValueError):
        try:
            raw = base64.urlsafe_b64decode(b + "=" * (-len(b) % 4))
        except (binascii.Error, ValueError):
            return None
    try:
        obj = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    if not isinstance(obj, dict) or not isinstance(obj.get("ps"), str):
        return None                        # converter skips (needs a string ps)
    net = str(obj.get("net") or "").lower()
    for field in ("port", "aid"):
        v = obj.get(field)
        if isinstance(v, str) and not _go_int_ok(v):
            return REASON_VMESS_INT
        if isinstance(v, (bool, list, dict)):
            return REASON_VMESS_TYPE
    for field in ("add", "id", "path") if net == "grpc" else ("add", "id"):
        if isinstance(obj.get(field), (bool, list, dict)):
            return REASON_VMESS_TYPE
    scy = obj.get("scy")
    if isinstance(scy, str) and scy != "" and scy.lower() not in VMESS_CIPHERS:
        return REASON_VMESS_CIPHER
    if net == "xhttp":
        mode = obj.get("mode")
        if isinstance(mode, str) and mode and mode not in XHTTP_MODES:
            return REASON_XHTTP_MODE
    return None


def fatal_reason(line: str) -> Optional[str]:
    """Why a mihomo-based client would reject the whole subscription because
    of this line — or None if the line is safe.

    Never raises: any unexpected shape is treated as "not provably fatal".
    """
    try:
        return _fatal_reason(line)
    except Exception:                      # noqa: BLE001 — predicate must be total
        return None


def _fatal_reason(line: str) -> Optional[str]:
    if not line or "://" not in line:
        return None
    scheme = line.split("://", 1)[0].strip().lower()
    head = line.split("#", 1)[0]

    if scheme == "vmess" and "@" not in head:              # V2RayN base64-JSON form
        return _vmess_json_reason(head[len("vmess://"):])

    if scheme in _PORT_SCHEMES:
        # trojan / tuic / hysteria copy `url.Port()` into the proxy map unchecked, so a
        # MISSING port reaches strconv.ParseInt too (measured: "cannot parse 'port' as int").
        verdict = _port_verdict(head, required=scheme in ("trojan", "tuic", "hysteria"),
                                hops=scheme in _HY2_SCHEMES)
        if verdict is not None:
            return verdict or None

    q = _query(head)
    if scheme == "vmess":                                  # Xray share link
        enc = q.get("encryption", "")
        if enc and enc.lower() not in VMESS_CIPHERS:
            return REASON_VMESS_CIPHER
        return _reality_reason(q) or _xhttp_reason(q)
    if scheme == "vless":
        flow = q.get("flow", "").lower()                   # adapter/outbound/vless.go:463
        if len(flow.encode("utf-8")) >= 16 and not flow.startswith("xtls-rprx-vision"):
            return REASON_VLESS_FLOW
        return (_reality_reason(q) or _vless_encryption_reason(q) or _xhttp_reason(q)
                or _xhttp_extra_reason(q))
    if scheme == "trojan":
        return _xhttp_reason(q)
    if scheme == "hysteria":
        if not (_hy1_speed_ok(q.get("up") or q.get("upmbps", ""))
                and _hy1_speed_ok(q.get("down") or q.get("downmbps", ""))):
            return REASON_HY1_SPEED
    if scheme == "ss":
        return _ss_reason(head, q)
    if scheme == "mierus":
        return _mieru_reason(head, q)
    if scheme in _HY2_SCHEMES:
        if scheme.endswith("+realm") and re.search(r"[,-]", _authority_port(head) or ""):
            return REASON_PORT_NUMBER                      # "realm and port hopping are …"
        obfs = q.get("obfs", "")
        if obfs and (obfs not in HY2_OBFS or not q.get("obfs-password")):
            return REASON_HY2_OBFS
        pin = q.get("pinSHA256", "")                       # component/ca/fingerprint.go
        if pin and not _CERT_PIN_RE.fullmatch(pin.replace(":", "").strip()):
            return REASON_CERT_PIN
    return None
