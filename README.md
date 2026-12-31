# Meridian Hotel Linen — site backup

Wholesale hotel linen independent site: https://meridianlinens.com

- **Production source of truth:** live Cloudflare Worker deployment from the static build. This GitHub repo is an offline backup only.
- Static multi-page site: home, collections, bespoke, trade, builder, quote, journal, hotels, bandb, apartments, gallery, plus 5 sourcing guides.
- `assets/` images are mirrored from production; if any image is missing here, refer to the live site.
- Catalog rules (locked): MOQ 100 pieces per item; 30% deposit / 70% balance before container loading; prices on request / per quote; unverified specs, certifications and lead times are not published.
- SEO automation: local gate-checked drafts flow to static pages, sitemap, then deploy.
