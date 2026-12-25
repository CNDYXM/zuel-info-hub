# 晓观潮 · ZUEL 信息聚合

> 钟声渡晓南 · 七日一巡来

中南财经政法大学信息聚合系统：自动抓取 **24 个校级/院级官网**的通知公告与新闻，仅保留近 **7 个自然日**内容，按 **9 大分类**展示，提供宣纸风格界面与深色模式。

- **版本**：v1.3.0
- **作者**：江渡秋（CNDYXM）
- **许可证**：MIT
- **立项日期**：2026/6/11
- **网页链接**：https://zuel-info-hub.cc.cd/

---

## 特性

- **24 站聚合**：校级核心、各学院与职能部门，统一标题清洗、去重与分类
- **9 类精准分类**：综合新闻、通知公告、教科动态、讲座预告、师生远方、党建工作、规章制度、就业招聘、其他资讯；全部依据官网栏目 cID 查表，不靠标题猜词
- **潮汐等级（巡潮）**：按近 7 日实际文章总量评定小潮 / 中潮 / 大潮 / 巨潮 / 风暴潮
- **文雅界面**：宣纸配色、本地字体回退、右侧“概览”含农历节气与巡潮等级
- **深色模式**：手动切换或按本地时间自动切换，偏好持久化
- **二维筛选**：分类 + 来源联合筛选，标题/来源搜索，全部在前端即时完成
- **数据可信**：读取时再次按北京时间过滤近期文章，超过 14 小时未成功更新会显示陈旧提示
- **全自动巡更**：GitHub Actions 每日北京时间 08:00 / 12:00 / 20:00 定时抓取并发布静态站点
- **安全加固**：不再内置默认口令或固定会话密钥，反馈接口校验与限流，后台写操作 CSRF 防护，卡片以 DOM API 安全渲染

---

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python 3.13 + Flask + gunicorn（单 worker 多线程） |
| 爬虫 | Playwright 直调无头 Chromium + BeautifulSoup，6 路并发 |
| 前端 | 原生 HTML5 + CSS3（CSS 变量、深色模式）+ 原生 JavaScript，无前端构建工具 |
| 数据存储 | JSON 文件（原子写入，无数据库） |
| 定时与托管 | GitHub Actions（定时抓取 + 构建）+ GitHub Pages（纯静态站点） |

抓取说明：多数学校站点会先返回一段需在浏览器中执行的加密验证脚本，普通 HTTP 请求拿不到正文，因此抓取阶段仍需无头 Chromium。抓取器只在采集时使用浏览器，并已拦截图片、媒体、字体和样式表以降低耗时与内存；网站在 `robots.txt` 中声明 `Crawl-delay: 5`，同一站点连续请求会遵守该间隔。请仅抓取公开信息并遵守学校相关管理规定。

---

## 部署方式

### 方式一：GitHub Pages（推荐，无需常驻服务器）

线上地址：**https://cndyxm.github.io/zuel-info-hub/**

仓库已启用 GitHub Actions 发布 GitHub Pages，工作流见 [.github/workflows/pages.yml](.github/workflows/pages.yml)：

1. 默认分支 `master` 更新后，按 cron（UTC `0 0,4,12 * * *`，即北京时间 08:00 / 12:00 / 20:00）自动运行。
2. 也可在仓库 **Actions** 页选择 `巡览并发布到 GitHub Pages` → **Run workflow** 手动触发（`workflow_dispatch`）。
3. 如需在克隆仓库中重新启用，可参考同内容模板 [deploy/github-pages-workflow.yml](deploy/github-pages-workflow.yml)；推送 `.github/workflows/` 需要凭据具备 `workflow` scope（`gh auth refresh -h github.com -s workflow`），并在 **Settings → Pages → Build and deployment** 使用 **GitHub Actions** 作为 Source。

每次工作流都会：运行自动化测试 → 安装 Chromium → 运行 `scripts/crawl.py` 抓取并写回近期文章 → 运行 `scripts/build_static.py` 生成 `dist/` → 上传并部署到 Pages。抓取健康站点低于 50% 时任务失败，不会用残缺数据覆盖线上版本。页面中的 `api/articles` 等是每次部署时的最新构建快照，随定时任务更新。

静态模式支持浏览、筛选、搜索、概览、农历、更新日志；不提供在线“巡览”按钮、管理后台和反馈提交（静态托管没有后端）。GitHub Pages 在中国大陆的访问速度与可用性请自行评估，可绑定自定义域名。

