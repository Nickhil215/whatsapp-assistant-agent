"""agent.py — Entry point. Start this and leave it running.

Usage:
    python agent.py
    python agent.py --config config/  # specify config directory
    python agent.py --silent           # override all modes to silent (dry run)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
from pathlib import Path

import structlog
from dotenv import load_dotenv
from rich.console import Console

from adapters.webjs_bridge import WebJSBridgeAdapter
from cli.approval import ApprovalPrompt
from db.database import Database
from db.queries import Queries
from pipeline.runner import PipelineRunner
from pipeline.stage_1_message import MessageIngester
from pipeline.stage_2_classify import Classifier
from pipeline.stage_3_context import ContextBuilder
from pipeline.stage_4_llm import LLMCaller
from pipeline.stage_5_validate import Validator
from pipeline.stage_6_reply import ReplyHandler
from services.config_loader import (
    load_blocklist,
    load_classifiers,
    load_config,
    load_contacts,
    load_persona,
)
from services.conversation_manager import ConversationManager
from services.ollama_client import OllamaClient

console = Console()
load_dotenv()


def _configure_logging(cfg_level: str, json_file: str, pretty: bool) -> None:
    level = getattr(logging, cfg_level.upper(), logging.INFO)
    Path(json_file).parent.mkdir(parents=True, exist_ok=True)

    processors = [
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=processors + [structlog.processors.JSONRenderer()],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    # File handler — always JSON
    file_handler = logging.FileHandler(json_file)
    file_handler.setLevel(level)

    # Terminal handler
    handlers: list[logging.Handler] = [file_handler]
    if pretty:
        from rich.logging import RichHandler
        rich_handler = RichHandler(console=console, rich_tracebacks=True)
        rich_handler.setLevel(level)
        handlers.append(rich_handler)

    logging.basicConfig(
        level=level,
        handlers=handlers,
        format="%(message)s",
    )


async def _run(config_dir: str, silent_override: bool) -> None:
    log = structlog.get_logger("agent")

    # ── Load all config ────────────────────────────────────────────────────────
    log.info("loading_config", config_dir=config_dir)
    cfg = load_config(config_dir)
    persona = load_persona(config_dir)
    contacts_cfg = load_contacts(config_dir)
    classifiers_cfg = load_classifiers(config_dir)
    blocklist_cfg = load_blocklist(config_dir)

    if silent_override:
        cfg.pipeline.default_mode = "silent"
        log.info("silent_override_active")

    # ── Init DB ────────────────────────────────────────────────────────────────
    db = Database.connect(cfg.database.path)
    queries = Queries(db.conn)
    log.info("database_opened", path=cfg.database.path)

    # ── Init Ollama ────────────────────────────────────────────────────────────
    ollama = OllamaClient(
        url=cfg.ollama.url,
        model=cfg.ollama.model,
        timeout_s=cfg.ollama.timeout_s,
        retries=cfg.ollama.retries,
    )
    if not await ollama.health_check():
        log.warning(
            "ollama_unreachable",
            url=cfg.ollama.url,
            hint="Make sure Ollama is running: ollama serve",
        )
        console.print(
            f"[yellow]WARNING: Ollama not reachable at {cfg.ollama.url}. "
            "LLM stages will fail until it's available.[/yellow]"
        )

    # ── Init adapter ───────────────────────────────────────────────────────────
    adapter = WebJSBridgeAdapter(
        bridge_url=cfg.bridge.url,
        sse_timeout=cfg.bridge.sse_timeout_s,
    )

    # ── Build pipeline ─────────────────────────────────────────────────────────
    approval_lock = asyncio.Lock()
    approval_prompt = ApprovalPrompt()

    ingester = MessageIngester(queries, cfg, persona, contacts_cfg)
    classifier = Classifier(classifiers_cfg, ollama, queries)
    context_builder = ContextBuilder(queries, cfg, persona)
    llm_caller = LLMCaller(ollama, cfg)
    validator = Validator(blocklist_cfg)
    reply_handler = ReplyHandler(adapter, queries, cfg, approval_prompt, approval_lock)

    runner = PipelineRunner(
        ingester=ingester,
        classifier=classifier,
        context_builder=context_builder,
        llm_caller=llm_caller,
        validator=validator,
        reply_handler=reply_handler,
        queries=queries,
    )

    # ── Init Conversation Manager ─────────────────────────────────────────────
    async def _process_burst(messages):
        ctx = await runner.process(messages)
        # Handle media canned reply here if the burst was skipped for that reason
        if ctx.skip_reason == "media_only":
            canned = cfg.pipeline.media_canned_reply
            if canned and ctx.contact_mode != "silent":
                try:
                    await adapter.send(ctx.messages[0].sender_id, canned)
                    log.info("canned_reply_sent", to=ctx.messages[0].sender_id)
                except Exception as exc:
                    log.error("canned_reply_failed", error=str(exc))

    manager = ConversationManager(
        process_callback=_process_burst,
        quiet_period_s=cfg.pipeline.burst_quiet_period_s if hasattr(cfg.pipeline, 'burst_quiet_period_s') else 5.0
    )

    # ── Connect to bridge ──────────────────────────────────────────────────────
    while True:
        try:
            await adapter.connect()
            break
        except ConnectionError as exc:
            log.warning("bridge_not_ready", error=str(exc), retry_in=cfg.bridge.reconnect_delay_s)
            console.print(
                f"[yellow]Bridge not ready ({exc}). "
                f"Retrying in {cfg.bridge.reconnect_delay_s}s...[/yellow]"
            )
            await asyncio.sleep(cfg.bridge.reconnect_delay_s)

    console.print(
        f"\n[bold green]WhatsApp Agent running.[/bold green] "
        f"Mode: [cyan]{cfg.pipeline.default_mode}[/cyan]  "
        f"Model: [cyan]{cfg.ollama.model}[/cyan]\n"
    )
    log.info("agent_started", mode=cfg.pipeline.default_mode, model=cfg.ollama.model)

    # ── Main loop ──────────────────────────────────────────────────────────────
    async for raw_msg in adapter.listen():
        await manager.add_message(raw_msg)


def main() -> None:
    parser = argparse.ArgumentParser(description="WhatsApp AI Agent")
    parser.add_argument(
        "--config", default="config", help="Path to config directory (default: config/)"
    )
    parser.add_argument(
        "--silent",
        action="store_true",
        help="Override all modes to silent (dry run — no messages sent)",
    )
    args = parser.parse_args()

    cfg_raw = load_config(args.config)
    _configure_logging(
        cfg_raw.logging.level,
        cfg_raw.logging.json_file,
        cfg_raw.logging.pretty_terminal,
    )

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def _shutdown(sig, frame):
        console.print(f"\n[yellow]Received {signal.Signals(sig).name}. Shutting down...[/yellow]")
        for task in asyncio.all_tasks(loop):
            task.cancel()
        loop.stop()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        loop.run_until_complete(_run(args.config, args.silent))
    except asyncio.CancelledError:
        pass
    finally:
        loop.close()
        console.print("[dim]Agent stopped.[/dim]")


if __name__ == "__main__":
    main()
