# Assess Log

## 2026-05-31 (v1.18.2)

- **Files scored:** 58
- **AI Readiness:** 6.0 / 8 (Solid)
- **Instructions grade:** A
- **Hotspot transitions:** 0 graduated, 0 regressed, 10 new, 0 persistent
- **Top action:** Escape the bare % in complexity-treemap.py's --test-pressure argparse help so the treemap runs on Python 3.14

[Full report](./assess-report.md)

---
## 2026-06-01 (v1.19.2)

- **Files scored:** 58
- **AI Readiness:** 6.0 / 8 (Solid)
- **Instructions grade:** A
- **Hotspot transitions:** 0 graduated, 1 regressed, 0 new, 9 persistent
- **Top action:** Add a coverage step with a patch-coverage floor, then mutation testing on the deterministic core

[Full report](./assess-report.md)

---
## 2026-06-01 (v1.23.0)

- **Files scored:** 69
- **AI Readiness:** 6.0 / 8 (Advanced / Engineered)
- **Instructions grade:** A
- **Hotspot transitions:** 2 graduated, 1 regressed, 2 new, 7 persistent
- **Top action:** Document the assess_core -> scripts/lib seam (add skills/assess/scripts/lib/README.md) so the hidden-coupling cohesion is owned, not just observed

[Full report](./assess-report.md)

---
## 2026-06-04 (v1.35.0)

- **Files scored:** 72
- **AI Readiness:** 7.0 / 8 (AI-Native)
- **Instructions grade:** A
- **Hotspot transitions:** 2 graduated, 3 regressed, 2 new, 5 persistent
- **Top action:** Extend the co-change seam map (skills/assess/scripts/lib/README.md) to the full scripts <-> scripts/tests <-> skills/assess span so the coupling is owned, not just observed

[Full report](./assess-report.md)

---
## 2026-06-19 (v1.46.2)

- **Files scored:** 92
- **AI Readiness:** 8.0 / 8 (AI-Native (Optimized))
- **Instructions grade:** A
- **Hotspot transitions:** 2 graduated, 5 regressed, 2 new, 3 persistent
- **Top action:** Refactor down assess_core.py (only grows: +1089 net, ~7% deletion) behind its existing tests, then action the stale promissory marker at line 680

[Full report](./assess-report.md)

---
<!-- assess:run_id=20260919114544-b4104782 artifact_schema_version=1.1.0 -->
## 2026-09-19 (v1.87.0, run b4104782)

- **Files scored:** 168
- **AI Readiness:** 5.5 / 8 (Solid)
- **Instructions grade:** A
- **Hotspot transitions:** 2 graduated, 8 regressed, 2 new, 0 persistent
- **Top action:** Request human review of scripts/tests/test_floor_anchor.py against FLOOR.md: tests and code arrived in the same commit

[Full report](./assess-report.md)

---
<!-- chain:a6e1017927b7a96a -->
<!-- assess:run_id=20261007120131-f520a0c5 artifact_schema_version=1.3.0 -->
## 2026-10-07 (v1.92.0, run f520a0c5)

- **Files scored:** 172
- **AI Readiness:** 5.5 / 8 (Solid)
- **Instructions grade:** A
- **Hotspot transitions:** 1 graduated, 7 regressed, 1 new, 2 persistent
- **Top action:** Give each stale suppression in skills/assess/scripts/lib/doc_graph.py a stated reason or remove it

[Full report](./assess-report.md)

---
<!-- chain:91c10d55d1a1e66c -->
<!-- assess:run_id=20261007185833-e950cb1b artifact_schema_version=1.3.0 -->
## 2026-10-07 (v1.92.6, run e950cb1b)

