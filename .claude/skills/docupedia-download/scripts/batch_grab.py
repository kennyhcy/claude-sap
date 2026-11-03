# -*- coding: utf-8 -*-
"""Docupedia (Confluence) 批量抓取 → $DOCUPEDIA_FOLDER 知识库

用法（在项目根目录运行）:
  python batch_grab.py tree <pageId>        # 递归列出子页面树（标记含下级的类目录页）
  python batch_grab.py grab <ids.txt>       # 按 ID 清单（每行一个 pageId）批量抓取落盘（含图片）
  python batch_grab.py grab <ids.txt> --no-images   # 只保存文字，图片位置留 [Picture Download Fail]

环境变量:
  JIRA_TOKEN          必填，Bearer PAT（Jira 的 PAT 对 Docupedia 同域有效）
  DOCUPEDIA_FOLDER    必填，md 落盘目录（.env.json 配置）
  DOCUPEDIA_DELAY     请求间隔秒数，默认 4（限流时调大）
  TMP                 JSON 缓存目录（默认系统 temp），按 pageId 缓存可断点续传

图片: 默认下载。正文 <ac:image>（页面附件 ri:attachment / 外链 ri:url）下载到 vault
全局 _attachments/（$DOCUPEDIA_FOLDER 的父目录下），md 内原位嵌 Obsidian wiki-embed
![[Docupedia<pageId>-<n>.<ext>]]，按 URL 去重；任何失败（附件查询不到/下载错/非图片
响应）留 [Picture Download Fail] 占位符。--no-images 时完全跳过下载，速度更快。
"""
import json, re, html, os, sys, time, datetime
import urllib.request, urllib.parse

API = 'https://inside-docupedia.bosch.com/confluence/rest/api/content'
BASE_DEFAULT = 'https://inside-docupedia.bosch.com/confluence'
DELAY = float(os.environ.get('DOCUPEDIA_DELAY', '4'))
TMP = os.environ.get('TMP', '/tmp')
OUT_DIR = os.environ.get('DOCUPEDIA_FOLDER', '')

CT_EXT = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/gif': '.gif',
          'image/bmp': '.bmp', 'image/tiff': '.tif', 'image/webp': '.webp',
          'image/svg+xml': '.svg'}
IMG_PATH_EXTS = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif', '.webp', '.svg'}


