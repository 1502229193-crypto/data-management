import pytest

from scripts.fetch_douban import (
    RestrictedPageError,
    fetch_page,
    merge_records,
    parse_subject,
    subject_urls_from_page,
)


def test_movie_metadata_parser_keeps_only_requested_fields():
    html = """
    <div id="content">
      <h1><span property="v:itemreviewed">测试影片</span><span class="year">(2024)</span></h1>
      <a rel="v:directedBy">测试导演</a>
      <span property="v:genre">剧情</span>
      <span property="v:genre">科幻</span>
      <strong property="v:average">8.3</strong>
      <span property="v:summary">页面简介不应被复制</span>
    </div>
    """
    item = parse_subject("https://movie.douban.com/subject/12345/", html)
    assert item == {
        "kind": "movie",
        "title": "测试影片",
        "release_year": 2024,
        "creator": "测试导演",
        "summary": "",
        "source_url": "https://movie.douban.com/subject/12345/",
        "source_rating": 8.3,
        "tags": ["剧情", "科幻"],
    }


def test_book_metadata_parser_reads_author_and_publication_year():
    html = """
    <div id="content">
      <h1><span property="v:itemreviewed">测试图书</span></h1>
      <div id="info">
        <span class="pl">作者</span> : [德] G.W.F.黑格尔<br/>
        <span class="pl">出版时间:</span> 2025-03
      </div>
      <strong property="v:average">8.8</strong>
    </div>
    """
    item = parse_subject("https://book.douban.com/subject/12345/", html)
    assert item["creator"] == "[德] G.W.F.黑格尔"
    assert item["release_year"] == 2025
    assert item["summary"] == ""


@pytest.mark.parametrize(
    "url",
    [
        "http://movie.douban.com/subject/12345/",
        "https://example.com/subject/12345/",
        "https://movie.douban.com/other/12345/",
        "https://user@movie.douban.com/subject/12345/",
    ],
)
def test_parser_rejects_noncanonical_or_untrusted_urls(url):
    with pytest.raises(ValueError):
        parse_subject(url, "<html></html>")


def test_listing_parser_extracts_only_same_category_subject_pages():
    html = """
    <a href="/subject/12345/?from=tag">Book</a>
    <a href="https://movie.douban.com/subject/67890/">Movie</a>
    <a href="https://example.com/subject/99999/">Other</a>
    """
    assert subject_urls_from_page("https://book.douban.com/tag/旅行", html) == [
        "https://book.douban.com/subject/12345/"
    ]


def test_direct_subject_url_does_not_need_listing_html():
    assert subject_urls_from_page("https://movie.douban.com/subject/12345", "") == [
        "https://movie.douban.com/subject/12345/"
    ]


def test_merge_records_appends_and_replaces_by_source_url():
    existing = [
        {
            "kind": "book",
            "title": "Book",
            "source_url": "https://book.douban.com/subject/1/",
            "summary": "Original synopsis",
            "example_reviews": ["【虚构演示短评】原评论"],
        },
    ]
    incoming = [
        {"kind": "movie", "title": "Movie", "source_url": "https://movie.douban.com/subject/2/"},
        {"kind": "book", "title": "Updated", "source_url": "https://book.douban.com/subject/1/"},
    ]
    merged = merge_records(existing, incoming)
    assert len(merged) == 2
    assert merged[0]["title"] == "Updated"
    assert merged[0]["summary"] == "Original synopsis"
    assert merged[0]["example_reviews"] == ["【虚构演示短评】原评论"]
    assert merged[1]["title"] == "Movie"


def test_fetch_page_follows_only_same_host_allowed_redirect(monkeypatch):
    calls = []

    class Response:
        def __init__(self, *, redirect=False, location=None):
            self.is_redirect = redirect
            self.headers = {"Location": location} if location else {}
            self.text = "<html>ok</html>"
            self.url = "https://movie.douban.com/chart/"

        def raise_for_status(self):
            return None

    def fake_get(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            return Response(redirect=True, location="/chart/")
        return Response()

    monkeypatch.setattr("scripts.fetch_douban.requests.get", fake_get)
    assert fetch_page("https://movie.douban.com/chart") == "<html>ok</html>"
    assert calls == ["https://movie.douban.com/chart", "https://movie.douban.com/chart/"]


def test_fetch_page_does_not_follow_external_security_redirect(monkeypatch):
    calls = []

    class Response:
        is_redirect = True
        headers = {"Location": "https://sec.douban.com/verify"}

    def fake_get(url, **kwargs):
        calls.append(url)
        return Response()

    monkeypatch.setattr("scripts.fetch_douban.requests.get", fake_get)
    with pytest.raises(RestrictedPageError):
        fetch_page("https://movie.douban.com/subject/12345/")
    assert calls == ["https://movie.douban.com/subject/12345/"]
