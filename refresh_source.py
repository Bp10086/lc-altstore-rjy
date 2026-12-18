#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
refresh_source.py — 把「iOS梦幻软件源」(rjy.325827.xyz / rjy.tutt.top) 的
全能签 schema 转成 LiveContainer 能解析的 AltStore schema，并实测每条 IPA 是否真的可下。

用法:
    python3 refresh_source.py                # 在线刷新 → 写 apps-livecontainer.json
    python3 refresh_source.py --offline FILE # 用本地已存源数据（JSON）离线转换
    python3 refresh_source.py --probe 0      # 跳过存活探测（只做格式转换，最快）

产物（与脚本同目录）:
    apps-livecontainer.json        只含实测可下载的条目（LiveContainer 直接可装）
    apps-livecontainer-full.json   全部「已解锁 + .ipa」条目（元数据备份，链接恢复后可用）
    refresh_report.json            每条链接的探测结果（状态码 / 内容类型 / 魔数 / 原因）

依赖: 仅 Python 标准库。
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MIRROR = "https://rjy.325827.xyz/appstore"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"
TIMEOUT = 25
WORKERS = 12

OUT_LIVE = os.path.join(HERE, "apps-livecontainer.json")
OUT_FULL = os.path.join(HERE, "apps-livecontainer-full.json")
OUT_REPORT = os.path.join(HERE, "refresh_report.json")

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE


def http_get(url, headers=None, timeout=TIMEOUT, limit=None):
    h = {"User-Agent": UA, "Accept": "*/*"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX)
        body = resp.read(limit) if limit else resp.read()
        return resp.status, dict(resp.headers), body
    except urllib.error.HTTPError as e:
        body = b""
        try:
            body = e.read(limit or 4096)
        except Exception:
            pass
        return e.code, dict(e.headers or {}), body
    except Exception as e:  # noqa: BLE001
        return 0, {}, str(e).encode("utf-8", "ignore")


def fetch_source(offline=None):
    if offline:
        with open(offline, "rb") as f:
            raw = json.loads(f.read())
    else:
        st, _, body = http_get(MIRROR)
        if st != 200 or not body.lstrip().startswith(b"{"):
            raise SystemExit(f"拉取源失败: HTTP {st} / {len(body)} bytes")
        raw = json.loads(body)
        # 兼容两种外壳: {"apps":[...]} 或 {"appstore":"<base64>"}
        if "apps" not in raw and "appstore" in raw:
            import base64
            try:
                raw = json.loads(base64.b64decode(raw["appstore"] + "=="))
            except Exception:
                raise SystemExit("源返回加密/未知外壳，无法离线解码（需要明文侧）")
    if "apps" not in raw:
        raise SystemExit("源数据缺少 apps 字段")
    return raw


def is_ipa(url):
    return url.split("?")[0].lower().endswith(".ipa")


def probe(url):
    """返回 dict: {status, ctype, magic, ok, reason}"""
    st, hdr, body = http_get(url, headers={"Range": "bytes=0-7"}, timeout=20, limit=8)
    ctype = (hdr.get("Content-Type") or "").lower()
    magic = body[:4]
    rec = {"status": st, "ctype": ctype, "magic": magic.hex(), "ok": False, "reason": ""}
    if st in (200, 206) and magic == b"PK\x03\x04":
        rec["ok"] = True
        return rec
    if st == 0:
        rec["reason"] = "network: " + body.decode("utf-8", "ignore")[:80]
    elif st == 401:
        rec["reason"] = "sign expired (401)"
    elif st == 404:
        rec["reason"] = "404 not found"
    elif magic[:1] == b"{":
        # alist/openlist 把错误以 JSON 返回，HTTP 仍是 200
        txt = body.decode("utf-8", "ignore")
        rec["reason"] = "json error: " + re.sub(r"\s+", " ", txt)[:90]
    else:
        rec["reason"] = f"http {st} {ctype} magic={rec['magic']}"
    return rec


def slugify(name):
    s = unicodedata_ascii(name)
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    if not s or len(s) < 2:
        s = "app"
    return s[:28]


def unicodedata_ascii(s):
    """把全角/中文按拼音近似不了，就只留 ASCII；纯中文名会退化为空 → 由 hash 兜底。"""
    try:
        import unicodedata
        return "".join(c for c in unicodedata.normalize("NFKD", s) if ord(c) < 128)
    except Exception:
        return "".join(c for c in s if ord(c) < 128)


