"""Study / life / inbox seed notes."""

from __future__ import annotations

from .specs import NoteSpec, d, md

NOTES: list[NoteSpec] = [
    NoteSpec(
        key="smart-notes",
        group="学习/读书笔记",
        created=d(40),
        edited=d(9),
        body=md(r"""
            ---
            title: 《卡片笔记写作法》读书笔记
            tags: [读书, 笔记方法]
            rating: 4
            source: https://example.com/books/how-to-take-smart-notes
            ---

            # 核心观点

            - **永久笔记**用自己的话重写，而不是摘抄原文。
            - 笔记的价值来自**连接**：每条新笔记都要链接到已有的笔记。
            - 「文献笔记 → 永久笔记 → 项目」三步流转，Inbox 只是缓冲区。

            ## 对我的启发

            1. Inbox 不能当作仓库，每周日必须清空。
            2. 读书时先写文献笔记（短、带出处），再沉淀永久笔记。
            3. Meow Memo 的「短期 → 中期 → 长期」记忆流转本质上就是同一套方法。

            ## 摘录

            > 我们不是为了收藏而记笔记，而是为了思考。

            ## 行动

            - [ ] 给每篇永久笔记加一个「它改变了什么」的小节
            - [x] 在 README 里写下分组与标签约定
        """),
    ),
    NoteSpec(
        key="ddia",
        title="《设计数据密集型应用》第 5～6 章：复制与分区",
        group="学习/读书笔记",
        tags=["读书", "分布式"],
        created=d(12),
        edited=d(4),
        body=md(r"""
            # 《设计数据密集型应用》第 5～6 章：复制与分区

            ## 第 5 章 复制

            - 三种复制方式：**单主**、**多主**、**无主**。
            - 复制延迟问题 → 读己之写、单调读、一致前缀读。
            - 主从切换要小心「脑裂」：需要 fencing token。

            ## 第 6 章 分区

            - 按 key 范围分区 vs 哈希分区：
              - 范围：利于范围扫描，容易热点；
              - 哈希：分布均匀，不支持范围查询。
            - 分区数一旦确定很难更改，采用**固定分区数 × 分区再平衡**更稳。

            ## 与 Meow Memo 的联系

            Meow Memo 单机 SQLite / PostgreSQL 不涉及分区，但「租户隔离」本质上是逻辑分区：所有查询强制带 `tenant_id`。

            ## 疑问

            - [ ] PostgreSQL 的声明式分区在 asyncpg 下需要注意什么？
        """),
    ),
    NoteSpec(
        key="paper-attention",
        title="Paper Notes: Attention Is All You Need",
        group="学习/读书笔记",
        tags=["paper", "deep-learning"],
        created=d(33),
        body=md(r"""
            # Attention Is All You Need — Paper Notes

            - **Authors**: Vaswani et al., 2017
            - **Link**: https://arxiv.org/abs/1706.03762

            ## Summary

            Replaces recurrence with **self-attention**: every token attends to all others, enabling full parallelism during training.

            ## Key ideas

            1. **Scaled dot-product attention**: `softmax(QKᵀ / √d_k) V`.
            2. **Multi-head attention**: attend to different representation subspaces.
            3. **Positional encoding**: sine/cosine, since there is no recurrence.

            ## Questions for myself

            - [ ] Why divide by √d_k? (A: large dot products push softmax into saturated regions.)
            - [ ] Re-read §3.2 on how heads are concatenated and projected.
        """),
    ),
    NoteSpec(
        key="sqlalchemy-cheatsheet",
        title="SQLAlchemy 2.0 异步用法速查",
        group="学习/技术摘录",
        tags=["python", "sqlalchemy"],
        created=d(16),
        body=md(r"""
            # SQLAlchemy 2.0 异步用法速查

            ```python
            from sqlalchemy import select
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

            engine = create_async_engine("sqlite+aiosqlite:///./data/app.db")
            SessionLocal = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

            # 1) 查询单条
            async def get_user(db: AsyncSession, user_id: str) -> User | None:
                res = await db.execute(select(User).where(User.id == user_id))
                return res.scalar_one_or_none()

            # 2) 查询列表并分页
            stmt = (
                select(Note)
                .where(Note.tenant_id == tenant_id, Note.deleted_at.is_(None))
                .order_by(desc(Note.updated_at))
                .limit(50)
                .offset(0)
            )
            notes = (await db.execute(stmt)).scalars().all()

            # 3) 写入 + 提交
            db.add(Note(title="hello", content="world"))
            await db.commit()
            ```

            ## 注意事项

            - `expire_on_commit=False`，否则 commit 后访问属性会触发隐式 IO 报错。
            - SQLite 下 `DateTime(timezone=True)` 读回是 naive datetime，出口统一走 `ensure_utc()`。
            - `select()` 风格自 2.0 起为唯一推荐写法，遗留 `Query` API 不再推荐。
        """),
    ),
    NoteSpec(
        key="uv-commands",
        title="uv 常用命令",
        group="学习/技术摘录",
        tags=["python", "工具"],
        created=d(9),
        body=md(r"""
            # uv 常用命令

            ```bash
            # 初始化 / 同步依赖（按 pyproject + uv.lock）
            uv sync --python 3.13

            # 在项目虚拟环境中执行命令
            uv run python scripts/seed_dev_data.py
            uv run uvicorn app.main:app --reload --port 28419

            # 添加 / 移除依赖
            uv add "httpx>=0.28"
            uv add --dev pytest
            uv remove pytest

            # 锁定与升级
            uv lock
            uv lock --upgrade-package fastapi

            # 查看 / 清理缓存
            uv cache dir
            uv cache prune
            ```

            ## 常用环境变量

            - `UV_PYTHON=3.13` 指定解释器
            - `UV_PROJECT_ENVIRONMENT=.venv` 指定虚拟环境路径
        """),
    ),
    NoteSpec(
        key="sqlite-wal",
        title="SQLite WAL 模式要点",
        group="学习/技术摘录",
        tags=["sqlite", "数据库"],
        source="Claude Desktop",
        created=d(6),
        body=md(r"""
            # SQLite WAL 模式要点

            > 由 Claude Desktop 通过 MCP 整理。

            - **WAL**（Write-Ahead Logging）：写先追加到 `-wal` 文件，读不阻塞写。
            - 读并发无上限，但**同一时刻仍只有一个写者**。
            - 会产生 `-wal` 与 `-shm` 两个伴生文件，不要手工删除。
            - `PRAGMA journal_mode=WAL` 是持久设置；`PRAGMA synchronous=NORMAL` 是推荐搭配。
            - 长事务会阻止 checkpoint，导致 WAL 文件持续增长。
            - 连接池场景下注意 `check_same_thread=False`（aiosqlite 已处理）。

            ```sql
            PRAGMA journal_mode = WAL;
            PRAGMA synchronous = NORMAL;
            PRAGMA busy_timeout = 5000;
            PRAGMA wal_checkpoint(TRUNCATE);
            ```

            ## 与 Meow Memo 的关系

            `build_engine()` 在每个连接建立时执行 `PRAGMA foreign_keys=ON` 与 `journal_mode=WAL`。
        """),
    ),
    NoteSpec(
        key="running",
        title="2026 年 12 月跑步记录",
        group="生活",
        tags=["跑步"],
        created=d(26),
        edited=d(1),
        body=md(r"""
            # 2026 年 12 月跑步记录

            目标：本月 80 km，每周至少 3 次。

            | 日期 | 距离 (km) | 用时 | 配速 | 备注 |
            | --- | --- | --- | --- | --- |
            | 12-05 | 5.0 | 29:40 | 5'56" | 江边，风大 |
            | 12-08 | 8.0 | 47:12 | 5'54" | 轻松跑 |
            | 12-11 | 6.2 | 36:05 | 5'49" | 节奏跑 ×4 组 |
            | 12-15 | 10.0 | 58:30 | 5'51" | 长距离，状态不错 |
            | 12-18 | 5.0 | 28:50 | 5'46" | 雨后，路面湿 |
            | 12-22 | 8.0 | 46:58 | 5'52" | |
            | 12-26 | 12.0 | 1:11:20 | 5'57" | 年前最长距离 |

            ## 本月小结

            - 累计 **54.2 km**，距离目标还差 25.8 km。
            - 右膝在 12-26 后有轻微不适，下周减量到 2 次。
        """),
    ),
    NoteSpec(
        key="shopping",
        title="周末采购清单",
        group="生活",
        note_type="txt",
        tags=["生活"],
        created=d(2),
        body=md(r"""
            周末采购清单（12-27）
            --------------------
            [ ] 牛腩 500g（做番茄牛腩）
            [x] 番茄罐头 ×3
            [x] 洋葱 ×2
            [ ] 咖啡豆（中度烘焙）
            [x] 猫粮（鸡肉味）
            [x] 猫砂（豆腐砂，6 袋装）
            [ ] 洗衣液
            [ ] 牙线

            预算：300 元以内
        """),
    ),
    NoteSpec(
        key="recipe",
        group="生活",
        created=d(35),
        body=md(r"""
            ---
            title: 家常菜谱：番茄牛腩
            tags: [菜谱, 牛肉]
            servings: 3
            prep_minutes: 20
            cook_minutes: 90
            ---

            # 番茄牛腩

            ## 食材

            - 牛腩 500 g（切 3 cm 块）
            - 番茄 ×3（或番茄罐头 400 g）
            - 洋葱 ×1、姜 ×4 片、蒜 ×3 瓣
            - 生抽 2 勺、料酒 1 勺、冰糖 10 g、盐适量

            ## 步骤

            1. 牛腩冷水下锅，加料酒与 2 片姜，水开后撇沫，捞出沥干。
            2. 热锅少油，下冰糖炒至琥珀色，倒入牛腩翻炒上色。
            3. 加入洋葱、蒜、姜炒香，再下番茄炒出汁。
            4. 加开水没过食材，转小火炖 **70 分钟**。
            5. 加盐调味，大火收汁 10 分钟。

            > 高压锅版：第 4 步改为上汽后 25 分钟。

            ## 搭配

            配米饭或面条都合适，汤汁拌饭一绝。
        """),
    ),
    NoteSpec(
        key="inbox",
        title="待办与灵感（Inbox）",
        group=None,
        tags=["inbox", "todo"],
        created=d(30),
        edited=d(0, 5),
        body=md(r"""
            # 待办与灵感（Inbox）

            > 所有没想好放哪的内容先放这里，每周日整理。

            ## 本周待办

            - [ ] 修 `dev.sh` 在没有 `lsof` 的机器上的端口检查
            - [ ] 给 `search_memories` 补「命中计数」的单元测试
            - [ ] 回复李工关于退款幂等键的问题
            - [ ] 续借《DDIA》
            - [x] 整理 12 月跑步记录

            ## 灵感

            - 记忆卡片加「剩余有效期进度条」？过期前 1 天变红。
            - MCP 新增 `suggest_promotions` 工具：把经常一起命中的短期记忆推荐合并。
            - 周报模板可以做成 Note 模板变量，`{{week}}` 自动替换。

            ## 稍后阅读

            - https://sqlite.org/wal.html
            - https://docs.astral.sh/uv/
        """),
    ),
    NoteSpec(
        key="dentist-note",
        title="临时记：牙医预约改到周四下午",
        group=None,
        note_type="txt",
        tags=["临时"],
        created=d(1),
        body=md(r"""
            临时记
            牙医预约从周三上午改到周四（12-31）下午 3:30，记得提前 10 分钟到。
            带上次的片子。
        """),
    ),
    NoteSpec(
        key="markdown-kitchen-sink",
        title="Markdown 渲染测试",
        group=None,
        tags=["测试"],
        created=d(3),
        edited=d(0, 8),
        body=md(r"""
            # Markdown 渲染测试

            这是一篇用来检查渲染效果的测试笔记，覆盖常用 GFM 语法。Mixed 中英文 with **bold** text。

            ## 1. 行内样式

            **粗体**、*斜体*、***粗斜体***、~~删除线~~、`行内代码`、[链接](https://example.com)、自动链接 https://example.com/path?q=1，以及 emoji 🚀 🐱 ✅。

            反斜杠转义：\*不是斜体\*，HTML 实体：&copy; &lt;tag&gt;。

            ## 2. 列表

            - 无序列表项一
            - 无序列表项二
              - 嵌套项
                - 更深一层
            - 无序列表项三

            1. 有序列表第一项
            2. 有序列表第二项
               1. 嵌套有序项
               2. 嵌套有序项
            3. 有序列表第三项

            - [x] 已完成的任务
            - [ ] 未完成的任务
            - [x] 另一个已完成任务

            ## 3. 引用

            > 这是一段引用。
            > 第二行。

            > 外层引用
            >
            > > 内层引用

            ## 4. 表格

            | 左对齐 | 居中 | 右对齐 |
            | :----- | :--: | -----: |
            | A | B | 1 |
            | 较长的内容单元格 | 短 | 12345.67 |
            | `code` | **bold** | ~~strike~~ |

            ## 5. 代码

            ```python
            def fibonacci(n: int) -> int:
                # Return the n-th Fibonacci number.
                a, b = 0, 1
                for _ in range(n):
                    a, b = b, a + b
                return a
            ```

            ```json
            {
              "name": "meow-memo",
              "version": 1,
              "tags": ["notes", "memories"],
              "enabled": true
            }
            ```

            ```
            没有语言标注的代码块
                保留缩进
            ```

            ## 6. 分割线与脚注

            ---

            这里有一个脚注引用[^1]，还有第二个[^note]。

            [^1]: 第一个脚注的内容。
            [^note]: 第二个脚注，带 **格式**。

            ## 7. 长段落

            这一段文字用来测试自动换行与行高是否舒适。Markdown 渲染时中英文混排的换行、标点挤压（例如「引号」与（括号））都应该正常显示，不应出现孤立的标点落在行首的情况。The quick brown fox jumps over the lazy dog, again and again, to make this paragraph long enough to wrap on narrow screens.
        """),
    ),
]
