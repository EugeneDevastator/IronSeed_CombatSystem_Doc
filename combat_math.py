#!/usr/bin/env python3
"""Small model of IronSeed v1.10's shield/damage interaction.

This is the formula used by combat.pas (givedamage/firingweapon/impact),
verified against the v1.10 MAIN.EXE disassembly.  It is deliberately
integer/rounding-simple; the original uses Turbo Pascal Round().
"""
import csv, os, struct

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'extracted')
SHIELD_NAMES = {}


def load_tables():
    cargo = {}
    b = open(os.path.join(DATA, 'CARGO.DTA'), 'rb').read()
    for i in range(0, len(b), 25):
        r = b[i:i + 25]
        n = r[0]
        name = r[1:1 + n].decode('latin1').strip()
        size, idx = struct.unpack_from('<HH', r, 21)
        cargo[idx] = name
    w = open(os.path.join(DATA, 'WEAPON.DTA'), 'rb').read()
    shields = {}
    for sid in range(1501, 1514):
        i = sid - 1443
        dmg, en = struct.unpack_from('<hh', w, i * 12)
        types = list(w[i * 12 + 4:i * 12 + 8])
        shields[sid] = dict(name=cargo.get(sid, '?'), protection=dmg,
                            energy=en, types=types)
    return shields


SHIELDS = load_tables()
TYPENAMES = ['Psionic', 'Particle', 'Inertial', 'Energy']


def rnd(x):
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def shield_hit(shield_id, level, damage_gj, dmgtype):
    """Return (absorbed, leak, new_level, collapsed, subsystem_damage)."""
    sh = SHIELDS[shield_id]
    pct = sh['types'][dmgtype - 1]
    i = rnd(damage_gj)  # caller usually passes the already-scaled component
    if level <= 0 or pct == 0:
        return 0, i, 0, False, 0
    cap = rnd(pct / 100 * sh['protection'] * level / 100)
    if cap < i:
        # Shield overload: only the overflow leaks; whole shield collapses.
        return cap, i - cap, 0, True, 0
    drain = rnd(i / level * (1 / sh['protection']) * 100 * 100)
    newlevel = level - drain
    if newlevel < 0:
        return i, 0, 0, True, 1  # 1-3/1-4 points of shield-subsystem damage
    return i, 0, newlevel, False, 0


def weapon_component(weapon_damage, pct):
    return rnd(pct / 100 * weapon_damage * 5)


def show_case(label, shield_id, level, weapon_damage, types):
    print(f'\n{label}')
    print(f'  shield: {SHIELDS[shield_id]["name"]} P={SHIELDS[shield_id]["protection"]} '
          f'profile={SHIELDS[shield_id]["types"]} level={level}%')
    for t, pct in enumerate(types, 1):
        if not pct:
            continue
        comp = weapon_component(weapon_damage, pct)
        absorbed, leak, newlevel, collapsed, subdmg = shield_hit(shield_id, level, comp, t)
        print(f'  {TYPENAMES[t-1]:8s} {pct:3d}% -> {comp:6d} GJ : '
              f'absorbed {absorbed:6d}, leak {leak:6d}, '
              f'level {level}->{newlevel}{" COLLAPSE" if collapsed else ""}')


if __name__ == '__main__':
    show_case('Dirk (5 GJ, 100% Energy) vs Quarter Shields at 100%',
              1502, 100, 5, [0, 0, 0, 100])
    show_case('Dirk vs Reflective Hull at 100%',
              1501, 100, 5, [0, 0, 0, 100])
    show_case('Ochre Embryons (15 GJ, 54% Psi / 41% Particle) vs Quarter Shields',
              1502, 100, 15, [54, 41, 0, 0])
    show_case('Mobius Device (6400 GJ, 25% each) vs Temporal Anchor',
              1513, 100, 6400, [25, 25, 25, 25])
    show_case('Mobius Device vs MultiPhase Inverter',
              1512, 100, 6400, [25, 25, 25, 25])
