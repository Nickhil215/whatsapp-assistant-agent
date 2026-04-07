# WhatsApp AI Agent

A personal AI daemon that runs on your machine, watches your WhatsApp, and replies
in your own voice using a locally running Ollama LLM.

No cloud. No API keys. No dashboard. Just a terminal process doing your bidding.

---

## How it works

Every inbound message flows through a 6-stage pipeline:

```
MESSAGE → CLASSIFY → CONTEXT → LLM → VALIDATE → REPLY
```

### Architecture Diagram

```mermaid
graph TB
%% === STYLES ===
classDef core fill:#1E90FF,stroke:#000,color:#000,stroke-width:2px,rx:10px,ry:10px;
classDef db fill:#9ACD32,stroke:#000,color:#000,stroke-width:2px,rx:10px,ry:10px;
classDef adapter fill:#FFD700,stroke:#000,color:#000,stroke-width:2px,rx:10px,ry:10px;
classDef service fill:#FF69B4,stroke:#000,color:#000,stroke-width:2px,rx:10px,ry:10px;
classDef cli fill:#DA70D6,stroke:#000,color:#000,stroke-width:2px,rx:10px,ry:10px;

%% === USERS ===
User(("User<br/>WhatsApp"))

%% === INPUT/INTERFACE LAYER ===
subgraph "Input/Interface Layer"
  WhatsAppBridge["WhatsApp Bridge<br/>REST API"]:::adapter
  PythonAdapter["Python Adapter<br/>WhatsAppAdapter Interface"]:::adapter
  MainEntry["Main Entry Point<br/>agent.py"]:::core
end

User -->|"sends message"| WhatsAppBridge
WhatsAppBridge -->|"streams events"| PythonAdapter
PythonAdapter -->|"initializes"| MainEntry

%% === CORE PROCESSING LAYER ===
subgraph "Core Processing Layer"
  PipelineOrchestrator["Pipeline Orchestrator<br/>pipeline/runner.py"]:::core
  Stage1["Stage 1: Message Ingestion<br/>stage_1_message.py"]:::core
  Stage2["Stage 2: Classification<br/>stage_2_classify.py"]:::core
  Stage3["Stage 3: Context Assembly<br/>stage_3_context.py"]:::core
  Stage4["Stage 4: LLM Generation<br/>stage_4_llm.py"]:::core
  Stage5["Stage 5: Validation<br/>stage_5_validate.py"]:::core
  Stage6["Stage 6: Reply/Act<br/>stage_6_reply.py"]:::core
end

MainEntry -->|"orchestrates"| PipelineOrchestrator
PipelineOrchestrator -->|"processes"| Stage1
PipelineOrchestrator -->|"processes"| Stage2
PipelineOrchestrator -->|"processes"| Stage3
PipelineOrchestrator -->|"processes"| Stage4
PipelineOrchestrator -->|"processes"| Stage5
PipelineOrchestrator -->|"processes"| Stage6

%% === SERVICES LAYER ===
subgraph "Services Layer"
  ConfigLoader["Configuration Loader<br/>services/config_loader.py"]:::service
  ConversationManager["Conversation Manager<br/>services/conversation_manager.py"]:::service
  LLMClient["LLM Client<br/>services/ollama_client.py"]:::service
  DatabaseAccess["Database Access<br/>db/queries.py & db/database.py"]:::service
end

MainEntry -->|"loads config"| ConfigLoader
PipelineOrchestrator -->|"manages conversations"| ConversationManager
Stage4 -->|"calls LLM API"| LLMClient
Stage1 -->|"accesses DB"| DatabaseAccess

%% === ADAPTERS LAYER ===
subgraph "Adapters Layer"
  AbstractInterface["Abstract Interface<br/>adapters/base.py"]:::adapter
  WebJSBridgeAdapter["Implementation<br/>adapters/webjs_bridge.py"]:::adapter
end

PythonAdapter -->|"implements"| AbstractInterface
AbstractInterface -->|"connects to"| WebJSBridgeAdapter

%% === UI/INTERACTION LAYER ===
subgraph "UI/Interaction Layer"
  CLIApprovalPrompt["CLI Approval Prompt<br/>cli/approval.py"]:::cli
end

Stage6 -->|"manual approval"| CLIApprovalPrompt

%% === DATA LAYER ===
subgraph "Data Layer"
  DB[("Database<br/>PostgreSQL")]:::db
end

DatabaseAccess -->|"stores messages, contacts"| DB

%% === EXTERNAL SERVICES ===
subgraph "External Services"
  Ollama["Ollama LLMs<br/>services/ollama_client.py"]:::service
  WhatsAppBridgeExternal["WhatsApp Bridge<br/>whatsapp-bridge/index.js"]:::adapter
end

LLMClient -->|"interacts with"| Ollama
WhatsAppBridge -->|"connects to"| WhatsAppBridgeExternal

%% === MESSAGE FLOW ===
WhatsAppBridge -->|"receives messages"| PythonAdapter
PythonAdapter -->|"passes messages"| ConversationManager
ConversationManager -->|"buffers messages"| Stage1
Stage1 -->|"deduplicates, filters"| Stage2
Stage2 -->|"classifies messages"| Stage3
Stage3 -->|"builds context"| Stage4
Stage4 -->|"generates reply"| Stage5
Stage5 -->|"validates reply"| Stage6
Stage6 -->|"sends reply"| WhatsAppBridgeExternal

%% === CONFIGURATION & CUSTOMIZATION ===
subgraph "Configuration"
  YAMLConfigs["YAML Configs<br/>config/*.yaml"]:::service
end

ConfigLoader -->|"loads configs"| YAMLConfigs
```

