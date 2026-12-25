"""Twin-Point signed field log: verify a node's uploads and decide, for every satellite pass, whether the
reflector's reading is usable (corrected for its own tilt) or must be rejected (disturbed, missing, broken record).

    python fieldlog.py verify LOG.json --pubkey HEX
    python fieldlog.py passes LOG.json --pubkey HEX --site sites.json [--out passes.json]
    python fieldlog.py demo OUTDIR          # writes a signed synthetic two-year log and runs both steps

LOG.json is a list of upload batches exactly as the firmware sends them:
    {"device": "...", "first": s0, "last": s1, "chain_prev": hex, "chain_head": hex, "sig": hex,
     "tilt": [[seq, t, ax, ay, sx, sy, tempC, rh, mv, flags], ...]}
Packing, chain and signature are byte-for-byte the same as firmware/include/fieldlog.h.
"""
import argparse, hashlib, json, os, struct, sys
import numpy as np

MAGIC = b'TWINPOINT-LOG-v1'
ZERO = bytes(64)

def f32(x):                                   # the firmware stores float32: round the same way here
    return struct.unpack('<f', struct.pack('<f', float(x)))[0]

def pack(r):
    seq, t, ax, ay, sx, sy, tc, rh, mv, fl = r
    return struct.pack('<IIffffffHB', int(seq), int(t), ax, ay, sx, sy, tc, rh, int(mv), int(fl))

def chain(prev, recs):
    h = bytes(prev)
    for r in recs: h = hashlib.sha512(h + pack(r)).digest()
    return h

def batch_msg(device, first, last, prev, head):
    d = device.encode()[:32].ljust(32, b'\0')
    return MAGIC + d + struct.pack('<II', first, last) + prev + head

def sign_batch(secret_seed, device, recs, prev):
    """Python twin of fl_sign_batch (used for tests and the synthetic demo)."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = Ed25519PrivateKey.from_private_bytes(secret_seed)
    head = chain(prev, recs)
    msg = batch_msg(device, recs[0][0] if recs else 0, recs[-1][0] if recs else 0, prev, head)
    return dict(device=device, first=recs[0][0] if recs else 0, last=recs[-1][0] if recs else 0,
                chain_prev=prev.hex(), chain_head=head.hex(), sig=k.sign(msg).hex(), tilt=[list(r) for r in recs])

def verify(batches, pubkey_hex):
    """Returns (ok, records, problems). Checks every signature, every chain value, the links between batches
    and that sequence numbers run without gaps or repeats."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
    problems, out = [], []
    prev_head, prev_last = None, None
    for i, b in enumerate(batches):
        recs = [tuple(r) for r in b['tilt']]
        prev, head = bytes.fromhex(b['chain_prev']), bytes.fromhex(b['chain_head'])
        if chain(prev, recs) != head: problems.append(f'batch {i}: readings do not match the chain (edited, removed or reordered)')
        try: pub.verify(bytes.fromhex(b['sig']), batch_msg(b['device'], b['first'], b['last'], prev, head))
        except Exception: problems.append(f'batch {i}: signature invalid (not from this node, or the batch header was changed)')
        if recs and (recs[0][0] != b['first'] or recs[-1][0] != b['last']): problems.append(f'batch {i}: first/last sequence numbers do not match its readings')
        if prev_head is not None and prev != prev_head: problems.append(f'batch {i}: does not continue from batch {i - 1} (a batch is missing or was replaced)')
        seqs = [r[0] for r in recs]
        if any(b2 != a2 + 1 for a2, b2 in zip(seqs, seqs[1:])): problems.append(f'batch {i}: sequence numbers skip or repeat inside the batch')
        if prev_last is not None and seqs and seqs[0] != prev_last + 1: problems.append(f'batch {i}: sequence numbers do not continue from batch {i - 1}')
        prev_head, prev_last = head, (seqs[-1] if seqs else prev_last)
        out += recs
    return not problems, out, problems

def passes_report(recs, site, window_s=300, step_deg=0.05, ok_std_deg=0.02):
    """For every Sentinel-1 pass in the log period: readings within +/- window_s of the pass time, flagged 1 by the node.
    accepted  -> tilt correction (mm along the line of sight) from the reflector's own measured tilt
    rejected  -> reason: no reading, knock flag, unsteady during the pass, or a step since the baseline"""
    import twinpoint as tp
    u = {k: tp.los_unit(site['heading_deg'][k], site['incidence_deg'][k]) for k in ('asc', 'dsc')}
    t = np.array([r[1] for r in recs]); ax = np.array([r[2] for r in recs]); ay = np.array([r[3] for r in recs])
    sx = np.array([r[4] for r in recs]); fl = np.array([r[9] for r in recs])
    base_x, base_y = np.median(ax[:12]), np.median(ay[:12])          # installation baseline: first two hours
    out = []
    for orbit in ('asc', 'dsc'):
        ref, period = site['pass_ref'][orbit], site['pass_period_s']
        k0, k1 = int(np.ceil((t.min() - ref) / period)), int(np.floor((t.max() - ref) / period))
        for k in range(k0, k1 + 1):
            tp_ = ref + k * period; m = np.abs(t - tp_) <= window_s
            row = dict(orbit=orbit, pass_utc=int(tp_), readings=int(m.sum()))
            if not m.any(): row.update(accepted=False, reason='no reading within the pass window')
            elif (fl[m] & 2).any(): row.update(accepted=False, reason='node flagged a knock or disturbance')
            elif sx[m].max() > ok_std_deg: row.update(accepted=False, reason='reflector unsteady during the pass (wind or vibration)')
            else:
                dx, dy = float(np.mean(ax[m]) - base_x), float(np.mean(ay[m]) - base_y)
                if max(abs(dx), abs(dy)) > 10 * step_deg: row.update(accepted=False, reason='tilt has stepped since installation: re-survey the mount')
                else:
                    corr = tp.tilt_correction_mm(np.deg2rad(dx), np.deg2rad(dy), site['apex_height_m'], u[orbit])
                    row.update(accepted=True, tilt_deg=[round(dx, 5), round(dy, 5)], correction_mm=round(corr, 3))
            out.append(row)
    return sorted(out, key=lambda r: r['pass_utc'])

