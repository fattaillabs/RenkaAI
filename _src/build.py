#!/usr/bin/env python3
"""Renka 랜딩 로케일 빌드.

원본은 하나: _src/index.html (7개 언어가 <span lang="xx"> 로 인라인).
이 스크립트가 로케일마다 다른 언어 span을 물리적으로 제거하고 head 메타를
_src/locales.json 값으로 바꿔 index.html, ko/index.html, ja/index.html … 을
써낸다. 배포 파일에는 그 언어 텍스트만 남으므로 JS를 실행하지 않는
크롤러(네이버·LLM 봇)도 해당 언어를 그대로 읽는다.

  python3 _src/build.py          # 7개 페이지 생성
  python3 _src/build.py --check  # 생성 결과가 현재 파일과 같은지만 확인

카피를 고칠 때는 _src/index.html 만 고치고 다시 빌드한다. 로케일 페이지를
직접 편집하면 다음 빌드에서 덮어써진다. `_src/` 는 GitHub Pages(Jekyll)가
게시하지 않는다.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = "https://fattaillabs.com/RenkaAI/"
LANG_ORDER = ["en", "ko", "ja", "zh-CN", "zh-TW", "es", "id", "th"]
# 로케일 페이지의 상대 경로 접두어. LANG_HOME 은 페이지 위치 기준.
DIRS = {"en": "", "ko": "ko/", "ja": "ja/", "zh-CN": "zh-cn/", "zh-TW": "zh-tw/", "es": "es/", "id": "id/", "th": "th/"}
FACE_FILE = {"en": "en", "ko": "ko", "ja": "ja", "zh-CN": "zhcn", "zh-TW": "zhtw", "es": "es", "id": "id", "th": "th"}  # assets/hero-face-<값>.jpg, 메쉬 키와 같다


def strip_other_langs(body, keep):
    """<span lang="xx"> 요소를 깊이 추적으로 통째 제거(keep 언어는 유지)."""
    out = []
    i = 0
    skip_depth = 0
    for m in re.finditer(r'<span\b([^>]*)>|</span>', body):
        if skip_depth:
            if m.group(0) == '</span>':
                skip_depth -= 1
            else:
                skip_depth += 1
            i = m.end()
            continue
        out.append(body[i:m.start()])
        i = m.end()
        if m.group(0) == '</span>':
            out.append(m.group(0))
            continue
        lm = re.search(r'\blang="([^"]*)"', m.group(1))
        if lm and lm.group(1) != keep:
            skip_depth = 1
        else:
            out.append(m.group(0))
    out.append(body[i:])
    s = ''.join(out)
    # 제거로 남은 빈 줄 정리
    s = re.sub(r'\n[ \t]*\n(?:[ \t]*\n)+', '\n', s)
    return s


def set_meta(s, attr, key, value):
    pat = re.compile(r'(<meta %s="%s" content=")[^"]*(")' % (attr, re.escape(key)))
    assert pat.search(s), key
    return pat.sub(lambda m: m.group(1) + value + m.group(2), s, count=1)


def build(lang, cfg, master):
    d = DIRS[lang]
    prefix = "../" if d else ""
    url = BASE + d
    s = master

    # ── head ──
    s = s.replace('<html lang="en">', '<html lang="%s">' % cfg["html_lang"], 1)
    s = re.sub(r'<title>[^<]*</title>', '<title>%s</title>' % cfg["title"], s, count=1)
    s = set_meta(s, "name", "description", cfg["description"])
    s = set_meta(s, "name", "keywords", cfg["keywords"])
    s = set_meta(s, "property", "og:title", cfg["og_title"])
    s = set_meta(s, "property", "og:description", cfg["og_description"])
    s = set_meta(s, "property", "og:url", url)
    s = set_meta(s, "property", "og:locale", cfg["og_locale"])
    s = set_meta(s, "name", "twitter:title", cfg["og_title"])
    s = set_meta(s, "name", "twitter:description", cfg["og_description"])
    s = s.replace('<link rel="canonical" href="%s">' % BASE, '<link rel="canonical" href="%s">' % url, 1)
    alts = "\n".join('    <meta property="og:locale:alternate" content="%s">' % locales[l]["og_locale"]
                     for l in LANG_ORDER if l != lang)
    s = s.replace('    <!-- og:locale:alternate (generated) -->', alts, 1)

    # ── JSON-LD ──
    s = re.sub(r'("@type": "MobileApplication".*?"description": ")[^"]*(")',
               lambda m: m.group(1) + cfg["ld_description"] + m.group(2), s, count=1, flags=re.S)
    s = s.replace('"url": "%s",' % BASE, '"url": "%s",' % url)          # MobileApplication + WebSite
    if cfg["play_hl"]:
        s = s.replace('details?id=com.fattail.renka"', 'details?id=com.fattail.renka&hl=%s"' % cfg["play_hl"], 1)

    # ── 상대 경로 ──
    if prefix:
        s = re.sub(r'((?:href|src)=")(?!https?:|//|#|mailto:|data:|\.\./)(?:\./)?', r'\1' + prefix, s)
        s = re.sub(r"'(assets/[^']+)'", r"'" + prefix + r"\1'", s)
    home = {l: (prefix + DIRS[l] if DIRS[l] else (prefix or "./")) for l in LANG_ORDER}
    lang_home = "{ " + ", ".join("'%s': '%s'" % (l, home[l]) for l in LANG_ORDER) + " }"
    s = re.sub(r"var LANG_HOME = \{[^}]*\};", "var LANG_HOME = %s;" % lang_home, s, count=1)
    s = s.replace("var PAGE_LANG = 'en';", "var PAGE_LANG = '%s';" % lang, 1)

    # ── 히어로 사진: JS 없이도 로케일에 맞는 모델이 보이게 ──
    # 11/29 ja·ko, 12/12 전 로케일 전용 모델(히어로 + 스캔 여정). 이 시점엔 이미 상대 경로 접두어(../)가 붙어 있다
    s, n = re.subn(r'src="((?:\.\./)?)assets/hero-face\.jpg"', r'src="\1assets/hero-face-%s.jpg"' % FACE_FILE[lang], s)
    assert n == 2, "hero-face src not found (%d)" % n
    if lang == "en":
        s = s.replace('src="assets/face-male.jpg"', 'src="assets/face-male-en.jpg"', 1)
    ALT = {  # (히어로, 시뮬레이터) — 원본 alt 는 한국어 고정이라 로케일마다 바꾼다(12/05 SEO 점검)
        "en": ("Renka face analysis screen with 3D landmarks and millimeter measurements", "Renka beauty simulator before and after example"),
        "th": ("หน้าจอวิเคราะห์ใบหน้าของ Renka แสดงจุด 3D และค่าการวัดเป็นมิลลิเมตร", "ตัวอย่างก่อนและหลังจากเครื่องจำลองความงามของ Renka"),
        "id": ("Layar analisis wajah Renka dengan titik 3D dan ukuran milimeter", "Contoh sebelum dan sesudah simulator kecantikan Renka"),
        "es": ("Pantalla de análisis facial de Renka con puntos 3D y medidas en milímetros", "Ejemplo de antes y después del simulador de belleza de Renka"),
        "ja": (None, "Renkaの整形シミュレーションのビフォーアフター例"),
        "zh-CN": ("Renka 面部分析界面，显示3D特征点与毫米测量值", "Renka 整形模拟前后对比示例"),
        "zh-TW": ("Renka 臉部分析畫面，顯示3D特徵點與毫米測量值", "Renka 整形模擬前後對比範例"),
    }
    if lang in ALT:
        h, m = ALT[lang]
        if h: s = s.replace('alt="렌카 얼굴 분석 화면 — 3D 랜드마크와 mm 실측 오버레이 예시"', 'alt="%s"' % h)
        s = s.replace('alt="렌카 성형 시뮬레이션 전후 비교 예시"', 'alt="%s"' % m)
    if lang == "ja":
        # 이미지 alt 는 span 으로 언어를 못 나눠서 원본이 한국어·영어 — 일본어 페이지는 일본어로(11/29 codex 검수)
        s = s.replace('alt="렌카 얼굴 분석 화면 — 3D 랜드마크와 mm 실측 오버레이 예시"', 'alt="Renkaの顔分析画面。3Dの特徴点と計測値の表示例"')
        s = s.replace('alt="Get it on Google Play"', 'alt="Google Playで手に入れよう"')

    if lang == "ko":
        s = s.replace('alt="Get it on Google Play"', 'alt="Google Play에서 다운로드"')

    # ── 한 언어 전용 블록: <!--only:ja--> … <!--/only--> (다른 로케일에선 통째로 지움) ──
    s = re.sub(r'<!--only:([\w-]+)-->(.*?)<!--/only-->',
               lambda m: m.group(2) if m.group(1) == lang else '', s, flags=re.S)

    # ── 언어 버튼·body class ──
    s = s.replace('<a class="lang-btn active" data-lang="en"', '<a class="lang-btn" data-lang="en"', 1)
    s = s.replace('<a class="lang-btn" data-lang="%s"' % lang, '<a class="lang-btn active" data-lang="%s"' % lang, 1)
    s = s.replace('<body class="lang-en">', '<body class="lang-%s">' % lang, 1)

    # 로케일 페이지는 저장된 선호 언어로 되돌리지 않는다(URL이 곧 선택).
    if lang != "en":
        # ⚠️ 원본의 리다이렉트 문장 모양이 바뀌면(주석 추가·쿼리 이어붙이기) 이 치환이 조용히 빗나가
        #    로케일 페이지에 리다이렉트가 새어 들어간다(2026-09-28 실제로 그랬다). 그래서 안쪽을 느슨하게 잡고,
        #    못 찾으면 빌드를 멈춘다.
        s, n = re.subn(r"const saved = localStorage\.getItem\('preferred-lang'\);\s*"
                       r"if \(saved && [^\n]*\) \{.*?location\.replace\([^\n]*\);\s*\} else \{\s*"
                       r"setLang\(PAGE_LANG\);\s*\}", "setLang(PAGE_LANG);", s, count=1, flags=re.S)
        assert n == 1, "saved-lang redirect block not found — 원본 문장 모양이 바뀌었다"

    # ── 본문에서 다른 언어 제거 ──
    head, body = s.split("<body", 1)
    body = strip_other_langs(body, lang)
    return head + "<body" + body


if __name__ == "__main__":
    locales = json.load(open(os.path.join(HERE, "locales.json")))
    master = open(os.path.join(HERE, "index.html")).read()
    check = "--check" in sys.argv
    dirty = 0
    for lang in LANG_ORDER:
        out = build(lang, locales[lang], master)
        path = os.path.join(ROOT, DIRS[lang], "index.html")
        cur = open(path).read() if os.path.exists(path) else None
        if check:
            if cur != out:
                dirty += 1
                print("stale:", path)
        else:
            open(path, "w").write(out)
            print("wrote", os.path.relpath(path, ROOT), len(out), "bytes")
    if check:
        print("up to date" if not dirty else "%d stale" % dirty)
        sys.exit(1 if dirty else 0)
