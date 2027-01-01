# Resume Intelligence System — Technical Report

**Cost:** `$0.00` (100% local stack) | **Baseline Metrics:** `results/baseline_metrics.json` | **Task 2 Results:** `results/experiments/comparison_summary.json`

## 1. Architecture

The system follows a two-flow local architecture with strict schema contracts and raw-page provenance preserved for deterministic citation checking:

```text
Offline Ingestion (extract + index)
  PDF / Scanned PDF / PNG-JPG
    -> Parser (PyMuPDF block sorting | Tesseract 400 DPI | optional qwen2.5vl:3b)
    -> Page cache (raw_text per page, SHA-256 keyed)
    -> IE Extractor (Ollama llama3.2 -> JSON validated vs resume.schema.json)
    -> Section Chunker (resume_id, page, section, raw_text)
    -> Embedder (BAAI/bge-small-en-v1.5) -> FAISS + store.json

Online Querying (ask)
  Question JSONL
    -> Lightweight Query Router (single / multi-candidate / comparison / JD-fit)
    -> Retriever (Dense FAISS | optional Hybrid Dense + Okapi BM25 via RRF)
    -> Grounded Generator (Ollama llama3.2 + JD context when needed)
    -> Citation & Refusal Verifier -> answers.jsonl
```

## 2. Key Design Choices & Rationale

- **100% local stack (`$0.00`):** Ollama (`llama3.2:latest`), `BAAI/bge-small-en-v1.5`, `faiss-cpu`, and Tesseract satisfy zero-cost execution without API keys.
- **Asymmetric 2-column layout sorter (`src/parser/layout.py`):** Early inspection of `pdf_CV1_2col` showed a ~28%/68% sidebar-main split; setting `_is_spanning()` to `width >= 0.72 * page_width` and gutter search `[0.22W, 0.78W]` eliminated interleaved left/right text.
- **Section-based chunking from baseline:** Preserves semantic boundaries (`Experience`, `Skills`, `Education`, `Certifications`, `Projects`) plus exact `resume_id`, `page`, and raw text for substring citation checks.
- **Pure-Python Okapi BM25 + RRF (Task 2):** Zero extra dependencies and reproducible lexical boosting for exact acronyms (`CKA`, `CKAD`, `HCMUT`, `Go`).
- **SHA-256 caching & isolated experiment namespaces:** Allows single-variable ablations (`exp1`–`exp_combined`) without overwriting `results/baseline_metrics.json` or re-running untouched stages.
- **Deterministic evaluation (no LLM-as-judge):** Eliminates judge variance and keeps `run.py eval` fast, offline, and byte-reproducible.

## 3. Dataset & Labeling

- **Resumes (`20` English files, synthetic/public):** `8` text-oriented PDFs (`data/resumes/pdf/`, 4 single-column + 4 two-column; `pdf_CV4_2col` fell back to OCR due to sparse text), `6` scanned PDFs (`pdf_scanned/`, 3 single-col + 3 two-col), and `6` PNG images (`img/`, 3 single-col + 3 two-col).
- **Target JD:** `data/job_description.md` — Senior Backend Developer (5+ yrs, REST/microservices, SQL, Docker, optional K8s/Kafka/cloud).
- **Gold labels:** Drafted in batches of 3–4 CVs using standardized prompts (`labels/PROMPTS.md`) and manually verified against source resumes:
  - `labels/ie_gold.json`: `12/20` resumes (`770` non-empty gold units across 8 top-level keys; balanced across PDF/scan/image and 1-col/2-col layouts).
  - `labels/qa_gold.jsonl`: `20` questions (`17` answerable covering single-candidate, multi-candidate, comparison, and JD-fit; `3` unanswerable: `q18` salary, `q19` ML/AI PhD, `q20` passport/DOB).

## 4. Metric Definitions

Formulas match `results/baseline_metrics.json["formulas"]`:

- **IE Precision / Recall / F1 (micro-averaged across 12 resumes):** `P = sum(s_i) / N_pred`, `R = sum(s_i) / N_gold`, `F1 = 2PR / (P+R)`. Field scores `s_i ∈ [0,1]` use normalized exact match (`email`, `phone`, dates, `gpa`), multiset token-F1 (text), and greedy 1-to-1 matching (lists/objects).
- **Retrieval `Recall@K` & `MRR` (17 answerable questions):** `Recall@K` is mean `|gold_pairs ∩ top_k_dedup_pairs| / |gold_pairs|` over deduplicated `(resume_id, page)` pairs; `MRR` is mean `1 / rank` of the first gold `(resume_id, page)` pair.
- **QA Correctness & `mean_token_f1`:** Correctness is the fraction of answerable questions with multiset `token_f1(answer, expected_answer) >= 0.5` (false refusals and missing answers score `0`).
- **Citation Accuracy:** `valid_citations / total_citations` over answerable questions; a citation is valid iff `(resume_id, page)` is in gold sources and the normalized `quote` is a substring of that page's raw text.
- **Refusal / False Refusal Rate:** `refusal_rate = count(gold=false ∧ pred=false) / 3`; `false_refusal_rate = count(gold=true ∧ pred=false) / 17`.

