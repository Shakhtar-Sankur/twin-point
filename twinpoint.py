"""Twin-Point Reflector: engineering calculator and self-correction software (v0.1, private).

A triangular trihedral corner reflector for Sentinel-1 (C band) with a tilt/vibration/temperature node inside its
base. The node measures the reflector's OWN attitude, so every satellite pass can be (1) corrected for the
reflector's own tilt, (2) certified or rejected if the reflector was disturbed, and (3) paired with the node
reading taken at the exact pass time (temperature, tilt), instead of a 12-day average."""
import numpy as np
LAM = 0.05547                                   # Sentinel-1 C-band wavelength (m)

def rcs_trihedral(a, lam=LAM):
    """Peak radar cross-section of a triangular trihedral with inner leg length a (m), in m^2."""
    return 4 * np.pi * a ** 4 / (3 * lam ** 2)

def los_precision_mm(a, sigma0_db, cell_m2, lam=LAM):
    """Phase noise from clutter in the same resolution cell: sigma_phi = 1/sqrt(2*SCR); returns (SCR dB, mm)."""
    scr = rcs_trihedral(a, lam) / (10 ** (sigma0_db / 10) * cell_m2)
    return 10 * np.log10(scr), lam / (4 * np.pi) * 1 / np.sqrt(2 * scr) * 1000

def los_unit(heading_deg, incidence_deg):
    """Unit vector from ground to satellite (east, north, up) for a right-looking SAR."""
    h, i = np.deg2rad(heading_deg), np.deg2rad(incidence_deg)
    look_az = h + np.pi / 2                     # right-looking: look direction 90 deg clockwise of heading
    return np.array([-np.sin(i) * np.sin(look_az), -np.sin(i) * np.cos(look_az), np.cos(i)])

def apex_shift(tilt_e_rad, tilt_n_rad, h_m):
    """Apex displacement (east, north, up) when the mount rotates about its base by small tilts.
    tilt_e: rotation that moves the apex east; tilt_n: moves it north."""
    return np.array([h_m * tilt_e_rad, h_m * tilt_n_rad, -h_m * (tilt_e_rad ** 2 + tilt_n_rad ** 2) / 2])

def tilt_correction_mm(tilt_e_rad, tilt_n_rad, h_m, u):
    """Line-of-sight change (mm, + towards satellite) caused only by the reflector's own tilt."""
    return float(apex_shift(tilt_e_rad, tilt_n_rad, h_m) @ u * 1000)

def disturbed(tilt_series_deg, step_deg=0.05, window=6):
    """Flag readings from the moment of a sudden change in mean tilt larger than step_deg (knocked, re-fixed, loosened).
    The change point is where the before/after median difference is largest, so the flag starts at the event."""
    t = np.asarray(tilt_series_deg); flags = np.zeros(len(t), bool)
    d = np.array([abs(np.median(t[k:k + window]) - np.median(t[k - window:k])) if window <= k <= len(t) - window else 0.0
                  for k in range(len(t))])
    if d.max() > step_deg: flags[int(np.argmax(d)):] = True
    return flags

def demo(seed=3):
    """Two years on a bridge pier: settlement trend, seasonal thermal tilt, one knock event; Sentinel-1 every 12 days."""
    rng = np.random.default_rng(seed)
    u = los_unit(-167.66, 39.0)                 # descending track over Kolkata (heading from the Abanamon data)
    h = 0.8                                     # apex height above the mount's rotation point (m)
    days = np.arange(0, 730, 12.0)
    settle = -6.0 * days / 365.25                                   # true vertical movement of the pier (mm/yr)
    temp = 29 + 6 * np.sin(2 * np.pi * days / 365.25) + rng.normal(0, 1.5, days.size)   # air temp at pass time
    tilt_e = 40e-6 * (temp - 29) / 6            # thermal tilt of the mount, rad
    tilt_n = np.zeros_like(days)
    knock = days >= 400; tilt_e = tilt_e + np.where(knock, 0.12 * np.pi / 180, 0)        # someone knocks it 0.12 deg
    true_los = settle * u[2]                                        # pier movement seen along the line of sight
    own = np.array([tilt_correction_mm(e, n, h, u) for e, n in zip(tilt_e, tilt_n)])
    _, prec = los_precision_mm(1.2, 0.0, 51)
    sat = true_los + own + rng.normal(0, prec, days.size)          # what the satellite measures at the apex
    corrected = sat - own
    flag = disturbed(np.rad2deg(tilt_e) + rng.normal(0, 0.002, days.size))
    def rate(y, m): A = np.vstack([days[m] / 365.25, np.ones(m.sum())]).T; return np.linalg.lstsq(A, y[m], rcond=None)[0][0]
    allm = np.ones(days.size, bool)
    return dict(true_los_rate=round(-6.0 * u[2], 2), raw_rate_all=round(rate(sat, allm), 2),
                corrected_rate_all=round(rate(corrected, allm), 2), corrected_rate_unflagged=round(rate(corrected, ~flag), 2),
                knock_jump_mm=round(float(own[knock][0] - own[~knock][-1]), 2), knock_flagged_at_day=float(days[flag][0]) if flag.any() else None,
                n_passes=int(days.size), los_precision_mm=round(prec, 2))

if __name__ == '__main__':
    print('Sentinel-1 corner reflector sizing (triangular trihedral):')
    print(' leg a (m) | RCS (dBsm) | full-res cell 51 m2: SCR dB / mm at sigma0 -5,0,+5 dB | 20 m multilook cell 256 m2 at 0 dB')
    for a in (0.6, 0.8, 1.0, 1.2, 1.5):
        r = 10 * np.log10(rcs_trihedral(a)); fr = [los_precision_mm(a, s, 51) for s in (-5, 0, 5)]; ml = los_precision_mm(a, 0, 256)
        print(f'  {a:4.1f}    |   {r:5.1f}    | ' + '  '.join(f'{x:4.1f}/{y:4.2f}' for x, y in fr) + f'   | {ml[0]:4.1f} dB / {ml[1]:4.2f} mm')
    u = los_unit(-167.66, 39.0)
    print('\nOwn-tilt effect at apex height 0.8 m (descending over Kolkata):')
    for urad in (10, 100, 1000, 2094):
        print(f'  tilt {urad:5d} microrad east -> {tilt_correction_mm(urad*1e-6, 0, 0.8, u):+6.2f} mm along line of sight')
    print('\nDemo (2 years, one knock of 0.12 deg on day 400):', demo())
