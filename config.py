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
    # ── v1.5.0 扩容：职能部门、直属单位、教学学院与研究中心官网 ──
    {"name": "党委办公室、学校办公室、督察办公室", "category": "通知公告", "url": "https://office.zuel.edu.cn"},
    {"name": "政策研究与法治办公室", "category": "通知公告", "url": "https://zyfz.zuel.edu.cn"},
    {"name": "纪委办公室、监察工作部、党委巡察办公室", "category": "通知公告", "url": "https://jw.zuel.edu.cn"},
    {"name": "党委组织部", "category": "通知公告", "url": "https://zzb.zuel.edu.cn"},
    {"name": "党委宣传部", "category": "通知公告", "url": "https://xcb.zuel.edu.cn"},
    {"name": "党委统战部", "category": "通知公告", "url": "https://tzb.zuel.edu.cn"},
    {"name": "党委教师工作部", "category": "通知公告", "url": "https://dwjsgzb.zuel.edu.cn"},
    {"name": "人事部", "category": "通知公告", "url": "https://rsb.zuel.edu.cn"},
    {"name": "党委学生工作部", "category": "通知公告", "url": "https://xgb.zuel.edu.cn"},
    {"name": "人民武装部", "category": "通知公告", "url": "https://wzb.zuel.edu.cn"},
    {"name": "离退休党委、离退休工作部", "category": "通知公告", "url": "https://ltxgzc.zuel.edu.cn"},
    {"name": "保卫部", "category": "通知公告", "url": "https://bwc.zuel.edu.cn"},
    {"name": "机关党委", "category": "通知公告", "url": "https://jgdw.zuel.edu.cn"},
    {"name": "首义校区党委、首义校区综合管理办公室", "category": "通知公告", "url": "https://sygwh.zuel.edu.cn"},
    {"name": "工会、妇女委员会", "category": "通知公告", "url": "https://labour.zuel.edu.cn"},
    {"name": "团委", "category": "通知公告", "url": "https://tw.zuel.edu.cn"},
    {"name": "发展规划与学科建设办公室", "category": "通知公告", "url": "https://xkb.zuel.edu.cn"},
    {"name": "科学研究部、期刊管理中心", "category": "通知公告", "url": "https://science.zuel.edu.cn"},
    {"name": "期刊管理中心", "category": "通知公告", "url": "https://journal.zuel.edu.cn"},
    {"name": "校友工作与社会合作部", "category": "通知公告", "url": "https://xygzb.zuel.edu.cn"},
    {"name": "国际交流部、港澳台办公室", "category": "通知公告", "url": "https://gjc.zuel.edu.cn"},
    {"name": "财务部", "category": "通知公告", "url": "https://cwc.zuel.edu.cn"},
    {"name": "资产管理部", "category": "通知公告", "url": "https://zcc.zuel.edu.cn"},
    {"name": "审计部", "category": "通知公告", "url": "https://sjc.zuel.edu.cn"},
    {"name": "信息管理部", "category": "通知公告", "url": "https://xxglb.zuel.edu.cn"},
    {"name": "校园建设部", "category": "通知公告", "url": "https://xyjsb.zuel.edu.cn"},
    {"name": "后勤保障部", "category": "通知公告", "url": "https://hqjt.zuel.edu.cn"},
    {"name": "国际教育学院、港澳台教育中心", "category": "通知公告", "url": "https://ies.zuel.edu.cn"},
    {"name": "继续教育学院", "category": "通知公告", "url": "https://sce.zuel.edu.cn"},
    {"name": "财政税务学院", "category": "通知公告", "url": "https://csxy.zuel.edu.cn"},
    {"name": "经济贸易学院", "category": "通知公告", "url": "https://jmxy.zuel.edu.cn"},
    {"name": "纪检监察学院（国家治理学院）", "category": "通知公告", "url": "https://jjjcxy.zuel.edu.cn"},
    {"name": "国际法学院", "category": "通知公告", "url": "https://sil.zuel.edu.cn"},
    {"name": "法与经济学院", "category": "通知公告", "url": "https://fyjjxy.zuel.edu.cn"},
    {"name": "湖北数字经济学院", "category": "通知公告", "url": "https://hsde.zuel.edu.cn"},
    {"name": "法律专业学位教育中心", "category": "通知公告", "url": "https://fszx.zuel.edu.cn"},
    {"name": "法学实验教学中心", "category": "通知公告", "url": "https://fxsyzx.zuel.edu.cn"},
    {"name": "MBA中心", "category": "通知公告", "url": "https://mba.zuel.edu.cn"},
    {"name": "会硕中心", "category": "通知公告", "url": "https://mpacc.zuel.edu.cn"},
    {"name": "MPA中心", "category": "通知公告", "url": "https://mpa.zuel.edu.cn"},
    {"name": "建行学院", "category": "通知公告", "url": "https://jhxy.zuel.edu.cn"},
    {"name": "图书馆", "category": "通知公告", "url": "https://library.zuel.edu.cn"},
    {"name": "档案馆、校史馆", "category": "通知公告", "url": "https://archive.zuel.edu.cn"},
    {"name": "医院", "category": "通知公告", "url": "https://xyy.zuel.edu.cn"},
    {"name": "资产经营有限责任公司", "category": "通知公告", "url": "https://zcjygs.zuel.edu.cn"},
    {"name": "教学督导与评估中心", "category": "通知公告", "url": "https://jxdpzx.zuel.edu.cn"},
]

