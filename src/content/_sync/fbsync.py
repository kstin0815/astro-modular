#!/usr/bin/env python3
"""臉書同步輔助程式（規格見同資料夾的 同步說明.md）。2026-12-08 起取代 scripts/fbsync.py：
不處理臉書整理留言、不產生相關文章、不用貼文索引；每篇的指紋和檢查日期記在文章自己的檔頭。

  import --fb 編號 --date YYMMDD --folder 分類 --post 內文.txt [--images 圖…] [--title 標題]
                       收錄或更新一篇，之後自動執行 sync。臉書第一行不是標題（不以 ▌【◎ 開頭，「」開頭也算內文）時，
                       第一行算內文，標題要用 --title 給（我寫在臉書整理留言裡），並記成 標題確認
  sync                 依資料夾更新 category；把共用區塊裡已收錄的文章改成連結、標題跟著文章走
  due [N]              列出最久沒檢查的 N 篇（預設 5）：臉書編號、檔名、內文指紋、最後檢查
  checked 檔名…        記錄這些文章已檢查、內文沒有變動
  insights             列出洞察數字不齊的文章（缺哪些欄、來源），檢查時順手補
  insights-sync [成效檔.csv]
                       成效檔和網站的洞察數字互相同步：每篇比洞察日期，新的一邊蓋舊的一邊，
                       舊的一邊有、新的一邊沒有的欄位照樣補過去；網站有、成效檔沒有的文章會加一列。
                       預設檔案：~/Downloads/your_facebook_activity/臉書貼文成效_2025-04至2026-10.csv（寫入前先備份）
  fingerprint 內文.txt 算出內文指紋（去掉零寬空白後全文 SHA-256 的前 10 碼）
"""
import os, re, sys, glob, json, argparse, hashlib, datetime

SYNC = os.path.dirname(os.path.abspath(__file__))
CONTENT = os.path.dirname(SYNC)
DOCS = os.path.join(CONTENT, 'docs')
SHARED = os.path.join(SYNC, '共用區塊')
FBU = 'https://www.facebook.com/lunglung0815/posts/'
SEP = '--'
# 重新收錄時保留的檔頭欄位：洞察數字（2026-12-07 起暫停更新）、內部備份、作者確認過的標題
KEEP = ['洞察日期', '瀏覽次數', '瀏覽者', '追蹤者瀏覽', '非追蹤者瀏覽', '心情', '留言', '點擊', '分享', '收益',
        '第1天瀏覽', '第3天瀏覽', '第7天瀏覽', '第14天瀏覽', '洞察來源', 'draft', '標題確認']
ORIG = re.compile(r'^［原文寫於：(\d{4})-(\d{2})-(\d{2})')

