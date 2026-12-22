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