# 七个正式频道的唯一元数据源：后端校验、前端图标/标签样式/提示、移动端概览配色都从这里注入。
# 只有实际抓到文章时才在前端显示对应入口（“就业实习”当前无近期文章，会自动隐藏）。
CATEGORIES = (
    "综合新闻", "通知公告", "教学科研", "讲座预告", "师生远方", "党建群团", "就业实习",
)
CATEGORY_META = {
    "综合新闻": {"icon": "🏛️", "tag_class": "tag-news", "tone": "news"},
    "通知公告": {"icon": "📋", "tag_class": "tag-notice", "tone": "notice"},
    "教学科研": {"icon": "📖", "tag_class": "tag-notice", "tone": "edu"},
    "讲座预告": {"icon": "🎤", "tag_class": "tag-lecture", "tone": "lecture"},
    "师生远方": {"icon": "👤", "tag_class": "tag-news", "tone": "people", "hint": "学工团学、校园活动与师生风采"},
    "党建群团": {"icon": "🚩", "tag_class": "tag-lecture", "tone": "party"},
    "就业实习": {"icon": "💼", "tag_class": "tag-job", "tone": "job"},
}
assert tuple(CATEGORY_META) == CATEGORIES

# 未知或无 cID 的文章仅作技术兜底，不是正式频道，前端只在确有此类文章时显示。
FALLBACK_CATEGORY = "其他资讯"
# 静态介绍、下载、联系方式等明确不收录的栏目；只在 cid_table.py 内部标记，不进入资讯流/制度库。
EXCLUDED_CATEGORY = "不收录"

