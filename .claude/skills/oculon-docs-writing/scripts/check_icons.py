#!/usr/bin/env python3
"""Check that every page in the visible docs tabs has a valid Lucide icon.

Mintlify renders an invalid or deprecated icon name as a blank space, so a typo
or an old Lucide alias (e.g. `circle-help`, `history`, `gear`) silently drops the
icon from the sidebar and cards. This script checks frontmatter `icon:` values
and `icon="..."` attributes on Cards against the current Lucide icon list.

Usage (from the repo root):
    python3 .claude/skills/oculon-docs-writing/scripts/check_icons.py [files...]

With no arguments it checks every page in the Concepts, How to guides, and
Integrations tabs of docs.json. In Concepts, pages inside a sidebar group need
a valid icon and top-level pages must not have one. Exits 1 on any problem.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

LUCIDE_TAGS = "https://unpkg.com/lucide-static@latest/tags.json"
TABS = {"Concepts", "How to guides", "Integrations"}
# Mintlify bundles an older Lucide release. These names are valid upstream but
# either render blank in Mintlify (too new) or only exist under an older name.
TOO_NEW = {"rotate-ccw-clock": "clock-fading", "triangle-exclamation-point": "triangle-alert"}
OLD_OK = {"triangle-alert"}


def lucide_names():
    with urllib.request.urlopen(LUCIDE_TAGS, timeout=20) as r:
        return set(json.load(r))


def nav_pages():
    """Return (path, nested) for every page in the checked tabs.

    In the Concepts tab, nested=True when the page sits inside a sidebar group
    (a group within a tab group) and needs an icon; nested=False for top-level
    pages, which must not have one (house rule since 2026-11-30). Outside
    Concepts (tab landing pages), nested=None and icons are optional.
    """
    nav = json.loads(Path("docs.json").read_text())["navigation"]
    pages = []

    def walk(x, depth, concepts):
        if isinstance(x, str):
            pages.append((x + ".mdx", (depth >= 2) if concepts else None))
        elif isinstance(x, dict):
            d = depth + 1 if "group" in x else depth
            for k in ("pages", "groups"):
                if k in x:
                    walk(x[k], d, concepts)
        elif isinstance(x, list):
            for i in x:
                walk(i, depth, concepts)

    for tab in nav.get("tabs", []):
        if tab.get("tab") in TABS:
            walk(tab, 0, tab.get("tab") == "Concepts")
    return pages


def check(f, name, valid, kind):
    if name in TOO_NEW:
        return [f"{f}: {kind} '{name}' renders blank in Mintlify; use '{TOO_NEW[name]}'"]
    if name not in valid and name not in OLD_OK:
        return [f"{f}: invalid {kind} '{name}'"]
    return []


def main():
    valid = lucide_names()
    files = [(f, None) for f in sys.argv[1:]] or nav_pages()
    problems = []
    for f, nested in files:
        path = Path(f)
        if not path.exists():
            problems.append(f"{f}: file not found")
            continue
        text = path.read_text()
        parts = text.split("---", 2)
        fm = parts[1] if len(parts) == 3 else ""
        m = re.search(r"^icon:\s*[\"']?([\w-]+)", fm, re.M)
        if not m:
            if nested:
                problems.append(f"{f}: page inside a sidebar group needs an icon")
        else:
            if nested is False:
                problems.append(f"{f}: top-level page should not have an icon")
            problems += check(f, m.group(1), valid, "icon")
        for ic in re.findall(r'icon="([\w-]+)"', text):
            problems += check(f, ic, valid, "card icon")
    if problems:
        print("\n".join(problems))
        sys.exit(1)
    print(f"All icons valid ({len(files)} files checked).")


if __name__ == "__main__":
    main()