# ------------------------------------------------------------------------------------------------ demo
SITE = dict(name='demo pier', heading_deg=dict(asc=-12.0, dsc=-168.0), incidence_deg=dict(asc=39.0, dsc=41.0),
            pass_ref=dict(asc=1735689600 + 12 * 3600 + 1800, dsc=1735689600 + 3600 * 0 + 1600), pass_period_s=12 * 86400,
            apex_height_m=0.55)

def demo_log(seed_bytes, days=60, seed=7):
    """Node on a pier for 60 days: daily thermal tilt cycle, readings every 10 min, uploads hourly, plus three events:
    a knock (+0.3 deg) during the 4th descending pass, wind during the 2nd ascending pass,
    and the node offline (no power) around the 4th ascending pass."""
    rng = np.random.default_rng(seed); t0 = 1735689600; recs = []
    P = SITE['pass_period_s']; pas = {o: [SITE['pass_ref'][o] + k * P for k in range(6)] for o in ('asc', 'dsc')}
    knock_t, wind_t, off_t = pas['dsc'][3], pas['asc'][1], pas['asc'][3]
    for i in range(days * 144):
        t = t0 + i * 600
        if abs(t - off_t) <= 3600: continue                                  # node offline: no readings taken
        th = 0.004 * np.sin(2 * np.pi * (t % 86400) / 86400)                   # daily thermal tilt, deg
        knock = 0.3 if t >= knock_t - 120 else 0.0
        windy = abs(t - wind_t) <= 300
        sd = 0.04 if windy else 0.002
        ax = 0.01 + th + knock + rng.normal(0, 0.0008 + (0.03 if windy else 0)); ay = -0.02 + 0.5 * th + rng.normal(0, 0.0008)
        flags = 1 if any(abs(t - x) <= 300 for o in pas for x in pas[o]) else 0
        if abs(t - knock_t) <= 300: flags |= 2
        recs.append((len(recs) + 1, t, f32(ax), f32(ay), f32(sd), f32(0.002), f32(28 + 4 * np.sin(2 * np.pi * i / 144 / 30)), f32(70.0), 3900, flags))
    batches, prev = [], ZERO
    for j in range(0, len(recs), 6):
        b = sign_batch(seed_bytes, 'TP-DEMO-001', recs[j:j + 6], prev); batches.append(b); prev = bytes.fromhex(b['chain_head'])
    return batches

def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest='cmd', required=True)
    v = sp.add_parser('verify'); v.add_argument('log'); v.add_argument('--pubkey', required=True)
    p = sp.add_parser('passes'); p.add_argument('log'); p.add_argument('--pubkey', required=True); p.add_argument('--site', required=True); p.add_argument('--out')
    d = sp.add_parser('demo'); d.add_argument('outdir')
    a = ap.parse_args()
    if a.cmd == 'demo':
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives import serialization
        os.makedirs(a.outdir, exist_ok=True); seed = hashlib.sha256(b'twin-point demo node key, not secret').digest()
        pub = Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        json.dump(demo_log(seed), open(os.path.join(a.outdir, 'log.json'), 'w'))
        json.dump(SITE, open(os.path.join(a.outdir, 'site.json'), 'w'), indent=1)
        open(os.path.join(a.outdir, 'node_pubkey.txt'), 'w').write(pub + '\n')
        print('demo log written; node public key', pub); return
    batches = json.load(open(a.log)); ok, recs, problems = verify(batches, a.pubkey)
    print(('PASS' if ok else 'FAIL') + f' field log: {len(batches)} signed batches, {len(recs)} readings')
    for x in problems[:20]: print('  ' + x)
    if a.cmd == 'passes':
        if not ok: print('passes not evaluated: the field log failed verification'); sys.exit(1)
        rows = passes_report(recs, json.load(open(a.site)))
        acc = sum(r['accepted'] for r in rows); print(f'{len(rows)} satellite passes: {acc} accepted with tilt correction, {len(rows) - acc} rejected')
        for r in rows: print(f"  {r['orbit']} {r['pass_utc']} " + (f"accepted, correction {r['correction_mm']:+.3f} mm" if r['accepted'] else f"rejected: {r['reason']}"))
        if a.out: json.dump(rows, open(a.out, 'w'), indent=1)
    sys.exit(0 if ok else 1)

if __name__ == '__main__':
    main()
