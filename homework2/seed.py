import json
import secrets
from pathlib import Path

from sqlalchemy import func
from werkzeug.security import generate_password_hash

from app import create_app, db
from app.models import Review, Tag, User, Work

DATA_FILE = Path(__file__).resolve().parent / "data" / "works.json"


def validate_record(record: object, index: int) -> None:
    if not isinstance(record, dict):
        raise ValueError(f"第 {index} 条作品必须是 JSON 对象")
    required = {"kind", "title", "release_year", "creator", "summary", "source_rating", "tags"}
    missing = required - record.keys()
    if missing:
        raise ValueError(f"第 {index} 条作品缺少字段：{', '.join(sorted(missing))}")
    if not isinstance(record["kind"], str) or record["kind"] not in {"movie", "book"}:
        raise ValueError(f"第 {index} 条作品 kind 必须是 movie 或 book")
    for field in ("title", "creator", "summary"):
        if not isinstance(record[field], str) or not record[field].strip():
            raise ValueError(f"第 {index} 条作品的 {field} 不能为空；请补充清洗后的原创内容")
    year = record["release_year"]
    if isinstance(year, bool) or not isinstance(year, int) or not 1000 <= year <= 2200:
        raise ValueError(f"第 {index} 条作品 release_year 必须是有效年份")
    source_rating = record["source_rating"]
    if (
        isinstance(source_rating, bool)
        or not isinstance(source_rating, (int, float))
        or not 0 <= source_rating <= 10
    ):
        raise ValueError(f"第 {index} 条作品 source_rating 必须在 0 到 10 之间")
    tags = record["tags"]
    if not isinstance(tags, list) or not tags or any(
        not isinstance(tag, str) or not tag.strip() for tag in tags
    ):
        raise ValueError(f"第 {index} 条作品至少需要一个非空标签")
    example_reviews = record.get("example_reviews", [])
    if (
        not isinstance(example_reviews, list)
        or len(example_reviews) > 1
        or any(
            not isinstance(review, str)
            or not review.startswith("【虚构演示短评】")
            for review in example_reviews
        )
    ):
        raise ValueError(
            f"第 {index} 条作品的 example_reviews 只能包含一条明确标注的虚构演示短评"
        )


def main() -> None:
    if not DATA_FILE.exists():
        raise SystemExit(
            "找不到 data/works.json。先运行 README 中的 fetch_douban.py 命令采集作品元数据。"
        )
    records = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise SystemExit("data/works.json 顶层必须是 JSON 数组")
    for index, record in enumerate(records, start=1):
        validate_record(record, index)

    app = create_app()
    with app.app_context():
        has_example_reviews = any(record.get("example_reviews") for record in records)
        demo_user = None
        if has_example_reviews:
            demo_user = User.query.filter_by(username="demo_reviews").first()
            if demo_user is None:
                demo_user = User(
                    username="demo_reviews",
                    nickname="虚构演示用户",
                    password_hash=generate_password_hash(secrets.token_urlsafe(48)),
                )
                db.session.add(demo_user)
                db.session.flush()

        imported = 0
        for record in records:
            required = {"kind", "title", "tags"}
            if not required.issubset(record):
                raise ValueError(f"作品数据缺少字段：{required - record.keys()}")
            work = None
            if record.get("source_url"):
                work = Work.query.filter_by(source_url=record["source_url"]).first()
            if work is None:
                work = Work.query.filter(
                    Work.kind == record["kind"],
                    func.lower(Work.title) == record["title"].strip().lower(),
                ).first()
            if work is None:
                work = Work(kind=record["kind"], title=record["title"].strip())
                db.session.add(work)
            work.release_year = record.get("release_year")
            work.creator = record.get("creator")
            work.summary = record.get("summary", "").strip()
            work.source_url = record.get("source_url")
            work.source_rating = record.get("source_rating")
            work.tags = []
            for name in dict.fromkeys(str(tag).strip() for tag in record["tags"] if str(tag).strip()):
                tag = Tag.query.filter_by(name=name).first()
                if tag is None:
                    tag = Tag(name=name)
                    db.session.add(tag)
                work.tags.append(tag)
            if demo_user is not None:
                db.session.flush()
                review_body = record.get("example_reviews", [])
                if review_body:
                    review = Review.query.filter_by(
                        user_id=demo_user.user_id,
                        work_id=work.work_id,
                    ).first()
                    if review is None:
                        db.session.add(
                            Review(
                                user_id=demo_user.user_id,
                                work_id=work.work_id,
                                body=review_body[0],
                            )
                        )
                    else:
                        review.body = review_body[0]
            imported += 1
        db.session.commit()
        print(f"导入/更新完成：处理 {imported} 条作品。")


if __name__ == "__main__":
    main()
