"""core/exporter.py — UTF-8 CSV 明细与 Markdown 汇总报告导出模块。"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Union

from core.models import SessionRecord, format_duration, ts_to_datetime_str
from core.store import ReadingStore


def _md_esc(text: str) -> str:
    return (text or "").replace("|", r"\|").replace("\r\n", " ").replace("\n", " ").strip()


def export_csv(
    store: ReadingStore,
    output_path: Union[str, Path],
    records: Optional[List[SessionRecord]] = None,
) -> Path:
    rows = records if records is not None else store.list_sessions()
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    headers = [
        "ID", "日期", "书名", "作者", "来源/格式", "开始时间", "结束时间",
        "时长(分钟)", "状态", "标签", "备注", "记录方式", "文件路径",
    ]
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for r in rows:
            writer.writerow([
                r.id or "", r.date_str, r.title, r.author, r.source_format,
                ts_to_datetime_str(r.start_ts), ts_to_datetime_str(r.end_ts),
                int(round(r.duration_sec / 60)), r.status, r.tags, r.notes,
                r.record_mode, r.book_path,
            ])
    return out


def export_markdown(
    store: ReadingStore,
    output_path: Union[str, Path],
    records: Optional[List[SessionRecord]] = None,
    scope_label: str = "全部记录",
) -> Path:
    rows = records if records is not None else store.list_sessions()
    stats = store.summary_stats()
    rankings = store.get_book_rankings("全部")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    scope_sec = sum(r.duration_sec for r in rows)
    lines = [
        "# 阅读记录汇总报告",
        "",
        f"- **导出时间**：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **统计范围**：{scope_label}（{len(rows)} 条记录，累计 {format_duration(scope_sec)}）",
        f"- **全局累计**：总时长 {format_duration(stats['total_sec'])} ｜ 本月 {format_duration(stats['month_sec'])} ｜ 书目数 {stats['book_count']} 本（已读完 {stats['completed_count']} / 未读完 {stats['ongoing_count']}） ｜ 连续阅读 {stats['current_streak']} 天",
        "",
        "## 一、阅读时长排行榜",
        "",
        "| 排名 | 书名 | 作者 | 状态 | 次数 | 累计时长 | 最近阅读 |",
        "| ---: | :--- | :--- | :--- | ---: | ---: | :--- |",
    ]
    if rankings:
        for b in rankings:
            lines.append(
                f"| {b['rank']} | {_md_esc(b['title'])} | {_md_esc(b['author'] or '-')} | "
                f"{_md_esc(b['status'])} | {b['sessions']} | {format_duration(b['total_sec'])} | {b['last_date']} |"
            )
    else:
        lines.append("| - | （暂无记录） | - | - | 0 | 0分钟 | - |")

    lines.extend([
        "",
        "## 二、阅读明细",
        "",
        "| 日期 | 书名 | 作者 | 来源/格式 | 时长 | 状态 | 标签 | 备注 |",
        "| :--- | :--- | :--- | :--- | ---: | :--- | :--- | :--- |",
    ])
    if rows:
        for r in rows:
            lines.append(
                f"| {r.date_str} | {_md_esc(r.title)} | {_md_esc(r.author or '-')} | "
                f"{_md_esc(r.source_format or '-')} | {format_duration(r.duration_sec)} | "
                f"{_md_esc(r.status)} | {_md_esc(r.tags or '-')} | {_md_esc(r.notes or '-')} |"
            )
    else:
        lines.append("| - | （暂无记录） | - | - | 0分钟 | - | - | - |")

    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
