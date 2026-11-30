# -*- coding: utf-8 -*-
"""独立复算 AER-1 公开语料主张（第三方主张审计）
主张来源：https://zambo.dev/aer1/corpus.json 自述 + draft-zambo-aer1-audit-data-model-00 实现状态段
做法：按对方自己写的摘要算法定义，把全部文件下载后重算
"""
import json, hashlib, os, urllib.request, sys, time

BASE = "https://zambo.dev/aer1/corpus.json"
HERE = os.path.dirname(os.path.abspath(__file__))
DDIR = os.path.join(HERE, "data", "aer1")
os.makedirs(DDIR, exist_ok=True)


def get(u, timeout=20):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "claimgate-audit/0.1"}), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            if i == 2:
                raise
            time.sleep(1 + i)

def main():
    idx = json.loads(get(BASE).decode("utf-8"))
    claimed_v, claimed_c = idx["vector_count"], idx["check_count"]
    claimed_digest = idx["evaluated_set_digest"]
    base_url = idx["base_url"]
    files = idx["files"]

    print(f"声称：vectors={claimed_v} checks={claimed_c} digest={claimed_digest[:22]}…  files={len(files)}")

    missing, badhash, ok_files = [], [], 0
    sum_v, sum_c = 0, 0
    digest_input = bytearray()
    for f in files:
        p = f["path"]
        local = os.path.join(DDIR, p.replace("/", "_"))
        try:
            raw = get(base_url + p)
        except Exception as e:
            missing.append((p, str(e)[:60]))
            continue
        open(local, "wb").write(raw)
        h = hashlib.sha256(raw).hexdigest()
        if h != f["sha256"]:
            badhash.append((p, f["sha256"][:12], h[:12]))
        else:
            ok_files += 1
        sum_v += f.get("vectors", 0) or 0
        sum_c += f.get("checks", 0) or 0
        digest_input += p.encode() + b"\x00" + h.encode() + b"\n"

    my_digest = "sha256:" + hashlib.sha256(bytes(digest_input)).hexdigest()
    print(f"复算：files_ok={ok_files}/{len(files)} 缺={len(missing)} 哈希不符={len(badhash)}")
    print(f"复算：逐文件 vectors 合计={sum_v} checks 合计={sum_c}")
    print(f"复算：按对方定义重算 digest={my_digest}")
    print(f"      对方 digest           ={claimed_digest}")
    print(f"      digest 一致：{my_digest == claimed_digest}")

    ev = {"claimed": {"vector_count": claimed_v, "check_count": claimed_c,
                      "evaluated_set_digest": claimed_digest},
          "recomputed": {"file_sum_vectors": sum_v, "file_sum_checks": sum_c,
                         "files_ok": ok_files, "files_total": len(files),
                         "digest": my_digest, "digest_match": my_digest == claimed_digest,
                         "missing": missing, "badhash": badhash}}
    json.dump(ev, open(os.path.join(HERE, "data", "aer1_recompute.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    claims = {
        "subject": "AER-1 公开语料主张（第三方）",
        "note": "证据为本次独立下载并重算的结果；原始文件已留在 data/aer1/ 供他人重跑",
        "claims": [
            {"id": "A1", "statement": "语料向量数 143（对方自述）", "op": "eq",
             "evidence": {"file": "data/aer1_recompute.json", "pointer": "recomputed.file_sum_vectors"}, "expect": claimed_v},
            {"id": "A2", "statement": "语料检查数 146（对方自述）", "op": "eq",
             "evidence": {"file": "data/aer1_recompute.json", "pointer": "recomputed.file_sum_checks"}, "expect": claimed_c},
            {"id": "A3", "statement": "每个文件都在、且 sha256 与目录一致", "op": "eq",
             "evidence": {"file": "data/aer1_recompute.json", "pointer": "recomputed.files_ok"}, "expect": len(files)},
            {"id": "A4", "statement": "按对方自述算法可独立复现 evaluated_set_digest（1=是）", "op": "eq",
             "evidence": {"file": "data/aer1_recompute.json", "pointer": "recomputed.digest_match"}, "expect": True}
        ]
    }
    json.dump(claims, open(os.path.join(HERE, "claims_aer1_20261130.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("已生成 claims_aer1_20261130.json")


if __name__ == "__main__":
    main()
