#!/usr/bin/env python3
"""AI 味静态扫描器：扫 UI 文本与界面代码里的模板腔、免责腔、冗余单位和穿帮残留。

用法:
    python3 audit_ui_slop.py <路径...> [--ext .cs,.json] [--allow allow.txt] [--json]

结果分三类计数，硬命中必须清零：
    硬命中  明确要删的模板腔 / 底层实现外露 / 免责腔
    软命中  语境可能合法的词（如"智能"），需人工判定
    豁免    命中 allow.txt 的行号或短语

退出码：硬命中 > 0 时为 1，便于挂到提交钩子或 CI。
"""
import argparse
import json
import os
import re
import sys

# (分类, 级别, 正则, 建议)
RULES = [
    ("免责腔", "hard", r"仅供参考|请注意|需要注意的是|温馨提示|建议您|我们建议|如有疑问|如需了解|请确保|本功能",
     "删掉解释性尾巴，界面不承担客服职责"),
    ("SaaS 推销腔", "hard", r"立即升级|免费试用|限时|解锁更多|了解更多|了解详情|开始使用|立即体验|点击查看|会员专享|包月|订阅",
     "单机/买断类产品不该出现订阅话术"),
    ("模板废话", "hard", r"一站式|全方位|无缝|极致|海量|赋能|沉浸式|震撼|诚意之作|开启你的|打造属于你",
     "换成具体名词，或直接删除"),
    ("空态硬凑", "hard", r"暂无数据|空空如也|敬请期待|敬请谅解|欢迎使用|数据加载中",
     "空态就该是真的空，别用话术填洞"),
    ("底层单位外露", "hard", r"(?<!\d)0/0(?!\d)|\b0\s*/\s*0\b|N/A|NaN|undefined|null",
     "空值不要渲染成 0/0，直接隐藏或写意图"),
    ("货币底层单位", "hard", r"\d+\s*分(?![钟之])",
     "别把实现层的\"分\"暴露给玩家，换世界内单位"),
    ("破折号剧透", "hard", r"——",
     "界面文案里禁破折号，剧透和解释都搬到别处"),
    ("无意义增量", "hard", r"\+\s*0(?![\.\d])",
     "没有变化的 +0 只制造噪音"),
    ("彩虹控件", "soft", r"滑块.*(蓝|黄|绿|橙|紫)|音量条|粗体加粗强调",
     "同组控件应收束为一种形制"),
    ("图标堆叠", "soft", r"kpi|KPI|数据看板|仪表盘|dashboard",
     "游戏界面套后台管理模板，重点检查"),
    ("占位数字", "soft", r"\b0份\b|\b0块\b|\b0个\b|\b0点\b",
     "零值列表成片出现时，整块隐藏"),
]

DEFAULT_EXT = (".cs", ".ts", ".js", ".json", ".xml", ".html", ".prefab", ".asset", ".lua", ".gd")


def iter_files(paths, exts):
    for p in paths:
        if os.path.isfile(p):
            if p.lower().endswith(exts):
                yield p
        else:
            for root, _dirs, files in os.walk(p):
                if any(seg in root for seg in ("\\obj", "\\bin", "/obj", "/bin", ".git", "node_modules")):
                    continue
                for name in files:
                    if name.lower().endswith(exts):
                        yield os.path.join(root, name)


def load_allow(path):
    if not path or not os.path.isfile(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]


def allowed(line, allow):
    return any(tok in line for tok in allow)


def scan_file(path, allow):
    hits = []
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for no, line in enumerate(f, 1):
            if allowed(line, allow):
                continue
            for cat, level, pattern, advice in RULES:
                m = re.search(pattern, line)
                if m:
                    hits.append({
                        "file": path, "line": no, "col": m.start() + 1,
                        "cat": cat, "level": level, "text": m.group(0),
                        "advice": advice,
                    })
    return hits


def main():
    ap = argparse.ArgumentParser(description="扫 UI 文本与界面代码里的 AI 味残留")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--ext", default=",".join(DEFAULT_EXT), help="逗号分隔的扩展名")
    ap.add_argument("--allow", default="", help="白名单文件，一行一个短语，命中即豁免")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    exts = tuple(e.strip().lower() for e in args.ext.split(",") if e.strip())
    allow = load_allow(args.allow)
    allow_abs = os.path.abspath(args.allow) if args.allow else ""
    files = [f for f in iter_files(args.paths, exts) if os.path.abspath(f) != allow_abs]
    hits = []
    for f in files:
        hits += scan_file(f, allow)

    hard = [h for h in hits if h["level"] == "hard"]
    soft = [h for h in hits if h["level"] == "soft"]

    if args.json:
        print(json.dumps({"files": len(files), "hard": hard, "soft": soft},
                         ensure_ascii=False, indent=2))
    else:
        for h in hard + soft:
            mark = "×" if h["level"] == "hard" else "!"
            print("%s %s:%d:%d  [%s] %r  -> %s"
                  % (mark, h["file"], h["line"], h["col"], h["cat"], h["text"], h["advice"]))
        print("")
        print("扫描文件 %d 个" % len(files))
        print("硬命中 %d / 软命中 %d / 豁免规则 %d 条" % (len(hard), len(soft), len(allow)))
        print("结论: " + ("GO（硬命中清零）" if not hard else "NO-GO（先清硬命中）"))
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