# ── 规章制度：独立于七日潮讯的常驻典藏 ──
# 原属“规章制度”的 20 个 cID 不进七日资讯流，也不参与七日后退潮；由独立制度库永久保存。
REGULATIONS_CATEGORY = "规章制度"
REGULATION_META = {
    "icon": "📜",
    "tag_class": "tag-regulation",
    "tone": "regulation",
    "hint": "历久常新 · 不逐七日潮汐",
    "title": "规章制度",
    "kicker": "案头常备 · 历久常新",
}
# 历史全量抓取的真实列表地址；v1.5.0 扩充到各学院、职能部门与直属单位。5737 是教务部父栏目，实际展示与 5865 相同；
# 8593 现展示“党规党纪”并归党建，不把其文章误收入制度库。其余空栏目也保留在清单中，便于日后新增自动收录。
REGULATION_COLUMNS = {
    "教务部": [
        {"cid": "5865", "path": "/5865/list.htm", "label": "国家法规政策"},
        {"cid": "5866", "path": "/5866/list.htm", "label": "学校教学管理文件", "allow_child": True},
        {"cid": "18397", "path": "/xjxw/list.htm", "label": "学校教学管理文件·学籍学位"},
        {"cid": "18398", "path": "/cjxf/list.htm", "label": "学校教学管理文件·成绩学分"},
        {"cid": "18399", "path": "/jxyx/list.htm", "label": "学校教学管理文件·教学运行"},
        {"cid": "18400", "path": "/jyjg_18400/list.htm", "label": "学校教学管理文件·教研教改"},
        {"cid": "18401", "path": "/zyjs/list.htm", "label": "学校教学管理文件·资源建设"},
        {"cid": "18402", "path": "/pyysj/list.htm", "label": "学校教学管理文件·培养实践"},
        {"cid": "18403", "path": "/ddyzljk/list.htm", "label": "学校教学管理文件·质量保障"},
        {"cid": "18404", "path": "/jsfz/list.htm", "label": "学校教学管理文件·教师发展"},
        {"cid": "18405", "path": "/syjx_18405/list.htm", "label": "学校教学管理文件·实验教学"},
    ],
    "研究生院": [
        {"cid": "18011", "path": "/18011/list.htm", "label": "规章制度"},
        {"cid": "4321", "path": "/4321/list.htm", "label": "研究生教育规章制度·学位"},
        {"cid": "4322", "path": "/4322/list.htm", "label": "研究生教育规章制度·导师"},
        {"cid": "4320", "path": "/pyydd/list.htm", "label": "研究生教育规章制度·培养"},
        {"cid": "4303", "path": "/4303/list.htm", "label": "研究生教育规章制度·招生"},
        {"cid": "7013", "path": "/zszc/list.htm", "label": "招生政策"},
        {"cid": "18052", "path": "/xsjcbf/list.htm", "label": "学生奖惩办法"},
    ],
    "知识产权学院": [
        {"cid": "17473", "path": "/gzzd_17473/list.htm", "label": "规章制度"},
    ],
    "金融学院": [
        {"cid": "1120", "path": "/1120/list.htm", "label": "规章制度（本科生）"},
        {"cid": "1157", "path": "/1157/list.htm", "label": "规章制度（研究生）"},
    ],
    "工商管理学院": [
        {"cid": "4123", "path": "/4123/list.htm", "label": "规章制度（本科教学）"},
        {"cid": "4135", "path": "/4135/list.htm", "label": "规章制度（研究生培养）"},
        {"cid": "4152", "path": "/4152/list.htm", "label": "规章制度（学生工作）"},
    ],
    "经济学院": [
        {"cid": "2768", "path": "/2768/list.htm", "label": "规章制度"},
        {"cid": "10225", "path": "/dzgl/list.htm", "label": "规章制度·党政管理"},
        {"cid": "10226", "path": "/jxky/list.htm", "label": "规章制度·教学科研"},
        {"cid": "10227", "path": "/xsgz/list.htm", "label": "规章制度·学生工作"},
    ],
    "统计与数学学院": [
        {"cid": "4845", "path": "/4845/list.htm", "label": "规章制度"},
    ],
    "新闻与文化传播学院": [
        {"cid": "10903", "path": "/zdlc_10903/list.htm", "label": "制度流程"},
    ],
    "马克思主义学院": [
        {"cid": "7025", "path": "/gzzd_7025/list.htm", "label": "规章制度"},
    ],
    "刑事司法学院": [
        {"cid": "17645", "path": "/gzzd_17645/list.htm", "label": "规章制度"},
    ],
    "中韩新媒体学院": [
        {"cid": "8630", "path": "/8630/list.htm", "label": "教学管理制度"},
        {"cid": "8631", "path": "/8631/list.htm", "label": "学生管理制度"},
        {"cid": "8632", "path": "/8632/list.htm", "label": "行政管理制度"},
    ],
    "体育部": [
        {"cid": "14584", "path": "/14584/list.htm", "label": "规章制度"},
    ],
    "法学院": [
        {"cid": "19416", "path": "/jxglwj/list.htm", "label": "教学管理文件"},
    ],
    "外国语学院": [
        {"cid": "16399", "path": "/kyzd/list.htm", "label": "科研制度"},
    ],
    "党委办公室、学校办公室、督察办公室": [
        {"cid": "183", "path": "/183/list.htm", "label": "规章制度"},
    ],
    "党委学生工作部": [
        {"cid": "4217", "path": "/4217/list.htm", "label": "规章制度"},
    ],
    "保卫部": [
        {"cid": "15033", "path": "/gzzd/list.htm", "label": "规章制度"},
    ],
    "团委": [
        {"cid": "17195", "path": "/17195/list.htm", "label": "制度文件"},
    ],
    "工会、妇女委员会": [
        {"cid": "14663", "path": "/14663/list.htm", "label": "制度法规"},
    ],
    "科学研究部、期刊管理中心": [
        {"cid": "17603", "path": "/17603/list.htm", "label": "国家部委政策"},
        {"cid": "17604", "path": "/17604/list.htm", "label": "省市厅局政策"},
        {"cid": "17605", "path": "/17605/list.htm", "label": "校发文件"},
    ],
    "资产管理部": [
        {"cid": "3862", "path": "/gjfg/list.htm", "label": "国家法规"},
        {"cid": "3863", "path": "/xxgz/list.htm", "label": "学校规章"},
    ],
    "信息管理部": [
        {"cid": "11441", "path": "/11441/list.htm", "label": "规章制度"},
        {"cid": "11444", "path": "/11444/list.htm", "label": "相关制度（本级）"},
        {"cid": "11449", "path": "/11449/list.htm", "label": "相关制度（网络与机房）"},
        {"cid": "11456", "path": "/11456/list.htm", "label": "管理制度"},
        {"cid": "11514", "path": "/115144/list.htm", "label": "相关制度（信息系统）"},
    ],
    "后勤保障部": [
        {"cid": "2873", "path": "/2873/list.htm", "label": "规章制度"},
    ],
    "继续教育学院": [
        {"cid": "2941", "path": "/2941/list.htm", "label": "规章制度"},
    ],
    "档案馆、校史馆": [
        {"cid": "18446", "path": "/gjflfg/list.htm", "label": "国家法律法规（gjflfg）"},
        {"cid": "18448", "path": "/xxgzzd/list.htm", "label": "学校规章制度"},
    ],
    "医院": [
        {"cid": "685", "path": "/685/list.htm", "label": "政策法规"},
    ],
    "资产经营有限责任公司": [
        {"cid": "10561", "path": "/10561/list.htm", "label": "政策法规"},
    ],
    "学生资助管理中心": [
        {"cid": "354", "path": "/354/list.htm", "label": "资助政策"},
    ],
    "纪委办公室、监察工作部、党委巡察办公室": [
        {"cid": "5396", "path": "/5396/list.htm", "label": "党纪党规"},
        {"cid": "5383", "path": "/5383/list.htm", "label": "政策法规"},
    ],
    "党委组织部": [
        {"cid": "500", "path": "/500/list.htm", "label": "政策规章"},
    ],
    "人事部": [
        {"cid": "1278", "path": "/1278/list.htm", "label": "规章制度"},
    ],
    "机关党委": [
        {"cid": "4244", "path": "/4244/list.htm", "label": "规章制度"},
    ],
    "财务部": [
        {"cid": "4504", "path": "/4504/list.htm", "label": "国家规定"},
        {"cid": "4505", "path": "/4505/list.htm", "label": "学校规定"},
    ],
    "教学督导与评估中心": [
        {"cid": "8032", "path": "/8032/list.htm", "label": "国家政策法规"},
        {"cid": "8033", "path": "/8033/list.htm", "label": "校内规章制度"},
    ],
    "审计部": [
        {"cid": "1919", "path": "/1919/list.htm", "label": "校内规章制度"},
    ],
}