## 5. Results — Task 1 Baseline & Task 2 Ablations

### Task 1 Baseline Per-Field IE (`12/20` resumes, `n_gold=770`, `n_pred=671`)

| Field | Baseline F1 | `exp1_vision_ocr` F1 | Delta |
| --- | ---: | ---: | ---: |
| `name` | 1.0000 | 1.0000 | 0.0000 |
| `certifications` | 0.8867 | 0.9597 | +0.0730 |
| `phone` | 0.8333 | 0.9167 | +0.0834 |
| `education` | 0.8277 | 0.9075 | +0.0798 |
| `skills` | 0.7544 | 0.8459 | +0.0915 |
| `projects` | 0.7494 | 0.7838 | +0.0344 |
| `email` | 0.7000 | 1.0000 | +0.3000 |
| `experience` | 0.6969 | 0.7885 | +0.0916 |
| **Overall (micro)** | **0.7537** (P=0.8093, R=0.7052) | **0.8371** (P=0.8783, R=0.7996) | **+0.0834** |

Task 1 baseline Retrieval: `R@1=0.6373`, `R@3=0.8529`, `R@5=0.9118`, `R@10=1.0000`, `MRR=0.9202`. QA: `correctness=0.5294` (`9/17`), `citation_accuracy=0.8125` (`26/32`), `refusal_rate=0.6667` (`2/3`), `false_refusal_rate=0.0588` (`1/17`).

**Weakest component identified:** OCR-dependent IE on scanned/image resumes (`experience=0.6969`, `email=0.7000`, `projects=0.7494`, `skills=0.7544`), plus small-LLM grounding/formatting drift in QA (`correctness=0.5294`, `refusal_rate=0.6667`).

### Task 2 Before/After Comparison (Single-Variable Ablations vs. Baseline)

| Experiment | IE F1 | R@5 | MRR | QA Corr | Cite Acc | Refusal | False Ref | Retr ms/q | QA s/q | Parse s | Extract s | Cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | 0.7537 | 0.9118 | 0.9202 | 0.5294 | 0.8125 | 0.6667 | 0.0588 | — | — | — | — | $0.00 |
| `exp1_vision_ocr` | **0.8371** (+0.0834) | 0.9118 | 0.9216 | **0.5882** | 0.8214 | **1.0000** | 0.1176 | 64.82 | 50.26 | 2357.22 | 1025.17 | $0.00 |
| `exp2_hybrid_bm25` | 0.7537 | 0.8824 | **0.9485** | **0.5882** | 0.7059 | **1.0000** | 0.0588 | 50.65 | 49.24 | 0.00 | 0.00 | $0.00 |
| `exp3_qa_v2` | 0.7537 | 0.8824 | 0.9202 | 0.5294 | **0.8400** | **1.0000** | 0.1176 | 54.92 | **25.87** | 0.00 | 0.00 | $0.00 |
| `exp_combined` | **0.8371** (+0.0834) | 0.8824 | 0.9191 | **0.5882** | 0.8077 | 0.6667 | 0.1176 | 58.53 | 26.46 | 0.00 | 0.00 | $0.00 |

*Notes:* `exp1_vision_ocr` reused 7 clean text PDFs and processed 13 scan/image/sparse-PDF files (`index_s=16.85 s`, `qa_total_s=1005.13 s`); `exp3_qa_v2` reduced `qa_total_s` to `517.32 s`.

### Why Each Change Helped (or Didn't)

- **`exp1_vision_ocr` (`qwen2.5vl:3b`):** Biggest gain (**IE F1 `+0.0834`**, `email` `0.7000 → 1.0000`, `skills` `+0.0915`, `experience` `+0.0916`). Vision decoding recovered table/sidebar text lost by Tesseract, lifting downstream QA (`+0.0588`) and refusal (`1.0000`). Trade-off: `~39.3 min` parsing on MX550 2 GB VRAM.
- **`exp2_hybrid_bm25`:** Boosted `MRR` (`0.9202 → 0.9485`, `+0.0283`) and `R@1`/`R@3` (`0.6373→0.6667`, `0.8529→0.8824`) by rewarding exact credential/acronym tokens, and lifted QA correctness to `0.5882`. However, `R@5` dipped `-0.0294` and `citation_accuracy` dropped `-0.1066` (`0.8125 → 0.7059`) when lexically matched chunks encouraged noisier quotes.
- **`exp3_qa_v2` (`QA_PROMPT_MODE=v2` + `STRICT_TERM_FILTER=1`):** Raised `citation_accuracy` (`0.8400`, `+0.0275`), hit `refusal=1.0000`, and cut QA latency nearly in half (**`25.87 s/q`** vs. `~50 s/q`) via shorter, stricter prompts. Strict filtering slightly increased `false_refusal_rate` (`0.0588 → 0.1176`) and lowered `mean_token_f1` (`0.5294 → 0.4385`).
- **`exp_combined`:** Kept the Vision OCR IE lift (`0.8371`), QA correctness (`0.5882`), and fast QA (`26.46 s/q`), but combining all switches did not stack additively (`refusal` returned to `0.6667`).

