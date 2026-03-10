# 应用宝应用爬虫

基于Playwright的腾讯应用宝应用信息爬虫，用于获取各类应用信息。

## 功能特点

- 支持多线程并发爬取（3个worker）
- 智能滚动加载，自动处理懒加载内容
- 断点续爬，支持从上次中断处继续
- 实时进度跟踪和日志记录
- CSV和JSON双格式数据导出

## 环境要求

- Python 3.8+
- Playwright浏览器驱动

## 安装依赖

```bash
pip install -r requirements.txt
playwright install
```

## 使用方法

```bash
python crawler.py
```

## 爬取分类

共19个应用分类（排除"全部"分类）：
- 生活、购物、视频、音乐、阅读、社交通讯、教育、效率工具、旅游出行
- 金融理财、商务、新闻资讯、摄影图像、运动健康、系统工具、医疗健康
- 通讯、汽车服务

## 输出文件

- `data/apps.csv` - 所有应用合并数据
- `data/apps.json` - 所有应用合并数据（JSON格式）
- `data/apps_{分类名}.csv` - 各分类单独数据
- `data/apps_{分类名}.json` - 各分类单独数据（JSON格式）
- `data/progress.json` - 爬取进度记录

## 技术特点

- 使用线程锁确保进度文件写入安全
- 防止死锁设计（避免嵌套锁调用）
- 智能检测页面加载完成
- 自动去重应用数据