# 三条资讯筛选维度：类别（频道）单选 × 单位（来源）单选 × 时间窗口单选，维度内互斥、维度间取交集。
# 学校来源分组，仅用于“单位”筛选面板的阅读层次。
SOURCE_GROUPS = (
    ("校级部门", (
        "文澜新闻网", "学校官网", "教务部", "研究生院", "体育部", "学生资助管理中心", "心理咨询中心", "党委办公室、学校办公室、督察办公室", "政策研究与法治办公室",
        "纪委办公室、监察工作部、党委巡察办公室", "党委组织部", "党委宣传部", "党委统战部", "党委教师工作部", "人事部", "党委学生工作部", "人民武装部", "离退休党委、离退休工作部",
        "保卫部", "机关党委", "首义校区党委、首义校区综合管理办公室", "工会、妇女委员会", "团委", "发展规划与学科建设办公室", "科学研究部、期刊管理中心", "期刊管理中心",
        "校友工作与社会合作部", "国际交流部、港澳台办公室", "财务部", "资产管理部", "审计部", "信息管理部", "校园建设部", "后勤保障部", "教学督导与评估中心",
    )),
    ("教学学院", (
        "知识产权学院", "法学院", "会计学院", "金融学院", "工商管理学院", "经济学院", "公共管理学院", "统计与数学学院", "信息工程学院", "外国语学院", "新闻与文化传播学院",
        "哲学院", "马克思主义学院", "刑事司法学院", "中韩新媒体学院", "文澜学院", "创业学院", "财政税务学院", "经济贸易学院", "纪检监察学院（国家治理学院）", "国际法学院",
        "法与经济学院", "湖北数字经济学院",
    )),
    ("直属单位", (
        "国际教育学院、港澳台教育中心", "继续教育学院", "建行学院", "图书馆", "档案馆、校史馆", "医院", "资产经营有限责任公司", "法律专业学位教育中心", "法学实验教学中心",
        "MBA中心", "会硕中心", "MPA中心",
    )),
)

# 文章分类只看 URL 中的栏目 cID，完整对照表统一维护在 cid_table.py。
