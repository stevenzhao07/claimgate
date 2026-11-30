# -*- coding: utf-8 -*-
"""分层可实现性实测：把 claimgate 拆成"取值层"和"判定层"，
分别让外部 AI（硅基流动 DeepSeek-V3）只凭 SPEC 写，再用语料里的真实向量打分。

产出 layer_eval.json：每层、每算子的通过率。
用法：python layer_eval.py            # 全跑（11 判定层 + 1 取值层）
"""
import os, sys, json, re, time, urllib.request, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
COR = os.path.join(HERE, "corpus")
SPEC = open(os.path.join(HERE, "SPEC.md"), encoding="utf-8").read()
KEY_FILE = os.environ.get("LLM_KEY_FILE", "llm_key.txt")
API = "https://api.siliconflow.cn/v1/chat/completions"
MODEL = "deepseek-ai/DeepSeek-V3"

OPS = ["eq", "exists", "gte", "lte", "approx_rel", "sum_eq", "count_eq",
       "count_where", "select", "pct_of", "delta_pct"]


def key():
    k = open(KEY_FILE, encoding="utf-8", errors="ignore").read().strip()
    m = re.search(r"sk-[A-Za-z0-9]+", k)
    if not m:
        sys.exit("未找到 key")
    return m.group(0)


def ask(prompt, timeout=90):
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}],
            "temperature": 0, "max_tokens": 1600}
    req = urllib.request.Request(API, data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + key(), "Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    return d["choices"][0]["message"]["content"], round(time.time() - t0, 1)


# ---------- 用参考实现从语料里抽真实向量 ----------
def load_ref():
    spec = importlib.util.spec_from_file_location("ref", os.path.join(HERE, "claimgate.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def vectors(ref):
    """按算子收集 (val, expect, tol, 参考判定, 参考理由码)。"""
    idx = json.load(open(os.path.join(COR, "index.json"), encoding="utf-8"))
    out = {}
    for case in idx["cases"]:
        d = os.path.join(COR, "cases", case["name"])
        cj = json.load(open(os.path.join(d, "case.json"), encoding="utf-8"))
        for c in cj["claims"]:
            op = c.get("op")
            try:
                cid, st, reason, val = ref.judge(c, d)
            except Exception:
                continue
            if val is None and st != "SKIP":
                continue
            if val is None:
                continue
            exp = c.get("expect")
            tol = c.get("tol")
            out.setdefault(op, []).append({"val": val, "expect": exp, "tol": tol,
                                           "status": st, "reason": reason, "case": case["name"]})
    return {k: v for k, v in out.items() if v}


LAYER1_PROMPT = """你是第三方实现者。下面是一份判定器规范（SPEC）。请**只实现取值层**：
写一个 Python 函数 `resolve(evidence_dict, pointer, aggregate=None, select=None, where=None, base_dir=".")`
——不读文件（evidence_dict 就是已解析好的 JSON 对象，base_dir 固定为 "."），返回 (状态, 值)，
状态只能是 "ok" / "nopointer" / "badjson" / "traversal" / "select-miss" / "select-ambiguous" /
"pick-missing" / "badwhere" / "badagg" / "noaggdata" 之一，值为 Python 对象或 None。

只输出一个 ```python 代码块，不要解释。规范如下：

{spec}
"""

LAYER2_PROMPT = """你是第三方实现者。下面是判定器规范（SPEC）。请**只实现判定层**：
已知取值层已经把证据取成 val（可能为 None，此时上游已给出"原因码"），
写一个 Python 函数 `verdict(op, val, expect, tol=None)` 返回 (状态, 理由码)：
状态是 "PASS"/"FAIL"/"SKIP"，理由码用规范里规定的字符串（如 eq-match、gte-violated、within-tol、sum_eq-ok、noaggdata...）。

只输出一个 ```python 代码块，不要解释。规范如下：

{spec}
"""


def extract_code(txt):
    m = re.search(r"```(?:python)?\n(.+?)```", txt, re.S)
    return m.group(1) if m else txt


def run_layer2(name, code, vecs):
    ns = {}
    exec(code, ns)
    fn = ns.get("verdict")
    if fn is None:
        return {"ok": 0, "n": len(vecs), "err": "没有 verdict 函数"}
    ok, fails = 0, []
    for v in vecs:
        try:
            r = fn(name, v["val"], v["expect"], v["tol"])
            st, reason = (r[0], r[1]) if isinstance(r, (tuple, list)) else (r, None)
        except Exception as e:
            fails.append((v["case"], "异常:" + str(e)[:40])); continue
        if st == v["status"] and reason == v["reason"]:
            ok += 1
        else:
            fails.append((v["case"], f"期望 {v['status']}/{v['reason']} 实得 {st}/{reason}"))
    return {"ok": ok, "n": len(vecs), "fails": fails}


def main():
    ref = load_ref()
    V = vectors(ref)
    res = {"model": MODEL, "layer2": {}, "layer1": None}
    print("向量统计：" + ", ".join(f"{k}={len(v)}" for k, v in V.items()))

    for op in OPS:
        vecs = V.get(op, [])
        if not vecs:
            continue
        try:
            txt, sec = ask(LAYER2_PROMPT.format(spec=SPEC) + f"\n本次只实现 `{op}` 算子。")
            r = run_layer2(op, extract_code(txt), vecs)
            r["sec"] = sec
        except Exception as e:
            r = {"ok": 0, "n": len(vecs), "err": str(e)[:80]}
        res["layer2"][op] = r
        print(f"  判定层 {op:12s} {r.get('ok')}/{r.get('n')}  {'ERR:'+r['err'] if r.get('err') else ''}")
        sys.stdout.flush()

    tot_ok = sum(r.get("ok", 0) for r in res["layer2"].values())
    tot_n = sum(r.get("n", 0) for r in res["layer2"].values())
    res["layer2_total"] = [tot_ok, tot_n]
    print(f"判定层合计 {tot_ok}/{tot_n} = {round(tot_ok/tot_n*100,1) if tot_n else 0}%")

    json.dump(res, open(os.path.join(HERE, "layer_eval.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("已写 layer_eval.json")


if __name__ == "__main__":
    main()
