# -*- coding: utf-8 -*-
"""
龙兴国6丰田目录（2026-12-03）→ 型号查询站
==========================================
源：微信发来的「龙兴国6丰田目录-(1).xlsx」（单 sheet「丰田」，57 款汽油泵总成，
    每 11 行一条，产品图锚在 E 列）。

规则（2026-12-03 奕然定）：
  - 型号分配站内料号 YM02-0900 起（WEILI 体系）；龙兴 BL-AGxxxx 编码进交叉号，
    客户拿 BL 号也搜得到。
  - 站上已有同 OE 的（同件不同厂编）按站规合并：BL 号 + 缺的 OE 挂进已有条目交叉号，
    备注写 "Also listed as BL-AGxxxx"，不建重复页。
  - 备注「开发中」的 2 款（无图）不上线。
  - 品牌沿用 WEILI。

用法：
    python import_longxing.py --dry     只看会做什么
    python import_longxing.py           执行（自动备份 data.js）
"""

import io
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, r"D:\欧鲸鲸\default-workspace\.pylibs")

from PIL import Image          # noqa: E402
import import_1688 as base     # noqa: E402
import sitegen                 # noqa: E402

DATA_JS = os.path.join(HERE, "data", "data.js")
IMG_DIR = os.path.join(HERE, "images", "fuelpump")
SRC_DIR = os.path.join(HERE, "_tmp", "龙兴图")
CAT = "fuelpump"
NAME = "Fuel Pump Assembly"
BRAND = "WEILI"
REPORT = os.path.join(HERE, "_tmp", "龙兴导入报告.txt")

FULL_EDGE, FULL_BYTES, THUMB_EDGE, THUMB_Q = 1200, 200 * 1024, 260, 78

# ---------------------------------------------------------------- 条目数据
# 新增编号从 YM02-0900 开始，按 Excel 行序分配
NEW_START = 900

