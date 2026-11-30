# -*- coding: utf-8 -*-
"""语料自校验 + 生成自审主张
1) 从 corpus/cases/ 重算文件清单与 digest，与 index.json 比对
2) 生成 claims_corpus_20261130.json，交给 claimgate 再判一次（工具审自己的语料）
"""
import os, json, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
COR = os.path.join(HERE, "corpus")


def main():
    idx = json.load(open(os.path.join(COR, "index.json"), encoding="utf-8"))
    files_idx = []
    for name in sorted(os.listdir(os.path.join(COR, "cases"))):
        d = os.path.join(COR, "cases", name)
        for f in sorted(os.listdir(d)):
            rel = f"{name}/{f}"
            files_idx.append({"path": rel,
                              "sha256": hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest()})

    buf = bytearray()
    for it in sorted(files_idx, key=lambda z: z["path"].encode()):
        buf += it["path"].encode() + b"\x00" + it["sha256"].encode() + b"\n"
    digest = "sha256:" + hashlib.sha256(bytes(buf)).hexdigest()

    file_count_match = len(files_idx) == idx["file_count"]
    case_count_match = len(os.listdir(os.path.join(COR, "cases"))) == idx["case_count"]
    digest_match = digest == idx["corpus_digest"]
    # 逐文件哈希是否与索引一致
    listed = {it["path"]: it["sha256"] for it in idx["files"]}
    per_file_ok = all(listed.get(it["path"]) == it["sha256"] for it in files_idx) and len(listed) == len(files_idx)

    ev = {"recomputed": {"file_count": len(files_idx), "case_count": len(os.listdir(os.path.join(COR, "cases"))),
                         "corpus_digest": digest},
          "checks": {"file_count_match": file_count_match, "case_count_match": case_count_match,
                     "digest_match": digest_match, "per_file_sha256_match": per_file_ok},
          "declared": {"file_count": idx["file_count"], "case_count": idx["case_count"],
                       "corpus_digest": idx["corpus_digest"]}}
    json.dump(ev, open(os.path.join(COR, "verify_recompute.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"复算：用例 {ev['recomputed']['case_count']} / 文件 {ev['recomputed']['file_count']}")
    print(f"digest 一致：{digest_match}")
    print(f"逐文件哈希一致：{per_file_ok}")

    claims = {"subject": "claimgate 公开语料自身主张", "claims": [
        {"id": "K1", "statement": f"语料用例数 {idx['case_count']}", "op": "eq",
         "evidence": {"file": "corpus/verify_recompute.json", "pointer": "recomputed.case_count"},
         "expect": idx["case_count"]},
        {"id": "K2", "statement": f"语料文件数 {idx['file_count']}", "op": "eq",
         "evidence": {"file": "corpus/verify_recompute.json", "pointer": "recomputed.file_count"},
         "expect": idx["file_count"]},
        {"id": "K3", "statement": "逐文件 sha256 与索引一致", "op": "eq",
         "evidence": {"file": "corpus/verify_recompute.json", "pointer": "checks.per_file_sha256_match"}, "expect": True},
        {"id": "K4", "statement": "按索引自述算法可复现 corpus_digest", "op": "eq",
         "evidence": {"file": "corpus/verify_recompute.json", "pointer": "checks.digest_match"}, "expect": True},
    ]}
    json.dump(claims, open(os.path.join(HERE, "claims_corpus_20261130.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("已生成 claims_corpus_20261130.json")
    return 0 if (file_count_match and case_count_match and digest_match and per_file_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
