"""ZUEL 信息聚合 - 配置文件"""

# 监听端口
PORT = 5000

# ── 时效与抓取健康度 ──
RECENT_DAYS = 7                  # 仅保留近 7 个自然日
STALE_AFTER_HOURS = 14           # 距上次成功抓取超过该时长则在页面提示数据陈旧
MIN_HEALTHY_SITE_RATIO = 0.5     # 采样成功站点低于该比例时放弃写入，保留上次完好缓存
CRAWL_DELAY_SECONDS = 5.0        # 同站连续请求间隔，遵守 robots.txt 的 Crawl-delay

# ── 手动巡览限流 ──
REFRESH_COOLDOWN_SECONDS = 30    # 两次手动刷新之间的最短间隔
REFRESH_RATE_LIMIT = 10          # 每个 IP 每小时最多手动刷新次数
REFRESH_RATE_WINDOW_SECONDS = 3600

# 信息来源站点配置
# name: 显示名称；category: 来源分组（仅用于 /api/sources）；url: 官网首页
# 列表选择器、抓取等待与栏目分类分别在 spiders/zuel_spider.py、cid_table.py 维护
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

# 九大分类的唯一元数据源：后端校验、前端图标/标签样式、移动端概览配色都从这里注入。
CATEGORIES = (
    "综合新闻", "通知公告", "教科动态", "讲座预告", "师生远方",
    "党建工作", "规章制度", "就业招聘", "其他资讯",
)
CATEGORY_META = {
    "综合新闻": {"icon": "🏛️", "tag_class": "tag-news", "tone": "news"},
    "通知公告": {"icon": "📋", "tag_class": "tag-notice", "tone": "notice"},
    "教科动态": {"icon": "📖", "tag_class": "tag-notice", "tone": "edu"},
    "讲座预告": {"icon": "🎤", "tag_class": "tag-lecture", "tone": "lecture"},
    "师生远方": {"icon": "👤", "tag_class": "tag-news", "tone": "people"},
    "党建工作": {"icon": "🚩", "tag_class": "tag-lecture", "tone": "party"},
    "规章制度": {"icon": "📜", "tag_class": "tag-other", "tone": "rule"},
    "就业招聘": {"icon": "💼", "tag_class": "tag-job", "tone": "job"},
    "其他资讯": {"icon": "📄", "tag_class": "tag-other", "tone": "other"},
}
assert tuple(CATEGORY_META) == CATEGORIES

# 文章分类只看 URL 中的栏目 cID，完整对照表统一维护在 cid_table.py。
