# claimgate

A **claim checker**: you write a claim in a small JSON file, point it at evidence (a JSON file you already publish), and claimgate **recomputes the number from that evidence** and seals the verdict.

Nothing asks you to trust the author. Anyone can re-run it and get the same answer, because a check is a deterministic function of two inputs: your claims file and your evidence files.

```bash
python claimgate.py check claims.json --seal receipt.json
```

Exit codes: `0` all PASS · `1` some FAIL · `3` some SKIP.
**SKIP is never treated as PASS.** A SKIP means the evidence side could not produce a value; the claim is unverified, and we say so instead of guessing.

中文说明见 [README.zh-CN.md](README.zh-CN.md)。

## Honest positioning

This is **not** the only project in this space, and not the first:

- [reverify](https://github.com/2akouwu/reverify) — deterministic claim verification with evidence receipts.
- IETF **AER-1** (`draft-zambo-aer1`) — audit/evidence data model, a much larger vector set (143 vectors / 146 checks), and three independent third-party implementations.
- Deterministic claim-to-evidence checkers in the literature (arXiv 2610.38691; FactReview, arXiv 2604.04074).

What is different here is narrow and testable: a **public corpus with hand-written expectations**, an **independent second implementation** (Node, zero-dependency) that must agree case by case, a **recomputable corpus digest**, and a **sealed receipt** per run.

Where we are behind, plainly: AER-1 has more vectors and real third-party implementations. We have **zero** unrelated third parties running this kit today. Star counts are not evidence of capability.

## What the numbers mean

- **82/82 parity** — Python and Node agree with each other *and* with the hand-written expectation on every case. Agreement between two implementations alone proves nothing: both can carry the same bug, and that happened twice here (cases `47_wildcard_nokey`, `67_approx_beyond`).
- **27/28 mutation score** — the reference implementation is deliberately broken 28 ways to check the corpus notices. 27 are caught; the survivor is an equivalent mutant (a redundant boolean guard that changes no observable verdict). A high score means the corpus has teeth, not that the spec is easy.
- **11/11 spec examples** — every example printed in `SPEC.md` is executed against the reference implementation, so the spec cannot quietly drift from the code.

## Contents

| | |
|---|---|
| `SPEC.md` | normative spec: pointer grammar, 8-step value pipeline, 11 operators, 41 reason codes, exit-code sealing; plus pseudo-code and a 10-item self-check list for third-party implementors |
| `claimgate.py` | reference implementation (Python 3.13, no dependencies) |
| `claimgate-node/claimgate.js` | second implementation (Node 22, no dependencies, strict UTF-8 round-trip) |
| `corpus/` | 82 cases / 182 files, every `expect` hand-written; `index.json` carries per-file SHA-256 and `corpus_digest` |
| `verify_all.py` | one command, 10 gates, compared against expected readings |
| `SETUP.md` | what a stranger needs first: three commands, exact numbers to expect |

## Verify it yourself

```bash
unzip claimgate-*.zip && cd claimgate
python verify_all.py      # ~75 s; needs Python 3.13 and Node 22
```

Expected on a clean copy:

```
01 selftest                            30/30
02 parity (hand-written / py / node)   82/82
03 corpus digest recompute             digest consistent: True / per-file hashes: True
04 corpus self-audit seal              PASS 4
05 coverage                            operators 11/11 ; reason codes 41/41
06 spec coverage                       missing 0
07 spec examples                       11/11
08 differential fuzz                   862 cases, 0 divergence
09 attack surface                      15 checks, 0 critical, 0 divergence
10 mutation testing                    27/28 = 96.4%
corpus digest                          sha256:9183ff3a306056b6…
```

If a number differs, your copy or environment is off — it is not "close enough".

## Limits — read before citing us

- **No unrelated third party has ever run this kit.** External model experiments (blind implementation, layered implementation, judgement quizzes) were run by the author; they are capability probes, not third-party verification.
- **Signing and subject binding: absent.** Receipts carry digests and verdicts, not signatures. Do not use them as proof of authorship.
- **Linux/macOS: not yet tested.** Windows only, today.
- **Corpus is authored by us.** 82 cases cover situations we thought of; none came from outside submissions.
- **Scale:** 82 cases, behind AER-1's 143 vectors.

## Contributing a case

1. Add `corpus/cases/<name>/` with `case.json` (`claims` + hand-written `expect`) and evidence files.
2. `python build_corpus.py`, then `python parity_gate.py`.
3. If the three layers disagree, **decide who is right first** — expectation, implementation, or spec — and fix that side. Never edit an expectation just to get green. Two corpus cases exist because of exactly this (`67` had a wrong expectation; `47` was a spec gap).

## License

MIT — see [LICENSE](LICENSE).
