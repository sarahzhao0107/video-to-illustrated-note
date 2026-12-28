#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量模式：按 links.json 把多位/多条视频笔记无人值守地转成图文稿骨架。

links.json 结构（浏览器从博主主页滚动收集，xsec_token 会过期，所以按"波"跑）：
  {"meta": {...}, "notes": [{"id","type","title","status", ...}]}
  status 流转：pending → prepared（已下载+抽帧）→ transcribed（已转写）
              → drafted（骨架稿已出）→ done（助手抽查补导读后手动改）
  已 done 的条目自动跳过，崩了重跑即断点续跑。

wave.json（可选）：{"<id>": "<带新鲜 xsec_token 的笔记链接>", ...}
  每波 15-20 条：先浏览器重滚主页收集新鲜链接存成 wave.json，prepare 只处理波内条目；
  不带 --wave 时用 links.json 条目里已有的 url 字段。

用法：
  python3 batch_video.py --links 素材/张咋啦主页/links.json --dir <工作区根目录> \
      --stage prepare --wave /tmp/wave1.json --limit 15
  python3 batch_video.py --links ... --dir ... --stage transcribe-list   # 列出待转写 mp4，助手逐条调 AudioTranscribe
  python3 batch_video.py --links ... --dir ... --stage assemble          # 骨架稿 + 自动图注 + 词典校订 + 删原片

