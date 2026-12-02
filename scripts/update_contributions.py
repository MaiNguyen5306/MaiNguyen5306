"""Render aggregate GitHub contribution activity as two themed SVGs."""

import argparse
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.error import URLError
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

PROFILE = "MaiNguyen5306"
SOURCE = f"https://github.com/users/{PROFILE}/contributions"
ASSETS = Path(__file__).resolve().parents[1] / "assets"
LEVELS = ("#D7DAB3", "#9FAA74", "#758D59", "#4A6644")
THEMES = {
    "light": ("#F0F0ED", "#24292F", "#57606A"),
    "dark": ("#21262D", "#E6EDF3", "#9198A1"),
}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class CalendarParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = {}
        self.counts = {}
        self.total = None
        self.capture_tag = None
        self.capture_key = None
        self.chunks = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "td" and "ContributionCalendar-day" in attrs.get("class", "").split():
            key = attrs["id"]
            if key in self.cells:
                raise ValueError("GitHub returned a duplicate calendar cell.")
            self.cells[key] = (date.fromisoformat(attrs["data-date"]), int(attrs["data-level"]))
        if tag == "tool-tip" and attrs.get("for", "").startswith("contribution-day-"):
            self.capture_tag, self.capture_key = tag, attrs["for"]
            self.chunks = []
        if tag == "h2" and attrs.get("id") == "js-contribution-activity-description":
            self.capture_tag, self.capture_key = tag, None
            self.chunks = []

    def handle_data(self, data):
        if self.capture_tag:
            self.chunks.append(data)

    def handle_endtag(self, tag):
        if tag != self.capture_tag:
            return
        label = " ".join("".join(self.chunks).split())
        if tag == "h2":
            match = re.fullmatch(r"([\d,]+) contributions? in the last year", label)
            if not match:
                raise ValueError("GitHub returned an unexpected calendar total label.")
            self.total = int(match[1].replace(",", ""))
        else:
            match = re.match(r"^(No|[\d,]+) contributions? on\b", label)
            if not match or self.capture_key in self.counts:
                raise ValueError("GitHub returned an invalid or duplicate daily count.")
            self.counts[self.capture_key] = 0 if match[1] == "No" else int(match[1].replace(",", ""))
        self.capture_tag = None


def fetch_calendar():
    request = Request(
        SOURCE,
        headers={"Accept-Language": "en", "User-Agent": f"{PROFILE}-contribution-calendar"},
    )
    with urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def read_calendar(html):
    parser = CalendarParser()
    parser.feed(html)
    parser.close()
    if parser.total is None or parser.cells.keys() != parser.counts.keys():
        raise ValueError("GitHub did not return a complete calendar and total.")
    days = sorted((day, level, parser.counts[key]) for key, (day, level) in parser.cells.items())
    if not 365 <= len(days) <= 372:
        raise ValueError(f"Unexpected calendar length: {len(days)}")
    for index, (day, level, count) in enumerate(days):
        if day != days[0][0] + timedelta(days=index) or not 0 <= level <= 4 or (level == 0) != (count == 0):
            raise ValueError(f"Invalid contribution entry for {day}.")
    if sum(count for _, _, count in days) != parser.total:
        raise ValueError("GitHub calendar total and daily sum differ. SVGs were left unchanged.")
    return days


def render(days, theme):
    inactive, heading, label = THEMES[theme]
    palette = (inactive, *LEVELS)
    start, end = days[0][0], days[-1][0]
    sunday = start - timedelta(days=(start.weekday() + 1) % 7)
    columns = (end - sunday).days // 7 + 1
    step, size, left, top = 14, 11, 38, 51
    width = left + (columns - 1) * step + size + 12
    height = 173
    total = sum(count for _, _, count in days)
    summary = f"{total:,} {'contribution' if total == 1 else 'contributions'} in the last year"

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        f'  <title id="title">{summary} · {PROFILE}</title>',
        f'  <desc id="desc">GitHub contribution calendar from {start} through {end}. Matcha green gets darker as contribution intensity increases.</desc>',
        '  <g font-family="system-ui, -apple-system, Segoe UI, sans-serif">',
        f'    <text x="12" y="19" fill="{heading}" font-size="15" font-weight="600">{summary}</text>',
        f'    <g fill="{label}" font-size="11">',
    ]
    for weekday, row in (("Mon", 1), ("Wed", 3), ("Fri", 5)):
        lines.append(f'      <text x="8" y="{top + row * step + 9}">{weekday}</text>')
    for day, _, _ in days:
        if day.day == 1:
            x = left + ((day - sunday).days // 7) * step
            if x + 23 <= width:
                lines.append(f'      <text x="{x}" y="{top - 9}">{MONTHS[day.month - 1]}</text>')
    lines.extend(['    </g>', '  </g>'])
    for day, level, count in days:
        week, row = divmod((day - sunday).days, 7)
        tooltip = escape(f"{day.isoformat()}: {count:,} {'contribution' if count == 1 else 'contributions'}")
        lines.append(
            f'  <rect x="{left + week * step}" y="{top + row * step}" width="{size}" height="{size}" rx="2" fill="{palette[level]}">'
            f'<title>{tooltip}</title></rect>'
        )
    legend_x = width - 105
    lines.append(f'  <g font-family="system-ui, sans-serif" font-size="11" fill="{label}">')
    lines.append(f'    <text x="{legend_x - 5}" y="158" text-anchor="end">Less</text>')
    for index, color in enumerate(palette):
        lines.append(f'    <rect x="{legend_x + index * step}" y="149" width="{size}" height="{size}" rx="2" fill="{color}"/>')
    lines.extend([f'    <text x="{legend_x + 73}" y="158">More</text>', '  </g>', '</svg>'])
    return "\n".join(lines) + "\n"


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument(
        "--expect-total",
        type=int,
        help="Verify the total against the signed-in native calendar for the displayed range before writing.",
    )
    args.add_argument("--check", action="store_true", help="Show the date range and aggregate total without writing SVGs.")
    options = args.parse_args()
    try:
        days = read_calendar(fetch_calendar())
        total = sum(count for _, _, count in days)
        print(f"GitHub calendar: {total:,} contributions for {days[0][0]}–{days[-1][0]}.")
        if options.expect_total is not None and total != options.expect_total:
            raise ValueError(f"The native calendar comparison failed. Expected {options.expect_total:,}.")
        if not options.check:
            images = {theme: render(days, theme) for theme in THEMES}
            for theme, svg in images.items():
                (ASSETS / f"contributions-{theme}.svg").write_text(svg, encoding="utf-8")
    except ValueError as error:
        args.exit(1, f"{error}\n")
    except (URLError, TimeoutError):
        args.exit(1, "Could not retrieve the public GitHub calendar. SVGs were left unchanged.\n")
    except (KeyError, TypeError, AttributeError):
        args.exit(1, "GitHub returned an unexpected calendar response. SVGs were left unchanged.\n")


if __name__ == "__main__":
    main()