ROWS = [
    # code, oe, extra_oe, app_en, years, disp, note, img_row, action, car_cn
    ("BL-AG0100", "77020-0D070", [], "Toyota Vios / Yaris", ["2008"], [], "", 2, "merge:WL02-0336", "08威驰/雅力士"),
    ("BL-AG0200", "77020-0R010", [], "Toyota RAV4", [], [], "", 12, "merge:YM02-0345", "RAV4"),
    ("BL-AG0300", "77704-02210", ["77020-02870"], "Toyota Corolla 1.2T / Verso", [], ["1.2L"], "", 25, "merge:YM02-0332", "卡罗拉1.2T"),
    ("BL-AG0400", "77020-21170", [], "Toyota Corolla", [], ["1.6L", "1.8L"], "", 37, "merge:YM02-0401", "卡罗拉1.6L/1.8L"),
    ("BL-AG0500", "77020-0F062", ["77704-0F010"], "Toyota Verso (E'Z)", [], [], "", 47, "", "逸致"),
    ("BL-AG0600", "77020-0D180", [], "Toyota Vios / Yaris L", ["2014"], [], "", 59, "merge:YM02-0346", "14款威驰/志炫"),
    ("BL-AG0700", "77020-02190", [], "Toyota Corolla EX", ["2004-2013"], [], "", 70, "merge:YM02-0317", "04-13款花冠"),
    ("BL-AG1000", "77020-0N010", [], "Toyota Crown / Reiz", [], [], "", 81, "merge:YM02-0337", "皇冠/锐志"),
    ("BL-AG0900", "77020-0E050", [], "Toyota Highlander", [], ["2.7L"], "", 92, "", "汉兰达2.7"),
    ("BL-AG0800", "77020-06220", [], "Toyota Camry", [], [], "", 103, "", "凯美瑞"),
    ("BL-AG1100", "77020-0E040", [], "Toyota Highlander", [], ["3.5L"], "", 114, "merge:YM02-0316", "汉兰达3.5"),
    ("BL-AG1200", "77020-28220", [], "Toyota Previa ACR50 / Estima", [], [], "", 125, "", "普瑞维亚ACR50/大霸王"),
    ("BL-AG3500", "77020-0D380", [], "Toyota Vios FS", ["2019"], ["1.3L", "1.5L"], "", 136, "merge:YM02-0835", "19款威驰FS 1.3/1.5L两厢"),
    ("BL-AG1300", "77020-60282", ["77020-35072"], "Toyota Prado GRJ120 / TRJ120", ["2004-2009"], ["2.7L", "4L"], "", 147, "merge:YM02-0338", "04-09款霸道GRJ120/TRJ120/2700/4000"),
    ("BL-AG1400", "77020-60212", [], "Toyota Prado GRJ120 (3-pipe)", ["2003"], ["4L"], "", 158, "merge:YM02-0340", "03款霸道GRJ120（3管）4000"),
    ("BL-AG1500", "77020-60411", ["77020-60610", "77020-60430", "77020-60460"], "Toyota Prado GRJ150 / URJ150 / Lexus GX460", ["2010-2014"], [], "", 168, "merge:YM02-0339", "10-14款霸道GRJ150/URJ150/GX460"),
    ("BL-AG1700", "77020-02820", [], "Toyota Levin Hybrid", ["2019"], [], "Brushed pump", 179, "", "雷凌/混动19款(有刷)"),
    ("BL-AG1800", "77020-0E190", ["77020-0E200"], "Toyota Highlander", ["2021"], [], "Brushless pump", 190, "merge:YM02-0887", "汉兰达21款(无刷)"),
    ("BL-AG1900", "77020-07110", [], "Toyota Avalon", ["2018"], [], "Brushless pump", 201, "", "亚洲龙18款(无刷)"),
    ("BL-AG2000", "77020-07100", [], "Toyota Avalon Hybrid", ["2019"], [], "Brushless pump", 0, "skip", "亚洲龙19款双擎国六(无刷) 开发中"),
    ("BL-AG2100", "77020-0R120", [], "Toyota RAV4 Hybrid", ["2018"], [], "Brushless pump", 223, "", "RAV4/混动18款(无刷)"),
    ("BL-AG2200", "77020-0R070", [], "Toyota RAV4", ["2020"], [], "Brushless pump", 234, "", "RAV4/荣放2020款(无刷)"),
    ("BL-AG2300", "77020-02C30", ["77020-02C00"], "Toyota Corolla / Levin 1.2T", ["2019-2021"], ["1.2L"], "Brushed pump | Euro 6", 245, "merge:YM02-0866", "19-21款卡罗拉/雷凌1.2T国六(有刷)"),
    ("BL-AG2400", "77020-0A150", ["77020-0A160", "77020-26PLB", "77020-0A220"], "Toyota Corolla / Frontlander / Levin 2.0L", ["2022"], ["2L"], "Brushless pump", 256, "", "22款卡罗拉/锋兰达/雷凌2.0L(无刷)"),
    ("BL-AG2500", "77020-02C40", ["77020-02C10"], "Toyota Levin Hybrid / Corolla Hybrid", ["2019"], [], "Brushed pump", 267, "", "19款雷凌双擎/卡罗拉混动(有刷)"),
    ("BL-AG2600", "77020-0R090", [], "Toyota RAV4", ["2019"], [], "Brushless pump", 278, "", "19款RAV4(无刷)"),
    ("BL-AG2700", "77020-0R091", [], "Toyota RAV4 / Harrier", ["2019"], ["2.5L"], "Brushless pump", 289, "", "19款RAV4凌放2.5L(无刷)"),
    ("BL-AG2800", "77020-60410", [], "Toyota Prado GRJ150 / TRJ150 (2-pipe)", [], [], "2-pipe", 0, "skip", "霸道新款GRJ150/TRJ150双管 开发中"),
    ("BL-AG2900", "77020-08100", [], "Toyota Sienna", ["2021"], [], "Brushless pump", 311, "", "21款塞纳(无刷)"),
    ("BL-AG3000", "77020-0E150", [], "Toyota Highlander AXUH7# / GSU7#", ["2019-2020"], [], "Brushless pump", 322, "", "19-20款汉兰达AXUH7/GSU7(无刷)"),
    ("BL-AG3100", "77020-0R140", [], "Toyota Wildlander AXAP5#", [], [], "Brushless pump", 333, "", "威兰达AXAP5#(无刷)"),
    ("BL-AG3200", "77020-F4080", ["77020-F4090"], "Toyota C-HR / IZOA", [], [], "Brushless pump", 344, "", "CHR/新款奕泽(无刷)"),
    ("BL-AG4300", "77020-07080", ["77020-60481", "77020-33530"], "Toyota Avalon 2.0 / Camry / Hybrid", ["2018"], ["2L"], "Brushless pump", 355, "", "18款亚洲龙2.0/凯美瑞/混动(无刷)"),
    ("BL-AG4400", "77020-33501", ["77020-06551", "77020-06650", "77020-33480"], "Toyota Camry", ["2018"], ["2L", "2.5L"], "Brushless pump", 366, "", "18款凯美瑞2.0/2.5L(无刷)"),
    ("BL-AG4500", "77020-06730", ["77020-06740"], "Toyota Camry Hybrid / Lexus ES300h", ["2019-2022"], [], "Brushless pump | Single pipe", 377, "", "凯美瑞混动/19-22款ES300H海外版(无刷)"),
    ("BL-AG4600", "77020-06720", [], "Toyota Corolla", [], [], "Brushless pump", 388, "", "卡罗拉(无刷)"),
    ("BL-AG4800", "77020-0A040", [], "Toyota Corolla / Corolla Cross", ["2020"], [], "Brushed pump", 399, "", "2020款卡罗拉CROSS(有刷)"),
    ("BL-AG1600", "77020-60650", [], "Toyota Land Cruiser FJ", [], [], "3-pipe", 410, "", "兰德酷路泽FJ(3管)"),
    ("BL-AG3800", "77020-60540", [], "Toyota Prado", [], [], "", 421, "", "霸道"),
    ("BL-AG4000", "77020-35102", [], "Lexus GX470", [], [], "", 432, "", "GX470"),
    ("BL-AG4200", "77020-60610", [], "Toyota Prado TRJ152", [], [], "2-pipe", 444, "", "霸道新款TRJ152(2管)"),
    ("BL-AG4100", "77020-0C160", [], "Toyota Sequoia / Tundra", [], [], "2-pipe", 455, "", "红衫/坦途(2管)"),
    ("BL-AG3700", "77020-60372", ["77020-60392"], "Toyota Land Cruiser UZJ200 / GRJ200", ["2009-2012"], ["4.7L"], "", 465, "merge:YM02-0454", "09-12款兰德酷路泽UZJ200/GRJ200 4.7L"),
    ("BL-AG3600", "77020-60441", [], "Toyota Prado GRJ150", [], [], "", 476, "", "霸道GRJ150"),
    ("BL-AG3900", "77020-60341", [], "Lexus LX570", [], [], "", 488, "", "LX570"),
    ("BL-AG5300", "77020-12A30", [], "Toyota Corolla (overseas)", [], [], "Brushed pump", 498, "", "卡罗拉/海外版(有刷)"),
    ("BL-AG5000", "77020-F4030", [], "Toyota Corolla / C-HR (overseas)", [], [], "Brushed pump", 509, "", "卡罗拉新款/CHR海外版(有刷)"),
    ("BL-AG5400", "77020-02C21", [], "Toyota Corolla E21 1.8 Hybrid (overseas)", [], ["1.8L"], "Brushed pump", 520, "", "卡罗拉海外版E21 1.8 Hybrid(有刷)"),
    ("BL-AG4900", "77020-42240", [], "Toyota RAV4 / Harrier Hybrid", ["2019"], [], "Brushless pump", 531, "", "19款RAV4/荣放/凌放HARRIER HYBRID(无刷)"),
    ("BL-AG6500", "77020-42260", [], "Toyota RAV4 Hybrid (overseas)", [], [], "Brushless pump", 542, "", "RAV4混动(无刷)/海外版"),
    ("BL-AG6100", "77020-0R100", [], "Toyota Wildlander", ["2020"], [], "Brushless pump", 553, "", "20款威兰达(无刷)"),
    ("BL-AG6000", "77020-F4110", [], "Toyota C-HR", [], [], "Brushless pump", 564, "", "CHR(无刷)"),
    ("BL-AG5900", "77020-76020", [], "Lexus UX200", [], [], "Brushless pump", 575, "", "雷克萨斯UX200(无刷)"),
    ("BL-AG5200", "77020-0E230", [], "Toyota Crown / Crown Kluger", ["2023"], [], "Brushless pump", 586, "", "23款皇冠/陆放(无刷)"),
    ("BL-AG5100", "77020-0A210", [], "Toyota Corolla Cross / Frontlander", [], [], "Brushless pump", 597, "", "卡罗拉锐放/锋兰达(无刷)"),
    ("BL-AG6200", "77020-33500", [], "Toyota Camry", ["2018"], [], "Brushless pump", 608, "", "18款凯美瑞(无刷)"),
    ("BL-AG6300", "77020-06481", [], "Toyota Camry / Avalon Hybrid", [], [], "Brushless pump", 619, "", "凯美瑞/亚洲龙双擎(无刷)"),
]

