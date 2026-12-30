"""Demo Jira-style projects, swimlanes, tasks, and subtasks for local development."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TaskProjectSpec:
    name: str
    key: str
    description: str
    color: str


@dataclass(frozen=True)
class TaskSpec:
    project_key: str
    lane_index: int  # 0=待规划, 1=进行中, 2=评审中, 3=已完成
    issue_type: str  # task | story | bug | epic
    title: str
    description: str = ""
    priority: str = "medium"  # low | medium | high | urgent
    due_offset_days: int | None = None
    tags: tuple[str, ...] = ()
    subtasks: tuple[tuple[str, str], ...] = ()  # (title, status: todo | in_progress | done)
    source: str | None = None


TASK_PROJECTS: tuple[TaskProjectSpec, ...] = (
    TaskProjectSpec(
        name="Meow Memo v2 研发",
        key="MEOW",
        description="笔记、待办、看板任务与分层记忆一体化个人工作台核心迭代",
        color="violet",
    ),
    TaskProjectSpec(
        name="基础设施与发布",
        key="OPS",
        description="CI/CD、Docker 镜像、数据库迁移与线上监控告警",
        color="teal",
    ),
)

TASKS: tuple[TaskSpec, ...] = (
    # MEOW — 待规划 (lane 0)
    TaskSpec(
        project_key="MEOW",
        lane_index=0,
        issue_type="epic",
        title="支持多端离线缓存与冲突合并（PWA）",
        description="在弱网或离线状态下继续浏览与编辑笔记、待办和任务，联网后自动增量同步。",
        priority="high",
        due_offset_days=14,
        tags=("pwa", "sync"),
        subtasks=(
            ("调研 IndexedDB 存储层与同步队列方案", "todo"),
            ("设计基于 updated_at 的三路合并冲突提示", "todo"),
            ("补齐 Service Worker 静态资源缓存策略", "todo"),
        ),
    ),
    TaskSpec(
        project_key="MEOW",
        lane_index=0,
        issue_type="story",
        title="看板支持按标签与负责人泳道分组视图",
        description="允许用户一键切换「按状态分列」与「按优先级/标签分组」的矩阵视角。",
        priority="medium",
        due_offset_days=9,
        tags=("kanban", "ux"),
    ),
    # MEOW — 进行中 (lane 1)
    TaskSpec(
        project_key="MEOW",
        lane_index=1,
        issue_type="story",
        title="上线类 Jira 任务看板与泳道拖拽流转",
        description="在待办与记忆之间新增独立任务模块，支持多项目、自定义状态泳道、WIP 上限与子任务状态流转。",
        priority="urgent",
        due_offset_days=1,
        tags=("kanban", "fullstack"),
        subtasks=(
            ("完成 TaskProject / TaskColumn / TaskItem / TaskSubtask 迁移 0008", "done"),
            ("实现跨泳道 HTML5 拖拽排序与乐观更新", "done"),
            ("打通移动端左滑项目抽屉与顶部泳道切换条", "in_progress"),
            ("补充 MCP 看板读写工具与自动化测试", "in_progress"),
        ),
        source="Cursor",
    ),
    TaskSpec(
        project_key="MEOW",
        lane_index=1,
        issue_type="bug",
        title="修复暗色主题下部分 Popover 边框对比度偏低问题",
        description="Obsidian 纯黑背景下，次级弹层在低亮度屏幕的边界层次不够清晰，需微调玻璃高光。",
        priority="high",
        due_offset_days=-1,
        tags=("ui", "dark-mode"),
        subtasks=(
            ("检查 glass-popover CSS 变量在 dark 模式下的透明度", "done"),
            ("验证浅色/深色模式下 Select 与 DropdownMenu 对比度", "todo"),
        ),
    ),
    # MEOW — 评审中 (lane 2)
    TaskSpec(
        project_key="MEOW",
        lane_index=2,
        issue_type="task",
        title="重构 TODO MCP 工具入参校验与日期范围过滤",
        description="支持本地 today 参数消除跨时区误差，解耦 list_id 与 view 组合查询，并支持批量子任务。",
        priority="high",
        due_offset_days=0,
        tags=("mcp", "backend"),
        subtasks=(
            ("Pydantic 增加空白字符与 18 色预设/Hex 校验", "done"),
            ("新增 overdue_only / due_from / due_to 过滤条件", "done"),
            ("Code Review 并确认 14/14 pytest 通过", "in_progress"),
        ),
        source="Claude Desktop",
    ),
    # MEOW — 已完成 (lane 3)
    TaskSpec(
        project_key="MEOW",
        lane_index=3,
        issue_type="story",
        title="统一移动端左滑目录抽屉与纯 + 新建交互",
        description="待办与记忆页在手机端统一收起顶部筛选项至左侧滑出 Sheet 抽屉，首屏专注卡片内容。",
        priority="medium",
        due_offset_days=-2,
        tags=("mobile", "ux"),
        subtasks=(
            ("待办页左滑抽屉与 18 色自定义色盘", "done"),
            ("记忆页左滑抽屉与单行顶栏对齐", "done"),
        ),
    ),
    TaskSpec(
        project_key="MEOW",
        lane_index=3,
        issue_type="task",
        title="笔记默认收起 Meta 信息栏并支持双向滚动同步",
        description="减少打开笔记时的视觉干扰，保留工具栏一键展开编辑 Frontmatter。",
        priority="low",
        due_offset_days=-4,
        tags=("notes", "markdown"),
    ),
    # OPS — 基础设施与发布
    TaskSpec(
        project_key="OPS",
        lane_index=0,
        issue_type="task",
        title="配置 PostgreSQL 定时自动备份与恢复演练",
        description="每日凌晨 03:00 pg_dump 压缩归档至对象存储，保留 30 天快照。",
        priority="high",
        due_offset_days=5,
        tags=("postgres", "backup"),
        subtasks=(
            ("编写备份脚本并验证还原耗时", "todo"),
            ("配置失败告警推送", "todo"),
        ),
    ),
    TaskSpec(
        project_key="OPS",
        lane_index=1,
        issue_type="story",
        title="优化前后端单镜像 Docker 多阶段构建体积",
        description="使用 uv + Node 构建静态产物，最终运行时镜像控制在 180MB 以内。",
        priority="medium",
        due_offset_days=3,
        tags=("docker", "ci"),
        subtasks=(
            ("剥离 devDependencies 与构建缓存", "done"),
            ("在 GitHub Actions 中接入缓存加速", "in_progress"),
        ),
    ),
    TaskSpec(
        project_key="OPS",
        lane_index=2,
        issue_type="bug",
        title="排查反向代理下 MCP Streamable HTTP 长连接超时",
        description="确认 Nginx proxy_read_timeout 与 chunked 传输配置不会提前断开 SSE 流。",
        priority="urgent",
        due_offset_days=0,
        tags=("nginx", "mcp"),
        source="Cursor",
    ),
    TaskSpec(
        project_key="OPS",
        lane_index=3,
        issue_type="task",
        title="完善 Alembic 0001~0008 SQLite/PostgreSQL 双库兼容性验证",
        description="每次新增数据表迁移时在空库与升级库上双向校验 alembic upgrade head。",
        priority="medium",
        due_offset_days=-1,
        tags=("alembic", "db"),
    ),
)
