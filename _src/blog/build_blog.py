#!/usr/bin/env python3
"""Blog yazısı derleyicisi — onlinediyetisyen.online

Kullanım:  python3 _src/blog/build_blog.py            (tüm yazıları üretir)
           python3 _src/blog/build_blog.py tatli-krizi (tek yazı)

Her yazı _src/blog/posts/*.txt dosyasıdır: üstte "anahtar: değer" başlıkları,
"---" satırından sonra gövde. Gövde satır tabanlıdır (her dolu satır bir paragraf):

  ^ metin          giriş paragrafı (lead)
  ## Başlık        H2 (İçindekiler'e girer)   ### Başlık  H3
  > metin          alıntı kutusu               ! metin     📌 vurgu kutusu
  - madde          düz liste   -k madde  ✓ liste   -c madde  turuncu örnek listesi
  ?? Soru          SSS sorusu (altındaki satırlar cevaptır)
  @toc             İçindekiler buraya konur
  **kalın**  [metin](/blog/slug/)  [online diyetisyen](/) → ana sayfa

Yazı metni kullanıcıya aittir: burada yalnızca yapı/işaretleme yapılır, cümleler değiştirilmez.
"""
import html, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(__file__).resolve().parent
SITE = "https://onlinediyetisyen.online"
TRACKER = '<script src="https://01pandaa.github.io/bot-tiklama-engelleme/tracker/tracker.js" data-site-key="eec4ea46485e85135c01545c" defer></script>'
AYLAR = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

# Mevcut (elle yazılmış) yazılar — "Bunları da okuyun" başlıkları için
EXISTING = {}
for d in (ROOT / "blog").iterdir():
    f = d / "index.html"
    if d.is_dir() and f.exists():
        m = re.search(r"<h1>(.*?)</h1>", f.read_text(encoding="utf-8"), re.S)
        if m:
            EXISTING[d.name] = html.unescape(m.group(1).strip())


def parse_post(path):
    raw = path.read_text(encoding="utf-8")
    head, body = raw.split("\n---\n", 1)
    meta = {}
    for line in head.splitlines():
        if line.strip():
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    meta["body"] = body
    meta["file"] = path.name
    return meta


def tr_slug(s):
    s = s.lower().translate(str.maketrans("çğıöşüâîû", "cgiosuaiu")).replace("i̇", "i")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:48].rstrip("-")


def inline(t):
    t = html.escape(t, quote=False)

    def link(m):
        text, url = m.group(1), m.group(2)
        if url == "/":
            url = SITE + "/"
        return f'<a class="inl" href="{url}">{text}</a>'

    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    return t


def plain(t):
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r"\1", t)
    return t.replace("**", "").strip()


