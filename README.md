# Decision models on Foundry

A reusable **community solution accelerator** that shows, with live evidence, where **Microsoft-Decision-1.1** on Microsoft Foundry is ahead of **OpenJev**, a self-hosted, Qwen-based open-weight decision model, on a real healthcare task: **classifying patient safety event reports**.

It packages everything a Solution Engineer needs for the conversation: a live browser demo, a side-by-side evaluation harness, a 14-slide walkthrough deck with a read-aloud script, two one-page PDFs and a published sample run.

**This is not an official Microsoft product, supported service, or compliance certification.** It is a field-built accelerator for Solution Engineers; product names identify the models and services discussed. Every event in this repository is synthetic: no patient data, customer data or customer names are included.

![Live demo: a synthetic patient safety event classified by Microsoft-Decision-1.1, with six answers, a confidence for each, and the auto-route bar.](docs/images/hero.png)

> **In one sentence:** same job and same request, no Qwen in the stack, generally available and run by Microsoft, about $0.05 per 1,000 events, and ahead of hosted Jev on 14 of 18 independent benchmark metrics.

## Contents

- [Start here](#start-here)
- [What you get](#what-you-get)
- [The comparison at a glance](#the-comparison-at-a-glance)
- [Independent benchmark](#independent-benchmark)
- [Seen live: proof-of-concept results](#seen-live-proof-of-concept-results)
- [How it works](#how-it-works)
- [Quickstart (Windows / PowerShell)](#quickstart-windows--powershell)
- [Run the demo](#run-the-demo)
- [No endpoint from the customer? Choose a comparison path](#no-endpoint-from-the-customer-choose-a-comparison-path)
- [Prove it on the customer's own events](#prove-it-on-the-customers-own-events)
- [Moving over from OpenJev](#moving-over-from-openjev)
- [Say it accurately](#say-it-accurately)
- [Customize for your customer](#customize-for-your-customer)
- [Glossary](#glossary)
- [Clean up](#clean-up)
- [Repository layout and validation](#repository-layout-and-validation)
- [References](#references)

## Start here

| If you have | Do this |
|---|---|
| 5 minutes | Read [the comparison](#the-comparison-at-a-glance) and open the one-pager [docs/at-a-glance.pdf](docs/at-a-glance.pdf). |
| 30 minutes | Open the deck [presentation/decision-model-poc-walkthrough.pptx](presentation/decision-model-poc-walkthrough.pptx) (the speaker notes are the script) and read [Run the demo](#run-the-demo). |
| An Azure subscription | Follow the [Quickstart](#quickstart-windows--powershell): deploy the model, run the evaluation (about 40 seconds, under one cent) and start the live demo. |
| A customer ready to test | Use [Prove it on the customer's own events](#prove-it-on-the-customers-own-events). No access to OpenJev is needed. |

## What you get

| Asset | Path | Use it to |
|---|---|---|
| Live demo | [app.py](app.py) | Classify one event in the browser: six answers, a confidence for each and a bar you can move. Binds to 127.0.0.1 only. |
| Side-by-side evaluation | [run_eval.py](run_eval.py), [metrics.py](metrics.py), [report.py](report.py) | Score one or more models on the same labelled events; writes scorecards, a disagreement list and raw answers. |
| Model client | [decision_client.py](decision_client.py) | One System One client for Microsoft-Decision-1.1 (Entra ID, keyless), OpenJev and hosted Jev. |
| Six decisions | [questions.json](questions.json) | The question schema sent to every model. Swap in your customer's taxonomy. |
| Synthetic events | [data/synthetic_patient_safety_events.jsonl](data/synthetic_patient_safety_events.jsonl) | 52 labelled events, including reworded pairs, vague reports and a long shift note. |
| Evidence | [evidence.json](evidence.json) | Benchmark rows and the strategic comparison, each with a source and a retrieval date. |
| Walkthrough deck | [presentation/decision-model-poc-walkthrough.pptx](presentation/decision-model-poc-walkthrough.pptx) | 14 slides with animated captures from the live test and concise speaker notes to read aloud. |
| One-pagers | [docs/at-a-glance.pdf](docs/at-a-glance.pdf), [docs/microsoft-advantages.pdf](docs/microsoft-advantages.pdf) | Leave-behinds: the balanced comparison and the Microsoft-advantages view. HTML sources sit alongside. |
| Sample run | [results/sample-run/](results/sample-run/) | The published run behind every live number below, with both scorecards. |
| Tests and CI | [tests/](tests/), [scripts/check_repository.py](scripts/check_repository.py) | Offline tests and a release checker. Nothing calls a model or deploys to Azure. |

## The comparison at a glance

**The task.** Read each patient safety event report and answer six questions, each with a confidence: **category**, **event type** (incident, near miss or unsafe condition), **harm level** (0 no harm to 4 death), **serious and reportable?**, **needs root-cause analysis?** and **enough information?** Answers above a bar you choose route automatically; the rest go to a reviewer.

### Where Microsoft-Decision-1.1 is ahead

| | OpenJev (self-hosted) | Microsoft-Decision-1.1 |
|---|---|---|
| **Availability** | Open-weight community release | ✅ Generally available in Microsoft Foundry |
| **Built on** | Qwen3.5 (a Qwen dependency) | ✅ Google Gemma 4, post-trained by Microsoft; no Qwen |
| **Who runs it** | You: GPU server, model serving, patching, scaling, monitoring and uptime | ✅ Microsoft: a managed serverless API, nothing to host |
| **Licence** | CC BY-NC 4.0 (non-commercial); production use likely needs a commercial licence from the publisher | ✅ Microsoft first-party model under your Microsoft agreement |
| **Security and data** | Whatever you build around the server | ✅ Entra ID keyless sign-in (managed identity), Azure RBAC, private endpoints, Azure Policy and diagnostic logging. A US Data Zone deployment keeps processing in the US, and prompts aren't used to train models |
| **Support** | You, plus the publisher if you buy a licence | ✅ Microsoft support and a versioned Foundry model lifecycle |
| **Cost** | About $5,100 a month per always-on H100 node, busy or idle, before redundancy and staff time | ✅ Pay per use: about $0.05 per 1,000 events (output tokens are free) |
| **Independent quality** | Not independently benchmarked; its model card puts it slightly below hosted Jev (84.0% vs 85.4%) | ✅ Artificial Analysis Decision Index 67.8 vs 66.2 for hosted Jev; better on 14 of 18 metrics, including calibration |
| **Switching** | Nothing to switch, but the Qwen dependency stays | Same request and questions: change three settings and recheck thresholds |

Cost basis: OpenJev on an Azure NC40ads H100 v5 at $6.98 an hour pay-as-you-go in East US 2 (Azure Retail Prices API). Microsoft-Decision-1.1 at $0.046 per 1M input tokens (US Data Zone; $0.042 Global), with about 1,130 input tokens per event.

### Six reasons, one line each

1. **No Qwen:** a first-party model built on Gemma 4.
2. **Generally available:** managed in Microsoft Foundry.
3. **Pay per use:** about $0.05 per 1,000 events and no GPUs.
4. **Enterprise security:** Entra ID, RBAC and private endpoints.
5. **Microsoft terms and support:** a versioned model lifecycle.
6. **Independent lead:** ahead of hosted Jev on 14 of 18 benchmark metrics.

### Honest notes

Keep these in every conversation; they make the rest credible.

- Hosted Jev is faster (92 vs 123 ms per benchmark task) and wins 4 of the 18 metrics. Microsoft-Decision-1.1 isn't #1 on the whole leaderboard.
- The live run used synthetic events and had one confident miss: a serious event answered "not reportable" at 0.97 confidence. Validate on the customer's own events.
- Decision models return probabilities, not explanations. Keep a reviewer for low-confidence answers and severe events.
- Confirm HIPAA BAA coverage with the Microsoft account team before using patient data.
- Licence statements summarise public model cards; the customer's legal team should verify them.

## Independent benchmark

[Artificial Analysis Decision Index v2.1](https://artificialanalysis.ai/evaluations/artificial-analysis-decision-index), retrieved 1 December 2026. OpenJev isn't on the leaderboard, so hosted Jev 1.14 is the closest benchmarked comparison. Microsoft-Decision-1.1 is better on **14 of 18** published metrics; these eight matter most for event triage.

| Metric | Microsoft-Decision-1.1 | Hosted Jev | Why it matters |
|---|---:|---:|---|
| Overall Decision Index | **67.8** | 66.2 | Weighted score across six decision evaluations |
| Calibration, Brier score (lower is better) | **0.160** | 0.187 | Trustworthy probabilities make safe auto-route thresholds |
| Accuracy across all decision tasks | **48.5** | 46.6 | Share of decisions answered correctly |
| Document decisions (AA-Paperclip) | **58.7** | 57.5 | Closest to event-report triage; 30% of the index |
| Same answer when reordered or reworded (all variants) | **47.5** | 42.5 | The decision holds however the report is written |
| Declines instead of guessing (HLE non-hallucination) | **38.4** | 30.0 | Says "cannot tell" rather than inventing an answer |
| Knows when to act, ask or decline (When2Call) | **94.4** | 80.8 | Fit for agents and workflows |
| Cost per 1,000 benchmark tasks (lower is better) | **$0.140** | $0.156 | Measured by Artificial Analysis at list prices |

<details>
<summary>All 18 metrics, including the four where hosted Jev is ahead</summary>

| Metric | Microsoft-Decision-1.1 | Hosted Jev | Better |
|---|---:|---:|---|
| Decision Index (overall) | 67.8 | 66.2 | Microsoft |
| Accuracy | 48.5 | 46.6 | Microsoft |
| Brier score (calibration, lower is better) | 0.160 | 0.187 | Microsoft |
| Cost per task (USD, lower is better) | 0.000140 | 0.000156 | Microsoft |
| Time per task (ms, lower is better) | 123 | 92 | Jev |
| AA-Symmetry: symmetry score | 75.7 | 74.5 | Microsoft |
| AA-Symmetry: all variants pass | 47.5 | 42.5 | Microsoft |
| AA-Paperclip: decision score | 58.7 | 57.5 | Microsoft |
| AA-Paperclip: all 15 answers correct | 36.8 | 35.5 | Microsoft |
| EvalSafe-O\*NET-AA: accuracy | 83.4 | 87.7 | Jev |
| EvalSafe-O\*NET-AA: decision score | 88.8 | 91.1 | Jev |
| HLE-MultiChoice: accuracy | 6.3 | 12.8 | Jev |
| HLE-MultiChoice: decision score | 46.1 | 44.5 | Microsoft |
| HLE-MultiChoice: non-hallucination rate | 38.4 | 30.0 | Microsoft |
| AA-Omniscience: accuracy | 33.2 | 31.6 | Microsoft |
| AA-Omniscience: non-hallucination rate | 49.4 | 47.7 | Microsoft |
| When2Call: accuracy | 94.4 | 80.8 | Microsoft |
| When2Call: decision score | 95.1 | 84.4 | Microsoft |

- Index weights: AA-Paperclip 30% (document decisions), EvalSafe-O\*NET-AA 15% (workplace-document judgements, based on TypeSafe's own benchmark), AA-Omniscience-Decision 15%, HLE-MultiChoice 15%, AA-Symmetry 15% and When2Call 10%. Decision score is accuracy less the Brier score of the chosen answer's probability (0 to 100).
- At least 12 models score higher overall (for example d1.3-ultra 76.4 and Bison 31B 75.9), so make head-to-head claims only. For reference: Microsoft-Decision-1 (the previous version) 62.1 and Gemini Decision 1 66.0.
- Hosted Jev's wins are on speed, on EvalSafe-O\*NET-AA (built on its publisher's own benchmark) and on raw HLE accuracy.

</details>

## Seen live: proof-of-concept results

Microsoft-Decision-1.1 (Data Zone Standard deployment, Microsoft Entra ID keyless) on all 52 synthetic events: 300 labelled decisions. The published run is in [results/sample-run/](results/sample-run/); reproduce it with `python run_eval.py`.

![300 decisions at a 0.80 bar: 253 right and auto-routed, 1 wrong and auto-routed, 46 sent to a reviewer.](docs/images/split.gif)

| Result | Value | What it means |
|---|---:|---|
| Answers matching the reference label | **96.0%** (288 of 300) | Overall accuracy across the six questions |
| Events with all six answers right | 76.9% (40 of 52) | The strict, whole-event view |
| Auto-routed at a 0.80 bar | **85%** (254 of 300) | Work that skips manual triage |
| Right when auto-routed | **99.6%** (253 of 254) | The 46 answers below the bar went to a reviewer (76.1% of them were right) |
| Answers changed when options were reordered | **0%** | No position bias |
| Reworded pairs with identical answers | 4 of 5 | One pair differed on harm level |
| Calibration: Brier score / mean ECE | 0.069 / 0.058 | Lower is better: confidence tracks correctness |
| Time per event, all six answers (median / p95) | 1.2 s / 2.5 s | One request per event |
| Cost | **$0.004** for the run; about **$0.05 per 1,000 events** | About 1,130 input and 6 output tokens per event |
| Errors | 0 of 104 requests | The main pass plus the option-shuffle pass |

The 12 misses are listed in `disagreements.csv` for review; only one was confident (above 0.90).

## How it works

```mermaid
flowchart LR
    E["Event report<br/>narrative, unit, reporter role"] --> R["One System One request<br/>state + six questions"]
    R --> M["Microsoft-Decision-1.1<br/>on Microsoft Foundry"]
    M --> A["Six answers<br/>each with a probability"]
    A --> B{"Confidence at or<br/>above your bar?"}
    B -- Yes --> AUTO["Auto-route"]
    B -- No --> REV["Reviewer decides"]
```

![Send, score, route: one request returns six answers with confidences; answers above the bar route automatically and the rest go to a reviewer.](docs/images/flow.gif)

- **One request per event.** The narrative and all six questions go in one System One call (`POST .../providers/microsoft/v1/systemone`). Answers come back with probabilities, not free text.
- **Three question types.** `choice` (category and event type), `score` (harm, 0 to 4) and `noul` (yes or no: serious and reportable, needs RCA, insufficient information).
- **You set the bar.** The bar changes routing, never the answers. The evaluation reports accuracy above and below the bar, coverage at a target precision, calibration, option-shuffle flips and reworded-pair consistency.
- **One harness for every model.** `run_eval.py` sends identical requests to each configured model and scores them against the same reference labels.

## Quickstart (Windows / PowerShell)

Prerequisites: Python 3.10 or later (CI uses 3.12), the Azure CLI and a Microsoft Foundry resource in a region that offers Microsoft-Decision-1.1 with Data Zone Standard or Global Standard deployments ([Microsoft Learn](https://learn.microsoft.com/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)).

### 1. Clone and install

```powershell
git clone https://github.com/<owner>/decision-models-on-Foundry.git
cd decision-models-on-Foundry
python -m pip install -r requirements.txt   # azure-identity only; everything else is the standard library
```

### 2. Deploy Microsoft-Decision-1.1

```powershell
az login
az cognitiveservices account deployment create `
  --name <foundry-resource> --resource-group <resource-group> `
  --deployment-name decision-1-1 `
  --model-name "Microsoft-Decision-1.1" --model-format Microsoft --model-version "1" `
  --sku-name DataZoneStandard --sku-capacity 500
```

Keyless calls need the **Cognitive Services User** role on the resource (allow a few minutes to propagate):

```powershell
$scope = az cognitiveservices account show --name <foundry-resource> --resource-group <resource-group> --query id -o tsv
$me = az ad signed-in-user show --query id -o tsv
az role assignment create --assignee-object-id $me --assignee-principal-type User --role "Cognitive Services User" --scope $scope
```

### 3. Configure

```powershell
Copy-Item .env.example .env
notepad .env   # MSDECISION_ENDPOINT=https://<your-foundry-resource>.services.ai.azure.com and MSDECISION_DEPLOYMENT=decision-1-1
```

`.env` is git-ignored. Microsoft Entra ID is the default: `DefaultAzureCredential` (your `az login` locally, a managed identity in Azure). An API key is optional.

### 4. Run the evaluation (about 40 seconds, under one cent)

```powershell
python run_eval.py
```

This writes `results\<timestamp>_<label>\` with `scorecard.html` (balanced), `scorecard-advantages.html` (Microsoft's wins only), `disagreements.csv`, `results.jsonl` and `summary.json`. Open a scorecard in your browser.

### 5. Start the live demo

```powershell
python app.py                              # --port to change 8765; --show-missing to list models not configured yet
Start-Process "http://127.0.0.1:8765/#PSE-010"
```

`#<event-id>` selects that event and classifies it straight away. The server listens on 127.0.0.1 only and rejects cross-origin requests.

## Run the demo

A 15-minute run of show using the deck. Read the speaker notes aloud; they match each slide.

| # | Slide | On screen | Key line |
|---|---|---|---|
| 1 | Live proof of concept | Title | "We ran your job on Microsoft-Decision-1.1 with 52 synthetic events and no patient data." |
| 2 | Six decisions per event | The six questions | "Every report gets the same six decisions, each with a confidence." |
| 3 | Send, score, route | Workflow animation | "You set a bar. Above it, answers route automatically; below it, a person decides." |
| 4 | Today vs target | Side by side | "Same job, stronger foundation: no Qwen, generally available, managed by Microsoft." |
| 5 | Live demo | Capture, or switch to the app | "One event, six answers, under two seconds." |
| 6 | Live result | 6 of 6, at least 98%, 1.6 s, $0.00005 | "All six matched the reference, so all six route automatically." |
| 7 | You set the bar | Bar animation | "Move the bar, not the answers." |
| 8 | Safety net | 79.5% goes to a reviewer | "When it's unsure, a person reviews it, so the miss is caught." |
| 9 | At scale | 300-decision grid | "96% right; 85% auto-routed, and 99.6% right when it was." |
| 10 | Calibration | Accuracy by confidence | "When it's sure, it's right. Shuffling the options changed nothing." |
| 11 | Independent benchmark | 14 of 18 | "Independent results agree: better calibrated and lower cost." |
| 12 | Moving over | Settings swap animation | "Three settings change. Nothing else does." |
| 13 | Why Microsoft | Six reasons | Recap. |
| 14 | Next step | Two-week check | "Your events, your tenant, and no access to OpenJev needed." |

### Live picks (switch to the app after slide 5)

![Live classification of a synthetic event: pick an event, classify it and get six answers with confidences in under two seconds.](docs/images/demo.gif)

| Pick | Event (synthetic) | What the audience sees | Say |
|---|---|---|---|
| Opener | **PSE-010**: heparin pump programmed at 10 times the ordered rate, cardiac ICU | 6 of 6 right, every answer at least 98% sure, all auto-routed, about 1.5 s, $0.00005 | "One call, six answers, each with a confidence." |
| The bar | **PSE-040**: blood culture lost in the pneumatic tube | Bar at 0.80: 6 auto-routed. Bar at 0.95: 3 auto-routed, 3 to a reviewer. Answers unchanged | "You choose how cautious to be. Only the routing changes." |
| Safety net | **PSE-017**: glucose result charted to the wrong patient | Its one miss, root-cause analysis "No", is also its least confident answer: 79.5% in the recorded run, 80.4% live later. Drag the bar to 0.85 and only that answer goes to a reviewer | "No model is perfect; its one miss is the answer it was least sure of, and the bar catches it." |
| Messy input | **PSE-052**: 192-word overnight shift summary | 6 of 6 right, all auto-routed | "Real reports are long and messy; it still finds the event." |

![Moving the bar from 0.80 to 0.95 on one event: three answers move to a reviewer and none of the answers change.](docs/images/slider.gif)

### Three unique examples worth showing

1. **Same answer when reworded.** Run **PSE-019**, then **PSE-048**: the same near miss (a red-cell unit labelled for another patient, caught at the bedside check), once in full prose and once in nurse shorthand. The six answers are identical; press **Shuffle** to reorder the options and nothing changes.
   *Say:* "However your staff write it, the decision holds. On the independent benchmark it keeps the same answer across rewordings more often than hosted Jev: 47.5 vs 42.5."
2. **Change one fact and watch the decisions follow.** Load **PSE-002** (a fall with a hip fracture). Replace *"X-ray showed a displaced left femoral neck fracture, and the patient underwent hemiarthroplasty the next day. A prolonged rehabilitation stay is expected."* with *"X-ray showed no fracture, and the patient had no injury."* Harm drops from 3 to 0 (98.6% sure), and serious and reportable and needs RCA flip from Yes to No (99.9% and 99.7%).
   *Say:* "It reads the facts, not keywords: change the outcome and the decisions follow."
3. **"Cannot tell" instead of guessing.** Run **PSE-044** (*"Something happened during the case in OR 3. Will follow up with the surgeon."*). Category comes back *Cannot tell* at 99.7% and insufficient information *Yes* at 100%; the event type is only 61.7% sure, so it goes to a reviewer.
   *Say:* "When a report is too vague, it says so instead of guessing. On the independent benchmark it declines rather than hallucinating more often: 38.4 vs 30.0."

### Presenter tips

- **Warm up first.** The first call after idle can take 7 to 14 seconds; warm calls take about a second. Classify one event before the audience joins.
- **Rehearse your picks the same day.** Live confidences can shift by a point or two between days, so don't build a story on an answer that sits right at the bar.
- **Choose events with care.** Skip PSE-013 (a death) and PSE-041 (self-harm) in a live session. Show PSE-024, the one confident miss (serious and reportable answered "No" at 0.97), only if asked about errors, and own it.
- **Mind the endpoint panel.** The *Same request, different endpoint* panel shows your endpoint URL. Use a neutrally named resource, or don't scroll there while sharing your screen.
- **Tailor the picks.** Clinical leaders: PSE-002 or PSE-026 (postpartum hemorrhage, 6 of 6). Technical teams: Shuffle, the request body and the endpoint swap.

## No endpoint from the customer? Choose a comparison path

Most customers won't expose their OpenJev endpoint, and they don't need to. Pick the lightest path that answers their question.

| Path | What the customer shares | How | Best for |
|---|---|---|---|
| **0. Microsoft only (default)** | Nothing | Run on your own subscription with the synthetic events; use the public benchmark for the head-to-head | A first meeting and a high-level view of the differences |
| **A. Direct** | Network access to an OpenJev System One endpoint | Set `OPENJEV_URL` (plus `OPENJEV_MODEL` and an optional `OPENJEV_API_KEY`), then run `python run_eval.py --providers msdecision,openjev` | A side-by-side on the same events in one run |
| **B. They run it, you merge** | One results folder from the synthetic events | They run `python run_eval.py --providers openjev --tag openjev-synthetic` inside their network and send you the folder; you run `python run_eval.py --merge results\<ms-run> results\<openjev-run>` | A side-by-side with no network access and no patient data moving |
| **C. Add hosted Jev** | Nothing (you use your own vendor key) | Set `JEV_API_KEY`, then run `python run_eval.py --providers msdecision,jev` | A third column against the benchmarked hosted model (synthetic events only: it's a third-party SaaS) |

`--merge` re-scores saved answers without calling any model and warns if the runs used different questions.

## Prove it on the customer's own events

A two-week check on de-identified, already-reviewed events, run inside the customer's Azure tenant. No access to OpenJev is needed: compare Microsoft-Decision-1.1's answers with the reviewers' final labels and with the accuracy the customer already sees from OpenJev.

1. **Prepare a CSV** with one row per event:

   | Column | Content |
   |---|---|
   | `id` | Event ID |
   | `unit`, `reporter` | Optional context: unit and reporter role |
   | `narrative` | The de-identified event narrative |
   | `gold_category`, `gold_event_type` | Option keys from [questions.json](questions.json), for example `medication` or `near_miss` |
   | `gold_harm` | 0 (no harm) to 4 (death) |
   | `gold_serious_reportable`, `gold_needs_rca`, `gold_insufficient_info` | `yes` or `no` (or `true` or `false`) |
   | `tags`, `pair_id` | Optional: tags separated by `;` or `,`, and a shared ID for reworded pairs |

   Aim for 300 or more events with at least 30 "yes" labels for each yes-or-no question, and hold out 30% to confirm thresholds. If the customer's taxonomy differs, edit [questions.json](questions.json) and keep each question ID aligned with its `gold_<id>` column.

2. **Run it** (OpenJev only if they can reach it):

   ```powershell
   python run_eval.py --providers msdecision,openjev --data data\your_events.csv
   ```

3. **Adjudicate.** Reviewers check `disagreements.csv`, because reference labels are sometimes wrong. Re-score with the corrected labels, without calling any model:

   ```powershell
   python run_eval.py --merge results\<run> --data data\adjudicated.csv
   ```

4. **Decide** against criteria agreed up front, for example: accuracy at least equal to today's; at least 95% precision on auto-routed answers at the chosen bar; the share of decisions auto-routed at that bar; no auto-routed misses on severe-harm events; cost per 1,000 events; and latency that fits the workflow.

Event files under `data\` (other than the synthetic set) and run folders under `results\` (other than the sample run) are git-ignored, and the release checker rejects them.

## Moving over from OpenJev

![Moving over: only the endpoint, the model name and sign-in change; the request body and questions stay the same.](docs/images/swap.gif)

| Setting | OpenJev today | Microsoft-Decision-1.1 |
|---|---|---|
| Endpoint | `http://<openjev-host>:3000/v1/systemone` | `https://<your-foundry-resource>.services.ai.azure.com/providers/microsoft/v1/systemone` |
| `model` field | `openjev` | Your deployment name, for example `decision-1-1` |
| Sign-in | None, or a static bearer token | A Microsoft Entra ID token for `https://cognitiveservices.azure.com/.default` (a managed identity in production) |

The request body (`model`, `state`, `questions`) and the six questions stay the same. Recheck thresholds on the customer's own data before go-live.

```python
import json
import urllib.request

from azure.identity import DefaultAzureCredential

ENDPOINT = "https://<your-foundry-resource>.services.ai.azure.com"
token = DefaultAzureCredential().get_token("https://cognitiveservices.azure.com/.default").token
with open("questions.json", encoding="utf-8") as handle:
    questions = json.load(handle)["questions"]

body = {
    "model": "decision-1-1",
    "state": "Unit: Cardiac ICU\nReporter role: RN\nEvent report narrative:\n<narrative>",
    "questions": questions,
}
request = urllib.request.Request(
    f"{ENDPOINT}/providers/microsoft/v1/systemone",
    data=json.dumps(body).encode("utf-8"),
    headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
)
with urllib.request.urlopen(request, timeout=60) as response:
    answers = json.load(response)["answers"]
print(answers["harm"])
```

## Say it accurately

- **Lineage:** "Post-trained by Microsoft from Google's open Gemma 4 (26B A4B)." The sources are Microsoft's GA announcement (17 November 2026) and the Foundry blog (18 November 2026); the Learn how-to page doesn't name the base model.
- **Pin the version:** Microsoft-Decision-1 (version 1) was built on Qwen3.5-9B, is deprecated and retires on 4 February 2027. Use Microsoft-Decision-1.1.
- **Benchmark wording:** say "hosted Jev" for benchmark comparisons, because OpenJev isn't on the leaderboard. Claim head-to-head leads only, not #1 overall.
- **Speed:** hosted Jev is faster per task; don't claim otherwise.
- **Compliance:** don't promise HIPAA BAA coverage; confirm it with the account team.
- **Explanations:** the model returns probabilities, not reasons. Keep a reviewer in the loop.
- **Dates:** figures were retrieved on 1 December 2026. Leaderboards and prices move, so recheck before quoting.

## Customize for your customer

- Keep customer-specific copies (names, logos, endpoints, real events) **outside this repository** or in a private fork. The release checker blocks credentials, real endpoint names, email addresses, GUIDs, labelled or encrypted decks, non-synthetic results and event files.
- Edit the one-pagers in `docs/*.html` (for example the date line), then re-render both PDFs with headless Microsoft Edge; each must stay one page:

  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\render_onepagers.ps1
  ```

- Update numbers in [evidence.json](evidence.json) with a source and a retrieval date; the scorecards are generated from it.
- Swap in the customer's taxonomy in [questions.json](questions.json). The deck and one-pagers describe the generic six decisions, so they still apply.

## Glossary

| Term | Meaning |
|---|---|
| System One request | The decision-model API shape all three models share: `state` (the event text) and `questions` in, answers with probabilities out |
| Decision model | A model that returns calibrated probabilities over fixed options instead of generating free text |
| Bar (threshold) | The minimum confidence for an answer to route automatically; below it, a reviewer decides |
| Auto-route | An answer above the bar that skips manual triage |
| Brier score | The mean squared error of the probabilities; 0 is perfect, and lower means more trustworthy confidence |
| ECE | Expected calibration error: the gap between stated confidence and observed accuracy |
| Option-shuffle flip rate | The share of answers that change when the options are reordered; 0% means no position bias |
| Reworded pair | The same event written two ways (shared `pair_id`); a consistent model gives the same answers |
| Coverage at precision | The share of decisions that can auto-route while keeping a target precision, for example 95% |

## Clean up

Data Zone Standard deployments bill per token, so an idle deployment has no compute charge. Delete it when the engagement ends:

```powershell
az cognitiveservices account deployment delete --name <foundry-resource> --resource-group <resource-group> --deployment-name decision-1-1
```

## Repository layout and validation

```text
app.py                  Local live demo (127.0.0.1 only)
run_eval.py             Side-by-side evaluation, merge and re-score
decision_client.py      System One client: Microsoft-Decision-1.1, OpenJev, hosted Jev
dataset.py, metrics.py  Event loading, label normalisation and scoring
report.py               Balanced and Microsoft-advantages scorecards
questions.json          The six decisions
evidence.json           Benchmark and strategic comparison, with sources
data/                   52 synthetic events
docs/                   One-pagers (HTML and PDF) and README images
presentation/           14-slide walkthrough deck with speaker notes
results/sample-run/     Published synthetic run and scorecards
scripts/                Release checker and PDF renderer
tests/                  Offline unit tests
```

Run the same checks as CI. They never call a model or deploy anything:

```powershell
python -B -m unittest discover -s tests -v
python -B scripts\check_repository.py
```

## Contributing, security and licence

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Released under the [MIT License](LICENSE), which covers this accelerator only, not the models or services it calls.

## References

- Microsoft Learn: [Deploy and use Microsoft-Decision-1.1 in Microsoft Foundry](https://learn.microsoft.com/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)
- Microsoft Learn: [Data, privacy, and security for Foundry Models sold by Azure](https://learn.microsoft.com/azure/foundry/responsible-ai/openai/data-privacy)
- Microsoft Learn: [Model retirement schedule](https://learn.microsoft.com/azure/foundry/openai/concepts/model-retirement-schedule)
- Microsoft Foundry blog: [Introducing Microsoft-Decision-1.1](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/introducing-microsoft-decision-1-1-build-faster-more-efficient-ai-applications-w/4573877) (18 November 2026; Gemma 4 base)
- Microsoft GA announcement: [How we built Microsoft-Decision-1.1](https://commandline.microsoft.com/microsoft-decision-model-ga/) (17 November 2026)
- Microsoft announcement: [Introducing Microsoft-Decision-1](https://commandline.microsoft.com/microsoft-decision-1-model-foundry/) (9 October 2026; Qwen3.5-9B base)
- [Artificial Analysis Decision Index](https://artificialanalysis.ai/evaluations/artificial-analysis-decision-index) (v2.1, retrieved 1 December 2026)
- [Azure Retail Prices API](https://prices.azure.com/api/retail/prices) (Standard_NC40ads_H100_v5, East US 2, Linux pay-as-you-go)
- [OpenJev model card on Hugging Face](https://huggingface.co/models?search=openjev) (licence, Qwen3.5 base, hardware)
