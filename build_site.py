#!/usr/bin/env python3
"""Regenerate the Stackwise static shop from the live Blogger shop.

Source of truth for the catalogue is the published blog page
https://stackwisestore.blogspot.com/ , which embeds the product list as JSON
inside <script id='sw-data'>. Run this whenever the catalogue changes, then
commit and push. No dependencies beyond the Python standard library.

    python3 build_site.py            # writes index.html + returns.html here
"""
import json
import re
import time
import urllib.error
import urllib.request

BLOG = "https://stackwisestore.blogspot.com/"
RETURNS = "https://stackwisestore.blogspot.com/p/blog-page.html"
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
    body = body.replace("href='/'", "href='index.html'")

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
    print(f"index.html {len(index):,} bytes, {len(products)} products; returns.html {len(page):,} bytes")


if __name__ == "__main__":
    main()
