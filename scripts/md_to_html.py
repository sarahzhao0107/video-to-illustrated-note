#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 build_note.py 产出的图文稿 Markdown 转成单文件 HTML（图片内嵌 base64，离线可看）。

用法：
  python3 md_to_html.py "成稿/xxx_口播稿.md" [-o 输出.html]

说明：
  - Markdown 是唯一来源（single source），HTML 只是派生预览，改了 MD 重新跑本脚本即可。
  - 只支持图文稿用到的语法子集：# / ## / ### 标题、表格、![]() 图片、> 引用、--- 分隔线、**加粗**、普通段落。
  - 相对路径的图片以 md 所在目录为基准解析并内嵌，因此成品 html 可单独带走。
"""
import os
import re
import sys
import base64
import argparse

IMG_RE = re.compile(r'^!\[(.*?)\]\((.*?)\)\s*$')
ROW_RE = re.compile(r'^\|(.+)\|\s*$')


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def inline(s):
    # <mark> 是 MD 里手写的 HTML 高亮标签（口播高光句），占位防转义后还原
    s = s.replace('<mark>', '\x00M\x00').replace('</mark>', '\x00E\x00')
    s = esc(s)
    s = s.replace('\x00M\x00', '<mark>').replace('\x00E\x00', '</mark>')
    s = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', s)
    s = re.sub(r'`(.+?)`', r'<code>\1</code>', s)
    return s


def img_data_uri(path):
    mime = 'image/jpeg'
    if path.lower().endswith('.png'):
        mime = 'image/png'
    elif path.lower().endswith('.webp'):
        mime = 'image/webp'
    with open(path, 'rb') as f:
        return 'data:{};base64,{}'.format(mime, base64.b64encode(f.read()).decode())


def render(md_path):
    base_dir = os.path.dirname(os.path.abspath(md_path))
    with open(md_path, encoding='utf-8') as f:
        lines = f.read().split('\n')

    out = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        # 表格块
        if ROW_RE.match(line):
            rows = []
            while i < len(lines) and ROW_RE.match(lines[i].rstrip()):
                rows.append(lines[i].rstrip())
                i += 1
            cells = [[c.strip() for c in ROW_RE.match(r).group(1).split('|')] for r in rows]
            if len(cells) >= 2 and all(set(c) <= set('-: ') and c for c in cells[1]):
                header, body = cells[0], cells[2:]
            else:
                header, body = None, cells
            out.append('<table>')
            if header:
                out.append('<thead><tr>' + ''.join('<th>{}</th>'.format(inline(c)) for c in header) + '</tr></thead>')
            out.append('<tbody>' + ''.join(
                '<tr>' + ''.join('<td>{}</td>'.format(inline(c)) for c in r) + '</tr>' for r in body) + '</tbody></table>')
            continue
        m = IMG_RE.match(line)
        if m:
            alt, src = m.group(1), m.group(2)
            path = src if os.path.isabs(src) else os.path.join(base_dir, src)
            if os.path.exists(path):
                out.append('<figure><img src="{}" alt="{}"/><figcaption>{}</figcaption></figure>'.format(
                    img_data_uri(path), esc(alt), esc(alt)))
            else:
                out.append('<p class="missing">[图片缺失] {}</p>'.format(esc(src)))
            i += 1
            continue
        if line.startswith('### '):
            out.append('<h3>{}</h3>'.format(inline(line[4:])))
        elif line.startswith('## '):
            out.append('<h2>{}</h2>'.format(inline(line[3:])))
        elif line.startswith('# '):
            out.append('<h1>{}</h1>'.format(inline(line[2:])))
        elif line.startswith('> '):
            out.append('<blockquote>{}</blockquote>'.format(inline(line[2:])))
        elif line.strip() in ('---', '***'):
            out.append('<hr/>')
        elif line.strip() == '':
            pass
        else:
            out.append('<p>{}</p>'.format(inline(line)))
        i += 1
    return '\n'.join(out)


CSS = '''
body{max-width:760px;margin:0 auto;padding:40px 20px 80px;font-family:"PingFang SC","Songti SC",-apple-system,sans-serif;color:#1c1c1e;line-height:1.9;background:#fafafa}
h1{font-size:26px;line-height:1.4;margin:0 0 8px}
h2{font-size:19px;margin:36px 0 12px;padding-top:24px;border-top:1px solid #e5e5ea;color:#051c2c}
h3{font-size:16px;margin:24px 0 8px}
p{margin:10px 0}
blockquote{margin:10px 0;padding:8px 14px;background:#f2f2f7;border-left:3px solid #c7c7cc;color:#6d6d72;font-size:14px;line-height:1.7}
figure{margin:16px 0;text-align:center}
figure img{max-width:100%;border-radius:10px;box-shadow:0 2px 12px rgba(0,0,0,.08)}
figcaption{font-size:12px;color:#8e8e93;margin-top:6px}
table{border-collapse:collapse;width:100%;font-size:14px;margin:16px 0;background:#fff}
th,td{border:1px solid #e5e5ea;padding:8px 10px;text-align:left;vertical-align:top}
th{background:#f2f2f7;font-weight:600}
hr{border:none;border-top:1px solid #e5e5ea;margin:28px 0}
code{background:#f2f2f7;padding:1px 5px;border-radius:4px;font-size:.92em}
mark{background:#fff3b0;padding:1px 2px;border-radius:2px;color:inherit}
.missing{color:#d70015;font-size:13px}
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('md', help='图文稿 Markdown 路径')
    ap.add_argument('-o', '--out', default='', help='输出 html（默认与 md 同目录同名）')
    args = ap.parse_args()

    if not os.path.exists(args.md):
        print('ERR: 找不到', args.md)
        sys.exit(1)
    body = render(args.md)
    title = os.path.basename(args.md).rsplit('.md', 1)[0]
    html = '<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"/>' \
        '<meta name="viewport" content="width=device-width,initial-scale=1"/>' \
        '<title>{}</title><style>{}</style></head><body>\n{}\n</body></html>'.format(esc(title), CSS, body)
    out = args.out or os.path.splitext(args.md)[0] + '.html'
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)
    print('完成:', out, '({:.0f} KB)'.format(len(html.encode('utf-8')) / 1024))


if __name__ == '__main__':
    main()
