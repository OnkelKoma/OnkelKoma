"""Rebuild the free scripts section of README.md with fresh numbers.

Run by .github/workflows/stats.yml once a day. Needs only the Python standard library.

- Stars and release downloads come from the public GitHub API.
- Clones come from the traffic API, which needs TRAFFIC_TOKEN (a token with read access to the
  repos' Administration). GitHub keeps only the last 14 days, so every run saves the days it sees in
  stats/traffic.json and the totals add up from the day tracking started.
"""

import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

OWNER = "OnkelKoma"
ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
CONFIG = ROOT / "scripts.json"
HISTORY = ROOT / "stats" / "traffic.json"
START, END = "<!-- SCRIPTS:START -->", "<!-- SCRIPTS:END -->"
ACCENT = "a99bff"


def api(path, token):
    req = urllib.request.Request("https://api.github.com" + path, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": OWNER + "-profile-stats",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        print("  ! %s -> HTTP %s" % (path, e.code), file=sys.stderr)
        return None


def fmt(n):
    if n >= 10000:
        return "%dk" % round(n / 1000)
    if n >= 1000:
        return ("%.1fk" % (n / 1000)).replace(".0k", "k")
    return str(n)


def badge(label, value, color):
    q = lambda s: urllib.parse.quote(str(s).replace("-", "--").replace("_", "__"), safe="")
    return '<img src="https://img.shields.io/badge/%s-%s-%s?style=flat-square&labelColor=1b1b24" alt="%s: %s" />' % (
        q(label), q(value), color, html.escape(label), html.escape(str(value)))


def main():
    public_token = os.environ.get("GITHUB_TOKEN", "")
    traffic_token = os.environ.get("TRAFFIC_TOKEN", "")
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    history = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else {}
    if not traffic_token:
        print("TRAFFIC_TOKEN is not set: clones keep their saved totals.", file=sys.stderr)

    stats = {}
    for group in config["groups"]:
        for s in group["scripts"]:
            name = s["repo"]
            info = api("/repos/%s/%s" % (OWNER, name), public_token) or {}
            releases = api("/repos/%s/%s/releases?per_page=100" % (OWNER, name), public_token) or []
            downloads = sum(a.get("download_count", 0) for r in releases for a in r.get("assets", []))
            has_asset = any(r.get("assets") for r in releases if not r.get("draft"))

            saved = history.setdefault(name, {"clones": {}, "views": {}})
            if traffic_token:
                for kind in ("clones", "views"):
                    data = api("/repos/%s/%s/traffic/%s" % (OWNER, name, kind), traffic_token)
                    for day in (data or {}).get(kind, []):
                        # The newest day is still counting, so a later run overwrites it.
                        saved[kind][day["timestamp"][:10]] = [day["count"], day["uniques"]]

            stats[name] = {
                "stars": info.get("stargazers_count", 0),
                "downloads": downloads,
                "clones": sum(v[0] for v in saved["clones"].values()),
                "tracked": bool(saved["clones"]) or bool(traffic_token),
                "branch": info.get("default_branch", "main"),
                "has_asset": has_asset,
            }
            print("%-20s %s" % (name, stats[name]))

    HISTORY.parent.mkdir(exist_ok=True)
    HISTORY.write_text(json.dumps(history, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    block = render(config, stats)
    text = README.read_text(encoding="utf-8")
    if START not in text or END not in text:
        sys.exit("README.md is missing the %s / %s markers." % (START, END))
    text = re.sub(re.escape(START) + ".*?" + re.escape(END), lambda m: START + "\n" + block + "\n" + END, text, flags=re.S)
    README.write_text(text, encoding="utf-8")


def render(config, stats):
    scripts = [s for g in config["groups"] for s in g["scripts"]]
    total = lambda key: sum(stats[s["repo"]][key] for s in scripts)
    downloads, clones, stars = total("downloads"), total("clones"), total("stars")

    out = ['<p>']
    out.append("  " + badge("free scripts", len(scripts), ACCENT))
    if downloads:
        out.append("  " + badge("downloads", fmt(downloads), "3ddc78"))
    if any(stats[s["repo"]]["tracked"] for s in scripts):
        out.append("  " + badge("clones", fmt(clones), "6fe3ff"))
    out.append("  " + badge("stars", fmt(stars), "ffd23f"))
    out.append("  " + badge("license", "MIT", "8b8b99"))
    out.append("</p>")
    out.append("")

    for group in config["groups"]:
        out.append("### %s" % html.escape(group["title"]))
        out.append("")
        out.append("<table>")
        for s in group["scripts"]:
            out.append(row(s, stats[s["repo"]]))
        out.append("</table>")
        out.append("")

    out.append("<sub>Clones and downloads update once a day. Clones are counted since tracking started.</sub>")
    return "\n".join(out)


def row(s, st):
    repo = "https://github.com/%s/%s" % (OWNER, s["repo"])
    download = repo + "/releases/latest" if st["has_asset"] else "%s/archive/refs/heads/%s.zip" % (repo, st["branch"])
    name = html.escape(s["name"])
    new = ' <img src="https://img.shields.io/badge/NEW-ff4a6e?style=flat-square" alt="New" />' if s.get("new") else ""
    tags = " ".join("<code>%s</code>" % html.escape(t) for t in s.get("tags", []))
    links = ['<a href="%s"><b>Download</b></a>' % download, '<a href="%s">Source</a>' % repo]
    if s.get("docs"):
        links.append('<a href="%s">Docs</a>' % html.escape(s["docs"]))

    count = lambda n, word: "<b>%s</b> %s%s" % (fmt(n), word, "" if n == 1 else "s")
    numbers = []
    if st["downloads"]:
        numbers.append("⬇️ " + count(st["downloads"], "download"))
    numbers.append("📥 " + (count(st["clones"], "clone") if st["tracked"] else "<b>–</b> clones"))
    numbers.append("⭐ " + count(st["stars"], "star"))

    return "\n".join([
        "  <tr>",
        '    <td width="170" valign="top"><a href="%s"><img src="%s" width="170" alt="%s" /></a></td>' % (repo, html.escape(s["image"]), name),
        '    <td valign="top">',
        '      <a href="%s"><b>%s</b></a>%s<br/>' % (repo, name, new),
        "      %s<br/>" % html.escape(s["text"]),
        "      <sub>%s</sub><br/>" % tags,
        "      %s" % " · ".join(links),
        "    </td>",
        '    <td width="120" valign="top" nowrap><sub>%s</sub></td>' % "<br/>".join(numbers),
        "  </tr>",
    ])


if __name__ == "__main__":
    main()
