// Regressione lineare (OLS) con p-value, senza dipendenze.
"use strict";

const Stats = (() => {
  function lgamma(x) {
    const c = [76.18009172947146, -86.50532032941677, 24.01409824083091,
      -1.231739572450155, 0.1208650973866179e-2, -0.5395239384953e-5];
    let y = x, tmp = x + 5.5;
    tmp -= (x + 0.5) * Math.log(tmp);
    let ser = 1.000000000190015;
    for (const ci of c) ser += ci / ++y;
    return -tmp + Math.log(2.5066282746310005 * ser / x);
  }

  function betacf(a, b, x) {
    const MAXIT = 200, EPS = 3e-14, FPMIN = 1e-300;
    let qab = a + b, qap = a + 1, qam = a - 1, c = 1, d = 1 - qab * x / qap;
    if (Math.abs(d) < FPMIN) d = FPMIN;
    d = 1 / d;
    let h = d;
    for (let m = 1; m <= MAXIT; m++) {
      const m2 = 2 * m;
      let aa = m * (b - m) * x / ((qam + m2) * (a + m2));
      d = 1 + aa * d; if (Math.abs(d) < FPMIN) d = FPMIN;
      c = 1 + aa / c; if (Math.abs(c) < FPMIN) c = FPMIN;
      d = 1 / d; h *= d * c;
      aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2));
      d = 1 + aa * d; if (Math.abs(d) < FPMIN) d = FPMIN;
      c = 1 + aa / c; if (Math.abs(c) < FPMIN) c = FPMIN;
      d = 1 / d;
      const del = d * c;
      h *= del;
      if (Math.abs(del - 1) < EPS) break;
    }
    return h;
  }

  // funzione beta incompleta regolarizzata I_x(a, b)
  function ibeta(x, a, b) {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    const bt = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log(1 - x));
    return x < (a + 1) / (a + b + 2) ? bt * betacf(a, b, x) / a : 1 - bt * betacf(b, a, 1 - x) / b;
  }

  // p-value bilaterale della t di Student
  function tPValue(t, dof) {
    return ibeta(dof / (dof + t * t), dof / 2, 0.5);
  }

  function invert(m) {
    const n = m.length;
    const a = m.map((r, i) => [...r, ...Array.from({ length: n }, (_, j) => (i === j ? 1 : 0))]);
    for (let i = 0; i < n; i++) {
      let p = i;
      for (let r = i + 1; r < n; r++) if (Math.abs(a[r][i]) > Math.abs(a[p][i])) p = r;
      [a[i], a[p]] = [a[p], a[i]];
      const piv = a[i][i];
      if (Math.abs(piv) < 1e-12) return null;
      for (let j = 0; j < 2 * n; j++) a[i][j] /= piv;
      for (let r = 0; r < n; r++) {
        if (r === i) continue;
        const f = a[r][i];
        for (let j = 0; j < 2 * n; j++) a[r][j] -= f * a[i][j];
      }
    }
    return a.map((r) => r.slice(n));
  }

  // y ~ b0 + b1 * x1 (+ b2 * x2). Ritorna coefficienti, errori standard, p-value di b1.
  function ols(y, x1, x2) {
    const n = y.length;
    const X = y.map((_, i) => (x2 ? [1, x1[i], x2[i]] : [1, x1[i]]));
    const k = X[0].length;
    const dof = n - k;
    if (dof <= 0) return null;
    const XtX = Array.from({ length: k }, (_, i) => Array.from({ length: k }, (_, j) =>
      X.reduce((s, r) => s + r[i] * r[j], 0)));
    const inv = invert(XtX);
    if (!inv) return null;
    const Xty = Array.from({ length: k }, (_, i) => X.reduce((s, r, idx) => s + r[i] * y[idx], 0));
    const beta = inv.map((r) => r.reduce((s, v, j) => s + v * Xty[j], 0));
    const resid = y.map((v, i) => v - X[i].reduce((s, xv, j) => s + xv * beta[j], 0));
    const s2 = resid.reduce((s, r) => s + r * r, 0) / dof;
    const se = inv.map((r, i) => Math.sqrt(Math.max(s2 * r[i], 0)));
    const t = se[1] > 0 ? beta[1] / se[1] : NaN;
    return { beta, se, p: Number.isFinite(t) ? tPValue(Math.abs(t), dof) : NaN, n, dof };
  }

  function median(a) {
    const s = a.filter(Number.isFinite).sort((x, y) => x - y);
    if (!s.length) return NaN;
    const m = s.length >> 1;
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  }

  return { ols, median, tPValue };
})();

if (typeof module !== "undefined") module.exports = Stats;
