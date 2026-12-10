"""Render GitHub's README HTML as a fragment of the release catalog."""

import re
from base64 import b64encode
from mimetypes import guess_type
from urllib.parse import quote, unquote, urljoin, urlsplit

import nh3

RELEASE_ASSET_PATH = re.compile(r"^(/[^/]+/[^/]+/releases)/(?:latest/download/[^/]+|download/(.+)/[^/]+)/?$")


def render_readme(html, repo_url, readme_path, *, image_loader=None, default_branch=None):
    repo_path = urlsplit(repo_url).path
    raw_url = f"https://raw.githubusercontent.com{repo_path}/HEAD/"
    file_url = f"{repo_url}/blob/HEAD/"
    path = quote(readme_path, safe="/")
    namespace = "readme-" + repo_path.strip("/").replace("/", "--") + "-"
    image_cache = {}

    def embedded_image(image_path, fallback):
        kind, _ = guess_type(image_path)
        if not kind or not kind.startswith("image/"):
            return fallback
        if image_path not in image_cache:
            image = image_loader(image_path)
            image_cache[image_path] = (
                f"data:{kind};base64,{b64encode(image).decode('ascii')}" if image else fallback
            )
        return image_cache[image_path]

    def target(value, *, image):
        if value.startswith("#") and not image:
            anchor = unquote(value[1:]).removeprefix("user-content-")
            return "#" + quote(namespace + anchor)
        parts = urlsplit(value)
        if parts.scheme or parts.netloc:
            if parts.scheme not in {"", "http", "https"}:
                return value if parts.scheme == "mailto" and not image else None
            absolute = urljoin("https://github.com/", value)
        elif parts.path.startswith(repo_path + "/"):
            absolute = urljoin("https://github.com/", value)
        else:
            base = raw_url if image else file_url
            absolute = urljoin(base if value.startswith("/") else base + path, value.lstrip("/"))

        location = urlsplit(absolute)
        if not image:
            if location.hostname == "github.com":
                asset = RELEASE_ASSET_PATH.fullmatch(location.path)
                if asset:
                    releases, tag = asset.groups()
                    destination = f"tag/{tag}" if tag else "latest"
                    return f"https://github.com{releases}/{destination}"
            return absolute
        refs = {"HEAD"}
        if default_branch:
            refs.add(default_branch)
        if location.hostname == "github.com":
            for ref in refs:
                for segment in ("blob", "raw", "raw/refs/heads"):
                    prefix = f"{repo_path}/{segment}/{ref}/"
                    if location.path.startswith(prefix):
                        image_path = location.path.removeprefix(prefix)
                        fallback = f"{raw_url}{image_path}"
                        return embedded_image(unquote(image_path), fallback) if image_loader else fallback
        if image_loader and location.hostname == "raw.githubusercontent.com":
            for ref in refs:
                prefix = f"{repo_path}/{ref}/"
                if location.path.startswith(prefix):
                    return embedded_image(unquote(location.path.removeprefix(prefix)), absolute)
        return absolute

    def attribute(tag, name, value):
        if name == "href":
            return target(value, image=False)
        if name == "src":
            return target(value, image=True)
        if name == "srcset":
            candidates = []
            for candidate in value.split(","):
                parts = candidate.split()
                if not parts:
                    continue
                url, *descriptors = parts
                resolved = target(url, image=True)
                if resolved:
                    candidates.append(" ".join([resolved, *descriptors]))
            return ", ".join(candidates) or None
        if name == "id":
            return namespace + value.removeprefix("user-content-")
        return value

    attrs = {tag: set(values) for tag, values in nh3.ALLOWED_ATTRIBUTES.items()}
    attrs.setdefault("*", set()).update({"id", "aria-label"})
    attrs.setdefault("img", set()).update({"srcset", "loading"})
    attrs["source"] = {"srcset", "media", "type"}
    attrs["input"] = {"checked"}
    attrs["details"] = {"open"}
    return nh3.clean(
        html,
        tags=set(nh3.ALLOWED_TAGS) | {"picture", "source", "details", "summary", "input"},
        attributes=attrs,
        attribute_filter=attribute,
        url_schemes={"https", "http", "mailto", "data"} if image_loader else {"https", "http", "mailto"},
        set_tag_attribute_values={
            "img": {"loading": "lazy", "referrerpolicy": "no-referrer"},
            "input": {"type": "checkbox", "disabled": ""},
        },
    )
