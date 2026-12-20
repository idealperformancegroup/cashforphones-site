# CashForPhones.us

Single-page site for Cash for Phones Louisiana, served by GitHub Pages at https://cashforphones.us.

- `index.html` holds the whole site. Pricing rules (margin, financed and blacklist handling) sit in the config block at the top of the script.
- `prices.js` holds the buyer prices. It's generated, so don't edit it by hand.

## Weekly price update

1. Download the five buyer workbooks as `.xlsx` (Device Buyers, BestDealPhones, Mercury, KNO3, Cash for iPhones GR).
2. `python3 tools/build_prices.py --db device-buyers.xlsx --bdp bestdealphones.xlsx --mercury mercury.xlsx --kno3 kno3.xlsx --cfgr cashforiphonesgr.xlsx prices.js`
3. `node tools/audit.js`, then `node tools/build_offers.js` to rebuild `offers/index.html` and `offers.txt`, the offer sheet the GoHighLevel chat bot reads (open > counter > max per condition, no buyer prices).
4. Commit and push. GitHub Pages redeploys in about a minute.

`tools/parse_buyers.py` reads each workbook. Device Buyers is the proven buyer. An unproven price can raise a quote only when it is close to Device Buyers or confirmed by another buyer. Cash for iPhones GR is ingested and then ignored wherever the sheet is stale. `$0`, ASK, SOON and blank cells are not buy prices. Carrier-locked iPhone 17 quotes use the AT&T price when Device Buyers pays `$0` for AT&T, because the site does not ask which carrier.

Offer = the safe buyer price for the grade the answers map to, minus cracked-back and battery deductions, minus our margin (30% of the buyer price for that phone, at least $50), rounded down to $5. Aftermarket screens quote at Grade D. The chat bot offer sheet opens at that price and can go up to a 20% margin (at least $50). `tools/price_provenance.json` records which buyer set each price.
- `TEXT_TO` is the number that leads text. `LEAD_WEBHOOK` can be set to a GoHighLevel inbound webhook URL.
- `CNAME` sets the custom domain.
