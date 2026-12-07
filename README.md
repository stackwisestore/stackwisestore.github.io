# ستاك ويز - static shop

The Stackwise shop as a plain static site, published with GitHub Pages.

Live: https://stackwise-eg.github.io/stackwisestore/

## How the catalogue stays current

`build_site.py` reads the published catalogue from https://stackwisestore.blogspot.com/
(the product list is embedded there as JSON) and regenerates `index.html` and `returns.html`.
Product cards link to the Dukan product page, where the order completes with cash on delivery.

Refresh it one of two ways:

1. In GitHub: Actions -> "Refresh catalogue" -> Run workflow. It also runs daily at 03:17 UTC,
   and commits only when the catalogue actually changed.
2. Locally:

       python3 build_site.py
       git add -A && git commit -m "Refresh catalogue" && git push

Files: `index.html` (shop), `returns.html` (exchange and returns policy), `build_site.py` (builder).
