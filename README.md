# CashForPhones.us

Single-page site for Cash for Phones Louisiana, served by GitHub Pages at https://cashforphones.us.

- `index.html` holds the whole site. Pricing rules (margin and financed handling) sit in the config block at the top of the script. We do not buy blacklisted, lost, or stolen phones.
- `prices.js` holds the buyer prices. It's generated, so don't edit it by hand.

## Weekly price update

The scripts that read the buyer sheets are kept out of this public repo, along with the buyer names and the record of who set each price. From that private folder:

1. Build `prices.js` and run the audit (steps are in its README).
2. Here, run `node tools/build_offers.js` to rebuild `offers/index.html` and `offers.txt`, the offer sheet the GoHighLevel chat bot reads.
3. Commit and push. GitHub Pages redeploys in about a minute.

Never name a buyer in this repo. `prices.js` still holds the price numbers, because the page needs them to work out a quote.

Offer = the safe buyer price for the grade the answers map to, minus cracked-back and battery deductions, minus our margin (30% of the buyer price for that phone, at least $50), rounded down to $5. Aftermarket screens quote at Grade D. Account-locked / iCloud / MDM / Knox phones are priced from the parts tabs of buyers that accept them, with the same 30% margin and $50 floor; anything under $10 becomes a text offer. Those phones must be Clean status, not Lost or Stolen, restored to the Hello screen, with proof of purchase and ID. Blacklisted, lost, or stolen phones get no offer. The chat bot offer sheet opens at that price and can go up to a 20% margin (at least $50).

## Cash now and Max offer

After the quote, sellers can see two prices: Cash now (the offer above) and Max offer (the full buyer price from `prices.js` with no margin). Sellers pay $4.99 to get their Max details by email, and we keep 3% of the sale. The rules are in `MAX` at the top of the script in `index.html`.

- Max is hidden until both `MAX.payUrl` (Stripe Payment Link) and `MAX.webhook` (a GoHighLevel webhook used only for Max) are set. Use a separate webhook, because the normal one texts the cash-offer verification link. Preview it with `?preview=max`, which sends no leads and no pixel events.
- The page sends the lead as unpaid with a `ref`, then opens Stripe with the same value as `client_reference_id`. Only email the buyer details after Stripe confirms payment for that `ref`.
- Never put a buyer's name or address in `index.html`. Those belong in the paid email.
- Max is the lead offer and is open to the whole US. Cash now is a Baton Rouge meetup only while Max is on.
- Max is not offered on financed, account-locked or unverified-storage phones. It shows only when the seller ends up at least `MAX.minExtra` ahead of cash after the $4.99 and typical shipping (`MAX.ship`).

- We handle every Max sale. The phone ships c/o Cash for Phones Louisiana with our order number (`ref`), the buyer pays us and we pay the seller less 3%. There is no sell-direct option.
- "Become a phone buyer" has its own switch, `BIZ_LIVE`, and is off even when Max is on. Leave it off until the legal steps are done. It is an interest form. It posts to `MAX.webhook` with the tag `interest:become-a-buyer`.

- `TEXT_TO` is the number that leads text. `LEAD_WEBHOOK` can be set to a GoHighLevel inbound webhook URL. `META_PIXEL_ID` is the Meta Pixel on `index.html` and `book/index.html`.
- `CNAME` sets the custom domain.
