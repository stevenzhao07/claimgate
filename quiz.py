# -*- coding: utf-8 -*-
"""规范可读性测验（不写代码）：只把 SPEC 与 12 道判定题给模型，要求输出 "case: VERDICT:reason"。
这样能把"规范读不懂"与"写不完整个程序"分开。输出 quiz.json。
"""
import os, sys, json, re, requests

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, "SPEC.md")
KEY_FILE = os.environ.get("LLM_KEY_FILE", "llm_key.txt")
API = "https://api.siliconflow.cn/v1/chat/completions"

EV = {"repos": [{"full": "a", "clones_14d": 10}, {"full": "b", "clones_14d": 20}],
      "flag": True, "empty": [], "n": 7, "s": "7"}
CASES = [
    ("C01", {"op": "sum_eq", "evidence": {"file": "ev.json", "pointer": "repos[*].clones_14d",
                                          "aggregate": "sum"}, "expect": 30}, "PASS", "sum_eq-ok"),
    ("C02", {"op": "count_where", "evidence": {"file": "ev.json", "pointer": "repos[*]"},
             "where": {"field": "clones_14d", "op": "gte", "value": 20}, "expect": 1},
     "PASS", "count_where-ok"),
    ("C03", {"op": "select", "evidence": {"file": "ev.json", "pointer": "repos[*]"},
             "select": {"field": "full", "value": "a", "pick": "clones_14d"}, "expect": 10},
     "PASS", "within-tol"),
    ("C04", {"op": "select", "evidence": {"file": "ev.json", "pointer": "repos[*]"},
             "select": {"field": "full", "value": "zz", "pick": "clones_14d"}, "expect": 10},
     "SKIP", "select-miss"),
    ("C05", {"op": "pct_of", "evidence": {"file": "ev.json", "pointer": "repos[*]",
                                          "where": {"field": "full", "op": "eq", "value": "a"}},
             "of": {"file": "ev.json", "pointer": "repos[*]", "aggregate": "count"}, "expect": 50},
     "PASS", "within-tol"),
    ("C06", {"op": "eq", "evidence": {"file": "ev.json", "pointer": "flag"}, "expect": 1},
     "FAIL", "eq-mismatch"),
    ("C07", {"op": "count_where", "evidence": {"file": "ev.json", "pointer": "repos[*]"},
             "where": {"field": "full", "op": "contains", "value": "a"}, "expect": 1},
     "SKIP", "badwhere"),
    ("C08", {"op": "sum_eq", "evidence": {"file": "ev.json", "pointer": "empty[*]", "aggregate": "sum"},
             "expect": 0}, "SKIP", "noaggdata"),
    ("C09", {"op": "delta_pct", "evidence": {"file": "ev.json", "pointer": "n"},
             "before": {"file": "ev.json", "pointer": "n"}, "after": {"file": "ev.json", "pointer": "n"},
             "expect": 0}, "SKIP", "before-zero"),
    ("C10", {"op": "eq", "evidence": {"file": "ev.json", "pointer": "n"}, "expect": "7"},
     "FAIL", "eq-mismatch"),
    ("C11", {"op": "eq", "evidence": {"file": "../x.json", "pointer": "n"}, "expect": 7},
     "SKIP", "traversal"),
    ("C12", {"op": "exists", "evidence": {"file": "ev.json", "pointer": "nope"}, "expect": True},
     "SKIP", "nopointer"),
]

MODELS = ["deepseek-ai/DeepSeek-V3", "deepseek-ai/DeepSeek-V3.2", "Qwen/Qwen3.8-27B", "zai-org/GLM-5.3",
          "moonshotai/Kimi-K2.7-Code"]

PROMPT = """下面是 claimgate 规范与一份证据文件。请对 12 条主张逐条给出判定。
证据文件 ev.json 内容：{ev}
主张列表：{claims}

只输出 12 行，每行格式严格为 `编号 判定 理由码`，例如 `C01 PASS sum_eq-ok`。不要解释、不要表头。

规范：
```markdown
{spec}
```
"""


def main():
    key = open(KEY_FILE, encoding="utf-8").read().strip()
    spec = open(SPEC, encoding="utf-8").read()
    prompt = (PROMPT.replace("{ev}", json.dumps(EV, ensure_ascii=False))
              .replace("{claims}", json.dumps([{"id": n, **c} for n, c, _, _ in CASES], ensure_ascii=False))
              .replace("{spec}", spec))
    out = []
    for mid in MODELS:
        try:
            r = requests.post(API, headers={"Authorization": "Bearer " + key,
                                            "Content-Type": "application/json"},
                              json={"model": mid, "temperature": 0, "max_tokens": 600,
                                    "messages": [{"role": "user", "content": prompt}]}, timeout=180)
            r.raise_for_status()
            txt = r.json()["choices"][0]["message"]["content"]
            got = {}
            for line in txt.splitlines():
                m = re.match(r"\s*(C\d\d)\s*[:：]?\s*(PASS|FAIL|SKIP)\s*[:：]?\s*([a-z_\-]+)", line)
                if m:
                    got[m.group(1)] = [m.group(2), m.group(3)]
            hit = sum(1 for n, _, v, rs in CASES if got.get(n) == [v, rs])
            print(f"{mid:32s} {hit}/12")
            out.append({"model": mid, "hit": hit, "score_pct": round(hit / 12 * 100, 1), "got": got,
                        "raw_tail": txt[-400:]})
        except Exception as e:
            print(f"{mid:32s} 失败：{str(e)[:100]}")
            out.append({"model": mid, "error": str(e)[:200]})
        json.dump(out, open(os.path.join(HERE, "quiz.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