def render_body(body):
    out, toc, faqs, auto_q = [], [], [], []
    ids = set()
    list_kind, list_items = None, []
    in_faq = False
    cur_q = None  # (question, [answer parts]) for explicit ?? blocks
    cur_auto = None  # question-shaped H2 collecting answer text

    def flush_list():
        nonlocal list_kind, list_items
        if list_items:
            cls = {"-": "", "-k": ' class="checks"', "-c": ' class="cases"'}[list_kind]
            out.append(f"      <ul{cls}>\n" + "\n".join(f"        <li>{inline(i)}</li>" for i in list_items) + "\n      </ul>")
            if cur_auto is not None:
                cur_auto[1].append(", ".join(plain(i).rstrip(",") for i in list_items))
        list_kind, list_items = None, []

    def close_q():
        nonlocal cur_q
        if cur_q:
            q, parts = cur_q
            ans = "".join(f"<p>{inline(p)}</p>" for p in parts)
            out.append(f'        <details><summary>{inline(q)}</summary><div class="ans">{ans}</div></details>')
            faqs.append((plain(q), " ".join(plain(p) for p in parts)))
            cur_q = None

    def close_faq():
        nonlocal in_faq
        close_q()
        if in_faq:
            out.append("      </div>")
            in_faq = False

    def close_auto():
        nonlocal cur_auto
        if cur_auto and cur_auto[1]:
            auto_q.append((cur_auto[0], cur_auto[1]))
        cur_auto = None

    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^(-k|-c|-) (.*)$", line)
        if m and not in_faq:
            if list_kind and list_kind != m.group(1):
                flush_list()
            list_kind = m.group(1)
            list_items.append(m.group(2))
            continue
        flush_list()

        if line.startswith("?? "):
            close_q()
            if not in_faq:
                out.append('      <div class="faq">')
                in_faq = True
            cur_q = (line[3:].strip(), [])
            continue
        if cur_q is not None and not line.startswith("#") and not line.startswith("@"):
            cur_q[1].append(line)
            continue

        if line == "@toc":
            close_faq()
            out.append("@@TOC@@")
            continue
        if line.startswith("## "):
            close_faq()
            close_auto()
            text = line[3:].strip()
            hid = tr_slug(plain(text)) or "bolum"
            base, n = hid, 2
            while hid in ids:
                hid, n = f"{base}-{n}", n + 1
            ids.add(hid)
            toc.append((hid, plain(text)))
            out.append(f'\n      <h2 id="{hid}">{inline(text)}</h2>')
            qtext = plain(text).strip("“”\"")
            if qtext.endswith("?") and not re.match(r"^\d+\.", qtext):
                cur_auto = (qtext, [])
            continue
        if line.startswith("### "):
            close_faq()
            out.append(f"      <h3>{inline(line[4:].strip())}</h3>")
            if cur_auto is not None:
                cur_auto[1].append(plain(line[4:]).rstrip(".:") + ":")
            continue

        if line.startswith("^ "):
            html_line = f'      <p class="lead">{inline(line[2:])}</p>'
            text = line[2:]
        elif line.startswith("> "):
            html_line = f'      <div class="quote">{inline(line[2:])}</div>'
            text = line[2:]
        elif line.startswith("! "):
            html_line = f'      <div class="callout key"><p>{inline(line[2:])}</p></div>'
            text = line[2:]
        else:
            html_line = f"      <p>{inline(line)}</p>"
            text = line
        out.append(html_line)
        if cur_auto is not None:
            cur_auto[1].append(plain(text))
    flush_list()
    close_faq()
    close_auto()

    if not faqs:  # SSS bölümü yoksa soru biçimli H2'lerden, sayfada görünen cevap metniyle
        for q, parts in auto_q:
            acc = ""
            for p in parts:
                acc = (acc + " " + p).strip()
                if len(acc) >= 220:
                    break
            if len(acc) >= 60:
                faqs.append((q, acc))
        faqs = faqs[:7]

    toc_html = ('      <nav class="toc" aria-label="İçindekiler">\n'
                '        <h2><span aria-hidden="true">📑</span>İçindekiler</h2>\n        <ol>\n'
                + "\n".join(f'          <li><a href="#{i}">{html.escape(t)}</a></li>' for i, t in toc)
                + "\n        </ol>\n      </nav>")
    body_html = "\n".join(out).replace("@@TOC@@", toc_html)
    return body_html, faqs


def words_of(body):
    return len(re.findall(r"\w+", plain(re.sub(r"^(\^|##|###|>|!|-k|-c|-|\?\?|@toc)\s?", "", body, flags=re.M))))


def jsonld(obj):
    return '<script type="application/ld+json">\n' + json.dumps(obj, ensure_ascii=False, indent=2) + "\n</script>"


