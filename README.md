# CashForPhones.us

Single-page site for Cash for Phones Louisiana, served by GitHub Pages at https://cashforphones.us.

- `index.html` holds the whole site. Pricing rules (margin and fallbacks) sit in the config block at the top of the script. We do not buy blacklisted, lost, or stolen phones.
- `prices.js` holds the buyer prices. It's generated, so don't edit it by hand.

## Weekly price update

The scripts that read the buyer sheets are kept out of this public repo, along with the buyer names and the record of who set each price. From that private folder:

1. Build `prices.js` and run the audit (steps are in its README).
2. Here, run `node tools/build_offers.js` to rebuild `offers/index.html` and `offers.txt`, the offer sheet the GoHighLevel chat bot reads.
3. Commit and push. GitHub Pages redeploys in about a minute.

Never name a buyer in this repo. `prices.js` still holds the price numbers, because the page needs them to work out a quote.

Offer = the safe buyer price for the grade the answers map to, minus cracked-back and battery deductions, minus our margin (25% of the buyer price for that phone, at least $50), rounded down to $5. Aftermarket screens quote at Grade D. A phone that isn't paid off gets the carrier-locked price: no buyer whose prices we use has a paid-off rule. The cash side doesn't ask which carrier, so carrier-locked offers use the best price a buyer pays for that phone locked to AT&T. Account-locked / iCloud / MDM / Knox phones are priced from the parts tabs of buyers that accept them, with the same 25% margin and $50 floor; anything under $10 becomes a text offer. Those phones must be Clean status, not Lost or Stolen, restored to the Hello screen, with proof of purchase and ID. Blacklisted, lost, or stolen phones get no offer. The chat bot offer sheet opens at that price and can go up to a 20% margin (at least $50).

## Cash now and Max

After the quote, sellers see two prices: Max (a brokered sale to a buyer in our network) and Cash now (Baton Rouge meetup only while Max is on). The rules are in `MAX` at the top of the script in `index.html`.

The seller ships the box straight to the buyer. The emailed instructions are the "deal kit"; "box" always means what the seller ships.

**The price.** Max runs on `MAX.plan = "free"`: the $49.99 membership fee is waived until January 1, and we keep 4% when the phone sells. `MEMBER` holds the price and the moment the waiver ends. New Max quotes stop at that moment, so the date sellers see is real. To keep going after it, set `plan` to `"paid"`, add the payment link, check the paid copy's success fee (it still says 3%), and turn off free membership in the owner's Settings. Sellers already in a deal can still log in and send tracking (`DEALS_ON`). In the HTML, `data-in="paid"` and `data-in="free"` mark copy that belongs to one version, and `.mem-offer` is filled with the one line that says what joining costs. `onDone({ locked: true })` from the account step means no payment is due.

**Where Max records go.** `MAX.webhook` is the `cfp-max` function in Supabase. The signature waits for it to answer, and the seller can send it again if it fails. No emails go out, so the seller sees and saves the whole deal kit on screen. By hand, for each signed deal: text the seller OK to ship, the street address and the signed invoice.

**Seller accounts** plug in at `accountStep()`, which runs when a seller locks in their match on either plan. `ACCOUNT_JS` turns the step on; leave it empty to skip it. That file provides `CFPAccount.mount(box, {name, email, ref, plan, phones, net, preview, onDone})` and `CFPAccount.mark(ref, status, extra)`.

Every Max seller is saved with `max_version` and `max_steps`, the list of steps they reached with times. Compare: saw the match (`max-saw-match`), said yes (`max-unlock-clicked`), paid (count it in Stripe; `max-paid` only means the browser came back from Stripe), signed (`max-signed`). Someone who sees both versions keeps the last one, so check `progress_at` too. The two steps below describe the paid version.

Max has two separate parts. **Step 1:** the seller pays the membership. It covers the search and locks in the match and price. We never say who the buyer is, before or after payment. **Step 2:** if they go ahead, we broker the sale for 3%. Keep the fee out of any copy about whether the sale goes through.
The Max steps: phone details, matching, exact quote, pay to lock in the match, the match and "Go ahead?", fact sheet, broker agreement, deal kit. Never put a real buyer name or address in this repo, because anyone can read the page's code.