# 目录 OE 原始写法 → 修正后（纠错记录，报告里用）
OE_FIXES = {
    "77020-0A0400": "77020-0A040",   # 卡罗拉 Cross 2.0L，多打一个 0
    "77020-OC160": "77020-0C160",    # 字母 O 误作数字 0（Sequoia / Tundra）
}
# 存疑 OE（保留在交叉号里，报告里标出来）
OE_DOUBT = ["77020-26PLB"]

# ---------------------------------------------------------------- 图片
def _src_path(row):
    for ext in (".jpeg", ".jpg", ".png"):
        p = os.path.join(SRC_DIR, "row%03d%s" % (row, ext))
        if os.path.exists(p):
            return p
    return None


def _bbox(im, inset=8):
    """蓝底产品图：找出产品实体的外接框（排除蓝色背景与贴边黑线）。"""
    import numpy as np
    W, H = im.size
    a = np.asarray(im.convert("RGB")).astype(np.int16)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    blue = (b - r > 25) & (b > 100)
    dark = (r < 40) & (g < 40) & (b < 40)
    content = (~blue) & (~dark)
    content[:inset, :] = False
    content[-inset:, :] = False
    content[:, :inset] = False
    content[:, -inset:] = False
    ys, xs = np.where(content)
    if len(xs) == 0:
        return None
    bb = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    # 占图太大（>96%）就不裁，免得误伤
    if (bb[2] - bb[0]) * (bb[3] - bb[1]) > 0.96 * W * H:
        return None
    return bb


