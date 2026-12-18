# -*- coding: utf-8 -*-
"""通过 Chrome 调试端口（CDP）在已登录的 WoS 高级检索页逐片检索，
捕获每片的 parentQid / SID / Cookie / 命中数，写入 wos_data/session_params.json。

前置条件：
  1. 以调试模式启动 Chrome 并登录 Web of Science（见 README「准备浏览器会话」）
  2. 复制 config.example.py 为 config.py，并按需修改 SEARCHES
  3. 安装依赖：pip install -r requirements.txt

用法：
  python wos_capture.py
"""
import json
import os
import re
import sys
import time
from datetime import datetime

from playwright.sync_api import sync_playwright

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

try:
    import config
except ImportError:
    sys.exit("缺少 config.py，请先复制 config.example.py 为 config.py 并按需修改")

OUT_DIR = os.path.join(BASE_DIR, config.DATA_DIR)
PARAMS_FILE = os.path.join(OUT_DIR, "session_params.json")


def pick_page(ctx):
    """优先选择已经停在 WoS 的标签页，避免误操作其它页面。"""
    for pg in ctx.pages:
        if "webofscience" in (pg.url or ""):
            return pg
    return ctx.pages[0] if ctx.pages else ctx.new_page()


def assert_no_blocker(text, stage):
    """检测未登录 / 人机验证 / 账号无权限等阻断状态，给出明确报错。"""
    if "Sign In" in text:
        raise RuntimeError(f"[{stage}] 浏览器未登录 WoS，请先登录后重试")
    if "unusual activity" in text or "verify you are human" in text:
        raise RuntimeError(f"[{stage}] 触发人机验证，请在浏览器手动完成验证后重跑")
    if "Web of Science Free View" in text or "This page doesn't exist" in text:
        raise RuntimeError(f"[{stage}] 当前账号无文献库检索权限（Free View / Researcher 账号），请改用有权限的账号")


def submit_search(pg, query):
    """在高级检索页填入检索式并提交，返回结果页正文文本。"""
    pg.goto(config.ADV_URL, wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_timeout(5000)
    pg.locator("#advancedSearchInputArea").fill(query)
    pg.wait_for_timeout(800)

    btns = pg.locator("button.search")
    if btns.count() == 0:
        raise RuntimeError("未找到 Search 提交按钮，页面结构可能已变化")
    btns.last.click()

    try:
        pg.wait_for_url(re.compile(r"/wos/woscc/(summary|search)/"), timeout=40000)
    except Exception:
        pass  # 超时也继续读页面：若被验证码拦截，后面会检测到
    pg.wait_for_timeout(4000)
    return pg.locator("body").inner_text(timeout=10000)


def extract_count(text):
    m = re.search(r"([\d,]+)\s+Documents", text)
    return int(m.group(1).replace(",", "")) if m else 0


def capture_all():
    os.makedirs(OUT_DIR, exist_ok=True)
    sessions = []

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(config.CDP_URL)
        ctx = browser.contexts[0]
        pg = pick_page(ctx)

        txt0 = pg.locator("body").inner_text(timeout=10000)
        assert_no_blocker(txt0, "初始检查")

        for idx, item in enumerate(config.SEARCHES):
            label = item["label"]
            suffix = item.get("suffix", "")
            expected = item.get("expected")
            query = f"{config.BASE_QUERY} {suffix}".strip()

            sids = []

            def on_req(r):
                if "wosnx" in r.url and "SID=" in r.url:
                    m = re.search(r"[?&]SID=([A-Za-z0-9]+)", r.url)
                    if m:
                        sids.append(m.group(1))

            pg.on("request", on_req)

            print(f"[{idx + 1}/{len(config.SEARCHES)}] 检索 {label} …", flush=True)
            txt = submit_search(pg, query)
            assert_no_blocker(txt, f"{label} 检索")

            m = re.search(r"/summary/([^/]+)/", pg.url)
            qid = m.group(1) if m else ""
            count = extract_count(txt)
            sid = list(dict.fromkeys(sids))[0] if sids else ""
            cookies = "; ".join(f"{c['name']}={c['value']}" for c in ctx.cookies())

            if expected is not None and count != expected:
                print(f"  ! 注意：命中数 {count} 与预期 {expected} 不一致，请确认检索式/时间窗", flush=True)
            if not qid or not sid or not count:
                raise RuntimeError(
                    f"{label} 抓取失败: parentQid={qid[:20]!r} sid={bool(sid)} count={count}"
                )

            sessions.append({
                "label": label,
                "parent_qid": qid,
                "sid": sid,
                "cookie": cookies,
                "total_records": count,
                "query": query,
                "captured_at": datetime.now().isoformat(timespec="seconds"),
            })
            print(f"  {label}: 命中 {count} 条 | parentQid={qid[:24]}… | SID={sid}", flush=True)

            pg.remove_listener("request", on_req)
            if idx < len(config.SEARCHES) - 1:
                time.sleep(config.PAUSE_BETWEEN_QUERIES)

    payload = {
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "base_query": config.BASE_QUERY,
        "sessions": sessions,
    }
    with open(PARAMS_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"\n会话参数已写入: {PARAMS_FILE}", flush=True)
    print("下一步: python wos_download.py", flush=True)


if __name__ == "__main__":
    capture_all()
