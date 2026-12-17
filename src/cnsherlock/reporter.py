from __future__ import annotations

import csv
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from jinja2 import Environment, FileSystemLoader, Template

from cnsherlock.models import CheckStatus, STATUS_LABELS, ScanReport

TEMPLATES_DIR = Path(__file__).parent / "templates"


def export_json(report: ScanReport, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return output_path


def export_csv(report: ScanReport, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "站点ID",
                "站点名称",
                "分类",
                "探测轨道",
                "状态",
                "置信度",
                "耗时(ms)",
                "主页链接",
                "官方搜索链接",
                "候选数",
                "说明",
            ]
        )
        for item in report.results:
            writer.writerow(
                [
                    item.site_id,
                    item.site_name,
                    item.category,
                    item.track.value,
                    STATUS_LABELS.get(item.status, item.status.value),
                    item.confidence,
                    item.elapsed_ms,
                    item.profile_url or "",
                    item.manual_search_url or "",
                    len(item.candidates),
                    item.message,
                ]
            )
    return output_path


def export_markdown(report: ScanReport, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# cn-sherlock 查重与自查报告：`{report.query}`",
        "",
        f"- 生成时间：{report.generated_at}",
        f"- 辅助消歧词：{', '.join(report.keywords) if report.keywords else '无'}",
        f"- 检测站点总数：{report.total_sites}",
        f"- 汇总：已占用 {report.summary.get('found', 0)} ｜ 疑似重名 {report.summary.get('candidate', 0)} ｜ 需人工确认 {report.summary.get('manual_check', 0)} ｜ 未发现 {report.summary.get('not_found', 0)} ｜ 异常 {report.summary.get('error', 0)}",
        "",
        "| 平台 | 分类 | 轨道 | 状态 | 置信度 | 链接 / 复核 | 说明 |",
        "| :--- | :--- | :--- | :--- | ---: | :--- | :--- |",
    ]
    for item in report.results:
        status_label = STATUS_LABELS.get(item.status, item.status.value)
        links: list[str] = []
        if item.profile_url:
            links.append(f"[主页]({item.profile_url})")
        if item.manual_search_url:
            links.append(f"[官方搜索]({item.manual_search_url})")
        link_str = " / ".join(links) if links else "-"
        lines.append(
            f"| {item.site_name} | {item.category} | `{item.track.value}` | **{status_label}** | {item.confidence:.0f} | {link_str} | {item.message} |"
        )
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path


def _is_web_url(url: str | None) -> bool:
    if not url:
        return False
    try:
        parsed = urlsplit(url)
        return parsed.scheme in {"https", "http"} and bool(parsed.hostname)
    except ValueError:
        return False


def report_template() -> Template:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=True,
    )
    env.tests["web_url"] = _is_web_url
    return env.get_template("report.html.j2")


def render_html(report: ScanReport) -> str:
    return report_template().render(
        report=report,
        report_id=sha256(report.model_dump_json().encode("utf-8")).hexdigest(),
        status_labels={k.value: v for k, v in STATUS_LABELS.items()},
        CheckStatus=CheckStatus,
    )


def export_html(report: ScanReport, output_path: Path) -> Path:
    """渲染单文件离线可交互 HTML 报告页（零外部 CDN 依赖）。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    html = render_html(report)
    output_path.write_text(html, encoding="utf-8")
    return output_path
