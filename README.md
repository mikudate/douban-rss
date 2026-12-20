# 豆瓣友邻 RSS

[订阅首页](https://mikudate.github.io/douban-rss/) · [编辑用户列表](https://github.com/mikudate/douban-rss/edit/main/douban-feeds.json) · [查看刷新记录](https://github.com/mikudate/douban-rss/actions/workflows/refresh.yml)

| 栏目 | 订阅地址 |
| --- | --- |
| 读过的书籍 | https://mikudate.github.io/douban-rss/douban/books.xml |
| 玩过的游戏 | https://mikudate.github.io/douban-rss/douban/games.xml |

[下载 OPML](https://mikudate.github.io/douban-rss/douban/douban.opml) 可一次导入两栏。空栏目也有固定地址，填入用户后无需重新订阅。

## 修改用户

只需编辑 [douban-feeds.json](douban-feeds.json) 中对应的 `users` 数组。每个 ID 加英文双引号，用英文逗号隔开。可用数字 ID、自定义 ID 或豆瓣个人主页链接。举例，给游戏栏添加两位用户时，把游戏栏改成下面这样。

```json
{
  "slug": "games",
  "title": "友邻玩过的游戏",
  "users": ["填入第一个ID", "填入第二个ID"]
}
```

将示例文字替换为实际 ID 后提交到 main 分支，即可自动更新。清空一栏写 `"users": []`。两栏的名单互相独立。同一条目由不同用户标记时分别显示。所有配置、快照和提交历史公开，请只添加打算公开订阅的用户。

## 工作方式

- GitHub 托管的运行器计划在北京时间每天 09:17 启动。修改配置或在 Actions 选择 Run workflow 也能刷新。定时任务可能排队，个人电脑可关机。
- Python 从豆瓣移动端公开收藏接口读取每人每栏最近 30 条完成记录，仅保留公开的书籍或游戏。无需登录，不包含想读、在读、想玩或在玩。姓名和数字 ID 自动缓存在 profiles.json。
- 每次在运行器上临时启动 [RSSHub](https://github.com/DIYgod/RSSHub)。由仅监听回环地址的服务提供整理后的 JSON，交给 [RSSHub JSON 转换路由](https://github.com/DIYgod/RSSHub/blob/master/lib/routes/rsshub/transform/json.ts) 生成每人的 RSS，再按时间倒序合并。GitHub Pages 发布 feeds 目录。
- 豆瓣有时会限流。单个用户获取失败会在工作流中显示警告，有快照时沿用旧数据。全部请求失败时保留上次发布版本。未配置的栏目输出空 RSS。
- 公开仓库连续 60 天没有活动时，[GitHub 可能停用定时工作流](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)。可在 Actions 中重新启用。

## RSS 封面

书籍和游戏共用同一套封面处理逻辑。GitHub Actions 使用 Pillow 将封面等比例缩放为 320 像素宽的 JPEG，不裁切。封面居中，窄屏自动缩小。阅读器可以自行调整列表缩略图和正文布局。

图片按来源地址去重并保存在 `feeds/covers/320/`，由 GitHub Pages 提供。已生成的图片保留给历史条目使用。无法获取封面时暂用原链接，下次刷新会重试。

本地运行需要 Python 3.12 和 `python -m pip install "Pillow>=12,<14"`。用 `python -m unittest discover -s tools` 运行测试。
