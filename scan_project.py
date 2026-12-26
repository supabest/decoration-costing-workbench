#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
项目文件夹扫描器（装修工程造价工作台配套）

默认只读：扫描项目文件夹，按 rules.json 分类并检查缺项，生成 manifest.json。
只有加 --apply 时才会移动文件，并且只移动「你在工作台里确认过」的那几条。

加 --cards 时额外提取文件关键信息，生成信息卡（zj-card/1），
manifest 升为 zj-manifest/2（= zj-manifest/1 的内容 + cards 数组），
兼容读取 zj-manifest/1。抽取结果一律为 pending_review，需人工核对。

用法：
  python3 scan_project.py "项目文件夹"                         # 扫描，zj-manifest/1
  python3 scan_project.py "项目文件夹" --rules rules.json --out manifest.json
  python3 scan_project.py "项目文件夹" --cards                 # 扫描 + 信息卡，zj-manifest/2
  python3 scan_project.py "项目文件夹" --apply confirmed.json --dry-run   # 预演
  python3 scan_project.py "项目文件夹" --apply confirmed.json             # 真正移动

只用 Python 标准库。装了 openpyxl / python-docx / pdfplumber 时会增强解析，
缺依赖时自动降级（docx/xlsx/csv 仍有标准库读取，PDF 仅记提示），不报错。
"""
import argparse, csv, fnmatch, hashlib, json, os, re, shutil, sys, zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

SCHEMA = "zj-manifest/1"
SCHEMA_V2 = "zj-manifest/2"
CARD_SCHEMA = "zj-card/1"
NAMING = None  # 在 scan() 里按 rules.json 设置
MAX_FILES_PER_CATEGORY = 2000
SNIPPET_MAX = 80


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


# ---------------------------------------------------------------------------
# 信息卡抽取（--cards，zj-manifest/2，附录 A：zj-card/1）
# ---------------------------------------------------------------------------

CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "壹": 1, "二": 2, "贰": 2, "两": 2, "三": 3, "叁": 3,
             "四": 4, "肆": 4, "五": 5, "伍": 5, "六": 6, "陆": 6, "七": 7, "柒": 7,
             "八": 8, "捌": 8, "九": 9, "玖": 9}
CN_UNITS = {"十": 10, "拾": 10, "百": 100, "佰": 100, "千": 1000, "仟": 1000}
CN_BIG = {"万": 10000, "万亿": 10 ** 12, "亿": 10 ** 8}


def cn_money_to_float(s):
    """解析中文大写金额，如 壹佰贰拾伍万元整 -> 1250000.0"""
    s = s.strip().replace("整", "").replace("圆", "元")
    if "元" in s:
        s = s.split("元", 1)[0]
    total, section, num = 0, 0, 0
    for ch in s:
        if ch in CN_DIGITS:
            num = CN_DIGITS[ch]
        elif ch in CN_UNITS:
            section += (num if num else 1) * CN_UNITS[ch]
            num = 0
        elif ch in CN_BIG:
            section = (section + num) * (10000 if ch == "万" else 10 ** 8)
            total += section
            section, num = 0, 0
        else:
            return None
    val = total + section + num
    return float(val) if val > 0 else None


def parse_amount(raw):
    """把匹配到的金额文本转成数值，支持 1,250,000 / 125万元 / 壹佰贰拾伍万元整"""
    if raw is None:
        return None
    s = str(raw).strip()
    wan = "万" in s
    digits = re.search(r"[0-9][0-9,]*(?:\.\d+)?", s)
    if digits:
        try:
            v = float(digits.group(0).replace(",", ""))
            return v * 10000 if wan else v
        except ValueError:
            return None
    return cn_money_to_float(s)


def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def card_id(project_code, rel_path):
    return hashlib.sha1((str(project_code) + str(rel_path)).encode("utf-8")).hexdigest()


def _docx_lines(path):
    """标准库读取 docx 段落文本：[(位置, 文本)]"""
    out = []
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml")
        root = ET.fromstring(xml)
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        idx = 0
        for p in root.iter(ns + "p"):
            text = "".join(t.text or "" for t in p.iter(ns + "t"))
            if text.strip():
                idx += 1
                out.append(("段%d" % idx, text.strip()))
    except Exception:
        return []
    return out


def _xlsx_lines(path):
    """优先 openpyxl，缺依赖时标准库读取共享字符串 + 首个工作表，返回 [(位置, 行文本)]"""
    try:
        import openpyxl  # 可选依赖
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets[:3]:
            for r, row in enumerate(ws.iter_rows(values_only=True), 1):
                cells = [str(c) for c in row if c is not None and str(c).strip()]
                if cells:
                    out.append(("%s!行%d" % (ws.title, r), " ".join(cells)))
        wb.close()
        return out
    except ImportError:
        pass
    except Exception:
        pass  # 降级到标准库读取
    # 标准库降级
    out = []
    try:
        with zipfile.ZipFile(path) as z:
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                sr = ET.fromstring(z.read("xl/sharedStrings.xml"))
                ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
                for si in sr.iter(ns + "si"):
                    shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
            sheets = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            for sh in sheets[:3]:
                ws = ET.fromstring(z.read(sh))
                for r, row in enumerate(ws.iter(ns + "row"), 1):
                    cells = []
                    for c in row.iter(ns + "c"):
                        v = c.find(ns + "v")
                        if v is None or v.text is None:
                            continue
                        if c.get("t") == "s":
                            try:
                                cells.append(shared[int(v.text)])
                            except (ValueError, IndexError):
                                pass
                        else:
                            cells.append(v.text)
                    if cells:
                        out.append(("%s!行%d" % (Path(sh).stem, r), " ".join(cells)))
    except Exception:
        return []
    return out


def _csv_lines(path):
    out = []
    for enc in ("utf-8-sig", "gb18030"):
        try:
            with open(path, encoding=enc, newline="") as fh:
                for r, row in enumerate(csv.reader(fh), 1):
                    cells = [c.strip() for c in row if c and c.strip()]
                    if cells:
                        out.append(("行%d" % r, " ".join(cells)))
            return out
        except UnicodeDecodeError:
            continue
        except Exception:
            return []
    return out


def _pdf_lines(path, warnings, name):
    try:
        import pdfplumber  # 可选依赖
    except ImportError:
        warnings.append("信息卡：%s 是 PDF，未装 pdfplumber，仅按文件名抽取" % name)
        return []
    out = []
    try:
        with pdfplumber.open(path) as pdf:
            for i, page in enumerate(pdf.pages[:30], 1):
                txt = (page.extract_text() or "").strip()
                if txt:
                    out.append(("第%d页" % i, txt))
    except Exception as e:
        warnings.append("信息卡：%s PDF 解析失败（%s）" % (name, str(e)[:40]))
    return out


def read_lines(path, ext, warnings, name):
    if ext == ".docx":
        return _docx_lines(path)
    if ext in (".xlsx", ".xlsm"):
        return _xlsx_lines(path)
    if ext == ".csv":
        return _csv_lines(path)
    if ext == ".pdf":
        return _pdf_lines(path, warnings, name)
    return []  # .doc/.xls/.dwg/图片等无文本，只走文件名规则


def empty_field(spec):
    return {"value": None, "unit": spec.get("unit", ""), "source": "none", "confidence": 0,
            "evidence": {"page": None, "snippet": ""}, "reviewed": False, "note": "未抽取"}


def make_field(value, spec, source, loc, snippet):
    snippet = str(snippet).strip().replace("\n", " ")[:SNIPPET_MAX]
    return {"value": value, "unit": spec.get("unit", ""), "source": source,
            "confidence": float(spec.get("confidence", 0.8)),
            "evidence": {"page": loc, "snippet": snippet}, "reviewed": False}


def extract_field(spec, f, lines, warnings):
    name = f["name"]
    is_num = spec.get("unit") in ("元", "天") or "amount" in spec.get("key", "") or "price" in spec.get("key", "") or "days" in spec.get("key", "")
    if spec.get("from_name"):
        m = re.search(spec["from_name"], Path(name).stem)
        if m:
            val = m.group(1) if m.lastindex else m.group(0)
            return make_field(val, spec, "rule", "文件名", name)
        return empty_field(spec)

    kws = spec.get("keywords") or []
    pat = spec.get("pattern")
    row_amount = spec.get("row_amount")
    for loc, text in lines:
        if kws and not any(k in text for k in kws):
            continue
        if row_amount:
            nums = re.findall(r"[0-9][0-9,]*(?:\.\d+)?", text)
            if nums:
                try:
                    val = max(float(n.replace(",", "")) for n in nums)
                    return make_field(val, spec, "rule", loc, text)
                except ValueError:
                    pass
        elif pat:
            m = re.search(pat, text)
            if m:
                raw = m.group(1) if m.lastindex else m.group(0)
                val = parse_amount(raw) if is_num else raw
                if is_num and val is None:
                    continue
                if is_num and spec.get("unit") == "天" and isinstance(val, float) and val.is_integer():
                    val = int(val)
                if val is not None and val != "":
                    return make_field(val, spec, "rule", loc, text)
    return empty_field(spec)


def match_doc_type(f, types):
    d = top_dir(f["path"])
    for t in types:
        if f["ext"] not in t.get("ext", []):
            continue
        dirs = t.get("dirs", [])
        if d in dirs or any(d == x or d.startswith(x) for x in dirs):
            return t
    return None


def build_cards(root, rules, warnings, old_cards=None):
    """按附录 A 生成信息卡数组；保留已核对状态，内容变化重置并留存旧版本。"""
    ext_cfg = rules.get("extract", {})
    types = ext_cfg.get("types", [])
    version = ext_cfg.get("version", "0.1.0")
    codes = rules.get("project_codes", {})
    project_name = root.name
    pcode = codes.get(project_name, "")
    if not pcode:
        warnings.append("信息卡：项目「%s」未在 rules.json 的 project_codes 里配置短码，id 暂用项目名" % project_name)
        pcode = project_name

    old_by_id = {c.get("id"): c for c in (old_cards or []) if isinstance(c, dict) and c.get("id")}
    cards, history = [], []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not is_ignored(d, rules.get("ignore", []))]
        for fn in sorted(fns):
            if is_ignored(fn, rules.get("ignore", [])):
                continue
            path = Path(dp) / fn
            try:
                info = file_info(root, path)
            except OSError:
                continue
            t = match_doc_type(info, types)
            if not t:
                continue
            try:
                rel = info["path"]
                sha = sha256_file(path)
                cid = card_id(pcode, rel)
                lines = read_lines(path, info["ext"], warnings, info["name"])
                fields = {}
                for spec in t.get("fields", []):
                    fields[spec["key"]] = extract_field(spec, info, lines, warnings)
                card = {"schema": CARD_SCHEMA, "id": cid, "project": pcode,
                        "category": t.get("category", "other"), "doc_type": t.get("doc_type", ""),
                        "file": {"name": info["name"], "rel_path": rel, "size": info["size"],
                                 "mtime": info["mtime"], "sha256": sha,
                                 "storage": "local", "url": None},
                        "fields": fields, "status": "pending_review",
                        "extracted_at": now_iso(), "extractor_version": version}
                old = old_by_id.get(cid)
                if old:
                    old_sha = (old.get("file") or {}).get("sha256", "")
                    if old_sha == sha and old_sha:
                        # 内容未变：沿用人工核对状态与手动修改
                        card["status"] = old.get("status", "pending_review")
                        for k, of in (old.get("fields") or {}).items():
                            if isinstance(of, dict) and of.get("reviewed") and k in fields:
                                fields[k] = of
                    else:
                        # 内容变化：重置为待核对，保留旧版本
                        old_ver = dict(old)
                        old_ver["history_of"] = cid
                        history.append(old_ver)
                cards.append(card)
            except Exception as e:  # 单文件失败不中断扫描
                warnings.append("信息卡：%s 抽取失败（%s）" % (fn, str(e)[:60]))
    return cards, history


def load_old_cards(out_path):
    try:
        old = json.load(open(out_path, encoding="utf-8"))
        if isinstance(old, dict) and old.get("schema") in (SCHEMA, SCHEMA_V2):
            return old.get("cards", [])
    except Exception:
        pass
    return []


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
    ap.add_argument("--cards", action="store_true", help="提取文件关键信息，生成信息卡（zj-manifest/2）")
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
    if a.cards:
        old = load_old_cards(out)
        cards, history = build_cards(root, rules, mf["warnings"], old)
        mf["schema"] = SCHEMA_V2
        mf["cards"] = cards
        if history:
            mf["card_history"] = history
        mf["summary"]["cards"] = len(cards)
        mf["summary"]["pending_review"] = sum(1 for c in cards if c.get("status") == "pending_review")
    out.write_text(json.dumps(mf, ensure_ascii=False, indent=2), encoding="utf-8")
    s = mf["summary"]
    print("已生成 %s（%s）" % (out, mf["schema"]))
    print("文件 %d 个，缺项 %d 项，签证资料不全 %d 份，未归类 %d 个，整理建议 %d 条" %
          (s["files"], s["missing_total"], s["visa_incomplete"], s["unclassified"], s["suggestions"]))
    if a.cards:
        print("信息卡 %d 张，待核对 %d 张" % (s["cards"], s["pending_review"]))
    for w in mf["warnings"]:
        print("提示：" + w)


if __name__ == "__main__":
    main()
