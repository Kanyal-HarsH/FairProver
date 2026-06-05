<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0f2027,50:203a43,100:2c5364&height=200&section=header&text=FairProver&fontSize=58&fontColor=ffffff&animation=fadeIn&fontAlignY=38&desc=LLM-guided%20theorem%20proving%20for%20Isabelle/HOL,%20verification-gated%20end%20to%20end&descAlignY=60" width="100%"/>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%20--%203.12-blue?style=flat-square" alt="Python"/>
  <img src="https://img.shields.io/badge/Isabelle-2025-purple?style=flat-square" alt="Isabelle"/>
  <img src="https://img.shields.io/badge/LLM%20backend-Gemini%20CLI-orange?style=flat-square" alt="Backend"/>
  <img src="https://img.shields.io/badge/license-MIT-green?style=flat-square" alt="License"/>
</p>

FairProver is a theorem-proving system that lets a large language model propose proof steps for Isabelle/HOL while Isabelle itself decides what survives. Nothing the model writes is ever trusted: every candidate tactic is executed, and every text insertion into a proof script is gated by re-verification of the whole script. The project takes the `llm-isabelle` baseline (commit `01540b6`), repairs the two planner features that ship broken, activates the two machine-learning components that ship untrained, and measures the result against the unchanged baseline on four datasets across six difficulty tiers.

