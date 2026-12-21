#!/usr/bin/env python3
"""Génère les cartes projets du README à partir des dépôts épinglés sur le profil.

- Projets affichés : les dépôts épinglés (jusqu'à `max`), sinon la liste `fallback`.
- Textes : `overrides` (projects.json) si présent, sinon la description et les topics GitHub.
- Sortie : assets/projects/<depot>.svg et le bloc entre les marqueurs du README.

Variables d'environnement : GITHUB_TOKEN (ou GH_TOKEN) pour l'API GraphQL.
"""
import base64
import json
import os
import re
import sys
import urllib.request
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = json.load(open(os.path.join(ROOT, "scripts", "projects.json"), encoding="utf-8"))
OUT = os.path.join(ROOT, "assets", "projects")
README = os.path.join(ROOT, "README.md")
FONT = os.path.join(ROOT, "assets", "fonts", "Geologica-subset.woff2")
START, END = "<!-- projets:debut -->", "<!-- projets:fin -->"

# Style A · Topologie
BG, INK, MUTED, FIBRE, EDGE, CHIP = "#F2F5F8", "#14202B", "#56677A", "#0A7EA8", "#D3DCE4", "#C9D3DC"
W, H = 430, 262

FIELDS = """name description url stargazerCount isArchived
  primaryLanguage { name }
  languages(first: 3, orderBy: {field: SIZE, direction: DESC}) { nodes { name } }
  repositoryTopics(first: 6) { nodes { topic { name } } }"""


def graphql(query, variables):
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN manquant")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    errors = [e for e in data.get("errors", []) if e.get("type") != "NOT_FOUND"]
    if errors:
        sys.exit(f"Erreur GraphQL : {errors}")
    return data["data"]


def fetch_repos():
    login = CONF["login"]
    q = f"""query($login: String!, $n: Int!) {{ user(login: $login) {{
      pinnedItems(first: $n, types: REPOSITORY) {{ nodes {{ ... on Repository {{ {FIELDS} }} }} }} }} }}"""
    pinned = graphql(q, {"login": login, "n": CONF.get("max", 6)})["user"]["pinnedItems"]["nodes"]
    if pinned:
        return pinned
    repos = []
    for name in CONF.get("fallback", []):
        q = f"query($o: String!, $r: String!) {{ repository(owner: $o, name: $r) {{ {FIELDS} }} }}"
        repo = graphql(q, {"o": login, "r": name})["repository"]
        if repo:
            repos.append(repo)
    return repos


def wrap(text, width, max_lines):
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: width - 1].rstrip(" ,.;:") + "…"
    return lines


def text(x, y, s, size, fill, weight, anchor="start", extra=""):
    return (f'<text x="{x}" y="{y}" font-family="Geo, system-ui, sans-serif" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" {extra}>{escape(s)}</text>')


def card(repo, font_css):
    o = CONF.get("overrides", {}).get(repo["name"], {})
    kind = o.get("kind") or (repo["primaryLanguage"] or {}).get("name") or "Projet"
    desc = o.get("description") or repo["description"] or "Pas encore de description."
    tags = o.get("tags") or [t["topic"]["name"] for t in repo["repositoryTopics"]["nodes"]] \
        or [l["name"] for l in repo["languages"]["nodes"]]
    b = [f'<rect x=".5" y=".5" width="{W-1}" height="{H-1}" rx="16" fill="{BG}" stroke="{EDGE}"/>',
         text(30, 44, kind, 13, FIBRE, 600),
         text(29, 82, repo["name"], min(32, round(370 / (len(repo["name"]) * 0.62), 1)), INK, 800,
              extra='letter-spacing="-1"')]
    if repo["stargazerCount"]:
        b.append(text(W - 30, 44, f"★ {repo['stargazerCount']}", 13, MUTED, 600, "end"))
    for i, line in enumerate(wrap(desc, 46, 4)):
        b.append(text(30, 116 + i * 21, line, 14, MUTED, 400))
    x = 30
    for tag in tags[:5]:
        w = len(tag) * 7.3 + 22
        if x + w > W - 24:
            break
        b.append(f'<rect x="{x}" y="212" width="{w}" height="26" rx="7" fill="#FFFFFF" stroke="{CHIP}"/>')
        b.append(text(x + w / 2, 229, tag, 12.5, INK, 500, "middle"))
        x += w + 8
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
            f'role="img" aria-label="{escape(repo["name"])}"><title>{escape(repo["name"])}</title>'
            f'<style>{font_css}</style>{"".join(b)}</svg>'), desc


def main():
    repos = [r for r in fetch_repos() if r and not r["isArchived"]]
    if not repos:
        sys.exit("Aucun projet à afficher : README inchangé.")
    b64 = base64.b64encode(open(FONT, "rb").read()).decode()
    font_css = (f"@font-face{{font-family:'Geo';src:url(data:font/woff2;base64,{b64}) "
                f"format('woff2');font-weight:300 900}}")
    os.makedirs(OUT, exist_ok=True)
    keep, links = set(), []
    for repo in repos:
        slug = re.sub(r"[^a-z0-9]+", "-", repo["name"].lower()).strip("-")
        svg, desc = card(repo, font_css)
        open(os.path.join(OUT, f"{slug}.svg"), "w", encoding="utf-8").write(svg)
        keep.add(f"{slug}.svg")
        alt = escape(f"{repo['name']} : {desc}", {'"': "&quot;"})
        links.append(f'  <a href="{repo["url"]}"><img src="assets/projects/{slug}.svg" width="49%" alt="{alt}"/></a>')
    for f in os.listdir(OUT):
        if f.endswith(".svg") and f not in keep:
            os.remove(os.path.join(OUT, f))
    block = f'{START}\n<p align="center">\n' + "\n".join(links) + f"\n</p>\n{END}"
    readme = open(README, encoding="utf-8").read()
    if START not in readme or END not in readme:
        sys.exit("Marqueurs introuvables dans le README.")
    readme = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block, readme, flags=re.S)
    open(README, "w", encoding="utf-8").write(readme)
    print("Projets :", ", ".join(r["name"] for r in repos))


if __name__ == "__main__":
    main()
