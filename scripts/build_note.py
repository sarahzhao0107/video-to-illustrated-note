#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 AudioTranscribe 的逐句转写整理成「时间戳分段 + 每段关键帧」的 Markdown 图文稿。

输入：
  transcript.txt   AudioTranscribe 原始输出，逐行形如
                   [0:0.120,0:4.230,0]  这一句的口播文字
  frames/          由 extract_frames.swift 抽出的帧，命名 f_<序号>_<秒数>.jpg

用法：
  python3 build_note.py transcript.txt --frames frames --title "视频标题" \
      --source "原视频.mp4" --duration "04:12" -o 输出目录

产出：
  输出目录/<标题>_口播稿.md
"""
import os
import re
import sys
import json
import glob
import shutil
import argparse
import glob

LINE_RE = re.compile(r'^\[\s*(\d+):(\d+(?:\.\d+)?)\s*,\s*(\d+):(\d+(?:\.\d+)?)\s*,\s*(\d+)\s*\]\s*(.*)$')


def load_dict(path):
    """加载专名词典 JSON，返回 replace 映射。文件不存在或格式不对时返回空表。"""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f).get('replace', {}) or {}
    except Exception as e:
        print('提示: 词典加载失败（{}），跳过程序替换'.format(e))
        return {}


def apply_dict(segs, rep):
    """对每句转写文本做程序替换，返回 {错词: 次数}。"""
    counts = {}
    for s in segs:
        t = s['text']
        for wrong, right in rep.items():
            if wrong in t:
                counts[wrong] = counts.get(wrong, 0) + t.count(wrong)
                t = t.replace(wrong, right)
        s['text'] = t
    return counts


def load_ocr(path):
    """解析 ocr_frames.swift 输出（'== 文件名' 后跟若干行文字）→ {文件名: 单行文本}。"""
    caps = {}
    cur = None
    with open(path, encoding='utf-8', errors='ignore') as f:
        for raw in f:
            line = raw.rstrip('\n')
            if line.startswith('== '):
                cur = line[3:].strip()
                caps[cur] = []
            elif cur is not None and line.strip():
                caps[cur].append(line.strip())
    return {k: ' '.join(v)[:60] for k, v in caps.items()}


def to_sec(m, s):
    return int(m) * 60 + float(s)


def fmt_time(sec):
    sec = max(0.0, float(sec))
    m = int(sec // 60)
    s = int(round(sec - m * 60))
    if s == 60:
        m += 1
        s = 0
    return f'{m:02d}:{s:02d}'


def parse_transcript(path):
    segs = []
    with open(path, encoding='utf-8', errors='ignore') as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            m = LINE_RE.match(line)
            if not m:
                # 没有时间戳的残行，并入上一句
                if segs and line:
                    segs[-1]['text'] = (segs[-1]['text'] + line).strip()
                continue
            start = to_sec(m.group(1), m.group(2))
            end = to_sec(m.group(3), m.group(4))
            text = m.group(6).strip()
            if not text:
                continue
            if end <= start:
                end = start + 0.1
            segs.append({'start': start, 'end': end, 'text': text})
    return segs


def index_frames(frame_dir):
    """返回 [(秒数, 路径)]，按秒数升序。"""
    out = []
    for p in glob.glob(os.path.join(frame_dir, '*.jpg')):
        name = os.path.basename(p)
        m = re.search(r'_(\d+)\.jpg$', name)
        if not m:
            continue
        out.append((int(m.group(1)), p))
    out.sort(key=lambda x: x[0])
    return out


def nearest_frame(frames, sec):
    if not frames:
        return None
    best = min(frames, key=lambda x: abs(x[0] - sec))
    return best[1]


def group(segs, gap, max_len):
    if not segs:
        return []
    groups = []
    cur = [segs[0]]
    for s in segs[1:]:
        too_long = (s['end'] - cur[0]['start']) >= max_len
        pause = (s['start'] - cur[-1]['end']) >= gap
        if too_long or pause:
            groups.append(cur)
            cur = [s]
        else:
            cur.append(s)
    groups.append(cur)
    return groups


def clean(text):
    text = re.sub(r'\s+', ' ', text).strip()
    # 句末中文之间多余的空白
    text = re.sub(r'(?<=[\u4e00-\u9fff，。！？；：、])\s+(?=[\u4e00-\u9fff])', '', text)
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('transcript', help='AudioTranscribe 输出的文本文件')
    ap.add_argument('--frames', default='frames', help='关键帧目录')
    ap.add_argument('--title', default='', help='视频标题（默认取输出目录名并去掉 _转稿）')
    ap.add_argument('--source', default='', help='来源视频文件名，写进稿头')
    ap.add_argument('--duration', default='', help='视频时长，如 04:12；不给则按最后一句推断')
    ap.add_argument('-o', '--out', default='', help='输出目录（默认与 transcript 同级的 <名>_转稿）')
    ap.add_argument('--gap', type=float, default=1.2, help='分段停顿阈值秒（默认 1.2）')
    ap.add_argument('--max-len', dest='max_len', type=float, default=25.0, help='单段最长秒数（默认 25）')
    ap.add_argument('--no-frames', action='store_true', help='不插图，只出纯文字稿')
    ap.add_argument('--dict', dest='dict_path', default='', help='专名词典 JSON（terms_dict.json），转写文本先做程序替换')
    ap.add_argument('--ocr', dest='ocr_path', default='', help='ocr_frames.swift 的输出文件，给每张插图自动写「画面：」图注')
    ap.add_argument('--frame-every', dest='frame_every', type=int, default=1, help='每 N 段插 1 帧（默认 1；口播类视频设 2-3 可省磁盘）')
    ap.add_argument('--copy-frames', action='store_true',
                    help='自包含模式：只把实际引用的帧拷进 <输出目录>/frames/，并清掉该目录里未被引用的旧帧')
    args = ap.parse_args()

    if not os.path.exists(args.transcript):
        print('ERR: 找不到转写文件', args.transcript)
        sys.exit(1)

    segs = parse_transcript(args.transcript)
    if not segs:
        print('ERR: 没解析出带时间戳的句子，检查格式是否为 [0:0.120,0:4.230,0] 文本')
        sys.exit(2)

    if args.dict_path:
        rep = load_dict(args.dict_path)
        counts = apply_dict(segs, rep)
        if counts:
            print('词典替换:', ', '.join('{}→{}×{}'.format(k, rep[k], v) for k, v in counts.items()))

    ocr_caps = load_ocr(args.ocr_path) if args.ocr_path else None
    frame_every = max(1, args.frame_every)

    outdir = args.out or os.path.join(os.path.dirname(os.path.abspath(args.transcript)), 'notes')
    os.makedirs(outdir, exist_ok=True)

    title = args.title
    if not title:
        base = os.path.basename(os.path.abspath(outdir))
        title = re.sub(r'_转稿$', '', base) or '视频'
    duration = args.duration or fmt_time(segs[-1]['end'])

    frames = [] if args.no_frames else index_frames(args.frames)
    groups = group(segs, args.gap, args.max_len)

    lines = [f'# {title} · 口播稿', '']
    head = f'> 来源视频：`{args.source or title}`　时长 {duration}　转写 AudioTranscribe'
    if frames:
        head += f'　关键帧 {len(frames)} 张'
    lines += [head, '']

    used = 0
    used_frames = []          # 实际被 MD 引用的帧绝对路径（自包含模式据此拷贝）
    for i, g in enumerate(groups, 1):
        txt = clean(''.join(s['text'] for s in g))
        if not txt:
            continue
        lines.append(f'## {i}. {fmt_time(g[0]["start"])}–{fmt_time(g[-1]["end"])}')
        lines.append('')
        if frames and (i - 1) % frame_every == 0:
            mid = (g[0]['start'] + g[-1]['end']) / 2.0
            fp = nearest_frame(frames, mid)
            if fp:
                if args.copy_frames:
                    rel = 'frames/' + os.path.basename(fp)
                else:
                    rel = os.path.relpath(fp, outdir).replace('\\', '/')
                lines.append(f'![关键帧 {i}]({rel})')
                if ocr_caps is not None:
                    cap = ocr_caps.get(os.path.basename(fp), '') or '口播/讲解画面'
                    lines.append(f'> 画面：{cap}')
                lines.append('')
                used += 1
                used_frames.append(os.path.abspath(fp))
        lines.append(txt)
        lines.append('')

    safe = re.sub(r'[/\\:*?"<>|]', '_', title).strip()[:80] or '视频'
    md = os.path.join(outdir, f'{safe}_口播稿.md')
    with open(md, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    # 自包含：只保留被引用的帧，其余删掉（体积从「全部抽帧」降到「实际用图」）
    if args.copy_frames and used_frames:
        fdst = os.path.join(outdir, 'frames')
        os.makedirs(fdst, exist_ok=True)
        keep = {os.path.basename(p) for p in used_frames}
        for p in used_frames:
            dst = os.path.join(fdst, os.path.basename(p))
            if os.path.abspath(p) != os.path.abspath(dst):
                shutil.copy2(p, dst)
        removed = 0
        for old in glob.glob(os.path.join(fdst, '*.jpg')):
            if os.path.basename(old) not in keep:
                os.remove(old)
                removed += 1
        print(f'  自包含：保留 {len(keep)} 张引用帧，清掉 {removed} 张多余帧 → {fdst}')

    print('完成:', md)
    print(f'  句子 {len(segs)} 句 → 分段 {len(groups)} 段，配图 {used} 张（每 {frame_every} 段 1 帧）')
    expected = (len(groups) + frame_every - 1) // frame_every
    if frames and used < expected:
        print('  提示: 部分段落没有匹配到帧，检查 frames 目录与时间范围')


if __name__ == '__main__':
    main()