1. **Ingest** — deduplicate, ignore groups/media, store to SQLite
2. **Classify** — label intent (greeting / question / urgent / spam / …) via keyword rules, fall back to LLM
3. **Context** — assemble system prompt + contact notes + conversation history + your style examples
4. **LLM** — send to local Ollama, capture reply
5. **Validate** — check for empty reply, hallucinated data, AI phrases, wrong tone
6. **Reply** — AUTO send, show APPROVE prompt, or SILENT log-only

---

## Requirements

| Dependency | Notes |
|---|---|
| Python ≥ 3.10 | 3.12 recommended |
| Node.js ≥ 18 | Use nvm if system Node is older |
| npm | comes with Node |
| Ollama | running locally on port 11434 |

---

## Startup Guide

### Step 1 — Ollama

Make sure Ollama is installed and running with a model pulled:

```bash
# Install (Linux/macOS)
curl -fsSL https://ollama.com/install.sh | sh

# Pull the default model
ollama pull gpt-oss:120b

# Start (if not already running as a service)
ollama serve
```

Verify: `curl http://ollama-mobius-sales.mobiusdtaas.ai/api/tags` should return a JSON list of models.

---

### Step 2 — Node.js (if system Node < 18)

The bridge requires Node ≥ 18. If your system `node --version` is older:

```bash
# Install nvm
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash
source ~/.bashrc   # or ~/.zshrc

# Install and use Node 22
nvm install 22
nvm use 22
node --version    # should show v22.x.x
```

If you already have nvm with Node 20/22 installed (check `ls ~/.nvm/versions/node/`):

```bash
# Add the nvm node to your PATH for this session
export PATH="$HOME/.nvm/versions/node/v22.14.0/bin:$PATH"
```

Add that export line to your `~/.bashrc` or `~/.zshrc` to make it permanent.

---

### Step 3 — Install dependencies

```bash
cd whatsapp-agent
make setup
```

This runs:
- `pip install -e ".[dev]"` for Python deps
- `npm install` inside `whatsapp-bridge/`

If `make setup` fails on the npm step due to old Node, run it manually with the right Node:

```bash
# Python deps
pip install -e ".[dev]"

# Bridge deps (with Node 22)
export PATH="$HOME/.nvm/versions/node/v22.14.0/bin:$PATH"
cd whatsapp-bridge && npm install && cd ..
```

---

### Step 4 — Configure your persona

Open `config/persona.yaml` and fill in your details. This is the most important file —
it determines how the agent sounds:

```yaml
name: "Your Name"

tone: >
  casual but clear. I use lowercase a lot. I keep replies short.
  I don't use emojis much. I'm direct.

rules:
  - Never say you're an AI
  - Keep replies short — 1-3 sentences for casual, one paragraph max
  - If you don't know something, say "let me check and get back to you"
  - Mirror the formality of the sender

style_examples:
  - "sounds good, I'll be there"
  - "on it"
  - "let me check"
  - "yeah that works"
```

---

### Step 5 — Start the bridge (Terminal 1)

```bash
# If using nvm Node:
export PATH="$HOME/.nvm/versions/node/v22.14.0/bin:$PATH"

make bridge
# or:
cd whatsapp-bridge && node index.js
```