def api_json(url):
    """GET JSON，遇限流（429 或响应无 title/results 字段）按 30s/90s/180s 退避重试
    （限流惩罚窗口实测约 2 分钟）。"""
    token = os.environ.get('JIRA_TOKEN')
    if not token:
        sys.exit('ERROR: JIRA_TOKEN 未设置')
    delays = [30, 90, 180]
    for attempt in range(len(delays) + 1):
        req = urllib.request.Request(url, headers={
            'Authorization': 'Bearer ' + token,
            'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.load(resp)
        except Exception as e:
            if attempt == len(delays):
                return {'message': 'HTTP_ERR %s' % e}
        time.sleep(delays[attempt])
    return {'message': 'unreachable'}


def cache_get(pid, expand):
    """按 pageId 缓存 JSON 到 $TMP；已有缓存直接复用（断点续传）。"""
    jf = os.path.join(TMP, 'docupedia_page_%s.json' % pid)
    if os.path.exists(jf):
        try:
            return json.load(open(jf, encoding='utf-8'))
        except Exception:
            os.remove(jf)  # 缓存损坏（如限流错误响应）则重新抓
    time.sleep(DELAY)
    data = api_json('%s/%s?expand=%s' % (API, pid, expand))
    if 'title' not in data:
        return data  # API 错误不写缓存，下次重抓
    open(jf, 'w', encoding='utf-8').write(json.dumps(data, ensure_ascii=False))
    return data


class ImageSaver:
    """下载页面图片到 vault 全局 _attachments/，命名 Docupedia<pageId>-<n><ext>，
    按下载 URL 去重（同一 URL 只存一份）。图片请求同样计入限流，每次 sleep DELAY。
    任何失败（附件查询不到 / 下载出错 / 非图片响应）在 md 中留占位符
    [Picture Download Fail]，细节打到控制台，不中断整页。"""

    PLACEHOLDER = '[Picture Download Fail]'

    def __init__(self, page_id, base):
        self.page_id = page_id
        self.base = base or BASE_DEFAULT
        self.outdir = os.path.join(os.path.dirname(OUT_DIR.rstrip('/\\')), '_attachments')
        os.makedirs(self.outdir, exist_ok=True)
        self.saved = {}   # url -> embed 名或占位符
        self.counter = 0
        self.failures = 0

    def fail(self, detail):
        self.failures += 1
        print('  img FAIL: %s' % detail)
        return self.PLACEHOLDER

    def resolve_url(self, block):
        """从 <ac:image> 块解析图片下载 URL：附件走 attachment API，ri:url 直接取。"""
        a = re.search(r'<ri:attachment[^>]*ri:filename="([^"]*)"', block)
        if a:
            fname = html.unescape(a.group(1))
            att = api_json('%s/%s/child/attachment?filename=%s'
                           % (API, self.page_id, urllib.parse.quote(fname)))
            r = att.get('results') or []
            dl = r[0].get('_links', {}).get('download') if r else None
            if dl:
                return self.base + dl
            return self.fail('attachment not found: %s (page %s)' % (fname, self.page_id))
        u = re.search(r'<ri:url[^>]*ri:value="([^"]*)"', block)
        if u:
            url = html.unescape(u.group(1))
            return (self.base + url) if url.startswith('/') else url
        return self.fail('unknown ac:image block (page %s)' % self.page_id)

    def fetch(self, url):
        """下载一张图；429 按 30/90/180s 退避重试（限流惩罚窗口实测约 2 分钟），
        非图片响应（HTML/JSON 错误体）或最终失败留占位符，不中断整页。"""
        if url in self.saved:
            return self.saved[url]
        token = os.environ.get('JIRA_TOKEN', '')
        name = self.PLACEHOLDER
        try:
            for attempt, wait in enumerate((0, 30, 90, 180)):
                if wait:
                    time.sleep(wait)
                time.sleep(DELAY)
                req = urllib.request.Request(url, headers={
                    'Authorization': 'Bearer ' + token, 'Accept': '*/*'})
                try:
                    with urllib.request.urlopen(req, timeout=60) as resp:
                        ct = (resp.headers.get('Content-Type') or '').split(';')[0].strip()
                        blob = resp.read()
                    break
                except Exception as e:
                    if attempt == 3 or '429' not in str(e):
                        raise
                    print('  img 429 retry (%s)' % url.split('/')[-1][:40])
            if not ct.startswith('image') or not blob:
                self.fail('not an image response: %s' % url)
            else:
                ext = CT_EXT.get(ct)
                if not ext:
                    e = os.path.splitext(url.split('?')[0])[1].lower()
                    ext = e if e in IMG_PATH_EXTS else '.png'
                self.counter += 1
                name = 'Docupedia%s-%d%s' % (self.page_id, self.counter, ext)
                with open(os.path.join(self.outdir, name), 'wb') as f:
                    f.write(blob)
        except Exception as e:
            self.fail('download error: %s (%s)' % (url, e))
        self.saved[url] = name
        return name


AC_IMAGE_RE = r'<ac:image\b[^>]*(?:/>|>.*?</ac:image>)'
NO_IMAGE_MARK = ' [Picture Download Fail]'


def clean_body(body, saver=None):
    body = body.replace('</td>', ' | ').replace('</th>', ' | ')
    body = re.sub(r'<br\s*/?>', '\n', body)
    body = re.sub(r'</(p|div|tr|li|h1|h2|h3|h4|table|ul|ol)>', '\n', body)
    # ac:link（Confluence 内链）：保留链接文本，URL 丢弃。
    # 文本优先取 ac:plain-text-link-body 的 CDATA；无则退回 ri:page 的 content-title。
    def _link_text(m):
        t = re.search(r'<!\[CDATA\[(.*?)\]\]>', m.group(0), re.S)
        if t:
            return t.group(1)
        t = re.search(r'ri:content-title="([^"]*)"', m.group(0))
        return html.unescape(t.group(1)) if t else ''
    body = re.sub(r'<ac:link[^>]*>.*?</ac:link>', _link_text, body, flags=re.S)
    # ac:image：saver 存在则下载并原位嵌 wiki-embed（失败留占位符）；
    # saver 为 None（--no-images）时留占位符标记，不下载。
    if saver:
        def _img(m):
            url = saver.resolve_url(m.group(0))
            if url.startswith('['):
                return url  # 占位符
            name = saver.fetch(url)
            return ('![[%s]]' % name) if not name.startswith('[') else name
        body = re.sub(AC_IMAGE_RE, _img, body, flags=re.S)
    else:
        body = re.sub(AC_IMAGE_RE, NO_IMAGE_MARK.replace(' [', '['), body, flags=re.S)
    body = re.sub(r'<[^>]+>', '', body)
    body = html.unescape(body)
    return re.sub(r'\n{3,}', '\n\n', body).strip()


def fname_of(title):
    return re.sub(r'[\\\\/:*?\"<>|()]+', '', title).strip().replace(' ', '-') + '.md'


def is_dir_page(data):
    """目录页特征：正文极短且只含 children 宏，无实际内容。"""
    body = data.get('body', {}).get('storage', {}).get('value', '')
    return len(body) < 600 and 'ac:structured-macro' in body and 'children' in body


def cmd_tree(pid, depth=0):
    data = cache_get(pid, 'body.storage,version,space')
    if 'title' not in data:
        print('  ' * depth + '%s API_ERR %s' % (pid, data.get('message', '?')))
        return
    mark = ' [目录页]' if is_dir_page(data) else ''
    print('  ' * depth + '%s | %s (v%s)%s' % (pid, data['title'],
          data.get('version', {}).get('number', '?'), mark))
    time.sleep(DELAY)
    kids = api_json('%s/%s/child/page?limit=200' % (API, pid))
    for k in kids.get('results', []):
        cmd_tree(k['id'], depth + 1)


def cmd_grab(ids_file, with_images=True):
    if not OUT_DIR:
        sys.exit('ERROR: DOCUPEDIA_FOLDER 未设置')
    os.makedirs(OUT_DIR, exist_ok=True)
    ids = [l.strip() for l in open(ids_file, encoding='utf-8') if l.strip()]
    for pid in ids:
        data = cache_get(pid, 'body.storage,version,space')
        if 'title' not in data:
            print('%s API_ERR %s' % (pid, data.get('message', '?')[:40]))
            continue
        title = data['title']
        out = os.path.join(OUT_DIR, fname_of(title))
        new_ver = int(data['version']['number'])
        if os.path.exists(out):
            m = re.search(r'Version: (\d+)', open(out, encoding='utf-8').read())
            if m and int(m.group(1)) >= new_ver:
                print('%-58s v%-4s UP-TO-DATE' % (title[:58], new_ver))
                continue  # UP-TO-DATE：不动附件，不下载图片
        saver = ImageSaver(pid, data.get('_links', {}).get('base')) if with_images else None
        body = clean_body(data['body']['storage']['value'], saver)
        header = ('# ' + title + '\n\n'
                  '- 源页面: https://inside-docupedia.bosch.com/confluence/pages/viewpage.action?pageId=' + data['id'] + '\n'
                  '- Page ID: ' + data['id'] + ' | Space: ' + data.get('space', {}).get('key', '') + ' | Version: ' + str(new_ver) + '\n'
                  '- 页面更新: ' + data['version']['when'][:10] + ' | 抓取: ' + datetime.date.today().isoformat() + '\n\n')
        open(out, 'w', encoding='utf-8').write(header + body + '\n')
        if saver:
            print('%-58s v%-4s SAVED (%d chars, %d images, %d failed)'
                  % (title[:58], new_ver, len(body), saver.counter, saver.failures))
        else:
            print('%-58s v%-4s SAVED (%d chars, no images)'
                  % (title[:58], new_ver, len(body)))


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == 'tree':
        cmd_tree(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == 'grab':
        cmd_grab(sys.argv[2], with_images='--no-images' not in sys.argv[3:])
    else:
        sys.exit(__doc__)