def bundle_id(name, url):
    h = hashlib.sha1((name + "|" + url).encode("utf-8")).hexdigest()[:10]
    return f"com.lc.rjy.{slugify(name)}.{h}"


def build_apps(raw, probe_ok=None):
    out = []
    for a in raw.get("apps", []):
        url = (a.get("downloadURL") or "").strip()
        if not url or a.get("lock") != "0" or not is_ipa(url):
            continue
        name = (a.get("name") or "").strip() or "未命名"
        ver = (a.get("version") or "").strip() or "0.0.0"
        date = (a.get("versionDate") or "").strip()
        desc = (a.get("versionDescription") or "").strip()
        size = a.get("size")
        try:
            size = int(float(size)) if str(size).strip() else 0
        except Exception:
            size = 0
        bid = bundle_id(name, url)
        v = {
            "version": ver,
            "date": date or "2020-01-01T00:00:00Z",
            "downloadURL": url,
            "size": size,
            "localizedDescription": desc,
        }
        app = {
            "name": name,
            "bundleIdentifier": bid,
            "developerName": "iOS梦幻软件源",
            "subtitle": a.get("versionDescription", "").split("\n")[0][:40] if desc else "",
            "localizedDescription": desc,
            "iconURL": a.get("iconURL") or "",
            "tintColor": a.get("tintColor") or "007aff",
            "versions": [v],
            # LiveContainer 旧版回退字段（兼容）
            "version": ver,
            "downloadURL": url,
            "versionDate": date or "2020-01-01T00:00:00Z",
            "versionDescription": desc,
            "size": size,
        }
        out.append(app)
    return out


def make_source(apps, meta):
    return {
        "name": meta.get("name") or "iOS梦幻软件源",
        "identifier": "com.lc.rjy.tutt",
        "subtitle": "rjy.tutt.top 转换源（LiveContainer 兼容）",
        "description": "由 rjy.tutt.top/appstore 转换而来；仅收录已解锁 .ipa 条目。",
        "iconURL": meta.get("sourceicon") or "",
        "headerURL": "",
        "tintColor": "007aff",
        "website": "https://rjy.325827.xyz",
        "apps": apps,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", help="离线源数据 JSON 文件")
    ap.add_argument("--probe", type=int, default=1, help="1=实测每条链接是否可下(默认) 0=跳过")
    ap.add_argument("--out", default=OUT_LIVE)
    args = ap.parse_args()

    raw = fetch_source(args.offline)
    apps = build_apps(raw)
    print(f"[+] 已解锁 .ipa 条目: {len(apps)}")

    report = {}
    if args.probe:
        print(f"[*] 探测 {len(apps)} 条链接（并发 {WORKERS}）…")
        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = {ex.submit(probe, a["downloadURL"]): a for a in apps}
            for fut in concurrent.futures.as_completed(futs):
                a = futs[fut]
                report[a["bundleIdentifier"]] = {"name": a["name"], "url": a["downloadURL"], **fut.result()}
        live = [a for a in apps if report[a["bundleIdentifier"]]["ok"]]
        print(f"[+] 可下载: {len(live)} / {len(apps)}")
    else:
        live = apps
        print("[!] 未做存活探测，全部条目写入")

    src_live = make_source(live, raw)
    src_full = make_source(apps, raw)
    src_full["name"] = "iOS梦幻软件源（全量已解锁 IPA）"
    src_full["identifier"] = "com.lc.rjy.tutt.full"

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(src_live, f, ensure_ascii=False, indent=1)
    with open(OUT_FULL, "w", encoding="utf-8") as f:
        json.dump(src_full, f, ensure_ascii=False, indent=1)
    with open(OUT_REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)

    # 自检
    for path in (args.out, OUT_FULL):
        d = json.load(open(path, encoding="utf-8"))
        assert d["name"], path
        for a in d["apps"]:
            assert a["name"] and a["bundleIdentifier"] and a["downloadURL"], (path, a.get("name"))
            assert a["versions"][0]["version"] and a["versions"][0]["downloadURL"]
    print(f"[✓] 已写出:\n    {args.out}\n    {OUT_FULL}\n    {OUT_REPORT}")
    if args.probe:
        ok = [a for a in apps if report[a["bundleIdentifier"]]["ok"]]
        for a in ok:
            print("    LIVE:", a["name"], a["version"], "->", a["downloadURL"][:90])


if __name__ == "__main__":
    main()
