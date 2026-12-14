# 新豆瓣：PostgreSQL 影音书评分与兴趣社区

使用 Flask、SQLAlchemy 和 PostgreSQL 的课程项目。业务数据仅保存在 PostgreSQL；不使用 SQLite 等数据库。

## 环境准备

- macOS（Apple Silicon）和 Python 3.10+
- PostgreSQL 14+，并确认服务正在运行
- `pg_isready -h localhost -p 5432` 应返回 `accepting connections`

如果还没有 `.env`，在本目录下运行：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

开发环境已创建 `newdouban` 专用数据库并执行 `schema.sql`；本机 `.env` 已生成且被 Git 忽略。不要覆盖现有 `.env`，也不要提交它。新环境首次安装时，再按模板填写自己的连接信息和随机 `SECRET_KEY`。

在 VS Code 中请选择本项目的 Python 解释器：`大作业2/.venv/bin/python`。

编辑 `.env`，填写本机数据库连接和随机 `SECRET_KEY`。不要把真实密码提交到代码仓库。示例：

```text
DATABASE_URL=postgresql+psycopg://数据库用户名:数据库密码@localhost:5432/数据库名
SECRET_KEY=请替换为随机长字符串
```

如果用户名或密码含有 `@`、`/`、`:` 等 URI 特殊字符，需要先进行 URL 编码。

## 建库、建表和导入初始数据

先创建一个空数据库（或者在 PostgreSQL 客户端中手动创建），然后在终端运行：

```bash
psql -h localhost -p 5432 -U 数据库用户名 -d 数据库名 -f schema.sql
```

`schema.sql` 会创建 PostgreSQL `pg_trgm` 扩展、关系表、约束、索引和评分统计视图。若扩展创建权限不足，请使用数据库管理员账号创建扩展后再执行脚本。

从你提供的作品页或分类/榜单页采集少量公开作品的基础元数据：

```bash
python scripts/fetch_douban.py --urls \
  'https://book.douban.com/tag/旅行' \
  'https://book.douban.com/tag/哲学' \
  'https://book.douban.com/tag/科幻' \
  'https://movie.douban.com/chart' \
  'https://movie.douban.com/cinema/nowplaying/shanghai' \
  --limit 5
```

脚本每次请求间隔 2 秒，只访问代码明确允许的豆瓣公开电影/图书条目、分类和榜单页；最终条目数最多 20。受限条目会跳过并报告；分类页本身受限时会停止，不尝试绕过。它仅收集标题、年份、导演/作者、标签和来源评分，不复制作品简介或用户短评。检查生成的 `data/works.json`，自行补写经核实、自己撰写的简介，再导入：

如果要保留当前数据并追加新的条目，在采集命令中添加 `--append` 参数。

```bash
python seed.py
```

必须保留清洗后的 `data/works.json` 作为提交数据的一部分。该文件初始不会随代码生成；请用你实际采集、核对后的少量数据替换/生成它。导入前每条记录必须有简介、年份、作者/导演、标签和有效来源评分；缺字段时 `seed.py` 会报错并停止。来源站评分与本系统用户评分分开保存。当前每条图书记录含一条明确标注的虚构演示短评，由不可登录的演示用户发布；未复制豆瓣短评。后续可用注册账号添加自己的原创短评。

## 启动

```bash
python run.py
```

打开 <http://127.0.0.1:5000>。首页可搜索作品、按标签筛选、注册和登录；作品详情页支持评分、状态标记、短评和点赞。片单、关注、动态等功能通过下列 JSON API 演示。

## 核心 API

登录状态保存在 Flask session cookie 中。注册/登录成功后，同一客户端的后续请求自动带上 session。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/works?q=关键词&tag=标签&kind=movie` | 搜索/筛选作品 |
| GET | `/api/works/<work_id>` | 作品详情、社区评分分布和短评 |
| GET | `/api/rankings` | 社区评分高分榜 |
| POST | `/api/auth/register` | 注册，JSON: `username`, `password`, `nickname` |
| POST | `/api/auth/login`、`/api/auth/logout` | 登录、退出 |
| GET | `/api/me` | 当前用户的评分、状态、短评和片单 |
| PUT/DELETE | `/api/works/<id>/rating` | 新增/修改/删除自己的评分 |
| PUT | `/api/works/<id>/status` | 保存 `want`、`doing` 或 `done` 状态 |
| PUT/DELETE | `/api/works/<id>/reviews`、`/api/reviews/<id>` | 新增/修改/删除自己的短评 |
| PUT/DELETE | `/api/reviews/<id>/like` | 点赞/取消点赞 |
| GET/POST | `/api/lists` | 查看公开片单、创建片单 |
| GET/PUT/DELETE | `/api/lists/<id>` 及 `/items` | 查看/维护片单和作品 |
| PUT/DELETE | `/api/users/<id>/follow` | 关注/取消关注 |
| GET | `/api/users/<id>/following`、`/followers` | 关注列表和粉丝列表 |
| GET | `/api/feed` | 查看关注用户的评分和短评动态 |

状态码和错误信息以 JSON 返回；未登录的写操作返回 `401`。

## 测试

测试只允许连接显式指定的独立测试库，且数据库名必须包含 `test`，以免误删开发数据：

```bash
.venv/bin/python -m pytest -q
```

用例步骤和预期结果见 [TESTING.md](TESTING.md)。实际执行结果应在数据库服务可用后补录。

## 文档

- [数据库设计](DATABASE_DESIGN.md)：实体关系、字段、约束、索引和评分统计
- [测试记录](TESTING.md)：测试步骤、输入、预期/实际结果
- [AI 使用日志](AI_USAGE_LOG.md)：本次协助的提示和产出，后续使用请继续追加
- [项目报告模板](REPORT_TEMPLATE.md)：提交前填写仓库地址、测试实测结果和问题总结