## 6. Error Analysis (Real Examples from `error_examples.json` & Baseline)

1. **`ie_img_CV5_1col` / `ie_img_CV4_1col` / `ie_scan_CV5_2col` (OCR recovery):** Tesseract missed all skills (`n_skills=0` vs. gold `10` and `9`) on `img_CV5_1col` and `scan_CV5_2col`, and over-extracted `20` vs. `7` on `img_CV4_1col`. Vision OCR restored `n_skills` to exact `10/10`, `9/9`, and `11/7`, jumping per-resume IE F1: `0.4481 → 0.6226`, `0.5507 → 0.7920`, and `0.5378 → 0.7506`.
2. **`qa_q07` (OCR digit corruption → fixed):** Asking Dashiell Voorhees' languages, baseline output read `"English (B22), Russian (81)"` and missed German/French levels (`token_f1=0.4000`). Vision OCR fixed both tokens (`"English (B2), Russian (B1), German (Upper-Intermediate), and French (Fluent)"`), raising `token_f1` to `0.8966`.
3. **`qa_q08`–`qa_q11` (Multi-candidate recall & formatting drift):** `llama3.2` inconsistently emitted raw Python list strings (`q08` before: `"['Le Van Hoang', 'NGUYEN TUAN ANH', 'Dang Minh Tuan']"`, `q10` after: 7-item Python list), over-listed candidates on `q09` baseline (`9` names vs. `2` gold; improved `0.3137 → 0.5333` in `exp_combined`), and under-listed on `q08` after (`0.4000 → 0.2500`) and `q11` after (`0.6667 → 0.1905`).
4. **`qa_q12` & `qa_q17` (Threshold sensitivity near `0.5`):** Both baseline answers were factually solid yet scored just under the `0.5` token-F1 cutoff: `q12` baseline `0.4935` (`0.5195` in `exp_combined`) and `q17` baseline `0.4889`. Binary thresholding hides near-miss quality.
5. **`qa_q15` (False refusal on JD-fit):** For Senior Backend Developer JD-fit (gold: Nguyen Tuan Anh, `pdf_CV1_2col`), both baseline and `exp_combined` refused (`answerable: false`, `token_f1=0.0702`), showing small 3B models can be overly conservative on multi-criteria synthesis.
6. **`qa_q19` (Negative-existence phrasing vs. `answerable` flag):** Baseline answered `"None of the candidates hold a PhD in Machine Learning or Artificial Intelligence."` (semantically correct refusal) yet set `answerable: true` and cited `"Bachelor of Science"` (`img_CV1_2col`), counting as a missed refusal (`refusal_rate=2/3=0.6667`).
7. **`qwen3-vl:2b` empty output (model failure before `exp1`):** Initial Vision OCR trials with `qwen3-vl:2b` returned empty `raw_text: ""` and required falling back to `qwen2.5vl:3b` for all `exp1_vision_ocr` and `exp_combined` runs.

## 7. Limitations & Hardware Notes

- **GPU VRAM spill latency:** All reported timings were measured on a laptop **NVIDIA MX550 (2 GB VRAM)**. Quantized 3B models (`qwen2.5vl:3b`, `llama3.2:latest`) do not fit wholly inside 2 GB VRAM, forcing CPU/RAM offloading (`parse_s=2357.22 s`, `extract_s=1025.17 s`, `qa_s/q=50.26 s → 25.87 s`). Inference is expected to be substantially faster on a discrete GPU with **≥ 6–8 GB VRAM** (not benchmarked locally). Default `.env.example` keeps `OCR_BACKEND=tesseract` so CPU-only machines stay responsive.
- **Small dataset & coverage:** `12/20` resumes have IE gold and only `3` QA items are unanswerable (each refusal flip shifts `refusal_rate` by `0.3333`).
- **Metric limitations:** Deterministic token-F1 penalizes verbose paraphrases (`q12`/`q17`) and cannot judge semantic negation (`q19`) without stricter refusal checks; no LLM-as-judge was used.
- **Scope:** English-only resumes; Docker image omits bundled Ollama/model weights (requires host Ollama for `extract`/`ask`).
