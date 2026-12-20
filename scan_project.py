#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
项目文件夹扫描器（装修工程造价工作台配套）

默认只读：扫描项目文件夹，按 rules.json 分类并检查缺项，生成 manifest.json。
只有加 --apply 时才会移动文件，并且只移动「你在工作台里确认过」的那几条。

用法：
  python scan_project.py "D:\\造价\\白云新城"                  # 扫描，生成 manifest.json
  python scan_project.py "D:\\造价\\白云新城" --rules rules.json --out manifest.json
  python scan_project.py "D:\\造价\\白云新城" --apply confirmed.json --dry-run   # 预演
  python scan_project.py "D:\\造价\\白云新城" --apply confirmed.json             # 真正移动

只用 Python 标准库。装了 openpyxl 时，会额外读取 Excel 的工作表名和表头。
"""
import argparse, csv, fnmatch, json, os, re, shutil, sys
from datetime import datetime
from pathlib import Path

SCHEMA = "zj-manifest/1"
NAMING = None  # 在 scan() 里按 rules.json 设置
MAX_FILES_PER_CATEGORY = 2000


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def ts_iso(ts):
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def is_ignored(name, patterns):
    return any(fnmatch.fnmatch(name, p) for p in patterns)


def xlsx_meta(path):
    try:
        import openpyxl  # 可选依赖
    except ImportError:
        return {}
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        sheets = []
        for ws in wb.worksheets[:5]:
            first = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
            sheets.append({"name": ws.title,
                           "headers": [str(c) for c in first if c is not None][:12],
                           "rows": ws.max_row})
        wb.close()
        return {"sheets": sheets}
    except Exception as e:  # 文件被占用、加密等
        return {"error": str(e)[:80]}


def file_info(root, path):
    st = path.stat()
    rel = path.relative_to(root).as_posix()
    name = path.name
    ext = path.suffix.lower()
    v = re.search(r"[vV](\d+)", name)
    d = re.search(r"(20\d{2})(\d{2})(\d{2})", name)
    info = {"path": rel, "name": name, "ext": ext, "size": st.st_size,
            "mtime": ts_iso(st.st_mtime)}
    if v:
        info["version"] = int(v.group(1))
    if d:
        info["name_date"] = "%s-%s-%s" % d.groups()
    if ext in (".xlsx", ".xlsm"):
        meta = xlsx_meta(path)
        if meta:
            info["meta"] = meta
    return info


def matches(req, f):
    ext_ok = (not req.get("ext")) or f["ext"] in req["ext"]
    kws = req.get("keywords") or []
    # 关键字只在「分类目录之内」的路径里找，分类目录本身的名字（如 02成本分析）不参与匹配
    inner = f["path"].split("/", 1)[-1]
    kw_ok = (not kws) or any(k in inner for k in kws)
    # by_naming：文件名符合「序号-编号-内容-日期」规范的文档，也算作这类资料
    if req.get("by_naming") and NAMING and NAMING.match(Path(f["name"]).stem):
        kw_ok = True
    return ext_ok and kw_ok


def check_required(reqs, files):
    out = []
    for r in reqs:
        hit = [f["name"] for f in files if matches(r, f)]
        out.append({"name": r["name"], "found": bool(hit), "files": hit[:5]})
    return out


def top_dir(rel):
    return rel.split("/", 1)[0] if "/" in rel else ""


def classify_target(f, rules):
    for c in rules.get("classify", []):
        kws = c.get("keywords") or []
        exts = c.get("ext") or []
        if (kws and any(k in f["name"] for k in kws)) or (exts and f["ext"] in exts):
            return c["to"]
    return None


def scan(root, rules):
    global NAMING
    NAMING = re.compile(rules["naming_pattern"]) if rules.get("naming_pattern") else None
    ignore = rules.get("ignore", [])
    all_files = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not is_ignored(d, ignore)]
        for fn in fns:
            if is_ignored(fn, ignore):
                continue
            try:
                all_files.append(file_info(root, Path(dp) / fn))
            except OSError:
                pass

    warnings, categories = [], []
    claimed = set()
    for cat in rules["categories"]:
        names = [cat["dir"]] + cat.get("aliases", [])
        exact = cat["dir"]
        files = [f for f in all_files if top_dir(f["path"]) in names or top_dir(f["path"]) == exact]
        for f in files:
            claimed.add(f["path"])
        exists = (root / cat["dir"]).is_dir() or any((root / a).is_dir() for a in cat.get("aliases", []))
        entry = {"key": cat["key"], "label": cat["label"], "dir": cat["dir"], "exists": exists,
                 "file_count": len(files),
                 "last_modified": max((f["mtime"] for f in files), default=None),
                 "files": files[:MAX_FILES_PER_CATEGORY]}
        if not exists:
            warnings.append("缺少目录：%s" % cat["dir"])
        if not cat.get("per_visa"):
            entry["required"] = check_required(cat.get("required", []), files)
            entry["missing"] = [r["name"] for r in entry["required"] if not r["found"]]
        else:
            entry["required"], entry["missing"] = [], []
        categories.append(entry)

    # 变更签证：按编号分组
    visas = []
    vcat = next((c for c in rules["categories"] if c.get("per_visa")), None)
    if vcat:
        pat = re.compile(vcat.get("visa_pattern", r"QZ-\d{3}"))
        vfiles = [f for f in all_files if f["path"] in claimed and
                  top_dir(f["path"]) in ([vcat["dir"]] + vcat.get("aliases", []))]
        groups, stray = {}, []
        for f in vfiles:
            m = pat.search(f["path"])
            if m:
                groups.setdefault(m.group(0), []).append(f)
            else:
                stray.append(f)
        naming = re.compile(rules["naming_pattern"]) if rules.get("naming_pattern") else None
        for code in sorted(groups):
            fs = groups[code]
            req = check_required(vcat["required"], fs)
            dirs = {os.path.dirname(f["path"]) for f in fs}
            visas.append({"code": code, "dir": sorted(dirs)[0] if dirs else "",
                          "file_count": len(fs),
                          "files": [{"path": f["path"], "name": f["name"], "mtime": f["mtime"]} for f in fs],
                          "required": req, "missing": [r["name"] for r in req if not r["found"]]})
            if naming:
                bad = [f["name"] for f in fs if f["ext"] in (".pdf", ".docx", ".doc", ".xlsx", ".xls")
                       and not naming.match(Path(f["name"]).stem)]
                if bad:
                    warnings.append("%s 有 %d 个文件名不符合「序号-编号-内容-日期」：%s" %
                                    (code, len(bad), "、".join(bad[:3])))
        if stray:
            warnings.append("变更签证目录里有 %d 个文件没有 QZ-xxx 编号：%s" %
                            (len(stray), "、".join(f["name"] for f in stray[:3])))

    # 未归类文件 + 整理建议（只建议，不动）
    unclassified = [f for f in all_files if f["path"] not in claimed]
    suggestions, taken = [], set()
    for f in unclassified:
        target = classify_target(f, rules)
        if not target:
            continue
        dest = "%s/%s" % (target, f["name"])
        if (root / dest).exists() or dest in taken:
            warnings.append("无法建议移动 %s：目标位置已有同名文件" % f["path"])
            continue
        taken.add(dest)
        suggestions.append({"id": "s%d" % (len(suggestions) + 1), "action": "move",
                            "from": f["path"], "to": dest,
                            "reason": "不在分类目录里，按文件名/类型应归入 %s" % target})
    summary = {
        "files": len(all_files),
        "missing_total": sum(len(c["missing"]) for c in categories) + sum(len(v["missing"]) for v in visas),
        "visa_incomplete": sum(1 for v in visas if v["missing"]),
        "unclassified": len(unclassified),
        "suggestions": len(suggestions),
    }
    return {"schema": SCHEMA, "generated_at": now_iso(),
            "project": {"name": root.name, "root": str(root)},
            "summary": summary, "categories": categories, "visas": visas,
            "unclassified": [{"path": f["path"], "name": f["name"], "mtime": f["mtime"]} for f in unclassified][:500],
            "suggestions": suggestions, "warnings": warnings}


def safe_inside(root, rel):
    p = (root / rel).resolve()
    try:
        p.relative_to(root.resolve())
    except ValueError:
        return None
    return p


def apply_moves(root, confirmed_path, dry):
    data = json.load(open(confirmed_path, encoding="utf-8"))
    moves = data.get("moves", data) if isinstance(data, dict) else data
    log_path = root / "整理记录.csv"
    rows = []
    for m in moves:
        src, dst = safe_inside(root, m["from"]), safe_inside(root, m["to"])
        if not src or not dst:
            res = "拒绝：路径超出项目文件夹"
        elif not src.exists():
            res = "跳过：源文件不存在"
        elif dst.exists():
            res = "跳过：目标已存在，不覆盖"
        elif dry:
            res = "预演：将移动"
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            res = "已移动"
        print("%s  %s -> %s" % (res, m["from"], m["to"]))
        rows.append([now_iso(), m["from"], m["to"], res])
    if rows and not dry:
        new = not log_path.exists()
        with open(log_path, "a", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["时间", "原位置", "新位置", "结果"])
            w.writerows(rows)
        print("操作记录已写入 %s" % log_path)


def main():
    ap = argparse.ArgumentParser(description="项目文件夹扫描器")
    ap.add_argument("root", help="项目根文件夹")
    ap.add_argument("--rules", default=str(Path(__file__).with_name("rules.json")))
    ap.add_argument("--out", default=None, help="输出清单路径，默认写在项目根目录 manifest.json")
    ap.add_argument("--apply", default=None, help="执行已确认的整理指令（JSON）")
    ap.add_argument("--dry-run", action="store_true", help="只预演，不移动")
    a = ap.parse_args()
    root = Path(a.root).expanduser().resolve()
    if not root.is_dir():
        sys.exit("找不到项目文件夹：%s" % root)
    if a.apply:
        apply_moves(root, a.apply, a.dry_run)
        return
    rules = json.load(open(a.rules, encoding="utf-8"))
    mf = scan(root, rules)
    out = Path(a.out) if a.out else root / "manifest.json"
    out.write_text(json.dumps(mf, ensure_ascii=False, indent=2), encoding="utf-8")
    s = mf["summary"]
    print("已生成 %s" % out)
    print("文件 %d 个，缺项 %d 项，签证资料不全 %d 份，未归类 %d 个，整理建议 %d 条" %
          (s["files"], s["missing_total"], s["visa_incomplete"], s["unclassified"], s["suggestions"]))
    for w in mf["warnings"]:
        print("提示：" + w)


if __name__ == "__main__":
    main()
