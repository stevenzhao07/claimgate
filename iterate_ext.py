# -*- coding: utf-8 -*-
"""外部 AI 实现收敛轮：我们当跑道，把失败清单回传，最多 4 轮，直到 45/45 或轮数用尽。
每轮把该轮的代码存 third_party/impl_deepseek_r{n}.py，分数记 third_party_iter.json。
密钥仅内存使用。
"""
import os, sys, json, re, shutil, subprocess, tempfile, requests

HERE = os.path.dirname(os.path.abspath(__file__))
COR = os.path.join(HERE, "corpus")
SPEC = os.path.join(HERE, "SPEC.md")
KEY_FILE = os.environ.get("LLM_KEY_FILE", "llm_key.txt")
OUT_DIR = os.path.join(HERE, "third_party")
API = "https://api.siliconflow.cn/v1/chat/completions"
MODEL = "deepseek-ai/DeepSeek-V3"
MAX_ROUNDS = 4

BASE = """你是独立实现者。只依据下面的规范与公开一致性语料的判定表，写出单文件 Python 3 实现。
硬性要求：单文件、仅标准库、Python 3.10+；命令行 `python impl.py check <claims.json> --seal <out.json>`；
退出码严格按规范 §5；封条按 §6；理由码逐字使用（连字符，不要改成下划线）；证据文件严格 UTF-8；路径限制在证据目录内。
只输出代码，第一行 `#!/usr/bin/env python3`。

规范：
```markdown
{spec}
```
"""


def api(key, prompt, max_tokens=8192):
    r = requests.post(API, headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                      json={"model": MODEL, "temperature": 0.2, "max_tokens": max_tokens,
                            "messages": [{"role": "user", "content": prompt}]}, timeout=300)
    r.raise_for_status()
    txt = r.json()["choices"][0]["message"]["content"].strip()
    txt = re.sub(r"^```[a-zA-Z]*\n", "", txt)
    txt = re.sub(r"\n```$", "", txt)
    return txt


def run_impl(impl, cdir):
    p = subprocess.run([sys.executable, impl, "check", "claims.json", "--seal", "s.json"], cwd=cdir,
                       capture_output=True, text=True, encoding="utf-8")
    seal = os.path.join(cdir, "s.json")
    if not os.path.isfile(seal):
        return {"exit": p.returncode, "v": None, "err": (p.stdout + p.stderr)[-200:]}
    try:
        r = json.load(open(seal, encoding="utf-8"))
        return {"exit": p.returncode, "v": {x["id"]: [x["verdict"], x["reason"]] for x in r["verdicts"]}, "err": ""}
    except Exception as e:
        return {"exit": p.returncode, "v": None, "err": "seal 解析失败：" + str(e)[:100]}


def evaluate(impl):
    idx = json.load(open(os.path.join(COR, "index.json"), encoding="utf-8"))
    rows = []
    for case in idx["cases"]:
        d = tempfile.mkdtemp()
        src = os.path.join(COR, "cases", case["name"])
        for f in os.listdir(src):
            shutil.copy(os.path.join(src, f), os.path.join(d, f))
        cj = json.load(open(os.path.join(d, "case.json"), encoding="utf-8"))
        json.dump({"subject": case["name"], "claims": cj["claims"]},
                  open(os.path.join(d, "claims.json"), "w", encoding="utf-8"), ensure_ascii=False)
        exp = {k: list(v.split(":", 1)) for k, v in cj["expect"].items()}
        ext = run_impl(impl, d)
        ok = ext["v"] == exp
        rows.append({"case": case["name"], "hit": ok, "expect": cj["expect"],
                     "ext": ext["v"], "exit": ext["exit"], "err": ext["err"]})
        shutil.rmtree(d, ignore_errors=True)
    return rows


def feedback(rows):
    lines = []
    for r in rows:
        if r["hit"]:
            continue
        e = r["expect"]["A"]
        got = f"{r['ext']['A'][0]}:{r['ext']['A'][1]}" if r["ext"] and r["ext"].get("A") else \
            ("崩溃：" + (r["err"] or "").strip().splitlines()[-1][:90] if r["err"] else "未判定")
        lines.append(f"- {r['case']}：期望 {e}，你的输出 {got}")
    return "\n".join(lines)


def main():
    key = open(KEY_FILE, encoding="utf-8").read().strip()
    spec = open(SPEC, encoding="utf-8").read()
    os.makedirs(OUT_DIR, exist_ok=True)
    hist = []
    prev = None
    start = 1
    itf = os.path.join(HERE, "third_party_iter.json")
    if os.path.isfile(itf):
        old = json.load(open(itf, encoding="utf-8"))
        hist = old["rounds"]
        if hist and hist[-1]["hit"] < 45:
            start = hist[-1]["round"] + 1
            p = os.path.join(OUT_DIR, f"impl_deepseek_r{hist[-1]['round']}.py")
            prev = open(p, encoding="utf-8").read()
            print(f"续跑：从第 {start} 轮开始（上一轮 {hist[-1]['score_pct']}%）")
    for rnd in range(start, MAX_ROUNDS + 1):
        if rnd == 1:
            prompt = BASE.replace("{spec}", spec) + "\n请给出完整实现代码。"
        else:
            prompt = (BASE.replace("{spec}", spec)
                      + "\n这是你上一轮的实现：\n```python\n" + prev + "\n```\n\n"
                      + "以下是你的实现与公开语料判定表不一致的地方：\n" + hist[-1]["feedback"]
                      + "\n\n请修正后输出**完整**代码（不要片段、不要解释）。")
        code = api(key, prompt)
        path = os.path.join(OUT_DIR, f"impl_deepseek_r{rnd}.py")
        open(path, "w", encoding="utf-8").write(code)
        rows = evaluate(path)
        hit = sum(1 for r in rows if r["hit"])
        crash = sum(1 for r in rows if r["ext"] is None)
        fb = feedback(rows)
        hist.append({"round": rnd, "hit": hit, "score_pct": round(hit / len(rows) * 100, 1),
                     "crash": crash, "misses": [r["case"] for r in rows if not r["hit"]],
                     "feedback": fb, "chars": len(code)})
        print(f"第 {rnd} 轮：命中 {hit}/{len(rows)} = {hist[-1]['score_pct']}%（崩溃 {crash} 条，代码 {len(code)} 字符）")
        json.dump({"model": MODEL, "rounds": hist, "rows_last": rows},
                  open(os.path.join(HERE, "third_party_iter.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        if hit == len(rows):
            print("已收敛：45/45")
            return 0
        prev = code
    print("未收敛，最后一轮未命中：" + ", ".join(hist[-1]["misses"]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
