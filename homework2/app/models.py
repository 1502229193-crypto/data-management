from datetime import datetime, timezone

from app import db

work_tags = db.Table(
    "work_tags",
    db.Column("work_id", db.BigInteger, db.ForeignKey("works.work_id", ondelete="CASCADE"), primary_key=True),
    db.Column("tag_id", db.BigInteger, db.ForeignKey("tags.tag_id", ondelete="CASCADE"), primary_key=True),
)


class User(db.Model):
    __tablename__ = "users"
    __table_args__ = (
        db.CheckConstraint("length(trim(username)) > 0", name="users_username_not_blank"),
        db.CheckConstraint("length(trim(nickname)) > 0", name="users_nickname_not_blank"),
        db.Index("users_username_lower_uq", db.func.lower(db.column("username")), unique=True),
    )

    user_id = db.Column(db.BigInteger, primary_key=True)
    username = db.Column(db.String(40), nullable=False, unique=True)
    password_hash = db.Column(db.Text, nullable=False)
    nickname = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Work(db.Model):
    __tablename__ = "works"
    __table_args__ = (
        db.CheckConstraint("kind IN ('movie', 'book')", name="works_kind_valid"),
        db.CheckConstraint("length(trim(title)) > 0", name="works_title_not_blank"),
        db.CheckConstraint("release_year IS NULL OR release_year BETWEEN 1000 AND 2200", name="works_year_valid"),
        db.CheckConstraint(
            "source_rating IS NULL OR source_rating BETWEEN 0 AND 10",
            name="works_source_rating_valid",
        ),
    )

    work_id = db.Column(db.BigInteger, primary_key=True)
    kind = db.Column(db.String(10), nullable=False)
    title = db.Column(db.String(240), nullable=False)
    release_year = db.Column(db.SmallInteger)
    creator = db.Column(db.String(240))
    summary = db.Column(db.Text, nullable=False, default="")
    source_url = db.Column(db.Text)
    source_rating = db.Column(db.Numeric(3, 1))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    tags = db.relationship("Tag", secondary=work_tags, back_populates="works")


class Tag(db.Model):
    __tablename__ = "tags"
    __table_args__ = (
        db.CheckConstraint("length(trim(name)) > 0", name="tags_name_not_blank"),
    )

    tag_id = db.Column(db.BigInteger, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    works = db.relationship("Work", secondary=work_tags, back_populates="tags")


class WorkStatus(db.Model):
    __tablename__ = "work_statuses"
    __table_args__ = (
        db.CheckConstraint("status IN ('want', 'doing', 'done')", name="work_statuses_status_valid"),
    )

    user_id = db.Column(db.BigInteger, db.ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    work_id = db.Column(db.BigInteger, db.ForeignKey("works.work_id", ondelete="CASCADE"), primary_key=True)
    status = db.Column(db.String(10), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Rating(db.Model):
    __tablename__ = "ratings"
    __table_args__ = (
        db.UniqueConstraint("user_id", "work_id", name="ratings_one_per_user_work"),
        db.CheckConstraint("stars BETWEEN 1 AND 5", name="ratings_stars_valid"),
    )

    rating_id = db.Column(db.BigInteger, primary_key=True)
    user_id = db.Column(db.BigInteger, db.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    work_id = db.Column(db.BigInteger, db.ForeignKey("works.work_id", ondelete="CASCADE"), nullable=False)
    stars = db.Column(db.SmallInteger, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Review(db.Model):
    __tablename__ = "reviews"
    __table_args__ = (
        db.UniqueConstraint("user_id", "work_id", name="reviews_one_per_user_work"),
        db.CheckConstraint("length(trim(body)) > 0", name="reviews_body_not_blank"),
    )

    review_id = db.Column(db.BigInteger, primary_key=True)
    user_id = db.Column(db.BigInteger, db.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    work_id = db.Column(db.BigInteger, db.ForeignKey("works.work_id", ondelete="CASCADE"), nullable=False)
    body = db.Column(db.String(1000), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ReviewLike(db.Model):
    __tablename__ = "review_likes"

    user_id = db.Column(db.BigInteger, db.ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    review_id = db.Column(db.BigInteger, db.ForeignKey("reviews.review_id", ondelete="CASCADE"), primary_key=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class UserList(db.Model):
    __tablename__ = "user_lists"
    __table_args__ = (
        db.UniqueConstraint("owner_id", "name", name="user_lists_owner_name_uq"),
        db.CheckConstraint("length(trim(name)) > 0", name="user_lists_name_not_blank"),
    )

    list_id = db.Column(db.BigInteger, primary_key=True)
    owner_id = db.Column(db.BigInteger, db.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class UserListItem(db.Model):
    __tablename__ = "user_list_items"

    list_id = db.Column(db.BigInteger, db.ForeignKey("user_lists.list_id", ondelete="CASCADE"), primary_key=True)
    work_id = db.Column(db.BigInteger, db.ForeignKey("works.work_id", ondelete="CASCADE"), primary_key=True)
    recommendation = db.Column(db.String(500), nullable=False, default="")
    added_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Follow(db.Model):
    __tablename__ = "follows"
    __table_args__ = (
        db.CheckConstraint("follower_id <> followed_id", name="follows_cannot_follow_self"),
    )

    follower_id = db.Column(db.BigInteger, db.ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    followed_id = db.Column(db.BigInteger, db.ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
