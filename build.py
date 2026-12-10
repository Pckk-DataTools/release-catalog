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
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from readme_view import render_readme

ORGANIZATIONS = ("Pckk-GIS", "Pckk-iRIC", "Pckk-DataTools")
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
        readme = None
        if is_public(repo) or preview_token:
            readme = repository_readme(org, repo, path, token)
        tools.append((repo, releases, latest, readme))
    if installation_token and not found_repo:
        raise RuntimeError(f"{org}: the GitHub App installation returned no repositories")
    return sorted(tools, key=lambda tool: tool[0]["name"].casefold())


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
    label = ("最新の先行版" if release["prerelease"] else "最新") if latest else ""
    status = f'<span class="latest-label">{label}</span>' if label else ""
    if not public:
        return f"""
      <div class="private-version{' latest-release' if latest else ''}">
        {status}<code>{escape(tag)}</code>
        <a href="{release_url}">GitHubでリリース・配布ファイルを見る</a>
      </div>"""
    title = release["name"]
    title_html = f'<span class="release-name">{escape(title)}</span>' if title and title != tag else ""
    prerelease = '<span class="status">先行版</span>' if release["prerelease"] and not latest else ""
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
    heading = f'{status}<code>{escape(tag)}</code>{title_html}{prerelease}<time datetime="{date}">{date}</time>'
    container = '<div class="latest-release">' if latest else '<details class="version">'
    header = f'<div class="version-heading">{heading}</div>' if latest else f"<summary>{heading}</summary>"
    closing = "</div>" if latest else "</details>"
    return f"""
      {container}
        {header}
        <div class="release-links">
          {downloads}
          <a href="{release_url}">GitHubでこのリリースを見る</a>
        </div>
      {closing}"""


def about_and_readme(repo_url, repo, readme, show_content):
    if not show_content:
        return f"""
      <div class="repo-info">
        <a href="{repo_url}">GitHubで概要を見る</a>
        <a href="{repo_url}#readme">GitHubで README を見る</a>
      </div>"""
    description = repo["description"] or ""
    text = f"<p>{escape(description)}</p>" if description else '<p class="muted">説明未設定</p>'
    homepage = (repo.get("homepage") or "").strip()
    try:
        url = urlsplit(homepage)
        valid_homepage = url.scheme in {"https", "http"} and bool(url.hostname)
    except ValueError:
        valid_homepage = False
    website = f'<a href="{escape(homepage)}">{escape(homepage)}</a>' if valid_homepage else ""
    topics = "".join(f"<li>{escape(topic)}</li>" for topic in repo.get("topics") or [])
    topics_html = f'<ul class="topics" aria-label="トピック">{topics}</ul>' if topics else ""
    readme_html = '<p class="muted readme-empty">README 未登録</p>'
    if readme is not None:
        readme_html = f"""
        <details class="readme">
          <summary>README 全文</summary>
          <a href="{repo_url}#readme">GitHubで README を見る</a>
          <div class="readme-content">{readme}</div>
        </details>"""
    return f"""
      <div class="repo-info">
        <div class="about"><h4 class="about-label">概要</h4>{text}{website}{topics_html}</div>
        {readme_html}
      </div>"""


def tool_card(org, repo, releases, latest, readme, *, local_preview):
    name = repo["name"]
    repo_url = f"https://github.com/{org}/{quote(name, safe='')}"
    public = is_public(repo)
    show_content = public or local_preview
    description = (repo["description"] or "") if show_content else ""
    private = '<span class="status">非公開</span>' if not public else ""
    archived = '<span class="status">アーカイブ済み</span>' if repo["archived"] else ""
    versions = release_row(repo_url, latest, latest=True, public=public)
    history = [release for release in releases if release["id"] != latest["id"]]
    if history:
        entries = "".join(release_row(repo_url, version, latest=False, public=public) for version in history)
        versions += f"""
      <details class="release-history">
        <summary>その他のバージョン（{len(history)}件）</summary>
        {entries}
      </details>"""
    keywords = " ".join([name, description, *(release["tag_name"] for release in releases)])
    return f"""
    <article class="tool" data-search="{escape(keywords)}">
      <header class="tool-heading">
        <div><h3><a href="{repo_url}">{escape(name)}</a></h3>{private}{archived}</div>
        <a class="all-releases" href="{repo_url}/releases">リリース一覧</a>
      </header>
      <div class="versions">{versions}
      </div>
      {about_and_readme(repo_url, repo, readme, show_content)}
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
        nav.append(f'<li><a href="#{anchor}">{org} <span>{len(tools)}</span></a></li>')
        cards = "".join(tool_card(org, *tool, local_preview=bool(preview_token)) for tool in tools)
        empty = '<p class="muted">公開済みリリースのあるリポジトリはありません。</p>'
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
    (output / "index.html").write_text(page, encoding="utf-8", newline="\n")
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
