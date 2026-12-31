# 旧版 HTML 本地试运行

使用自拟的占位文字即可检查封面、目录、正文和结束页。新稿请使用[网信中心专版入口](../../SKILL.md)。

把下面的内容保存为任务目录中的 `preview.json`。

```json
{
  "title": "版式预览",
  "unit": "示例单位",
  "date": "演示日期",
  "pages": [
    {
      "title": "正文排版",
      "chapter": "预览",
      "topic": "文字",
      "html": "<p>检查正文留白、字号和导航位置。</p>"
    }
  ]
}
```

在 Skill 根目录运行 `python scripts/render_deck.py <任务目录>/preview.json <任务目录>/preview.html`。打开生成的四页 HTML，检查目录跳转和翻页。更多字段见[旧版接口](authoring.md)。
