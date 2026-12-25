"""ZUEL 信息聚合 - 配置文件"""

# 数据刷新间隔（分钟）
SCHEDULE_INTERVALS = {
    "morning": "08:00",
    "noon": "12:00",
    "evening": "20:00",
}

# 监听端口
PORT = 5000

# ── 时效与抓取健康度 ──
RECENT_DAYS = 7                  # 仅保留近 7 个自然日
STALE_AFTER_HOURS = 14           # 距上次成功抓取超过该时长则在页面提示数据陈旧
MIN_HEALTHY_SITE_RATIO = 0.5     # 采样成功站点低于该比例时放弃写入，保留上次完好缓存
CRAWL_DELAY_SECONDS = 5.0        # 同站连续请求间隔，遵守 robots.txt 的 Crawl-delay

# ── 反馈接口限制 ──
FEEDBACK_MAX_LENGTH = 1000
FEEDBACK_CONTACT_MAX_LENGTH = 100
FEEDBACK_PAGE_MAX_LENGTH = 200
FEEDBACK_RATE_LIMIT = 5          # 每个 IP 在窗口内最多提交条数
FEEDBACK_RATE_WINDOW_SECONDS = 600
REFRESH_COOLDOWN_SECONDS = 30    # 两次手动刷新之间的最短间隔
REFRESH_RATE_LIMIT = 10          # 每个 IP 每小时最多手动刷新次数
REFRESH_RATE_WINDOW_SECONDS = 3600

# 信息来源站点配置
# 每个站点配置：名称、分类、首页URL、列表选择器、标题/链接/日期提取规则
SOURCES = [
    # ── 校级核心 ──
    {"name": "文澜新闻网", "category": "综合新闻", "url": "https://wellan.zuel.edu.cn"},
    {"name": "学校官网", "category": "综合新闻", "url": "https://www.zuel.edu.cn"},
    {"name": "教务部", "category": "通知公告", "url": "https://jwc.zuel.edu.cn"},
    {"name": "研究生院", "category": "通知公告", "url": "https://yjsy.zuel.edu.cn"},
    # ── 各学院 ──
    {"name": "知识产权学院", "category": "通知公告", "url": "https://ipschool.zuel.edu.cn"},
    {"name": "法学院", "category": "通知公告", "url": "https://law.zuel.edu.cn"},
    {"name": "会计学院", "category": "通知公告", "url": "https://kjxy.zuel.edu.cn"},
    {"name": "金融学院", "category": "通知公告", "url": "https://finance.zuel.edu.cn"},
    {"name": "工商管理学院", "category": "通知公告", "url": "https://gsxy.zuel.edu.cn"},
    {"name": "经济学院", "category": "通知公告", "url": "https://jjxy.zuel.edu.cn"},
    {"name": "公共管理学院", "category": "通知公告", "url": "https://ggglxy.zuel.edu.cn"},
    {"name": "统计与数学学院", "category": "通知公告", "url": "https://tsxy.zuel.edu.cn"},
    {"name": "信息工程学院", "category": "通知公告", "url": "https://xagx.zuel.edu.cn"},
    {"name": "外国语学院", "category": "通知公告", "url": "https://wgyxy.zuel.edu.cn"},
    {"name": "新闻与文化传播学院", "category": "通知公告", "url": "https://xwcb.zuel.edu.cn"},
    {"name": "哲学院", "category": "通知公告", "url": "https://zxy.zuel.edu.cn"},
    {"name": "马克思主义学院", "category": "通知公告", "url": "https://mkszyxy.zuel.edu.cn"},
    {"name": "刑事司法学院", "category": "通知公告", "url": "https://cjs.zuel.edu.cn"},
    {"name": "中韩新媒体学院", "category": "通知公告", "url": "https://zhxmt.zuel.edu.cn"},
    {"name": "文澜学院", "category": "通知公告", "url": "https://wls.zuel.edu.cn"},
    # ── 其他部门 ──
    {"name": "体育部", "category": "通知公告", "url": "https://tyb.zuel.edu.cn"},
    {"name": "创业学院", "category": "通知公告", "url": "https://cyxy.zuel.edu.cn"},
    {"name": "学生资助管理中心", "category": "通知公告", "url": "https://xszz.zuel.edu.cn"},
    {"name": "心理咨询中心", "category": "通知公告", "url": "https://xlzx.zuel.edu.cn"},
]

# 分类显示名称映射（以知识产权学院分类体系为基准）
CATEGORY_NAMES = {
    "综合新闻": "🏛️ 综合新闻",
    "通知公告": "📋 通知公告",
    "教科动态": "📖 教科动态",
    "讲座预告": "🎤 讲座预告",
    "师生远方": "👤 学子风采",
    "党建工作": "🚩 党建工作",
    "规章制度": "📜 规章制度",
    "就业招聘": "💼 就业招聘",
    "其他资讯": "📄 其他资讯",
}

# 文章分类只看 URL 中的栏目 cID，完整对照表统一维护在 cid_table.py。
