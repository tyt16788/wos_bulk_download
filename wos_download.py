# -*- coding: utf-8 -*-
"""读取 wos_data/session_params.json，按 500 条/批批量导出 WoS 结果（.xls）。

特性：
  - 断点续采：已存在的批次文件自动跳过，可随时中断后重跑
  - 实时进度：写 wos_data/progress.json 与 progress_data.js（配套 wos_progress.html）
  - 配额保护：检测到 passiveVerificationRequired（导出配额耗尽）立即停止，不重试
    —— 因为失败的导出请求同样消耗配额，反复重试只会让账号更受限

用法：
  python wos_download.py            # 开始 / 继续下载
  python wos_download.py --dry-run  # 只打印批次计划，不发起请求
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

try:
    import config
except ImportError:
    sys.exit("缺少 config.py，请先复制 config.example.py 为 config.py 并按需修改")

OUT_DIR = os.path.join(BASE_DIR, config.DATA_DIR)
DL_DIR = os.path.join(OUT_DIR, "downloads")
PARAMS_FILE = os.path.join(OUT_DIR, "session_params.json")
PROGRESS_JSON = os.path.join(OUT_DIR, "progress.json")
PROGRESS_JS = os.path.join(OUT_DIR, "progress_data.js")


class QuotaExceeded(RuntimeError):
    """导出配额耗尽（被动验证）。出现后应停止本次运行，等待配额窗口重置。"""


def write_progress(state):
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(PROGRESS_JSON, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    payload = json.dumps(state, ensure_ascii=False).replace("<", "\\u003c")
    with open(PROGRESS_JS, "w", encoding="utf-8") as f:
        f.write("window.PROGRESS = " + payload + ";\n")


def build_batches(sessions):
    batches = []
    for sess in sessions:
        for start in range(1, sess["total_records"] + 1, config.BATCH_SIZE):
            end = min(start + config.BATCH_SIZE - 1, sess["total_records"])
            batches.append((sess, start, end))
    return batches


def batch_path(label, start, end):
    return os.path.join(DL_DIR, f"wos_{label}_{start:05d}-{end:05d}.xls")


def download_batch(sess, start, end):
    payload = {
        "sortBy": "relevance",
        "displayTimesCited": "true",
        "displayCitedRefs": "true",
        "product": "UA",
        "colName": "WOS",
        "displayUsageInfo": "true",
        "fileOpt": "xls",
        "action": "saveToExcel",
        "view": "summary",
        "isRefQuery": "false",
        "locale": "en_US",
        "filters": "authorTitleSourceAbstract",
        "parentQid": sess["parent_qid"],
        "markFrom": str(start),
        "markTo": str(end),
    }
    headers = {
        "accept": "application/json,text/plain,*/*",
        "content-type": "application/json",
        "origin": "https://webofscience.clarivate.cn",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "x-1p-wos-sid": sess["sid"],
        "cookie": sess["cookie"],
    }

    for attempt in range(config.MAX_RETRIES):
        try:
            resp = requests.post(config.EXPORT_URL, json=payload, headers=headers, timeout=180)
            body = resp.text[:500]

            # 1) 配额耗尽：失败请求也计数，立即停止，绝不自动重试
            if "passiveVerificationRequired" in body or "Verifiable request limit exceeded" in body:
                raise QuotaExceeded(body[:300])

            # 2) 550 限流：短暂退避后重试
            if resp.status_code == 550:
                wait = 45 * (attempt + 1)
                print(f"  550 限流，等待 {wait}s ({attempt + 1}/{config.MAX_RETRIES})", flush=True)
                time.sleep(wait)
                continue

            # 3) 其它非 200
            if resp.status_code != 200:
                print(f"  HTTP {resp.status_code} | {body[:120]}", flush=True)
                if attempt < config.MAX_RETRIES - 1:
                    time.sleep(15)
                continue

            ct = resp.headers.get("Content-Type", "")
            if "excel" not in ct and "octet" not in ct:
                # 200 但不是文件：把响应体打出来便于判断（可能是验证页/错误 JSON）
                print(f"  非 Excel 响应: {ct[:40]} | {body[:160]}", flush=True)
                return False
            if len(resp.content) < 100:
                print("  文件过小，忽略", flush=True)
                return False

            path = batch_path(sess["label"], start, end)
            with open(path, "wb") as f:
                f.write(resp.content)
            return True
        except QuotaExceeded:
            raise
        except Exception as e:
            print(f"  异常: {type(e).__name__} {str(e)[:120]}", flush=True)
            if attempt < config.MAX_RETRIES - 1:
                time.sleep(15)
    return False


def run(dry_run=False):
    if not os.path.isfile(PARAMS_FILE):
        sys.exit(f"缺少 {PARAMS_FILE}，请先运行: python wos_capture.py")

    with open(PARAMS_FILE, encoding="utf-8") as f:
        sessions = json.load(f)["sessions"]

    os.makedirs(DL_DIR, exist_ok=True)
    batches = build_batches(sessions)
    total_records = sum(s["total_records"] for s in sessions)

    state = {
        "source": "WoS",
        "status": "running",
        "total_tasks": len(sessions),
        "total_batches": len(batches),
        "completed_batches": 0,
        "total_records": total_records,
        "current_task": "",
        "failed": [],
        "log_tail": [],
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "updated_at": "",
    }

    print(f"共 {len(sessions)} 个检索、{len(batches)} 批、{total_records} 条记录", flush=True)
    if dry_run:
        for sess, s, e in batches:
            mark = "已存在" if (os.path.isfile(batch_path(sess["label"], s, e))
                                and os.path.getsize(batch_path(sess["label"], s, e)) > 100) else "待下载"
            print(f"  {sess['label']} {s:05d}-{e:05d}  {mark}  -> {os.path.basename(batch_path(sess['label'], s, e))}")
        return

    write_progress(state)
    done = 0
    try:
        for i, (sess, s, e) in enumerate(batches, 1):
            label = sess["label"]
            path = batch_path(label, s, e)
            if os.path.isfile(path) and os.path.getsize(path) > 100:
                done += 1
                state["completed_batches"] = done
                state["log_tail"].append(f"[{i}/{len(batches)}] {label} {s}-{e} 已存在（跳过）")
                state["log_tail"] = state["log_tail"][-15:]
                write_progress(state)
                continue

            state["current_task"] = f"{label} {s}-{e}"
            write_progress(state)

            ok = download_batch(sess, s, e)
            if ok:
                done += 1
                state["completed_batches"] = done
                state["log_tail"].append(f"[{i}/{len(batches)}] {label} {s}-{e} OK")
            else:
                state["failed"].append(f"{label} {s}-{e}")
                state["log_tail"].append(f"[{i}/{len(batches)}] {label} {s}-{e} FAIL")
            state["log_tail"] = state["log_tail"][-15:]
            write_progress(state)
            print(f"[{i}/{len(batches)}] {label} {s}-{e} {'OK' if ok else 'FAIL'}", flush=True)

            if i < len(batches):
                time.sleep(config.PAUSE_BETWEEN_BATCHES)
    except QuotaExceeded as ex:
        state["status"] = "paused_quota"
        state["log_tail"].append(f"配额耗尽，已暂停：{str(ex)[:120]}")
        state["log_tail"] = state["log_tail"][-15:]
        write_progress(state)
        print("\n导出配额耗尽（passiveVerificationRequired）。已停止，不再重试以免继续消耗配额。")
        print("请等待配额窗口重置后重新运行 python wos_download.py（会自动跳过已下载批次）。")
        return
    except KeyboardInterrupt:
        state["status"] = "paused_by_user"
        write_progress(state)
        print("\n已中断，进度已保存；重新运行可续采。")
        return

    state["status"] = "completed" if not state["failed"] else "completed_with_failures"
    write_progress(state)
    print(f"\nDONE {done}/{len(batches)} 批完成 | 失败 {len(state['failed'])} 批", flush=True)
    if state["failed"]:
        print("失败批次:", state["failed"], flush=True)
    else:
        print("下一步: python wos_merge.py  （合并为 CSV）", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="WoS 批量下载（读取 session_params.json）")
    ap.add_argument("--dry-run", action="store_true", help="只打印批次计划，不发起请求")
    args = ap.parse_args()
    run(dry_run=args.dry_run)
