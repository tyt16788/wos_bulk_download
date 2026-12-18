# -*- coding: utf-8 -*-
"""把 wos_data/downloads 下的 .xls（WoS 导出的 OLE2 二进制 xls）合并为一个 CSV。

说明：
  - WoS 导出的 .xls 是真正的 Excel 二进制格式（不是 HTML 表格），用 xlrd 读取；
  - 默认按 "UT (Unique WOS ID)" 去重（若该列存在）；
  - 输出 UTF-8-SIG CSV，可直接用 Excel / pandas 打开。

用法：
  python wos_merge.py
  python wos_merge.py --input wos_data/downloads --output wos_data/merged_wos.csv
"""
import argparse
import csv
import glob
import json
import os
import sys
from collections import Counter
from datetime import datetime

import xlrd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

try:
    import config
except ImportError:
    config = None

DEFAULT_INPUT = os.path.join(BASE_DIR, (config.DATA_DIR if config else "wos_data"), "downloads")
DEFAULT_OUTPUT = os.path.join(BASE_DIR, (config.DATA_DIR if config else "wos_data"), "merged_wos.csv")


def read_xls(path):
    wb = xlrd.open_workbook(path)
    sh = wb.sheet_by_index(0)
    rows = [[str(c.value).strip() for c in sh.row(i)] for i in range(sh.nrows)]
    return rows


def merge(input_dir, output_csv, dedupe=True):
    files = sorted(glob.glob(os.path.join(input_dir, "*.xls")))
    if not files:
        sys.exit(f"在 {input_dir} 下没有找到 .xls 文件")

    header = None
    all_rows = []

    for f in files:
        try:
            rows = read_xls(f)
            if not rows:
                continue
            if header is None:
                header = rows[0]
            data = rows[1:] if rows[0] == header else rows
            for r in data:
                r = r[:len(header)] + [""] * max(0, len(header) - len(r))
                all_rows.append(r[:len(header)])
            print(f"  {os.path.basename(f)}: {len(data)} 行 × {len(header)} 列", flush=True)
        except Exception as e:
            print(f"  解析失败 {os.path.basename(f)}: {type(e).__name__} {str(e)[:80]}", flush=True)

    if not all_rows or not header:
        sys.exit("没有可解析的数据")

    total_before = len(all_rows)
    if dedupe and "UT (Unique WOS ID)" in header:
        ui = header.index("UT (Unique WOS ID)")
        seen = set()
        kept = []
        for r in all_rows:
            key = r[ui] if ui < len(r) else ""
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            kept.append(r)
        all_rows = kept
        print(f"按 UT 去重: {total_before} -> {len(all_rows)}（移除 {total_before - len(all_rows)} 条重复）", flush=True)

    os.makedirs(os.path.dirname(os.path.abspath(output_csv)), exist_ok=True)
    with open(output_csv, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(all_rows)

    print(f"\n合并文件: {output_csv}")
    print(f"文件数: {len(files)} | 总行数: {len(all_rows)} | 字段数: {len(header)}")
    try:
        yi = header.index("Publication Year")
        yrs = Counter(r[yi] for r in all_rows if yi < len(r))
        print("年份分布:", dict(sorted(yrs.items())))
    except ValueError:
        pass
    return output_csv


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="合并 WoS 批量导出的 .xls 为 CSV")
    ap.add_argument("--input", default=DEFAULT_INPUT, help="xls 所在目录")
    ap.add_argument("--output", default=DEFAULT_OUTPUT, help="输出 CSV 路径")
    ap.add_argument("--no-dedupe", action="store_true", help="不按 UT 去重")
    args = ap.parse_args()
    merge(args.input, args.output, dedupe=not args.no_dedupe)
