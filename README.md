# PayoffNote — US Mortgage Payoff & Extra Payment Savings Calculator

Free web tool. GitHub Pages `koreansumilim/mortgage-payoff-calc` → https://koreansumilim.github.io/mortgage-payoff-calc/

## What it does

- Standard US fixed-rate monthly amortization: `M = P × r ÷ (1 − (1 + r)^−n)`
- Extra monthly payment, annual lump sum (chosen month), one-time lump sum (chosen payment #)
- Biweekly option: half the monthly P&I every two weeks (26 payments/year = one extra monthly payment)
- Outputs: new payoff date, months/years saved, interest saved, baseline vs accelerated total interest, total paid
- Year-by-year balance ledger (baseline balance vs PayoffNote balance vs principal ahead)
- Escrow (property tax + homeowners insurance) calculated separately as monthly escrow and total monthly payment

## Files

- `index.html` — editorial ledger 2-column layout; butter yellow · sage green · warm sand pastel; serif display headings + sans tabular-nums figures. `google-site-verification`, OG/Twitter, JSON-LD FAQPage 10 + WebApplication.
- `styles.css`
- `app.js` — `window.PayoffNote` (`calcMortgage`, `POLICY`).
- `config.js` — `window.PAYOFF_NOTE_CONFIG`. `promoCard` = own product ShopWidget Pack ($12, `https://standby76.gumroad.com/l/shop-widgets-pack`). No Coupang banner; no third-party affiliate links.
- `tests/verify.py` — local Playwright verification (76 checks) → `tests/report.json`.
- `previews/` — og.png (1200×630) and screenshots.
- `robots.txt`, `sitemap.xml` (lastmod 2026-12-24), `.nojekyll`.

## Disclaimer

Estimate only — not financial, tax or legal advice. Confirm payoff figures and extra-payment rules with the lender/servicer.

## Verify

```bash
python3 tests/verify.py   # 76/76
```
