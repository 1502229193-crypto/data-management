import os
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

from app import create_app, db
from app.models import Tag, Work


@pytest.fixture
def app():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        project_env = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
        configured_url = project_env.get("DATABASE_URL")
        if configured_url:
            base_url = make_url(configured_url)
            if not base_url.database:
                raise RuntimeError("DATABASE_URL 未指定数据库，无法推导测试数据库")
            database_url = base_url.set(database=f"{base_url.database}_test").render_as_string(
                hide_password=False
            )
        else:
            pytest.skip("请在 .env 设置 DATABASE_URL 或单独设置 TEST_DATABASE_URL")
    database_name = (make_url(database_url).database or "").lower()
    if "test" not in database_name:
        raise RuntimeError("为避免误删数据，TEST_DATABASE_URL 的数据库名必须包含 test")
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key",
            "SQLALCHEMY_DATABASE_URI": database_url,
        }
    )
    with application.app_context():
        db.drop_all()
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def sample_work(app):
    with app.app_context():
        tag = Tag(name="科幻")
        work = Work(
            kind="movie",
            title="测试星球",
            release_year=2025,
            creator="测试导演",
            summary="用于自动化测试的原创示例简介。",
            tags=[tag],
        )
        db.session.add(work)
        db.session.commit()
        return work.work_id


def register(client, username):
    return client.post(
        "/api/auth/register",
        json={"username": username, "password": "valid-pass-123", "nickname": username},
    )


def test_register_login_and_search(client, sample_work):
    assert register(client, "alice").status_code == 201
    assert register(client, "ALICE").status_code == 409
    client.post("/api/auth/logout")
    assert client.post(
        "/api/auth/login", json={"username": "alice", "password": "valid-pass-123"}
    ).status_code == 200

    by_title = client.get("/api/works?q=星球").get_json()["works"]
    by_tag = client.get("/api/works?tag=科幻").get_json()["works"]
    assert [work["work_id"] for work in by_title] == [sample_work]
    assert [work["work_id"] for work in by_tag] == [sample_work]


def test_rating_review_and_live_statistics(client, sample_work):
    assert client.put(f"/api/works/{sample_work}/rating", json={"stars": 5}).status_code == 401
    register(client, "rater")
    assert client.put(f"/api/works/{sample_work}/rating", json={"stars": 0}).status_code == 400
    assert client.put(f"/api/works/{sample_work}/rating", json={"stars": 6}).status_code == 400
    assert client.put(f"/api/works/{sample_work}/rating", json={"stars": 4.5}).status_code == 400
    assert client.put(f"/api/works/{sample_work}/rating", json={"stars": True}).status_code == 400
    assert client.put(f"/api/works/{sample_work}/rating", json={"stars": 4}).status_code == 200
    assert client.put(f"/api/works/{sample_work}/rating", json={"stars": 5}).status_code == 200
    assert client.put(f"/api/works/{sample_work}/status", json={"status": "invalid"}).status_code == 400
    assert client.put(f"/api/works/{sample_work}/status", json={"status": "done"}).status_code == 200
    assert client.put(
        f"/api/works/{sample_work}/reviews", json={"body": "一条原创测试短评"}
    ).status_code == 200

    work = client.get(f"/api/works/{sample_work}").get_json()["work"]
    assert work["average_rating"] == 5
    assert work["rating_count"] == 1
    assert work["star_distribution"]["5"] == 1
    review_id = work["reviews"][0]["review_id"]
    assert client.put(
        f"/api/works/{sample_work}/reviews", json={"body": "修改后的原创测试短评"}
    ).status_code == 200
    updated = client.get(f"/api/works/{sample_work}").get_json()["work"]["reviews"][0]
    assert updated["body"] == "修改后的原创测试短评"

    assert client.delete(f"/api/reviews/{review_id}").status_code == 200
    assert client.delete(f"/api/works/{sample_work}/rating").status_code == 200
    work = client.get(f"/api/works/{sample_work}").get_json()["work"]
    assert work["rating_count"] == 0
    assert work["average_rating"] == 0


def test_review_likes_follow_and_feed_are_idempotent(client, app, sample_work):
    alice = register(client, "alice").get_json()
    other = app.test_client()
    bob = register(other, "bob").get_json()
    other.put(f"/api/works/{sample_work}/rating", json={"stars": 3})
    other.put(f"/api/works/{sample_work}/reviews", json={"body": "Bob 的原创测试短评"})
    review = other.get(f"/api/works/{sample_work}").get_json()["work"]["reviews"][0]

    assert client.put(f"/api/reviews/{review['review_id']}/like").status_code == 200
    assert client.put(f"/api/reviews/{review['review_id']}/like").status_code == 200
    assert other.put(f"/api/reviews/{review['review_id']}/like").status_code == 400
    assert client.delete(f"/api/reviews/{review['review_id']}").status_code == 403
    bob_review = other.get(f"/api/works/{sample_work}").get_json()["work"]["reviews"][0]
    assert bob_review["like_count"] == 1
    assert client.put(f"/api/users/{bob['user_id']}/follow").status_code == 200
    assert client.put(f"/api/users/{bob['user_id']}/follow").status_code == 200
    assert client.put(f"/api/users/{alice['user_id']}/follow").status_code == 400
    assert len(client.get(f"/api/users/{alice['user_id']}/following").get_json()["users"]) == 1
    assert len(client.get(f"/api/users/{bob['user_id']}/followers").get_json()["users"]) == 1
    assert len(client.get("/api/feed").get_json()["activities"]) == 2
    assert client.delete(f"/api/reviews/{review['review_id']}/like").status_code == 200
    assert client.delete(f"/api/users/{bob['user_id']}/follow").status_code == 200
    assert client.get("/api/feed").get_json()["activities"] == []


def test_list_creation_and_membership(client, sample_work):
    register(client, "curator")
    response = client.post("/api/lists", json={"name": "周末片单", "description": "测试"})
    assert response.status_code == 201
    list_id = response.get_json()["list_id"]
    assert client.put(
        f"/api/lists/{list_id}/items",
        json={"work_id": sample_work, "recommendation": "值得一看"},
    ).status_code == 200
    result = client.get(f"/api/lists/{list_id}").get_json()["list"]
    assert result["works"][0]["work"]["work_id"] == sample_work
    assert result["works"][0]["recommendation"] == "值得一看"
    assert client.delete(f"/api/lists/{list_id}/items/{sample_work}").status_code == 200
    assert client.delete(f"/api/lists/{list_id}").status_code == 200