- **Prices** come from `PRICES.network` in `prices.js`: one table per approved buyer, exactly as that buyer lists it, with no name. One order goes to one buyer, the one that leaves the seller the most after our 3%, counting that buyer's shipping credit. Approve buyers in `MAX_NETWORK` in the private price tools.
- **Sale math** is the same three lines everywhere (`saleMath()`): buyer's price, less our 3% success fee, you get. Shipping is never estimated or subtracted. The seller picks standard or overnight and pays for it.
- **Membership** (search and lock-in, not the sale; no refunds): one price per person, however many phones. It is always shown apart from the sale math.
- **Tracking number.** The deal kit links to a small form (`#track=`, sent as `tracking_url`). It posts `step:max-tracking` with `ref`, `tracking_carrier`, `tracking_number`, `tracking_link` and `tracking_at`. Without a tracking number the box isn't part of the deal. The link carries no price, because anyone could edit it: GoHighLevel writes the message to the buyer from `buyer_lines` and `buyer_price`, saved at signing. The rest of the seller's updates are sent by hand from GoHighLevel.
- **Payment links**: `MAX.payUrls` needs one Stripe Payment Link for each membership price: `{sale: "3.99 link", regular: "4.99 link"}`.
- **Switch**: Max is hidden until `MAX.webhook` is set, and for the paid version the link for today's price too. Use a webhook that is only for Max, because the normal one texts the cash-offer link. Preview it with `?preview=max` on a local copy, which sends no leads and no pixel events. The live domain ignores it, and ignores `#go`, `#invoice` and `#track` links while Max is off.
- **What it sends**: `step:max-checkout` just before Stripe opens, `step:max-fact-sheet` when they confirm the fact sheet (email them `fact_sheet`), then `step:max-signed`. All carry the same `ref`, the VIP seller code, which is also Stripe's `client_reference_id`. After Stripe confirms payment for that `ref` and the amount matches `match_fee`, email `match_text` and `go_ahead_url`. The site can't check a payment itself, so `go_ahead_url` is what opens step 2. Set each payment link to send people to `https://cashforphones.us/?paid={CHECKOUT_SESSION_ID}` after they pay, and the same tab carries on without the email. That address is not proof of payment. Email `deal_kit_text` and the shipping address only when that `ref` is both paid and signed (signed is enough on the free plan).
- **Never put a buyer's name or address in this repo.** The shipping address goes only in the deal kit email, under our company name, without naming the buyer.
- **Deadline.** `deadline()` says "Ship overnight today" only when an overnight box can still arrive by Thursday (Tuesday, or Wednesday before noon).
- When the fact sheet or agreement wording changes, change `MAX.sheet`, `MAX.terms` or `MAX.feeTerms` (the checkbox before payment) too, because the version is saved with each signature. There are no refunds after the reveal, by Hen's decision.
- **Matching screen.** `stageMatch()` paces the checks the site really makes and shows each real result. Don't add buyer counts, "searching nationwide" or fake countdowns.
- **Search panel.** `stageMatch()` only paces checks the site really makes, and the price counts to real numbers. Don't add lines about contacting servers or buyers. With reduced motion, all results show at once.
- **10-minute hold.** The clock starts when the match finishes and survives a reload. At zero, payment locks until the match runs again on a freshly loaded `prices.js`. The checkout post carries `quote_held_from` and `quote_held_until`. It can't stop someone finishing on Stripe's page after the 10 minutes.
- **Saving sellers.** The cash lock-in posts to `LEAD_WEBHOOK`. Max asks for contact details before the exact quote and posts to `MAX.webhook` with the tag `step:max-lead` and `progress` (`max-quoted`, `max-needs-buyer-answer`, `max-no-match`, `max-unlock-clicked`, `max-go-ahead`), plus `max-checkout`, `max-fact-sheet` and `max-signed`. `phoneFields()` uses the names of the contact fields in GoHighLevel, and `quote_summary` holds everything in one field. GoHighLevel drops any field its workflow doesn't map.
- **Not stolen or blacklisted.** Sellers must tick `promise()` at the cash lock-in and before paying for Max. It posts as `not_stolen_promise`, `_at`, `_text` and `_imeis` (cash has no IMEI yet; it comes in by the text link). Max doesn't check for blacklisting (Hen's decision): the risk is the seller's, and the wording says so.
- **Newsletter.** Optional and never pre-ticked, on both paths. Sends `newsletter: yes`, the wording and the time; the stand-alone form uses `step:newsletter`. Every email needs an unsubscribe link and our mailing address. It isn't consent to marketing texts.
- **Match first, charge second.** `noMatchYet()` turns payment off when the buyer prices something case by case, or when `prices.js` is older than the last Friday. So Max stops taking orders every Friday until the new buyer list is loaded.
- The signed order also carries `invoice_url`, a link that opens the printable invoice. The site never signs it: someone at the company signs it when they text the seller OK to ship. The order data in this link and in `go_ahead_url` is after the `#`, so it isn't sent to the web host, and the page clears it from the address bar before analytics load. Anyone with the link can read it.
- Max takes phones that aren't paid off, priced as carrier locked, and the fact sheet tells the buyer a balance is owed. It is not offered on account-locked or unverified-storage phones, and shows only when it leaves the seller at least `MAX.minExtra` ahead of cash.
- **Flow with Max on.** Sellers answer what they want ("Skip the rest" sits under each question), then choose Max or cash on step 14 before any price shows. Cash shows the cash offer, then "up to" Max. Max asks whatever was skipped, then the exact details. "Up to" is always a real listed price, with its best-case answers written under it.

