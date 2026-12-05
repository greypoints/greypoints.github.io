"""Sync the Sifu article from GameDesignKB and publish it to GitHub Pages."""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.parse import unquote
from urllib.request import urlopen

import build

ROOT = build.ROOT
ARTICLE = ROOT / "content/teardown/sifu.md"
IMAGES = Path("assets/img/sifu")
PAGES = (Path("teardown/sifu.html"), Path("teardown/index.html"), Path("index.html"))
LIVE = "https://greypoints.github.io"
IMAGE_LINK = re.compile(r"(!\[[^\]]*\]\()([^()\s]+)(\))")


def git(*args, **kwargs):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, **kwargs)


def sync(source):
    images = {}
    vault = next((folder for folder in source.parents if (folder / "attachments").is_dir()), None)

    def rewrite(match):
        link = match[2]
        if "://" in link or link.startswith("/"):
            return match[0]
        name = Path(unquote(link)).name
        original = source.parent / unquote(link)
        if not original.is_file() and vault is not None:
            original = vault / "attachments" / name
        if not original.is_file():
            raise FileNotFoundError(f"找不到配图 {link}")
        target = IMAGES / name
        if target in images and images[target] != original:
            raise ValueError(f"配图文件名重复 {name}")
        images[target] = original
        url = link.rsplit("/", 1)[-1]
        return f"{match[1]}/{IMAGES.as_posix()}/{url}{match[3]}"

    body = IMAGE_LINK.sub(rewrite, source.read_text(encoding="utf-8-sig")).rstrip()
    existing = ARTICLE.read_text(encoding="utf-8")
    front = re.match(r"\A---\n.*?\n---\n", existing, flags=re.S)
    if front is None:
        raise ValueError("网站文章缺少标题配置")
    updated = f"{front[0]}\n{body}\n"
    changed = existing.rstrip() != updated.rstrip()
    for target, original in images.items():
        destination = ROOT / target
        if not destination.is_file() or destination.read_bytes() != original.read_bytes():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, destination)
            changed = True
    if changed:
        ARTICLE.write_text(updated, encoding="utf-8", newline="\n")
    return images


def rebuild(images):
    with tempfile.TemporaryDirectory() as temp:
        build.OUT = Path(temp) / "site"
        build.build()
        for page in PAGES:
            html = (build.OUT / page).read_text(encoding="utf-8")
            html = re.sub(r"(?m)^[ \t]+$", "", html)
            destination = ROOT / "docs" / page
            if destination.is_file():
                previous = destination.read_text(encoding="utf-8")
                footer = r"更新于 \d{4}-\d{2}-\d{2}"
                if re.sub(footer, "", previous) == re.sub(footer, "", html):
                    continue
            destination.write_text(html, encoding="utf-8", newline="\n")
        for image in images:
            destination = ROOT / "docs" / image
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(build.OUT / image, destination)


def publish():
    for attempt in range(5):
        try:
            git("-c", "http.version=HTTP/1.1", "fetch", "origin", "main")
            git("rebase", "origin/main")
            git("-c", "http.version=HTTP/1.1", "push", "origin", "main")
            return
        except subprocess.CalledProcessError as error:
            if "rebase" in error.cmd or attempt == 4:
                raise
            time.sleep(5)


def check_live():
    expected = (ROOT / "docs" / PAGES[0]).read_text(encoding="utf-8")
    for attempt in range(30):
        try:
            with urlopen(f"{LIVE}/{PAGES[0].as_posix()}?check={time.time_ns()}", timeout=10) as response:
                actual = response.read().decode("utf-8").replace("\r\n", "\n")
            if actual == expected:
                print(f"已上线 {LIVE}/{PAGES[0].as_posix()}")
                return
        except (URLError, TimeoutError):
            pass
        time.sleep(5)
    raise RuntimeError("已推送 GitHub，暂未验证到最新线上页面")


def main():
    parser = argparse.ArgumentParser()
    default = (Path(os.environ.get("USERPROFILE", Path.home())) / "Documents"
               / "GameDesignKB" / "策划资料" / "拆解案工坊" / "sifu" / "sifu关卡拆解.md")
    parser.add_argument("--source", type=Path, default=default)
    parser.add_argument("--local", action="store_true", help="同步并构建本地页面")
    options = parser.parse_args()
    images = sync(options.source.resolve())
    rebuild(images)
    paths = [ARTICLE.relative_to(ROOT), *images, *(Path("docs") / image for image in images),
             *(Path("docs") / page for page in PAGES)]
    if options.local:
        return
    git("add", "--", *paths)
    changed = git("status", "--porcelain", "--", *paths, capture_output=True).stdout
    if changed:
        git("commit", "--only", "-m", "Update Sifu level breakdown", "--", *paths)
    publish()
    check_live()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        print(f"更新未完成。{error}", file=sys.stderr)
        sys.exit(1)
