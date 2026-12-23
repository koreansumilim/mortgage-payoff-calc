/* ==========================================================================
   PayoffNote — US Mortgage Payoff & Extra Payment Savings Calculator
   Pure client-side math · no network requests · inputs shared only via URL query
   ========================================================================== */
(function () {
  'use strict';

  var CFG = window.PAYOFF_NOTE_CONFIG || {};

  var POLICY = {
    asOf: '2026-12-24',
    maxMonths: 720,
    biweeklyPerYear: 26,
    monthlyEscrowNote: 'Escrow covers property tax and homeowners insurance and is collected by your servicer — extra principal payments do not change your escrow.',
    formulaNote: 'Monthly payment = P × r ÷ (1 − (1 + r)^−n), where r = annual rate ÷ 12 and n = term in months. Biweekly = half the monthly principal & interest paid every two weeks (26 payments a year = one extra monthly payment).'
  };

  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function num(v, fallback) {
    var n = parseFloat(String(v).replace(/[$,]/g, ''));
    return isFinite(n) ? n : (fallback || 0);
  }
  function clamp(v, min, max, fallback) {
    var n = num(v, fallback);
    if (!isFinite(n)) n = fallback;
    return Math.min(max, Math.max(min, n));
  }
  function fmtUsd(n) {
    var v = Math.round(n);
    return (v < 0 ? '-' : '') + '$' + Math.abs(v).toLocaleString('en-US');
  }
  function fmtUsd2(n) {
    var v = Math.round(n * 100) / 100;
    var neg = v < 0; v = Math.abs(v);
    var parts = v.toFixed(2).split('.');
    return (neg ? '-' : '') + '$' + Number(parts[0]).toLocaleString('en-US') + '.' + parts[1];
  }
  function fmtPct(v) {
    var r = Math.round(v * 1000) / 1000;
    return String(r).replace(/\.0+$/, '') + '%';
  }

  function parseStart(s) {
    var m = /^(\d{4})-(\d{1,2})$/.exec(String(s || '').trim());
    if (m) {
      var y = parseInt(m[1], 10), mo = parseInt(m[2], 10);
      if (y >= 1990 && y <= 2100 && mo >= 1 && mo <= 12) return { y: y, m: mo };
    }
    return { y: 2027, m: 1 };
  }
  function addMonths(y, m, add) {
    var idx = y * 12 + (m - 1) + add;
    return { y: Math.floor(idx / 12), m: (idx % 12) + 1 };
  }
  function addDays(y, m, d, days) {
    var dt = new Date(Date.UTC(y, m - 1, d));
    dt.setUTCDate(dt.getUTCDate() + days);
    return { y: dt.getUTCFullYear(), m: dt.getUTCMonth() + 1, d: dt.getUTCDate() };
  }
  function monthText(dt) { return MONTHS[dt.m - 1] + ' ' + dt.y; }
  function monthIndex(dt) { return dt.y * 12 + (dt.m - 1); }
  function durationText(months) {
    var m = Math.max(0, Math.round(months));
    if (m === 0) return '0 months';
    var y = Math.floor(m / 12), r = m % 12;
    var out = [];
    if (y > 0) out.push(y + (y === 1 ? ' yr' : ' yrs'));
    if (r > 0) out.push(r + (r === 1 ? ' mo' : ' mos'));
    return out.join(' ');
  }

  function monthlyPayment(P, r, n) {
    if (n <= 0) return 0;
    if (r === 0) return P / n;
    return P * r / (1 - Math.pow(1 + r, -n));
  }

  /* Monthly schedule. Returns total interest, payoff month number, end-of-loan-year balances. */
  function simulateMonthly(P, r, n, M, opts) {
    var bal = P, totalInterest = 0, payoffMonth = n, yearEnd = [];
    var maxM = Math.max(n + 24, POLICY.maxMonths + 120);
    for (var m = 1; m <= maxM; m++) {
      if (bal <= 0.005) break;
      var interest = bal * r;
      var pay = M + (opts.extra || 0);
      if ((opts.annualLump || 0) > 0) {
        var monthOfYear = ((opts.startMonth - 1 + (m - 1)) % 12) + 1;
        if (monthOfYear === opts.annualMonth) pay += opts.annualLump;
      }
      if ((opts.onceLump || 0) > 0 && m === opts.onceMonth) pay += opts.onceLump;
      var due = bal + interest;
      totalInterest += interest;
      if (pay >= due - 0.005) {
        bal = 0; payoffMonth = m;
      } else {
        bal = due - pay;
      }
      if (m % 12 === 0) yearEnd.push(bal);
      if (bal === 0) break;
      if (m >= n && !(opts.extra > 0 || opts.annualLump > 0 || opts.onceLump > 0)) { payoffMonth = n; break; }
    }
    return { totalInterest: totalInterest, payoffMonth: payoffMonth, yearEnd: yearEnd };
  }

  /* Biweekly schedule: half the monthly P&I every two weeks (26 payments/yr). */
  function simulateBiweekly(P, rb, biPay, opts) {
    var bal = P, totalInterest = 0, periods = 0, yearEnd = [];
    var annualPeriod = Math.min(26, Math.max(1, Math.round((opts.annualMonth || 1) * 26 / 12)));
    var oncePeriod = Math.max(1, Math.round((opts.onceMonth || 0) * 26 / 12));
    var maxP = (POLICY.maxMonths + 120) * 26 / 12;
    for (var p = 1; p <= maxP; p++) {
      if (bal <= 0.005) break;
      var interest = bal * rb;
      var pay = biPay + (opts.extra || 0);
      if ((opts.annualLump || 0) > 0 && p >= annualPeriod && ((p - annualPeriod) % 26 === 0)) pay += opts.annualLump;
      if ((opts.onceLump || 0) > 0 && p === oncePeriod) pay += opts.onceLump;
      var due = bal + interest;
      totalInterest += interest;
      if (pay >= due - 0.005) { bal = 0; periods = p; }
      else { bal = due - pay; periods = p; }
      if (p % 26 === 0) yearEnd.push(bal);
      if (bal === 0) break;
    }
    return { totalInterest: totalInterest, periods: periods, yearEnd: yearEnd };
  }

  function endBalance(sim, year) {
    return (year >= 1 && year <= sim.yearEnd.length) ? sim.yearEnd[year - 1] : 0;
  }

  function calcMortgage(inp) {
    var P = Math.max(0, num(inp.principal, 0));
    var rate = clamp(inp.rate, 0, 30, 6.5);
    var years = clamp(inp.term, 1, 50, 30);
    var freq = inp.frequency === 'biweekly' ? 'biweekly' : 'monthly';
    var extra = Math.max(0, num(inp.extra, 0));
    var annualLump = Math.max(0, num(inp.annualLump, 0));
    var annualMonth = Math.round(clamp(inp.annualMonth, 1, 12, 1));
    var onceLump = Math.max(0, num(inp.onceLump, 0));
    var onceMonth = Math.round(clamp(inp.onceMonth, 1, 600, 12));
    var start = parseStart(inp.start);
    var tax = Math.max(0, num(inp.tax, 0));
    var insurance = Math.max(0, num(inp.insurance, 0));

    var r = rate / 100 / 12;
    var n = Math.round(years * 12);
    var M = monthlyPayment(P, r, n);

    var base = simulateMonthly(P, r, n, M, { extra: 0, annualLump: 0, annualMonth: 1, onceLump: 0, onceMonth: 0, startMonth: start.m });
    var basePayoff = addMonths(start.y, start.m, n - 1);

    var accel, accelPayoff, accelMonths;
    if (freq === 'monthly') {
      accel = simulateMonthly(P, r, n, M, {
        extra: extra, annualLump: annualLump, annualMonth: annualMonth,
        onceLump: onceLump, onceMonth: onceMonth, startMonth: start.m
      });
      accelPayoff = addMonths(start.y, start.m, Math.max(0, accel.payoffMonth - 1));
      accelMonths = accel.payoffMonth;
      accel.perPayment = M + extra;
      accel.perMonth = M + extra;
    } else {
      var biPay = M / 2;
      var rb = rate / 100 / POLICY.biweeklyPerYear;
      accel = simulateBiweekly(P, rb, biPay, {
        extra: extra, annualLump: annualLump, annualMonth: annualMonth,
        onceLump: onceLump, onceMonth: onceMonth
      });
      accelPayoff = addDays(start.y, start.m, 1, Math.max(0, accel.periods - 1) * 14);
      accelMonths = Math.max(1, Math.round(accel.periods * 14 / 30.4375));
      accel.perPayment = biPay + extra;
      accel.perMonth = (biPay + extra) * 26 / 12;
    }

    var monthsSaved = Math.max(0, monthIndex(basePayoff) - monthIndex(accelPayoff));
    var interestSaved = Math.max(0, base.totalInterest - accel.totalInterest);
    var monthlyEscrow = (tax + insurance) / 12;

    /* Year-by-year balance comparison */
    var totalYears = Math.max(1, Math.ceil(n / 12));
    var rows = [];
    for (var y = 1; y <= totalYears; y++) {
      var bBal = endBalance(base, y);
      var aBal = endBalance(accel, y);
      rows.push({
        year: y,
        calendarYear: start.y + y - 1,
        baseline: bBal,
        accel: aBal,
        ahead: Math.max(0, bBal - aBal)
      });
    }

    var hasExtra = extra > 0 || annualLump > 0 || onceLump > 0 || freq === 'biweekly';

    return {
      principal: P, rate: rate, years: years, termMonths: n, frequency: freq,
      monthlyPayment: M, biweeklyPayment: M / 2,
      accelPayment: accel.perPayment, accelMonthlyEquivalent: accel.perMonth,
      accelMonths: accelMonths,
      extra: extra, annualLump: annualLump, annualMonth: annualMonth,
      onceLump: onceLump, onceMonth: onceMonth,
      start: start, basePayoff: basePayoff, accelPayoff: accelPayoff,
      basePayoffText: monthText(basePayoff), accelPayoffText: monthText(accelPayoff),
      monthsSaved: monthsSaved,
      yearsSaved: Math.floor(monthsSaved / 12), monthsSavedRem: monthsSaved % 12,
      interestSaved: interestSaved,
      baselineInterest: base.totalInterest, newInterest: accel.totalInterest,
      baselineTotalPaid: P + base.totalInterest, newTotalPaid: P + accel.totalInterest,
      monthlyEscrow: monthlyEscrow,
      totalMonthly: M + monthlyEscrow,
      totalMonthlyAccel: accel.perMonth + monthlyEscrow,
      rowCount: rows.length, rows: rows,
      hasExtra: hasExtra
    };
  }

  /* ---------- render ---------- */
  function setText(sel, t) { var el = $(sel); if (el) el.textContent = t; }
  function setData(sel, v) { var el = $(sel); if (el) el.setAttribute('data-value', String(v)); }

  function currentInput() {
    var f = $('input[name="pn-freq"]:checked');
    return {
      principal: num($('#pn-principal').value, 0),
      rate: num($('#pn-rate').value, 0),
      term: num($('#pn-term').value, 30),
      start: $('#pn-start').value,
      frequency: f ? f.value : 'monthly',
      extra: num($('#pn-extra').value, 0),
      annualLump: num($('#pn-annual-lump').value, 0),
      annualMonth: num($('#pn-annual-month').value, 1),
      onceLump: num($('#pn-once-lump').value, 0),
      onceMonth: num($('#pn-once-month').value, 12),
      tax: num($('#pn-tax').value, 0),
      insurance: num($('#pn-insurance').value, 0)
    };
  }

  function render() {
    var inp = currentInput();
    var res = calcMortgage(inp);

    /* dynamic extra label */
    var extraLabel = $('#pn-extra-label');
    if (extraLabel) extraLabel.textContent = res.frequency === 'biweekly' ? 'Extra per biweekly payment' : 'Extra monthly payment';
    var freqBadge = $('#pn-freq-badge');
    if (freqBadge) freqBadge.textContent = res.frequency === 'biweekly' ? 'Biweekly' : 'Monthly';
    setText('#pn-loan-summary', fmtUsd(res.principal) + ' · ' + fmtPct(res.rate) + ' · ' + res.years + ' years · first payment ' + monthText(res.start));

    setText('#pn-payment', res.frequency === 'biweekly' ? fmtUsd2(res.biweeklyPayment) : fmtUsd2(res.monthlyPayment));
    setData('#pn-payment', Math.round((res.frequency === 'biweekly' ? res.biweeklyPayment : res.monthlyPayment) * 100) / 100);
    setText('#pn-payment-label', res.frequency === 'biweekly' ? 'Biweekly principal & interest' : 'Monthly principal & interest');

    var accelText;
    if (res.frequency === 'biweekly') {
      accelText = fmtUsd2(res.accelPayment) + ' every 2 weeks' + (res.extra > 0 ? ' (incl. ' + fmtUsd(res.extra) + ' extra)' : '') + ' = ' + fmtUsd(Math.round(res.accelMonthlyEquivalent)) + '/mo';
    } else if (res.extra > 0) {
      accelText = fmtUsd2(res.accelPayment) + '/mo (' + fmtUsd2(res.monthlyPayment) + ' + ' + fmtUsd(res.extra) + ' extra)';
    } else {
      accelText = fmtUsd2(res.monthlyPayment) + '/mo (no extra)';
    }
    setText('#pn-accel-payment', accelText);

    setText('#pn-baseline-payoff-date', res.basePayoffText);
    setText('#pn-payoff-date', res.accelPayoffText);
    setData('#pn-payoff-date', res.accelPayoffText);

    var monthsText = res.monthsSaved > 0 ? durationText(res.monthsSaved) + ' sooner' : 'On schedule';
    setText('#pn-months-saved', monthsText);
    setData('#pn-months-saved', res.monthsSaved);

    setText('#pn-interest-saved', fmtUsd(res.interestSaved));
    setData('#pn-interest-saved', Math.round(res.interestSaved));
    setText('#pn-baseline-interest', fmtUsd(res.baselineInterest));
    setData('#pn-baseline-interest', Math.round(res.baselineInterest));
    setText('#pn-new-interest', fmtUsd(res.newInterest));
    setData('#pn-new-interest', Math.round(res.newInterest));
    setText('#pn-total-paid', fmtUsd(res.newTotalPaid));
    setData('#pn-total-paid', Math.round(res.newTotalPaid));

    setText('#pn-escrow', fmtUsd2(res.monthlyEscrow) + '/mo');
    setText('#pn-total-monthly', fmtUsd2(res.totalMonthly) + '/mo');
    setText('#pn-total-monthly-accel', fmtUsd2(res.totalMonthlyAccel) + '/mo');

    var verdict;
    if (!res.hasExtra) {
      verdict = 'Your loan pays off on schedule in ' + res.basePayoffText + '. Add an extra monthly payment, a yearly lump sum, or switch to biweekly to see how much time and interest you can cut.';
    } else if (res.frequency === 'biweekly') {
      verdict = 'Paying half your monthly payment every two weeks (26 payments a year) pays off the loan in ' + res.accelPayoffText + ' — ' + durationText(res.monthsSaved) + ' sooner — and saves ' + fmtUsd(res.interestSaved) + ' in interest.';
    } else {
      verdict = 'With your extra payments, the loan is paid off in ' + res.accelPayoffText + ' — ' + durationText(res.monthsSaved) + ' sooner — and you save ' + fmtUsd(res.interestSaved) + ' in interest.';
    }
    if (res.onceLump > 0) verdict += ' Includes a one-time ' + fmtUsd(res.onceLump) + ' lump sum at payment #' + res.onceMonth + '.';
    if (res.annualLump > 0) verdict += ' Includes a ' + fmtUsd(res.annualLump) + ' lump sum every ' + MONTHS[res.annualMonth - 1] + '.';
    setText('#pn-verdict', verdict);

    /* year table */
    var tbody = $('#pn-year-rows');
    if (tbody) {
      var html = '';
      res.rows.forEach(function (row) {
        var accelCell = row.accel > 0.5 ? fmtUsd(row.accel) : 'Paid off';
        var aheadCell = row.ahead > 0.5 ? fmtUsd(row.ahead) : '—';
        html += '<tr class="pn-year-row" data-year="' + row.year + '">' +
          '<td>Year ' + row.year + ' <span class="yr-cal">(' + row.calendarYear + ')</span></td>' +
          '<td class="num">' + fmtUsd(row.baseline) + '</td>' +
          '<td class="num' + (row.accel > 0.5 ? '' : ' paid-off') + '">' + accelCell + '</td>' +
          '<td class="num">' + aheadCell + '</td>' +
          '</tr>';
      });
      tbody.innerHTML = html;
    }
    setText('#pn-row-count', 'Year-by-year balance · ' + res.rows.length + ' rows');

    return res;
  }

  /* ---------- URL query ---------- */
  function setQuery() {
    if (window.history && history.replaceState) {
      var p = new URLSearchParams();
      var f = $('input[name="pn-freq"]:checked');
      p.set('freq', f ? f.value : 'monthly');
      [['principal', '#pn-principal'], ['rate', '#pn-rate'], ['term', '#pn-term'], ['start', '#pn-start'],
       ['extra', '#pn-extra'], ['annualLump', '#pn-annual-lump'], ['annualMonth', '#pn-annual-month'],
       ['onceLump', '#pn-once-lump'], ['onceMonth', '#pn-once-month'], ['tax', '#pn-tax'], ['insurance', '#pn-insurance']
      ].forEach(function (kv) { var el = $(kv[1]); if (el && el.value !== '') p.set(kv[0], el.value); });
      history.replaceState(null, '', location.pathname + '?' + p.toString());
    }
  }
  function applyQuery() {
    var p = new URLSearchParams(location.search);
    if (!p.has('principal') && !p.has('freq')) return;
    if (p.has('freq')) {
      var radio = $('input[name="pn-freq"][value="' + p.get('freq') + '"]');
      if (radio) radio.checked = true;
    }
    [['principal', '#pn-principal'], ['rate', '#pn-rate'], ['term', '#pn-term'], ['start', '#pn-start'],
     ['extra', '#pn-extra'], ['annualLump', '#pn-annual-lump'], ['annualMonth', '#pn-annual-month'],
     ['onceLump', '#pn-once-lump'], ['onceMonth', '#pn-once-month'], ['tax', '#pn-tax'], ['insurance', '#pn-insurance']
    ].forEach(function (kv) { var el = $(kv[1]); if (el && p.has(kv[0])) el.value = p.get(kv[0]); });
  }

  /* ---------- copy / toast ---------- */
  function copyText(text, msg) {
    var done = function () { toast(msg || 'Copied.'); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text, done); });
    } else fallbackCopy(text, done);
  }
  function fallbackCopy(text, done) {
    try {
      var ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select(); document.execCommand('copy'); document.body.removeChild(ta); done();
    } catch (e) { toast('Copy is not available in this browser.'); }
  }
  var toastTimer = null;
  function toast(msg) {
    var el = $('#toast'); if (!el) return;
    el.textContent = msg; el.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { el.hidden = true; }, 2200);
  }

  function summaryText() {
    var res = calcMortgage(currentInput());
    return 'PayoffNote — Mortgage Payoff Estimate\n' +
      'Loan ' + fmtUsd(res.principal) + ' · ' + fmtPct(res.rate) + ' · ' + res.years + ' years · starts ' + monthText(res.start) + '\n' +
      (res.frequency === 'biweekly' ? 'Biweekly payment ' + fmtUsd2(res.accelPayment) + ' every 2 weeks' : 'Monthly P&I ' + fmtUsd2(res.accelPayment) + ' (incl. extra)') + '\n' +
      'Payoff date ' + res.accelPayoffText + ' (baseline ' + res.basePayoffText + ') · ' + durationText(res.monthsSaved) + ' sooner\n' +
      'Interest saved ' + fmtUsd(res.interestSaved) + ' · Total interest ' + fmtUsd(res.newInterest) + ' (baseline ' + fmtUsd(res.baselineInterest) + ')\n' +
      'Escrow ' + fmtUsd2(res.monthlyEscrow) + '/mo · Total monthly payment ' + fmtUsd2(res.totalMonthlyAccel) + '/mo\n' +
      'Estimate only — not financial, tax or legal advice.';
  }

  /* ---------- promo slots ---------- */
  function renderSlots() {
    var pr = CFG.promoCard || {};
    var prSlot = document.getElementById('promo-slot');
    if (prSlot) {
      if (pr.enabled && pr.url) {
        prSlot.hidden = false;
        prSlot.setAttribute('data-slot-state', 'active');
        var bullets = Array.isArray(pr.bullets) && pr.bullets.length
          ? '<ul class="promo-bullets">' + pr.bullets.map(function (b) { return '<li>' + esc(b) + '</li>'; }).join('') + '</ul>' : '';
        prSlot.innerHTML =
          '<aside class="promo-card" id="promo-card" aria-label="' + esc(pr.title || 'Recommended product') + '">' +
            '<div class="promo-body">' +
              '<span class="promo-kicker">' + esc(pr.kicker || '') + '</span>' +
              '<h3 class="promo-title">' + esc(pr.title || '') + '</h3>' +
              '<p class="promo-desc">' + esc(pr.description || '') + '</p>' + bullets +
              (pr.note ? '<p class="promo-note">' + esc(pr.note) + '</p>' : '') +
            '</div>' +
            '<div class="promo-action"><a class="btn btn-primary" id="promo-cta" href="' + esc(pr.url) + '" target="_blank" rel="' + esc(pr.rel || 'noopener') + '">' + esc(pr.ctaLabel || 'View') + '</a></div>' +
          '</aside>';
      } else {
        prSlot.hidden = true; prSlot.setAttribute('data-slot-state', 'off'); prSlot.innerHTML = '';
      }
    }
    var cr = CFG.crossLink || {};
    var crSlot = document.getElementById('cross-slot');
    if (crSlot) {
      if (cr.enabled && cr.url) {
        crSlot.hidden = false;
        crSlot.innerHTML = '<a class="cross-link" id="cross-link" href="' + esc(cr.url) + '" target="_blank" rel="noopener">' + esc(cr.label || '') + ' →</a>';
      } else { crSlot.hidden = true; crSlot.innerHTML = ''; }
    }
  }

  function init() {
    if (!$('#pn-form')) return;
    renderSlots();
    applyQuery();
    var form = $('#pn-form');
    form.addEventListener('submit', function (e) { e.preventDefault(); render(); setQuery(); });
    form.addEventListener('input', function () { render(); setQuery(); });
    form.addEventListener('change', function () { render(); setQuery(); });
    $all('.chip-btn[data-principal]').forEach(function (b) {
      b.addEventListener('click', function () { $('#pn-principal').value = b.getAttribute('data-principal'); render(); setQuery(); });
    });
    $all('.chip-btn[data-rate]').forEach(function (b) {
      b.addEventListener('click', function () { $('#pn-rate').value = b.getAttribute('data-rate'); render(); setQuery(); });
    });
    $all('.chip-btn[data-extra]').forEach(function (b) {
      b.addEventListener('click', function () { $('#pn-extra').value = b.getAttribute('data-extra'); render(); setQuery(); });
    });
    $all('.freq-option').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var val = btn.getAttribute('data-freq');
        var radio = $('input[name="pn-freq"][value="' + val + '"]');
        if (radio) radio.checked = true;
        render(); setQuery();
      });
    });
    var reset = $('#pn-reset');
    if (reset) reset.addEventListener('click', function () {
      setTimeout(function () { render(); setQuery(); toast('Reset to the example loan.'); }, 0);
    });
    var copyBtn = $('#pn-copy');
    if (copyBtn) copyBtn.addEventListener('click', function () { copyText(summaryText(), 'Summary copied.'); });
    var linkBtn = $('#pn-link');
    if (linkBtn) linkBtn.addEventListener('click', function () { setQuery(); copyText(location.href.split('#')[0], 'Link copied.'); });
    var viewBtn = $('#pn-view-ledger');
    if (viewBtn) viewBtn.addEventListener('click', function () { var s = $('#schedule'); if (s && s.scrollIntoView) s.scrollIntoView({ behavior: 'smooth' }); });

    render();
  }

  window.PayoffNote = {
    POLICY: POLICY,
    monthlyPayment: monthlyPayment,
    calcMortgage: calcMortgage,
    durationText: durationText,
    fmtUsd: fmtUsd,
    fmtUsd2: fmtUsd2
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
