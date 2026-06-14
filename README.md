# <img src="https://www.zuel.edu.cn/images/favicon.ico" width="28"> 晓观潮 · ZUEL 信息聚合

> 钟声渡晓南 · 七日一巡来

中南财经政法大学信息聚合系统。自动抓取 24 个校级/院级官网通知公告与新闻，7 日内最新简讯一览无余。

## ✨ 特性

- **24 站聚合** — 覆盖校级核心 + 16 个学院 + 4 个职能部门
- **9 类智能分类** — 综合新闻、通知公告、教科动态、讲座预告、师生远方、党建工作、规章制度、就业招聘、志愿服务
- **7 日巡潮** — 仅保留近 7 日内消息，URL 日期自动识别
- **深色模式** — 17:00 自动切换，可手动切换
- **农历节气** — 1900-2100 查表 + API 双保险
- **二维筛选** — 分类 + 来源独立组合

## 🚀 本地运行

```bash
pip install flask beautifulsoup4 playwright
playwright install chromium    # 下载 Chromium
python app.py                  # http://localhost:5000
```

或双击 `start.bat`（自动创建 venv 并安装依赖）。

## 🐳 Docker 部署

```bash
docker build -t xiaoguanchao .
docker run -p 5000:5000 xiaoguanchao
```

## 🏗️ 技术栈

| 层 | 技术 |
|----|------|
| 后端 | Python Flask |
| 爬虫 | Crawl4AI + BeautifulSoup |
| 前端 | 原生 HTML/CSS/JS（古风书斋美学） |
| 部署 | Docker + Render |

## 📂 项目结构

```
├── app.py              # Flask 主程序
├── config.py           # 站点 & 分类配置
├── start.bat           # Windows 一键启动
├── Dockerfile          # 云端部署
├── spiders/
│   └── zuel_spider.py  # 爬虫引擎
├── templates/
│   └── index.html      # 前端页面
├── data/
│   └── articles.json   # 缓存数据
└── requirements.txt
```

## 📄 License

MIT · 识舟 × 江渡秋