机器活（下载/抽帧/OCR/组装/删片）全在本脚本；转写必须由助手调内置 AudioTranscribe，
把结果存到 <dir>/素材/transcript_<id>.txt，assemble 阶段会自动接上。
"""
import os
import re
import sys
import json
import glob
import shutil
import argparse
import subprocess
import urllib.request

UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) '
      'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1')
REFERER = 'https://www.xiaohongshu.com/'
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def http_get(url, binary=False):
    req = urllib.request.Request(url, headers={
        'User-Agent': UA, 'Referer': REFERER,
        'Accept': 'text/html,application/xhtml+xml,video/*,*/*;q=0.8',
    })
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
        return data if binary else data.decode('utf-8', errors='ignore')


def extract_state(html):
    start = html.find('window.__INITIAL_STATE__')
    if start < 0:
        raise RuntimeError('页面无 INITIAL_STATE')
    start = html.find('{', start)
    depth = 0
    i = start
    instr = esc = False
    while i < len(html):
        c = html[i]
        if instr:
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                instr = False
        else:
            if c == '"':
                instr = True
            elif c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    return html[start:i + 1]
        i += 1
    raise RuntimeError('INITIAL_STATE 未闭合')


def find_note(d):
    if isinstance(d, dict):
        if 'title' in d and 'desc' in d:
            return d
        for v in d.values():
            r = find_note(v)
            if r is not None:
                return r
    elif isinstance(d, list):
        for v in d:
            r = find_note(v)
            if r is not None:
                return r
    return None


def video_url(note):
    v = note.get('video') or {}
    stream = (v.get('media') or {}).get('stream') or {}
    for codec in ('h264', 'h265', 'av1'):
        for s in stream.get(codec) or []:
            u = s.get('masterUrl') or s.get('backupUrl')
            if u:
                return u.replace('http://', 'https://', 1)
    return None


def safe_name(title):
    return re.sub(r'[/\\:*?"<>|]', '_', (title or '').strip())[:80] or '未命名'


def load_links(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def save_links(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def stage_prepare(data, links_path, args, wave):
    vdir = os.path.join(args.dir, '素材', '原视频_转稿')
    os.makedirs(vdir, exist_ok=True)
    todo = [n for n in data['notes']
            if n.get('type') == '视频' and n.get('status') == 'pending'
            and (n['id'] in wave or n.get('url'))]
    todo = todo[:args.limit]
    print('prepare: 本波 {} 条'.format(len(todo)))
    for n in todo:
        nid = n['id']
        url = wave.get(nid) or n.get('url')
        mp4 = os.path.join(vdir, '{}.mp4'.format(nid))
        fdir = os.path.join(args.dir, '素材', 'frames_{}'.format(nid))
        if args.dry_run:
            print('  [dry]', nid, n.get('title', '')[:30])
            continue
        try:
            html = http_get(url)
            note = find_note(json.loads(extract_state(html).replace('undefined', 'null')).get('noteData', {}))
            if not note:
                raise RuntimeError('noteData 为空（token 过期？）')
            if not n.get('title') and note.get('title'):
                n['title'] = note['title']
            vu = video_url(note)
            if not vu:
                raise RuntimeError('没找到视频流地址（可能不是视频笔记）')
            data_bin = http_get(vu, binary=True)
            if len(data_bin) < 100 * 1024:
                raise RuntimeError('视频只有 {} 字节，URL 可能过期'.format(len(data_bin)))
            with open(mp4, 'wb') as f:
                f.write(data_bin)
            swift = os.path.join(SKILL_DIR, 'scripts', 'extract_frames.swift')
            subprocess.run(['swift', swift, mp4, fdir, str(args.interval), '720'],
                           check=True, capture_output=True)
            nf = len(glob.glob(os.path.join(fdir, '*.jpg')))
            n['status'] = 'prepared'
            save_links(links_path, data)
            print('  ✓ {} {} ({}MB, {}帧)'.format(nid, (n.get('title') or '')[:24], len(data_bin) // 1048576, nf))
        except Exception as e:
            print('  ✗ {} 失败: {}'.format(nid, e))
    if not args.dry_run:
        save_links(links_path, data)


def stage_transcribe_list(data, args):
    print('待转写（逐条调 AudioTranscribe，结果存 素材/transcript_<id>.txt）：')
    for n in data['notes']:
        if n.get('type') != '视频' or n.get('status') != 'prepared':
            continue
        mp4 = os.path.join(args.dir, '素材', '原视频_转稿', '{}.mp4'.format(n['id']))
        txt = os.path.join(args.dir, '素材', 'transcript_{}.txt'.format(n['id']))
        if os.path.exists(mp4) and not os.path.exists(txt):
            print(' ', mp4)


def stage_assemble(data, links_path, args):
    dict_path = os.path.join(SKILL_DIR, 'scripts', 'terms_dict.json')
    ocr_swift = os.path.join(SKILL_DIR, 'scripts', 'ocr_frames.swift')
    build = os.path.join(SKILL_DIR, 'scripts', 'build_note.py')
    for n in data['notes']:
        if n.get('type') != '视频' or n.get('status') not in ('prepared', 'transcribed'):
            continue
        nid = n['id']
        txt = os.path.join(args.dir, '素材', 'transcript_{}.txt'.format(nid))
        if not os.path.exists(txt):
            continue
        title = safe_name(n.get('title') or nid)
        outdir = os.path.join(args.dir, '成稿', title)
        fsrc = os.path.join(args.dir, '素材', 'frames_{}'.format(nid))
        mp4 = os.path.join(args.dir, '素材', '原视频_转稿', '{}.mp4'.format(nid))
        if args.dry_run:
            print('  [dry] assemble', nid, title[:30])
            continue
        try:
            ocr_txt = os.path.join(args.dir, '素材', 'ocr_{}.txt'.format(nid))
            with open(ocr_txt, 'w', encoding='utf-8') as f:
                subprocess.run(['swift', ocr_swift, fsrc, '2'], stdout=f, check=True)
            # 自包含：build_note 只把被引用的帧拷进 成稿/<标题>/frames/（不再整目录拷）
            cmd = ['python3', build, txt, '--frames', fsrc, '--title', n.get('title') or nid,
                   '--source', '{}.mp4'.format(nid), '-o', outdir,
                   '--dict', dict_path, '--ocr', ocr_txt,
                   '--frame-every', str(args.frame_every), '--copy-frames']
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError('build_note 失败: ' + r.stderr[-200:])
            shutil.copy2(txt, os.path.join(outdir, 'transcript_原始转写.txt'))
            if os.path.exists(mp4):
                size_mb = os.path.getsize(mp4) // 1048576
                os.remove(mp4)
            else:
                size_mb = 0
            n['status'] = 'drafted'
            save_links(links_path, data)
            print('  ✓ {} → {}（已删原片 {}MB）{}'.format(nid, title[:24], size_mb, r.stdout.strip().split(chr(10))[-1]))
        except Exception as e:
            print('  ✗ {} 失败: {}'.format(nid, e))
    if not args.dry_run:
        save_links(links_path, data)
        print('assemble 完成。助手抽查骨架稿、补「要点速览」后，把条目 status 改为 done。')


def stage_status(data, args):
    from collections import Counter
    c = Counter(n.get('status', '?') for n in data['notes'])
    t = Counter(n.get('type', '?') for n in data['notes'])
    print('类型:', dict(t))
    print('状态:', dict(c))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--links', required=True, help='links.json 路径')
    ap.add_argument('--dir', required=True, help='工作区根目录（含 素材/ 成稿/）')
    ap.add_argument('--stage', required=True, choices=['prepare', 'transcribe-list', 'assemble', 'status'])
    ap.add_argument('--wave', default='', help='wave.json：{id: 新鲜链接}，本波要处理的条目')
    ap.add_argument('--limit', type=int, default=15, help='prepare 单波上限（默认 15）')
    ap.add_argument('--interval', type=float, default=4.0, help='抽帧间隔秒（默认 4.0；纯口播可 8.0）')
    ap.add_argument('--frame-every', dest='frame_every', type=int, default=2,
                    help='成品每 N 段插 1 帧（默认 2，口播省磁盘；要逐段配图设 1）')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    data = load_links(args.links)
    wave = {}
    if args.wave:
        with open(args.wave, encoding='utf-8') as f:
            wave = json.load(f)

    if args.stage == 'prepare':
        stage_prepare(data, args.links, args, wave)
    elif args.stage == 'transcribe-list':
        stage_transcribe_list(data, args)
    elif args.stage == 'assemble':
        stage_assemble(data, args.links, args)
    elif args.stage == 'status':
        stage_status(data, args)


if __name__ == '__main__':
    main()
