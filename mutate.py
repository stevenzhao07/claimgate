# -*- coding: utf-8 -*-
"""变异测试：对参考实现做定点篡改，看 77 条语料能否每条都"杀死"变体。
杀不死 = 语料对这一类错误盲区。输出 mutation.json。
用法：python mutate.py            # 跑全部变体
"""
import os, sys, json, shutil, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "claimgate.py")
COR = os.path.join(HERE, "corpus")

MUTS = [
    ("M01 布尔当数字", 'return isinstance(x, (int, float)) and not isinstance(x, bool)',
     'return isinstance(x, (int, float))'),
    ("M02 去掉布尔/数字区分", 'if isinstance(a, bool) != isinstance(b, bool):\n        return False',
     'if False:\n        return False'),
    ("M03 select 默认容差 0.001→0.01", 'tol = tol or 0.001', 'tol = tol or 0.01'),
    ("M04 pct 默认容差 0.002→0.02", 'tol = tol or 0.002', 'tol = tol or 0.02'),
    ("M05 count_where 不计数（强加 sum）", 'ev["aggregate"] = "count"', 'ev["aggregate"] = "sum"'),
    ("M06 pct 行集不当行数", 'if isinstance(part, list):      # 分子是"筛选后的行集"时按行数计，而不是把列表当数\n            part = len(part)',
     'if False:\n            part = len(part)'),
    ("M07 去掉 before-zero 检查", 'if before == 0:\n            return "before-zero", None',
     'if False:\n            return "before-zero", None'),
    ("M08 去掉分母为零检查", 'if not num(part) or not num(total) or total == 0:',
     'if not num(part) or not num(total):'),
    ("M09 放开路径穿越", 'if path is None:', 'if False:'),
    ("M10 不校验 unknown-op", 'if op not in OPS:\n        return cid, "FAIL", "unknown-op", None',
     'if False:\n        return cid, "FAIL", "unknown-op", None'),
    ("M11 不校验缺证据", 'elif not (isinstance(c.get("evidence"), dict) and c["evidence"].get("file")):\n        return cid, "FAIL", "no-evidence", None',
     'elif False:\n        return cid, "FAIL", "no-evidence", None'),
    ("M12 通配空集改成 not-found", 'return (True, []) if wild else (False, None)',
     'return (False, None)'),
    ("M13 不校验 select 多命中", 'if len(hit) > 1:\n            return "select-ambiguous", None',
     'if False:\n            return "select-ambiguous", None'),
    ("M14 不校验 select 不命中", 'if not hit:\n            return "select-miss", None',
     'if False:\n            return "select-miss", None'),
    ("M15 不校验 pick 缺失", 'if not fs:\n                return "pick-missing", None',
     'if False:\n                return "pick-missing", None'),
    ("M16 不校验非法 where 算子", 'if w.get("op") not in WHERE_OPS or "field" not in w:',
     'if "field" not in w:'),
    ("M17 不校验筛字段全缺", 'if not any(isinstance(r, dict) and w["field"] in r for r in val):',
     'if False:'),
    ("M18 gte 严格化（>= 变 >）", '"gte": lambda x: num(x) and x >= t', '"gte": lambda x: num(x) and x > t'),
    ("M18b judge 里 gte 严格化", 'ok = val >= exp if op == "gte" else val <= exp',
     'ok = val > exp if op == "gte" else val <= exp'),
    ("M26 布尔既当数字又不区分", 'return isinstance(x, (int, float)) and not isinstance(x, bool)',
     'return isinstance(x, (int, float))'),
    ("M27 布尔完全等同数字（两处都放开）",
     [('return isinstance(x, (int, float)) and not isinstance(x, bool)', 'return isinstance(x, (int, float))'),
      ('if isinstance(a, bool) != isinstance(b, bool):', 'if False:')],
     None),
    ("M19 SKIP 返回 0（静默失败）", 'return 0 if overall == "PASS" else (1 if overall == "FAIL" else 3)',
     'return 0 if overall != "FAIL" else 1'),
    ("M20 理由码改名（连字符→下划线）", '"eq-mismatch"', '"eq_mismatch"'),
    ("M21 空集求和不报 noaggdata", 'if agg in ("sum", "max", "min", "mean") and not nums:',
     'if False:'),
    ("M22 不校验坏 JSON", 'except Exception:\n        return "badjson", None',
     'except ZeroDivisionError:\n        return "badjson", None'),
    ("M23 不校验 nopointer", 'if not found:\n        return "nopointer", None',
     'if False:\n        return "nopointer", None'),
    ("M24 count_eq 用 >= 比较", 'ok = val == exp\n        return cid, ("PASS" if ok else "FAIL"), f"{op}-{\'ok\' if ok else \'mismatch\'}", val',
     'ok = val >= exp\n        return cid, ("PASS" if ok else "FAIL"), f"{op}-{\'ok\' if ok else \'mismatch\'}", val'),
    ("M25 聚合数越界（空列表 sum 返回 0）", 'if agg in ("sum", "max", "min", "mean") and not nums:\n            return "noaggdata", None',
     'if agg in ("sum", "max", "min", "mean") and not nums:\n            return "ok", 0'),
]


