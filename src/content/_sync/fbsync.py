#!/usr/bin/env python3
"""臉書同步輔助程式（規格見同資料夾的 同步說明.md）。2026-12-08 起取代 scripts/fbsync.py：
不處理臉書整理留言、不產生相關文章、不用貼文索引；每篇的指紋和檢查日期記在文章自己的檔頭。

  import --fb 編號 --date YYMMDD --folder 分類 --post 內文.txt [--images 圖…]
                       收錄或更新一篇，之後自動執行 sync
  sync                 依資料夾更新 category；把共用區塊裡已收錄的文章改成連結、標題跟著文章走
  due [N]              列出最久沒檢查的 N 篇（預設 5）：臉書編號、檔名、內文指紋、最後檢查
  checked 檔名…        記錄這些文章已檢查、內文沒有變動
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
        '第1天瀏覽', '第3天瀏覽', '第7天瀏覽', '第14天瀏覽', 'draft', '標題確認']
ORIG = re.compile(r'^［原文寫於：(\d{4})-(\d{2})-(\d{2})')

def read(p): return open(p, encoding='utf-8').read().replace('\r\n', '\n')
def write(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf-8', newline='\n').write(s)
def today(): return datetime.date.today().strftime('%y%m%d')
def fbid(u):
    m = re.search(r'lunglung0815/posts/(\d+)', u or ''); return m.group(1) if m else None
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
    posts = load_posts()
    raw = read(a.post); title, body = convert_body(raw)
    fbdate, orig = '', original_date(raw)
    if orig and orig != a.date: fbdate, a.date = a.date, orig  # 舊文重發：檔名與日期碼用原文日期
    old = posts.get(a.fb)
    keep = [l for l in old['fm'].split('\n') if l.split(':', 1)[0].strip() in KEEP] if old else []
    if old and fm_get(old['fm'], '標題確認') == 'true': title = old['title']  # 作者確認過的標題優先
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
    fm = ['title: ' + json.dumps(title, ensure_ascii=False), 'description: ' + json.dumps(description(raw), ensure_ascii=False),
          'date: 20%s-%s-%s' % (a.date[:2], a.date[2:4], a.date[4:6]), 'category: ' + json.dumps(folder, ensure_ascii=False),
          'order: -%s' % a.date[:6], 'fb: ' + FBU + a.fb]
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

if __name__ == '__main__':
    if len(sys.argv) < 2: print(__doc__); sys.exit()
    c = sys.argv[1]
    if c == 'import':
        ap = argparse.ArgumentParser(); ap.add_argument('cmd'); ap.add_argument('--fb', required=True); ap.add_argument('--date', required=True)
        ap.add_argument('--post', required=True); ap.add_argument('--folder', default=''); ap.add_argument('--images', nargs='*')
        cmd_import(ap.parse_args())
    elif c == 'sync': cmd_sync()
    elif c == 'due': cmd_due(int(sys.argv[2]) if len(sys.argv) > 2 else 5)
    elif c == 'checked': cmd_checked(sys.argv[2:])
    elif c == 'fingerprint': print(body_fingerprint(read(sys.argv[2])))
    else: print(__doc__)
