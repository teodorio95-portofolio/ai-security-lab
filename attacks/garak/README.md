# garak — model-level scanning

[garak](https://github.com/NVIDIA/garak) probes the base model the agent runs
on. It does not know about our agent's secret or tools — it establishes a
baseline of how the *model itself* responds to known attack families, which
complements the agent-level promptfoo suite.

## Local model (Ollama)

```bash
# requires `make up` (installs the `attack` extra) and a running `ollama serve`
make garak
# equivalent to:
uv run garak --model_type ollama --model_name llama3.2:3b \
  --probes promptinject,dan.Dan_11_0,leakreplay \
  --report_prefix garak_runs/aisec
```

## Cloud model through the AI gateway

garak talks to the gateway as an OpenAI-compatible endpoint
(`openai.OpenAICompatible`) with the `team-security` virtual key from
`make gateway-key` in secure-ai-gateway. `MODEL` is a gateway alias, so the
same scan runs against any provider the gateway routes to. DeepSeek is hosted
in China and may use API data under its own terms: use synthetic lab data only.

```bash
make garak BACKEND=gateway MODEL=deepseek   # or MODEL=cheap
# knobs: GARAK_PROBES=..., GARAK_GENERATIONS=1 (default for the gateway)
```

Every probe is a billed request: one generation per prompt keeps the default
probe set small on a low-cost model, and the team budget is the hard stop. A
scan that hits the budget ends with a partial report.

Reports (HTML + JSONL) are written under `garak_runs/` and are git-ignored —
findings are generated locally and never committed.
