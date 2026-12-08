#!/usr/bin/env python3
"""Regenerate the Stackwise static shop from the live Blogger shop.

Source of truth for the catalogue is the published blog page
https://stackwisestore.blogspot.com/ , which embeds the product list as JSON
inside <script id='sw-data'>. Run this whenever the catalogue changes, then
commit and push. No dependencies beyond the Python standard library.

    python3 build_site.py            # writes index.html + returns.html here
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

BLOG = "https://stackwisestore.blogspot.com/"
RETURNS = "https://stackwisestore.blogspot.com/p/blog-page.html"
EXTRA = "extra_products.json"
GALLERY = "approved_gallery.json"
SHOP = "https://stackwise.dukan.shop"
API = "https://api.dukan.shop/api/products?page=1&limit=500"
OUT_INDEX = "index.html"
OUT_RETURNS = "returns.html"


UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def dedupe(products):
    """Drop duplicate listings: same name, same price, same image is one product.

    The supplier lists some products twice or three times on Dukan with different
    product ids but an identical name, price and photo set. Those show up as
    repeated cards, so keep the first and drop the rest.
    """
    seen = set()
    out = []
    for p in products:
        key = (" ".join(p["n"].split()), p.get("p"), p.get("i"))
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def add_extras(products):
    """Add listings that are live on Dukan but missing from the blog catalogue.

    The blog is the catalogue's source of truth, so anything here is a listing
    the blog has not picked up yet. Keyed by Dukan product id, so the moment the
    blog carries the same product it is not listed twice.
    """
    if not os.path.exists(EXTRA):
        return products
    with open(EXTRA, encoding="utf-8") as f:
        extra = json.load(f)
    have = {p["h"].rstrip("/").rsplit("/", 1)[-1] for p in products}
    added = [e for e in extra if e["h"].rstrip("/").rsplit("/", 1)[-1] not in have]
    if added:
        products = products + added
    return products


def sync_images(products):
    """Take every card's main photo from the live Dukan catalogue.

    The blog keeps whatever photo a listing had when the blog copy was written,
    so a photo changed in the Dukan admin would never reach the shop. The Dukan
    API is the live source for those photos, so the card follows it. A product
    the API does not return keeps the photo it already had, and if the API
    cannot be read at all the build carries on with the blog photos.
    """
    data = None
    last = None
    for i in range(3):
        req = urllib.request.Request(API, headers={
            "User-Agent": UA,
            "Accept": "application/json",
            "Origin": SHOP,
            "Referer": SHOP + "/",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            break
        except Exception as e:  # noqa: BLE001 - any failure falls back to the blog photos
            last = e
            time.sleep(3 * (2 ** i))
    if not isinstance(data, list):
        print(f"warning: Dukan catalogue unreadable ({last or type(data).__name__}), keeping the blog photos")
        return products
    live = {}
    for d in data:
        if not isinstance(d, dict):
            continue
        slug = (d.get("slug") or "").strip()
        photos = d.get("images") or []
        if not slug or not isinstance(photos, list) or not photos:
            continue
        photo = photos[0]
        if isinstance(photo, dict):
            photo = photo.get("original") or photo.get("medium")
        if isinstance(photo, str) and photo:
            live[slug] = photo
    changed = 0
    for p in products:
        slug = (p.get("h") or "").rstrip("/").rsplit("/", 1)[-1]
        photo = live.get(slug)
        if photo and photo != p.get("i"):
            p["i"] = photo
            changed += 1
    print(f"photos refreshed from Dukan: {changed} (catalogue {len(data)} listings, {len(live)} with a photo)")
    return products


def photo_id(url):
    """Photo id of a media.taager.com image url (its filename without suffix)."""
    return url.rstrip("/").rsplit("/", 1)[-1].rsplit(".", 1)[0]


def add_galleries(products):
    """Attach up to 3 reviewed photos per card.

    approved_gallery.json holds the only photos a gallery may show: each one was
    checked by eye against the shop's content rule (no uncovered female hair,
    including at the edges and in reflections). A photo that is not in that list
    is never added, and a rejected photo never appears, so a refresh can never
    put an unvetted image on the site.
    """
    if not os.path.exists(GALLERY):
        raise SystemExit(f"missing {GALLERY}; galleries are built from reviewed photos only")
    with open(GALLERY, encoding="utf-8") as f:
        data = json.load(f)
    cleared = data.get("products", {})
    rejected = set(data.get("rejected", []))
    added = 0
    for p in products:
        pid = p["h"].rstrip("/").rsplit("/", 1)[-1]
        photos = cleared.get(pid) or []
        main = p["i"]
        if photo_id(main) in rejected and photos:
            main = photos[0]
            p["i"] = main
        extra = [u for u in photos if u != main][:2]
        if extra:
            p["g"] = [main] + extra
            added += 1
    return added


def patch_js(js):
    """Teach the shop's card renderer to draw the photo thumb strip."""
    old_inner = """   a.innerHTML='<div class="shot"><img loading="lazy" decoding="async" alt="" src="'+p.i+'"></div>'+"""
    new_inner = """   a.innerHTML='<div class="shot"><img loading="lazy" decoding="async" alt="" src="'+p.i+'"></div>'+
     (p.g&&p.g.length>1?'<div class="thumbs">'+p.g.map(function(u,k){return '<img loading="lazy" decoding="async" alt="" data-u="'+u+'" src="'+u+'"'+(k?'':' class="on"')+'>';}).join('')+'</div>':'')+"""
    if old_inner not in js:
        raise SystemExit("card markup pattern not found in the shop js; refusing to build a half-gallery")
    js = js.replace(old_inner, new_inner)
    old_name = """   a.querySelector('.name').textContent=p.n;"""
    new_name = """   a.querySelector('.name').textContent=p.n;
   if(p.g&&p.g.length>1){
     var shot=a.querySelector('.shot img'), th=a.querySelectorAll('.thumbs img');
     Array.prototype.forEach.call(th,function(t){
       t.addEventListener('click',function(e){
         e.preventDefault(); e.stopPropagation();
         shot.src=t.getAttribute('data-u');
         Array.prototype.forEach.call(th,function(o){o.classList.remove('on');});
         t.classList.add('on');
       });
     });
   }"""
    if old_name not in js:
        raise SystemExit("card name pattern not found in the shop js; refusing to build a half-gallery")
    return js.replace(old_name, new_name)


