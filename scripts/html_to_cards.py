#!/usr/bin/env python3
"""
html_to_cards.py — 把 md_to_html 生成的笔记 HTML 原样分页成小红书卡片。

原理：用 Playwright(headless Chromium) 按原 CSS 排版，按「块边界」分页
（绝不在段落/图片中间硬切），再把 760px 版式等比缩放到 1080x1440。
正文、图注、重点引用块、黄色高光、表格等格式全部保持原样。
唯一适应性调整：竖屏大图限高（等比缩小居中），否则一张图就占满一页。

用法：
  python3 html_to_cards.py <输入.html> <输出目录> [--img-max-height 420]
"""
import asyncio
import json
import os
import sys
import zipfile

from playwright.async_api import async_playwright

LAYOUT_W = 760            # 原 md_to_html 版式宽度
CARD_W, CARD_H = 1080, 1440
PAGE_H = round(CARD_H * LAYOUT_W / CARD_W)   # 1013，版式坐标系下的每页高度
DSF = CARD_W / LAYOUT_W                       # 缩放倍数 ≈ 1.421

# 分页脚本。规则——
# 0) 先注入 .page 样式和 img 限高，重排后再测量；
# 1) 按顶层块分组：每个 h2(时间戳)开启一个新组，h1/来源等开头信息自成组；
# 2) 贪心往页里放整组，保证同一小节不被拆到两页；
# 3) 某组自身超过一页高时，才在组内按子块拆（极端兜底）。
PAGINATE_JS = """
([pageH, padTop, padBottom, layoutW, imgMax]) => {
  // 0) 注入样式：页容器 + 图片限高（等比缩小，width:auto 居中）
  const style = document.createElement('style');
  style.textContent =
    `.page{width:${layoutW}px;height:${pageH}px;padding:${padTop}px 20px ${padBottom}px;
           overflow:hidden;box-sizing:border-box;background:#fafafa;position:relative;}
     figure img{max-height:${imgMax}px;width:auto;}`;
  document.head.appendChild(style);

  // 1) 测量（图片已加载，样式同步生效）
  const body = document.body;
  const kids = Array.from(body.children);
  const rects = kids.map(el => el.getBoundingClientRect());
  const start = rects[0].top;
  const rel = rects.map(r => r.top - start);
  const ends = rel.map((t, i) =>
    i + 1 < rel.length ? rel[i + 1] : rects[i].bottom - start);
  const usable = pageH - padTop - padBottom;

  // 2) 分组：h2 开启新组
  const units = [];
  let cur = [];
  kids.forEach((el, i) => {
    if (el.tagName === 'H2' && cur.length) { units.push(cur); cur = [i]; }
    else cur.push(i);
  });
  if (cur.length) units.push(cur);
  const uH = units.map(u => ends[u[u.length - 1]] - rel[u[0]]);

  // 3) 贪心分页
  const pages = [];
  let curPage = [], cursor = 0;
  const flush = () => { if (curPage.length) pages.push(curPage); curPage = []; cursor = 0; };
  for (let u = 0; u < units.length; u++) {
    const unit = units[u];
    if (uH[u] <= usable) {
      if (cursor + uH[u] > usable && curPage.length) flush();
      curPage.push(...unit);
      cursor += uH[u];
    } else {
      // 超大组：组内按块拆（兜底）
      for (const bi of unit) {
        const bh = ends[bi] - rel[bi];
        if (cursor + bh > usable && curPage.length) flush();
        curPage.push(bi);
        cursor += bh;
      }
    }
  }
  flush();

  // 4) 重建 DOM：每页一个 .page 容器
  const pageDivs = pages.map(idxs => {
    const div = document.createElement('div');
    div.className = 'page';
    idxs.forEach(i => div.appendChild(kids[i]));
    return div;
  });
  body.innerHTML = '';
  body.style.margin = '0';
  body.style.padding = '0';
  body.style.maxWidth = 'none';
  pageDivs.forEach(d => body.appendChild(d));

  // 校验：每页实际内容高度是否溢出
  const overflow = pageDivs
    .map(d => Array.from(d.children)
      .reduce((m, el) => Math.max(m, el.getBoundingClientRect().bottom - d.getBoundingClientRect().top), 0))
    .filter(h => h > pageH - padBottom).length;
  return { pages: pages.length, overflowPages: overflow };
}
"""


async def main():
    src, out_dir = sys.argv[1], sys.argv[2]
    img_max = 420
    if '--img-max-height' in sys.argv:
        img_max = int(sys.argv[sys.argv.index('--img-max-height') + 1])
    os.makedirs(out_dir, exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(
            viewport={'width': LAYOUT_W, 'height': PAGE_H},
            device_scale_factor=DSF)
        await page.goto('file://' + os.path.abspath(src))
        await page.wait_for_load_state('networkidle')
        info = await page.evaluate(PAGINATE_JS, [PAGE_H, 40, 40, LAYOUT_W, img_max])
        n = info['pages']
        handles = await page.query_selector_all('.page')
        paths = []
        for i, h in enumerate(handles, 1):
            p = os.path.join(out_dir, f'第{i:02d}页.jpg')
            await h.screenshot(path=p, type='jpeg', quality=92)
            paths.append(p)
        await browser.close()
    # 打包 zip（先删旧的，避免追加同名重复文件）
    zip_path = out_dir.rstrip('/') + '.zip'
    if os.path.exists(zip_path):
        os.remove(zip_path)
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for p in paths:
            zf.write(p, os.path.basename(p))
    print(json.dumps({'pages': n, 'overflowPages': info['overflowPages'],
                      'dir': out_dir, 'zip': zip_path}, ensure_ascii=False))


asyncio.run(main())