def build(meta, registry):
    tpl = SRC / "template"
    style = (tpl / "style.html").read_text(encoding="utf-8")
    header = (tpl / "header.html").read_text(encoding="utf-8")
    footer = (tpl / "footer.html").read_text(encoding="utf-8")

    slug = meta["slug"]
    url = f"{SITE}/blog/{slug}/"
    img, iw, ih = meta["image"].split("|")
    img_url = f"{SITE}/images/{img}"
    iso = meta["date"]  # 2026-09-14T09:00:00+03:00
    y, mo, dd = iso[:10].split("-")
    date_tr = f"{int(dd)} {AYLAR[int(mo)]} {y}"
    body_html, faqs = render_body(meta["body"])
    wc = words_of(meta["body"])
    minutes = max(3, round(wc / 200))
    e = lambda s: html.escape(s, quote=True)

    rn = []
    for s in [x.strip() for x in meta["readnext"].split(",") if x.strip()]:
        title = registry.get(s) or EXISTING.get(s)
        if not title:
            raise SystemExit(f"readnext bulunamadı: {s} ({meta['file']})")
        rn.append(f'        <a href="/blog/{s}/">{html.escape(title)} →</a>')

    wa = "https://wa.me/905070361859?text=" + re.sub(r"[^A-Za-z0-9\-_.~]", lambda m: "".join(f"%{b:02X}" for b in m.group(0).encode()), meta["wa"])
    cta_p = meta.get("cta_p") or "Günlük hayatınızı, öğün düzeninizi ve hedeflerinizi birlikte değerlendirerek size uygun, sürdürülebilir bir beslenme planı oluşturalım. Ücretsiz ön görüşme ile tanışalım."

    person = {
        "@type": "Person", "name": "Tuğba Şeker Ağaç", "jobTitle": "Diyetisyen",
        "url": f"{SITE}/#hakkinda", "alumniOf": "Erciyes Üniversitesi Beslenme ve Diyetetik",
        "sameAs": ["https://www.instagram.com/dyt.tugbasekeragac/", "https://www.youtube.com/@dyt.tugbasekeragac",
                   "https://www.linkedin.com/in/tu%C4%9Fba-%C5%9Feker-67699a2a4/",
                   "https://www.facebook.com/profile.php?id=61554469327282"],
    }
    article = {
        "@context": "https://schema.org", "@type": "BlogPosting",
        "headline": meta["h1"], "description": meta["desc"],
        "image": {"@type": "ImageObject", "url": img_url, "width": int(iw), "height": int(ih)},
        "inLanguage": "tr-TR", "datePublished": iso, "dateModified": meta.get("modified", iso),
        "wordCount": wc, "articleSection": meta["kicker"],
        "keywords": meta["keywords"], "author": person,
        "publisher": {"@type": "Organization", "name": "Online Diyetisyen", "url": f"{SITE}/",
                      "logo": {"@type": "ImageObject", "url": f"{SITE}/images/online-diyetisyen-logo.png"}},
        "isPartOf": {"@id": f"{SITE}/blog/#blog"},
        "mainEntityOfPage": {"@type": "WebPage", "@id": url},
    }
    crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Ana Sayfa", "item": f"{SITE}/"},
        {"@type": "ListItem", "position": 2, "name": "Blog", "item": f"{SITE}/blog/"},
        {"@type": "ListItem", "position": 3, "name": meta["crumb"], "item": url}]}
    schemas = [jsonld(article), jsonld(crumb)]
    if faqs:
        schemas.append(jsonld({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]}))

    cover_cls = "figure" if int(iw) > int(ih) * 1.3 else "figure cover"
    page = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{e(meta['title'])} | Online Diyetisyen</title>
<meta name="description" content="{e(meta['desc'])}">
<meta name="keywords" content="{e(meta['keywords'])}">
<meta name="author" content="Diyetisyen Tuğba Şeker Ağaç">
<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">
<meta name="googlebot" content="index, follow, max-image-preview:large, max-snippet:-1">
<link rel="canonical" href="{url}">
<link rel="alternate" hreflang="tr" href="{url}">
<link rel="alternate" hreflang="x-default" href="{url}">
<meta name="theme-color" content="#1f7a4d">
<meta name="geo.region" content="TR-01">
<meta name="geo.placename" content="Adana">
<meta name="geo.position" content="36.999979;35.320473">
<meta name="ICBM" content="36.999979, 35.320473">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<link rel="icon" type="image/png" sizes="96x96" href="/images/favicon-96.png">
<link rel="icon" type="image/png" sizes="192x192" href="/images/favicon-192.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">

<!-- Open Graph -->
<meta property="og:type" content="article">
<meta property="og:locale" content="tr_TR">
<meta property="og:title" content="{e(meta['title'])}">
<meta property="og:description" content="{e(meta['og_desc'])}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="Online Diyetisyen">
<meta property="og:image" content="{img_url}">
<meta property="og:image:width" content="{iw}">
<meta property="og:image:height" content="{ih}">
<meta property="og:image:alt" content="{e(meta['alt'])}">
<meta property="article:published_time" content="{iso}">
<meta property="article:modified_time" content="{meta.get('modified', iso)}">
<meta property="article:author" content="Tuğba Şeker Ağaç">
<meta property="article:section" content="{e(meta['kicker'])}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(meta['title'])}">
<meta name="twitter:description" content="{e(meta['og_desc'])}">
<meta name="twitter:image" content="{img_url}">
<meta name="twitter:image:alt" content="{e(meta['alt'])}">

