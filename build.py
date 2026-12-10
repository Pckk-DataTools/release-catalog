"""Build the PCKK release catalog from GitHub's REST API."""

import argparse
import json
import os
import subprocess
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from functools import partial
from html import escape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from readme_view import render_readme

ORGANIZATIONS = ("Pckk-GIS", "Pckk-iRIC", "Pckk-DataTools")
EXCLUDED_REPOSITORIES = {"pckk-iric/test-cabernet2d", "pckk-datatools/diex-flow"}
ROOT = Path(__file__).resolve().parent
API = "https://api.github.com"
JST = timezone(timedelta(hours=9))


def github_request(path, *, token=None, accept="application/vnd.github+json", allow_missing=False):
    headers = {
        "Accept": accept,
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "PCKK-release-catalog",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(f"{API}/{path}", headers=headers)
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                return response.read(), response.headers.get("Link", "")
        except HTTPError as error:
            if allow_missing and error.code == 404:
                return None, ""
            if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise RuntimeError(f"GitHub API: {path} (HTTP {error.code})") from error
        except (URLError, TimeoutError) as error:
            if attempt == 2:
                raise RuntimeError(f"GitHub API: {path} ({error})") from error
        time.sleep(2 ** (attempt + 1))


def github_list(path, *, token=None, collection=None, **params):
    query = "".join(f"&{key}={quote(value, safe='')}" for key, value in params.items())
    page = 1
    while True:
        data, link = github_request(f"{path}?per_page=100&page={page}{query}", token=token)
        entries = json.loads(data)
        yield from entries[collection] if collection else entries
        if 'rel="next"' not in link:
            return
        page += 1


def is_public(repo):
    return repo["visibility"] == "public" and repo["private"] is False


def collect(org, installation_token, preview_token=None):
    token = installation_token or preview_token or os.environ.get("GH_TOKEN")
    if installation_token:
        repos = github_list("installation/repositories", token=installation_token, collection="repositories")
    else:
        repos = github_list(
            f"orgs/{org}/repos",
            token=token,
            type="all" if preview_token else "public",
        )
    tools = []
    found_repo = False
    for repo in repos:
        if not (installation_token or preview_token) and not is_public(repo):
            continue
        if repo["owner"]["login"].casefold() != org.casefold():
            continue
        found_repo = True
        if f"{org}/{repo['name']}".casefold() in EXCLUDED_REPOSITORIES:
            continue
        path = f"repos/{org}/{quote(repo['name'], safe='')}"
        releases = [
            release for release in github_list(f"{path}/releases", token=token)
            if release["draft"] is False and release["published_at"]
        ]
        if not releases:
            continue
        releases.sort(key=lambda release: release["published_at"], reverse=True)
        latest = next((release for release in releases if not release["prerelease"]), releases[0])
        if not latest["prerelease"]:
            data, _ = github_request(f"{path}/releases/latest", token=token, allow_missing=True)
            if data:
                latest_id = json.loads(data)["id"]
                latest = next((release for release in releases if release["id"] == latest_id), latest)
        readme = repository_readme(org, repo, path, token)
        tools.append((repo, releases, latest, readme))
    if installation_token and not found_repo:
        raise RuntimeError(f"{org}: the GitHub App installation returned no repositories")
    return sorted(
        tools,
        key=lambda tool: (-datetime.fromisoformat(tool[2]["published_at"]).timestamp(), tool[0]["name"].casefold()),
    )


def repository_readme(org, repo, path, token):
    metadata, _ = github_request(f"{path}/readme", token=token, allow_missing=True)
    if metadata is None:
        return None
    filename = json.loads(metadata)["path"]
    html, _ = github_request(f"{path}/readme", token=token, accept="application/vnd.github.html+json", allow_missing=True)
    if html is None:
        return None

    def load_image(image_path):
        data, _ = github_request(
            f"{path}/contents/{quote(image_path, safe='/')}",
            token=token,
            accept="application/vnd.github.raw+json",
            allow_missing=True,
        )
        return data

    repo_url = f"https://github.com/{org}/{quote(repo['name'], safe='')}"
    return render_readme(
        html.decode("utf-8-sig", errors="replace"),
        repo_url,
        filename,
        image_loader=None if is_public(repo) else load_image,
        default_branch=repo["default_branch"],
    )


def release_row(repo_url, release, *, latest, public):
    tag = release["tag_name"]
    tag_path = quote(tag, safe="")
    release_url = f"{repo_url}/releases/tag/{tag_path}"
    label = ("最新の先行版" if release["prerelease"] else "最新版") if latest else ""
    status = f'<span class="latest-label">{label}</span>' if label else ""
    title = release["name"] if public else None
    title_html = f'<span class="release-name">{escape(title)}</span>' if title and title != tag else ""
    prerelease = '<span class="status">先行版</span>' if public and release["prerelease"] and not latest else ""
    date_html = ""
    if public:
        date = datetime.fromisoformat(release["published_at"]).astimezone(JST).date()
        date_html = f'<time datetime="{date}">{date}</time>'
    if latest:
        return f"""
      <div class="version-row latest-release">
        <a class="latest-link" href="{release_url}" aria-label="{escape(tag)} のリリースをGitHubで見る">
          {status}<code>{escape(tag)}</code><span class="external-label">GitHub ↗</span>
        </a>
        {title_html}{date_html}
      </div>"""
    return f"""
      <div class="version-row">
        <div class="version-heading">
          {status}<code>{escape(tag)}</code>{title_html}{prerelease}{date_html}
        </div>
        <a class="release-link" href="{release_url}" aria-label="{escape(tag)} のリリースをGitHubで見る">GitHubでリリースを見る</a>
      </div>"""


def repository_about(repo, show_extra_about):
    description = repo["description"] or ""
    text = f'<p class="about-description">{escape(description)}</p>' if description else '<p class="muted">説明未設定</p>'
    homepage = (repo.get("homepage") or "").strip() if show_extra_about else ""
    try:
        url = urlsplit(homepage)
        valid_homepage = url.scheme in {"https", "http"} and bool(url.hostname)
    except ValueError:
        valid_homepage = False
    website = f'<a class="project-link" href="{escape(homepage)}">プロジェクトサイト</a>' if valid_homepage else ""
    repo_topics = repo.get("topics") if show_extra_about else None
    topics = "".join(f"<li>{escape(topic)}</li>" for topic in repo_topics or [])
    topics_html = f'<ul class="topics" aria-label="トピック">{topics}</ul>' if topics else ""
    return f'<div class="about"><h4 class="about-label">概要</h4>{text}{website}{topics_html}</div>'


def readme_disclosure(repo_url, readme):
    if readme is None:
        return '<p class="muted readme-empty">README 未登録</p>'
    return f"""
        <details class="readme">
          <summary>README 全文 <span class="readme-match" hidden>本文に一致</span></summary>
          <a href="{repo_url}#readme">GitHubで README を見る</a>
          <div class="readme-content">{readme}</div>
        </details>"""


def tool_card(org, repo, releases, latest, readme, *, local_preview):
    name = repo["name"]
    repo_url = f"https://github.com/{org}/{quote(name, safe='')}"
    public = is_public(repo)
    description = repo["description"] or ""
    private = '<span class="status status-private">非公開</span>' if not public else ""
    archived = '<span class="status">アーカイブ済み</span>' if repo["archived"] else ""
    latest_row = release_row(repo_url, latest, latest=True, public=public)
    history = [release for release in releases if release["id"] != latest["id"]]
    history_html = ""
    if history:
        entries = "".join(release_row(repo_url, version, latest=False, public=public) for version in history)
        history_html = f"""
        <details class="release-history">
          <summary>バージョン履歴 <span class="disclosure-count">{len(history)}件</span></summary>
          {entries}
          <a class="all-releases" href="{repo_url}/releases">GitHubのリリース一覧</a>
        </details>"""
    keywords = " ".join([org, name, description, latest["tag_name"]])
    return f"""
    <article class="tool" data-search="{escape(keywords)}" data-name="{escape(name)}">
      <div class="tool-overview">
        <header class="tool-heading">
          <h3><a href="{repo_url}">{escape(name)}</a></h3>{private}{archived}
        </header>
        {repository_about(repo, public or local_preview)}
      </div>
      <div class="release-overview">{latest_row}</div>
      <div class="tool-details">
        {history_html}
        {readme_disclosure(repo_url, readme)}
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
        releases = sum(len(tool[1]) for tool in tools)
        print(f"{org}: {len(tools)} repositories, {releases} published releases", flush=True)
        nav.append(f'<li><a href="#{anchor}">{org} <span data-count>{len(tools)}</span></a></li>')
        cards = "".join(tool_card(org, *tool, local_preview=bool(preview_token)) for tool in tools)
        empty = '<p class="muted">公開済みリリースのあるリポジトリはありません。</p>'
        sections.append(f"""
  <section class="organization" id="{anchor}" aria-labelledby="{anchor}-heading">
    <header class="organization-heading">
      <h2 id="{anchor}-heading">{org}</h2>
      <span data-section-count>{len(tools)}件</span>
    </header>
    <div class="tool-list">{cards or empty}</div>
  </section>""")

    now = datetime.now(JST).replace(microsecond=0)
    output.mkdir(parents=True, exist_ok=True)
    template = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    page = template.replace("/* CATALOG STYLES */", (ROOT / "site/style.css").read_text(encoding="utf-8"))
    page = page.replace("/* CATALOG SEARCH */", (ROOT / "site/search.js").read_text(encoding="utf-8"))
    page = page.replace("<!-- NAVIGATION -->", "".join(nav))
    page = page.replace("<!-- UPDATED -->", f'<time datetime="{now.isoformat()}">{now:%Y-%m-%d %H:%M} JST</time>')
    page = page.replace("<!-- ORGANIZATIONS -->", "".join(sections))
    (output / "index.html").write_text(page, encoding="utf-8", newline="\n")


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
