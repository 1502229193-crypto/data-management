# 新豆瓣项目完成报告

**仓库地址：待提交代码后填写**

## 一、项目目标

实现基于 PostgreSQL 的影视/图书条目浏览、检索、用户评分短评和兴趣社区原型。

## 二、系统设计与核心 API

- 技术栈：Python、Flask、SQLAlchemy、PostgreSQL。
- 数据采集：说明实际采集的来源页面数、采集字段、清洗步骤；附实际提交的 `data/works.json`。
- API：参照 [README.md](README.md) 的接口表，说明登录、作品检索、评分评论和社区接口。

## 三、PostgreSQL 设计要点

说明表拆分与 ER 关系、主外键和唯一/CHECK 约束、索引、评分统计视图及不使用冗余统计字段的原因。可引用 [DATABASE_DESIGN.md](DATABASE_DESIGN.md)。

## 四、AI 使用过程

概述使用的 AI 工具、提示词、生成结果、AI 的错误/不足、本人的修改和独立设计。引用并补全 [AI_USAGE_LOG.md](AI_USAGE_LOG.md)。

## 五、测试结果

填写 `pytest` 的实际运行环境、命令、通过/失败数量；逐项补充 [TESTING.md](TESTING.md) 的实际结果。未实际执行的测试应明确标注。

## 六、遇到的问题及解决

填写 PostgreSQL 启动/连接、数据清洗、SQL 约束或 API 调试中实际遇到的问题及解决步骤。

## 七、总结与改进

总结本人理解的关键数据库设计，并列出当前限制和后续改进方向。
