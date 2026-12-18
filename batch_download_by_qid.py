# -*- coding: utf-8 -*-
"""最简版 WoS 批量下载器：直接给定 parentQid 列表，按 500 条/批导出 .xls。

适合已经通过其它方式拿到 parentQid（结果集 ID）的场景；
若想让脚本自动检索并捕获参数，请用 wos_capture.py + wos_download.py。

配置文件（JSON，默认 wos_data/queries.json，示例见 examples/queries.example.json）：
{
  "x_sid": "<浏览器请求头里的 x-1p-wos-sid>",
  "cookie": "<浏览器请求头里的完整 Cookie>",
  "query_list": [
    ["<parentQid1>", 2568, "2018"],
    ["<parentQid2>", 2905, "2019"]
  ]
}

用法：
  python batch_download_by_qid.py
  python batch_download_by_qid.py --config wos_data/queries.json --out wos_data/downloads
"""
import argparse
import json
import os
import sys
import time

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(BASE_DIR, "wos_data", "queries.json")
DEFAULT_OUT = os.path.join(BASE_DIR, "wos_data", "downloads")
EXPORT_URL = "https://webofscience.clarivate.cn/api/wosnx/indic/export/saveToFile"

BATCH_SIZE = 500
MAX_RETRIES = 3
PAUSE_BETWEEN_BATCHES = 2
PAUSE_BETWEEN_QUERIES = 10


class QuotaExceeded(RuntimeError):
    pass


class WOSBatchDownloader:
    def __init__(self, x_sid, cookie, download_dir):
        self.x_sid = x_sid
        self.cookie = cookie
        self.download_dir = download_dir
        os.makedirs(self.download_dir, exist_ok=True)

    def download_batch(self, parent_qid, from_rec, to_rec, label):
        payload = {
            "sortBy": "relevance", "displayTimesCited": "true", "displayCitedRefs": "true",
            "product": "UA", "colName": "WOS", "displayUsageInfo": "true",
            "fileOpt": "xls", "action": "saveToExcel", "view": "summary",
            "isRefQuery": "false", "locale": "en_US", "filters": "authorTitleSourceAbstract",
            "parentQid": parent_qid, "markFrom": str(from_rec), "markTo": str(to_rec),
        }
        headers = {
            "accept": "application/json,text/plain,*/*", "content-type": "application/json",
            "origin": "https://webofscience.clarivate.cn",
            "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "x-1p-wos-sid": self.x_sid, "cookie": self.cookie,
        }

        for attempt in range(MAX_RETRIES):
            try:
                resp = requests.post(EXPORT_URL, json=payload, headers=headers, timeout=120)
                body = resp.text[:500]
                if "passiveVerificationRequired" in body or "Verifiable request limit exceeded" in body:
                    raise QuotaExceeded(body[:300])
                if resp.status_code == 550:
                    wait = 30 * (attempt + 1)
                    print(f"    550 限流，等待 {wait}s ({attempt + 1}/{MAX_RETRIES})", flush=True)
                    time.sleep(wait)
                    continue
                if resp.status_code != 200:
                    print(f"    HTTP {resp.status_code}", flush=True)
                    if attempt < MAX_RETRIES - 1:
                        time.sleep(10)
                        continue
                    return False

                ct = resp.headers.get("Content-Type", "")
                if "excel" not in ct and "octet" not in ct:
                    print(f"    非 Excel 响应: {ct[:50]} | {body[:120]}", flush=True)
                    return False
                if len(resp.content) < 100:
                    print("    文件过小", flush=True)
                    return False

                filename = f"wos_{label}_{from_rec:05d}-{to_rec:05d}.xls"
                path = os.path.join(self.download_dir, filename)
                with open(path, "wb") as f:
                    f.write(resp.content)
                print(f"    已保存 {filename} ({len(resp.content) / 1024:.1f} KB)", flush=True)
                return True
            except QuotaExceeded:
                raise
            except Exception as e:
                print(f"    异常: {type(e).__name__} {str(e)[:120]}", flush=True)
                if attempt < MAX_RETRIES - 1:
                    time.sleep(10)
                else:
                    return False
        return False

    def download_query(self, parent_qid, total_records, label):
        print(f"\n===== {label} (parentQid: {parent_qid[:12]}…, 共 {total_records} 条) =====", flush=True)
        batches = []
        for start in range(1, total_records + 1, BATCH_SIZE):
            end = min(start + BATCH_SIZE - 1, total_records)
            batches.append((start, end))

        ok_count = 0
        for idx, (start, end) in enumerate(batches, 1):
            path = os.path.join(self.download_dir, f"wos_{label}_{start:05d}-{end:05d}.xls")
            if os.path.isfile(path) and os.path.getsize(path) > 100:
                print(f"[{label} {idx}/{len(batches)}] {start}-{end} 已存在，跳过", flush=True)
                ok_count += 1
                continue
            print(f"[{label} {idx}/{len(batches)}] {start}-{end}", flush=True)
            if self.download_batch(parent_qid, start, end, label):
                ok_count += 1
            time.sleep(PAUSE_BETWEEN_BATCHES)
        print(f"{label} 完成：成功 {ok_count}/{len(batches)} 批", flush=True)
        return ok_count == len(batches)

    def run(self, query_list):
        print("=" * 60)
        print(f"WoS 批量下载器：{len(query_list)} 个查询 -> {os.path.abspath(self.download_dir)}")
        print("=" * 60)
        for idx, (qid, count, label) in enumerate(query_list, 1):
            print(f"\n>>> 第 {idx}/{len(query_list)} 个查询: {label}", flush=True)
            self.download_query(qid, count, label)
            if idx < len(query_list):
                time.sleep(PAUSE_BETWEEN_QUERIES)
        print("\n全部查询处理完毕。")


def main():
    ap = argparse.ArgumentParser(description="按 parentQid 列表批量下载 WoS 结果")
    ap.add_argument("--config", default=DEFAULT_CONFIG, help="JSON 配置（含 x_sid / cookie / query_list）")
    ap.add_argument("--out", default=DEFAULT_OUT, help="下载目录")
    args = ap.parse_args()

    if not os.path.isfile(args.config):
        sys.exit(f"缺少配置文件 {args.config}（参考 examples/queries.example.json）")
    with open(args.config, encoding="utf-8") as f:
        cfg = json.load(f)

    x_sid = cfg.get("x_sid", "").strip()
    cookie = cfg.get("cookie", "").strip()
    query_list = [(q[0], int(q[1]), str(q[2])) for q in cfg.get("query_list", [])]

    if not x_sid or not cookie:
        sys.exit("配置里缺少 x_sid 或 cookie。可运行 wos_capture.py 获取，或从浏览器 Network 请求头复制。")
    if not query_list:
        sys.exit("配置里 query_list 为空")

    try:
        WOSBatchDownloader(x_sid, cookie, args.out).run(query_list)
    except QuotaExceeded as e:
        print("\n导出配额耗尽（passiveVerificationRequired），已停止。等待配额重置后重跑（会跳过已下载批次）。")
        print(str(e)[:200])


if __name__ == "__main__":
    main()
