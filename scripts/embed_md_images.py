#!/usr/bin/env python3
"""
embed_md_images.py — 把 Markdown 里的本地图片转成 base64 内嵌，产出「单文件 MD」。

用途：解决「MD 拷到别处图片全丢」的问题。内嵌后的 MD 是唯一一个文件，
不需要 accompanying 的 frames/ 或 images/ 目录，拖到哪都能直接看。

用法：
  python3 embed_md_images.py "成稿/xxx/xxx_口播稿.md"                    # 输出到同目录 *_单文件.md
  python3 embed_md_images.py "成稿/xxx/xxx_口播稿.md" -o "桌面版.md"      # 指定输出
  python3 embed_md_images.py "成稿/xxx/xxx_口播稿.md" --inplace          # 直接覆盖原文件（会先备份）

注意：体积会膨胀约 33%（base64 编码开销）。适合个人查看/分发，
不适合作为知识库母版——母版仍应保持「MD + 图片目录」的可编辑结构。
"""
import argparse
import base64
import os
import re
import shutil
import sys

IMG_RE = re.compile(r'(!\[[^\]]*\]\()([^)\s]+)((?:\s+"[^"]*")?\))')

MIME = {
    '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
    '.png': 'image/png', '.gif': 'image/gif',
    '.webp': 'image/webp', '.svg': 'image/svg+xml',
}


def embed(md_path, out_path):
    base = os.path.dirname(os.path.abspath(md_path))
    with open(md_path, encoding='utf-8') as f:
        txt = f.read()

    stats = {'embedded': 0, 'skipped': 0, 'missing': []}
    cache = {}

    def repl(m):
        prefix, src, suffix = m.group(1), m.group(2), m.group(3)
        # 已是 base64 或网络地址 -> 不动
        if src.startswith(('data:', 'http://', 'https://')):
            stats['skipped'] += 1
            return m.group(0)
        full = os.path.join(base, src)
        if not os.path.exists(full):
            stats['missing'].append(src)
            return m.group(0)
        if full not in cache:
            ext = os.path.splitext(full)[1].lower()
            mime = MIME.get(ext, 'application/octet-stream')
            with open(full, 'rb') as img:
                b64 = base64.b64encode(img.read()).decode('ascii')
            cache[full] = f'data:{mime};base64,{b64}'
        stats['embedded'] += 1
        return prefix + cache[full] + suffix

    new = IMG_RE.sub(repl, txt)
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(new)
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('md', help='源 MD 文件')
    ap.add_argument('-o', '--out', default='', help='输出路径（默认同目录 *_单文件.md）')
    ap.add_argument('--inplace', action='store_true', help='覆盖原文件（自动备份 .bak）')
    args = ap.parse_args()

    if not os.path.isfile(args.md):
        print('ERR: 文件不存在', args.md)
        sys.exit(1)

    if args.inplace:
        bak = args.md + '.bak'
        shutil.copy2(args.md, bak)
        out = args.md
        print(f'已备份原文件: {bak}')
    elif args.out:
        out = args.out
    else:
        stem, ext = os.path.splitext(args.md)
        out = stem + '_单文件' + ext

    st = embed(args.md, out)
    size = os.path.getsize(out) / 1048576
    print(f'完成: {out}（{size:.1f} MB）')
    print(f'  内嵌图片 {st["embedded"]} 张，跳过 {st["skipped"]} 张（外链/已内嵌）')
    if st['missing']:
        print(f'  ⚠ 缺失 {len(st["missing"])} 张: {st["missing"][:3]}')
    if st['missing']:
        sys.exit(2)


if __name__ == '__main__':
    main()
