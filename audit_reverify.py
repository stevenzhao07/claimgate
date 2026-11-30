# -*- coding: utf-8 -*-
"""第三方主张审计 #2：reverify（2akouwu）
被审计主张（来源 blog.tobira.ai 2026-09-10 文，公开网页）：
  (1) 2026-09-02 切首个 tag
  (2) 其后 53 小时内发了 15 个 release
  (3) 截至 9-10 有 1,090 stars（时点值，不可回溯，仅记录对照）
做法：拉 GitHub 公开 API 的 releases 全量（含时间戳），生成可复算证据文件。
局限：within_53h 由本脚本按"首个 release 时间 + 53h"计算，属派生字段；
      原始时间戳一并落盘，任何人可据此独立重算。
"""
import json, os, urllib.request, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data")


def gh(path):
    req = urllib.request.Request("https://api.github.com" + path, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "claimgate-audit/0.2"})
    tok = os.environ.get("GH_TOKEN")
    if tok:
        req.add_header("Authorization", "Bearer " + tok)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    repo = gh("/repos/2akouwu/reverify")
    rels = []
    page = 1
    while page <= 3:
        part = gh(f"/repos/2akouwu/reverify/releases?per_page=100&page={page}")
        if not part:
            break
        rels += part
        page += 1

    # 按发布时间升序
    rels = [r for r in rels if r.get("published_at")]
    rels.sort(key=lambda r: r["published_at"])
    first = rels[0]["published_at"] if rels else None
    f_dt = dt.datetime.fromisoformat(first.replace("Z", "+00:00")) if first else None

    rows = []
    for r in rels:
        t = dt.datetime.fromisoformat(r["published_at"].replace("Z", "+00:00"))
        rows.append({
            "tag": r.get("tag_name"),
            "date": r["published_at"][:10],
            "published_at": r["published_at"],
            "within_53h": bool(f_dt and 0 <= (t - f_dt).total_seconds() <= 53 * 3600),
        })

    ev = {"repo": {"full": repo["full_name"], "stars": repo["stargazers_count"],
                   "forks": repo["forks_count"], "created": repo["created_at"][:10],
                   "first_tag_at": first},
          "releases": rows,
          "releases_total": len(rows)}
    json.dump(ev, open(os.path.join(OUT, "reverify_releases.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    n53 = sum(1 for x in rows if x["within_53h"])
    print(f"reverify: stars={ev['repo']['stars']} forks={ev['repo']['forks']} "
          f"releases={len(rows)} 首个={first} 53h内={n53}")
    print(f"首个 tag 日期：{rows[0]['date'] if rows else '-'}")

    claims = {
        "subject": "reverify（第三方）公开主张",
        "note": "来源 https://blog.tobira.ai/agent-claim-verification-evidence-receipts/ ；within_53h 为派生字段，原始时间戳见同文件 releases[*].published_at",
        "claims": [
            {"id": "R1", "statement": "2026-09-02 切首个 tag", "op": "eq",
             "evidence": {"file": "data/reverify_releases.json", "pointer": "releases[0].date"},
             "expect": "2026-09-02"},
            {"id": "R2", "statement": "其后 53 小时内发了 15 个 release", "op": "count_where",
             "evidence": {"file": "data/reverify_releases.json", "pointer": "releases[*]"},
             "where": {"field": "within_53h", "op": "eq", "value": True}, "expect": 15},
            {"id": "R3", "statement": "仓库存在且当前 stars 与 1,090 可比（时点值，仅记录）", "op": "exists",
             "evidence": {"file": "data/reverify_releases.json", "pointer": "repo.stars"}}
        ]
    }
    json.dump(claims, open(os.path.join(HERE, "claims_reverify_20261130.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("已生成 claims_reverify_20261130.json")


if __name__ == "__main__":
    main()