[Architecture](#architecture) · [What the baseline lacked](#what-the-baseline-lacked) · [Results](#measured-results) · [Install](#install) · [Usage](#usage)

---

## Architecture

<p align="center">
  <img src="figures/architecture.png" alt="FairProver architecture" width="85%"/>
</p>

Two engines share one trust model. The stepwise prover runs beam search over tactic sequences; per depth, the LLM proposes steps, Sledgehammer contributes finishers, Nitpick and Quickcheck refute false intermediate goals, a trained reranker orders the candidates, and the Isabelle server executes each survivor. The planner works at the level of whole Isar proofs:

```mermaid
flowchart LR
    A[Goal] --> B["Outline generation<br/>(k diverse Isar sketches)"]
    B --> C["Head normalisation<br/>(iffI / impI pre-pass)"]
    C --> D{"Fill: earliest<br/>sorry hole"}
    D -->|in-situ sweep| E["8 finishers tried<br/>inside live context"]
    D -->|sweep fails| F["Stepwise prover<br/>on extracted subgoal"]
    E --> G{Full-script<br/>verification}
    F --> G
    G -->|fails| H["CEGIS repair<br/>stage 1 → 2 → 3"]
    H --> D
    G -->|no sorry, no error| I[Verified proof]

    style I fill:#1a7a3a,color:#fff
    style G fill:#203a43,color:#fff
```

A proof counts as done only when `_verify_full_proof` accepts the complete script with no `sorry` and no error. Repair prompts carry the Isabelle error text and any Nitpick or Quickcheck counterexamples, and escalate from the enclosing have/show block to the case branch to whole-proof regeneration.

## What the baseline lacked

The baseline ships the beam-search prover, the oracle integrations, the repair engine, and 29,119 logged proof attempts, all code-complete. It also ships a planner that crashed before doing any work on 6 of 8 development goals. This project made nine changes; everything else is untouched.

| # | Change | Root cause it fixes |
|---|--------|---------------------|
| 1 | Planner generation rerouted to the CLI backend | A legacy HTTP path capped output tokens at a tactic-sized constant, truncating outlines mid-lemma and crashing the parser |
| 2 | Multi-line lemma parsing (`planner/goals.py`) | The parser demanded the lemma keyword and both quotes on one physical line; generated outlines wrap |
| 3 | In-situ finisher sweep in Fill | State extraction strips chained facts, so a detached prover call can receive an unprovable formula; replacing `sorry` in place keeps `using` facts visible |
| 4 | Per-hole budget floor (default 45 s) | Even splitting left 5 to 16 s per hole, below one LLM round trip |
| 5 | Structural head normalisation | LLMs open biconditionals with a bare `proof -` that Isabelle cannot refine; a bracket-depth scan rewrites the head to `proof (rule iffI)` or `proof (intro impI)` |
| 6 | Apply-chain closure in Fill | Apply-only fragments under a have/show head need `done` or a `by` form before insertion |
| 7 | Reranker trained and activated | The shipped XGBoost trainer had never been run; trained on the committed 29,119-row logs, it now returns input-dependent scores |
| 8 | Premise relevance gate | Ungated TF-IDF retrieval injected weak facts and cost two easy-tier solves; the gate drops low-scoring items |
| 9 | Harness corrections | Windows-safe result-file names, configurable bench session, per-process server names so parallel benches do not collide |

Baseline measurements stay honest by construction: baseline cells pass `--reranker off` explicitly, and the premise gate is inert whenever premise selection is disabled.

## Measured results

Baseline pass@1 across the six tiers forms a clean difficulty ladder: 100 / 75 / 50 / 25 / 2.5 / 0 percent. Against that ladder:

| Component | Effect (paired on identical goals) |
|-----------|-----------------------------------|
| Trained reranker | Solves 5 of 15 hard-tier goals the baseline failed, on a 60 s budget against the baseline's failed 200 s attempts; easy tier unchanged at 20/20 with fewer Isabelle calls on 12 goals |
| Premise gate | Ungated injection drops the easy tier from 20/20 to 18/20; the gate restores 20/20 |
| Planner fixes | Shipped planner: 0 of 8 goals, 0 holes converted. Completed planner: 4 of 8 development goals, 2 of 10 unseen goals, fully verified |

<details>
<summary>Full baseline table and reading notes</summary>

Baseline configuration: reranker off, premises off, Sledgehammer on, beam 3, depth 8, 200 s per goal.

| Tier | pass@1 | Median time | Median Isabelle calls (solved) |
|------|--------|-------------|-------------------------------|
| Synthetic easy (20) | 100 % | 41.9 s | 40 |
| Synthetic mid (20) | 75 % | 41.5 s | 44 |
| HOL library (20) | 50 % (lower bound; 120 s, concurrent load) | – | – |
| Synthetic hard (20) | 25 % | 285.1 s | 57 |
| miniF2F (40) | 2.5 % | 255.6 s | 113 |
| PutnamBench (10, 60 s screen) | 0 % | – | – |

Every baseline success closes at depth 1, almost always by a Sledgehammer suggestion; the beam never converted a goal past its first move at these settings. The reranker's benefit tracks its training distribution (library-style list and relation lemmas) and does not transfer to miniF2F. Planner cost is 129 to 255 s median per goal against roughly 40 s for the prover alone on easy goals: stronger where outline structure permits, strictly slower. `datasets/results/withdrawn/` holds 24 retracted result files from runs whose shard inputs were corrupted by an encoding defect; the affected suites were re-measured and must not be cited as evidence.

</details>

## Install

Prerequisites: Isabelle2025 on `PATH`, Python 3.10 to 3.12 (3.13 breaks some PyTorch wheels), and the AFP registered as an Isabelle component if you want the miniF2F session.

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
pip install isabelle-client==0.6.0   # later versions change the session_start API
```

The runtime backend is Gemini through the official CLI. Authenticate it once, then point the system at the binary if it is not on `PATH`:

```bash
gemini setup
set GEMINI_CLI_BIN=C:\path\to\gemini   # only if needed
```

Build the dataset session heaps once:

```bash
isabelle build -b -d datasets/mini_f2f -d datasets/putnambench MiniF2F_Base PutnamBench_Base
```

## Usage

Single-goal smoke test:

```bash
python -m prover.cli --goal "rev (rev xs) = xs" --timeout 300 --model gemini:gemini-3-flash-preview
```

The 30 s default timeout of the single-goal CLI is below one LLM round trip; budget 200 s or more for real runs. Benchmark a tier (set `PYTHONHASHSEED=0` for reproducibility):

```bash
python -m prover.experiments bench --file datasets/samples/b0_easy20.txt \
  --reranker off --sledge --timeout 200 --seed 0 --model gemini:gemini-3-flash-preview
```

Train the reranker from the committed logs, then benchmark with it on:

```bash
python -m prover.train_reranker --algo xgb-classifier --target bandit \
  --attempts logs/attempts.log-hol-all.jsonl --runs logs/runs.log-hol-all.jsonl
python -m prover.experiments bench --file datasets/samples/b0_easy20.txt \
  --reranker on --sledge --timeout 200 --seed 0 --model gemini:gemini-3-flash-preview
```

Run the planner:

```bash
python -m planner.experiments bench --file datasets/samples/planner_fresh10.txt \
  --timeout 240 --verify --seed 0 --model gemini:gemini-3-flash-preview
```

Result CSVs land in `datasets/results/` and `datasets/planner_results/`; `make_tables.py` regenerates the summary tables and `scripts/gen_pergoal_table.py` the per-goal table. The configuration surface is environment-driven, with defaults in parentheses: `GEMINI_CLI_BIN` (`gemini`), `ISABELLE_SESSION` / `ISABELLE_LOGIC` (HOL) plus `ISABELLE_DIRS` for sessions outside the distribution, `FILL_MIN_HOLE_BUDGET_S` (45), `FILL_INSITU_FINISHERS` (the eight-method sweep list), and the premise-gate thresholds `PREMISES_MIN_TOP_SCORE` (0.20) / `PREMISES_MIN_ITEM_SCORE` (0.10).

## Project structure

```
FairProver/
│
├── 📂 prover/          # Stepwise prover: beam search, LLM dispatch, oracles, reranker, premises
├── 📂 planner/         # Isar planner: outline generation, Fill loop, CEGIS repair, verification
├── 📂 baselines/       # Sledgehammer-only reference runner
├── 📂 datasets/        # miniF2F, PutnamBench, mined + synthetic HOL tiers, samples, result CSVs
├── 📂 logs/            # Committed proof-attempt logs (29,119 rows; reranker training data)
├── 📂 scripts/         # Sharded parallel bench runner, per-goal table generator
├── 📂 figures/         # Architecture figure
├── make_tables.py      # Result CSVs → summary tables (Markdown + LaTeX)
└── requirements.txt
```

## Limitations

Outline structural quality is the dominant bottleneck; on unseen goals the limit is semantic outline quality, not syntax. Cells are single runs at nonzero temperature, so paired comparisons use exact sign tests rather than means over repeats. Sample sizes run 10 to 40 goals per tier, set by per-attempt cost (3 to 12 minutes per failure). The reranker is trained on synthetic-tier logs only and does not transfer to competition mathematics; premise retrieval is plain TF-IDF over a small ingested corpus, with no trained encoder evaluated. Budget enforcement is cooperative: timeouts are checked between candidate evaluations, so a failing goal can overshoot its budget, and one pathological goal drove the Isabelle server to 14.5 GB.

## Attribution and license

Built on the `llm-isabelle` baseline by Zhe Hou (commit `01540b6`). If you use this work academically, cite the baseline paper:

<details>
<summary>BibTeX</summary>

```bibtex
@misc{hou2026arxiv,
      title={Vibe Coding an LLM-powered Theorem Prover},
      author={Zhe Hou},
      year={2026},
      eprint={2601.04653},
      archivePrefix={arXiv},
      primaryClass={cs.AI},
      url={https://arxiv.org/abs/2601.04653},
}
```

</details>

MIT licensed; see [LICENSE](LICENSE).

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:2c5364,100:0f2027&height=100&section=footer" width="100%"/>
