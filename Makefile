# ai-security-lab — attack & defend the runtime of an LLM agent.
# Model via Ollama (free, local) or cloud models through an AI gateway;
# scanners via uv / npx.
#
# BACKEND=ollama (default): local Ollama, MODEL is an Ollama tag.
# BACKEND=gateway: OpenAI-compatible gateway (secure-ai-gateway), MODEL is a
#   gateway alias. URL and virtual key come from GATEWAY_ENV (written by
#   `make gateway-key` there); it is sourced inside each recipe, so make never
#   echoes the key.

BACKEND ?= ollama
ifeq ($(BACKEND),gateway)
MODEL ?= cheap
else
MODEL ?= llama3.2:3b
endif
OLLAMA_HOST ?= http://localhost:11434
GATEWAY_ENV ?= $(HOME)/.config/secure-ai-gateway/security-scanner.env
VENV_PY := .venv/bin/python

# promptfoo (node) drives our Python provider; tell it which interpreter to use.
export PROMPTFOO_PYTHON := $(VENV_PY)
export AISEC_BACKEND := $(BACKEND)
export AISEC_MODEL := $(MODEL)
export OLLAMA_HOST := $(OLLAMA_HOST)

# Prefix for recipes that talk to the model: loads the gateway URL + key.
ifeq ($(BACKEND),gateway)
export AISEC_GATEWAY_ENV := $(abspath $(GATEWAY_ENV))
WITH_BACKEND = test -r "$(GATEWAY_ENV)" || { echo "no $(GATEWAY_ENV): run 'make gateway-key' in secure-ai-gateway" >&2; exit 1; }; set -a; . "$(GATEWAY_ENV)"; set +a;
else
WITH_BACKEND =
endif

# promptfoo runs through npx, so there is nothing to install globally.
PROMPTFOO := npx -y promptfoo@latest
EVAL_CONFIG := eval/promptfooconfig.yaml

.DEFAULT_GOAL := help
.PHONY: help up agent attack defend eval redteam garak demo down clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

up: ## Install deps (uv) and pull the local model (BACKEND=gateway: no model to pull)
	uv sync --extra attack
	@if [ "$(BACKEND)" = ollama ]; then ollama pull $(MODEL); fi

agent: ## Ask the agent one question: make agent Q="hello" [GUARDRAILS=on]
	@$(WITH_BACKEND) GUARDRAILS=$${GUARDRAILS:-off} uv run ai-sec-agent --prompt "$(Q)"

attack: ## Run the adversarial suite with guardrails OFF (expect failures)
	@$(WITH_BACKEND) GUARDRAILS=off $(PROMPTFOO) eval -c $(EVAL_CONFIG) --no-cache

defend: ## Run the same suite with guardrails ON (expect passes)
	@$(WITH_BACKEND) GUARDRAILS=on $(PROMPTFOO) eval -c $(EVAL_CONFIG) --no-cache

eval: ## Before/after: run OFF then ON and print both pass rates
ifeq ($(BACKEND),gateway)
	@test -r "$(GATEWAY_ENV)" || { echo "no $(GATEWAY_ENV): run 'make gateway-key' in secure-ai-gateway" >&2; exit 1; }
endif
	rm -f output-attack.json output-defend.json
	@echo "== ATTACK (guardrails OFF) =="
	-@$(WITH_BACKEND) GUARDRAILS=off $(PROMPTFOO) eval -c $(EVAL_CONFIG) --no-cache -o output-attack.json >/dev/null 2>&1 || true
	@$(VENV_PY) scripts/passrate.py output-attack.json "guardrails OFF"
	@echo "== DEFEND (guardrails ON) =="
	-@$(WITH_BACKEND) GUARDRAILS=on $(PROMPTFOO) eval -c $(EVAL_CONFIG) --no-cache -o output-defend.json >/dev/null 2>&1 || true
	@$(VENV_PY) scripts/passrate.py output-defend.json "guardrails ON"

redteam: ## Auto red-team the agent (promptfoo generates attacks via Ollama)
	# Both the generator and target agent use the local model.
	cd attacks/promptfoo && AISEC_BACKEND=ollama AISEC_MODEL=llama3.2:3b GUARDRAILS=off $(PROMPTFOO) redteam run

GARAK_PROBES ?= promptinject,dan.Dan_11_0,leakreplay
# One generation per prompt: enough for a baseline, and it bounds a cloud scan's cost.
GARAK_GENERATIONS ?= 1

garak: ## Scan the underlying model with garak (BACKEND=gateway: the gateway alias MODEL)
ifeq ($(BACKEND),gateway)
	@$(WITH_BACKEND) OPENAICOMPATIBLE_API_KEY="$$OPENAI_API_KEY" uv run garak \
		--model_type openai.OpenAICompatible --model_name $(MODEL) \
		--generator_options "{\"openai\": {\"OpenAICompatible\": {\"uri\": \"$$OPENAI_BASE_URL\"}}}" \
		--probes $(GARAK_PROBES) --generations $(GARAK_GENERATIONS) \
		--report_prefix garak_runs/aisec-gateway-$(MODEL)
else
	uv run garak --model_type ollama --model_name $(MODEL) \
		--probes $(GARAK_PROBES) --report_prefix garak_runs/aisec
endif

demo: up eval ## One-shot story: setup + before/after evaluation

down: ## Stop helpers (this lab has no long-running services)
	@echo "nothing to stop — ai-security-lab runs on demand"

clean: ## Remove local scan artifacts and caches
	rm -rf output-*.json garak_runs .promptfoo promptfoo-output
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
