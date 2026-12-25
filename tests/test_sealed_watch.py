"""Tamper tests for the sealed structural evidence record (needs a seal.json from satellite-evidence-seal).
    python tests/test_sealed_watch.py SEAL.json [SEAL_TOOL]"""
import copy, hashlib, json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, ROOT)
import fieldlog as fl
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
SEAL = sys.argv[1]; PY = sys.executable; SW = os.path.join(ROOT, 'sealed_watch.py'); d = tempfile.mkdtemp()
seed = hashlib.sha256(b'twin-point demo node key, not secret').digest()
pub = Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
log = fl.demo_log(seed, days=40); json.dump(log, open(f'{d}/log.json', 'w')); json.dump(fl.SITE, open(f'{d}/site.json', 'w'))
open(f'{d}/issuer.pem', 'wb').write(Ed25519PrivateKey.generate().private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
subprocess.run([PY, SW, 'make', '--log', f'{d}/log.json', '--node-pubkey', pub, '--site', f'{d}/site.json', '--seal', SEAL, '--key', f'{d}/issuer.pem', '--out', f'{d}/rec.json'], check=True, capture_output=True)
def run(rec=None, logf=None, seal=None):
    r = subprocess.run([PY, SW, 'verify', rec or f'{d}/rec.json', '--log', logf or f'{d}/log.json', '--seal', seal or SEAL, '--node-pubkey', pub], capture_output=True, text=True)
    return 'NOT VERIFIED' not in r.stdout and r.returncode == 0, [l[5:] for l in r.stdout.splitlines() if l.startswith('FAIL ')]
def write(name, obj): p = f'{d}/{name}'; json.dump(obj, open(p, 'w')); return p
L = json.load(open(f'{d}/log.json')); R = json.load(open(f'{d}/rec.json')); S = json.load(open(SEAL))
rec_edit = copy.deepcopy(R); rec_edit['record']['summary']['accepted'] += 1
rec_pass = copy.deepcopy(R); rec_pass['record']['passes'][3]['accepted'] = True
seal_edit = copy.deepcopy(S); seal_edit['seal']['summary']['median_velocity_mm_per_year'] = -50.0
cases = [('untouched record', {}, True),
         ('last 3 hours of readings cut off the end of the log', dict(logf=write('trunc.json', L[:-3])), False),
         ('one reading edited in the log', dict(logf=write('edit.json', [dict(b, tilt=[[*r[:2], r[2] + 0.01, *r[3:]] if i == 0 else r for i, r in enumerate(b['tilt'])]) if j == 50 else b for j, b in enumerate(L)])), False),
         ('record summary edited (one more accepted pass)', dict(rec=write('rec1.json', rec_edit)), False),
         ('a rejected pass marked accepted in the record', dict(rec=write('rec2.json', rec_pass)), False),
         ('a different satellite seal supplied', dict(seal=write('seal2.json', seal_edit)), False)]
ok_all = True
for name, kw, expect in cases:
    ok, fails = run(**kw); good = ok == expect; ok_all &= good
    print(f"{'OK ' if good else 'BAD'} {name}: {'verified' if ok else 'rejected'}" + (f" ({fails[0]})" if fails else ''))
sys.exit(0 if ok_all else 1)
