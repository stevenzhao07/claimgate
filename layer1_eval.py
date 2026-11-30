# -*- coding: utf-8 -*-
"""取值层实测：只给"已解析好的 JSON 对象 + 指针 + aggregate/select/where"，
让外部 AI 写纯内存的取值函数，看它能不能在指针、通配、select、聚合上写对。
"""
import os, sys, json, re, time, urllib.request, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
COR = os.path.join(HERE, "corpus")
SPEC = open(os.path.join(HERE, "SPEC.md"), encoding="utf-8").read()
KEY_FILE = os.environ.get("LLM_KEY_FILE", "llm_key.txt")
API = "https://api.siliconflow.cn/v1/chat/completions"
MODEL = "deepseek-ai/DeepSeek-V3"

PROMPT = """你是第三方实现者。下面是判定器规范（SPEC）。请**只实现取值层**，纯内存、不读文件：
写一个 Python 函数

    resolve(root, pointer, aggregate=None, select=None, where=None)

- `root` 是已经用 JSON 解析好的证据对象（就是规范里"证据文件"的内容）；
- `pointer` 是规范 §2.1 的指针表达式，相对 root；带 `*` 是通配投影；
- 返回 `(状态, 值)`，状态取值：`"ok"`, `"nopointer"`, `"select-miss"`, `"select-ambiguous"`,
  `"pick-missing"`, `"badwhere"`, `"badagg"`, `"noaggdata"`；值为 Python 对象或 None。

只输出一个 ```python 代码块，不要解释。规范如下：

{spec}
"""


def key():
    k = open(KEY_FILE, encoding="utf-8", errors="ignore").read()
    m = re.search(r"sk-[A-Za-z0-9]+", k)
    if not m:
        sys.exit("未找到 key")
    return m.group(0)


def ask(prompt, timeout=120):
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}],
            "temperature": 0, "max_tokens": 2200}
    req = urllib.request.Request(API, data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + key(), "Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    return d["choices"][0]["message"]["content"], round(time.time() - t0, 1)


def load_ref():
    spec = importlib.util.spec_from_file_location("ref", os.path.join(HERE, "claimgate.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def build_vectors(ref):
    idx = json.load(open(os.path.join(COR, "index.json"), encoding="utf-8"))
    out = []
    for case in idx["cases"]:
        d = os.path.join(COR, "cases", case["name"])
        cj = json.load(open(os.path.join(d, "case.json"), encoding="utf-8"))
        for c in cj["claims"]:
            ev = c.get("evidence")
            if not isinstance(ev, dict) or "pointer" not in ev:
                continue
            try:
                _, st, reason, val = ref.judge(c, d)
            except Exception:
                continue
            f = os.path.join(d, ev["file"])
            try:
                root = json.load(open(f, encoding="utf-8"))
            except Exception:
                continue
            # 顶层 where/select 会并入 evidence（规范允许多处写法）
            sel = ev.get("select") or c.get("select")
            whr = ev.get("where") or c.get("where")
            agg = ev.get("aggregate") or c.get("aggregate")
            if c.get("op") == "count_where":      # 规范 O6：count_where 强制按 count 计
                agg = "count"
            # 只保留"确实属于取值层职责"的期望：ok 或取值层自己的失败码。
            # pct_of/delta_pct 需要 of/before/after 二次取值，属上层组合，不入本层。
            RESOLVE_CODES = {"ok", "nopointer", "select-miss", "select-ambiguous", "pick-missing",
                             "badwhere", "badagg", "noaggdata", "nofield", "badselect"}
            if c.get("op") in ("pct_of", "delta_pct"):
                continue
            if val is None and reason not in RESOLVE_CODES:
                continue
            expect = ("ok", val) if val is not None else (reason, None)
            out.append({"case": case["name"], "root": root, "pointer": ev["pointer"],
                        "aggregate": agg, "select": sel, "where": whr,
                        "expect": expect})
    return out


def main():
    ref = load_ref()
    V = build_vectors(ref)
    print(f"取值层向量 {len(V)} 条")
    txt, sec = ask(PROMPT.format(spec=SPEC))
    m = re.search(r"```(?:python)?\n(.+?)```", txt, re.S)
    code = m.group(1) if m else txt
    open(os.path.join(HERE, "third_party/impl_layer1.py"), "w", encoding="utf-8").write(code)

    ns = {}
    exec(code, ns)
    fn = ns.get("resolve")
    ok, fails = 0, []
    if fn is None:
        print("没有 resolve 函数"); return 2
    for v in V:
        try:
            r = fn(v["root"], v["pointer"], v["aggregate"], v["select"], v["where"])
            st, val = r[0], r[1] if len(r) > 1 else None
        except Exception as e:
            fails.append((v["case"], "异常:" + str(e)[:50])); continue
        exp_st, exp_val = v["expect"]
        if st == exp_st and val == exp_val:
            ok += 1
        else:
            fails.append((v["case"], f"{v['pointer']} 期望 {exp_st}/{exp_val} 实得 {st}/{val}"))
    pct = round(ok / len(V) * 100, 1) if V else 0
    print(f"取值层 {ok}/{len(V)} = {pct}%  用时 {sec}s")
    for f in fails[:12]:
        print("   ×", f[0], f[1])
    json.dump({"model": MODEL, "ok": ok, "n": len(V), "pct": pct, "sec": sec,
               "fails": fails}, open(os.path.join(HERE, "layer1_eval.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())

