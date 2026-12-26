#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PayoffNote — US Mortgage Payoff & Extra Payment Savings Calculator
로컬 Playwright 전수 검증

실행 (프로젝트 루트 기준):
    python3 tests/verify.py
"""
import datetime
import json
import math
import os
import re
import socket
import subprocess
import sys
import time
from datetime import timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREVIEWS = os.path.join(ROOT, "previews")
REPORT_PATH = os.path.join(HERE, "report.json")
TODAY = "2026-12-24"
DEPLOY_URL = "https://koreansumilim.github.io/mortgage-payoff-calc/"
PROMO_URL = "https://standby76.gumroad.com/l/shop-widgets-pack"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

BUNDLED_LIBS = "/workspace/.local/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(BUNDLED_LIBS):
    cur = os.environ.get("LD_LIBRARY_PATH", "")
    if BUNDLED_LIBS not in cur:
        os.environ["LD_LIBRARY_PATH"] = BUNDLED_LIBS + (":" + cur if cur else "")

from playwright.sync_api import sync_playwright  # noqa: E402

KST = timezone(timedelta(hours=9))
results = []
metrics = {}


def check(cid, name, cond, detail=""):
    ok = bool(cond)
    results.append({"id": cid, "name": name, "ok": ok, "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {cid} — {name}" + (f" :: {detail}" if detail else ""))
    return ok


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close(); return port


def start_server():
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 10
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return proc, f"http://127.0.0.1:{port}"
        time.sleep(0.1)
    raise RuntimeError("server did not start")


class ConsoleTracker:
    def __init__(self, base_origin):
        self.base_origin = base_origin
        self.console_errors = []; self.page_errors = []; self.external_requests = []; self.failed_requests = []

    def attach(self, page, label=""):
        def on_console(msg):
            if msg.type == "error":
                self.console_errors.append(f"{label}: {msg.text}")

        def on_pageerror(err):
            self.page_errors.append(f"{label}: {err}")

        def on_request(req):
            url = req.url
            if url.startswith("data:") or url.startswith("blob:"):
                return
            if not url.startswith(self.base_origin):
                (self.external_requests.append(f"{label}: {url}") if ("goatcounter" not in url and "gc.zgo.at" not in url) else None)

        def on_failed(req):
            if req.url.startswith("data:"):
                return
            self.failed_requests.append(f"{label}: {req.url}")

        page.on("console", on_console); page.on("pageerror", on_pageerror)
        page.on("request", on_request); page.on("requestfailed", on_failed)


def overflow_info(page):
    return page.evaluate("""() => {
        const de = document.documentElement; const win = window.innerWidth; const offenders = [];
        document.querySelectorAll('body *').forEach(el => {
            if (el.closest('.skip-link')) return;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return;
            let anc = el.parentElement, inScroll = false;
            while (anc && anc !== document.body) {
                const acs = getComputedStyle(anc);
                if (/(auto|scroll|hidden)/.test(acs.overflowX)) { inScroll = true; break; }
                anc = anc.parentElement;
            }
            if (inScroll) return;
            const r = el.getBoundingClientRect();
            if (r.width > 0 && (r.right > win + 1 || r.left < -1)) {
                offenders.push({tag: el.tagName, cls: el.className && String(el.className).slice(0, 60), left: Math.round(r.left), right: Math.round(r.right)});
            }
        });
        return {docScrollWidth: de.scrollWidth, innerWidth: win, offenders: offenders.slice(0, 8)};
    }""")


def no_overflow(page, label):
    o = overflow_info(page)
    check("mobile.overflow." + label, f"모바일 390 가로 스크롤 없음 ({label})",
          o["docScrollWidth"] <= o["innerWidth"] + 1 and not o["offenders"], o)


# ---------------- Independent Python reference model ----------------
def js_round(x):
    return int(math.floor(x + 0.5))


def ref_payment(P, rate, years):
    r = rate / 1200.0
    n = int(round(years * 12))
    if r == 0:
        return P / n
    return P * r / (1 - (1 + r) ** -n)


def ref_sim_monthly(P, rate, years, M, extra=0.0, annual_lump=0.0, annual_month=1, once_lump=0.0, once_month=0, start_m=1):
    r = rate / 1200.0
    n = int(round(years * 12))
    bal = float(P); ti = 0.0; payoff = n; ye = []
    has_extra = extra > 0 or annual_lump > 0 or once_lump > 0
    maxm = max(n + 24, 840)
    for m in range(1, maxm + 1):
        if bal <= 0.005:
            break
        interest = bal * r
        pay = M + extra
        if annual_lump > 0:
            moy = ((start_m - 1 + (m - 1)) % 12) + 1
            if moy == annual_month:
                pay += annual_lump
        if once_lump > 0 and m == once_month:
            pay += once_lump
        due = bal + interest
        ti += interest
        if pay >= due - 0.005:
            bal = 0.0; payoff = m
        else:
            bal = due - pay
        if m % 12 == 0:
            ye.append(bal)
        if bal == 0:
            break
        if m >= n and not has_extra:
            payoff = n
            break
    return {"ti": ti, "payoff": payoff, "ye": ye}


def ref_sim_biweekly(P, rate, years, M, extra=0.0, annual_lump=0.0, annual_month=1, once_lump=0.0, once_month=0):
    rb = rate / 100.0 / 26
    biPay = M / 2
    ap = min(26, max(1, js_round(annual_month * 26 / 12)))
    op = max(1, js_round(once_month * 26 / 12))
    bal = float(P); ti = 0.0; periods = 0; ye = []
    maxp = int(840 * 26 / 12)
    for p in range(1, maxp + 1):
        if bal <= 0.005:
            break
        interest = bal * rb
        pay = biPay + extra
        if annual_lump > 0 and p >= ap and (p - ap) % 26 == 0:
            pay += annual_lump
        if once_lump > 0 and p == op:
            pay += once_lump
        due = bal + interest
        ti += interest
        if pay >= due - 0.005:
            bal = 0.0; periods = p
        else:
            bal = due - pay
        if p % 26 == 0:
            ye.append(bal)
        if bal == 0:
            break
    return {"ti": ti, "periods": periods, "ye": ye}


def add_months(y, m, add):
    idx = y * 12 + (m - 1) + add
    return idx // 12, idx % 12 + 1


def month_text(dt):
    return MONTHS[dt[1] - 1] + " " + str(dt[0])


def month_index(dt):
    return dt[0] * 12 + (dt[1] - 1)


def ref_mortgage(P, rate, years, start_y=2027, start_m=1, frequency="monthly", extra=0.0,
                 annual_lump=0.0, annual_month=1, once_lump=0.0, once_month=12):
    M = ref_payment(P, rate, years)
    n = int(round(years * 12))
    base = ref_sim_monthly(P, rate, years, M, start_m=start_m)
    base_payoff = add_months(start_y, start_m, n - 1)
    if frequency == "monthly":
        acc = ref_sim_monthly(P, rate, years, M, extra=extra, annual_lump=annual_lump, annual_month=annual_month,
                              once_lump=once_lump, once_month=once_month, start_m=start_m)
        acc_payoff = add_months(start_y, start_m, acc["payoff"] - 1)
        acc_month = acc["payoff"]
    else:
        acc = ref_sim_biweekly(P, rate, years, M, extra=extra, annual_lump=annual_lump, annual_month=annual_month,
                               once_lump=once_lump, once_month=once_month)
        dt = datetime.date(start_y, start_m, 1) + datetime.timedelta(days=(acc["periods"] - 1) * 14)
        acc_payoff = (dt.year, dt.month)
        acc_month = js_round(acc["periods"] * 14 / 30.4375)
    saved = max(0, month_index(base_payoff) - month_index(acc_payoff))
    return {
        "M": M, "base": base, "acc": acc,
        "basePayoff": base_payoff, "accPayoff": acc_payoff,
        "basePayoffText": month_text(base_payoff), "accPayoffText": month_text(acc_payoff),
        "monthsSaved": saved, "interestSaved": max(0.0, base["ti"] - acc["ti"]),
        "baselineInterest": base["ti"], "newInterest": acc["ti"],
        "accPayment": (M + extra) if frequency == "monthly" else (M / 2 + extra),
        "accPaymentText": ("$%s" % format(round((M + extra) * 100) / 100, ",.2f")) if frequency == "monthly" else None,
    }


def usd(n):
    return "$" + format(int(math.floor(n + 0.5)) if n >= 0 else int(math.ceil(n - 0.5)), ",")


def usd2(n):
    v = round(n * 100) / 100
    return "$" + format(v, ",.2f")


def duration_text(months):
    m = max(0, int(round(months)))
    if m == 0:
        return "0 months"
    y, r = divmod(m, 12)
    out = []
    if y:
        out.append(f"{y} yr" + ("" if y == 1 else "s"))
    if r:
        out.append(f"{r} mo" + ("" if r == 1 else "s"))
    return " ".join(out)


def make_og_image(browser, path):
    html = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><style>
      * { box-sizing:border-box; margin:0; padding:0; }
      body { width:1200px; height:630px; overflow:hidden; font-family:"Liberation Serif",Georgia,serif; background:#FBF5E7; }
      .wrap { width:100%; height:100%; padding:44px 60px; display:flex; flex-direction:column; justify-content:space-between; position:relative;
        background:radial-gradient(620px 420px at 100% 0%,#FCF4D4,transparent 68%),radial-gradient(580px 420px at 0% 100%,#E9F1E4,transparent 68%),#FBF5E7; }
      .topline { display:flex; justify-content:space-between; font-size:14px; font-weight:700; letter-spacing:2px; text-transform:uppercase; color:#7D7C69; border-top:1px solid #C9B891; padding-top:9px; }
      .brand { font-size:44px; font-weight:700; color:#2B2F24; margin-top:18px; letter-spacing:-1px; }
      .brand small { display:block; font-family:"Liberation Sans",Arial,sans-serif; font-size:12px; letter-spacing:3px; color:#7D7C69; margin-top:4px; font-weight:700; }
      h1 { font-size:62px; line-height:1.1; color:#2B2F24; margin-top:14px; letter-spacing:-2px; max-width:690px; }
      h1 em { font-style:italic; color:#4F7147; }
      p.sub { font-family:"Liberation Sans",Arial,sans-serif; margin-top:12px; font-size:20px; color:#4A4F40; font-weight:600; }
      .chips { display:flex; gap:10px; }
      .chips span { font-family:"Liberation Sans",Arial,sans-serif; font-size:15px; font-weight:700; padding:7px 14px; border-radius:4px; border:1px solid #DDD0B3; background:#FFFDF6; color:#4A4F40; }
      .chips span:nth-child(1){ background:#FCF4D4; border-color:#E8D6B8; color:#755A14; }
      .chips span:nth-child(2){ background:#E9F1E4; border-color:#C9DCC2; color:#3C5A35; }
      .statement { position:absolute; right:58px; top:140px; width:330px; background:#FFFBEF; border:1.5px solid #C9B891; border-radius:12px; padding:18px 20px; box-shadow:0 22px 40px -26px rgba(70,58,30,.45);
        background-image:repeating-linear-gradient(180deg,transparent 0,transparent 31px,rgba(201,184,145,.28) 31px,rgba(201,184,145,.28) 32px); }
      .statement small { display:block; font-family:"Liberation Sans",Arial,sans-serif; font-size:11px; font-weight:800; letter-spacing:2px; color:#7D7C69; text-transform:uppercase; }
      .statement b { display:block; font-family:"Liberation Sans",Arial,sans-serif; font-size:40px; font-weight:800; color:#2B2F24; letter-spacing:-1px; margin:2px 0 6px; }
      .statement .stamp { position:absolute; right:14px; top:14px; transform:rotate(-5deg); border:2px solid #4F7147; color:#4F7147; border-radius:6px; padding:2px 8px; font-family:"Liberation Sans",Arial,sans-serif; font-size:10px; font-weight:900; letter-spacing:1.5px; text-transform:uppercase; background:rgba(233,241,228,.7); }
      .row { display:flex; justify-content:space-between; font-family:"Liberation Sans",Arial,sans-serif; font-size:13px; font-weight:700; color:#4A4F40; padding:6px 0; border-bottom:1px dotted #DDD0B3; }
      .row b { font-size:14px; margin:0; letter-spacing:0; }
      .tot { display:flex; justify-content:space-between; font-family:"Liberation Sans",Arial,sans-serif; padding-top:10px; font-size:13px; font-weight:900; }
      .tot b { font-size:24px; color:#B4633A; margin:0; }
    </style></head><body><div class="wrap">
      <div>
        <div class="topline"><span>PayoffNote</span><span>Mortgage payoff ledger</span><span>Free tool</span></div>
        <div class="brand">PayoffNote<small>MORTGAGE PAYOFF &amp; EXTRA PAYMENT LEDGER</small></div>
        <h1>See what one extra payment does to your <em>mortgage</em>.</h1>
        <p class="sub">Payoff date · months saved · interest saved · year-by-year balance ledger</p>
      </div>
      <div class="chips"><span>Extra monthly · yearly · one-time</span><span>Biweekly = ½ × 26</span><span>Escrow kept separate</span></div>
      <div class="statement"><span class="stamp">Monthly</span><small>Example · $350k at 6.5% for 30 years</small><b>$2,212.24</b>
        <div class="row"><span>Payoff date with +$200/mo</span><b>Oct 2050</b></div>
        <div class="row"><span>Time saved</span><b>6 yrs 2 mos</b></div>
        <div class="tot"><span>Interest saved</span><b>$108,097</b></div>
      </div>
    </div></body></html>"""
    page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
    page.set_content(html, wait_until="load")
    page.wait_for_timeout(200)
    page.screenshot(path=path)
    page.close()


