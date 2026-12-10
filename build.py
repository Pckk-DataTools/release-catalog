"""Build the PCKK release catalog from GitHub's REST API."""

import argparse
import json
import os
import shutil
import subprocess
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from functools import partial
from html import escape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ORGANIZATIONS = ("Pckk-GIS", "Pckk-iRIC", "Pckk-DataTools")
ROOT = Path(__file__).resolve().parent
API = "https://api.github.com"
JST = timezone(timedelta(hours=9))


def github_list(path, *, token=None, collection=None, **params):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "PCKK-release-catalog",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    query = "".join(f"&{key}={quote(value, safe='')}" for key, value in params.items())
    page = 1
    while True:
        request = Request(f"{API}/{path}?per_page=100&page={page}{query}", headers=headers)
        for attempt in range(3):
            try:
                with urlopen(request, timeout=30) as response:
                    entries = json.load(response)
                    next_page = 'rel="next"' in response.headers.get("Link", "")
                break
            except HTTPError as error:
                if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                    raise RuntimeError(f"GitHub API: {path} (HTTP {error.code})") from error
                time.sleep(2 ** (attempt + 1))
            except (URLError, TimeoutError) as error:
                if attempt == 2:
                    raise RuntimeError(f"GitHub API: {path} ({error})") from error
                time.sleep(2 ** (attempt + 1))
        yield from entries[collection] if collection else entries
        if not next_page:
            return
        page += 1


def is_public(repo):
    return repo["visibility"] == "public" and repo["private"] is False


def collect(org, installation_token, preview_token=None):
    if installation_token:
        repos = github_list("installation/repositories", token=installation_token, collection="repositories")
    else:
        repos = github_list(
            f"orgs/{org}/repos",
            token=preview_token or os.environ.get("GH_TOKEN"),
            type="all" if preview_token else "public",
        )
    tools = []
    for repo in repos:
        if not (installation_token or preview_token) and not is_public(repo):
            continue
        if repo["owner"]["login"].casefold() != org.casefold():
            continue
        name = repo["name"]
        token = installation_token or preview_token or os.environ.get("GH_TOKEN")
        releases = [
            release for release in github_list(f"repos/{org}/{quote(name, safe='')}/releases", token=token)
            if release["draft"] is False and release["published_at"]
        ]
        releases.sort(key=lambda release: release["published_at"], reverse=True)
        tools.append((repo, releases))
    if installation_token and not tools:
        raise RuntimeError(f"{org}: the GitHub App installation returned no repositories")
    return sorted(tools, key=lambda tool: (not tool[1], tool[0]["name"].casefold()))


def release_row(repo_url, release, expanded, public):
    tag = release["tag_name"]
    tag_path = quote(tag, safe="")
    release_url = f"{repo_url}/releases/tag/{tag_path}"
    if not public:
        return f"""
      <div class="private-version">
        <code>{escape(tag)}</code>
        <a href="{release_url}">GitHubでリリース・配布ファイルを見る</a>
      </div>"""
    title = release["name"]
    title_html = f'<span class="release-name">{escape(title)}</span>' if title and title != tag else ""
    prerelease = '<span class="status">先行版</span>' if release["prerelease"] else ""
    date = datetime.fromisoformat(release["published_at"]).astimezone(JST).date()
    assets = sorted(
        (asset for asset in release["assets"] if asset["state"] == "uploaded"),
        key=lambda asset: asset["name"].casefold(),
    )
    asset_html = "".join(
        f'<li><a class="download" href="{repo_url}/releases/download/{tag_path}/'
        f'{quote(asset["name"], safe="")}">{escape(asset["name"])}</a></li>'
        for asset in assets
    )
    downloads = (
        f'<ul class="downloads" aria-label="配布ファイル">{asset_html}</ul>'
        if assets else '<p class="muted">配布ファイルなし</p>'
    )
    return f"""
      <details class="version"{" open" if expanded else ""}>
        <summary><code>{escape(tag)}</code>{title_html}{prerelease}<time datetime="{date}">{date}</time></summary>
        <div class="release-links">
          {downloads}
          <a href="{release_url}">GitHubでこのリリースを見る</a>
        </div>
      </details>"""


