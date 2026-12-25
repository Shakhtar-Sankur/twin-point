"""Tamper tests for the Twin-Point signed field log. Each case changes one thing in a genuine log;
the verifier must reject every change and accept the untouched log."""
import copy, hashlib, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import fieldlog as fl
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

seed = hashlib.sha256(b'twin-point demo node key, not secret').digest()
pub = Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
good = fl.demo_log(seed, days=4)

def resign_all(batches, key_seed):
    """An attacker who re-signs the whole log with a different key."""
    out, prev = [], fl.ZERO
    for b in batches:
        nb = fl.sign_batch(key_seed, b['device'], [tuple(r) for r in b['tilt']], prev); out.append(nb); prev = bytes.fromhex(nb['chain_head'])
    return out

def edit_value(L):  L[10]['tilt'][2][2] += 0.05; return L                     # tilt changed by 0.05 deg
def delete_one(L):  del L[10]['tilt'][3]; return L                            # a reading removed
def reorder(L):     t = L[10]['tilt']; t[1], t[2] = t[2], t[1]; return L       # two readings swapped
def drop_batch(L):  del L[20]; return L                                        # an hour of readings removed
def flags(L):       L[30]['tilt'][0][9] ^= 2; return L                         # a disturbance flag flipped
def header(L):      L[5]['first'] += 1; return L                               # batch header changed
def time_shift(L):  L[7]['tilt'][4][1] += 600; return L                        # one timestamp moved
def forged(L):      return resign_all(L, hashlib.sha256(b'attacker key').digest())

cases = [('untouched log', lambda L: L, True), ('one tilt value edited (+0.05 deg)', edit_value, False),
         ('one reading deleted', delete_one, False), ('two readings swapped', reorder, False),
         ('one whole upload batch removed', drop_batch, False), ('a disturbance flag flipped', flags, False),
         ('a batch header changed', header, False), ('one timestamp moved by 10 min', time_shift, False),
         ('whole log re-signed with another key', forged, False)]
ok_all = True
for name, f, expect in cases:
    ok, _, probs = fl.verify(f(copy.deepcopy(good)), pub)
    good_result = ok == expect; ok_all &= good_result
    print(f"{'OK ' if good_result else 'BAD'} {name}: {'accepted' if ok else 'rejected'}" + (f" ({probs[0]})" if probs else ''))
print('note: cutting readings off the END of a log cannot be seen from the log alone; the evidence record pins the last chain value, which catches it')
sys.exit(0 if ok_all else 1)
