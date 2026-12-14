import argparse
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

ALLOWED_HOSTS = {"movie.douban.com": "movie", "book.douban.com": "book"}
ALLOWED_LISTING_PATHS = {
    "book": re.compile(r"/tag/[^/]+/?"),
    "movie": re.compile(r"/(?:chart|cinema/nowplaying/shanghai)/?"),
}
HEADERS = {"User-Agent": "NewDoubanCourseProject/1.0 (metadata-only educational collector)"}


class RestrictedPageError(RuntimeError):
    pass


def _info_field(info, label: str) -> str | None:
    if info is None:
        return None
    for label_node in info.select("span.pl"):
        if label_node.get_text(" ", strip=True).strip(" :：") != label:
            continue
        parts = []
        for sibling in label_node.next_siblings:
            if getattr(sibling, "name", None) == "br":
                break
            value = (
                sibling.get_text(" ", strip=True)
                if hasattr(sibling, "get_text")
                else str(sibling).strip()
            ).strip(" :：")
            if value:
                parts.append(value)
        return " ".join(parts) or None
    return None


def _classify_url(url: str) -> tuple[str, str]:
    parsed = urlparse(url)
    kind = ALLOWED_HOSTS.get(parsed.hostname or "")
    if parsed.scheme != "https" or parsed.port not in (None, 443) or parsed.username is not None:
        raise ValueError(f"只接受豆瓣电影/图书的公开 subject 页面 URL：{url}")
    if kind is None:
        raise ValueError(f"不支持该域名：{url}")
    if re.fullmatch(r"/subject/\d+/?", parsed.path):
        return kind, "subject"
    if ALLOWED_LISTING_PATHS[kind].fullmatch(parsed.path):
        return kind, "listing"
    raise ValueError(f"不支持该页面路径：{url}")


def parse_subject(url: str, html: str) -> dict:
    kind, page_type = _classify_url(url)
    if page_type != "subject":
        raise ValueError(f"不是豆瓣作品 subject 页面：{url}")

    soup = BeautifulSoup(html, "html.parser")
    title_node = soup.select_one('[property="v:itemreviewed"]') or soup.select_one("#wrapper h1")
    if title_node is None:
        raise ValueError("页面中未找到作品标题，可能遇到验证码或页面结构已变化")
    title = title_node.get_text(" ", strip=True)
    year_node = soup.select_one("#content h1 .year")
    year_match = re.search(r"\d{4}", year_node.get_text() if year_node else "")

    if kind == "movie":
        creators = [node.get_text(" ", strip=True) for node in soup.select('[rel="v:directedBy"]')]
        tags = [node.get_text(" ", strip=True) for node in soup.select('[property="v:genre"]')]
        rating_node = soup.select_one('[property="v:average"]')
    else:
        info = soup.select_one("#info")
        author = _info_field(info, "作者")
        creators = [author] if author else []
        tags = [node.get_text(" ", strip=True) for node in soup.select("#db-tags-section .tag")]
        rating_node = soup.select_one('[property="v:average"]')
        if year_match is None:
            publication = _info_field(info, "出版时间") or _info_field(info, "出版年") or ""
            year_match = re.search(r"\d{4}", publication)

    rating_text = rating_node.get_text(strip=True) if rating_node else ""
    try:
        source_rating = float(rating_text) if rating_text else None
    except ValueError:
        source_rating = None

    return {
        "kind": kind,
        "title": title,
        "release_year": int(year_match.group()) if year_match else None,
        "creator": "、".join(filter(None, creators)) or None,
        "summary": "",
        "source_url": url,
        "source_rating": source_rating,
        "tags": list(dict.fromkeys(tag for tag in tags if tag)),
    }