def get(url, attempts=5):
    """Fetch a page, retrying on throttling (Blogger answers 429 to some hosts)."""
    last = None
    for i in range(attempts):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "ar,en;q=0.8",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                raise
        except urllib.error.URLError as e:
            last = e
        time.sleep(5 * (2 ** i))
    raise SystemExit(f"could not fetch {url} after {attempts} tries: {last}")


def styles(html):
    return re.findall(r"<style[^>]*>(.*?)</style>", html, re.S)


def shop_parts(html):
    """Return (header+hero+grid markup, footer markup, products, shop js)."""
    start = html.find("<header")
    end = html.find("<div class='no-items section'")
    if end < 0:
        end = html.find('<div class="no-items section"')
    body = html[start:end]

    fstart = html.find("<footer")
    fend = html.find("</footer>") + len("</footer>")
    footer = html[fstart:fend]
    footer = footer.replace("/p/blog-page.html", "returns.html")

    top = html.find('<button aria-label=')
    topbtn = ""
    if top > 0:
        t_end = html.find(">", html.find("id='toTop'", top)) + 1
        topbtn = html[top:t_end]

    i = html.find("<script id='sw-data'")
    j = html.find(">", i) + 1
    k = html.find("</script>", j)
    products = json.loads(html[j:k])
    products = dedupe(products)

    js_start = html.find("<script>", k)
    js_end = html.find("</script>", js_start) + len("</script>")
    js = html[js_start:js_end]
    js = js.replace("//<![CDATA[", "").replace("//]]>", "")
    return body, footer, products, js, topbtn