def load_mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def eval_all(mod, path=None):
    """返回不一致的用例名列表（判定或退出码与人工期望不符）。"""
    idx = json.load(open(os.path.join(COR, "index.json"), encoding="utf-8"))
    bad = []
    for case in idx["cases"]:
        d = os.path.join(COR, "cases", case["name"])
        cj = json.load(open(os.path.join(d, "case.json"), encoding="utf-8"))
        exp = {k: tuple(v.split(":", 1)) for k, v in cj["expect"].items()}
        got, has_fail, has_skip = {}, False, False
        try:
            for c in cj["claims"]:
                cid, v, reason, _ = mod.judge(c, d)
                got[cid] = (v, reason)
                has_fail |= v == "FAIL"
                has_skip |= v == "SKIP"
        except Exception:
            bad.append(case["name"] + "(异常)")
            continue
        if got != exp:
            bad.append(case["name"])

    # 退出码核验：桌面一个"只有 SKIP"的用例，CLI 必须返回 3
    if path:
        import subprocess, tempfile, shutil
        d = os.path.join(COR, "cases", "32_delta_before_zero")
        t = tempfile.mkdtemp()
        for f in os.listdir(d):
            shutil.copy(os.path.join(d, f), os.path.join(t, f))
        cj = json.load(open(os.path.join(t, "case.json"), encoding="utf-8"))
        json.dump({"subject": "exit", "claims": cj["claims"]},
                  open(os.path.join(t, "claims.json"), "w", encoding="utf-8"), ensure_ascii=False)
        p = subprocess.run([sys.executable, path, "check", "claims.json", "--seal", "s.json"], cwd=t,
                           capture_output=True, text=True, encoding="utf-8")
        if p.returncode != 3:
            bad.append("退出码未按 3 返回(实测 %d)" % p.returncode)
        shutil.rmtree(t, ignore_errors=True)
    return bad


def main():
    base = eval_all(load_mod(SRC, "cg_base"), SRC)
    if base:
        print("参考实现本身与语料不符：" + ", ".join(base)); return 2
    print(f"基准：{len(json.load(open(os.path.join(COR,'index.json'),encoding='utf-8'))['cases'])} 条全部对上（0 不一致）")

    tmp = os.path.join(HERE, "_mut.py")
    src = open(SRC, encoding="utf-8").read()
    rows = []
    for name, old, new in MUTS:
        if isinstance(old, list):
            pairs = old if (new is None and isinstance(old[0], tuple)) else list(zip(old, new))
            body, ok = src, True
            for o, n in pairs:
                if o not in body:
                    ok = False; break
                body = body.replace(o, n, 1)
            if not ok:
                print(f"  [SKIP] {name}: 源文本未命中，跳过")
                rows.append({"mutant": name, "status": "NOT-APPLIED"})
                continue
        elif old not in src:
            print(f"  [SKIP] {name}: 源文本未命中，跳过")
            rows.append({"mutant": name, "status": "NOT-APPLIED"})
            continue
        else:
            body = src.replace(old, new, 1)
        open(tmp, "w", encoding="utf-8").write(body)
        try:
            mod = load_mod(tmp, "cg_mut")
        except Exception as e:
            print(f"  [KILL] {name}: 变体无法导入（{str(e)[:50]}）")
            rows.append({"mutant": name, "status": "KILLED", "by": "import-error"})
            continue
        bad = eval_all(mod, tmp)
        status = "KILLED" if bad else "SURVIVED"
        rows.append({"mutant": name, "status": status, "by": bad[:6], "n": len(bad)})
        print(f"  [{status:8s}] {name:32s} " + (("被 " + ", ".join(bad[:3]) + f" 等 {len(bad)} 条抓住") if bad else "无任何用例抓住"))

    killed = sum(1 for r in rows if r["status"] == "KILLED")
    applied = sum(1 for r in rows if r["status"] != "NOT-APPLIED")
    score = round(killed / applied * 100, 1) if applied else 0.0
    json.dump({"mutants": len(MUTS), "applied": applied, "killed": killed, "score_pct": score, "rows": rows},
              open(os.path.join(HERE, "mutation.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("-" * 70)
    print(f"变异得分 {killed}/{applied} = {score}%")
    if os.path.exists(tmp):
        os.remove(tmp)
    return 0 if killed == applied else 1


if __name__ == "__main__":
    sys.exit(main())