### 方式二：本地运行 Flask（含后台与反馈）

```powershell
python -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python -m playwright install chromium
$env:ADMIN_PASS = "请换成你的强口令"      # 不设置则后台禁用
$env:SECRET_KEY = "建议设置为随机长字符串"  # 不设置则每次启动随机生成
venv\Scripts\python app.py
```

访问 `http://localhost:5000`。Windows 也可直接运行 `start.bat`（会自动检测依赖，并提示未设置的环境变量）。

- 首次启动且无缓存时同步抓取一次。
- 缓存距上次成功抓取超过 14 小时时，启动后会在后台自动重新巡览。
- 手动“巡览”有 30 秒全局冷却与按 IP 限流，反馈每个 IP 10 分钟最多 5 条。
- 响应头包含 `X-Content-Type-Options: nosniff`、`X-Frame-Options: SAMEORIGIN`、`Referrer-Policy`。

### 方式三：Docker / 阿里云

```bash
docker build -t xgchao .
docker run -d --name xgchao --restart always -p 80:5000 \
  -v /opt/zuel-info-hub-data:/app/data \
  -e ADMIN_PASS='请换成你的强口令' \
  -e SECRET_KEY='请换成随机长字符串' \
  -e TZ=Asia/Shanghai \
  xgchao
```

容器内使用 `gunicorn --workers 1 --threads 4 wsgi:app`。刷新状态保存在进程内存中，**必须保持单 worker**。`/app/data` 应挂载到持久化目录，保存文章缓存、`crawl_meta.json` 与反馈数据。

阿里云一键脚本 `deploy_aliyun.sh` 已改为：代码目录 `/opt/zuel-info-hub` 可增量 `git pull`，数据独立存放于 `/opt/zuel-info-hub-data`，重新部署不会清空反馈；首次运行前需 `export ADMIN_PASS='强口令'`，可选 `export SECRET_KEY='...'`。

---

## 巡潮等级（信息潮汐）

按近 7 个自然日内实际文章总量计算：

| 等级 | 7 日信息量 | 颜色 |
|------|-----------|------|
| 小潮 | 0–49 | 灰色 |
| 中潮 | 50–99 | 深蓝 |
| 大潮 | 100–199 | 金色 |
| 巨潮 | 200–349 | 赤土 |
| 风暴潮 | 350+ | 朱砂 |

---

## 数据来源（24 个站点）

- **校级核心**：文澜新闻网、学校官网、教务部、研究生院
- **学院**：知识产权、法学、会计、金融、工商管理、经济、公共管理、统计与数学、信息工程、外国语、新闻与文化传播、哲学、马克思主义、刑事司法、中韩新媒体、文澜
- **其他部门**：体育部、创业学院、学生资助管理中心、心理咨询中心

完整 URL 见 [config.py](config.py)。

---

## 分类规则：只看 cID，不用关键词

文章链接统一形如 `.../2026/1225/c16263a450123/page.htm`，其中 `c16263` 是学校 WebPlus 平台的栏目编号（cID）。实测 cID 在学校各站点之间全局唯一，因此分类只做一件事：**取出 URL 中的 cID，查 [cid_table.py](cid_table.py) 的栏目对照表**。

- 对照表按 24 个官网 + 跨站引用专栏分组，共维护 840 个 cID；每项为 `(栏目名称, 九类之一)`，栏目名称用于溯源，分类结果只取第二项。
- 九类为：综合新闻、通知公告、教科动态、讲座预告、师生远方、党建工作、规章制度、就业招聘、其他资讯。
- 只有 URL 中的栏目编号决定分类；标题、摘要、来源站点名称都不参与。cID 未收录或 URL 不含 cID 时统一归入“其他资讯”。
- 学院概况、师资队伍、下载中心、信箱、场馆、图片视频等非新闻或静态栏目也完整登记在表内，分类为“其他资讯”。
- 每次合并缓存都会按 cID 重算新旧文章分类。调整栏目归属只需改 [cid_table.py](cid_table.py)，下次巡览或刷新后生效，无需清理旧缓存。
- 修改表格时运行 `python -m pytest tests/test_cid_table.py -q`，会检查 cID 不重复、只使用九类、24 站均有具体内容分类，并验证关键词不参与分类。

---

## 数据与抓取可靠性

