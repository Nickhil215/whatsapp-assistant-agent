"""Rich-based terminal approval prompt for APPROVE mode."""

from __future__ import annotations

import asyncio
import os
import subprocess
import tempfile

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.text import Text

from pipeline.context import PipelineContext

console = Console()


class ApprovalPrompt:
    """Handles the interactive terminal loop for APPROVE mode."""

    async def prompt(
        self,
        ctx: PipelineContext,
        reply: str,
        triggered_by: str | None = None,
    ) -> tuple[str, str]:
        """Show the approval UI and return (action, final_text).

        Actions: "send" | "skip" | "regenerate"
        triggered_by: label of the approval trigger that forced this prompt, or None.
        """
        return await asyncio.get_event_loop().run_in_executor(
            None, self._blocking_prompt, ctx, reply, triggered_by
        )

    def _blocking_prompt(
        self,
        ctx: PipelineContext,
        reply: str,
        triggered_by: str | None = None,
    ) -> tuple[str, str]:
        msg = ctx.raw_message

        console.print()
        console.rule(f"[bold cyan]New message from {msg.sender_name}[/]")

        # Inbound message
        console.print(
            Panel(
                Text(msg.text or "[media]", style="white"),
                title=f"[dim]{msg.sender_id}[/]  [cyan]{msg.timestamp.strftime('%H:%M')}[/]",
                border_style="dim",
            )
        )

        # Classification info + trigger warning
        info = (
            f"  [dim]classification:[/] [yellow]{ctx.classification}[/]  "
            f"[dim]priority:[/] [yellow]{ctx.priority}[/]"
        )
        if triggered_by:
            info += f"  [bold red]⚠ approval trigger: {triggered_by}[/bold red]"
        else:
            info += f"  [dim]mode:[/] [yellow]{ctx.contact_mode}[/]"
        console.print(info)
        console.print()

        while True:
            # Generated reply
            console.print(
                Panel(
                    Text(reply, style="green"),
                    title="[bold green]Generated reply[/]",
                    border_style="green",
                )
            )

            console.print(
                "  [bold][[Enter]][/] send  "
                "[bold][e][/] edit  "
                "[bold][s][/] skip  "
                "[bold][r][/] regenerate"
            )

            choice = Prompt.ask("", default="").strip().lower()

            if choice == "":
                return "send", reply

            elif choice == "e":
                edited = self._open_in_editor(reply)
                if edited and edited.strip():
                    reply = edited.strip()
                    console.print("[dim]Edited reply:[/]")
                    console.print(Panel(Text(reply, style="green"), border_style="green"))
                    confirm = Prompt.ask("Send this?", choices=["y", "n"], default="y")
                    if confirm == "y":
                        return "send", reply
                    # else loop back to show options again

            elif choice == "s":
                console.print("[dim]Skipped.[/]")
                return "skip", ""

            elif choice == "r":
                console.print("[dim]Regenerating...[/]")
                return "regenerate", ""

    def _open_in_editor(self, text: str) -> str:
        editor = os.environ.get("EDITOR", "nano")
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False
        ) as f:
            f.write(text)
            fname = f.name
        try:
            subprocess.run([editor, fname], check=True)
            with open(fname) as f:
                return f.read()
        except Exception:
            return text
        finally:
            try:
                os.unlink(fname)
            except OSError:
                pass
