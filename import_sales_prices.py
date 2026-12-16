# -*- coding: utf-8 -*-
"""
销售价更新（只动「一级价 / 二级价 / 单价 / 新一级价 / 新二级价」，**不动进价**）

输入（已归档到 内部价格-不发布/源表/）：
  产品目录-带价格-20261211-销售价.xlsx  ← 2026-12-11 新版大目录（只有销售价，没有进价）
  油泵价格1-20261209.xls                ← 新版油泵一级/二级价
  油泵目录表-20261209.xls               ← 新版油泵目录单价

做法：
  1. 大目录的 14 张表：用新表的销售价覆盖现有 产品目录-带价格-20261112.xlsx 行里的销售价列，
     进价列原样保留；新表出现的新料号（如 WL13-0489）追加一行。
  2. 油泵：整批替换 油泵价格1.xls / 油泵目录表.xls 两个来源的行（含 0 价行，与原表一致）；
     同时把 油泵价格（含进价）.xls 里的 一级/二级 同步成新 油泵价格1.xls 的值，进价不动。
  3. 其它来源（ABS、氧传感器、火花塞、胎压、天博等）原样保留。

用法：
    python import_sales_prices.py            # dry-run，只打印
    python import_sales_prices.py --apply    # 写回 价格表.csv（自动备份）
"""

import argparse
import copy
import csv
import io
import os
import re
import shutil
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, r"D:\欧鲸鲸\default-workspace\.pylibs")

import openpyxl
import xlrd

from price_labels import PRICE_LABELS

PRICE_DIR = os.path.join(HERE, "内部价格-不发布")
SRC_DIR = os.path.join(PRICE_DIR, "源表")
PRICE_CSV = os.path.join(PRICE_DIR, "价格表.csv")

NEW_BIG = os.path.join(SRC_DIR, "产品目录-带价格-20261211-销售价.xlsx")
NEW_PUMP1 = os.path.join(SRC_DIR, "油泵价格1-20261209.xls")
NEW_PUMPDIR = os.path.join(SRC_DIR, "油泵目录表-20261209.xls")

OLD_BIG_SRC = "产品目录-带价格-20261112.xlsx"
PUMP1_SRC = "油泵价格1.xls"
PUMPDIR_SRC = "油泵目录表.xls"
PUMPCOST_SRC = "油泵价格（含进价）.xls"

CODE_RE = re.compile(r"^[A-Z]{2}\d{1,2}-[0-9A-Z]+$", re.I)

# sheet → (header_row, code_col, name_col, {price_col: label})，列号都是 1 基
BIG_SPECS = {
    "点火线圈": (2, 2, 1, {7: "一级价", 8: "二级价"}),
    "步进电机": (1, 2, 1, {7: "价格"}),
    "室外温度传感器": (1, 2, 1, {7: "一级价", 8: "二级价"}),
    "水温传感器": (1, 2, 1, {6: "一级价"}),
    "天博水温传感器": (1, 2, 1, {6: "一级价"}),
    "喷油嘴": (1, 2, 1, {6: "一级价", 7: "二级价"}),
    "电子": (1, 2, None, {6: "一级价", 7: "二级价"}),
    "机械": (1, 2, 3, {10: "一级价", 11: "二级价"}),
    "高压线": (1, 1, None, {5: "单价"}),
    "碳罐电磁阀": (1, 2, 1, {7: "一级价", 8: "二级价"}),
    "油压传感器": (1, 2, 1, {6: "一级价"}),
    "空气流量计": (1, 2, 1, {6: "一级价"}),
    "机油控制阀": (1, 2, 1, {6: "新一级价", 7: "新二级价"}),
    "火花塞": (3, 2, None, {7: "一级价", 8: "二级价"}),
}


def cell_text(v):
    return "" if v is None else str(v).strip()


def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "").replace("￥", "").replace("元", "").replace(" ", "")
    if not s:
        return None
    try:
        return float(s)
    except Exception:
        return None


def fmt(v):
    s = ("%.6f" % float(v)).rstrip("0").rstrip(".")
    return s if s else "0"


