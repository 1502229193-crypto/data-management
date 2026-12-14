from functools import wraps

from flask import Blueprint, jsonify, render_template, request, session
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app import db
from app.models import (
    Follow,
    Rating,
    Review,
    ReviewLike,
    Tag,
    User,
    UserList,
    UserListItem,
    Work,
    WorkStatus,
)

bp = Blueprint("main", __name__)
VALID_STATUSES = {"want", "doing", "done"}


def _payload() -> dict:
    if request.is_json:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}
    return request.form.to_dict()


def _user_id() -> int | None:
    return session.get("user_id")


def _integer(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _constraint_name(error: IntegrityError) -> str | None:
    return getattr(getattr(error.orig, "diag", None), "constraint_name", None)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user_id = _user_id()
        if user_id is None or db.session.get(User, user_id) is None:
            session.clear()
            return jsonify(error="请先登录"), 401
        return view(*args, **kwargs)

    return wrapped


def _work_dict(work: Work, average_rating=None, rating_count=0) -> dict:
    return {
        "work_id": work.work_id,
        "kind": work.kind,
        "title": work.title,
        "release_year": work.release_year,
        "creator": work.creator,
        "summary": work.summary,
        "source_url": work.source_url,
        "source_rating": float(work.source_rating) if work.source_rating is not None else None,
        "average_rating": round(float(average_rating), 2) if average_rating is not None else 0,
        "rating_count": int(rating_count or 0),
        "tags": [tag.name for tag in work.tags],
    }


def _work_and_stats(work_id: int):
    stats = (
        db.session.query(
            func.avg(Rating.stars).label("average_rating"),
            func.count(Rating.rating_id).label("rating_count"),
            func.count(Rating.rating_id).filter(Rating.stars == 1).label("stars_1"),
            func.count(Rating.rating_id).filter(Rating.stars == 2).label("stars_2"),
            func.count(Rating.rating_id).filter(Rating.stars == 3).label("stars_3"),
            func.count(Rating.rating_id).filter(Rating.stars == 4).label("stars_4"),
            func.count(Rating.rating_id).filter(Rating.stars == 5).label("stars_5"),
        )
        .filter(Rating.work_id == work_id)
        .one()
    )
    return stats


def _review_dict(review: Review, like_count: int, liked: bool = False) -> dict:
    author = db.session.get(User, review.user_id)
    return {
        "review_id": review.review_id,
        "user_id": review.user_id,
        "nickname": author.nickname if author else "",
        "work_id": review.work_id,
        "body": review.body,
        "created_at": review.created_at.isoformat(),
        "updated_at": review.updated_at.isoformat(),
        "like_count": int(like_count),
        "liked_by_me": liked,
    }


def _get_reviews(work_id: int) -> list[dict]:
    like_counts = (
        db.session.query(ReviewLike.review_id, func.count(ReviewLike.user_id).label("like_count"))
        .group_by(ReviewLike.review_id)
        .subquery()
    )
    rows = (
        db.session.query(Review, func.coalesce(like_counts.c.like_count, 0))
        .outerjoin(like_counts, Review.review_id == like_counts.c.review_id)
        .filter(Review.work_id == work_id)
        .order_by(Review.created_at.desc())
        .all()
    )
    current_user_id = _user_id()
    liked_review_ids = set()
    if current_user_id is not None:
        liked_review_ids = {
            row.review_id
            for row in db.session.query(ReviewLike.review_id).filter(
                ReviewLike.user_id == current_user_id,
                ReviewLike.review_id.in_([review.review_id for review, _ in rows]),
            )
        }
    return [
        _review_dict(review, count, review.review_id in liked_review_ids)
        for review, count in rows
    ]


@bp.get("/")
def home():
    query = request.args.get("q", "").strip()
    tag_name = request.args.get("tag", "").strip()
    works_query = db.session.query(Work)
    if query:
        works_query = works_query.filter(Work.title.ilike(f"%{query}%"))
    if tag_name:
        works_query = works_query.filter(Work.tags.any(Tag.name == tag_name))
    works = works_query.order_by(Work.title).limit(100).all()
    tags = Tag.query.order_by(Tag.name).all()
    return render_template("index.html", works=works, tags=tags, query=query, tag_name=tag_name)


@bp.get("/works/<int:work_id>")
def work_page(work_id: int):
    work = db.session.get(Work, work_id)
    if work is None:
        return "作品不存在", 404
    stats = _work_and_stats(work_id)
    return render_template(
        "work.html",
        work=work,
        average_rating=round(float(stats.average_rating), 2) if stats.average_rating else 0,
        rating_count=stats.rating_count,
        reviews=_get_reviews(work_id),
        logged_in=_user_id() is not None,
    )


@bp.get("/api/works")
def list_works():
    query = request.args.get("q", "").strip()
    tag_name = request.args.get("tag", "").strip()
    kind = request.args.get("kind", "").strip()
    sort = request.args.get("sort", "title")
    stats = (
        db.session.query(
            Rating.work_id.label("work_id"),
            func.avg(Rating.stars).label("average_rating"),
            func.count(Rating.rating_id).label("rating_count"),
        )
        .group_by(Rating.work_id)
        .subquery()
    )
    works_query = db.session.query(Work, stats.c.average_rating, stats.c.rating_count).outerjoin(
        stats, Work.work_id == stats.c.work_id
    )
    if query:
        works_query = works_query.filter(Work.title.ilike(f"%{query}%"))
    if tag_name:
        works_query = works_query.filter(Work.tags.any(Tag.name == tag_name))
    if kind:
        if kind not in {"movie", "book"}:
            return jsonify(error="kind 只能是 movie 或 book"), 400
        works_query = works_query.filter(Work.kind == kind)
    if sort == "rating":
        works_query = works_query.order_by(
            stats.c.average_rating.desc().nullslast(),
            stats.c.rating_count.desc().nullslast(),
            Work.title,
        )
    else:
        works_query = works_query.order_by(Work.title)
    rows = works_query.limit(100).all()
    return jsonify(works=[_work_dict(work, average, count) for work, average, count in rows])


@bp.get("/api/works/<int:work_id>")
def get_work(work_id: int):
    work = db.session.get(Work, work_id)
    if work is None:
        return jsonify(error="作品不存在"), 404
    stats = _work_and_stats(work_id)
    result = _work_dict(work, stats.average_rating, stats.rating_count)
    result["star_distribution"] = {str(star): int(getattr(stats, f"stars_{star}")) for star in range(1, 6)}
    result["reviews"] = _get_reviews(work_id)
    return jsonify(work=result)


@bp.get("/api/rankings")
def rankings():
    stats = (
        db.session.query(
            Rating.work_id.label("work_id"),
            func.avg(Rating.stars).label("average_rating"),
            func.count(Rating.rating_id).label("rating_count"),
        )
        .group_by(Rating.work_id)
        .subquery()
    )
    rows = (
        db.session.query(Work, stats.c.average_rating, stats.c.rating_count)
        .join(stats, Work.work_id == stats.c.work_id)
        .order_by(stats.c.average_rating.desc(), stats.c.rating_count.desc(), Work.title)
        .limit(50)
        .all()
    )
    return jsonify(works=[_work_dict(work, average, count) for work, average, count in rows])


@bp.post("/api/auth/register")
def register():
    data = _payload()
    username = data.get("username")
    password = data.get("password")
    nickname = data.get("nickname")
    if (
        not isinstance(username, str)
        or not isinstance(password, str)
        or not isinstance(nickname, str)
    ):
        return jsonify(error="用户名、密码和昵称必须是文本"), 400
    username = username.strip()
    nickname = nickname.strip()
    if not username or not nickname or len(password) < 8:
        return jsonify(error="用户名和昵称不能为空，密码至少 8 位"), 400
    if len(username) > 40 or len(nickname) > 80:
        return jsonify(error="用户名最多 40 字符，昵称最多 80 字符"), 400
    if User.query.filter(func.lower(User.username) == username.lower()).first():
        return jsonify(error="用户名已存在"), 409
    user = User(username=username, password_hash=generate_password_hash(password), nickname=nickname)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        if _constraint_name(error) in {"users_username_key", "users_username_lower_uq"}:
            return jsonify(error="用户名已存在"), 409
        raise
    session["user_id"] = user.user_id
    return jsonify(user_id=user.user_id, username=user.username, nickname=user.nickname), 201


@bp.post("/api/auth/login")
def login():
    data = _payload()
    username = data.get("username")
    password = data.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify(error="用户名或密码错误"), 401
    username = username.strip()
    user = User.query.filter(func.lower(User.username) == username.lower()).first()
    if user is None or not check_password_hash(user.password_hash, password):
        return jsonify(error="用户名或密码错误"), 401
    session.clear()
    session["user_id"] = user.user_id
    return jsonify(user_id=user.user_id, username=user.username, nickname=user.nickname)


@bp.post("/api/auth/logout")
def logout():
    session.clear()
    return jsonify(message="已退出登录")


@bp.get("/api/me")
@login_required
def profile():
    user = db.session.get(User, _user_id())
    ratings = Rating.query.filter_by(user_id=user.user_id).order_by(Rating.updated_at.desc()).all()
    reviews = Review.query.filter_by(user_id=user.user_id).order_by(Review.updated_at.desc()).all()
    statuses = WorkStatus.query.filter_by(user_id=user.user_id).all()
    lists = UserList.query.filter_by(owner_id=user.user_id).order_by(UserList.created_at.desc()).all()
    return jsonify(
        user={"user_id": user.user_id, "username": user.username, "nickname": user.nickname},
        ratings=[
            {"work_id": rating.work_id, "stars": rating.stars, "updated_at": rating.updated_at.isoformat()}
            for rating in ratings
        ],
        reviews=[{"review_id": review.review_id, "work_id": review.work_id, "body": review.body} for review in reviews],
        statuses=[{"work_id": status.work_id, "status": status.status} for status in statuses],
        lists=[{"list_id": item.list_id, "name": item.name} for item in lists],
    )


@bp.put("/api/works/<int:work_id>/rating")
@bp.post("/api/works/<int:work_id>/rating")
@login_required
def save_rating(work_id: int):
    if db.session.get(Work, work_id) is None:
        return jsonify(error="作品不存在"), 404
    data = _payload()
    stars = _integer(data.get("stars"))
    if stars is None:
        return jsonify(error="stars 必须是 1 到 5 的整数"), 400
    if stars not in range(1, 6):
        return jsonify(error="stars 必须是 1 到 5 的整数"), 400
    statement = insert(Rating).values(user_id=_user_id(), work_id=work_id, stars=stars)
    statement = statement.on_conflict_do_update(
        index_elements=[Rating.user_id, Rating.work_id],
        set_={"stars": stars, "updated_at": func.now()},
    )
    db.session.execute(statement)
    db.session.commit()
    return jsonify(message="评分已保存", work_id=work_id, stars=stars)


@bp.delete("/api/works/<int:work_id>/rating")
@login_required
def delete_rating(work_id: int):
    Rating.query.filter_by(user_id=_user_id(), work_id=work_id).delete()
    db.session.commit()
    return jsonify(message="评分已删除")


@bp.put("/api/works/<int:work_id>/status")
@bp.post("/api/works/<int:work_id>/status")
@login_required
def save_status(work_id: int):
    if db.session.get(Work, work_id) is None:
        return jsonify(error="作品不存在"), 404
    status = _payload().get("status")
    if not isinstance(status, str) or status not in VALID_STATUSES:
        return jsonify(error="status 只能是 want、doing 或 done"), 400
    statement = insert(WorkStatus).values(user_id=_user_id(), work_id=work_id, status=status)
    statement = statement.on_conflict_do_update(
        index_elements=[WorkStatus.user_id, WorkStatus.work_id],
        set_={"status": status, "updated_at": func.now()},
    )
    db.session.execute(statement)
    db.session.commit()
    return jsonify(message="作品状态已保存", status=status)


@bp.post("/api/works/<int:work_id>/reviews")
@bp.put("/api/works/<int:work_id>/reviews")
@login_required
def save_review(work_id: int):
    if db.session.get(Work, work_id) is None:
        return jsonify(error="作品不存在"), 404
    body = _payload().get("body")
    if not isinstance(body, str):
        return jsonify(error="短评必须是文本"), 400
    body = body.strip()
    if not body or len(body) > 1000:
        return jsonify(error="短评不能为空且最多 1000 字符"), 400
    statement = insert(Review).values(user_id=_user_id(), work_id=work_id, body=body)
    statement = statement.on_conflict_do_update(
        index_elements=[Review.user_id, Review.work_id],
        set_={"body": body, "updated_at": func.now()},
    )
    db.session.execute(statement)
    db.session.commit()
    return jsonify(message="短评已保存", work_id=work_id)


@bp.delete("/api/reviews/<int:review_id>")
@login_required
def delete_review(review_id: int):
    review = db.session.get(Review, review_id)
    if review is None:
        return jsonify(error="短评不存在"), 404
    if review.user_id != _user_id():
        return jsonify(error="只能删除自己的短评"), 403
    db.session.delete(review)
    db.session.commit()
    return jsonify(message="短评已删除")


@bp.put("/api/reviews/<int:review_id>/like")
@login_required
def like_review(review_id: int):
    review = db.session.get(Review, review_id)
    if review is None:
        return jsonify(error="短评不存在"), 404
    if review.user_id == _user_id():
        return jsonify(error="不能给自己的短评点赞"), 400
    statement = insert(ReviewLike).values(user_id=_user_id(), review_id=review_id)
    db.session.execute(statement.on_conflict_do_nothing(index_elements=[ReviewLike.user_id, ReviewLike.review_id]))
    db.session.commit()
    return jsonify(message="点赞成功")


@bp.delete("/api/reviews/<int:review_id>/like")
@login_required
def unlike_review(review_id: int):
    ReviewLike.query.filter_by(user_id=_user_id(), review_id=review_id).delete()
    db.session.commit()
    return jsonify(message="已取消点赞")


@bp.get("/api/lists")
def list_collections():
    owner_id = request.args.get("owner_id", type=int)
    lists_query = UserList.query
    if owner_id is not None:
        lists_query = lists_query.filter_by(owner_id=owner_id)
    lists = lists_query.order_by(UserList.created_at.desc()).limit(100).all()
    return jsonify(
        lists=[
            {
                "list_id": item.list_id,
                "owner_id": item.owner_id,
                "name": item.name,
                "description": item.description,
                "created_at": item.created_at.isoformat(),
            }
            for item in lists
        ]
    )


@bp.post("/api/lists")
@login_required
def create_list():
    data = _payload()
    name = data.get("name")
    description = data.get("description", "")
    if not isinstance(name, str) or not isinstance(description, str):
        return jsonify(error="片单名称和简介必须是文本"), 400
    name = name.strip()
    description = description.strip()
    if not name or len(name) > 120:
        return jsonify(error="片单名称不能为空且最多 120 字符"), 400
    item = UserList(owner_id=_user_id(), name=name, description=description)
    db.session.add(item)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        if _constraint_name(error) == "user_lists_owner_name_uq":
            return jsonify(error="你已经创建过同名片单"), 409
        raise
    return jsonify(list_id=item.list_id, name=item.name), 201


@bp.get("/api/lists/<int:list_id>")
def get_list(list_id: int):
    item = db.session.get(UserList, list_id)
    if item is None:
        return jsonify(error="片单不存在"), 404
    owner = db.session.get(User, item.owner_id)
    rows = (
        db.session.query(UserListItem, Work)
        .join(Work, Work.work_id == UserListItem.work_id)
        .filter(UserListItem.list_id == list_id)
        .order_by(UserListItem.added_at)
        .all()
    )
    return jsonify(
        list={
            "list_id": item.list_id,
            "owner_id": item.owner_id,
            "owner_nickname": owner.nickname,
            "name": item.name,
            "description": item.description,
            "works": [
                {"work": _work_dict(work), "recommendation": link.recommendation}
                for link, work in rows
            ],
        }
    )


@bp.put("/api/lists/<int:list_id>/items")
@bp.post("/api/lists/<int:list_id>/items")
@login_required
def add_list_item(list_id: int):
    item = db.session.get(UserList, list_id)
    if item is None:
        return jsonify(error="片单不存在"), 404
    if item.owner_id != _user_id():
        return jsonify(error="只能修改自己的片单"), 403
    data = _payload()
    work_id = _integer(data.get("work_id"))
    if work_id is None:
        return jsonify(error="work_id 必须是整数"), 400
    if db.session.get(Work, work_id) is None:
        return jsonify(error="作品不存在"), 404
    recommendation = data.get("recommendation", "")
    if not isinstance(recommendation, str):
        return jsonify(error="推荐语必须是文本"), 400
    recommendation = recommendation.strip()
    if len(recommendation) > 500:
        return jsonify(error="推荐语最多 500 字符"), 400
    statement = insert(UserListItem).values(
        list_id=list_id, work_id=work_id, recommendation=recommendation
    )
    statement = statement.on_conflict_do_update(
        index_elements=[UserListItem.list_id, UserListItem.work_id],
        set_={"recommendation": recommendation},
    )
    db.session.execute(statement)
    db.session.commit()
    return jsonify(message="作品已加入片单")


@bp.delete("/api/lists/<int:list_id>/items/<int:work_id>")
@login_required
def remove_list_item(list_id: int, work_id: int):
    item = db.session.get(UserList, list_id)
    if item is None:
        return jsonify(error="片单不存在"), 404
    if item.owner_id != _user_id():
        return jsonify(error="只能修改自己的片单"), 403
    UserListItem.query.filter_by(list_id=list_id, work_id=work_id).delete()
    db.session.commit()
    return jsonify(message="作品已移出片单")


@bp.delete("/api/lists/<int:list_id>")
@login_required
def delete_list(list_id: int):
    item = db.session.get(UserList, list_id)
    if item is None:
        return jsonify(error="片单不存在"), 404
    if item.owner_id != _user_id():
        return jsonify(error="只能删除自己的片单"), 403
    db.session.delete(item)
    db.session.commit()
    return jsonify(message="片单已删除")


@bp.put("/api/users/<int:target_id>/follow")
@login_required
def follow_user(target_id: int):
    if target_id == _user_id():
        return jsonify(error="不能关注自己"), 400
    if db.session.get(User, target_id) is None:
        return jsonify(error="用户不存在"), 404
    statement = insert(Follow).values(follower_id=_user_id(), followed_id=target_id)
    db.session.execute(statement.on_conflict_do_nothing(index_elements=[Follow.follower_id, Follow.followed_id]))
    db.session.commit()
    return jsonify(message="已关注")


@bp.delete("/api/users/<int:target_id>/follow")
@login_required
def unfollow_user(target_id: int):
    Follow.query.filter_by(follower_id=_user_id(), followed_id=target_id).delete()
    db.session.commit()
    return jsonify(message="已取消关注")


@bp.get("/api/users/<int:user_id>/following")
def following(user_id: int):
    rows = (
        db.session.query(User)
        .join(Follow, Follow.followed_id == User.user_id)
        .filter(Follow.follower_id == user_id)
        .order_by(User.nickname)
        .all()
    )
    return jsonify(users=[{"user_id": user.user_id, "nickname": user.nickname} for user in rows])


@bp.get("/api/users/<int:user_id>/followers")
def followers(user_id: int):
    rows = (
        db.session.query(User)
        .join(Follow, Follow.follower_id == User.user_id)
        .filter(Follow.followed_id == user_id)
        .order_by(User.nickname)
        .all()
    )
    return jsonify(users=[{"user_id": user.user_id, "nickname": user.nickname} for user in rows])


@bp.get("/api/feed")
@login_required
def activity_feed():
    followed_ids = db.session.query(Follow.followed_id).filter(Follow.follower_id == _user_id())
    rating_rows = (
        db.session.query(Rating, User.nickname, Work.title)
        .join(User, User.user_id == Rating.user_id)
        .join(Work, Work.work_id == Rating.work_id)
        .filter(Rating.user_id.in_(followed_ids))
        .order_by(Rating.updated_at.desc())
        .limit(50)
        .all()
    )
    review_rows = (
        db.session.query(Review, User.nickname, Work.title)
        .join(User, User.user_id == Review.user_id)
        .join(Work, Work.work_id == Review.work_id)
        .filter(Review.user_id.in_(followed_ids))
        .order_by(Review.updated_at.desc())
        .limit(50)
        .all()
    )
    activities = [
        {
            "type": "rating",
            "user_id": rating.user_id,
            "nickname": nickname,
            "work_id": rating.work_id,
            "work_title": title,
            "stars": rating.stars,
            "created_at": rating.updated_at.isoformat(),
        }
        for rating, nickname, title in rating_rows
    ]
    activities.extend(
        {
            "type": "review",
            "user_id": review.user_id,
            "nickname": nickname,
            "work_id": review.work_id,
            "work_title": title,
            "body": review.body,
            "created_at": review.updated_at.isoformat(),
        }
        for review, nickname, title in review_rows
    )
    activities.sort(key=lambda activity: activity["created_at"], reverse=True)
    return jsonify(activities=activities[:50])
