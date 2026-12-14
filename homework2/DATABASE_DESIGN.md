# PostgreSQL 数据库设计

## 1. 需求与实体

系统包含账号、作品、标签、用户记录、评分、短评、点赞、片单和关注关系。电影与图书放入统一的 `works` 主表，由 `kind` 区分；标签以多对多关系关联作品。一个用户对一部作品最多有一条评分、一条短评和一个状态；评分与短评分表，允许用户分别维护。

## 2. ER 图

```mermaid
erDiagram
    users ||--o{ ratings : rates
    works ||--o{ ratings : receives
    users ||--o{ reviews : writes
    works ||--o{ reviews : receives
    users ||--o{ work_statuses : tracks
    works ||--o{ work_statuses : tracked
    works ||--o{ work_tags : classified
    tags ||--o{ work_tags : labels
    users ||--o{ user_lists : owns
    user_lists ||--o{ user_list_items : contains
    works ||--o{ user_list_items : included
    users ||--o{ review_likes : likes
    reviews ||--o{ review_likes : receives
    users ||--o{ follows : follower
    users ||--o{ follows : followed
```

## 3. 表结构

所有时间字段均为 `TIMESTAMPTZ`，主键均为 `BIGINT IDENTITY`（关系表的复合主键除外）。`NOT NULL` 字段在表中注明；外键删除策略为 `ON DELETE CASCADE`，清理用户、作品或片单时不会留下孤儿记录。

| 表 | 字段（类型；必填；约束/含义） |
|---|---|
| `users` | `user_id` PK；`username` VARCHAR(40) 唯一且忽略大小写唯一；`password_hash` TEXT 密码哈希；`nickname` VARCHAR(80)；`created_at` 注册时间 |
| `works` | `work_id` PK；`kind` VARCHAR(10)，仅 movie/book；`title` VARCHAR(240)；`release_year` SMALLINT，可空；`creator` VARCHAR(240)，导演/作者；`summary` TEXT；`source_url` TEXT；`source_rating` NUMERIC(3,1)，来源评分 0–10，不参与本系统统计；`created_at` |
| `tags` | `tag_id` PK；`name` VARCHAR(80) 唯一 |
| `work_tags` | `work_id` FK、`tag_id` FK，复合 PK；表达作品与标签的多对多 |
| `work_statuses` | `user_id` FK、`work_id` FK，复合 PK；`status` 仅 want/doing/done；`updated_at` |
| `ratings` | `rating_id` PK；`user_id` FK、`work_id` FK；`stars` SMALLINT 1–5；时间字段；`(user_id,work_id)` 唯一 |
| `reviews` | `review_id` PK；`user_id` FK、`work_id` FK；`body` VARCHAR(1000) 非空；时间字段；`(user_id,work_id)` 唯一 |
| `review_likes` | `user_id` FK、`review_id` FK，复合 PK；`created_at`；复合主键防重复点赞 |
| `user_lists` | `list_id` PK；`owner_id` FK；`name` VARCHAR(120)；`description` TEXT；`created_at`；`(owner_id,name)` 唯一 |
| `user_list_items` | `list_id` FK、`work_id` FK，复合 PK；`recommendation` VARCHAR(500)；`added_at` |
| `follows` | `follower_id`、`followed_id` FK，复合 PK；`created_at`；CHECK 禁止关注自己 |

`reviews` 独立于 `ratings`，因此用户可以只评分或只写短评；每人每作品最多一条短评，更新时修改该记录。

## 4. 约束与索引

- 主键和外键：标识实体并保证关系有效；级联删除保证无孤儿关系。
- 唯一约束：用户名、标签名、片单名称（同一所有者范围内）、评分和短评的用户/作品组合；点赞、关注、状态和片单作品使用复合主键。
- CHECK：作品类型、年份、来源评分、用户评分星级、状态值和非空白文本；关注表禁止 `follower_id = followed_id`。
- `users_username_lower_uq`：用户名大小写不敏感唯一，避免 `Alice` 和 `alice` 成为不同账号。
- `works_title_trgm_idx`：GIN + `pg_trgm`，用于标题包含式检索；扩展由 `schema.sql` 创建。
- `works_kind_idx`：按电影/图书筛选。
- `work_tags_tag_idx`：从标签反向查找作品；`work_tags` 主键支持从作品查标签。
- 评分、短评、点赞、片单和关注表分别为常用用户 ID、作品 ID、关系目标和时间排序建索引。

## 5. 平均分、评分人数和星级分布

`work_rating_stats` 是普通 PostgreSQL 视图，不把统计值冗余写回作品表。视图从 `ratings` 聚合每部作品的平均分、评分数以及 1–5 星人数；新增、修改和删除评分后，下一次查询立即按当前数据计算，不需要触发器同步缓存，也避免统计字段和明细不一致。作品详情与高分榜 API 使用同一业务聚合逻辑。来源网站评分单独存入 `works.source_rating`。

点赞数通过 `review_like_counts` 视图聚合，不在短评表中维护冗余计数。

## 6. 设计取舍

- 作品的共有信息集中在 `works`，电影/图书差异由类型字段和 `creator` 表达；本项目字段范围较小，暂不拆电影/图书子表。
- 标签独立存储，避免作品表内逗号拼接，支持可靠筛选和标签复用。
- 用户作品状态与评分分开，避免状态变更被误当作评分变更。
- 评分和短评分表，点赞独立关联短评，关注用用户自关联表表达。
- 统计使用视图即时计算，适用于本项目规模；数据量扩大后可再评估物化视图和增量刷新。