def make_images(model, row):
    """裁主体 → 补白成方形 → 1200px webp（≤200KB）+ 260px 缩略图。"""
    src = _src_path(row)
    if not src:
        raise RuntimeError("没有原图（row %d）" % row)
    im = Image.open(src)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    from PIL import ImageOps
    im = ImageOps.exif_transpose(im.convert("RGB"))
    bb = _bbox(im)
    if bb:
        pad = max(4, int(min(bb[2] - bb[0], bb[3] - bb[1]) * 0.02))
        im = im.crop((max(0, bb[0] - pad), max(0, bb[1] - pad),
                      min(im.width, bb[2] + pad), min(im.height, bb[3] + pad)))
    im = base.to_square(im)
    im = base.fit(im, FULL_EDGE)
    b = base.img_base(model)
    os.makedirs(os.path.join(IMG_DIR, "t"), exist_ok=True)
    full = os.path.join(IMG_DIR, b + ".webp")
    thumb = os.path.join(IMG_DIR, "t", b + ".webp")
    base.save_webp(im, full, 82, FULL_BYTES)
    base.save_webp(base.fit(im, THUMB_EDGE), thumb, THUMB_Q)
    return "images/fuelpump/%s.webp" % b, "images/fuelpump/t/%s.webp" % b, os.path.getsize(full)