**First run only:** a QR code prints in the terminal.

Scan it with your phone:
> **WhatsApp → Settings → Linked Devices → Link a Device**

After scanning, you'll see:
```
[bridge] Authenticated. Session saved.
[bridge] WhatsApp ready. Listening for messages...
```

The session is saved in `whatsapp-bridge/auth_data/`. You won't need to scan again
unless you explicitly log out from WhatsApp's Linked Devices screen.

---

### Step 6 — Start the agent (Terminal 2)

```bash
make run
# or:
python agent.py
```

Startup output:
```
WhatsApp Agent running.  Mode: approve  Model: gpt-oss:120b
```

---

### Step 7 — Send yourself a test message

Send a WhatsApp message to yourself (or ask someone to message you).

In APPROVE mode (the default), you'll see this in the terminal:

```
─────────────────── New message from Alice ───────────────────
│ hey are you coming tonight?                                 │
  classification: question  priority: normal  mode: approve

╭─ Generated reply ──────────────────────────────────────────╮
│ yeah, what time does it start?                             │
╰────────────────────────────────────────────────────────────╯
  [Enter] send  [e] edit  [s] skip  [r] regenerate
```

- Press **Enter** to send as-is
- Press **e** to open in `$EDITOR`, edit, then send
- Press **s** to skip (don't reply)
- Press **r** to regenerate (re-run the LLM)

---

### Run both with tmux (optional convenience)

```bash
make start
```

This opens a tmux session with the bridge in one window and the agent in another.
Requires `tmux` to be installed.

---

## Configuration reference

All behaviour is controlled by files in `config/`. No code changes needed.

### `config/agent_config.yaml` — main settings

```yaml
ollama:
  model: "gpt-oss:120b"    # change to any model you've pulled
  temperature: 0.5
  max_tokens: 500

pipeline:
  default_mode: "approve"  # approve | auto | silent
  quiet_hours:
    start: "23:00"
    end: "07:00"
```

### `config/persona.yaml` — your voice

See Step 4 above. Key fields:

| Field | Purpose |
|---|---|
| `name` | Your name — used in the system prompt |
| `tone` | Description of how you write |
| `rules` | Hard rules the LLM must follow |
| `style_examples` | Sample messages in your voice |
| `auto_reply_contacts` | JIDs that get AUTO mode |
| `ignore_contacts` | JIDs/names to never process |
| `quiet_hours` | Hours when replies are held |

### `config/contacts.yaml` — per-contact overrides

```yaml
contacts:
  - id: "447911123456@s.whatsapp.net"
    mode: auto           # auto | approve | silent
    priority: high
    notes: "My manager. Be professional. Prefer short replies."

  - id: "Mum"            # matches WhatsApp display name
    mode: auto
    notes: "Be warm. She asks about weekend plans a lot."
```

### `config/classifiers.yaml` — intent rules

Add keyword patterns to classify messages without calling the LLM:

```yaml
rules:
  - label: urgent
    priority: high
    patterns:
      - "\\burgent\\b"
      - "call me now"
```

### `config/blocklist.yaml` — banned phrases

Phrases that must never appear in a generated reply:

```yaml
phrases:
  - "as an ai"
  - "i'm a language model"
  - "how can i assist you"
```

---

## Useful commands

```bash
make run          # start the agent
make bridge       # start the WhatsApp bridge
make start        # start both in tmux
make test         # run all 51 tests
make test-fast    # stop at first failure
make lint         # ruff check
make format       # ruff format

# dry run — pipeline runs but nothing is sent
python agent.py --silent

# custom config directory
python agent.py --config /path/to/my-config/
```

---

## Viewing logs

Logs are written to `logs/agent.jsonl` (JSON Lines):

```bash
# Pretty-print all logs
cat logs/agent.jsonl | python -m json.tool

# Just errors
grep '"level":"error"' logs/agent.jsonl | python -m json.tool

# See what each message was classified as
grep "message_classified" logs/agent.jsonl | python3 -c "
import sys, json
for line in sys.stdin:
    d = json.loads(line)
    print(d.get('label'), '|', d.get('priority'), '|', d.get('source'))
"

# Filter by contact JID
grep '447911123456' logs/agent.jsonl
```

---

## Querying the database

```bash
sqlite3 data/agent.db
```

```sql
-- Recent pipeline runs with outcomes
SELECT m.body, pr.classification, pr.final_action, pr.generated_reply
FROM pipeline_runs pr
JOIN messages m ON pr.message_id = m.id
ORDER BY pr.started_at DESC
LIMIT 20;

-- Messages by contact
SELECT direction, body, created_at
FROM messages
WHERE contact_id = '447911123456@s.whatsapp.net'
ORDER BY created_at DESC
LIMIT 50;

-- Held replies (validation failed or quiet hours)
SELECT * FROM pipeline_runs WHERE final_action = 'held';
```

---

## Running as a system service (systemd)

```bash
sudo cp systemd/whatsapp-agent.service /etc/systemd/system/whatsapp-agent@.service

# Replace YOUR_USERNAME with your Linux username
sudo systemctl enable whatsapp-agent@YOUR_USERNAME
sudo systemctl start whatsapp-agent@YOUR_USERNAME

# Follow logs
journalctl -u whatsapp-agent@YOUR_USERNAME -f
```

You'll also want a service for the bridge. Copy the service file, rename it
`whatsapp-bridge@.service`, and change `ExecStart` to:
```
ExecStart=/home/%i/.nvm/versions/node/v22.14.0/bin/node /home/%i/whatsapp-agent/whatsapp-bridge/index.js
```

---

## Docker (optional)

```bash
docker-compose up

# First run — watch for the QR code
docker-compose logs -f bridge
```

Session is persisted in `whatsapp-bridge/auth_data/` on the host.

---

## Project structure

```
whatsapp-agent/
├── agent.py                    # Entry point — run this
├── config/
│   ├── agent_config.yaml       # Main settings
│   ├── persona.yaml            # Your voice and rules  ← edit this first
│   ├── contacts.yaml           # Per-contact overrides
│   ├── classifiers.yaml        # Intent classification rules
│   └── blocklist.yaml          # Banned phrases
├── pipeline/
│   ├── stage_1_message.py      # Ingest + deduplicate
│   ├── stage_2_classify.py     # Intent classification
│   ├── stage_3_context.py      # Prompt assembly
│   ├── stage_4_llm.py          # Ollama call
│   ├── stage_5_validate.py     # Quality gate
│   ├── stage_6_reply.py        # Send / approve / skip
│   └── runner.py               # Orchestrator
├── adapters/
│   ├── base.py                 # WhatsAppAdapter ABC
│   └── webjs_bridge.py         # whatsapp-web.js adapter
├── services/
│   ├── ollama_client.py        # Async Ollama HTTP client
│   └── config_loader.py        # YAML → typed dataclasses
├── db/
│   ├── database.py             # SQLite connection + migrations
│   ├── queries.py              # All DB queries
│   └── migrations/001_initial.sql
├── cli/
│   └── approval.py             # Rich terminal approval prompt
├── utils/
│   ├── text.py                 # Token estimate, language detect
│   └── retry.py                # Exponential backoff
├── whatsapp-bridge/
│   └── index.js                # Node.js bridge (SSE + POST /send)
├── tests/                      # 51 tests, one file per stage
├── data/                       # SQLite DB (gitignored)
├── logs/                       # JSON log file (gitignored)
└── Makefile
```

---

## Troubleshooting

**"Cannot reach WhatsApp bridge at http://localhost:3000"**
Start the bridge first: `make bridge`

**"Ollama not reachable"**
Run `ollama serve`. Check available models: `ollama list`

**QR code won't appear / won't scan**
- Delete `whatsapp-bridge/auth_data/` and restart the bridge for a fresh QR
- Make sure your phone has "Linked Devices" available (personal account, not Business API)
- If the QR is garbled in the terminal, try a larger terminal window or a different font

**"node: command not found" when running make bridge**
Your PATH doesn't include nvm's node. Run:
```bash
export PATH="$HOME/.nvm/versions/node/v22.14.0/bin:$PATH"
```
Then add it permanently to `~/.bashrc` or `~/.zshrc`.

**Replies sound like a chatbot**
Edit `config/persona.yaml`. Be very specific about your tone. Add more `style_examples`
using real phrases you actually type. Add notes about each contact in `config/contacts.yaml`.

**Messages not classified correctly**
Check the log: `grep "message_classified" logs/agent.jsonl`
Then edit `config/classifiers.yaml` to add or adjust keyword patterns.

**Validation keeps failing / replies held**
Check what's failing: `grep "validation_failed" logs/agent.jsonl`
Common causes: LLM adding "As an AI..." phrases (add to blocklist), reply too long (tune
`max_tokens` in `agent_config.yaml`).
# whatsapp-assistant-agent
