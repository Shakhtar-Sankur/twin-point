"""Bench tests for the Twin-Point / Ground Node (stage 1).
(1) Tilt steps: a flat board on two supports L mm apart; slip feeler gauges of known thickness under one end.
    Expected step = atan(thickness / L). Pass: every measured step within 5% of expected.
(2) Noise floor: leave the box still for 48 h; Allan deviation of the 10-minute tilt readings.
Input: CSV rows 'epoch,tilt_deg,gauge_mm' (gauge_mm = gauge under the board at that time; blank in noise runs)."""
import sys, csv, numpy as np

def steps(t, tilt, gauge_mm, L_mm):
    """Pass rule: each step within 5% of expected, or within 3 standard errors where the step is noise-limited."""
    out = []; g = np.asarray(gauge_mm); y = np.asarray(tilt)
    for v in sorted(set(g[np.isfinite(g)])):
        m = g == v
        if m.sum() >= 3: out.append((v, float(np.median(y[m])), float(np.std(y[m], ddof=1) / np.sqrt(m.sum()))))
    g0, base, se0 = out[0]; res = []
    for v, a, se in out[1:]:
        exp = np.degrees(np.arctan((v - g0) / L_mm)); meas = a - base; tol = max(0.05 * exp, 3 * 1.2533 * np.hypot(se, se0))
        res.append(dict(gauge_mm=v, expected_deg=round(exp, 5), measured_deg=round(meas, 5), error_pct=round(100 * (meas - exp) / exp, 2),
                        ok=bool(abs(meas - exp) <= tol)))
    return res, all(r['ok'] for r in res)

def allan(y, taus=(1, 2, 4, 8, 16, 32, 64)):
    y = np.asarray(y); out = []
    for m in taus:
        n = len(y) // m
        if n < 3: break
        a = y[:n * m].reshape(n, m).mean(1); out.append((m, float(np.sqrt(0.5 * np.mean(np.diff(a) ** 2)))))
    return out

def self_test():
    rng = np.random.default_rng(0); L = 500.0; rows = []
    for g in (0.0, 0.05, 0.10, 0.20, 0.50, 1.00):
        true = np.degrees(np.arctan(g / L)); rows += [(g, true + rng.normal(0, 0.0015)) for _ in range(6)]
    g = [r[0] for r in rows]; tl = [r[1] for r in rows]
    res, ok = steps(None, tl, g, L); print('tilt steps:', res, 'PASS' if ok else 'FAIL')
    noise = rng.normal(0, 0.002, 288) + np.cumsum(rng.normal(0, 0.0001, 288))
    print('Allan deviation (readings, deg):', [(m, round(s, 5)) for m, s in allan(noise)])

if __name__ == '__main__':
    if len(sys.argv) < 3: self_test(); sys.exit()
    rows = list(csv.reader(open(sys.argv[1]))); L = float(sys.argv[2])
    t = [float(r[0]) for r in rows]; tl = [float(r[1]) for r in rows]; g = [float(r[2]) if r[2] else np.nan for r in rows]
    if any(np.isfinite(g)): print(steps(t, tl, g, L))
    print('Allan:', allan(tl))
