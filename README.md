# 晓观潮 · ZUEL 信息聚合

> 钟声渡晓南 · 七日一巡来

中南财经政法大学信息聚合系统 —— 自动抓取 **24 个校级/院级官网**的通知公告与新闻，仅保留近 **7 日内**内容，按 **9 大智能分类**展示，提供文雅界面与深色模式。

- **版本**：v1.2.0
- **作者**：江渡秋（CNDYXM）
- **许可证**：MIT
- **立项日期**：2026/6/11
- **网页链接**：https://zuel-info-hub.cc.cd/

---

## ✨ 特性

- **24 站聚合** — 校级核心 + 16 学院 + 4 职能部门，信息无遗漏  
- **9 类智能分类** — 综合新闻、通知公告、教科动态、讲座预告、师生远方、党建工作、规章制度、就业招聘、志愿服务  
- **潮汐等级（巡潮）** — 根据 7 日内信息总量自动评定 **小潮 / 中潮 / 大潮 / 巨潮 / 风暴潮**  
- **文雅界面** — 宣纸配色、Noto Serif SC 字体、右侧”概览”框含农历节气与巡潮等级  
- **深色模式** — 手动/自动（晚 17 点至早 6 点）切换，偏好持久化  
- **二维筛选** — 按分类 + 来源站点联合筛选，支持标题搜索  
- **全自动巡更** — 每日 08:00 / 12:00 / 20:00 三次自动抓取，自动清理超 7 日旧文  

---

## 🖥 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python 3.13 + Flask |
| 爬虫 | Crawl4AI（基于 Playwright / Chromium）+ BeautifulSoup 兜底 |
| 前端 | HTML5 + CSS3（CSS 变量 + 深色模式）+ 原生 JavaScript |
| 部署 | Docker |
| 数据存储 | JSON 文件（单文件缓存，无数据库） |

---

## 🚀 快速开始

### 本地运行

```bash
pip install -r requirements.txt
playwright install chromium
python app.py
```

访问 `http://localhost:5000` 即可。

### Docker 部署

```bash
docker build -t xiaoguanchao .
docker run -p 5000:5000 xiaoguanchao
```

### 服务器部署

```bash
docker build -t xgchao .
docker run -d --name xgchao --restart always -p 80:5000 -v /opt/zuel-info-hub/data:/app/data xgchao
```

---

## 📊 巡潮等级（信息潮汐）

| 等级 | 7 日信息量 | 颜色 |
|------|-----------|------|
| 小潮 | 0–49 | 灰色 |
| 中潮 | 50–99 | 深蓝 |
| 大潮 | 100–199 | 金色 |
| 巨潮 | 200–349 | 赤土 |
| 风暴潮 | 350+ | 朱砂 |

右侧概览框会显示当前等级及具体条数。

---

## 🗺 数据来源（24 个站点）

**校级核心**：文澜新闻网、学校官网、教务部、研究生院  
**学院**：知识产权、法学、会计、金融、工商管理、经济、公共管理、统计与数学、信息工程、外国语、新闻与文化传播、哲学、马克思主义、刑事司法、中韩新媒体、文澜  
**其他部门**：体育部、创业学院、学生资助管理中心、心理咨询中心  

> 完整 URL 列表见 `config.py`。

---

## 📁 项目结构

```
zuel-info-hub/
├── app.py                 # Flask 主程序
├── config.py              # 站点配置 / 分类规则
├── Dockerfile             # Docker 构建文件
├── requirements.txt       # Python 依赖
├── spiders/
│   └── zuel_spider.py     # Crawl4AI 爬虫引擎
├── templates/
│   └── index.html         # 文雅前端页面
├── data/
│   └── articles.json      # 文章缓存
├── static/
│   └── ...                # 静态资源
└── CHANGELOG.md           # 更新日志
```

---

## 🙏 致谢

- 灵感源自中南大的晓南湖、文波钟楼、九孔桥  
- 本项目为 **非官方** 校园工具，仅供学习与技术交流，所有数据版权归原网站所有。

---

## 📄 License

MIT · 识舟 × 江渡秋

# v1.2.0 build 20260617
