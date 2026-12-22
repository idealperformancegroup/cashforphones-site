# CashForPhones.us

Single-page site for Cash for Phones Louisiana, served by GitHub Pages at https://cashforphones.us.

- `index.html` holds the whole site. Pricing rules (margin and financed handling) sit in the config block at the top of the script. We do not buy blacklisted, lost, or stolen phones.
- `prices.js` holds the buyer prices. It's generated, so don't edit it by hand.

## Weekly price update

1. Download the five buyer workbooks as `.xlsx` (Device Buyers, BestDealPhones, Mercury, KNO3, Cash for iPhones GR).
2. `python3 tools/build_prices.py --db device-buyers.xlsx --bdp bestdealphones.xlsx --mercury mercury.xlsx --kno3 kno3.xlsx --cfgr cashforiphonesgr.xlsx prices.js`
3. `node tools/audit.js`, then `node tools/build_offers.js` to rebuild `offers/index.html` and `offers.txt`, the offer sheet the GoHighLevel chat bot reads (open > counter > max per condition, no buyer prices).
4. Commit and push. GitHub Pages redeploys in about a minute.

`tools/parse_buyers.py` reads each workbook. Device Buyers is the proven buyer. Buyers are compared on net payout: BestDealPhones is reduced by the 2.9% PayPal fee before a winner is chosen. An unproven price can raise a quote only when it is close to Device Buyers or confirmed by another buyer. Cash for iPhones GR is ingested and then ignored wherever the sheet is stale. `$0`, ASK, SOON and blank cells are not buy prices. General Carrier Locked uses only buyers that accept AT&T, T-Mobile and Verizon locked phones: KNO3 `NO ATT` rows and Mercury T-Mobile-only rows are excluded. Carrier-locked iPhone 17 quotes use the AT&T price when Device Buyers pays `$0` for AT&T, because the site does not ask which carrier. `build_prices.py` also writes a `prices.js?v=` cache-buster into `index.html`.

Offer = the safe buyer price for the grade the answers map to, minus cracked-back and battery deductions, minus our margin (30% of the buyer price for that phone, at least $50), rounded down to $5. Aftermarket screens quote at Grade D. Account-locked / iCloud / MDM / Knox phones are priced from the parts tabs of buyers that accept them, with the same 30% margin and $50 floor; anything under $10 becomes a text offer. Those phones must be Clean status, not Lost or Stolen, restored to the Hello screen, with proof of purchase and ID. Blacklisted, lost, or stolen phones get no offer. The chat bot offer sheet opens at that price and can go up to a 20% margin (at least $50). `tools/price_provenance.json` records which buyer set each price.

## Cash now and Max offer

After the quote, sellers can see two prices: Cash now (the offer above) and Max offer (the full buyer price from `prices.js` with no margin). Sellers pay $4.99 to get the buyer details by email. If we handle the sale we also keep 3%. The rules are in `MAX` at the top of the script in `index.html`.

- Max is hidden until both `MAX.payUrl` (Stripe Payment Link) and `MAX.webhook` (a GoHighLevel webhook used only for Max) are set. Use a separate webhook, because the normal one texts the cash-offer verification link. Preview it with `?preview=max`, which sends no leads and no pixel events.
- The page sends the lead as unpaid with a `ref`, then opens Stripe with the same value as `client_reference_id`. Only email the buyer details after Stripe confirms payment for that `ref`.
- Never put a buyer's name or address in `index.html`. Those belong in the paid email.
- Max is not offered on financed, account-locked or unverified-storage phones, or under `MAX.minPrice`.

- `TEXT_TO` is the number that leads text. `LEAD_WEBHOOK` can be set to a GoHighLevel inbound webhook URL. `META_PIXEL_ID` is the Meta Pixel on `index.html` and `book/index.html`.
- `CNAME` sets the custom domain.