- **7 日窗口**：统一使用 `Asia/Shanghai`。有日期的文章按日期判定；无日期的“近日”条目会记录 `first_seen`，下次刷新时仍按首次发现时间判断是否过期，不再出现“新抓保留、下次莫名丢弃”。
- **读取时过滤**：`/api/articles` 与 `/api/stats` 都只统计近 7 日文章，旧缓存不会被当成最新简讯展示。
- **成功元数据**：成功写入后更新 `data/crawl_meta.json` 的 `last_success`；页面依据它判断数据是否超过 14 小时未更新，而不是把任意文件改动都当成刷新成功。旧缓存若没有该元数据，一律视为待刷新，启动时会自动重新巡览。
- **健康度保护**：只有“返回文章的站点数 / 总站点数 ≥ 50%”且结果非空时才写盘；否则保留上一次完好缓存并向界面回报失败原因。
- **原子写入**：文章、反馈、抓取元数据、静态产物均通过临时文件 + `os.replace` 写入，读取方不会看到半截 JSON。
- **资源拦截**：抓取时中止 `image`、`media`、`font`、`stylesheet` 请求，只保留文档、脚本与数据请求。

---

## 安全配置

| 环境变量 | 作用 | 未设置时行为 |
|----------|------|--------------|
| `ADMIN_PASS` | `/admin` 后台登录口令 | 后台整体禁用（返回 503），不再有默认口令 |
| `SECRET_KEY` | Flask 会话签名密钥 | 每次启动随机生成，重启后需重新登录 |
| `COOKIE_SECURE=1` | 仅通过 HTTPS 发送会话 Cookie | 默认关闭，HTTPS 部署建议开启 |

- 登录与后台标记已读、删除反馈等写操作均校验 CSRF 令牌；后台接口未登录或无有效令牌返回 403。
- 反馈接口要求 JSON，限制正文 1000 字、联系方式 100 字、页面标识 200 字，并按 IP 滑动窗口限流。
- 前端不再把文章 URL、分类或来源拼进 HTML 字符串；只允许 `zuel.edu.cn` 域名下的 http/https 链接可点击。

---

## 项目结构

```
zuel-info-hub/
├── app.py                    # Flask 主程序、API、后台、数据健康判定
├── wsgi.py                   # gunicorn 生产入口（单 worker）
├── config.py                 # 站点配置、九大分类名称、阈值与限流参数
├── cid_table.py              # 840 个栏目 cID → (栏目名称, 分类) 的完整对照表（唯一分类依据）
├── storage.py                # 原子 JSON/文本写入
├── timeutils.py              # 北京时间与近 7 日判定
├── spiders/
│   └── zuel_spider.py        # Playwright 爬虫引擎：拦截提速、清洗、健康度报告
├── scripts/
│   ├── crawl.py              # Actions/计划任务批量抓取入口
│   └── build_static.py       # 导出纯静态站点到 dist/
├── templates/
│   ├── index.html            # 首页（动态/静态共用）
│   ├── changelog.html        # 更新日志（本地 marked 渲染）
│   └── admin.html            # 管理后台（仅动态模式）
├── static/
│   └── vendor/marked.min.js  # 本地托管的 Markdown 渲染器
├── .github/workflows/pages.yml  # 已启用：定时巡览、测试并发布 GitHub Pages
├── deploy/
│   └── github-pages-workflow.yml  # 同内容工作流模板副本，便于迁移或重新启用
├── tests/                    # pytest 自动化测试
├── data/
│   ├── articles.json         # 文章缓存
│   ├── crawl_meta.json       # 上次成功巡览元数据（运行期生成）
│   └── feedback.json         # 反馈数据
├── Dockerfile
├── requirements.txt
├── requirements-dev.txt
├── CHANGELOG.md
└── README.md
```

---

## 测试

```powershell
venv\Scripts\pip install -r requirements-dev.txt
venv\Scripts\python -m pytest -q
```

测试覆盖：北京时间 7 日窗口与“近日”过期规则、原子写入、旧缓存过滤、陈旧标记、抓取成功/失败汇总、反馈校验与限流、后台登录与 CSRF、刷新冷却、异常保护，以及 cID 对照表完整性、纯 cID 分类（标题关键词不生效）、旧缓存按 cID 重算等。GitHub Actions 在抓取前也会先运行测试。

---

## 致谢

- 灵感源自中南大的晓南湖、文波钟楼、九孔桥
- 本项目为 **非官方** 校园工具，仅供学习与技术交流，所有数据版权归原网站所有。

---

## License

MIT · 识舟 × 江渡秋
