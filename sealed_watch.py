"""Sealed Structural Watch: one signed record joining a Twin-Point node's field log, its per-pass decisions and a
Satellite Evidence Seal, so the whole chain from sensor to radar result can be checked by anyone.

    python sealed_watch.py make   --log LOG.json --node-pubkey HEX --site SITE.json --seal SEAL.json --key ISSUER.pem --out RECORD.json
    python sealed_watch.py verify RECORD.json --log LOG.json --seal SEAL.json [--node-pubkey HEX] [--trusted-key FINGERPRINT]
                                  [--seal-tool PATH/seal.py]

What "verify" checks
  1. The record's signature, and (with --trusted-key) that the issuer is the expected one.
  2. The field log: every batch signature from the node's key, every chain value, no gaps, and that the log ends
     exactly at the chain value pinned in the record (so readings cut off the end are caught too).
  3. The per-pass decisions are recomputed from the log and are identical to the sealed ones.
  4. The satellite seal file is byte-identical to the one sealed; with --seal-tool, its own offline checks also run.
  5. The decision code (fieldlog.py, twinpoint.py, sealed_watch.py) is identical to the sealed version.
"""
import argparse, base64, datetime as dt, hashlib, json, os, subprocess, sys
import fieldlog as fl

SCHEMA = 'sealed-structural-watch/0.1'
HERE = os.path.dirname(os.path.abspath(__file__))
CODE = ['fieldlog.py', 'twinpoint.py', 'sealed_watch.py']

def canon(o): return json.dumps(o, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()
def sha(b): return hashlib.sha256(b).hexdigest()
def code_hashes(): return {f: sha(open(os.path.join(HERE, f), 'rb').read()) for f in CODE}
def fingerprint(pub_raw):
    h = sha(pub_raw)[:32]; return ':'.join(h[i:i + 4] for i in range(0, 32, 4))

def summarise_log(batches, pubkey):
    ok, recs, problems = fl.verify(batches, pubkey)
    return ok, problems, recs, dict(batches=len(batches), readings=len(recs), first_seq=recs[0][0] if recs else None,
                                    last_seq=recs[-1][0] if recs else None, final_chain_head=batches[-1]['chain_head'] if batches else None,
                                    sha256=sha(canon(batches)))

def seal_summary(path):
    raw = open(path, 'rb').read(); doc = json.loads(raw); s = doc['seal']
    return dict(file_sha256=sha(raw), schema=s.get('schema'), frame=s.get('frame'), window=s.get('window'),
                velocity_sha256=s['outputs']['velocity_um_per_year']['sha256'],
                issuer_fingerprint=fingerprint(base64.b64decode(s['issuer_public_key_ed25519'])))

def make(a):
    from cryptography.hazmat.primitives import serialization
    batches = json.load(open(a.log)); site = json.load(open(a.site))
    ok, problems, recs, logsum = summarise_log(batches, a.node_pubkey)
    if not ok: sys.exit('field log failed verification:\n  ' + '\n  '.join(problems[:10]))
    rows = fl.passes_report(recs, site)
    reasons = {}
    for r in rows:
        if not r['accepted']: reasons[r['reason']] = reasons.get(r['reason'], 0) + 1
    body = dict(schema=SCHEMA, created_utc=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                node=dict(device=batches[0]['device'], public_key_ed25519=a.node_pubkey), site=site, field_log=logsum,
                passes=rows, passes_sha256=sha(canon(rows)),
                summary=dict(passes=len(rows), accepted=sum(r['accepted'] for r in rows), rejected=reasons),
                satellite_seal=seal_summary(a.seal), code_sha256=code_hashes())
    k = serialization.load_pem_private_key(open(a.key, 'rb').read(), None)
    pub = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    body['issuer_public_key_ed25519'] = base64.b64encode(pub).decode()
    rec = dict(record=body, signature_ed25519=base64.b64encode(k.sign(canon(body))).decode())
    with open(a.out, 'w') as f: json.dump(rec, f, indent=1)
    print(f"sealed {a.out}: {logsum['readings']} readings, {len(rows)} passes ({body['summary']['accepted']} accepted), issuer {fingerprint(pub)}")

def verify(a):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    doc = json.load(open(a.record)); r = doc['record']; rep = []
    pub = base64.b64decode(r['issuer_public_key_ed25519'])
    try: Ed25519PublicKey.from_public_bytes(pub).verify(base64.b64decode(doc['signature_ed25519']), canon(r)); sig_ok = True
    except Exception: sig_ok = False
    rep.append(('record signature valid', sig_ok)); print('issuer key fingerprint', fingerprint(pub))
    if a.trusted_key: rep.append(('signed by the trusted issuer', fingerprint(pub) == a.trusted_key.strip().lower()))
    node_key = r['node']['public_key_ed25519']
    if a.node_pubkey: rep.append(('node key is the registered one', node_key == a.node_pubkey.strip().lower()))
    batches = json.load(open(a.log)); ok, problems, recs, logsum = summarise_log(batches, node_key)
    rep.append(('field log: every batch signed by the node, chain unbroken, no gaps', ok))
    rep.append(('field log ends exactly where the record says (nothing cut off the end)', logsum['final_chain_head'] == r['field_log']['final_chain_head'] and logsum['last_seq'] == r['field_log']['last_seq']))
    rep.append(('field log byte-identical to the sealed one', logsum['sha256'] == r['field_log']['sha256']))
    if ok: rep.append(('per-pass decisions recomputed and identical', sha(canon(fl.passes_report(recs, r['site']))) == r['passes_sha256']))
    s = seal_summary(a.seal); rep.append(('satellite seal file byte-identical to the sealed one', s['file_sha256'] == r['satellite_seal']['file_sha256']))
    if a.seal_tool:
        res = subprocess.run([sys.executable, a.seal_tool, 'verify', a.seal, '--offline'], capture_output=True, text=True)
        rep.append(('satellite seal passes its own offline checks', 'OFFLINE CHECKS PASSED' in res.stdout))
    rep.append(('decision code identical to the sealed version', code_hashes() == r['code_sha256']))
    for k, v in rep: print(('PASS ' if v else 'FAIL ') + k)
    for x in problems[:10]: print('  ' + x)
    if all(v for _, v in rep): print('VERIFIED' + ('' if a.trusted_key else ' (issuer not checked: compare the fingerprint with the published one)'))
    else: print('NOT VERIFIED'); sys.exit(1)

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest='cmd', required=True)
    m = sp.add_parser('make')
    for x in ('--log', '--node-pubkey', '--site', '--seal', '--key', '--out'): m.add_argument(x, required=True)
    v = sp.add_parser('verify'); v.add_argument('record')
    for x in ('--log', '--seal'): v.add_argument(x, required=True)
    for x in ('--node-pubkey', '--trusted-key', '--seal-tool'): v.add_argument(x)
    a = ap.parse_args(); make(a) if a.cmd == 'make' else verify(a)
