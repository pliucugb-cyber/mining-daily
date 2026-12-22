#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
云端缺源定向诊断（2026-12-22）
背景：12-21 实测 GitHub Actions 云端候选池 166条/5源，本机 200条/8源，
云端整源缺失：miningrights(矿业权市场 14条)、geoglobal(全球矿产资源信息系统 4条)、mining(MINING.COM 1条)。
目的：在云端环境里逐源测「原始连通性 + 生产抓取产出」，并带一个对照源（cnmn，两端都正常），
把缺源定性为：境外被墙 / 超时可修 / 偶发波动 / 配置问题。

只读诊断：不改任何数据文件、不发 LLM、不部署。输出 JSON 到 stdout + data/diag_cloud_<date>.json。
纯标准库，与 fetch_news.py 同约定（复用其 http_get / run_source，保证测的就是生产代码路径）。
"""
import json
import os
import sys
import time
import datetime
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import fetch_news as f  # noqa: E402  复用生产代码路径

KEYS = ["cnmn", "mining", "miningrights", "geoglobal"]  # cnmn 为对照源
TODAY = datetime.date.today().isoformat()


DOH_ENDPOINTS = [
    ("ali", "https://223.5.5.5/resolve?name=%s&type=A"),
    ("tencent", "https://doh.pub/dns-query?name=%s&type=A"),
]
# 本机（国内视角）2026-12-22 经阿里 DoH 实测到的 A 记录，境外 DoH 全失败时兜底直连用
FALLBACK_IPS = {"ky.mnr.gov.cn": ["111.132.43.62", "111.132.35.138"],
                "geoglobal.mnr.gov.cn": ["111.132.43.62", "111.132.35.138"]}


def direct_http_probe(host, ip, path="/"):
    """裸 socket 直连 ip:443，SNI/Host 用原域名，返回单次探测记录。"""
    import socket
    import ssl
    t0 = time.time()
    rec = {"ip": ip}
    try:
        raw = socket.create_connection((ip, 443), timeout=15)
        ctx = ssl.create_default_context()
        ssock = ctx.wrap_socket(raw, server_hostname=host)
        ssock.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: Mozilla/5.0 md-diag\r\nConnection: close\r\n\r\n"
                       % (path, host)).encode())
        head = b""
        while len(head) < 400:
            chunk = ssock.recv(400 - len(head))
            if not chunk:
                break
            head += chunk
        ssock.close()
        rec.update(ok=True, sec=round(time.time() - t0, 2),
                   status_line=head.split(b"\r\n", 1)[0].decode("latin1", "replace"))
    except Exception as e:
        rec.update(ok=False, sec=round(time.time() - t0, 2), err=str(e)[:160])
    return rec


def doh_direct_probe(url):
    """多 DoH 端点预解析 + 裸 socket 直连 IP（SNI/Host 用原域名）：验证「绕过 DNS 故障后境外能否访问该站点」。
    分层定性：全部 DoH 无记录=域名解析地理围栏；TLS 失败=境外连不上或被拒；HTTP 有响应=可修（需固定 IP 或国内解析桥）。"""
    import urllib.request as _u
    from urllib.parse import urlparse
    p = urlparse(url)
    host = p.hostname
    out = {"host": host, "doh": []}
    ips = []
    for tag, tpl in DOH_ENDPOINTS:
        try:
            req = _u.Request(tpl % host, headers={"Accept": "application/dns-json"})
            with _u.urlopen(req, timeout=10) as r:
                d = json.load(r)
            got = [a["data"] for a in d.get("Answer", []) if a.get("type") == 1]
            out["doh"].append({"endpoint": tag, "ok": bool(got), "ips": got,
                               "dns_status": d.get("Status")})
            if got and not ips:
                ips = got
        except Exception as e:
            out["doh"].append({"endpoint": tag, "ok": False, "err": str(e)[:120]})
    if not ips:
        ips = FALLBACK_IPS.get(host, [])
        out["ip_source"] = "fallback-hardcoded" if ips else "none"
    else:
        out["ip_source"] = "doh"
    if not ips:
        out["verdict"] = "unresolvable"
        return out
    attempts = []
    for i in range(2):
        rec = direct_http_probe(host, ips[0], p.path or "/")
        rec["try"] = i + 1
        attempts.append(rec)
    out["direct_attempts"] = attempts
    oks = [a for a in attempts if a.get("ok")]
    out["verdict"] = "reachable-via-doh" if oks else "direct-fail"
    return out


def diag_one(key):
    cfg = next((s for s in f.SOURCES if s.get("key") == key), None)
    if not cfg:
        return {"key": key, "error": "source key not found"}
    out = {
        "key": key,
        "name": cfg.get("name"),
        "list_url": cfg.get("list_url"),
        "kind": cfg.get("kind"),
        "enabled": cfg.get("enabled"),
        "foreign": cfg.get("foreign"),
    }
    # ① 原始连通性：不带重试语义地测三次单次请求（每次独立计时），看失败形态
    probes = []
    for i in range(3):
        t0 = time.time()
        txt = f.http_get(cfg["list_url"], timeout=20, retries=0)
        dt = round(time.time() - t0, 2)
        if txt.startswith("__ERR__"):
            probes.append({"try": i + 1, "ok": False, "sec": dt, "err": txt[7:][:160]})
        else:
            probes.append({"try": i + 1, "ok": True, "sec": dt,
                           "bytes": len(txt.encode("utf-8")),
                           "head": txt[:80].replace("\n", " ")})
    out["probes"] = probes

    # ①b 若原始探针失败且失败形态是 DNS 解析错，则追加「DoH 解析 + 直连 IP」探测，
    #    验证修好 DNS 后境外到底能否访问（决定云端接管方案：全云端 vs 混合）
    if any(not p_["ok"] and "name resolution" in str(p_.get("err", "")) for p_ in probes):
        out["doh_direct"] = doh_direct_probe(cfg["list_url"])

    # ② 生产路径：与日更完全一致的 run_source（含重试、解析、过滤）
    t0 = time.time()
    items, st = f.run_source(cfg, TODAY, 1, False)
    dt = round(time.time() - t0, 2)
    out["run_source"] = {
        "sec": dt,
        "status": st,
        "items": len(items or []),
        "sample_titles": [(it.get("title") or "")[:40] for it in (items or [])[:3]],
    }
    return out


def main():
    results = {"date": TODAY, "env": {"platform": sys.platform,
                                      "tz": time.tzname,
                                      "python": sys.version.split()[0]},
               "sources": []}
    for k in KEYS:
        r = diag_one(k)
        results["sources"].append(r)
        print("[diag] %-12s items=%s st=%s" % (
            k, r.get("run_source", {}).get("items"), r.get("run_source", {}).get("status")), flush=True)

    out_path = os.path.join("data", "diag_cloud_%s.json" % TODAY)
    with io.open(out_path, "w", encoding="utf-8", newline="\n") as fp:
        json.dump(results, fp, ensure_ascii=False, indent=2)
    print(json.dumps(results, ensure_ascii=False, indent=1))
    print("WROTE:" + out_path)


if __name__ == "__main__":
    main()
