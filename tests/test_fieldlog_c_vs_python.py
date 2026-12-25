"""Build the firmware's fieldlog.h with Monocypher on this computer and check that, for the same key and
readings, it produces exactly the chain value and signature that fieldlog.py produces and verifies."""
import hashlib, json, os, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT); import fieldlog as fl
M = os.path.join(ROOT, 'firmware', 'lib', 'monocypher')
exe = os.path.join(tempfile.mkdtemp(), 'fl_test')
subprocess.run(['cc', '-O2', '-std=c99', '-Wall', '-I', M, '-I', os.path.join(ROOT, 'firmware', 'include'), os.path.join(HERE, 'fieldlog_host_test.c'),
                os.path.join(M, 'monocypher.c'), os.path.join(M, 'monocypher-ed25519.c'), '-o', exe], check=True)
seed = hashlib.sha256(b'twin-point demo node key, not secret').digest()
batches = fl.demo_log(seed, days=3)
bits = lambda x: '%08x' % struct.unpack('<I', struct.pack('<f', x))[0]
fails = 0
for b in batches[:40] + batches[-5:]:
    recs = [tuple(r) for r in b['tilt']]
    inp = '\n'.join([seed.hex(), b['device'], b['chain_prev']] + [' '.join([str(r[0]), str(r[1])] + [bits(v) for v in r[2:8]] + [str(r[8]), str(r[9])]) for r in recs]) + '\n'
    pk, head, sig = subprocess.run([exe], input=inp, capture_output=True, text=True, check=True).stdout.split()
    same = head == b['chain_head'] and sig == b['sig']
    ok, _, probs = fl.verify([dict(b, chain_head=head, sig=sig)], pk)
    fails += (not same) or (not ok)
print(f'{45 - fails}/45 batches: C firmware code and Python give identical chain values and signatures, and Python verifies them')
sys.exit(1 if fails else 0)