<link rel="preload" href="/assets/font/inter-latin-ext.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/font/inter-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/font/sora-latin-ext.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/font/sora-latin.woff2" as="font" type="font/woff2" crossorigin>
<style>@font-face{{font-family:'Inter';font-style:normal;font-weight:400 700;font-display:swap;src:url(/assets/font/inter-latin-ext.woff2) format('woff2');unicode-range:U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C4,U+2113,U+2C60-2C7F,U+A720-A7FF}}@font-face{{font-family:'Inter';font-style:normal;font-weight:400 700;font-display:swap;src:url(/assets/font/inter-latin.woff2) format('woff2');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}}@font-face{{font-family:'Sora';font-style:normal;font-weight:500 800;font-display:swap;src:url(/assets/font/sora-latin-ext.woff2) format('woff2');unicode-range:U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C4,U+2113,U+2C60-2C7F,U+A720-A7FF}}@font-face{{font-family:'Sora';font-style:normal;font-weight:500 800;font-display:swap;src:url(/assets/font/sora-latin.woff2) format('woff2');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}}</style>

{style}
<!-- ===== Schema.org ===== -->
{chr(10).join(schemas)}
{TRACKER}
</head>

<body>


{header}
<main>

<section class="art-hero">
  <div class="wrap">
    <span class="kicker">{html.escape(meta['kicker'])}</span>
    <h1>{html.escape(meta['h1'])}</h1>
    <p class="sub">{html.escape(meta['sub'])}</p>
    <div class="art-meta">
      <span class="who"><img src="{SITE}/images/online-diyetisyen1.webp" alt="Dyt. Tuğba Şeker Ağaç" width="36" height="36"> Dyt. Tuğba Şeker Ağaç</span>
      <span class="dot">•</span><span><time datetime="{iso[:10]}">{date_tr}</time></span>
      <span class="dot">•</span><span>~{minutes} dk okuma</span>
    </div>
  </div>
</section>

<div class="crumb">
  <div class="wrap">
    <a href="/">Ana Sayfa</a><span class="sep">›</span>
    <a href="/blog/">Blog</a><span class="sep">›</span>
    <span>{html.escape(meta['crumb'])}</span>
  </div>
</div>

<article class="article">
  <div class="wrap">
    <div class="article-body">

      <figure class="{cover_cls}">
        <img src="{img_url}" alt="{e(meta['alt'])}" width="{iw}" height="{ih}" loading="eager" fetchpriority="high">
      </figure>

{body_html}

      <div class="author-box">
        <img src="{SITE}/images/online-diyetisyen1.webp" alt="Dyt. Tuğba Şeker Ağaç" width="66" height="66" loading="lazy">
        <div>
          <b>Dyt. Tuğba Şeker Ağaç</b>
          <span>Erciyes Üniversitesi Beslenme ve Diyetetik mezunu · Adana &amp; Türkiye geneli <a href="{SITE}/">online diyetisyen</a>. <a href="/#hakkinda">Hakkında →</a></span>
        </div>
      </div>

      <div class="readnext">
        <h3><span aria-hidden="true">📖</span>Bunları da okuyun</h3>
{chr(10).join(rn)}
      </div>

      <div class="art-cta">
        <h2>{html.escape(meta['cta_h'])}</h2>
        <p>{html.escape(cta_p)}</p>
        <div class="row">
          <a class="btn btn-wa btn-lg pulse" href="{wa}" target="_blank" rel="noopener">💬 WhatsApp'tan Yazın</a>
          <a class="btn btn-ghost btn-lg" href="tel:+905070361859">📞 0507 036 18 59</a>
        </div>
      </div>

      <div class="disclaimer"><strong>Not:</strong> Bu içerik genel bilgilendirme amaçlıdır ve kişisel tıbbi/diyet tavsiyesi yerine geçmez. Sağlık durumunuza özel değerlendirme için doktorunuza ve diyetisyeninize danışın.</div>

    </div>
  </div>
</article>

</main>


{footer}"""
    out = ROOT / "blog" / slug / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return {"slug": slug, "h1": meta["h1"], "kicker": meta["kicker"], "card": meta["card"], "img": img_url,
            "alt": meta["alt"], "date": iso[:10], "minutes": minutes, "faqs": len(faqs), "words": wc,
            "toc": body_html.count('<li><a href="#')}


def main():
    posts = [parse_post(p) for p in sorted((SRC / "posts").glob("*.txt"))]
    registry = {p["slug"]: p["h1"] for p in posts}
    only = set(sys.argv[1:])
    results = [build(p, registry) for p in posts if not only or p["slug"] in only]
    (SRC / "posts.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in results:
        print(f"{r['slug']:40} {r['words']:5} kelime  ~{r['minutes']} dk  SSS:{r['faqs']}  TOC:{r['toc']}")


if __name__ == "__main__":
    main()
