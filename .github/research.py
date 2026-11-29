"""根据投稿或到期搜索生成可审查的网页改动，发布由维护者合并决定。"""
import datetime
import html
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

# 1. 区分投稿与定期搜索，使用日期标签保存上次成功时间。
env = os.environ
today = datetime.datetime.now(datetime.timezone.utc).date()
event = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())
issue = event.get("issue")
entries = []
if issue:
    body = issue.get("body") or ""
    links = re.findall(r'https://[^\s<>，。]+', body)
    if not links:
        raise SystemExit("请在投稿中填写 HTTPS 原文链接")
    entries.append((issue["title"], links[0], body[:1800]))
else:
    interval = int(env["INTERVAL"])
    if interval < 1:
        raise ValueError("周期至少为一天")
    tags = subprocess.check_output(["git", "tag", "-l", "search-????-??-??"], text=True).splitlines()
    if tags and (today - datetime.date.fromisoformat(max(tags)[7:])).days < interval:
        raise SystemExit(0)

    # 2. 检索 GitHub 仓库及公开索引中的小红书笔记。
    result = subprocess.check_output([
        "gh", "api", "-X", "GET", "search/repositories",
        "-f", "q=codex skills in:name,description stars:>10",
        "-f", "sort=updated", "-f", "per_page=5",
    ], text=True)
    for repo in json.loads(result)["items"]:
        entries.append((repo["full_name"], repo["html_url"], repo["description"] or "查看仓库中的使用说明。"))
    query = urllib.parse.urlencode({"format": "rss", "q": "site:xiaohongshu.com/explore/ Codex 使用技巧"})
    with urllib.request.urlopen("https://www.bing.com/search?" + query, timeout=25) as response:
        feed = ET.parse(response)
    for item in feed.findall(".//item")[:10]:
        url = item.findtext("link", "")
        if urllib.parse.urlparse(url).hostname in {"xiaohongshu.com", "www.xiaohongshu.com"}:
            entries.append((item.findtext("title", "小红书笔记"), url, "请打开原文核验，遇到登录限制可补充摘录。"))

# 3. 为每批候选创建独立页面，避免重复收录已发布的链接。
pages = Path("docs")
known = "".join(p.read_text() for p in pages.glob("*.html"))
items = []
for title, url, note in entries:
    if html.escape(url) in known:
        continue
    items.append(f'<section><h2>{html.escape(title)}</h2><p>{html.escape(note)}</p><a href="{html.escape(url)}">查看原文</a></section>')
if items:
    batch = env["GITHUB_RUN_ID"] + "-" + env["GITHUB_RUN_ATTEMPT"]
    filename = "notes-" + batch + ".html"
    heading = str(today) + " · " + ("链接投稿" if issue else "定期选读")
    (pages / filename).write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>资料选读</title><main style="max-width:48rem;margin:auto;padding:2rem;font:17px/1.8 system-ui"><a href="./">返回手册</a><h1>' + heading + '</h1>' + "".join(items) + '</main></html>')
    index = pages / "index.html"
    index.write_text(index.read_text().replace("<!-- reviewed -->", f'<p><a href="{filename}">{heading}</a></p><!-- reviewed -->'))
    with open(env["GITHUB_ENV"], "a") as output:
        print("DRAFT_BRANCH=research/" + batch, file=output)
if not issue:
    with open(env["GITHUB_ENV"], "a") as output:
        print("SEARCH_DATE=" + str(today), file=output)
