#!/usr/bin/env python3
# echo-void 是接受石沉大海，feedback-lag 是把等待本身量化掉。
# 你无法控制别人是否回应，但你可以精确知道自己等了多久、等了多少次、void 率是多少。
# 这不是抱怨工具，是清醒工具。

import argparse
import sqlite3
import os
import sys
from datetime import datetime, timezone

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich import box

console = Console()

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "feedback_lag.db")

CATEGORIES = ["message", "report", "idea", "request", "other"]

QUALITY_LABELS = {
    1: "石沉大海式敷衍",
    2: "有回但没用",
    3: "还行",
    4: "有实质帮助",
    5: "超预期",
}


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                sent_at DATETIME NOT NULL,
                recipient TEXT,
                note TEXT,
                responded_at DATETIME,
                response_quality INTEGER,
                response_note TEXT,
                status TEXT NOT NULL DEFAULT 'waiting'
            )
        """)


def format_lag(sent_at_str, until_str=None):
    sent = datetime.fromisoformat(sent_at_str)
    until = datetime.fromisoformat(until_str) if until_str else datetime.now()
    delta = until - sent
    total_seconds = int(delta.total_seconds())
    if total_seconds < 0:
        return "0分钟"
    minutes = total_seconds // 60
    hours = total_seconds // 3600
    days = total_seconds // 86400
    if minutes < 60:
        return f"{minutes}分钟"
    elif hours < 24:
        return f"{hours}小时{(minutes % 60)}分钟"
    else:
        return f"{days}天{(hours % 24)}小时"


def format_lag_short(sent_at_str):
    sent = datetime.fromisoformat(sent_at_str)
    now = datetime.now()
    delta = now - sent
    total_seconds = int(delta.total_seconds())
    minutes = total_seconds // 60
    hours = total_seconds // 3600
    days = total_seconds // 86400
    if minutes < 60:
        return f"{minutes}分钟前", "green"
    elif hours < 24:
        return f"{hours}小时前", "green"
    elif days < 1:
        return f"{hours}小时前", "green"
    elif days <= 3:
        return f"{days}天{hours % 24}小时", "yellow"
    elif days <= 7:
        return f"{days}天{hours % 24}小时", "red"
    else:
        return f"{days}天{hours % 24}小时", "bold red"


def stars(quality):
    if quality is None:
        return ""
    return "★" * quality + "☆" * (5 - quality)


def cmd_add(args):
    console.print(Panel("[bold cyan]记录一条发出去的东西[/bold cyan]", expand=False))

    title = ""
    while not title.strip():
        title = console.input("[bold]Title[/bold] (必填): ").strip()
        if not title:
            console.print("[red]Title 不能为空[/red]")

    console.print("\n[bold]Category:[/bold]")
    for i, cat in enumerate(CATEGORIES, 1):
        console.print(f"  {i}. {cat}")
    category = None
    while category is None:
        choice = console.input("选择编号 [1-5]: ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(CATEGORIES):
            category = CATEGORIES[int(choice) - 1]
        else:
            console.print("[red]请输入 1-5 的数字[/red]")

    recipient = console.input("\n[bold]Recipient[/bold] (可选，回车跳过): ").strip() or None
    note = console.input("[bold]Note[/bold] (可选，回车跳过): ").strip() or None
    sent_at = datetime.now().isoformat(timespec="seconds")

    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO items (title, category, sent_at, recipient, note, status) VALUES (?,?,?,?,?,?)",
            (title, category, sent_at, recipient, note, "waiting"),
        )
        item_id = cur.lastrowid

    console.print(f"\n[green]✓ 已记录[/green] [bold]#{item_id}[/bold]: {title}")
    console.print(f"  发出时间: {sent_at}\n")

    cmd_list(argparse.Namespace(all=False))


def cmd_list(args):
    show_all = getattr(args, "all", False)

    with get_conn() as conn:
        if show_all:
            rows = conn.execute(
                "SELECT * FROM items ORDER BY CASE status WHEN 'waiting' THEN 0 WHEN 'responded' THEN 1 ELSE 2 END, sent_at ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM items WHERE status='waiting' ORDER BY sent_at ASC"
            ).fetchall()

    if not rows:
        console.print("[dim]没有记录。[/dim]" if show_all else "[dim]没有等待中的记录。[/dim]")
        return

    table = Table(box=box.ROUNDED, show_header=True, header_style="bold cyan")
    table.add_column("ID", style="dim", width=4)
    table.add_column("Title", min_width=20)
    table.add_column("Category", width=9)
    table.add_column("Recipient", width=12)
    table.add_column("Sent", width=12)
    table.add_column("Lag", width=14)
    table.add_column("Status", width=10)

    # Sort waiting by lag descending, others at bottom
    waiting = [r for r in rows if r["status"] == "waiting"]
    others = [r for r in rows if r["status"] != "waiting"]
    waiting_sorted = sorted(waiting, key=lambda r: r["sent_at"])
    waiting_sorted.reverse()
    sorted_rows = waiting_sorted + others

    for row in sorted_rows:
        status = row["status"]
        sent_fmt = datetime.fromisoformat(row["sent_at"]).strftime("%m-%d %H:%M")

        if status == "waiting":
            lag_text, lag_color = format_lag_short(row["sent_at"])
            lag_display = Text(lag_text, style=lag_color)
            status_display = Text("waiting", style="yellow")
            title_display = Text(row["title"])
            recipient_display = Text(row["recipient"] or "—")
        elif status == "responded":
            lag_text = format_lag(row["sent_at"], row["responded_at"])
            lag_display = Text(lag_text, style="dim")
            q = row["response_quality"]
            status_display = Text(f"✓ {stars(q)}", style="green")
            title_display = Text(row["title"])
            recipient_display = Text(row["recipient"] or "—")
        else:  # void
            lag_display = Text("void", style="dim")
            status_display = Text("void", style="dim")
            title_display = Text(row["title"], style="dim strike")
            recipient_display = Text(row["recipient"] or "—", style="dim")
            sent_fmt = Text(sent_fmt, style="dim")  # type: ignore

        table.add_row(
            str(row["id"]),
            title_display,
            row["category"],
            recipient_display,
            sent_fmt if isinstance(sent_fmt, str) else sent_fmt,
            lag_display,
            status_display,
        )

    title_text = "全部记录" if show_all else "等待回应中"
    console.print(Panel(table, title=f"[bold]{title_text}[/bold]", expand=False))


def cmd_respond(args):
    item_id = args.id
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        if not row:
            console.print(f"[red]找不到 ID={item_id} 的记录[/red]")
            sys.exit(1)
        if row["status"] == "responded":
            console.print(f"[yellow]这条记录已经标记为已响应了[/yellow]")
            sys.exit(0)

    lag_str = format_lag(row["sent_at"])
    console.print(Panel(
        f"[bold]{row['title']}[/bold]\n"
        f"  类别: {row['category']}\n"
        f"  发给: {row['recipient'] or '—'}\n"
        f"  发出: {row['sent_at']}\n"
        f"  已等待: [yellow]{lag_str}[/yellow]",
        title="[cyan]标记收到回应[/cyan]",
        expand=False,
    ))

    console.print("\n[bold]回应质量:[/bold]")
    for k, v in QUALITY_LABELS.items():
        console.print(f"  {k}. {v}")

    quality = None
    while quality is None:
        q_input = console.input("评分 [1-5]: ").strip()
        if q_input.isdigit() and 1 <= int(q_input) <= 5:
            quality = int(q_input)
        else:
            console.print("[red]请输入 1-5[/red]")

    response_note = console.input("[bold]回应简述[/bold] (可选): ").strip() or None
    responded_at = datetime.now().isoformat(timespec="seconds")
    final_lag = format_lag(row["sent_at"], responded_at)

    with get_conn() as conn:
        conn.execute(
            "UPDATE items SET responded_at=?, response_quality=?, response_note=?, status='responded' WHERE id=?",
            (responded_at, quality, response_note, item_id),
        )

    console.print(f"\n[green]✓ 已更新[/green]  等待时间: [bold]{final_lag}[/bold]")

    quality_comments = {
        5: "终于等到了一个好的。",
        4: "这次值了。",
        3: "还行，至少有回。",
        2: "等了这么久，就给这个？",
        1: "等了这么久就这？",
    }
    console.print(f"\n[italic dim]{quality_comments[quality]}[/italic dim]")


def cmd_void(args):
    item_id = args.id
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        if not row:
            console.print(f"[red]找不到 ID={item_id} 的记录[/red]")
            sys.exit(1)
        if row["status"] == "void":
            console.print("[yellow]这条记录已经是 void 了[/yellow]")
            sys.exit(0)

    lag_str = format_lag(row["sent_at"])
    console.print(Panel(
        f"[bold]{row['title']}[/bold]\n"
        f"  类别: {row['category']}\n"
        f"  发给: {row['recipient'] or '—'}\n"
        f"  已等待: [red]{lag_str}[/red]",
        title="[red]标记为 void[/red]",
        expand=False,
    ))

    confirm = console.input("\n确认标记为永久沉底？[y/N]: ").strip().lower()
    if confirm != "y":
        console.print("[dim]已取消。[/dim]")
        return

    with get_conn() as conn:
        conn.execute("UPDATE items SET status='void' WHERE id=?", (item_id,))

    console.print("\n[dim]又一个 void。[/dim]")


def cmd_stats(args):
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        waiting = conn.execute("SELECT COUNT(*) FROM items WHERE status='waiting'").fetchone()[0]
        responded = conn.execute("SELECT COUNT(*) FROM items WHERE status='responded'").fetchone()[0]
        void_count = conn.execute("SELECT COUNT(*) FROM items WHERE status='void'").fetchone()[0]

        avg_quality_row = conn.execute(
            "SELECT AVG(response_quality) FROM items WHERE status='responded' AND response_quality IS NOT NULL"
        ).fetchone()
        avg_quality = avg_quality_row[0]

        responded_rows = conn.execute(
            "SELECT sent_at, responded_at FROM items WHERE status='responded' AND responded_at IS NOT NULL"
        ).fetchall()

        top_waiting = conn.execute(
            "SELECT * FROM items WHERE status='waiting' ORDER BY sent_at ASC LIMIT 3"
        ).fetchall()

    avg_lag_str = "—"
    if responded_rows:
        total_lag_seconds = sum(
            (datetime.fromisoformat(r["responded_at"]) - datetime.fromisoformat(r["sent_at"])).total_seconds()
            for r in responded_rows
        )
        avg_seconds = int(total_lag_seconds / len(responded_rows))
        avg_hours = avg_seconds // 3600
        avg_days = avg_seconds // 86400
        if avg_days >= 1:
            avg_lag_str = f"{avg_days}天{avg_hours % 24}小时"
        else:
            avg_lag_str = f"{avg_hours}小时"

    void_rate = (void_count / total * 100) if total > 0 else 0

    if void_rate < 20:
        summary = "你的信号大多数都有回声。"
        summary_style = "green"
    elif void_rate <= 50:
        summary = "将近一半消失在虚空里。"
        summary_style = "yellow"
    else:
        summary = "大多数发出去的东西，只是在对空气说话。"
        summary_style = "red"

    table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
    table.add_column("Key", style="dim")
    table.add_column("Value", style="bold")

    table.add_row("总发出数量", str(total))
    table.add_row("等待中", f"[yellow]{waiting}[/yellow]")
    table.add_row("已响应", f"[green]{responded}[/green]  平均响应时间: {avg_lag_str}")
    table.add_row("Void", f"[red]{void_count}[/red]  void rate: {void_rate:.1f}%")
    table.add_row(
        "平均回应质量",
        f"{avg_quality:.1f} / 5.0  {stars(round(avg_quality)) if avg_quality else '—'}" if avg_quality else "—",
    )

    console.print(Panel(table, title="[bold cyan]统计面板[/bold cyan]", expand=False))

    if top_waiting:
        console.print("\n[bold]等待最久的 Top 3:[/bold]")
        for row in top_waiting:
            lag_str = format_lag(row["sent_at"])
            console.print(f"  [dim]#{row['id']}[/dim]  {row['title']}  [red]{lag_str}[/red]")

    console.print(f"\n[{summary_style}][italic]{summary}[/italic][/{summary_style}]")


def main():
    init_db()

    parser = argparse.ArgumentParser(
        prog="lag",
        description="feedback-lag — 把等待本身量化掉",
    )
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("add", help="记录一条发出去的东西")

    list_parser = subparsers.add_parser("list", help="列出等待中的记录")
    list_parser.add_argument("--all", action="store_true", help="显示全部包括已响应和 void")

    respond_parser = subparsers.add_parser("respond", help="标记收到回应")
    respond_parser.add_argument("id", type=int, help="记录 ID")

    void_parser = subparsers.add_parser("void", help="标记为永久沉底")
    void_parser.add_argument("id", type=int, help="记录 ID")

    subparsers.add_parser("stats", help="统计面板")

    args = parser.parse_args()

    if args.command == "add":
        cmd_add(args)
    elif args.command == "list":
        cmd_list(args)
    elif args.command == "respond":
        cmd_respond(args)
    elif args.command == "void":
        cmd_void(args)
    elif args.command == "stats":
        cmd_stats(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
