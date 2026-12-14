import pytest

from seed import validate_record


def valid_book():
    return {
        "kind": "book",
        "title": "测试书目",
        "release_year": 2025,
        "creator": "测试作者",
        "summary": "由学生原创的一句话简介。",
        "source_rating": 8.5,
        "tags": ["文学"],
    }


def test_seed_validation_rejects_missing_original_synopsis():
    record = valid_book()
    record["summary"] = ""
    with pytest.raises(ValueError, match="summary"):
        validate_record(record, 1)


def test_seed_validation_accepts_complete_metadata():
    validate_record(valid_book(), 1)


def test_seed_validation_requires_demo_reviews_to_be_labeled():
    record = valid_book()
    record["example_reviews"] = ["普通评论"]
    with pytest.raises(ValueError, match="虚构演示短评"):
        validate_record(record, 1)


@pytest.mark.parametrize("rating", [-0.1, 10.1, True])
def test_seed_validation_rejects_invalid_source_rating(rating):
    record = valid_book()
    record["source_rating"] = rating
    with pytest.raises(ValueError, match="source_rating"):
        validate_record(record, 1)
