# 小红书分享链接 → 视频直链

小红书分享短链（`xhslink.com/o/xxxx`）不能直接下载，要先展开成分享页，再从页面内嵌 JSON 里取视频直链。

## 第 1 步：展开短链

```bash
curl -sL -m 20 \
  -A "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1" \
  "https://xhslink.com/o/xxxxxx" \
  -o /tmp/note.html -w "%{http_code} %{url_effective}\n"
```

- 返回 200 且 url_effective 是 `www.xiaohongshu.com/explore/...` 或 `/discovery/item/...`：正常。
- 落在 `/login` 页：从 URL 的 `redirectPath` 参数里取真实地址（`unquote` 后使用）。

## 第 2 步：抠出 noteData

页面里有一段 `"data":{"noteData":{...}}` 的 JSON。用括号配对找出完整对象（比正则可靠）：

```python
import json
s = open('/tmp/note.html', encoding='utf-8', errors='ignore').read()
i = s.find('"noteData"')
start = s.rfind('{', 0, i)
depth = 0
for j in range(start, len(s)):
    if s[j] == '{':
        depth += 1
    elif s[j] == '}':
        depth -= 1
        if depth == 0:
            break
nd = json.loads(s[start:j + 1])
```

拿得到的信息：

| 字段 | 用途 |
|---|---|
| `nd['title']` | 视频标题，写进稿头 |
| `nd['user']['nickname']` | 作者名 |
| `nd['tagList']` / `nd['desc']` | 话题标签、原笔记正文 |
| `nd['video']['media']['stream']['h264']` | 视频流列表，多项时优先取分辨率最高的 `masterUrl` |

## 第 3 步：下载视频

```bash
curl -sL -m 120 \
  -A "Mozilla/5.0" \
  -e "https://www.xiaohongshu.com/" \
  "<masterUrl>" \
  -o 素材/原视频.mp4
```

`-e`（Referer）必须有，否则大概率 403。下载完用文件大小 + `file` 确认是 MP4，再进抽帧步骤。

## 失败时怎么办

- **页面里没有 noteData**：小红书改版或链接失效。退回让用户在客户端「保存视频到相册」，再用本地文件路径。
- **masterUrl 403 / 空文件**：URL 有时效（约几十分钟），重新抓一次页面取新链接。
- **只能拿到 h265**：`h264` 数组为空时取 `h265`，但注意部分系统不支持播放，转码后再抽帧。
- **图片笔记（非视频）**：`noteData` 里没有 `video` 字段。这类需求应改用图片流切换图文稿，不走本流程。
