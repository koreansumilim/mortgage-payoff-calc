/* ==========================================================================
   PayoffNote — US Mortgage Payoff & Extra Payment Savings Calculator
   --------------------------------------------------------------------------
   Edit this file to change the site URL or the recommended-product card.
   No build step: GitHub Pages serves these files as-is.

   1) siteUrl   — canonical · og:url · og:image · share links
   2) promoCard — own-product card at the bottom (English tool: own product only)
      · No marketplace banner and no third-party affiliate links on this page.
   3) Loan math conventions live in app.js POLICY (standard monthly amortization,
      biweekly = half the monthly P&I × 26 payments/year, escrow kept separate).
   ========================================================================== */
window.PAYOFF_NOTE_CONFIG = {
  siteName: 'PayoffNote — Mortgage Payoff & Extra Payment Calculator',
  publisherName: 'PayoffNote',
  siteUrl: 'https://koreansumilim.github.io/mortgage-payoff-calc/',
  updated: '2026-12-24',

  /* Recommended-product card — own product only, rendered at the bottom. */
  promoCard: {
    enabled: true,
    kicker: '💡 A small note on side income',
    title: 'Paying off the mortgage faster starts with one extra payment — a side store can be the next one',
    description: 'ShopWidget Pack — 5 plug-and-play storefront widgets (countdown bar, free-shipping bar, sales toast, sticky mobile CTA, review slider) you can drop into any small store in minutes. $12 one-time, no subscription.',
    bullets: ['5 copy-paste widgets', 'Works with any store', 'One-time $12'],
    ctaLabel: 'See ShopWidget Pack ($12)',
    url: 'https://standby76.gumroad.com/l/shop-widgets-pack',
    note: 'One-time payment · Instant download · Made by Seoul Local Lab',
    rel: 'noopener sponsored'
  },

  /* Optional secondary cross-link card (kept disabled by default). */
  crossLink: {
    enabled: false,
    label: 'SellerStack Lab — compare seller AI & SaaS tools (free)',
    url: 'https://koreansumilim.github.io/seller-tool-hub/'
  }
};
