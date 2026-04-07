"""Load and validate all YAML configuration files into typed dataclasses."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


# ── Sub-configs ───────────────────────────────────────────────────────────────

@dataclass
class BridgeConfig:
    url: str = "http://localhost:3000"
    reconnect_delay_s: int = 5
    sse_timeout_s: int = 0


@dataclass
class OllamaConfig:
    url: str = "http://ollama-mobius-sales.mobiusdtaas.ai"
    model: str = "gpt-oss:120b"
    temperature: float = 0.5
    max_tokens: int = 500
    timeout_s: int = 60
    retries: int = 2
    temperature_overrides: dict[str, float] = field(default_factory=dict)


@dataclass
class QuietHours:
    start: str = "23:00"  # HH:MM
    end: str = "07:00"


@dataclass
class ApprovalTrigger:
    """A topic that forces APPROVE mode regardless of the contact's mode setting.

    match_in controls where patterns are searched:
      "message"  — only the inbound message text
      "reply"    — only the generated reply text
      "both"     — either one (default, most conservative)
    """
    label: str
    patterns: list[re.Pattern[str]]
    description: str = ""
    match_in: str = "both"   # "message" | "reply" | "both"


@dataclass
class PipelineConfig:
    default_mode: str = "auto"   # auto by default — only triggers force approve
    ignore_groups: bool = True
    media_canned_reply: str | None = "got it, I'll check this later"
    history_turns: int = 20
    max_context_tokens: int = 4096
    min_style_examples: int = 3
    quiet_hours: QuietHours | None = None
    approval_triggers: list[ApprovalTrigger] = field(default_factory=list)


@dataclass
class LoggingConfig:
    level: str = "INFO"
    json_file: str = "logs/agent.jsonl"
    pretty_terminal: bool = True


@dataclass
class DatabaseConfig:
    path: str = "data/agent.db"


@dataclass
class AgentConfig:
    bridge: BridgeConfig = field(default_factory=BridgeConfig)
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    pipeline: PipelineConfig = field(default_factory=PipelineConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)


# ── Persona ───────────────────────────────────────────────────────────────────

@dataclass
class PersonaConfig:
    name: str = "Agent"
    tone: str = "casual and clear"
    rules: list[str] = field(default_factory=list)
    style_examples: list[str] = field(default_factory=list)
    vip_contacts: list[str] = field(default_factory=list)
    auto_reply_contacts: list[str] = field(default_factory=list)
    ignore_contacts: list[str] = field(default_factory=list)


# ── Contacts ──────────────────────────────────────────────────────────────────

@dataclass
class ContactOverride:
    id: str
    mode: str = "approve"
    priority: str = "normal"
    notes: str | None = None


@dataclass
class ContactsConfig:
    contacts: list[ContactOverride] = field(default_factory=list)


# ── Classifiers ───────────────────────────────────────────────────────────────

@dataclass
class ClassifierRule:
    label: str
    patterns: list[re.Pattern[str]]
    priority: str = "normal"


@dataclass
class ClassifiersConfig:
    rules: list[ClassifierRule] = field(default_factory=list)
    llm_classification_prompt: str = 'Classify this message: "{message}". Reply with one word.'


# ── Blocklist ─────────────────────────────────────────────────────────────────

@dataclass
class BlocklistConfig:
    phrases: list[str] = field(default_factory=list)


# ── Loader ────────────────────────────────────────────────────────────────────

def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    with path.open() as f:
        return yaml.safe_load(f) or {}


def load_config(config_dir: str = "config") -> AgentConfig:
    base = Path(config_dir)
    raw = _load_yaml(base / "agent_config.yaml")

    bridge = BridgeConfig(**raw.get("bridge", {}))
    ollama_raw = raw.get("ollama", {})
    ollama = OllamaConfig(**ollama_raw)

    pipeline_raw = raw.get("pipeline", {})
    qh_raw = pipeline_raw.pop("quiet_hours", None)
    triggers_raw = pipeline_raw.pop("approval_triggers", [])
    pipeline = PipelineConfig(**pipeline_raw)
    if qh_raw:
        pipeline.quiet_hours = QuietHours(**qh_raw)
    pipeline.approval_triggers = [
        ApprovalTrigger(
            label=t["label"],
            description=t.get("description", ""),
            match_in=t.get("match_in", "both"),
            patterns=[re.compile(p, re.IGNORECASE) for p in t.get("patterns", [])],
        )
        for t in (triggers_raw or [])
    ]

    logging_cfg = LoggingConfig(**raw.get("logging", {}))
    database_cfg = DatabaseConfig(**raw.get("database", {}))

    return AgentConfig(
        bridge=bridge,
        ollama=ollama,
        pipeline=pipeline,
        logging=logging_cfg,
        database=database_cfg,
    )


def load_persona(config_dir: str = "config") -> PersonaConfig:
    raw = _load_yaml(Path(config_dir) / "persona.yaml")
    return PersonaConfig(
        name=raw.get("name", "Agent"),
        tone=raw.get("tone", ""),
        rules=raw.get("rules", []),
        style_examples=raw.get("style_examples", []),
        vip_contacts=raw.get("vip_contacts", []),
        auto_reply_contacts=raw.get("auto_reply_contacts", []),
        ignore_contacts=raw.get("ignore_contacts", []),
    )


def load_contacts(config_dir: str = "config") -> ContactsConfig:
    raw = _load_yaml(Path(config_dir) / "contacts.yaml")
    overrides = [
        ContactOverride(
            id=c["id"],
            mode=c.get("mode", "approve"),
            priority=c.get("priority", "normal"),
            notes=c.get("notes"),
        )
        for c in (raw.get("contacts") or [])
    ]
    return ContactsConfig(contacts=overrides)


def load_classifiers(config_dir: str = "config") -> ClassifiersConfig:
    raw = _load_yaml(Path(config_dir) / "classifiers.yaml")
    rules = []
    for r in raw.get("rules", []):
        compiled = [re.compile(p, re.IGNORECASE) for p in r.get("patterns", [])]
        rules.append(
            ClassifierRule(
                label=r["label"],
                patterns=compiled,
                priority=r.get("priority", "normal"),
            )
        )
    return ClassifiersConfig(
        rules=rules,
        llm_classification_prompt=raw.get(
            "llm_classification_prompt", 'Classify: "{message}"'
        ),
    )


def load_blocklist(config_dir: str = "config") -> BlocklistConfig:
    raw = _load_yaml(Path(config_dir) / "blocklist.yaml")
    return BlocklistConfig(phrases=raw.get("phrases", []))