def read(p): return open(p, encoding='utf-8').read().replace('\r\n', '\n')
def write(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf-8', newline='\n').write(s)
def today(): return datetime.date.today().strftime('%y%m%d')
def fbid(u):
    m = re.search(r'lunglung0815/(?:posts|videos)/(\d+|pfbid\w+)', u or ''); return m.group(1) if m else None  # 舊貼文只有 pfbid 網址
def norm_title(t): return re.sub(r'^▌\s+', '▌', t.strip())
def split_date(t):
    m = re.match(r'^(.*?)\s?(\d{6}(?:-\d+)?)$', t); return (m.group(1), m.group(2)) if m else (t, None)
def body_fingerprint(raw):
    return hashlib.sha256(raw.replace('​', '').replace('\r\n', '\n').rstrip('\n').encode('utf-8')).hexdigest()[:10]

# ---------------- 文章 ----------------
def split_fm(s):
    m = re.match(r'^---\n(.*?)\n---\n', s, re.S)
    return (m.group(1), s[m.end():]) if m else ('', s)
def fm_get(fm, key):
    m = re.search(r'^' + re.escape(key) + r':\s*(.*)$', fm, re.M)
    if not m: return None
    v = m.group(1).strip(); return json.loads(v) if v.startswith('"') else v
def fm_set(fm, key, val):
    line = '%s: %s' % (key, val)
    if re.search(r'^' + re.escape(key) + r':', fm, re.M): return re.sub(r'^' + re.escape(key) + r':.*$', line, fm, count=1, flags=re.M)
    return fm + '\n' + line

def load_posts():
    posts = {}
    for p in sorted(glob.glob(os.path.join(DOCS, '*.md')) + glob.glob(os.path.join(DOCS, '*', '*.md'))):
        if os.sep + 'attachments' + os.sep in p: continue
        fm, body = split_fm(read(p)); i = fbid(fm_get(fm, 'fb') or '')
        if i: posts[i] = {'path': p, 'file': os.path.basename(p)[:-3], 'fm': fm, 'body': body, 'title': fm_get(fm, 'title') or '', 'date': (fm_get(fm, 'order') or '').lstrip('-')}
    return posts

def convert_body(raw):
    lines = raw.replace('​', '').replace('\r\n', '\n').rstrip('\n').split('\n')
    title = norm_title(lines[0]); out = []
    for l in lines[1:]:
        if l.strip() == SEP: out += ['', SEP, '']; continue
        if re.fullmatch(r'#[^\s#`]+', l.strip()): out.append('`%s`' % l.strip()); continue
        out.append(l)
    return title, re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip('\n')

def description(raw):
    for l in raw.replace('​', '').split('\n')[1:]:
        l = l.strip()
        if not l or l == SEP or l.lstrip('`').startswith('#') or l.startswith('•') or ORIG.match(l): continue
        l = re.sub(r'^(?:[⒈-⒛]|\d+[.、．])\s*', '', l)
        if len(l) <= 80: return l
        cut = max(l.rfind(c, 0, 80) for c in '。？！')
        return l[:cut + 1] if cut >= 20 else l[:78] + '…'
    return ''

def original_date(raw):
    for l in raw.replace('​', '').split('\n')[1:3]:
        m = ORIG.match(l.strip())
        if m: return m.group(1)[2:] + m.group(2) + m.group(3)
    return None

# ---------------- 指令 ----------------
def cmd_import(a):
    fburl = a.fb if a.fb.startswith('http') else FBU + a.fb  # 影片貼文給完整網址（…/videos/編號/）
    a.fb = fbid(fburl)
    posts = load_posts()
    raw = read(a.post); title, body = convert_body(raw)
    no_title = not re.match(r'^[▌【◎]', title)  # 只有 ▌【◎ 開頭的第一行是標題（◎ 是 2024 年的寫法）；其他（含「」開頭）都是內文
    if no_title: body = title + '\n\n' + body
    fbdate, orig = '', original_date(raw)
    if orig and orig != a.date: fbdate, a.date = a.date, orig  # 舊文重發：檔名與日期碼用原文日期
    old = posts.get(a.fb)
    keep = [l for l in old['fm'].split('\n') if l.split(':', 1)[0].strip() in KEEP] if old else []
    if a.title: title = a.title
    elif old and fm_get(old['fm'], '標題確認') == 'true': title = old['title']  # 作者確認過的標題優先
    elif no_title: print('注意：這篇沒有標題，暫用第一行；請從臉書整理留言找標題，用 --title 重新收錄')
    if a.title and not any(l.startswith('標題確認:') for l in keep): keep.append('標題確認: true')
    if old:
        file = old['file']; folder = a.folder or os.path.basename(os.path.dirname(old['path']))
        if folder == 'docs': folder = ''
    else:
        taken = {v['file'] for v in posts.values()}; file = a.date; n = 2
        while file in taken: file = '%s-%d' % (a.date, n); n += 1
        folder = a.folder or ''
    path = os.path.join(DOCS, folder, file + '.md')
    imgs = []
    for k, src in enumerate(a.images or [], 1):
        ext = os.path.splitext(src)[1].lower() or '.jpg'
        name = '%s-%d%s' % (file, k, ext); dst = os.path.join(DOCS, 'attachments', name)
        os.makedirs(os.path.dirname(dst), exist_ok=True); open(dst, 'wb').write(open(src, 'rb').read()); imgs.append(name)
    image = ''
    if imgs:
        body += '\n\n' + '\n'.join('![](/docs/attachments/%s)' % n for n in imgs); image = '/docs/attachments/' + imgs[0]
    elif old:  # 重新收錄時保留原本的圖片
        kept = re.findall(r'^!\[\]\(/docs/attachments/[^)]+\)$', old['body'], re.M)
        if kept: body += '\n\n' + '\n'.join(kept); image = fm_get(old['fm'], 'image') or ''
    if old:  # 舊文還有相關文章時先保留（之後統一刪除）
        k = old['body'].find('\n## 相關文章\n')
        if k >= 0: body += '\n' + old['body'][k:].rstrip('\n')
    fm = ['title: ' + json.dumps(title, ensure_ascii=False), 'description: ' + json.dumps(description('x\n' + raw if no_title else raw), ensure_ascii=False),
          'date: 20%s-%s-%s' % (a.date[:2], a.date[2:4], a.date[4:6]), 'category: ' + json.dumps(folder, ensure_ascii=False),
          'order: -%s' % a.date[:6], 'fb: ' + fburl]
    if fbdate: fm.append('fbDate: 20%s-%s-%s' % (fbdate[:2], fbdate[2:4], fbdate[4:6]))
    if image: fm += ['image: ' + json.dumps(image, ensure_ascii=False), 'hideCoverImage: true']
    fm += ['內文指紋: ' + body_fingerprint(raw), '最後檢查: "%s"' % today()] + keep
    write(path, '---\n' + '\n'.join(fm) + '\n---\n' + body + '\n')
    if old and os.path.abspath(old['path']) != os.path.abspath(path): os.remove(old['path'])
    print('已收錄：%s/%s（%s）' % (folder, file, title)); cmd_sync(quiet=True)

LINK = re.compile(r'^\[\[([^|\]]+)\|[^\]]*\]\](\d{6})?$')
def cmd_sync(quiet=False):
    posts = load_posts(); by_file = {v['file']: v for v in posts.values()}
    by_title = {}
    for v in posts.values(): by_title.setdefault((norm_title(v['title']), v['date'][:6]), v)
    changed = []
    for v in posts.values():  # category 跟著資料夾
        folder = os.path.basename(os.path.dirname(v['path'])); folder = '' if folder == 'docs' else folder
        if fm_get(v['fm'], 'category') != folder:
            write(v['path'], '---\n' + fm_set(v['fm'], 'category', json.dumps(folder, ensure_ascii=False)) + '\n---\n' + v['body']); changed.append(v['file'])
    for p in sorted(glob.glob(os.path.join(SHARED, '*.md'))):
        s = read(p); fm, body = split_fm(s); out = []
        for l in body.split('\n'):
            line, note = (l.split('｜', 1) + [None])[:2] if '｜' in l else (l, None)
            m = LINK.match(line.strip())
            if m and m.group(1) in by_file:
                v = by_file[m.group(1)]; new = '[[%s|%s]]%s' % (v['file'], v['title'], v['date'][:6])
            else:
                t, d = split_date(line.strip())
                v = by_title.get((norm_title(t), d)) if d and not line.startswith('[[') else None
                new = '[[%s|%s]]%s' % (v['file'], v['title'], v['date'][:6]) if v else line
            out.append(new + ('｜' + note if note is not None else ''))
        ns = ('---\n' + fm + '\n---\n' if fm else '') + '\n'.join(out)
        if ns != s: write(p, ns); changed.append('共用/' + os.path.basename(p)[:-3])
    if not quiet: print('已更新：' + ('、'.join(changed) if changed else '（無）'))

def cmd_due(n):
    posts = sorted(load_posts().items(), key=lambda kv: (fm_get(kv[1]['fm'], '最後檢查') or '', kv[1]['file']))
    for i, v in posts[:n]: print(i, v['file'], fm_get(v['fm'], '內文指紋') or '', fm_get(v['fm'], '最後檢查') or '（未檢查）')

def cmd_checked(files):
    posts = {v['file']: v for v in load_posts().values()}
    for f in files:
        v = posts[f]; write(v['path'], '---\n' + fm_set(v['fm'], '最後檢查', '"%s"' % today()) + '\n---\n' + v['body']); print('已記錄：' + f)

FULL = ['瀏覽次數', '瀏覽者', '追蹤者瀏覽', '非追蹤者瀏覽', '心情', '留言', '點擊', '分享', '收益', '第1天瀏覽', '第3天瀏覽', '第7天瀏覽', '第14天瀏覽']
def cmd_insights():
    rows = []
    for i, v in load_posts().items():
        if v['file'][:6] < '250401': continue  # 2025-04 以前臉書沒有洞察報告
        miss = [k for k in FULL if fm_get(v['fm'], k) in (None, '')]
        if miss: rows.append((v['file'], '全缺' if len(miss) == len(FULL) else '缺 ' + '、'.join(miss), fm_get(v['fm'], '洞察來源') or ''))
    for r in sorted(rows): print(*r)
    print('共 %d 篇不齊' % len(rows))

import csv, shutil
CSV_DEFAULT = os.path.expanduser('~/Downloads/your_facebook_activity/臉書貼文成效_2025-04至2026-10.csv')
CSV_DATE0 = '2026-10-19'  # 原本成效檔沒有記抓取日期，資料截至這天
# 網站欄位 ↔ 成效檔欄位（非追蹤者瀏覽在成效檔是比例 nonfollower_view_pct，單位 %）
MAP = [('瀏覽次數', 'views'), ('瀏覽者', 'viewers'), ('追蹤者瀏覽', 'follower_views'), ('心情', 'reactions'), ('留言', 'comments'),
       ('點擊', 'link_clicks'), ('分享', 'shares'), ('收益', 'earnings_usd'),
       ('第1天瀏覽', 'day1_views'), ('第3天瀏覽', 'day3_views'), ('第7天瀏覽', 'day7_views'), ('第14天瀏覽', 'day14_views')]
EXTRA = ['viewers', 'follower_views', 'day1_views', 'day3_views', 'day7_views', 'day14_views', 'insight_date']
def _num(x):
    x = (x or '').strip(); return '' if x in ('', 'None') else x
def cmd_insights_sync(path):
    rows = list(csv.DictReader(open(path, encoding='utf-8-sig'))); head = list(rows[0].keys()) if rows else []
    for c in EXTRA:
        if c not in head: head.append(c)
    by = {r['post_id']: r for r in rows}
    to_site = to_csv = added = 0
    for i, v in load_posts().items():
        fm = v['fm']; site = {k: _num(str(fm_get(fm, k) or '')) for k, _ in MAP + [('非追蹤者瀏覽', '')]}
        sdate = (fm_get(fm, '洞察日期') or '').strip('"')
        r = by.get(i)
        if r is None:
            if not site['瀏覽次數']: continue
            r = {c: '' for c in head}; r.update({'post_id': i, 'url': FBU + i, 'published_local': fm_get(fm, 'date') or '', 'post_title': v['title']})
            rows.append(r); by[i] = r; added += 1
        cdate = r.get('insight_date') or CSV_DATE0
        csvv = {k: _num(r.get(c)) for k, c in MAP}
        if csvv['瀏覽次數'] and _num(r.get('nonfollower_view_pct')):
            csvv['非追蹤者瀏覽'] = str(round(float(csvv['瀏覽次數']) * float(r['nonfollower_view_pct']) / 100))
        else: csvv['非追蹤者瀏覽'] = ''
        site_newer = sdate > cdate or (sdate == cdate and fm_get(fm, '洞察來源') != '成效檔' and sdate != '')
        new, old = (site, csvv) if site_newer else (csvv, site)
        merged = {k: new[k] or old[k] for k in site}
        mdate = max(sdate, cdate) if sdate else cdate
        if merged != site or (merged['瀏覽次數'] and sdate != mdate):
            fm2 = fm
            for k in list(site):
                if merged[k]: fm2 = fm_set(fm2, k, merged[k])
            fm2 = fm_set(fm2, '洞察日期', '"%s"' % mdate)
            if not site_newer: fm2 = fm_set(fm2, '洞察來源', '成效檔')
            write(v['path'], '---\n' + fm2 + '\n---\n' + v['body']); to_site += 1
        csv_new = {c: merged[k] for k, c in MAP}
        if merged['瀏覽次數'] and merged['非追蹤者瀏覽']:
            csv_new['nonfollower_view_pct'] = '%.1f' % (float(merged['非追蹤者瀏覽']) * 100 / float(merged['瀏覽次數'])) if float(merged['瀏覽次數']) else '0'
        csv_new['insight_date'] = mdate if merged['瀏覽次數'] else r.get('insight_date', '')
        if any(_num(r.get(c)) != _num(x) for c, x in csv_new.items() if x):
            for c, x in csv_new.items():
                if x: r[c] = x
            to_csv += 1
    if to_csv or added:
        shutil.copy2(path, path[:-4] + '_備份' + today() + '.csv')
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=head); w.writeheader()
            for r in rows: w.writerow({c: r.get(c, '') for c in head})
    print('網站更新 %d 篇；成效檔更新 %d 列、新增 %d 列' % (to_site, to_csv, added))

if __name__ == '__main__':
    if len(sys.argv) < 2: print(__doc__); sys.exit()
    c = sys.argv[1]
    if c == 'import':
        ap = argparse.ArgumentParser(); ap.add_argument('cmd'); ap.add_argument('--fb', required=True); ap.add_argument('--date', required=True)
        ap.add_argument('--post', required=True); ap.add_argument('--folder', default=''); ap.add_argument('--images', nargs='*'); ap.add_argument('--title')
        cmd_import(ap.parse_args())
    elif c == 'sync': cmd_sync()
    elif c == 'due': cmd_due(int(sys.argv[2]) if len(sys.argv) > 2 else 5)
    elif c == 'checked': cmd_checked(sys.argv[2:])
    elif c == 'insights': cmd_insights()
    elif c == 'insights-sync': cmd_insights_sync(sys.argv[2] if len(sys.argv) > 2 else CSV_DEFAULT)
    elif c == 'fingerprint': print(body_fingerprint(read(sys.argv[2])))
    else: print(__doc__)