- **Files scored:** 172
- **AI Readiness:** 6.0 / 8 (Solid)
- **Instructions grade:** A
- **Hotspot transitions:** 0 graduated, 7 regressed, 0 new, 3 persistent
- **Top action:** Decide how FLOOR.md clause iii and floor_core_changed agree, then add the clause-derived floor tests (#410)

[Full report](./assess-report.md)

---
<!-- chain:2e10d3785b44fd79 -->
<!-- assess:run_id=20261007204013-4ace52ea artifact_schema_version=1.3.0 -->
## 2026-10-07 (v1.92.7, run 4ace52ea)

- **Files scored:** 176
- **AI Readiness:** 6.0 / 8 (Solid)
- **Instructions grade:** A
- **Hotspot transitions:** 1 graduated, 3 regressed, 0 restructured, 1 new, 6 persistent
- **Top action:** Decide how FLOOR.md clause iii and floor_core_changed agree, then add the clause-derived floor tests (#410)

[Full report](./assess-report.md)

---
<!-- chain:3287cc08dc4b7312 -->
<!-- assess:run_id=20261008085555-417634ee artifact_schema_version=1.3.0 -->
## 2026-10-08 (v1.92.8, run 417634ee)

- **Files scored:** 184
- **AI Readiness:** 7.0 / 8 (AI-Native)
- **Instructions grade:** A
- **Hotspot transitions:** 1 graduated, 1 regressed, 0 restructured, 1 new, 8 persistent
- **Top action:** Decide how FLOOR.md clause iii and floor_core_changed agree, then pin floor_anchor.py behaviour with clause-derived tests (#410; 43% mutant survival)

[Full report](./assess-report.md)

---
<!-- chain:981698290f9d2107 -->
<!-- assess:run_id=20261008133519-d0c68d2e artifact_schema_version=1.3.0 -->
## 2026-10-08 (v1.93.0, run d0c68d2e)

- **Files scored:** 215
- **AI Readiness:** 7.0 / 8 (AI-Native)
- **Instructions grade:** A
- **Hotspot transitions:** 1 graduated, 0 regressed, 0 restructured, 1 new, 9 persistent
- **Top action:** Strengthen scripts/floor_anchor.py tests from FLOOR.md clause text once #410 decides clause iii

[Full report](./assess-report.md)

---
<!-- chain:93a4b7b505a3c8e0 -->
<!-- assess:run_id=20261008155039-de900b5c artifact_schema_version=1.3.0 -->
## 2026-10-08 (v1.94.0, run de900b5c)

- **Files scored:** 219
- **AI Readiness:** 7.5 / 8 (AI-Native)
- **Instructions grade:** A
- **Hotspot transitions:** 0 graduated, 0 regressed, 0 restructured, 0 new, 10 persistent
- **Top action:** Strengthen scripts/floor_anchor.py tests from FLOOR.md clause text once #410 decides clause iii

[Full report](./assess-report.md)

---
<!-- chain:1ffdd05141b67401 -->
<!-- assess:run_id=20261008175925-32cb78d4 artifact_schema_version=1.3.0 -->
## 2026-10-08 (v1.95.0, run 32cb78d4)

- **Files scored:** 224
- **AI Readiness:** 7.5 / 8 (AI-Native)
- **Instructions grade:** A
- **Hotspot transitions:** 0 graduated, 0 regressed, 0 restructured, 0 new, 10 persistent
- **Top action:** Strengthen scripts/floor_anchor.py tests from FLOOR.md clause text once #410 decides clause iii

[Full report](./assess-report.md)

---
<!-- chain:5fc603afefd3a63b -->
<!-- assess:run_id=20261011125246-0d249381 artifact_schema_version=1.4.0 -->
## 2026-10-11 (v1.96.0, run 0d249381)

- **Files scored:** 244
- **AI Readiness:** 7.5 / 8 (AI-Native)
- **Instructions grade:** A
- **Hotspot transitions:** 0 graduated, 0 regressed, 0 restructured, 0 new, 10 persistent
- **Top action:** Strengthen scripts/floor_anchor.py's tests to pin observable behaviour, written from FLOOR.md's clause text, once the #410 decision on clause iii is made

[Full report](./assess-report.md)

---
<!-- chain:08dc3a03e8e5e473 -->
<!-- assess:run_id=20261120130057-2e2af36e artifact_schema_version=1.14.0 -->
## 2026-11-20 (v1.225.0, run 2e2af36e)

- **Files scored:** 326
- **AI Readiness:** 7.5 / 8 (AI-Native)
- **Instructions grade:** A
- **Hotspot transitions:** 4 graduated, 1 regressed, 0 restructured, 4 new, 5 persistent
- **Top action:** Extract the per-file branches of cmd_markers in scripts/floor_check.py (fn ccn 22) into named helpers in the same file, behind characterization tests

[Full report](./assess-report.md)

---
<!-- chain:aa22539638f12da6 -->
<!-- assess:run_id=20261120202111-d1e8fc2e artifact_schema_version=1.18.0 -->
## 2026-11-20 (v2.0.0, run d1e8fc2e)

- **Files scored:** 348
- **AI Readiness:** 7.5 / 8 (AI-Native)
- **Instructions grade:** A
- **Hotspot transitions:** 1 graduated, 2 regressed, 0 restructured, 1 new, 7 persistent
- **Top action:** Request independent review of scripts/floor_anchor.py tests against FLOOR.md / docs/floor-anchor-proof.md (same-commit tests)

[Full report](./assess-report.md)

---
<!-- chain:0629f7131ea63e54 -->
<!-- assess:run_id=20261124070603-7fa74e4a artifact_schema_version=1.43.0 -->
## 2026-11-24 (v3.0.0, run 7fa74e4a)

- Closed since last run: not known (log.md records an earlier run, but its run-context.json is not here)
- Gates gained: not known (log.md records an earlier run, but its run-context.json is not here)
- Gates lost: not known (log.md records an earlier run, but its run-context.json is not here)
- Next blocker: none, every gate is held
- **Files scored:** 1324
- **Readiness:** Step 4 · all gates held
- **Instructions grade:** A
- **Hotspot transitions:** 5 graduated, 3 regressed, 0 restructured, 5 new, 2 persistent
- **Top action:** Give the four # noqa: E402 suppressions in skills/assess/scripts/assess_report.py a recorded reason

[Full report](./assess-report.md)

---
<!-- chain:5d6efc5403769315 -->
<!-- assess:run_id=20261129115739-cca11864 artifact_schema_version=1.44.0 -->
## 2026-11-29 (v4.1.0, run cca11864)

- Closed since last run: 0
- Gates gained: review evidence, linter in CI, boundary map
- Gates lost: none
- **Files scored:** 1065
- **Readiness:** Step 2 · 5 practices fully in place · next: secrets guard
- **Instructions grade:** A
- **Hotspot transitions:** 6 graduated, 1 regressed, 0 restructured, 6 new, 3 persistent
- **Top action:** Add a secrets hook to .pre-commit-config.yaml (gitleaks or detect-secrets), or a secrets scan step to CI.

[Full report](./assess-report.md)

---
<!-- chain:fac7bc8956e72efa -->