def tool_card(org, repo, releases):
    name = repo["name"]
    repo_url = f"https://github.com/{org}/{quote(name, safe='')}"
    public = is_public(repo)
    description = (repo["description"] or "") if public else ""
    description_html = f"<p>{escape(description)}</p>" if description else ""
    private = '<span class="status">非公開</span>' if not public else ""
    archived = '<span class="status">アーカイブ済み</span>' if repo["archived"] else ""
    first_stable = next((index for index, release in enumerate(releases) if not release["prerelease"]), 0)
    versions = "".join(
        release_row(repo_url, release, expanded=index == first_stable, public=public)
        for index, release in enumerate(releases)
    )
    empty = '<p class="muted no-release">公開済みのリリースはありません。</p>'
    keywords = " ".join([name, description, *(release["tag_name"] for release in releases)])
    return f"""
    <article class="tool" data-search="{escape(keywords)}">
      <header class="tool-heading">
        <div><h3><a href="{repo_url}">{escape(name)}</a></h3>{private}{archived}{description_html}</div>
        <a class="all-releases" href="{repo_url}/releases">リリース一覧</a>
      </header>
      <div class="versions">{versions or empty}
      </div>
    </article>"""


def build(output, include_nonpublic, preview_token=None):
    nav = []
    sections = []
    tokens = {}
    if include_nonpublic and not preview_token:
        for org in ORGANIZATIONS:
            token = os.environ.get(org.upper().replace("-", "_") + "_INSTALLATION_TOKEN")
            if not token:
                raise RuntimeError(f"{org}: GitHub App installation token is required")
            tokens[org] = token
    for org in ORGANIZATIONS:
        tools = collect(org, tokens.get(org), preview_token)
        anchor = org.lower()
        releases = sum(len(releases) for _, releases in tools)
        print(f"{org}: {len(tools)} repositories, {releases} published releases", flush=True)
        nav.append(f'<li><a href="#{anchor}">{org} <span>{len(tools)}</span></a></li>')
        cards = "".join(tool_card(org, repo, releases) for repo, releases in tools)
        empty = '<p class="muted">掲載対象のリポジトリはありません。</p>'
        sections.append(f"""
  <section class="organization" id="{anchor}" aria-labelledby="{anchor}-heading">
    <h2 id="{anchor}-heading">{org}</h2>
    {cards or empty}
  </section>""")

    now = datetime.now(JST).replace(microsecond=0)
    output.mkdir(parents=True, exist_ok=True)
    template = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    page = template.replace("<!-- NAVIGATION -->", "".join(nav))
    page = page.replace("<!-- UPDATED -->", f'<time datetime="{now.isoformat()}">{now:%Y-%m-%d %H:%M} JST</time>')
    page = page.replace("<!-- ORGANIZATIONS -->", "".join(sections))
    (output / "index.html").write_text(page, encoding="utf-8")
    for filename in ("style.css", "search.js"):
        shutil.copyfile(ROOT / "site" / filename, output / filename)


def serve_preview(output):
    handler = partial(SimpleHTTPRequestHandler, directory=str(output))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Preview: {url} (Ctrl+C to stop)", flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "_site")
    parser.add_argument("--include-nonpublic", action="store_true")
    parser.add_argument("--preview", action="store_true", help="serve the built site locally and open it in a browser")
    args = parser.parse_args()
    token = None
    if args.preview and args.include_nonpublic:
        token = subprocess.check_output(["gh", "auth", "token"], text=True).strip()
        if not token:
            parser.error("Run gh auth login to preview non-public repositories")
    build(args.output, args.include_nonpublic, token)
    if args.preview:
        serve_preview(args.output)
