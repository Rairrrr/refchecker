#!/usr/bin/env python3
"""Audit RefChecker design-token contrast against WCAG AA."""

from __future__ import annotations

import argparse
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSS = ROOT / "web-ui" / "src" / "index.css"
DEFAULT_REPORT = ROOT / "docs" / "contrast-audit.md"


@dataclass(frozen=True)
class Color:
    r: float
    g: float
    b: float
    a: float = 1.0

    def clamped(self) -> "Color":
        return Color(
            min(1.0, max(0.0, self.r)),
            min(1.0, max(0.0, self.g)),
            min(1.0, max(0.0, self.b)),
            min(1.0, max(0.0, self.a)),
        )


@dataclass(frozen=True)
class Pairing:
    label: str
    fg: str
    bg: str
    required: float
    standard: str
    fix_target: str = "fg"


@dataclass(frozen=True)
class Result:
    theme: str
    pairing: Pairing
    fg_hex: str
    bg_hex: str
    ratio: float
    status: str
    suggestion: str


PAIRINGS: Tuple[Pairing, ...] = (
    Pairing("Body text on canvas", "--color-body", "--color-canvas", 4.5, "Body text"),
    Pairing("Body text on surface", "--color-body", "--color-surface-card", 4.5, "Body text"),
    Pairing("Ink display on canvas", "--color-ink", "--color-canvas", 3.0, "Large/display text"),
    Pairing("Ink display on surface", "--color-ink", "--color-surface-card", 3.0, "Large/display text"),
    Pairing("Muted text on canvas", "--color-muted", "--color-canvas", 4.5, "Body/meta text"),
    Pairing("Muted text on surface", "--color-muted", "--color-surface-card", 4.5, "Body/meta text"),
    Pairing("Verified status badge", "--color-status-verified", "--color-status-verified-bg", 4.5, "Badge text"),
    Pairing("Warning status badge", "--color-status-warning", "--color-status-warning-bg", 4.5, "Badge text"),
    Pairing("Error status badge", "--color-status-error", "--color-status-error-bg", 4.5, "Badge text"),
    Pairing("Unknown status badge", "--color-status-unknown", "--color-status-unknown-bg", 4.5, "Badge text"),
    Pairing("Primary link text on canvas", "--color-primary", "--color-canvas", 4.5, "Body text"),
    Pairing("Primary button fill against canvas", "--color-primary", "--color-canvas", 3.0, "UI component"),
    Pairing("On-primary text on primary button", "--color-on-primary", "--color-primary", 4.5, "Button text", "bg"),
    Pairing("Hairline border on canvas", "--color-hairline", "--color-canvas", 3.0, "UI component"),
)


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def extract_block(css: str, selector: str) -> str:
    match = re.search(rf"(?<![\w-]){re.escape(selector)}\s*\{{", css)
    if not match:
        raise ValueError(f"Could not find {selector} block")
    start = match.end()
    depth = 1
    i = start
    while i < len(css):
        if css[i] == "{":
            depth += 1
        elif css[i] == "}":
            depth -= 1
            if depth == 0:
                return css[start:i]
        i += 1
    raise ValueError(f"Unclosed {selector} block")


def extract_color_tokens(block: str) -> Dict[str, str]:
    return {
        name: value.strip()
        for name, value in re.findall(r"(--color-[\w-]+)\s*:\s*([^;]+);", block)
    }