def clean_code(v):
    s = ("" if v is None else str(v)).strip().upper()
    s = re.sub(r"[\s\u3000]+", "", s)
    if "/" in s:
        s = s.split("/")[0]
    return s


def is_code(s):
    return bool(CODE_RE.match(s or ""))


def read_new_big(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    result = {}
    try:
        for sheet, (hdr, code_col, name_col, price_cols) in BIG_SPECS.items():
            if sheet not in wb.sheetnames:
                print("  [warn] 新大目录缺表：%s" % sheet)
                continue
            ws = wb[sheet]
            max_col = max([code_col, name_col or 0] + list(price_cols))
            rows = {}
            order = []
            dups = 0
            for ri, row in enumerate(
                ws.iter_rows(min_row=hdr + 1, max_row=ws.max_row or 1,
                             max_col=max_col, values_only=True), hdr + 1):
                if not any(v is not None and str(v).strip() for v in row):
                    continue
                code = clean_code(row[code_col - 1])
                if not is_code(code):
                    continue
                vals = {}
                for ci, label in price_cols.items():
                    if ci <= len(row):
                        x = num(row[ci - 1])
                        if x is not None:
                            vals[label] = fmt(x)
                nm = ""
                if name_col and name_col <= len(row):
                    nm = cell_text(row[name_col - 1]).replace("\n", " ")
                if code in rows:
                    dups += 1
                    # 同一张表重复料号：保留第一次出现（与 import_price_update 一致）
                    continue
                rows[code] = {"row": ri, "name": nm, "vals": vals}
                order.append(code)
            result[sheet] = {"rows": rows, "order": order,
                             "labels": set(price_cols.values()), "dups": dups}
    finally:
        wb.close()
    return result


def read_pump_xls(path, label_cols):
    """label_cols: [(1-based col, label)]；返回源文件里的全部有效行（保留重复行、0 价）。"""
    bk = xlrd.open_workbook(path)
    sh = bk.sheet_by_index(0)
    out = []
    for ri in range(1, sh.nrows):
        v = sh.row_values(ri)
        code = clean_code(v[0] if v else "")
        if not is_code(code):
            continue
        vals = {}
        for ci, label in label_cols:
            if ci - 1 < len(v):
                x = num(v[ci - 1])
                if x is not None:
                    vals[label] = fmt(x)
        out.append({
            "row": ri + 1,
            "code": code,
            "name": cell_text(v[1]) if len(v) > 1 else "",
            "vals": vals,
        })
    return out


def load_csv():
    with io.open(PRICE_CSV, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        fields = list(rd.fieldnames or [])
        rows = list(rd)
    return fields, rows


def price_cols(fields):
    return sorted([x for x in fields if re.fullmatch(r"价格col\d+", x)],
                  key=lambda x: int(x.replace("价格col", "")))


def merge_price_row(base, vals):
    r = dict(base)
    for col, val in vals.items():
        r["价格col%d" % col] = val
    return r


def build_big_rows(fields, rows, new_big):
    """把 产品目录-带价格-20261112.xlsx 的行重建成：老进价 + 新销售价。"""
    labels_by_sheet = {}
    for sheet, (hdr, code_col, name_col, price_cols_map) in BIG_SPECS.items():
        labels_by_sheet[sheet] = (price_cols_map, PRICE_LABELS.get((OLD_BIG_SRC, sheet), {}))

    old_rows_by_sheet = defaultdict(list)
    for r in rows:
        if r.get("来源文件") != OLD_BIG_SRC:
            continue
        old_rows_by_sheet[r.get("工作表") or ""].append(r)

    all_fields = set(fields)
    built = []
    stats = {}

    for sheet, (price_cols_map, old_map) in labels_by_sheet.items():
        new_rows = new_big.get(sheet, {}).get("rows", {})
        new_labels = new_big.get(sheet, {}).get("labels", set())
        label_to_col = {lab: col for col, lab in old_map.items()}
        # 新表标签必须能在旧表列里找到归属（进价等不在新表）
        missing_lbl = [lab for lab in new_labels if lab not in label_to_col]
        if missing_lbl:
            raise SystemExit("sheet %s 新表标签 %s 在旧列映射里找不到：%s"
                             % (sheet, missing_lbl, old_map))

        # 旧行按料号合并（去除大小写重复行）
        old_by_code = {}
        for r in old_rows_by_sheet.get(sheet, []):
            code = clean_code(r.get("商品编码"))
            if not is_code(code):
                continue
            cur = old_by_code.get(code)
            if cur is None:
                cur = dict(r)
                cur["商品编码"] = code
                cur["_labels"] = {}
                old_by_code[code] = cur
            # 把旧列值按标签记下来（同一标签取第一个非空）
            for col, lab in old_map.items():
                v = (r.get("价格col%d" % col) or "").strip()
                if v:
                    cur["_labels"].setdefault(lab, v)
        # 旧行里可能有非价格列元信息；以第一次出现的行号为元信息
        for code, r in old_by_code.items():
            r["商品编码"] = code
            # 重复旧行里若第一行某列为空、后面的行有值，补进来
            for lab, v in r.get("_labels", {}).items():
                col = label_to_col.get(lab)
                if col and not (r.get("价格col%d" % col) or "").strip():
                    r["价格col%d" % col] = v

        # 新表优先：旧有行→覆盖新销售价；新表有行但新值为空→清空该销售价列；仅在旧表有的行→保留旧值
        n_override = n_clear = n_add = n_keep_old = 0
        for code in list(old_by_code.keys()):
            orow = old_by_code[code]
            nrow = new_rows.get(code)
            base = {k: v for k, v in orow.items() if not k.startswith("_")}
            if nrow is None:
                n_keep_old += 1
                built.append(base)
                continue
            for lab in new_labels:
                col = label_to_col[lab]
                nv = nrow["vals"].get(lab)
                ov = (base.get("价格col%d" % col) or "").strip()
                if nv is None:
                    if ov:
                        base["价格col%d" % col] = ""
                        n_clear += 1
                else:
                    if ov != nv:
                        n_override += 1
                    base["价格col%d" % col] = nv
            # 新表的新品名：旧空才补
            if not (base.get("名称") or "").strip() and nrow.get("name"):
                base["名称"] = nrow["name"]
            built.append(base)
        for code, nrow in new_rows.items():
            if code in old_by_code:
                continue
            if not nrow["vals"]:
                continue
            base = {"来源文件": OLD_BIG_SRC, "工作表": sheet,
                    "行号": str(nrow["row"]), "商品编码": code, "名称": nrow.get("name") or ""}
            for lab, val in nrow["vals"].items():
                base["价格col%d" % label_to_col[lab]] = val
            built.append(base)
            n_add += 1
        stats[sheet] = {
            "old_codes": len(old_by_code), "new_codes": len(new_rows),
            "override": n_override, "clear": n_clear, "add": n_add,
            "keep_old": n_keep_old, "new_dups": new_big.get(sheet, {}).get("dups", 0),
        }
    return built, stats


def build_pump_rows(pump1_rows, pumdir_rows, fields):
    built = []
    for r in pump1_rows:
        if not r["vals"]:
            continue
        row = {"来源文件": PUMP1_SRC, "工作表": "Sheet1", "行号": str(r["row"]),
               "商品编码": r["code"], "名称": r["name"]}
        for lab, ci in (("一级价", 5), ("二级价", 6)):
            if lab in r["vals"]:
                row["价格col%d" % ci] = r["vals"][lab]
        built.append(row)
    for r in pumdir_rows:
        if not r["vals"]:
            continue
        row = {"来源文件": PUMPDIR_SRC, "工作表": "Sheet1", "行号": str(r["row"]),
               "商品编码": r["code"], "名称": r["name"]}
        if "单价" in r["vals"]:
            row["价格col5"] = r["vals"]["单价"]
        built.append(row)
    return built


def update_pumpcost(rows, pump1_rows):
    """油泵价格（含进价）的一级/二级 同步成新 油泵价格1 的值，进价(价格col5)不动。"""
    p1 = {}
    for r in pump1_rows:
        p1.setdefault(r["code"], r["vals"])
    n_upd = n_clear = n_missing = 0
    updates = {}
    for r in rows:
        if r.get("来源文件") != PUMPCOST_SRC:
            continue
        code = clean_code(r.get("商品编码"))
        vals = p1.get(code)
        if vals is None:
            n_missing += 1
            continue
        nr = dict(r)
        nr["商品编码"] = code
        for lab, ci in (("一级价", 6), ("二级价", 7)):
            if lab in vals:
                nr["价格col%d" % ci] = vals[lab]
                if (r.get("价格col%d" % ci) or "") != vals[lab]:
                    n_upd += 1
            else:
                if (nr.get("价格col%d" % ci) or "").strip():
                    nr["价格col%d" % ci] = ""
                    n_clear += 1
        updates[id(r)] = nr
    return updates, {"updated": n_upd, "cleared": n_clear, "not_in_pump1": n_missing}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    for p in (NEW_BIG, NEW_PUMP1, NEW_PUMPDIR):
        if not os.path.exists(p):
            raise SystemExit("找不到归档源表：%s" % p)
    fields, rows = load_csv()
    old_count = len(rows)
    print("旧价格表：%d 行" % old_count)

    print("读取新大目录 …")
    new_big = read_new_big(NEW_BIG)
    p1 = read_pump_xls(NEW_PUMP1, [(5, "一级价"), (6, "二级价")])
    pdir = read_pump_xls(NEW_PUMPDIR, [(5, "单价")])

    built_big, big_stats = build_big_rows(fields, rows, new_big)
    p1_new = build_pump_rows(p1, [], fields)
    pdir_new = build_pump_rows([], pdir, fields)
    pc_updates, pc_stats = update_pumpcost(rows, p1)

    print("\n大目录（销售价覆盖到 产品目录-带价格-20261112.xlsx 行，进价保留）：")
    for sheet, st in big_stats.items():
        print("  %-10s 旧料号 %-4d 新料号 %-4d；覆盖 %-3d 清空 %-3d 新增 %-3d 旧有保留 %-3d 新表重复 %d"
              % (sheet, st["old_codes"], st["new_codes"], st["override"], st["clear"],
                 st["add"], st["keep_old"], st["new_dups"]))
    print("  重建后大目录行数：%d" % len(built_big))

    print("\n油泵价格1 源表：有效 %d 行（含重复/0 价）；目录表：有效 %d 行"
          % (len(p1), len(pdir)))
    print("  油泵价格（含进价）同步：一级/二级改动 %d 处，清空 %d 处，未在新价格1出现 %d 行"
          % (pc_stats["updated"], pc_stats["cleared"], pc_stats["not_in_pump1"]))

    # 组装最终价格表：未处理来源原样，油泵（含进价）行原地更新，大目录/油泵价格1/目录表整体替换到末尾
    touched = {OLD_BIG_SRC, PUMP1_SRC, PUMPDIR_SRC}
    out = []
    for r in rows:
        if r.get("来源文件") in touched:
            continue
        if r.get("来源文件") == PUMPCOST_SRC:
            out.append(pc_updates.get(id(r), r))
        else:
            out.append(r)
    out.extend(built_big)
    out.extend(p1_new)
    out.extend(pdir_new)

    # 清理空列并补回字段
    all_fields = list(fields)
    for r in out:
        for k in r:
            if k not in all_fields:
                all_fields.append(k)
    print("\n总行数：%d → %d" % (old_count, len(out)))
    if not args.apply:
        print("[dry-run] 没有写文件。确认后加 --apply。")
        return
    bak = os.path.join(PRICE_DIR, "价格表.before-sales-20261216.csv")
    if not os.path.exists(bak):
        shutil.copy2(PRICE_CSV, bak)
        print("备份：%s" % bak)
    tmp = PRICE_CSV + ".tmp"
    with io.open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=all_fields, extrasaction="ignore")
        w.writeheader()
        for r in out:
            w.writerow({k: r.get(k, "") for k in all_fields})
    os.replace(tmp, PRICE_CSV)
    print("已写入：%s（%d 行）" % (PRICE_CSV, len(out)))


if __name__ == "__main__":
    main()
