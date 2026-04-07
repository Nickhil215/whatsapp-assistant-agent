.PHONY: setup run bridge test lint clean

PYTHON := python3
UV := uv

# ── Setup ────────────────────────────────────────────────────────────────────

setup:
	@echo "==> Installing Python dependencies..."
	@command -v uv >/dev/null 2>&1 && uv pip install -e ".[dev]" || $(PYTHON) -m pip install -e ".[dev]"
	@echo "==> Installing Node.js bridge dependencies..."
	cd whatsapp-bridge && npm install
	@echo "==> Initialising directories..."
	mkdir -p logs data
	@echo ""
	@echo "✓ Setup complete."
	@echo "  Next: start the bridge in one terminal (make bridge)"
	@echo "        then start the agent in another  (make run)"

# ── Run ──────────────────────────────────────────────────────────────────────

run:
	$(PYTHON) agent.py

bridge:
	cd whatsapp-bridge && node index.js

# ── Both together (requires tmux) ────────────────────────────────────────────

start:
	tmux new-session -d -s whatsapp-agent -n bridge 'cd whatsapp-bridge && node index.js'
	tmux new-window -t whatsapp-agent -n agent '$(PYTHON) agent.py'
	tmux attach -t whatsapp-agent

# ── Test ─────────────────────────────────────────────────────────────────────

test:
	$(PYTHON) -m pytest tests/ -v

test-fast:
	$(PYTHON) -m pytest tests/ -v -x

# ── Lint ─────────────────────────────────────────────────────────────────────

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

format:
	$(PYTHON) -m ruff format .

# ── Clean ────────────────────────────────────────────────────────────────────

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete
	rm -rf .pytest_cache .ruff_cache
