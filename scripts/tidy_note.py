#!/usr/bin/env python3
"""
tidy_note.py — 把已完成的笔记整理成「自包含交付目录」，并清掉多余关键帧。

做三件事：
  1. 扫描 MD 里实际引用的图片；
  2. 建 成稿/<标题>/ 目录，把 MD + 引用图（frames/ 或 images/ 子目录）搬进去；
  3. 删掉未被引用的帧（默认只报告，加 --delete 才真删）。

用法：
  python3 tidy_note.py "成稿/某某_口播稿.md"              # 预演，只报告
  python3 tidy_note.py "成稿/某某_口播稿.md" --apply      # 执行（搬目录 + 删废帧）
  python3 tidy_note.py "成稿/" --scan                     # 只扫描整目录的冗余帧
"""
import argparse
import glob
import os
import re
import shutil
import sys

IMG_RE = re.compile(r'!\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)')


def refs_of(md_path):
    """返回 MD 里引用的图片相对路径（去重、保持顺序）。"""
    with open(md_path, encoding='utf-8') as f:
        txt = f.read()
    out = []
    for r in IMG_RE.findall(txt):
        if r.startswith(('http://', 'https://', 'data:')):
            continue
        if r not in out:
            out.append(r)
    return out


def dir_size(paths):
    return sum(os.path.getsize(p) for p in paths if os.path.exists(p))


def plan(md_path):
    """算出执行计划：目标目录、要搬哪些图、哪些帧是多余的。"""
    base = os.path.dirname(os.path.abspath(md_path))
    refs = refs_of(md_path)
    # 引用图所在的图片目录（frames/ 或 images/）
    img_dirs = sorted({os.path.dirname(r) for r in refs if os.path.dirname(r)})
    # 自包含判定：所在目录名 == 标题（说明已经是 成稿/<标题>/ 结构）才算已整理；
    # 成稿/ 根目录下零散放着的 md（不论还剩几篇）一律要搬进以标题命名的子目录。
    md_name = os.path.basename(md_path)
    title = re.sub(r'_(口播稿|图文笔记)$', '', os.path.splitext(md_name)[0])
    title = re.sub(r'[/\\:*?"<>|]', '_', title).strip()[:80] or '笔记'
    already = (os.path.basename(base) == title)
    target = base if already else os.path.join(base, title)

    missing = [r for r in refs if not os.path.exists(os.path.join(base, r))]
    # 多余帧：图片目录里所有 jpg 减去「本目录所有 MD 的并集引用」
    # （多篇共用 frames/ 时，只看当前这篇会误删别篇的图）
    other_refs = set()
    for other in glob.glob(os.path.join(base, '*.md')):
        if os.path.abspath(other) == os.path.abspath(md_path):
            continue
        other_refs |= {os.path.basename(r) for r in refs_of(other)}
    extra = []
    for d in img_dirs:
        full = os.path.join(base, d)
        if not os.path.isdir(full):
            continue
        used = {os.path.basename(r) for r in refs if os.path.dirname(r) == d}
        for p in sorted(glob.glob(os.path.join(full, '*.jpg'))):
            nm = os.path.basename(p)
            if nm not in used and nm not in other_refs:
                extra.append(p)
    return {
        'md': md_path, 'base': base, 'title': title, 'target': target,
        'already': already, 'refs': refs, 'img_dirs': img_dirs,
        'missing': missing, 'extra': extra,
    }


def report(p):
    md_mb = os.path.getsize(p['md']) / 1048576
    used = dir_size([os.path.join(p['base'], r) for r in p['refs']])
    wa = dir_size(p['extra'])
    print(f'稿子：{os.path.basename(p["md"])}（{md_mb*1024:.0f} KB）')
    print(f'  引用图片：{len(p["refs"])} 张，{used/1048576:.1f} MB')
    print(f'  多余帧：{len(p["extra"])} 张，{wa/1048576:.1f} MB（删掉可省这么多）')
    if p['missing']:
        print(f'  ⚠ 缺失引用 {len(p["missing"])} 张：{p["missing"][:3]}')
    if p['already']:
        print(f'  已是自包含目录：{p["target"]}')
    else:
        print(f'  将整理为：{p["target"]}/')
        print(f'    ├─ {os.path.basename(p["md"])}')
        for d in p['img_dirs'] or ['frames']:
            print(f'    └─ {d}/（仅保留 {len(p["refs"])} 张引用图）')


def apply(p):
    base, target = p['base'], p['target']
    if p['already']:
        # 只删多余帧
        for x in p['extra']:
            os.remove(x)
        if p['extra']:
            print(f'  ✓ 清掉 {len(p["extra"])} 张多余帧')
        return
    os.makedirs(target, exist_ok=True)
    # 搬 MD
    dst_md = os.path.join(target, os.path.basename(p['md']))
    shutil.move(p['md'], dst_md)
    # 搬引用图，保持子目录结构
    for r in p['refs']:
        src = os.path.join(base, r)
        if not os.path.exists(src):
            continue
        dst = os.path.join(target, r)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
    # 删多余帧
    for x in p['extra']:
        os.remove(x)
    # 清空空图片目录
    for d in p['img_dirs']:
        full = os.path.join(base, d)
        if os.path.isdir(full) and not os.listdir(full):
            os.rmdir(full)
    print(f'  ✓ 已整理到 {target}（搬入 {len(p["refs"])} 张图，删除 {len(p["extra"])} 张多余帧）')


def scan_only(root):
    """扫描目录下所有 MD，报告冗余帧总量。"""
    total_extra = total_size = 0
    for md in sorted(glob.glob(os.path.join(root, '**', '*.md'), recursive=True)):
        p = plan(md)
        if p['extra']:
            sz = dir_size(p['extra'])
            total_extra += len(p['extra'])
            total_size += sz
            print(f'{os.path.relpath(md, root)}: 多余 {len(p["extra"])} 张 / {sz/1048576:.1f} MB')
    print(f'\n合计多余 {total_extra} 张，可省 {total_size/1048576:.1f} MB')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path', help='MD 文件路径，或配合 --scan 传目录')
    ap.add_argument('--scan', action='store_true', help='只扫描目录下各 MD 的冗余帧，不修改')
    ap.add_argument('--apply', action='store_true', help='真正执行（搬目录 + 删多余帧）；不给则只预演')
    args = ap.parse_args()

    if args.scan:
        scan_only(args.path)
        return
    if not os.path.isfile(args.path):
        print('ERR: 不是文件', args.path)
        sys.exit(1)

    p = plan(args.path)
    report(p)
    if args.apply:
        print()
        apply(p)
    else:
        print('\n（预演模式。确认无误后加 --apply 执行）')


if __name__ == '__main__':
    main()