- `TEXT_TO` is the number that leads text. `LEAD_WEBHOOK` can be set to a GoHighLevel inbound webhook URL. `META_PIXEL_ID` is the Meta Pixel on `index.html` and `book/index.html`.
- `CNAME` sets the custom domain.

## Member accounts

To lock in a Max deal, a seller becomes a member: they set a password and can log in at `/account/` to see where the deal stands. The owner logs in at the same address and gets a page to change each deal's steps.

- `account/account.js` draws the "Become a member" step (`CFPAccount.mount`) and talks to Supabase. `account/index.html` is the login, the status page and the owner's page. Preview with `?demo=login`, `?demo=new`, `?demo=seller` or `?demo=owner` on a local copy; the live site ignores it.
- **Joining without a quote.** `/join/` explains the membership and lets anyone join with a name, email, mobile number and password. They show up in the People tab as "Joined, no quote yet". The page closes at `JOIN.freeTo` in `join/index.html`, which must match `MEMBER.saleTo` in `index.html`. Its form saves nothing on a local copy or preview. A member who is logged in locks in later deals with that same account.
- `supabase/` holds the database setup and the sign-up function. All names start with `cfp_` because the Supabase project is shared.
- **Who sees what.** Row level security lets a seller read only their own rows. Nobody writes to a table directly. A seller's browser can only report "signed" and "shipped"; every other step is set by an owner. Owners are the logins listed in `cfp_owners`, added by hand.
- **What is saved:** name, email, mobile number, model, short description, what the seller gets, and tracking. The member tables never hold an IMEI or payout details. Those are only in `cfp_max_posts` (below).
- **Membership fee.** Paid once per seller, before their first deal locks. `cfp_settings` decides it: `fee_waived` makes joining free, `fee_cents` is the least that counts as paid. Change both there and the price shown in `index.html` together. The seller joins first, then pays on Stripe with the deal code as `client_reference_id`. Stripe tells the `cfp-stripe` function, which marks them paid and locks their waiting deals. It needs the secrets `STRIPE_WEBHOOK_SECRET` and a Stripe webhook for `checkout.session.completed` and `checkout.session.async_payment_succeeded`. An owner can also mark a membership paid by hand.
- The price comes from the seller's browser, so check it against GoHighLevel before paying anyone.
- We don't email a confirmation, so an email isn't proven. A deal belongs to the login that made it, never to whoever types the same email.
- **Forgot password:** the owner makes a one-time link on the owner's page and texts it to the number on the account.
- **Max intake.** `cfp-max` saves every post the Max steps send into `cfp_max_posts`, which only an owner can read (People tab). Set the secret `GHL_MAX_WEBHOOK` to send a copy to GoHighLevel. A new `progress` value must be added to `STEPS` in that function and `GOT_TO` in `account/index.html`.
- **Shipping address.** The owner types it under Settings. `CFPAccount.shipTo(ref)` returns it only to a member whose deal is locked and signed. Never put it in this repo, and never include the buyer's name.
- **Holiday special.** Write "Holiday special: $0 membership fee until January 1". The $49.99 only shows crossed out beside $0. Never write "Join free". Whoever joins while `fee_waived` is on stays a member after the fee starts.
- Don't add the Meta Pixel or other tracking to `/account/`.