def resolve_value(name: str, tokens: Dict[str, str], stack: Tuple[str, ...] = ()) -> str:
    if name in stack:
        raise ValueError(f"Circular var() chain: {' -> '.join(stack + (name,))}")
    if name not in tokens:
        raise KeyError(f"Missing token {name}")
    value = tokens[name].strip()

    def replace_var(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        parts = [part.strip() for part in inner.split(",", 1)]
        ref = parts[0]
        if ref in tokens:
            return resolve_value(ref, tokens, stack + (name,))
        if len(parts) == 2:
            return parts[1]
        raise KeyError(f"Missing token {ref} referenced by {name}")

    while "var(" in value:
        value = re.sub(r"var\(([^)]+)\)", replace_var, value).strip()
    return value


def parse_hex(value: str) -> Color:
    text = value.strip().lstrip("#")
    if len(text) == 3:
        r, g, b = (int(ch * 2, 16) for ch in text)
        a = 255
    elif len(text) == 4:
        r, g, b, a = (int(ch * 2, 16) for ch in text)
    elif len(text) == 6:
        r, g, b = (int(text[i : i + 2], 16) for i in (0, 2, 4))
        a = 255
    elif len(text) == 8:
        r, g, b, a = (int(text[i : i + 2], 16) for i in (0, 2, 4, 6))
    else:
        raise ValueError(f"Unsupported hex color: {value}")
    return Color(r / 255, g / 255, b / 255, a / 255)


def parse_channel(part: str) -> float:
    part = part.strip()
    if part.endswith("%"):
        return float(part[:-1]) / 100
    return float(part) / 255


def parse_alpha(part: str) -> float:
    part = part.strip()
    if part.endswith("%"):
        return float(part[:-1]) / 100
    return float(part)


def parse_rgb(value: str) -> Color:
    inner = value[value.find("(") + 1 : value.rfind(")")].strip()
    if "/" in inner:
        color_part, alpha_part = inner.split("/", 1)
        alpha = parse_alpha(alpha_part)
    else:
        color_part = inner
        alpha = 1.0
    parts = [part for part in re.split(r"[\s,]+", color_part.strip()) if part]
    if len(parts) != 3:
        raise ValueError(f"Unsupported rgb color: {value}")
    return Color(*(parse_channel(part) for part in parts), alpha).clamped()


def linear_to_srgb(channel: float) -> float:
    if channel <= 0.0031308:
        return 12.92 * channel
    return 1.055 * (channel ** (1 / 2.4)) - 0.055


def parse_oklch(value: str) -> Color:
    inner = value[value.find("(") + 1 : value.rfind(")")].strip()
    if "/" in inner:
        color_part, alpha_part = inner.split("/", 1)
        alpha = parse_alpha(alpha_part)
    else:
        color_part = inner
        alpha = 1.0
    parts = [part for part in re.split(r"\s+", color_part.strip()) if part]
    if len(parts) < 3:
        raise ValueError(f"Unsupported oklch color: {value}")

    lightness = parts[0]
    l_value = float(lightness[:-1]) / 100 if lightness.endswith("%") else float(lightness)
    chroma = 0.0 if parts[1] == "none" else float(parts[1])
    hue = 0.0 if parts[2] == "none" else float(parts[2].rstrip("deg"))
    a = chroma * math.cos(math.radians(hue))
    b = chroma * math.sin(math.radians(hue))

    l_ = l_value + 0.3963377774 * a + 0.2158037573 * b
    m_ = l_value - 0.1055613458 * a - 0.0638541728 * b
    s_ = l_value - 0.0894841775 * a - 1.2914855480 * b

    l = l_**3
    m = m_**3
    s = s_**3

    r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    blue = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return Color(linear_to_srgb(r), linear_to_srgb(g), linear_to_srgb(blue), alpha).clamped()


def parse_color(value: str) -> Color:
    value = value.strip()
    lower = value.lower()
    if lower.startswith("#"):
        return parse_hex(value)
    if lower.startswith("rgb(") or lower.startswith("rgba("):
        return parse_rgb(value)
    if lower.startswith("oklch("):
        return parse_oklch(value)
    raise ValueError(f"Unsupported color value: {value}")


def to_hex(color: Color) -> str:
    c = color.clamped()
    return "#{:02x}{:02x}{:02x}".format(
        round(c.r * 255),
        round(c.g * 255),
        round(c.b * 255),
    )


def composite(fg: Color, bg: Color) -> Color:
    fg = fg.clamped()
    bg = bg.clamped()
    alpha = fg.a + bg.a * (1 - fg.a)
    if alpha == 0:
        return Color(0, 0, 0, 0)
    return Color(
        (fg.r * fg.a + bg.r * bg.a * (1 - fg.a)) / alpha,
        (fg.g * fg.a + bg.g * bg.a * (1 - fg.a)) / alpha,
        (fg.b * fg.a + bg.b * bg.a * (1 - fg.a)) / alpha,
        alpha,
    ).clamped()


def srgb_to_linear(channel: float) -> float:
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def luminance(color: Color) -> float:
    c = color.clamped()
    return (
        0.2126 * srgb_to_linear(c.r)
        + 0.7152 * srgb_to_linear(c.g)
        + 0.0722 * srgb_to_linear(c.b)
    )


def contrast_ratio(fg: Color, bg: Color) -> float:
    if fg.a < 1:
        fg = composite(fg, bg)
    if bg.a < 1:
        bg = composite(bg, Color(1, 1, 1))
    l1 = luminance(fg)
    l2 = luminance(bg)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def mix(left: Color, right: Color, amount: float) -> Color:
    return Color(
        left.r * (1 - amount) + right.r * amount,
        left.g * (1 - amount) + right.g * amount,
        left.b * (1 - amount) + right.b * amount,
        left.a,
    ).clamped()


def suggest_color(fg: Color, bg: Color, required: float, target: str) -> str:
    base = bg if target == "bg" else fg
    other = fg if target == "bg" else bg
    base_lum = luminance(base)
    other_lum = luminance(other)
    target_color = Color(0, 0, 0) if other_lum > base_lum else Color(1, 1, 1)

    for step in range(1, 101):
        candidate = mix(base, target_color, step / 100)
        ratio = contrast_ratio(other, candidate) if target == "bg" else contrast_ratio(candidate, other)
        if ratio >= required:
            return to_hex(candidate)
    return to_hex(target_color)


def status_for(ratio: float, required: float) -> str:
    if ratio < required:
        return "FAIL"
    if ratio < required + 0.5:
        return "WARN"
    return "PASS"


def load_tokens(css_path: Path) -> Dict[str, Dict[str, Color]]:
    css = strip_comments(css_path.read_text(encoding="utf-8"))
    root_raw = extract_color_tokens(extract_block(css, ":root"))
    dark_raw = {**root_raw, **extract_color_tokens(extract_block(css, ".dark"))}

    themes: Dict[str, Dict[str, Color]] = {}
    for theme, raw_tokens in (("Light", root_raw), ("Dark", dark_raw)):
        colors = {}
        for name in raw_tokens:
            colors[name] = parse_color(resolve_value(name, raw_tokens))
        themes[theme] = colors
    return themes


def audit(themes: Dict[str, Dict[str, Color]]) -> List[Result]:
    results: List[Result] = []
    for theme, tokens in themes.items():
        for pairing in PAIRINGS:
            fg = tokens[pairing.fg]
            bg = tokens[pairing.bg]
            ratio = contrast_ratio(fg, bg)
            status = status_for(ratio, pairing.required)
            suggestion = ""
            if status == "FAIL":
                target_token = pairing.bg if pairing.fix_target == "bg" else pairing.fg
                target_color = suggest_color(fg, bg, pairing.required, pairing.fix_target)
                suggestion = f"`{target_token}` -> `{target_color}`"
            results.append(
                Result(
                    theme=theme,
                    pairing=pairing,
                    fg_hex=to_hex(fg),
                    bg_hex=to_hex(bg),
                    ratio=ratio,
                    status=status,
                    suggestion=suggestion,
                )
            )
    return results


def summarize(results: Iterable[Result]) -> Dict[str, int]:
    counts = {"total": 0, "pass": 0, "warn": 0, "fail": 0}
    for result in results:
        counts["total"] += 1
        counts[result.status.lower()] += 1
    return counts


def table_for(results: List[Result], theme: str) -> str:
    rows = [
        "| Pairing | Colors | Ratio | Required | Result |",
        "|---|---:|---:|---:|---|",
    ]
    for result in [item for item in results if item.theme == theme]:
        rows.append(
            "| {label} | `{fg}` on `{bg}` | {ratio:.2f}:1 | {required:.1f}:1 ({standard}) | {status} |".format(
                label=result.pairing.label,
                fg=result.fg_hex,
                bg=result.bg_hex,
                ratio=result.ratio,
                required=result.pairing.required,
                standard=result.pairing.standard,
                status=result.status,
            )
        )
    return "\n".join(rows)


def report(css_path: Path, results: List[Result]) -> str:
    all_counts = summarize(results)
    light_counts = summarize(item for item in results if item.theme == "Light")
    dark_counts = summarize(item for item in results if item.theme == "Dark")
    failures = [item for item in results if item.status == "FAIL"]

    lines = [
        "# RefChecker WCAG AA contrast audit",
        "",
        f"Generated by: `python scripts/check_contrast.py`",
        f"Source: `{css_path.as_posix()}`",
        "",
        "## Summary",
        "| Scope | Total pairings | Passing | Warning | Failing |",
        "|---|---:|---:|---:|---:|",
        f"| All themes | {all_counts['total']} | {all_counts['pass']} | {all_counts['warn']} | {all_counts['fail']} |",
        f"| Light | {light_counts['total']} | {light_counts['pass']} | {light_counts['warn']} | {light_counts['fail']} |",
        f"| Dark | {dark_counts['total']} | {dark_counts['pass']} | {dark_counts['warn']} | {dark_counts['fail']} |",
        "",
        "WARN means the pairing passes but is within 0.5 ratio points of the required threshold.",
        "",
        "## Light theme detailed table",
        table_for(results, "Light"),
        "",
        "## Dark theme detailed table",
        table_for(results, "Dark"),
        "",
        "## Failing pairings with suggested fixes",
    ]

    if failures:
        lines.extend(
            [
                "| Theme | Pairing | Current | Ratio | Required | Suggested token change |",
                "|---|---|---:|---:|---:|---|",
            ]
        )
        for result in failures:
            lines.append(
                "| {theme} | {label} | `{fg}` on `{bg}` | {ratio:.2f}:1 | {required:.1f}:1 | {suggestion} |".format(
                    theme=result.theme,
                    label=result.pairing.label,
                    fg=result.fg_hex,
                    bg=result.bg_hex,
                    ratio=result.ratio,
                    required=result.pairing.required,
                    suggestion=result.suggestion,
                )
            )
    else:
        lines.append("No failing pairings.")

    lines.extend(
        [
            "",
            "## Palette pressure points",
            "- `--color-primary` is doing two jobs: decorative orange shape on cream and readable text/link color. It passes UI-component contrast against cream, but fails normal body-text contrast in the light theme.",
            "- `--color-on-primary` white on Cursor orange does not clear 4.5:1 for normal button text unless the orange is darkened.",
            "- Hairlines are intentionally subtle; if they carry meaning or focus state, they need a darker light-theme token and a lighter dark-theme token.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit RefChecker CSS color token contrast.")
    parser.add_argument("--css", type=Path, default=DEFAULT_CSS)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--fail-on-aa", action="store_true")
    args = parser.parse_args()

    themes = load_tokens(args.css)
    results = audit(themes)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report(args.css, results), encoding="utf-8")

    counts = summarize(results)
    print(
        "Contrast audit: {total} pairings, {pass_} pass, {warn} warn, {fail} fail. Report: {report}".format(
            total=counts["total"],
            pass_=counts["pass"],
            warn=counts["warn"],
            fail=counts["fail"],
            report=args.report,
        )
    )
    if args.fail_on_aa and counts["fail"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