def main():
    os.makedirs(PREVIEWS, exist_ok=True)
    proc, base = start_server()
    origin = base
    try:
        html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
        cfg_src = open(os.path.join(ROOT, "config.js"), encoding="utf-8").read()
        app_src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        robots = open(os.path.join(ROOT, "robots.txt"), encoding="utf-8").read()
        sitemap = open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()

        check("static.files", "핵심 파일 존재 (index/styles/app/config/robots/sitemap)", all(
            os.path.exists(os.path.join(ROOT, f)) for f in
            ["index.html", "styles.css", "app.js", "config.js", "robots.txt", "sitemap.xml", ".nojekyll"]))
        check("seo.title", "title: Mortgage Payoff Calculator + PayoffNote", "Mortgage Payoff Calculator" in html and "PayoffNote" in html)
        check("seo.description", "meta description: mortgage payoff · biweekly · escrow", all(x in html for x in ['name="description"', "mortgage payoff", "biweekly", "escrow"]))
        check("seo.keywords", "meta keywords (mortgage payoff calculator, biweekly, amortization)", all(x in html for x in ['name="keywords"', "mortgage payoff calculator", "biweekly mortgage calculator", "amortization schedule"]))
        check("seo.canonical", "canonical = 배포 URL", f'rel="canonical" href="{DEPLOY_URL}"' in html)
        check("seo.og", "OG title/description/url/image/type/locale en_US", all(x in html for x in [
            'property="og:type" content="website"', f'property="og:url" content="{DEPLOY_URL}"',
            f'property="og:image" content="{DEPLOY_URL}previews/og.png"', 'property="og:locale" content="en_US"',
            'property="og:title"', 'property="og:description"']))
        check("seo.twitter", "twitter summary_large_image + image", 'name="twitter:card" content="summary_large_image"' in html
              and f'name="twitter:image" content="{DEPLOY_URL}previews/og.png"' in html)
        check("seo.verify_meta", "google-site-verification meta tag", '<meta name="google-site-verification" content="mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0" />' in html)
        check("seo.robots_meta", "meta robots index,follow · html lang=en", 'name="robots" content="index, follow"' in html and '<html lang="en">' in html)
        check("seo.robots_txt", "robots.txt Allow + Sitemap", "Allow: /" in robots and "mortgage-payoff-calc/sitemap.xml" in robots)
        check("seo.sitemap", "sitemap.xml loc + lastmod 2026-12-24", f"<loc>{DEPLOY_URL}</loc>" in sitemap and f"<lastmod>{TODAY}</lastmod>" in sitemap)

        # ---------- no coupang / no affiliate ----------
        combined = (html + cfg_src + app_src).lower()
        check("monetization.no_coupang", "쿠팡/affiliate 문자열 0 (coupang·everbee·vidiq 없음)",
              all(x not in combined for x in ["coupang", "everbee", "vidiq"]))
        check("monetization.promo_config", "config.js: promoCard enabled:true + ShopWidget Pack $12 URL",
              "promoCard" in cfg_src and "enabled: true" in cfg_src and PROMO_URL in cfg_src and "ShopWidget Pack" in cfg_src)
        check("monetization.crosslink_off", "config.js: crossLink 기본 enabled:false", "crossLink" in cfg_src and "enabled: false" in cfg_src)

        # ---------- JSON-LD ----------
        scripts = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        faq_ld = None; app_ld = None
        for s in scripts:
            try:
                obj = json.loads(s)
            except Exception:
                continue
            if obj.get("@type") == "FAQPage":
                faq_ld = obj
            if obj.get("@type") == "WebApplication":
                app_ld = obj
        check("jsonld.faq_count", "JSON-LD FAQPage 10문항", faq_ld is not None and len(faq_ld["mainEntity"]) == 10,
              len(faq_ld["mainEntity"]) if faq_ld else 0)
        check("jsonld.webapp", "JSON-LD WebApplication (url·FinanceApplication·USD)", app_ld is not None
              and app_ld.get("url") == DEPLOY_URL and app_ld.get("applicationCategory") == "FinanceApplication"
              and app_ld.get("offers", {}).get("priceCurrency") == "USD")
        check("sources.cfpb", "출처: CFPB Owning a Home · escrow · mortgages 링크 + 확인일",
              all(x in html for x in ["consumerfinance.gov/owning-a-home", "what-is-an-escrow-or-impound-account", "consumerfinance.gov/consumer-tools/mortgages", "Checked 2026-12-24"]))
        check("disclaimer.text", "면책: Estimate only · not financial, tax or legal advice · lender 확인",
              "Estimate only" in html and "not financial, tax, legal or investment advice" in html and "lender or servicer" in html)

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            tracker = ConsoleTracker(origin)

            ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-US")
            page = ctx.new_page()
            tracker.attach(page, "desktop")
            page.goto(base + "/", wait_until="load")
            page.wait_for_timeout(300)

            page.evaluate("() => document.querySelectorAll('#faq details').forEach(d => d.open = true)")
            vis_faq = page.evaluate("""() => [...document.querySelectorAll('#faq details')].map(d => ({
                q: d.querySelector('summary').textContent.trim(), a: d.querySelector('p').textContent.trim() }))""")
            match = [m["name"] == vis_faq[i]["q"] and m["acceptedAnswer"]["text"] == vis_faq[i]["a"] for i, m in enumerate(faq_ld["mainEntity"])]
            check("jsonld.faq_match", "JSON-LD FAQ 10문항이 화면 summary/답변과 완전 일치", all(match) and len(vis_faq) == 10, match)
            page.evaluate("() => document.querySelectorAll('#faq details').forEach(d => d.open = false)")

            # ---------- default state ----------
            rd = ref_mortgage(350000, 6.5, 30, 2027, 1, "monthly", extra=200)
            check("ui.h1", "h1 표시 (See what one extra payment ... mortgage)", "mortgage" in page.inner_text("h1").lower())
            check("ui.default_payment", "기본값 월 원리금 $2,212.24", page.inner_text("#pn-payment") == "$2,212.24",
                  page.inner_text("#pn-payment"))
            check("ui.default_accel_payment", "기본값 가속 납부 문구: $2,412.24/mo ($2,212.24 + $200 extra)",
                  "$2,412.24/mo" in page.inner_text("#pn-accel-payment") and "$200 extra" in page.inner_text("#pn-accel-payment"),
                  page.inner_text("#pn-accel-payment"))
            check("ui.default_payoff", "기본값 새 상환 완료일 October 2050 · 기준 December 2056",
                  page.inner_text("#pn-payoff-date") == "October 2050" and page.inner_text("#pn-baseline-payoff-date") == "December 2056",
                  (page.inner_text("#pn-payoff-date"), page.inner_text("#pn-baseline-payoff-date")))
            check("ui.default_months_saved", "기본값 74개월 단축 = '6 yrs 2 mos sooner'",
                  page.inner_text("#pn-months-saved") == "6 yrs 2 mos sooner" and page.get_attribute("#pn-months-saved", "data-value") == "74",
                  page.inner_text("#pn-months-saved"))
            check("ui.default_interest_saved", "기본값 이자 절감 $108,097", page.inner_text("#pn-interest-saved") == usd(rd["interestSaved"])
                  and page.get_attribute("#pn-interest-saved", "data-value") == str(round(rd["interestSaved"])),
                  (page.inner_text("#pn-interest-saved"), rd["interestSaved"]))
            check("ui.default_baseline_interest", "기준 총이자 $446,406 · 가속 총이자 $338,309",
                  page.inner_text("#pn-baseline-interest") == usd(rd["baselineInterest"])
                  and page.inner_text("#pn-new-interest") == usd(rd["newInterest"]),
                  (page.inner_text("#pn-baseline-interest"), page.inner_text("#pn-new-interest")))
            check("ui.default_total_paid", "총 상환액 $688,309 (원금+이자)", page.inner_text("#pn-total-paid") == usd(350000 + rd["newInterest"]),
                  page.inner_text("#pn-total-paid"))
            check("ui.default_escrow", "escrow $500.00/mo · 총 월 납부 $2,712.24/mo · 가속 $2,912.24/mo",
                  page.inner_text("#pn-escrow") == "$500.00/mo" and page.inner_text("#pn-total-monthly") == "$2,712.24/mo"
                  and page.inner_text("#pn-total-monthly-accel") == "$2,912.24/mo",
                  (page.inner_text("#pn-escrow"), page.inner_text("#pn-total-monthly"), page.inner_text("#pn-total-monthly-accel")))
            check("ui.default_verdict", "기본값 안내 문구에 October 2050 · 6 yrs 2 mos sooner · $108,097",
                  all(x in page.inner_text("#pn-verdict") for x in ["October 2050", "6 yrs 2 mos sooner", "$108,097"]), page.inner_text("#pn-verdict"))
            check("ui.default_loan_summary", "상단 요약 '$350,000 · 6.5% · 30 years · first payment January 2027'",
                  page.inner_text("#pn-loan-summary") == "$350,000 · 6.5% · 30 years · first payment January 2027", page.inner_text("#pn-loan-summary"))
            check("ui.default_badge", "기본 배지 Monthly · extra label 'Extra monthly payment'",
                  page.inner_text("#pn-freq-badge").lower() == "monthly" and page.inner_text("#pn-extra-label").lower() == "extra monthly payment")

            # year table
            rows = page.locator("#pn-year-rows tr.pn-year-row").count()
            check("table.rows", "연도별 잔액 비교표 30행", rows == 30, rows)
            row1 = page.locator("#pn-year-rows tr.pn-year-row").nth(0).inner_text()
            row1_baseline = usd(rd["base"]["ye"][0])
            row1_accel = usd(rd["acc"]["ye"][0])
            check("table.row1", f"1년차(2027) 잔액: 기준 {row1_baseline} · 가속 {row1_accel}",
                  "Year 1" in row1 and "(2027)" in row1 and row1_baseline in row1 and row1_accel in row1, row1)
            row23 = page.locator("#pn-year-rows tr.pn-year-row").nth(22).inner_text()
            row24 = page.locator("#pn-year-rows tr.pn-year-row").nth(23).inner_text()
            check("table.paid_off", "24년차(2050)부터 가속 잔액 'Paid off' (286개월차 2050년 10월 완납)",
                  "Paid off" in row24 and row23.count("Paid off") == 0, (row23, row24))
            row30 = page.locator("#pn-year-rows tr.pn-year-row").nth(29).inner_text()
            check("table.last_row", "30년차(2056) 기준 잔액 $0 (마지막 해 완납)", usd(rd["base"]["ye"][-1]) in row30, row30)
            check("table.count_label", "행 수 라벨 'Year-by-year balance · 30 rows'", page.inner_text("#pn-row-count").lower() == "year-by-year balance · 30 rows",
                  page.inner_text("#pn-row-count"))

            # ---------- cases ----------
            def set_case(principal=350000, rate=6.5, term=30, start="2027-01", freq="monthly", extra=0,
                         annual_lump=0, annual_month=1, once_lump=0, once_month=12, tax=4200, insurance=1800):
                page.fill("#pn-principal", str(principal))
                page.fill("#pn-rate", str(rate))
                page.fill("#pn-term", str(term))
                page.fill("#pn-start", start)
                page.click(f'.freq-toggle label:has(input[value="{freq}"])')
                page.fill("#pn-extra", str(extra))
                page.fill("#pn-annual-lump", str(annual_lump))
                page.select_option("#pn-annual-month", str(annual_month))
                page.fill("#pn-once-lump", str(once_lump))
                page.fill("#pn-once-month", str(once_month))
                page.fill("#pn-tax", str(tax))
                page.fill("#pn-insurance", str(insurance))
                page.wait_for_timeout(160)

            # case 1: no extra → on schedule
            set_case(extra=0)
            r = ref_mortgage(350000, 6.5, 30, extra=0)
            check("case.no_extra", "추가 납입 0 → 'On schedule' · 0개월 · 절감 $0 · 완료일 = 기준일",
                  page.inner_text("#pn-months-saved") == "On schedule" and page.get_attribute("#pn-months-saved", "data-value") == "0"
                  and page.inner_text("#pn-interest-saved") == "$0" and page.inner_text("#pn-payoff-date") == "December 2056",
                  (page.inner_text("#pn-months-saved"), page.inner_text("#pn-interest-saved")))
            check("case.no_extra_verdict", "추가 납입 0 안내 문구: on schedule", "pays off on schedule" in page.inner_text("#pn-verdict"), page.inner_text("#pn-verdict"))
            check("case.no_extra_table", "추가 납입 0 → 비교표 가속 잔액 = 기준 잔액(24년차도 Paid off 아님)",
                  page.locator("#pn-year-rows tr.pn-year-row").nth(23).inner_text().count("Paid off") == 0)

            # case 2: extra 500
            set_case(extra=500)
            r = ref_mortgage(350000, 6.5, 30, extra=500)
            check("case.extra500", "추가 $500 → 상환 완료일·단축 개월·이자 절감 독립모델 일치",
                  page.inner_text("#pn-payoff-date") == r["accPayoffText"]
                  and page.get_attribute("#pn-months-saved", "data-value") == str(r["monthsSaved"])
                  and page.inner_text("#pn-interest-saved") == usd(r["interestSaved"])
                  and page.inner_text("#pn-new-interest") == usd(r["newInterest"]),
                  (page.inner_text("#pn-payoff-date"), page.get_attribute("#pn-months-saved", "data-value"), page.inner_text("#pn-interest-saved")))
            check("case.extra500_values", "추가 $500 → July 2045 · 11 yrs 5 mos · $193,603 절감",
                  page.inner_text("#pn-payoff-date") == "July 2045" and page.inner_text("#pn-months-saved") == "11 yrs 5 mos sooner"
                  and page.inner_text("#pn-interest-saved") == "$193,603",
                  (page.inner_text("#pn-payoff-date"), page.inner_text("#pn-months-saved"), page.inner_text("#pn-interest-saved")))

            # case 3: annual lump 1200 every January + extra 200
            set_case(extra=200, annual_lump=1200, annual_month=1)
            r = ref_mortgage(350000, 6.5, 30, extra=200, annual_lump=1200, annual_month=1)
            check("case.annual", "추가 $200 + 매년 1월 $1,200 → 독립모델 일치 · 안내 문구에 January $1,200 포함",
                  page.get_attribute("#pn-months-saved", "data-value") == str(r["monthsSaved"])
                  and page.inner_text("#pn-interest-saved") == usd(r["interestSaved"])
                  and "$1,200 lump sum every January" in page.inner_text("#pn-verdict")
                  and page.inner_text("#pn-payoff-date") == r["accPayoffText"],
                  (page.inner_text("#pn-payoff-date"), page.get_attribute("#pn-months-saved", "data-value"), page.inner_text("#pn-interest-saved")))

            # case 4: one-time lump 5000 at payment 24 + extra 200
            set_case(extra=200, once_lump=5000, once_month=24)
            r = ref_mortgage(350000, 6.5, 30, extra=200, once_lump=5000, once_month=24)
            check("case.once", "추가 $200 + 24회차 일회성 $5,000 → 독립모델 일치 · 안내 문구에 lump sum at payment #24",
                  page.get_attribute("#pn-months-saved", "data-value") == str(r["monthsSaved"])
                  and page.inner_text("#pn-interest-saved") == usd(r["interestSaved"])
                  and "$5,000 lump sum at payment #24" in page.inner_text("#pn-verdict")
                  and page.inner_text("#pn-payoff-date") == r["accPayoffText"],
                  (page.inner_text("#pn-payoff-date"), page.get_attribute("#pn-months-saved", "data-value"), page.inner_text("#pn-interest-saved")))

            # case 5: biweekly extra 0
            set_case(extra=0, freq="biweekly")
            r = ref_mortgage(350000, 6.5, 30, frequency="biweekly", extra=0)
            check("case.biweekly", "격주(추가 0) → 반액 $1,106.12 · 완료일 January 2051 · 71개월 단축 · 절감 $102,809",
                  page.inner_text("#pn-payment") == "$1,106.12" and page.inner_text("#pn-payoff-date") == "January 2051"
                  and page.get_attribute("#pn-months-saved", "data-value") == str(r["monthsSaved"])
                  and page.inner_text("#pn-interest-saved") == usd(r["interestSaved"]),
                  (page.inner_text("#pn-payment"), page.inner_text("#pn-payoff-date"), page.get_attribute("#pn-months-saved", "data-value"), page.inner_text("#pn-interest-saved")))
            check("case.biweekly_ui", "격주 UI: 배지 Biweekly · 라벨 'Biweekly principal & interest' · extra label 'Extra per biweekly payment' · every 2 weeks 문구",
                  page.inner_text("#pn-freq-badge").lower() == "biweekly" and page.inner_text("#pn-payment-label").lower() == "biweekly principal & interest"
                  and page.inner_text("#pn-extra-label").lower() == "extra per biweekly payment"
                  and "every 2 weeks" in page.inner_text("#pn-accel-payment"),
                  (page.inner_text("#pn-payment-label"), page.inner_text("#pn-extra-label"), page.inner_text("#pn-accel-payment")))
            check("case.biweekly_verdict", "격주 안내 문구: half your monthly payment every two weeks (26 payments a year)",
                  "26 payments a year" in page.inner_text("#pn-verdict"), page.inner_text("#pn-verdict"))

            # case 6: biweekly with extra 100 per payment
            set_case(extra=100, freq="biweekly")
            r = ref_mortgage(350000, 6.5, 30, frequency="biweekly", extra=100)
            check("case.biweekly_extra", "격주 + 격주당 $100 → 독립모델 일치",
                  page.inner_text("#pn-payoff-date") == r["accPayoffText"]
                  and page.get_attribute("#pn-months-saved", "data-value") == str(r["monthsSaved"])
                  and page.inner_text("#pn-interest-saved") == usd(r["interestSaved"]),
                  (page.inner_text("#pn-payoff-date"), page.get_attribute("#pn-months-saved", "data-value"), page.inner_text("#pn-interest-saved")))

            # case 7: zero rate
            set_case(principal=200000, rate=0, term=20, extra=0)
            check("case.zero_rate", "금리 0% · 20만 달러 20년 → 월 $833.33 · 기준 이자 $0",
                  page.inner_text("#pn-payment") == "$833.33" and page.inner_text("#pn-baseline-interest") == "$0"
                  and page.locator("#pn-year-rows tr.pn-year-row").count() == 20,
                  (page.inner_text("#pn-payment"), page.inner_text("#pn-baseline-interest"), page.locator("#pn-year-rows tr.pn-year-row").count()))

            # case 8: 15-year 300k 5.5%
            set_case(principal=300000, rate=5.5, term=15, extra=0)
            r15 = ref_mortgage(300000, 5.5, 15, extra=0)
            check("case.15yr", "15년 · $300k · 5.5% → 월 $2,451.25 · 기준 완료일 November 2041",
                  page.inner_text("#pn-payment") == "$2,451.25" and page.inner_text("#pn-baseline-payoff-date") == r15["basePayoffText"]
                  and page.get_attribute("#pn-months-saved", "data-value") == "0",
                  (page.inner_text("#pn-payment"), page.inner_text("#pn-baseline-payoff-date")))

            # cross-check with independent model across cases
            model_cases = [
                (350000, 6.5, 30, "monthly", 200, 0, 1, 0, 12),
                (350000, 6.5, 30, "monthly", 500, 0, 1, 0, 12),
                (350000, 6.5, 30, "monthly", 200, 1200, 1, 0, 12),
                (350000, 6.5, 30, "monthly", 200, 0, 1, 5000, 24),
                (350000, 6.5, 30, "biweekly", 0, 0, 1, 0, 12),
                (450000, 7.25, 30, "monthly", 150, 0, 1, 0, 12),
            ]
            model_ok = True; bad = []
            for i, c in enumerate(model_cases):
                P, rate, term, freq, extra, al, am, ol, om = c
                set_case(principal=P, rate=rate, term=term, freq=freq, extra=extra, annual_lump=al, annual_month=am, once_lump=ol, once_month=om)
                r = ref_mortgage(P, rate, term, frequency=freq, extra=extra, annual_lump=al, annual_month=am, once_lump=ol, once_month=om)
                ok = (page.inner_text("#pn-payoff-date") == r["accPayoffText"]
                      and page.get_attribute("#pn-months-saved", "data-value") == str(r["monthsSaved"])
                      and abs(int(page.get_attribute("#pn-interest-saved", "data-value")) - round(r["interestSaved"])) <= 1)
                if not ok:
                    model_ok = False; bad.append((i + 1, page.inner_text("#pn-payoff-date"), r["accPayoffText"], page.get_attribute("#pn-months-saved", "data-value"), r["monthsSaved"], page.inner_text("#pn-interest-saved"), usd(r["interestSaved"])))
            check("model.js_vs_python", "JS 계산 = Python 독립모델 (6개 케이스: 월·연·일회성·격주)", model_ok, bad[:2])

            # reset example
            page.click("#pn-reset")
            page.wait_for_timeout(200)
            check("ui.reset", "Reset example → $350,000·6.5%·30년·추가 $200 기본값 복귀",
                  page.input_value("#pn-principal") == "350000" and page.input_value("#pn-rate") == "6.5"
                  and page.input_value("#pn-extra") == "200" and page.inner_text("#pn-payment") == "$2,212.24",
                  (page.input_value("#pn-principal"), page.inner_text("#pn-payment")))

            # copy summary / link
            page.click("#pn-copy"); page.wait_for_timeout(250)
            check("ui.copy_toast", "Copy summary → 토스트 표시", page.is_visible("#toast") and "copied" in page.inner_text("#toast").lower(), page.inner_text("#toast"))
            check("ui.copy_buttons", "Copy summary·Copy link·View balance ledger 버튼 존재",
                  page.locator("#pn-copy").count() == 1 and page.locator("#pn-link").count() == 1 and page.locator("#pn-view-ledger").count() == 1)

            # URL query deep link
            page2 = ctx.new_page()
            page2.goto(base + "/?principal=500000&rate=7&term=30&extra=300&freq=monthly&start=2027-01", wait_until="load")
            page2.wait_for_timeout(300)
            rq = ref_mortgage(500000, 7, 30, extra=300)
            check("query.deeplink", "URL 쿼리 → $500,000·7%·추가 $300 적용 · 완료일 독립모델 일치",
                  page2.input_value("#pn-principal") == "500000" and page2.input_value("#pn-rate") == "7"
                  and page2.input_value("#pn-extra") == "300" and page2.inner_text("#pn-payoff-date") == rq["accPayoffText"],
                  (page2.inner_text("#pn-payoff-date"), rq["accPayoffText"]))
            page2.close()

            # promo slot
            check("promo.active", "하단 자사 상품 카드(ShopWidget Pack) 활성 · 제휴/쿠팡 없음",
                  page.get_attribute("#promo-slot", "data-slot-state") == "active" and page.is_visible("#promo-card")
                  and page.get_attribute("#promo-cta", "href") == PROMO_URL
                  and "noopener" in page.get_attribute("#promo-cta", "rel") and "sponsored" in page.get_attribute("#promo-cta", "rel")
                  and "ShopWidget Pack" in page.inner_text("#promo-card"))
            check("promo.cross_off", "crossLink 슬롯 숨김(off)", page.locator("#cross-slot").is_hidden() and page.inner_html("#cross-slot") == "")
            check("promo.no_coupang_text", "화면 본문에 쿠팡/제휴 고지 문구 없음",
                  all(x not in page.inner_text("body").lower() for x in ["coupang", "affiliate link —", "everbee", "vidiq"]))

            # desktop hygiene
            check("desktop.console", "데스크톱 콘솔 에러 0", not tracker.console_errors, tracker.console_errors[:4])
            check("desktop.pageerror", "데스크톱 페이지 예외 0", not tracker.page_errors, tracker.page_errors[:4])
            check("desktop.external_requests", "데스크톱 외부 네트워크 요청 0", not tracker.external_requests, tracker.external_requests[:4])
            check("desktop.failed_requests", "데스크톱 리소스 실패 0", not tracker.failed_requests, tracker.failed_requests[:4])
            sw = page.evaluate("document.documentElement.scrollWidth"); iw = page.evaluate("window.innerWidth")
            check("desktop.no_hscroll", "데스크톱 1280 가로 스크롤 0", sw <= iw, f"{sw}/{iw}")
            check("ui.serif_heading", "제목 세리프 폰트 · 숫자 tabular-nums",
                  "serif" in (page.evaluate("() => getComputedStyle(document.querySelector('.brand-name')).fontFamily") or "").lower()
                  and page.evaluate("() => getComputedStyle(document.querySelector('#pn-payment')).fontVariantNumeric").find("tabular-nums") >= 0)

            # screenshots
            page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.hidden = true; window.scrollTo(0, 0); }")
            page.wait_for_timeout(150)
            page.screenshot(path=os.path.join(PREVIEWS, "landing.png"), full_page=False)
            page.locator("#pn-statement").screenshot(path=os.path.join(PREVIEWS, "result.png"))
            page.locator("#schedule .table-card").screenshot(path=os.path.join(PREVIEWS, "ledger.png"))
            page.screenshot(path=os.path.join(PREVIEWS, "slots_stacked.png"), full_page=True)
            page.locator("#guide").screenshot(path=os.path.join(PREVIEWS, "guide.png"))
            ctx.close()

            # ===================== Mobile 390 =====================
            mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, locale="en-US")
            mp = mctx.new_page()
            mtracker = ConsoleTracker(origin); mtracker.attach(mp, "mobile")
            mp.goto(base + "/", wait_until="load")
            mp.wait_for_timeout(300)
            no_overflow(mp, "monthly_default")
            mp.screenshot(path=os.path.join(PREVIEWS, "mobile_landing.png"))
            mp.locator("#pn-statement").screenshot(path=os.path.join(PREVIEWS, "mobile_result.png"))
            mp.click('.freq-toggle label:has(input[value="biweekly"])')
            mp.fill("#pn-extra", "0")
            mp.wait_for_timeout(200)
            no_overflow(mp, "biweekly")
            mp.fill("#pn-extra", "200"); mp.click('.freq-toggle label:has(input[value="monthly"])'); mp.wait_for_timeout(150)
            heights = mp.evaluate("""() => [...document.querySelectorAll('.btn, .freq-option, input[type=number], input[type=month], select')].filter(e => e.offsetParent !== null).map(e => Math.round(e.getBoundingClientRect().height))""")
            check("mobile.touch_targets", "주요 버튼·입력 터치 높이 40px 이상 (주요 44px)", all(h >= 40 for h in heights), min(heights) if heights else "none")
            check("mobile.console", "모바일 콘솔 에러 0", not mtracker.console_errors, mtracker.console_errors[:4])
            check("mobile.pageerror", "모바일 페이지 예외 0", not mtracker.page_errors, mtracker.page_errors[:4])
            mctx.close()

            # ---------- OG image ----------
            og_path = os.path.join(PREVIEWS, "og.png")
            make_og_image(browser, og_path)
            from PIL import Image
            im = Image.open(og_path)
            check("preview.og", "OG 이미지 previews/og.png (1200×630)", im.size == (1200, 630) and os.path.getsize(og_path) > 8000, f"{im.size} {os.path.getsize(og_path)}b")
            for f in ["landing.png", "result.png", "ledger.png", "mobile_landing.png", "mobile_result.png", "slots_stacked.png", "guide.png"]:
                check("preview." + f.replace(".", "_"), f"스크린샷 previews/{f}",
                      os.path.exists(os.path.join(PREVIEWS, f)) and os.path.getsize(os.path.join(PREVIEWS, f)) > 3000)

            browser.close()
    finally:
        try:
            proc.terminate()
        except Exception:
            pass

    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    metrics["passed"] = passed; metrics["total"] = total
    report = {"tool": "mortgage-payoff-calc", "date": TODAY, "passed": passed, "total": total,
              "failed": [r for r in results if not r["ok"]], "results": results, "metrics": metrics}
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"\n== {passed}/{total} passed ==")
    for r in results:
        if not r["ok"]:
            print("FAILED:", r["id"], r["name"], "::", r["detail"])
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