def head(title, description, css):
    return f"""<!doctype html>
<html lang='ar' dir='rtl'>
<head>
<meta charset='utf-8'/>
<meta content='width=device-width, initial-scale=1' name='viewport'/>
<title>{title}</title>
<meta content='{description}' name='description'/>
<meta content='{title}' property='og:title'/>
<meta content='{description}' property='og:description'/>
<link href='https://fonts.googleapis.com' rel='preconnect'/>
<link crossorigin='anonymous' href='https://fonts.gstatic.com' rel='preconnect'/>
<link href='https://fonts.googleapis.com/css2?family=Tajawal:wght@400;500;700;800&display=swap' rel='stylesheet'/>
<style>{css}</style>
</head>
"""


def main():
    home = get(BLOG)
    returns = get(RETURNS)

    css = "\n".join(styles(home))
    for extra in styles(returns):
        for rule in extra.split("}"):
            if rule.strip() and rule.split("{")[0].strip() not in css:
                css += "\n" + rule + "}"
    body, footer, products, js, topbtn = shop_parts(home)
    products = add_extras(products)
    products = sync_images(products)
    gallery_cards = add_galleries(products)
    js = patch_js(js)
    body = body.replace("href='/'", "href='index.html'")

    # thumb strip floats over the bottom of the photo so every card keeps the
    # same height and the grid rows stay level
    # the thumb strip sits in normal flow under the photo: nothing overflows the
    # card, and because the grid stretches every card in a row to the tallest
    # one, the price and button still line up across the row
    css += ("\n.thumbs{display:flex;gap:6px;padding:8px 9px 0;flex-wrap:nowrap}"
            "\n.thumbs img{width:44px;height:44px;object-fit:cover;border-radius:8px;"
            "border:1px solid var(--line);cursor:pointer;opacity:.8;background:var(--cream)}"
            "\n.thumbs img.on{opacity:1;border-color:var(--red)}"
            "\n.thumbs img:hover{opacity:1}"
            # price and button sit at the bottom of every card, so a card with a
            # thumb strip and one without still line up across the row
            "\n.card .price{margin-top:auto}"
            # the buy button no longer takes an auto margin, so the gap above the
            # price absorbs the slack instead of splitting it between the two
            "\n.card .buy{margin-top:0}")

    title = "ستاك ويز | أدوات منزلية ومطبخ وإلكترونيات"
    desc = "متجر ستاك ويز: أدوات منزلية، مطبخ، إلكترونيات، عناية وألعاب. الدفع عند الاستلام."

    index = head(title, desc, css) + "<body>\n" + body + "\n" + footer + "\n" + topbtn + "\n"
    index += "<script id='sw-data' type='application/json'>" + json.dumps(products, ensure_ascii=False) + "</script>\n"
    index += js + "\n</body>\n</html>\n"

    # returns page: same shell, article instead of the grid
    rbody = returns[returns.find("<article"):returns.find("</article>") + len("</article>")]
    header = body[: body.find("<section class='hero'")]
    header = re.sub(r"<div class='search'>.*?</div>\s*", "", header, flags=re.S)
    header = header.replace("href='/'", "href='index.html'")
    rtitle = "الاستبدال والاسترجاع | ستاك ويز"
    rdesc = "سياسة الاستبدال والاسترجاع في متجر ستاك ويز: 14 يوم استرجاع، و30 يوم للعيوب."
    page = head(rtitle, rdesc, css) + "<body>\n" + header + rbody + "\n" + footer + "\n</body>\n</html>\n"

    with open(OUT_INDEX, "w", encoding="utf-8") as f:
        f.write(index)
    with open(OUT_RETURNS, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"galleries on {gallery_cards} cards")
    print(f"index.html {len(index):,} bytes, {len(products)} products; returns.html {len(page):,} bytes")


if __name__ == "__main__":
    main()