def _listing_tag(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.hostname != "book.douban.com":
        return None
    tag_match = re.fullmatch(r"/tag/([^/]+)/?", parsed.path)
    return unquote(tag_match.group(1)) if tag_match else None


def subject_urls_from_page(url: str, html: str) -> list[str]:
    listing_kind, page_type = _classify_url(url)
    if page_type == "subject":
        parsed = urlparse(url)
        return [f"https://{parsed.hostname}{parsed.path.rstrip('/')}/"]

    soup = BeautifulSoup(html, "html.parser")
    subject_urls = []
    for anchor in soup.select("a[href]"):
        candidate = urljoin(url, anchor["href"])
        try:
            subject_kind, candidate_type = _classify_url(candidate)
        except ValueError:
            continue
        if subject_kind != listing_kind or candidate_type != "subject":
            continue
        parsed = urlparse(candidate)
        canonical_url = f"https://{parsed.hostname}{parsed.path.rstrip('/')}/"
        if canonical_url not in subject_urls:
            subject_urls.append(canonical_url)
    return subject_urls


def merge_records(existing: list[dict], incoming: list[dict]) -> list[dict]:
    merged = {}
    for record in [*existing, *incoming]:
        key = record.get("source_url") or (record["kind"], record["title"])
        previous = merged.get(key)
        if previous is not None:
            current = {**previous, **record}
            for field in ("creator", "release_year", "source_rating", "summary"):
                if current.get(field) in (None, "") and previous.get(field) not in (None, ""):
                    current[field] = previous[field]
            current["tags"] = list(dict.fromkeys([*previous.get("tags", []), *record.get("tags", [])]))
            if not record.get("example_reviews") and previous.get("example_reviews"):
                current["example_reviews"] = previous["example_reviews"]
            record = current
        merged[key] = record
    return list(merged.values())


def fetch_page(url: str) -> str:
    original_kind, original_type = _classify_url(url)
    response = requests.get(url, headers=HEADERS, timeout=20, allow_redirects=False)
    if response.is_redirect:
        location = response.headers.get("Location")
        if not location:
            raise RestrictedPageError(f"页面返回无目标地址的重定向：{url}")
        redirected_url = urljoin(url, location)
        if urlparse(redirected_url).hostname != urlparse(url).hostname:
            raise RestrictedPageError(f"页面重定向到其他域名，已停止：{url}")
        try:
            redirected_kind, redirected_type = _classify_url(redirected_url)
        except ValueError as error:
            raise RestrictedPageError(f"页面重定向到非允许路径，已停止：{url}") from error
        if (
            redirected_kind != original_kind
            or redirected_type != original_type
        ):
            raise RestrictedPageError(f"页面重定向到非允许的页面，已停止：{url}")
        response = requests.get(
            redirected_url,
            headers=HEADERS,
            timeout=20,
            allow_redirects=False,
        )
        if response.is_redirect:
            raise RestrictedPageError(f"页面连续重定向，已停止：{url}")
    response.raise_for_status()
    if "验证码" in response.text or "captcha" in response.url.lower():
        raise RuntimeError(f"豆瓣返回了验证码或访问限制，已停止，不尝试绕过：{url}")
    return response.text


def main() -> None:
    parser = argparse.ArgumentParser(description="礼貌采集豆瓣公开作品基础元数据，不采集简介或用户短评")
    parser.add_argument("--urls", nargs="+", required=True, help="允许的作品页或分类/榜单页 URL")
    parser.add_argument("--output", default="data/works.json", help="输出 JSON 文件路径")
    parser.add_argument("--limit", type=int, default=5, help="最终采集作品数，1 到 20，默认 5")
    parser.add_argument("--append", action="store_true", help="将新条目合并到已有 JSON，而不是覆盖")
    args = parser.parse_args()
    if not 1 <= args.limit <= 20:
        parser.error("--limit 必须在 1 到 20 之间")

    subjects_by_source = []
    tags_by_subject = {}
    for index, url in enumerate(args.urls):
        _, page_type = _classify_url(url)
        if page_type == "subject":
            subjects = subject_urls_from_page(url, "")
        else:
            subjects = subject_urls_from_page(url, fetch_page(url))
        subjects_by_source.append(subjects)
        listing_tag = _listing_tag(url)
        if listing_tag:
            for subject_url in subjects:
                tags_by_subject.setdefault(subject_url, []).append(listing_tag)
        if index + 1 < len(args.urls):
            time.sleep(2)
    if not any(subjects_by_source):
        raise RuntimeError("这些页面中没有找到可用的作品链接")

    selected_urls = []
    offsets = [0] * len(subjects_by_source)
    while len(selected_urls) < args.limit:
        added_in_round = False
        for source_index, candidates in enumerate(subjects_by_source):
            while offsets[source_index] < len(candidates):
                candidate = candidates[offsets[source_index]]
                offsets[source_index] += 1
                if candidate not in selected_urls:
                    selected_urls.append(candidate)
                    added_in_round = True
                    break
            if len(selected_urls) == args.limit:
                break
        if not added_in_round:
            break

    records = []
    restricted_urls = []
    for index, url in enumerate(selected_urls):
        try:
            record = parse_subject(url, fetch_page(url))
            record["tags"] = list(dict.fromkeys(record["tags"] + tags_by_subject.get(url, [])))
            records.append(record)
        except RestrictedPageError as error:
            restricted_urls.append(url)
            print(f"跳过受限条目：{error}", file=sys.stderr)
        if index + 1 < len(selected_urls):
            time.sleep(2)
    if not records:
        raise RuntimeError("选中的作品页均无法访问；未生成数据文件，请改用可公开访问的条目页")
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.append and output.exists():
        existing_records = json.loads(output.read_text(encoding="utf-8"))
        if not isinstance(existing_records, list):
            raise ValueError(f"{output} 顶层必须是 JSON 数组")
        records = merge_records(existing_records, records)
    output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已保存 {len(records)} 条作品基础元数据到 {output}")
    if restricted_urls:
        print(f"另有 {len(restricted_urls)} 条受限页面未采集。")
    print("请自行核对信息，并补写原创简介；脚本不会复制豆瓣简介或用户短评。")


if __name__ == "__main__":
    main()