# ---------------------------------------------------------------- 主流程
def norm(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def main():
    dry = "--dry" in sys.argv
    raw = io.open(DATA_JS, encoding="utf-8").read()
    k = "window.SITE_DATA="
    payload, _end = json.JSONDecoder().raw_decode(raw[raw.find(k) + len(k):])
    items = payload["items"]
    by_code = {}
    by_primary_oe = {}
    for it in items:
        by_code.setdefault(norm(it.get("m")), it)
        if it.get("oe"):
            by_primary_oe.setdefault(norm(it["oe"]), it)

    # 编号：max(i)+1
    next_i = max(it["i"] for it in items) + 1
    # 型号号段：YM02-09xx 里已占用的跳过
    used_new = {norm(it["m"]) for it in items}
    seq = NEW_START

    added, merged, skipped, fails, dup = [], [], [], [], []
    for code, oe, extra, app_en, years, disp, note, irow, action, car_cn in ROWS:
        if action == "skip":
            skipped.append((code, car_cn))
            continue
        if action.startswith("merge:"):
            target = action.split(":", 1)[1]
            it = by_code.get(norm(target))
            if it is None:
                fails.append((code, "合并目标 %s 不在站上" % target))
                continue
            changed = []
            it.setdefault("x", [])
            for v in [code] + list(extra):
                if norm(v) == norm(it.get("oe")) or any(norm(v) == norm(u) for u in it["x"]):
                    continue
                # 这个 OE 已经是站上另一条的主号 → 它有自己的页，不往这条上挂
                owner = by_primary_oe.get(norm(v))
                if owner is not None and owner is not it:
                    continue
                it["x"].append(v)
                changed.append(v)
            note_txt = "Also listed as %s" % code
            old_r = it.get("r") or ""
            if note_txt not in old_r:
                it["r"] = (old_r + " | " + note_txt).strip(" |")
            if not (it.get("a") or "").strip() and app_en:
                it["a"] = app_en
            if not it.get("y") and years:
                it["y"] = years
            merged.append((code, target, changed, it["r"]))
            continue

        # ---- 新增（幂等：这个主 OE 站上已有条目就不再建，重复跑不会重复加）
        if norm(oe) in by_primary_oe:
            dup.append((code, oe, by_primary_oe[norm(oe)]["m"]))
            continue
        while True:
            model = "YM02-%04d" % seq
            seq += 1
            if norm(model) not in used_new:
                break
        used_new.add(norm(model))
        r_note = " | ".join(x for x in [note, "Also listed as %s" % code] if x)
        x = list(extra) + [code]
        row = {
            "i": next_i, "c": CAT, "m": model, "n": NAME, "b": BRAND,
            "oe": oe, "x": x, "a": app_en, "r": r_note,
            "p": "", "t": "", "s": sitegen.slugify(oe) or sitegen.slugify(model),
            "y": years, "d": disp, "e": [], "si": 0,
        }
        next_i += 1
        added.append((row, code, irow, car_cn))

    print("新增 %d 条 / 合并 %d 条 / 不上线 %d 条 / 已有同 OE 跳过 %d 条 / 失败 %d 条"
          % (len(added), len(merged), len(skipped), len(dup), len(fails)))
    for row, code, irow, car_cn in added:
        print("  + %-10s ← %-10s %-40s %s" % (row["m"], code, row["a"][:40], row["oe"]))
    for code, target, changed, r in merged:
        print("  = %-10s → %-10s 补:%s" % (code, target, changed))
    for code, why in skipped:
        print("  - %-10s 不上线：%s" % (code, why))
    for code, oe, exist in dup:
        print("  ~ %-10s 已导入过（%s 已在 %s）" % (code, oe, exist))
    for code, why in fails:
        print("  !! %-10s %s" % (code, why))
    if dry:
        print("（试运行，没写任何文件）")
        return 0
    if fails:
        print("有失败项，先不写。")
        return 1

    # ---- 图片
    print("\n处理产品图 …")
    for row, code, irow, car_cn in added:
        try:
            p, t, size = make_images(row["m"], irow)
            row["p"], row["t"] = p, t
            print("  图 %-10s %5.1f KB" % (row["m"], size / 1024.0))
        except Exception as e:
            fails.append((code, "图片：%s" % e))
            print("  !! 图 %-10s %s" % (row["m"], e))
    if fails:
        print("有图没处理成功，停下（data.js 没动）。")
        return 1

    # ---- 写回
    stamp = time.strftime("%Y%m%d-%H%M%S")
    shutil.copyfile(DATA_JS, DATA_JS + ".bak-longxing-" + stamp)
    items.extend(row for row, *_ in added)
    # 品类计数
    cnt = {}
    for it in items:
        cnt[it["c"]] = cnt.get(it["c"], 0) + 1
    for c in payload.get("cats") or []:
        if c["key"] in cnt:
            c["n"] = cnt[c["key"]]
    payload["generated"] = time.strftime("%Y-%m-%d %H:%M")
    head = raw[:raw.find("{")]
    with io.open(DATA_JS, "w", encoding="utf-8", newline="\n") as f:
        f.write(head + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n")

    # ---- 报告
    with io.open(REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write("龙兴国6丰田目录导入报告（%s）\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
        f.write("源：龙兴国6丰田目录-(1).xlsx（57 款）\n")
        f.write("新增 %d / 合并 %d / 不上线 %d\n\n" % (len(added), len(merged), len(skipped)))
        f.write("一、新增（型号 ← 目录编码）\n")
        for row, code, irow, car_cn in added:
            f.write("  %-10s ← %-10s %-22s %-40s %s\n" % (row["m"], code, row["oe"], row["a"], car_cn))
        f.write("\n二、合并进已有条目（同件不同厂编）\n")
        for code, target, changed, r in merged:
            f.write("  %-10s → %-10s 补交叉号：%s\n" % (code, target, changed))
        f.write("\n三、没上线\n")
        for code, why in skipped:
            f.write("  %-10s %s\n" % (code, why))
        f.write("\n四、OE 纠错 / 存疑\n")
        for a, b in OE_FIXES.items():
            f.write("  %-14s → %s（目录写错，已按正号上线）\n" % (a, b))
        for d in OE_DOUBT:
            f.write("  %s（目录写法查不到，先留交叉号，待与供应商确认）\n" % d)
        f.write("\ndata.js 备份：%s\n" % os.path.basename(DATA_JS + ".bak-longxing-" + stamp))
    print("\n写完：新增 %d 条，报告 %s" % (len(added), REPORT))
    print("接着跑 rerender.py 生成页面。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
