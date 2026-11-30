# -*- coding: utf-8 -*-
"""多读者实测：同一份 SPEC(v0.5) 交给多个互不相关的模型盲写，各自跑 45 条语料。
目的：分清"规范太难"和"某个模型太弱"。输出 multi_reader.json。
"""
import os, sys, json
import iterate_ext as I

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "third_party")
MODELS = [
    ("Qwen3.8-27B", "Qwen/Qwen3.8-27B"),
    ("GLM-5.3", "zai-org/GLM-5.3"),
    ("Kimi-K2.7-Code", "moonshotai/Kimi-K2.7-Code"),
]


def main():
    key = open(I.KEY_FILE, encoding="utf-8").read().strip()
    spec = open(I.SPEC, encoding="utf-8").read()
    res = []
    for short, mid in MODELS:
        try:
            r = I.requests.post(I.API, headers={"Authorization": "Bearer " + key,
                                                "Content-Type": "application/json"},
                                json={"model": mid, "temperature": 0.2, "max_tokens": 8192,
                                      "messages": [{"role": "user",
                                                    "content": I.BASE.replace("{spec}", spec)
                                                    + "\n请给出完整实现代码。"}]},
                                timeout=300)
            r.raise_for_status()
            code = r.json()["choices"][0]["message"]["content"].strip()
            code = I.re.sub(r"^```[a-zA-Z]*\n", "", code)
            code = I.re.sub(r"\n```$", "", code)
            slug = short.replace(".", "_")
            p = os.path.join(OUT, f"impl_{slug}.py")
            open(p, "w", encoding="utf-8").write(code)
            rows = I.evaluate(p)
            hit = sum(1 for x in rows if x["hit"])
            crash = sum(1 for x in rows if x["ext"] is None)
            print(f"{short:16s} {hit}/45 = {round(hit/45*100,1)}%  崩溃 {crash}  {len(code)} 字符")
            res.append({"model": mid, "short": short, "hit": hit, "score_pct": round(hit / 45 * 100, 1),
                        "crash": crash, "chars": len(code),
                        "misses": [x["case"] for x in rows if not x["hit"]],
                        "rows": rows})
        except Exception as e:
            print(f"{short:16s} 失败：{str(e)[:120]}")
            res.append({"model": mid, "short": short, "error": str(e)[:200]})
        json.dump(res, open(os.path.join(HERE, "multi_reader.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
