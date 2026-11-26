# IronSeed v1.10 -- Tactical Combat System

**Scope.** This is a reverse-engineering/analysis note for the DOS release in
`install/` (`IS.EXE` + `IS.002` + `IS.003`).  The installed game identifies
itself as **IronSeed v1.10** (string in `INTRO.EXE`).  All numeric tables below
come from the original extracted data files, not from the later v1.20 source
tree.  The v1.20/FPC source was used only as a cross-reference and for comments.

**Short answer.** IronSeed has a real-time 3-D tactical ship-combat system with:

* **4 damage types** -- Psionic, Particle, Inertial, Energy.
* **1 passive armour item** -- *Reflective Hull* -- and **12 powered shield
  models**, all using four-channel damage-type protection profiles.
* **57 offensive weapons**, each with damage, energy cost, range, and a
  four-way damage-type split.
* **11 alien races x 11 ship classes**, plus player-controlled gun nodes,
  shield presets, battery/power management, scanners, auto-fire, formations,
  and a 25-ship battlefield.

The important design idea is: **a shield is not a single hit-point pool.**  Its
`Protection` value is divided into four percentages (P/P/I/E).  Each incoming
damage component is checked against the matching channel separately.  A weapon
that puts most of its damage into a channel the target shield has little or no
protection against will leak damage even through an otherwise powerful shield.
This is why "psionic weapons cut through most shields" and why Reflective Hull
(0% Psionic) is specifically weak to psionics.

---

## 1. What was in the install, and how it was unpacked

`install/IS.EXE` is both:

1. an **LZEXE 0.91**-compressed DOS executable (`LZ91` at offset `0x1c`), and
2. a **Softdisk SOFTLIB v5.41 self-extracting archive**: the `SLIB` signature is
   at file offset `0x48CE`, and the archive is split across
   `IS.EXE` + `IS.002` + `IS.003`.

The Softlib chunks are LZHUF-compressed (`N=4096`, `F=30`, `THRESHOLD=2`).
I wrote `tools/softlib.py` to parse the split archive and decompress the LZH
chunks.  It extracts **225 archive chunks / 197 unique files** into
`extracted/`, including:

* `MAIN.EXE` -- the real game executable, 406,815 bytes.
* `COMBAT.MOD` -- combat music.
* `WEAPON.DTA`, `SHIPS.DTA`, `CARGO.DTA`, `CONTACT0.DTA` -- combat data.
* graphics, sounds, conversation data, etc.

`MAIN.EXE` is a Turbo Pascal real-mode EXE with a 189,360-byte load image and a
208,703-byte appended overlay.  The combat unit is in the overlay.  Key routines
were located/disassembled to verify the Pascal source behaviour.  The Pascal
listing closest to the shipped game is `src_ironseed/code/combat.bak`
(pre-`SkillTest`); `combat.pas` is the later v1.20 revision:

| routine | file offset | purpose |
|---|---:|---|
| `givedamage` | `0x5B5F4` | apply damage to an alien target |
| `firingweapon` | around `0x5B900` | player hit roll + shield absorption |
| `takedamage` | `0x5D49F` | apply damage to the player |
| `impact` | `0x5D697` | alien shot + player shield absorption |

The data formats are simple:

| file | size | record | fields |
|---|---:|---:|---|
| `WEAPON.DTA` | 864 | 72 x 12 | `int16 damage`, `int16 energy`, 4 x `byte` damage-type %, `int32 range` |
| `CARGO.DTA` | 3550 | 142 x 25 | `string[20] name`, `uint16 size`, `uint16 index` |
| `SHIPS.DTA` | 8954 | 121 x 74 | 4 x `int32`, 13 x `int16`, 7 x `byte` damage, 5 gun nodes, 20 charges |
| `CONTACT0.DTA` | 341 | 11 x 31 | race name, tech min/max, anger, congeniality, victory, id, war |

The original `WEAPON.DTA` and `SHIPS.DTA` are byte-for-byte identical to the
GPL source tree's copies.  The v1.20 `CARGO.DTA` adds three late-game devices
(Fabricator, Starminer, Stardiver), which is why its size differs.

Useful commands:

```powershell
python tools/softlib.py install/IS.EXE install/IS.002 install/IS.003 extracted
python tools/generate_tables.py
python analysis/combat_math.py
```

Generated analysis files:

* `analysis/weapons.csv`
* `analysis/shields.csv`
* `analysis/alien_ships.csv`
* `analysis/races.csv`
* `analysis/combat_math.py`

---

## 2. Combat loop in one page

Combat is **real-time**, not turn-based.  On entering combat the game:

1. Saves the current screen and loads the combat background/UI.
2. Creates up to **25 alien ships** from the current contact's `victory` value.
3. Places them in one of three formations (planar plus, planar cross, 3-D
   slash), in groups of five.
4. Runs a loop that polls mouse/keyboard, runs power/shield logic, moves ships,
   fires charged weapons, redraws the tactical map and target readout, and
   delays by `tslice * 3` (default `tslice = 20`).

Important timing details:

* Weapon charge increases by **1 per main loop**; `100` means ready.
* Power/shield bookkeeping runs every **8 loops**.
* Ship movement runs every 8 loops.  Alien acceleration/fire checks run when an
  internal `moveindex` reaches `5`, i.e. roughly every **6 movement ticks**.
* Player displacement is applied on every movement tick; alien acceleration is
  applied on the slower `moveindex=5` cadence.

The battlefield is a relative-coordinate 3-D map centred on the player.  The
player does not have Newtonian inertia in combat: pressing a direction adds
`ship.accelmax` directly to the relative positions of all alien ships each
movement tick.  Aliens do have velocity (`dx/dy/dz`) and accelerate toward the
player.

### Ranges and distance

* Weapon range is stored in kilometres (`range` in `WEAPON.DTA`; e.g. Dirk
  250,000 km, Ochre Embryons 400,000 km).
* `SHIPS.DTA` gives each alien ship its own weapon range (50,000-300,000 km).
* Internal distance is computed as:

  ```text
  r = sqrt((relx/10)^2 + (rely/10)^2 + (relz/10)^2) * 100
  ```

  with position components in 10-km units; `r` is effectively the range in km.
* The player's map zoom (`range`) is separate from weapon range.  It starts at
  60,000 (displayed as 600,000 KM.R.) and can be zoomed from 5,000 to 5,000,000.
* A ship farther than **1,200,000** internal range units is removed from the
  battle (`hulldamage := 0`), representing escape/disengagement.

### Targeting and controls

* Up to 25 targets; dead ships are skipped when cycling.
* Target readout has Data Mode and Visual Mode (`Alt`/space toggles).
* Data Mode shows hull, life support, power, shield, and the seven subsystem
  damage bars.  Visual Mode shows the alien portrait.
* `Q W E R T / A S D F G` select/fire gun nodes 1-10 when not using Auto-Fire.
* Auto-Fire fires every charged weapon that is in range.
* Active Scanner adds **+20%** hit chance to the player, but also adds **+20%**
  to enemy hit chance (the scan reveals the player's position).
* Arrow keys set the 3x3 travel direction; `-`/`+` set the vertical direction.
* The shield bars set the desired shield level for Rest / Alert / Combat; combat
  uses `shieldopt[3]`.
* `range` zoom buttons enlarge/shrink the tactical display; time-slice buttons
  change the game speed.
* On difficulty 0, Auto-Fire and Active Scanner default to on; otherwise they
  default to off (`ship.options[4]`).

---

## 3. Damage model

### 3.1 The four damage types

The UI letters are **P / P / I / E**.  They are stored as `dmgtypes[1..4]` and
mean:

| # | Letter | Name | What it damages | Notes |
|---:|---|---|---|---|
| 1 | P | **Psionic** | Life Support (`damages[5]`) | 100% life-support damage kills the ship.  Bypasses any shield with a 0% psionic channel, including Reflective Hull. |
| 2 | P | **Particle** | Hull (`hulldamage`) | Full damage.  Particle streams: electron/neutron/positron weapons, etc. |
| 3 | I | **Inertial** | Hull | **Half damage** (`d div 2`).  Explosive/kinetic damage; armour/"retroexplosive hull coatings" resist it better. |
| 4 | E | **Energy** | Random subsystem, sometimes hull | 6/8 chance of subsystem damage, 2/8 chance of hull damage.  "Fries computer systems." |
| 5 | -- | internal "shield-only" | Shield subsystem (`damages[2]`) | Not a weapon type.  Used for shield-collapse feedback damage. |

This mapping is confirmed by the manual and by the v1.10 disassembly:

* `takedamage` case 1 adds to `damages[5]` (Life Support).
* case 2 subtracts full `d` from hull.
* case 3 subtracts `d div 2` from hull.
* case 4 picks a random subsystem.
* case 5 adds to `damages[2]` (Shield subsystem).

#### Why Psionic damage is special

Life Support is a **0-100 percentage**, not a hit-point pool.  A single psionic
component of 100 or more sets it to 100 and immediately sets hull to 0, killing
the ship regardless of remaining hull or shield strength.  Because the
component formula multiplies by 5, this happens earlier than the raw weapon
damage suggests:

| Weapon | Listed damage | Psionic % | Psionic component |
|---|---:|---:|---:|
| Ochre Embryons | 15 | 54 | 41 |
| Dopplegangers | 23 | 96 | 110 (one-shot) |
| Kyn-pox Ichor | 55 | 95 | 261 (one-shot) |
| Death Weave | 240 | 77 | 924 (one-shot) |
| Doom Gate | 400 | 76 | 1520 (one-shot) |

Against an early shield with 0% Psionic (Quarter/Binary/Reflective Hull), the
full component leaks and the shield collapses.  Against a high-psionic shield
(NeuroNull 40%, Temporal Anchor 25%, etc.), the psi channel can absorb it, but
the shield must have enough protection and level to do so.  This is the main
reason "psionic weapons cut through most shields."

### 3.2 Subsystem damage and effects

`damages[1..7]` are percentages, 0 = healthy, 100 = destroyed (some checks
trigger earlier, before clamping):

| Index | System | Effect |
|---:|---|---|
| 1 | **Power Supply** | Reduces battery recharge: player recharge `(100 - damage)/4` per power tick; alien recharge `regen * (100 - damage)/100`. |
| 2 | **Shield Control** | Reduces maximum shield level to `100 - damage`.  For Reflective Hull this is the armour integrity itself.  If a player energy hit would push this above 135, the shield is uninstalled/destroyed (`shield := 0`). |
| 3 | **Weapons Control** | Reduces weapon effectiveness.  v1.10 applies `(100 - damage)/100` to outgoing player damage; enemy overflow damage is also scaled by the attacker's Weapons Ctrl.  If a player hit would push it above 120, a random installed gun node is destroyed. |
| 4 | **Engines** | Above 89 the ship cannot change direction; player thrust is reduced to 1/4; alien acceleration stops (v1.20 adds velocity decay). |
| 5 | **Life Support** | At 100 the ship/crew is destroyed (hull set to 0).  Psionic damage goes here.  The manual also notes backup crew encodes can be lost. |
| 6 | **Communications** | Alien communication becomes impossible; no direct combat effect. |
| 7 | **Computer AI** | UI/display malfunctions; no direct combat effect. |
| -- | **Hull** | `hulldamage`; 0 = destroyed. |

### 3.3 Exact damage application

#### A. Raw component damage

For every weapon damage type `j` with a non-zero percentage:

```text
component[j] = round( (dmgtypes[j] / 100) * weapon.damage * 5 )
```

The `* 5` is a global damage multiplier in the combat code.  For example, Dirk
has `damage = 5` and `100% Energy`, so it delivers `5 * 5 = 25` energy damage per
hit.  A 6400-damage Mobius Device with a 25/25/25/25 split delivers 8000 per
channel (32,000 total before shields).

Each component is then processed **separately** against the target's shield
channel.  One shot can therefore damage life support *and* hull *and* a
subsystem, and can overload one shield channel while other channels hold.

#### B. Shield absorption

Let:

* `S` = current shield level, 0..100.
* `P` = shield's `Protection` value (`weapons[shieldId-1442].damage`).
* `pct[j]` = shield's percentage for damage type `j`.
* `i` = incoming component damage.

The current channel capacity is:

```text
C[j] = round( pct[j]/100 * P * S/100 )
```

The code then does:

```text
if S = 0 or C[j] = 0:
    apply full i to the ship
else if i > C[j]:
    apply (i - C[j]) to the ship       // only the overflow leaks
    S := 1 (alien) or 0 (player)       // the whole shield collapses
    if shield is Reflective Hull: damages[2] := 100
else:
    drain := round( i / S * (1/P) * 100 * 100 )
           = round( i * 10000 / (S * P) )
    newS := S - drain
    if newS < 0:
        apply 1-4 points of shield-subsystem damage
        S := 1 (alien) or 0 (player)
        if Reflective Hull: damages[2] := 100
    else:
        S := newS
        if Reflective Hull: damages[2] := 100 - newS
```

In words:

* A shield only stops a hit if the hit's component is **no larger than that
  channel's current capacity**.  If it is larger, the overflow goes straight
  through and the entire shield collapses.
* A fully absorbed hit drains the shield level proportionally to how much of
  that channel's capacity was used.
* A zero-percent channel (e.g. Psionic on Quarter Shields or Reflective Hull)
  gives capacity 0, so the full component leaks immediately.

#### C. Applying damage to a ship

The damage function then does, for the chosen type:

```text
if d < 1: d := 1

case type of
  1: damages[5] += d                    // Psionic -> Life Support
  2: hulldamage -= d                    // Particle -> Hull
  3: hulldamage -= d div 2              // Inertial -> Hull at half rate
  4: random(8):
       0: damages[1] += d               // Power
       1: damages[2] += d               // Shield
       2: damages[3] += d               // Weapons
       3: damages[4] += d               // Engines
       4: damages[6] += d               // Communications
       5: damages[7] += d               // Computer AI
       6,7: hulldamage -= d             // Energy that hits hull
  5: damages[2] += d                    // Shield-only feedback
```

Then:

* hull is clamped to `>= 0`;
* each `damages[i]` is clamped to `<= 100`;
* if `damages[5] = 100`, hull is set to 0 (life support destroyed);
* if hull reaches 0, or life support reaches 100, the ship is destroyed.

For player-fired weapons, v1.10 additionally scales `d` by the **player's own
Weapons Ctrl damage**:

```text
d := round( d / 100 * (100 - ship.damages[3]) )
```

This is why a badly damaged weapons system reduces your damage output, not just
your hit chance.

### 3.4 Armour vs shields

There is **no separate armour stat on the hull**.  The game's "armour" is the
**Reflective Hull**, a passive shield-slot item:

* Protection: 50.
* Profile: Psionic 0%, Particle 33%, Inertial 33%, Energy 34%.
* Energy cost: 0; it cannot be raised/lowered.
* It is the fallback shield when a powered shield is removed.
* Its current level is its armour integrity (`100 - damages[2]` in the intended
  model); when it is depleted, the ship takes hull/subsystem damage normally.
* Psionic damage bypasses it completely; it also takes reduced Inertial hull
  damage because Inertial is halved against hull.

So the defensive layers are:

1. **Shield/armour slot** -- either a powered shield or Reflective Hull.  Its
   four-channel profile is the main damage-type resistance.
2. **Hull** -- generic hit points, with Inertial damage halved and Particle damage
   full.
3. **Subsystem damage** -- Energy and Psionic can disable systems before the hull
   is gone; Life Support destruction is an alternate kill condition.

The separate **Reinforce Hull** device only increases maximum hull points; it
does not add damage-type resistance.  There is no per-ship armour class or
armour value beyond the shield-slot profile.

---

## 4. Shields and armour

### 4.1 Shield mechanics

* `ship.shield` is an item ID: `1500` = no shield, `1501` = Reflective Hull,
  `1502..1513` = powered shields.
* `ship.shieldlevel` is 0..100%.
* Maximum usable level is `100 - damages[2]` (Shield Control damage).  When a
  shield is installed, the game sets three presets: Combat 100, Alert 40,
  Rest 10.
* In combat, the player's shield moves toward `shieldopt[3]` by 1 point per tick
  while the battery has power; if the battery is empty the level falls by 1 per
  tick.  If the target level is above the damaged maximum, it also falls.
* Powered shield drain is:

  ```text
  battery -= shield.energy * shieldlevel / 100
  ```

  per power tick.  Battery recharge is `(100 - Power damage)/4` per tick, capped
  at 32,000.  A Temporal Anchor at 100% therefore drains 5,000 per tick, which is
  far more than a typical ship regenerates; shields are a burst resource, not a
  permanent defence.
* The manual's Ground State Pulse (GSP) is the situation where the battery is
  exhausted while the shield is still powered.  In the code, alien shields
  explicitly take 2 points of Shield Control damage per power tick while the
  battery is 0; the player's shield level simply collapses toward 0 and the
  "Secondary power failure...Shields powering down..." message appears.  Either way,
  leaving a high-energy shield up with an empty battery is bad.
* Shields do not stack.  You install one shield/armour item at a time.

### 4.2 Shield table (original v1.10 data)

IDs are cargo indices.  `Protection` is the total value split by the four
percentages.  `Energy` is the drain at 100% level.

| ID | Name | Type | Protection | Energy | Psi | Particle | Inertial | Energy | Cargo m^3 |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1500 | Unknown Shield | none | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 1501 | **Reflective Hull** | passive armour | 50 | 0 | 0 | 33 | 33 | 34 | 500 |
| 1502 | **Quarter Shields** | powered | 100 | 100 | 0 | 26 | 34 | 40 | 70 |
| 1503 | **Binary Shield** | powered | 225 | 175 | 0 | 25 | 39 | 36 | 110 |
| 1504 | **Torus Shield** | powered | 350 | 250 | 16 | 37 | 25 | 22 | 160 |
| 1505 | **Helical Field** | powered | 650 | 500 | 26 | 27 | 35 | 22 | 210 |
| 1506 | **Stasis Generator** | powered | 1000 | 750 | 28 | 34 | 26 | 22 | 250 |
| 1507 | **Null Stasis Array** | powered | 2000 | 900 | 32 | 26 | 26 | 26 | 280 |
| 1508 | **NeuroNull Array** | powered | 4500 | 1000 | 40 | 26 | 22 | 22 | 300 |
| 1509 | **Terminex Projection** | powered | 7500 | 1100 | 37 | 25 | 11 | 27 | 310 |
| 1510 | **Shift Distortion** | powered | 9000 | 1500 | 29 | 26 | 20 | 25 | 350 |
| 1511 | **Inertial Barrier** | powered | 12000 | 2000 | 25 | 20 | 37 | 18 | 350 |
| 1512 | **MultiPhase Inverter** | powered | 18000 | 3000 | 24 | 26 | 27 | 23 | 200 |
| 1513 | **Temporal Anchor** | powered | 20000 | 5000 | 25 | 25 | 25 | 25 | 150 |

Design notes:

* **Quarter and Binary Shields have 0% Psionic protection.**  Any psionic
  component bypasses them and collapses the shield, which is why early psionic
  weapons feel so strong.
* **Null Stasis / NeuroNull** are the psionic-resistant mid-game shields (32%,
  40%).
* **Temporal Anchor** has the highest protection but is extremely power-hungry.
  **MultiPhase Inverter** is usually the more practical end-game shield:
  18,000 protection, balanced profile, 3,000 energy instead of 5,000.
* **Inertial Barrier** is the specialised anti-explosive shield (37% Inertial).
* At 100% level, a channel's capacity is `pct * protection`.  A mono-type weapon
  only has to beat that one channel; a balanced weapon spreads the load.

### 4.3 Worked examples

These are produced by `analysis/combat_math.py` using the original tables:

* **Dirk (5 GJ, 100% Energy) vs Quarter Shields at 100%**
  * Energy channel capacity = 40% x 100 = 40.  Incoming = 25.
  * Fully absorbed; drain = 25 x 10000 / (100 x 100) = 25 points.
  * Shield goes 100% -> 75%.  Four Dirk hits collapse it.
* **Dirk vs Reflective Hull at 100%**
  * Energy capacity = 34% x 50 = 17.  Incoming = 25.
  * 17 absorbed, 8 leaks; shield collapses and armour is marked destroyed.
  * Reflective Hull is cheap but very fragile against a single strong channel.
* **Ochre Embryons (15 GJ, 54% Psionic / 41% Particle) vs Quarter Shields**
  * Psionic capacity = 0 -> full 41 psionic damage to Life Support; shield
    collapses.
  * Particle capacity = 26 -> 26 absorbed, 5 leaks.
  * This is the classic "psionic early-game weapon" result: the shield offers
    no psionic protection at all.
* **Mobius Device (6400 GJ, 25/25/25/25) vs Temporal Anchor**
  * Each channel: 8000 incoming vs 5000 capacity -> 3000 leaks per channel,
    total 12,000 damage, shield collapses.
  * Even the best shield cannot fully stop the best weapon.

---

## 5. Weapons

### 5.1 Firing and charging

* The player has up to **10 gun nodes**.  Each node holds one weapon index
  (`ship.gunnodes[1..10]`); 0 = empty.
* A weapon must be charged before firing:
  * start charging: subtract `weapon.energy` from the battery, set charge = 1;
  * charge increases by 1 per main loop;
  * at 100, the weapon is ready.
* When ready and `weapon.range >= r`, the weapon fires if Auto-Fire is on or the
  player pressed that node's key.  After firing, charge resets to 0.
* Auto-Fire fires all ready, in-range weapons.  Without Auto-Fire, each weapon
  must be triggered individually.
* Weapon hardpoint count and hull mass are separate from combat; installing a
  weapon uses cargo and a gun node.

### 5.2 Weapon damage profiles

All weapons use the same four-channel percentage format.  Some totals are not
exactly 100 (e.g. Ochre Embryons 95, Bolt Glyph 90), which slightly reduces
their total damage.

Weapon families from the original table:

| Family | Examples | Typical profile |
|---|---|---|
| Early blades / blunt | Dirk, Scimitar, Broadsword, Claymore, Blackjack, Whip, Flail | Energy 89-100% |
| Bows / ballistae | Short Bow, Long Bow, Ballista, Hvy. Ballista, Arquebus | Inertial 100% |
| Early mixed | Tnglor Eggs, Needlers, Caltrops, Gyroid Cannons, Hive | mixed |
| Psionic | Ego/Id/Syntax/Cyrexin Psychotropes, Dopplegangers, Kyn-pox Ichor, Death Weave, Doom Gate, Shadow Kiss | Psionic 74-100% |
| Particle | Electron/Neutron/Positron/Heavy Ion Guerrloid, Guerrloid Grapple | Particle 78-98% |
| Explosive / inertial | Sling of David, Corse Grenades, Heavy Corse Grenade, Grav-Pulse Launcher | Inertial 44-76% |
| Energy | Raizor family, Hydra Pulse Array, Null Pulse Cannon, PyroSnare, Thaumaturge | Energy 37-95% |
| End-game balanced | Wrath of Shiva, Mobius Device | mixed / 25% each |

Notable weapons:

* **Dirk** -- 5 GJ, 50 GW, 250,000 km, 100% Energy.  Cheap starter.
* **Ochre Embryons** -- 15 GJ, 50 GW, **400,000 km**, 54% Psionic / 41% Particle.
  Excellent early sniping weapon; outranges most early enemies and bypasses
  Quarter/Binary shields.
* **Kyn-pox Ichor** -- 55 GJ, 400 GW, 350,000 km, 95% Psionic.  Long-range
  anti-shield/anti-crew weapon.
* **Heavy Ion Guerrloid** -- 120 GJ, 502 GW, 75,000 km, 97% Particle.  Short-range
  hull killer.
* **Doom Gate** -- 400 GJ, 630 GW, 75,000 km, 76% Psionic.  Heavy psionic.
* **Mobius Device** -- 6400 GJ, 6450 GW, 250,000 km, 25/25/25/25.  The ultimate
  balanced weapon; 32,000 total damage before shields.

The complete 57-weapon table is in **Appendix A**.  The columns are:
weapon number, name, cargo index, damage, energy, range, P/P/I/E percentages,
total percentage, classification, cargo size.

### 5.3 The alien "weapon 72"

Alien ships do not use the player's 57 weapon items.  Every alien shot uses the
generic `weapons[72]` record:

```text
damage = 5 GJ
energy = 50 GW
profile = 10% Psionic / 20% Particle / 40% Inertial / 30% Energy
```

With the x5 multiplier that is 25 total damage per shot: 2.5 psionic, 5 particle,
10 inertial, 7.5 energy.  Inertial is halved against hull, and energy has a 2/8
chance of hitting hull.  Individually this is small; the danger is that alien
ships can have many independent charge slots firing in the same check.

Alien `charges[1..20]` are independent reload slots:

* `255` = disabled/unused.
* `0` = empty; it pays `weapons[72].energy` (50) from the battery to start.
* `1..99` = charging; +1 per tick.
* `100` = ready; when the ship's `range >= r`, it fires and resets to 0.

The number and starting values of active charge slots come from `SHIPS.DTA`
(e.g. a heavy cruiser can have 11-20 active slots).

---

## 6. Alien fleets, races, and AI

### 6.1 Fleet generation

`readyships` uses the current contact's `victory` value as a fleet budget:

```text
a = contact.victory (or 300 for the special system-182 battle, minimum 1)

repeat
  if a > 75:  class := 10 (Hv. Cruiser)
  elif a < 11: class := random(a)
  else:        class := random(6) + 5   // classes 5..10
  create ship of that class
  a := a - (class + 1)
until 25 ships or a = 0
```

Consequences:

* Low-victory contacts field small fleets of light ships.
* High-victory contacts field many heavy cruisers.
* After every victory, `savevictories` increases the contact's `victory` (and
  anger), so repeat battles get harder.

Ships are placed in one of three formations in groups of five, at random base
positions up to about 60,000,000 internal units from the player.

### 6.2 Race table (`CONTACT0.DTA`)

| Race | Tech min | Tech max | Anger | Congeniality | Victory |
|---|---:|---:|---:|---:|---:|
| Sengzhac | 4.00 | 5.00 | 25 | 0 | 10 |
| D'phak | 4.00 | 5.00 | 40 | 15 | 10 |
| Aard | 5.00 | 6.00 | 0 | 5 | 25 |
| Ermigen | 4.00 | 5.00 | 5 | 15 | 5 |
| Titarian | 4.04 | 5.04 | 15 | 20 | 10 |
| Quai Pa'loi | 4.00 | 5.00 | 0 | 20 | 1 |
| Scavengers | 4.02 | 5.02 | 11 | 10 | 20 |
| Icon | 4.00 | 5.00 | 5 | 20 | 10 |
| The Guild | 4.00 | 5.00 | 5 | 10 | 5 |
| Phaedor Moch | 5.00 | 6.00 | 5 | 80 | 5 |
| Void Dwellers | 6.00 | 8.00 | 0 | 70 | 1 |

Tech values are fixed-point: `0x0400` displays as 4.0, `0x0404` as 4.4, etc.

### 6.3 Ship classes and stats

There are 11 classes per race:

`Shuttle, Scout, Fighter, Assault Scout, Patrol Craft, Corvette, Frigate,
Lt. Destroyer, Hv. Destroyer, Lt. Cruiser, Hv. Cruiser`

The full 121-row table is in **Appendix D**.  Key ranges:

* Hull: **10** (Sengzhac Shuttle) to **8,900** (Ermigen Hv. Cruiser).
* Acceleration: **25** to **5,000**.
* Skill: **5** to **100**.
* Weapon range: **50,000** to **300,000** km.
* Shields: Reflective Hull, Quarter, Binary, Torus, Helical, Stasis, Null
  Stasis, Terminex, Shift, etc., depending on race/class.
* Battery: all alien ships start with 32,000.
* Every alien ship has 5 gun-node slots in the data; the actual number of active
  charge slots varies.

High-tier examples (Hv. Cruiser):

| Race | Hull | Shield | Skill | Accel | Range |
|---|---:|---|---:|---:|---:|
| Sengzhac | 600 | Stasis Generator | 40 | 300 | 150,000 |
| D'phak | 4,000 | Stasis Generator | 75 | 500 | 150,000 |
| Aard | 1,000 | Null Stasis Array | 60 | 3,500 | 175,000 |
| Ermigen | 8,900 | Null Stasis Array | 100 | 400 | 150,000 |
| Titarian | 6,000 | Stasis Generator | 50 | 500 | 250,000 |
| Quai Pa'loi | 3,000 | Stasis Generator | 70 | 500 | 160,000 |
| Scavengers | 4,000 | Stasis Generator | 40 | 1,000 | 160,000 |
| Icon | 8,000 | Terminex Projection | 100 | 650 | 250,000 |
| The Guild | 3,500 | Null Stasis Array | 25 | 750 | 150,000 |
| Phaedor Moch | 3,000 | Torus Shield | 100 | 500 | 200,000 |
| Void Dwellers | 600 | Stasis Generator | 40 | 300 | 150,000 |

### 6.4 Alien AI

Alien behaviour is simple but effective:

* Every movement tick, accelerate toward the player's position.  If very close
  and moving away too fast, brake; if close, decelerate.
* At `damages[4] > 89` (engines wrecked), stop accelerating.
* Keep shields up only near the player:
  * If battery > 0 and distance < 390,000, raise shield by 1/tick.
  * If battery = 0 or distance > 400,000, lower shield by 1/tick.
  * Between 230,000 and 400,000, if shield drain exceeds recharge, lose 3
    points/tick.
* Fire each full charge when the ship's own range is at least the distance.
* Hit chance against the player:

  ```text
  roll = random(120) - 15 * difficulty
  hit if roll < skill, or if the player has Active Scanner on and random(100) < 20
  ```

  With the default difficulty (1), skill 40 gives about 45% base hit chance;
  skill 100 gives about 96%.  Player Active Scanner gives the enemy the same
  +20% bonus.
* If the range exceeds 1,200,000, the alien is removed (escape).

This creates the key tactical pattern: **outrange them**.  Most alien weapons
cap at 300,000 km, while several player weapons reach 350,000-400,000 km.  At
long range, alien shields decay (>400,000) and they cannot return fire.  The
Ochre Embryons (400,000 km) are the classic early-game exploitation of this.

---

## 7. Player-side combat model

* **Accuracy:** v1.10 calls `skillcheck(4)`, i.e. the Security officer's skill.
  `random(80) <= skill`; if that fails, Active Scanner still gives a separate
  20% chance.  The v1.20/FPC code replaces this with `SkillTest` against the
  target's skill.
* **Movement:** direct displacement by `ship.accelmax` per movement tick; no
  inertia.  Engine damage > 89 reduces thrust to 1/4 and blocks turning.
* **Power:** battery max 32,000.  Recharge `(100 - Power damage)/4` per power
  tick, minus shield drain.  Weapons pay their energy cost when they start
  charging.
* **Shield presets:** Rest/Alert/Combat levels, set via the shield UI; combat
  uses the third value.  Shield max is capped by Shield Control damage.
* **Weapon nodes:** 10 nodes, each with one weapon.  Weapon damage is reduced
  by your own Weapons Control damage.
* **Damage control:** engineering teams repair systems; the `damages[1..7]`
  values are percentages.  The UI shows seven bars plus hull.
* **Death:** hull 0 or Life Support 100.  The "deathsequence" is triggered, and
  combat ends.

---

## 8. Version differences, quirks, and recompile notes

The installed DOS build is **v1.10**.  The GPL source tree is **v1.20**, and the
Free Pascal port contains later fixes.  Differences that matter if you are
recompiling or matching original behaviour:

1. **Accuracy system**
   * v1.10 player: `skillcheck(4)` (security skill) + scanner 20%.
   * v1.10 enemy: `random(120) - 15*difficulty < skill` + scanner 20%.
   * v1.20/FPC: `SkillTest(...)` against target/attacker skill with a learning
     chance.

2. **Reflective Hull level inversion**
   * v1.10 `takedamage` and `givedamage` end with:

     ```pascal
     if shield = 1501 then shieldlevel := damages[2];
     ```

     But other paths store `damages[2] := 100 - newLevel`.  This is inverted
     relative to the intended armour-integrity model.
   * The FPC port uses:

     ```pascal
     if shield = ID_REFLECTIVEHULL then
       shieldlevel := 100 - damages[DMG_SHIELD];
     ```

   * If you recompile the original logic verbatim, Reflective Hull can behave
     strangely after a collapse/penetration; use the corrected formula for a
     coherent armour model.

3. **Psionic vs Reflective Hull**
   * v1.10 sets `damages[2] := 100` when a Reflective Hull is overloaded, with no
     damage-type check.  That means a psionic hit can "destroy" the armour even
     though its psionic channel is 0%.
   * The FPC port guards this with `(j > DMGTYP_PSIONIC)`, so psionics simply
     bypass the armour without physically destroying it.
   * If you want the manual's described behaviour ("psionic bypasses armour"),
     use the port's guard.

4. **Enemy damage scaling**
   * v1.10 `impact` only applies the attacker's Weapons Ctrl scaling to
     *overflow* damage (`a < i` branch); direct/absorbed branches are unscaled.
   * v1.20 moves the scaling to the top of the loop so all enemy damage is
     reduced by the attacker's Weapons Ctrl damage.

5. **Engine damage**
   * v1.20 adds a 10% velocity decay per movement tick when `damages[4] > 90`.
     v1.10 only stops acceleration.

6. **Range display**
   * v1.10 displays the raw `range` value; v1.20 displays `range * 10` in the
     zoom readout.  The underlying weapon-range comparison is unchanged.

7. **Player GSP**
   * The manual describes shield-generator damage when the battery is exhausted.
     In the v1.10 code, the explicit `damages[2] += 2` GSP damage is in the
     **alien** power loop.  The player's shield simply collapses toward 0 when
     the battery cannot pay; the "Secondary power failure...Shields powering
     down..." message is the visible player-side effect.

---

## 9. Quick reference: files and formulas

### Files

* `extracted/MAIN.EXE` -- v1.10 game executable.
* `extracted/WEAPON.DTA` -- 72 records: 57 weapons + 14 shield-slot records
  (IDs 1500-1513, including "no shield") + 1 alien weapon.
* `extracted/SHIPS.DTA` -- 11 races x 11 classes x 74 bytes.
* `extracted/CARGO.DTA` -- item names, sizes, and indices.
* `extracted/CONTACT0.DTA` -- 11 race records.
* `analysis/weapons.csv` -- full weapon table.
* `analysis/shields.csv` -- full shield table.
* `analysis/alien_ships.csv` -- full 121-ship table.
* `analysis/races.csv` -- race table.
* `tools/softlib.py` -- Softlib/LZHUF extractor.
* `tools/generate_tables.py` -- data-table generator.
* `analysis/combat_math.py` -- shield/damage calculator.

### Index mapping

```text
weapon item ID       = 1000 + weapon_number        (weapon 1 = 1000 Dirk)
shield item ID       = 1500 + shield_number        (1501 Reflective Hull)
weapons[] index      = 1-based: weapon 1 -> weapons[1]
shields use weapons[shield_id - 1442]
```

### Core formulas

```text
component damage      = round(pct/100 * weapon.damage * 5)
shield channel cap    = round(shield.pct/100 * shield.protection * level/100)
shield drain          = round(incoming * 10000 / (level * protection))
inertial hull damage  = d div 2
energy subsystem roll = random(8): 0..5 = systems, 6..7 = hull
```

### Design summary

IronSeed's combat is a **damage-type rock-paper-scissors layered over real-time
power management**.  The four damage types are not cosmetic: they decide which
subsystem dies, whether armour resists, and which shield channel is tested.
The best defence is not simply the highest `Protection` number; it is a shield
whose four percentages match the weapons you expect to face, backed by enough
battery to keep it up.  The best offence is often a weapon that attacks a
neglected channel at a range the enemy cannot answer.

## Appendix A: Complete weapon table

This appendix is generated from the original `WEAPON.DTA`; it contains every offensive weapon record.  Shields are in the main shield table and Appendix B.

### A.1 All 57 offensive weapons

`P/P/I/E` are the four damage-type percentages.  `Total` is the sum of the four percentages (some weapons are 90-95, not 100).

| # | Weapon | Cargo ID | Dmg (GJ) | Energy (GW) | Range (km) | Psi % | Particle % | Inertial % | Energy % | Total % | Profile | Cargo m3 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| 1 | Dirk | 1000 | 5 | 50 | 250000 | 0 | 0 | 0 | 100 | 100 | Energy | 40 |
| 2 | Scimitar | 1001 | 8 | 75 | 275000 | 0 | 0 | 0 | 100 | 100 | Energy | 70 |
| 3 | Broadsword | 1002 | 16 | 80 | 285000 | 0 | 0 | 0 | 100 | 100 | Energy | 120 |
| 4 | Claymore | 1003 | 24 | 100 | 300000 | 0 | 0 | 0 | 100 | 100 | Energy | 200 |
| 5 | Blackjack | 1004 | 5 | 60 | 200000 | 0 | 7 | 0 | 93 | 100 | Energy (heavy) | 100 |
| 6 | Whip | 1005 | 11 | 70 | 250000 | 0 | 6 | 0 | 94 | 100 | Energy (heavy) | 180 |
| 7 | Flail | 1006 | 24 | 80 | 300000 | 0 | 4 | 7 | 89 | 100 | Energy (heavy) | 300 |
| 8 | Short Bow | 1007 | 6 | 60 | 100000 | 0 | 0 | 100 | 0 | 100 | Inertial | 80 |
| 9 | Long Bow | 1008 | 12 | 75 | 200000 | 0 | 0 | 100 | 0 | 100 | Inertial | 150 |
| 10 | Ballista | 1009 | 18 | 120 | 220000 | 0 | 0 | 100 | 0 | 100 | Inertial | 270 |
| 11 | Hvy. Ballista | 1010 | 26 | 150 | 275000 | 0 | 0 | 100 | 0 | 100 | Inertial | 300 |
| 12 | Arquebus | 1011 | 35 | 175 | 325000 | 0 | 0 | 100 | 0 | 100 | Inertial | 230 |
| 13 | Tnglor Eggs | 1012 | 50 | 500 | 300000 | 30 | 20 | 23 | 27 | 100 | Mixed | 150 |
| 14 | Needlers | 1013 | 35 | 550 | 150000 | 0 | 50 | 50 | 0 | 100 | Mixed | 180 |
| 15 | Caltrops | 1014 | 50 | 575 | 175000 | 0 | 0 | 100 | 0 | 100 | Inertial | 200 |
| 16 | Gyroid Cannons | 1015 | 38 | 100 | 350000 | 0 | 0 | 50 | 50 | 100 | Mixed | 100 |
| 17 | Hive | 1016 | 14 | 500 | 375000 | 2 | 48 | 5 | 45 | 100 | Mixed | 250 |
| 18 | Dopplegangers | 1017 | 23 | 900 | 300000 | 96 | 0 | 0 | 4 | 100 | Psionic (heavy) | 70 |
| 19 | Grav-Pulse Launcher | 1018 | 50 | 500 | 275000 | 0 | 0 | 76 | 24 | 100 | Inertial (heavy) | 500 |
| 20 | Ochre Embryons | 1019 | 15 | 50 | 400000 | 54 | 41 | 0 | 0 | 95 | Mixed | 45 |
| 21 | Ego Neurosynth | 1020 | 10 | 806 | 200000 | 100 | 0 | 0 | 0 | 100 | Psionic | 20 |
| 22 | Id Psychosynth | 1021 | 20 | 1100 | 300000 | 100 | 0 | 0 | 0 | 100 | Psionic | 50 |
| 23 | Syntax Immobilizers | 1022 | 30 | 2000 | 300000 | 100 | 0 | 0 | 0 | 100 | Psionic | 110 |
| 24 | Cyrexin Psychotrope | 1023 | 40 | 3500 | 350000 | 100 | 0 | 0 | 0 | 100 | Psionic | 250 |
| 25 | Foom Cannon | 1024 | 75 | 1350 | 75000 | 31 | 0 | 5 | 64 | 100 | Mixed | 200 |
| 26 | Light Raizor | 1025 | 75 | 200 | 30000 | 0 | 0 | 63 | 37 | 100 | Mixed | 50 |
| 27 | Dual Raizor | 1026 | 150 | 334 | 50000 | 0 | 0 | 60 | 40 | 100 | Mixed | 90 |
| 28 | Gatling Raizor | 1027 | 200 | 400 | 45000 | 0 | 0 | 63 | 37 | 100 | Mixed | 150 |
| 29 | Electron Guerrloid | 1028 | 70 | 50 | 25000 | 0 | 98 | 0 | 2 | 100 | Particle (heavy) | 100 |
| 30 | Neutron Guerrloid | 1029 | 80 | 262 | 50000 | 0 | 94 | 0 | 6 | 100 | Particle (heavy) | 130 |
| 31 | Positron Guerrloid | 1030 | 100 | 300 | 60000 | 0 | 96 | 0 | 4 | 100 | Particle (heavy) | 170 |
| 32 | Heavy Ion Guerrloid | 1031 | 120 | 502 | 75000 | 0 | 97 | 0 | 3 | 100 | Particle (heavy) | 220 |
| 33 | Hydra Pulse Array | 1032 | 150 | 800 | 85000 | 7 | 5 | 0 | 88 | 100 | Energy (heavy) | 280 |
| 34 | Null Pulse Cannon | 1033 | 200 | 900 | 125000 | 0 | 14 | 0 | 86 | 100 | Energy (heavy) | 350 |
| 35 | Thynne Vortex | 1034 | 160 | 450 | 200000 | 32 | 0 | 0 | 68 | 100 | Mixed | 320 |
| 36 | Sling of David | 1035 | 600 | 2000 | 15000 | 46 | 0 | 54 | 0 | 100 | Mixed | 270 |
| 37 | Death Weave | 1036 | 240 | 5000 | 200000 | 77 | 0 | 0 | 23 | 100 | Psionic (heavy) | 420 |
| 38 | Dogath Buoy | 1037 | 285 | 500 | 20000 | 78 | 22 | 0 | 0 | 100 | Psionic (heavy) | 60 |
| 39 | Disruptor Cannon | 1038 | 280 | 800 | 80000 | 23 | 0 | 0 | 77 | 100 | Energy (heavy) | 180 |
| 40 | Imbreth Leech | 1039 | 50 | 200 | 100000 | 75 | 0 | 25 | 0 | 100 | Psionic (heavy) | 30 |
| 41 | Guerrloid Grapple | 1040 | 150 | 487 | 150000 | 0 | 78 | 4 | 18 | 100 | Particle (heavy) | 270 |
| 42 | Kyn-pox Ichor | 1041 | 55 | 400 | 350000 | 95 | 0 | 2 | 3 | 100 | Psionic (heavy) | 90 |
| 43 | Corse Grenades | 1042 | 500 | 1000 | 10000 | 0 | 56 | 44 | 0 | 100 | Mixed | 20 |
| 44 | Heavy Corse Grenade | 1043 | 1000 | 2200 | 10000 | 0 | 54 | 46 | 0 | 100 | Mixed | 80 |
| 45 | Doom Gate | 1044 | 400 | 630 | 75000 | 76 | 7 | 8 | 9 | 100 | Psionic (heavy) | 570 |
| 46 | PyroSnare | 1045 | 280 | 700 | 100000 | 0 | 3 | 2 | 95 | 100 | Energy (heavy) | 240 |
| 47 | Thaumaturge | 1046 | 360 | 700 | 80000 | 0 | 6 | 4 | 90 | 100 | Energy (heavy) | 480 |
| 48 | Shade Ward | 1047 | 160 | 450 | 200000 | 78 | 3 | 3 | 16 | 100 | Psionic (heavy) | 320 |
| 49 | Catapulse Battery | 1048 | 95 | 300 | 220000 | 5 | 4 | 6 | 85 | 100 | Energy (heavy) | 120 |
| 50 | Shadow Kiss | 1049 | 280 | 300 | 150000 | 74 | 6 | 4 | 16 | 100 | Psionic (heavy) | 10 |
| 51 | Chain Flail | 1050 | 64 | 200 | 175000 | 0 | 26 | 64 | 10 | 100 | Mixed | 210 |
| 52 | Philosopher's Stone | 1051 | 320 | 6000 | 100000 | 46 | 0 | 0 | 54 | 100 | Mixed | 360 |
| 53 | Wolf Wand | 1052 | 100 | 250 | 120000 | 65 | 5 | 6 | 24 | 100 | Mixed | 300 |
| 54 | Purgature | 1053 | 168 | 510 | 200000 | 67 | 27 | 0 | 6 | 100 | Mixed | 200 |
| 55 | Bolt Glyph | 1054 | 300 | 1550 | 200000 | 34 | 0 | 31 | 25 | 90 | Mixed | 90 |
| 56 | Wrath of Shiva | 1055 | 1280 | 3000 | 230000 | 26 | 0 | 36 | 38 | 100 | Mixed | 400 |
| 57 | Mobius Device | 1056 | 6400 | 6450 | 250000 | 25 | 25 | 25 | 25 | 100 | Mixed | 550 |

## Appendix B: Shield records

The 14 shield-slot records (`1500`-`1513`) are the same records used by `weapons[shieldId-1442]` in the Pascal code.  `1500` is the no-shield placeholder; `1501` is the passive Reflective Hull; `1502`-`1513` are powered shields.

| ID | Name | Type | Protection | Energy | Psi % | Particle % | Inertial % | Energy % | Cargo m3 |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1500 | Unknown Shield | none | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 1501 | Reflective Hull | passive armor | 50 | 0 | 0 | 33 | 33 | 34 | 500 |
| 1502 | Quarter Shields | powered shield | 100 | 100 | 0 | 26 | 34 | 40 | 70 |
| 1503 | Binary Shield | powered shield | 225 | 175 | 0 | 25 | 39 | 36 | 110 |
| 1504 | Torus Shield | powered shield | 350 | 250 | 16 | 37 | 25 | 22 | 160 |
| 1505 | Helical Field | powered shield | 650 | 500 | 26 | 27 | 35 | 22 | 210 |
| 1506 | Stasis Generator | powered shield | 1000 | 750 | 28 | 34 | 26 | 22 | 250 |
| 1507 | Null Stasis Array | powered shield | 2000 | 900 | 32 | 26 | 26 | 26 | 280 |
| 1508 | NeuroNull Array | powered shield | 4500 | 1000 | 40 | 26 | 22 | 22 | 300 |
| 1509 | Terminex Projection | powered shield | 7500 | 1100 | 37 | 25 | 11 | 27 | 310 |
| 1510 | Shift Distortion | powered shield | 9000 | 1500 | 29 | 26 | 20 | 25 | 350 |
| 1511 | Inertial Barrier | powered shield | 12000 | 2000 | 25 | 20 | 37 | 18 | 350 |
| 1512 | MultiPhase Inverter | powered shield | 18000 | 3000 | 24 | 26 | 27 | 23 | 200 |
| 1513 | Temporal Anchor | powered shield | 20000 | 5000 | 25 | 25 | 25 | 25 | 150 |

## Appendix C: Contact races

| Race | Tech min | Tech max | Anger | Congeniality | Victory | War |
|---|---:|---:|---:|---:|---:|---:|
| Sengzhac | 4.00 | 5.00 | 25 | 0 | 10 | 0 |
| D'phak | 4.00 | 5.00 | 40 | 15 | 10 | 0 |
| Aard | 5.00 | 6.00 | 0 | 5 | 25 | 0 |
| Ermigen | 4.00 | 5.00 | 5 | 15 | 5 | 0 |
| Titarian | 4.04 | 5.04 | 15 | 20 | 10 | 0 |
| Quai Pa'loi | 4.00 | 5.00 | 0 | 20 | 1 | 0 |
| Scavengers | 4.02 | 5.02 | 11 | 10 | 20 | 0 |
| Icon | 4.00 | 5.00 | 5 | 20 | 10 | 0 |
| The Guild | 4.00 | 5.00 | 5 | 10 | 5 | 0 |
| Phaedor Moch | 5.00 | 6.00 | 5 | 80 | 5 | 0 |
| Void Dwellers | 6.00 | 8.00 | 0 | 70 | 1 | 0 |

## Appendix D: Complete alien ship table

### D.1 All 121 alien ships

All alien ships use a 32,000 battery, zero starting `damages[]`, and zero `dx/dy/dz`; those fields are omitted from the table.  `Active` is the number of charge slots that are not `255` (disabled); `Initial charges` lists the active charge values in order, with disabled 255 slots omitted.  `Start level` is the shield level after `readyships` initialisation: Reflective Hull / no-shield ships are set to 100, powered shields keep their data value and then raise in combat.

#### Sengzhac

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 4.00 | 20 | 1501 Reflective Hull | 10 | 25 | 5 | 50000 | `1 0 0 1 0` | 2 | 100 | `5 5` |
| Scout | 4.01 | 22 | 1501 Reflective Hull | 20 | 50 | 7 | 60000 | `1 0 0 1 0` | 2 | 100 | `5 5` |
| Fighter | 4.02 | 24 | 1502 Quarter Shields | 35 | 100 | 10 | 60000 | `1 0 0 1 0` | 2 | 5 | `5 5` |
| Assault Scout | 4.03 | 26 | 1502 Quarter Shields | 75 | 175 | 13 | 65000 | `2 0 0 1 0` | 3 | 5 | `5 5 5` |
| Patrol Craft | 4.04 | 28 | 1503 Binary Shield | 125 | 225 | 15 | 70000 | `2 1 1 0 0` | 4 | 10 | `10 10 10 10` |
| Corvette | 4.05 | 30 | 1503 Binary Shield | 200 | 275 | 18 | 70000 | `2 2 2 0 0` | 6 | 20 | `20 20 20 20 20 20` |
| Frigate | 4.06 | 32 | 1504 Torus Shield | 250 | 400 | 20 | 80000 | `2 1 1 2 0` | 6 | 25 | `25 25 25 25 25 25` |
| Lt. Destroyer | 4.07 | 34 | 1504 Torus Shield | 300 | 600 | 23 | 90000 | `2 1 1 2 0` | 6 | 30 | `30 30 30 30 30 30` |
| Hv. Destroyer | 4.08 | 36 | 1505 Helical Field | 400 | 550 | 25 | 100000 | `2 2 2 2 0` | 8 | 35 | `35 35 35 35 35 35 35 35` |
| Lt. Cruiser | 4.09 | 38 | 1505 Helical Field | 500 | 400 | 27 | 130000 | `3 2 2 2 1` | 9 | 40 | `40 40 40 40 40 40 40 40 40` |
| Hv. Cruiser | 5.00 | 40 | 1506 Stasis Generator | 600 | 300 | 30 | 150000 | `4 2 2 3 1` | 11 | 50 | `50 50 50 50 50 50 50 50 50 50 50` |

#### D'phak

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 4.00 | 30 | 1501 Reflective Hull | 100 | 100 | 10 | 80000 | `1 0 0 1 0` | 2 | 100 | `2 2` |
| Scout | 4.01 | 32 | 1501 Reflective Hull | 200 | 200 | 13 | 85000 | `2 1 1 1 0` | 5 | 100 | `2 2 2 2 2` |
| Fighter | 4.02 | 35 | 1501 Reflective Hull | 300 | 350 | 17 | 100000 | `2 2 2 2 0` | 8 | 100 | `3 3 3 3 3 3 3 3` |
| Assault Scout | 4.03 | 38 | 1502 Quarter Shields | 400 | 450 | 20 | 150000 | `3 2 2 3 0` | 10 | 4 | `4 4 4 4 4 4 4 4 4 4` |
| Patrol Craft | 4.04 | 40 | 1502 Quarter Shields | 500 | 600 | 23 | 155000 | `3 3 3 3 0` | 12 | 4 | `4 4 4 4 4 4 4 4 4 4 4 4` |
| Corvette | 4.05 | 50 | 1502 Quarter Shields | 600 | 700 | 27 | 140000 | `3 3 3 3 0` | 12 | 5 | `5 5 5 5 5 5 5 5 5 5 5 5` |
| Frigate | 4.06 | 55 | 1503 Binary Shield | 700 | 750 | 30 | 160000 | `4 3 3 4 0` | 14 | 10 | `10 10 10 10 10 10 10 10 10 10 10 10 10 10` |
| Lt. Destroyer | 4.07 | 60 | 1504 Torus Shield | 800 | 900 | 33 | 180000 | `4 4 4 4 0` | 16 | 15 | `15 15 15 15 15 15 15 15 15 15 15 15 15 15 15 15` |
| Hv. Destroyer | 4.08 | 65 | 1504 Torus Shield | 1000 | 700 | 35 | 190000 | `4 4 4 4 0` | 16 | 16 | `16 16 16 16 16 16 16 16 16 16 16 16 16 16 16 16` |
| Lt. Cruiser | 4.09 | 70 | 1505 Helical Field | 2000 | 600 | 37 | 100000 | `4 4 4 4 0` | 16 | 18 | `18 18 18 18 18 18 18 18 18 18 18 18 18 18 18 18` |
| Hv. Cruiser | 5.00 | 75 | 1506 Stasis Generator | 4000 | 500 | 40 | 150000 | `5 4 4 5 0` | 18 | 20 | `20 20 20 20 20 20 20 20 20 20 20 20 20 20 20 20 20 20` |

#### Aard

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 4.00 | 10 | 1502 Quarter Shields | 50 | 200 | 20 | 300000 | `1 1 1 1 0` | 4 | 0 | `0 0 0 0` |
| Scout | 4.01 | 18 | 1502 Quarter Shields | 80 | 400 | 23 | 200000 | `1 1 1 1 0` | 4 | 1 | `1 1 1 1` |
| Fighter | 4.02 | 25 | 1503 Binary Shield | 100 | 500 | 27 | 90000 | `2 1 1 2 0` | 6 | 2 | `2 2 2 2 2 2` |
| Assault Scout | 4.03 | 33 | 1503 Binary Shield | 175 | 700 | 30 | 95000 | `2 1 1 2 0` | 6 | 3 | `3 3 3 3 3 3` |
| Patrol Craft | 4.04 | 37 | 1504 Torus Shield | 250 | 850 | 33 | 100000 | `2 2 2 2 0` | 8 | 4 | `4 4 4 4 4 4 4 4` |
| Corvette | 4.05 | 40 | 1504 Torus Shield | 400 | 700 | 37 | 100000 | `3 2 2 2 0` | 9 | 5 | `5 5 5 5 5 5 5 5 5` |
| Frigate | 4.06 | 45 | 1505 Helical Field | 500 | 975 | 40 | 120000 | `3 2 2 3 0` | 10 | 8 | `8 8 8 8 8 8 8 8 8 8` |
| Lt. Destroyer | 4.07 | 50 | 1505 Helical Field | 600 | 1000 | 42 | 140000 | `4 2 2 3 1` | 11 | 10 | `10 10 10 10 10 10 10 10 10 10 10` |
| Hv. Destroyer | 4.08 | 55 | 1506 Stasis Generator | 800 | 1500 | 45 | 160000 | `4 3 3 3 1` | 13 | 12 | `12 12 12 12 12 12 12 12 12 12 12 12 12` |
| Lt. Cruiser | 4.09 | 58 | 1506 Stasis Generator | 900 | 2750 | 47 | 170000 | `4 3 3 4 2` | 14 | 15 | `15 15 15 15 15 15 15 15 15 15 15 15 15 15` |
| Hv. Cruiser | 5.00 | 60 | 1507 Null Stasis Array | 1000 | 3500 | 50 | 175000 | `4 4 4 4 3` | 16 | 30 | `30 30 30 30 30 30 30 30 30 30 30 30 30 30 30 30` |

#### Ermigen

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 5.00 | 40 | 1501 Reflective Hull | 500 | 350 | 90 | 150000 | `2 2 2 2 0` | 8 | 100 | `25 25 25 25 25 25 25 25` |
| Scout | 5.01 | 45 | 1501 Reflective Hull | 750 | 400 | 85 | 160000 | `2 2 2 2 0` | 8 | 100 | `30 30 30 30 30 30 30 30` |
| Fighter | 5.02 | 48 | 1502 Quarter Shields | 1000 | 500 | 70 | 170000 | `3 2 2 3 0` | 10 | 35 | `35 35 35 35 35 35 35 35 35 35` |
| Assault Scout | 5.03 | 50 | 1502 Quarter Shields | 1500 | 650 | 65 | 165000 | `3 3 3 3 1` | 12 | 38 | `38 38 38 38 38 38 38 38 38 38 38 38` |
| Patrol Craft | 5.04 | 55 | 1503 Binary Shield | 2500 | 800 | 60 | 170000 | `3 3 3 3 1` | 12 | 40 | `40 40 40 40 40 40 40 40 40 40 40 40` |
| Corvette | 5.05 | 60 | 1503 Binary Shield | 2750 | 900 | 65 | 150000 | `4 3 3 4 2` | 14 | 50 | `50 50 50 50 50 50 50 50 50 50 50 50 50 50` |
| Frigate | 5.06 | 70 | 1504 Torus Shield | 3500 | 1000 | 50 | 160000 | `4 4 4 4 2` | 16 | 65 | `65 65 65 65 65 65 65 65 65 65 65 65 65 65 65 65` |
| Lt. Destroyer | 5.07 | 80 | 1505 Helical Field | 4000 | 1200 | 55 | 175000 | `4 4 4 4 3` | 16 | 70 | `70 70 70 70 70 70 70 70 70 70 70 70 70 70 70 70` |
| Hv. Destroyer | 5.08 | 90 | 1505 Helical Field | 5000 | 1000 | 50 | 150000 | `5 4 4 5 3` | 18 | 80 | `80 80 80 80 80 80 80 80 80 80 80 80 80 80 80 80 80 80` |
| Lt. Cruiser | 5.09 | 100 | 1506 Stasis Generator | 7600 | 800 | 65 | 200000 | `5 5 5 5 4` | 20 | 95 | `95 95 95 95 95 95 95 95 95 95 95 95 95 95 95 95 95 95 95 95` |
| Hv. Cruiser | 6.00 | 100 | 1507 Null Stasis Array | 8900 | 400 | 70 | 150000 | `5 5 5 5 5` | 20 | 100 | `100 100 100 100 100 100 100 100 100 100 100 100 100 100 100 100 100 100 100 100` |

#### Titarian

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 4.00 | 100 | 1510 Shift Distortion | 50 | 2000 | 100 | 50000 | `1 0 0 0 0` | 1 | 5 | `5` |
| Scout | 4.01 | 5 | 1501 Reflective Hull | 50 | 50 | 12 | 100000 | `1 0 0 1 0` | 2 | 100 | `10 10` |
| Fighter | 4.02 | 10 | 1502 Quarter Shields | 75 | 100 | 14 | 100000 | `1 1 1 1 0` | 4 | 17 | `17 17 17 17` |
| Assault Scout | 4.03 | 15 | 1502 Quarter Shields | 100 | 210 | 16 | 100000 | `2 1 1 1 0` | 5 | 20 | `20 20 20 20 20` |
| Patrol Craft | 4.04 | 20 | 1503 Binary Shield | 150 | 300 | 18 | 100000 | `2 1 1 2 0` | 6 | 25 | `25 25 25 25 25 25` |
| Corvette | 4.05 | 25 | 1503 Binary Shield | 300 | 368 | 20 | 125000 | `3 1 1 2 0` | 7 | 27 | `27 27 27 27 27 27 27` |
| Frigate | 4.06 | 75 | 1504 Torus Shield | 700 | 476 | 24 | 175000 | `3 1 1 3 0` | 8 | 30 | `30 30 30 30 30 30 30 30` |
| Lt. Destroyer | 4.07 | 35 | 1504 Torus Shield | 1700 | 634 | 28 | 180000 | `2 2 2 2 1` | 8 | 35 | `35 35 35 35 35 35 35 35` |
| Hv. Destroyer | 4.08 | 40 | 1505 Helical Field | 3000 | 565 | 32 | 190000 | `3 2 2 2 1` | 9 | 40 | `40 40 40 40 40 40 40 40 40` |
| Lt. Cruiser | 4.09 | 45 | 1505 Helical Field | 4500 | 450 | 36 | 200000 | `3 2 2 3 2` | 10 | 30 | `30 30 30 30 30 30 30 30 30 30` |
| Hv. Cruiser | 5.00 | 50 | 1506 Stasis Generator | 6000 | 500 | 40 | 250000 | `3 3 3 3 2` | 12 | 25 | `25 25 25 25 25 25 25 25 25 25 25 25` |

#### Quai Pa'loi

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 4.04 | 35 | 1501 Reflective Hull | 500 | 250 | 10 | 70000 | `1 1 1 1 0` | 4 | 100 | `5 5 5 5` |
| Scout | 4.05 | 45 | 1501 Reflective Hull | 550 | 220 | 12 | 80000 | `2 1 1 2 0` | 6 | 100 | `10 10 10 10 10 10` |
| Fighter | 4.06 | 55 | 1502 Quarter Shields | 400 | 200 | 14 | 90000 | `2 2 2 2 0` | 8 | 38 | `38 38 38 38 38 38 38 38` |
| Assault Scout | 4.07 | 60 | 1502 Quarter Shields | 900 | 250 | 18 | 95000 | `3 2 2 2 0` | 9 | 29 | `29 29 29 29 29 29 29 29 29` |
| Patrol Craft | 4.08 | 65 | 1503 Binary Shield | 500 | 850 | 22 | 100000 | `3 2 2 3 0` | 10 | 40 | `40 40 40 40 40 40 40 40 40 40` |
| Corvette | 4.09 | 60 | 1503 Binary Shield | 2100 | 750 | 26 | 110000 | `3 3 3 3 1` | 12 | 28 | `28 28 28 28 28 28 28 28 28 28 28 28` |
| Frigate | 5.00 | 70 | 1504 Torus Shield | 1200 | 700 | 30 | 120000 | `4 3 3 3 1` | 13 | 37 | `37 37 37 37 37 37 37 37 37 37 37 37 37` |
| Lt. Destroyer | 5.01 | 75 | 1504 Torus Shield | 1600 | 650 | 34 | 130000 | `4 3 3 4 2` | 14 | 25 | `25 25 25 25 25 25 25 25 25 25 25 25 25 25` |
| Hv. Destroyer | 5.02 | 77 | 1505 Helical Field | 1800 | 600 | 40 | 140000 | `4 4 4 4 2` | 16 | 65 | `65 65 65 65 65 65 65 65 65 65 65 65 65 65 65 65` |
| Lt. Cruiser | 5.03 | 80 | 1505 Helical Field | 2400 | 550 | 44 | 150000 | `5 4 4 4 3` | 17 | 40 | `40 40 40 40 40 40 40 40 40 40 40 40 40 40 40 40 40` |
| Hv. Cruiser | 5.04 | 70 | 1506 Stasis Generator | 3000 | 500 | 48 | 160000 | `5 4 4 5 3` | 18 | 50 | `50 50 50 50 50 50 50 50 50 50 50 50 50 50 50 50 50 50` |

#### Scavengers

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 4.00 | 100 | 1501 Reflective Hull | 1750 | 500 | 10 | 80000 | `1 1 1 1 0` | 4 | 100 | `5 5 5 5` |
| Scout | 4.01 | 80 | 1501 Reflective Hull | 1000 | 700 | 15 | 83000 | `1 1 1 1 0` | 4 | 100 | `10 10 10 10` |
| Fighter | 4.02 | 75 | 1502 Quarter Shields | 2050 | 750 | 20 | 87000 | `1 1 1 1 0` | 4 | 15 | `15 15 15 15` |
| Assault Scout | 4.03 | 75 | 1502 Quarter Shields | 2000 | 800 | 25 | 90000 | `2 1 1 1 0` | 5 | 15 | `15 15 15 15 15` |
| Patrol Craft | 4.04 | 60 | 1503 Binary Shield | 2750 | 850 | 30 | 95000 | `2 1 1 2 0` | 6 | 15 | `15 15 15 15 15 15` |
| Corvette | 4.05 | 58 | 1503 Binary Shield | 2950 | 900 | 35 | 100000 | `3 1 1 2 0` | 7 | 15 | `15 15 15 15 15 15 15` |
| Frigate | 4.06 | 50 | 1504 Torus Shield | 3100 | 1100 | 40 | 125000 | `3 2 2 2 0` | 9 | 15 | `15 15 15 15 15 15 15 15 15` |
| Lt. Destroyer | 4.07 | 45 | 1504 Torus Shield | 3350 | 1200 | 45 | 130000 | `3 2 2 3 0` | 10 | 15 | `15 15 15 15 15 15 15 15 15 15` |
| Hv. Destroyer | 4.08 | 40 | 1505 Helical Field | 3600 | 1500 | 50 | 145000 | `3 3 3 3 1` | 12 | 15 | `15 15 15 15 15 15 15 15 15 15 15 15` |
| Lt. Cruiser | 4.09 | 40 | 1505 Helical Field | 3800 | 1200 | 55 | 150000 | `4 3 3 3 2` | 13 | 15 | `15 15 15 15 15 15 15 15 15 15 15 15 15` |
| Hv. Cruiser | 5.00 | 40 | 1506 Stasis Generator | 4000 | 1000 | 60 | 160000 | `4 3 3 4 3` | 14 | 25 | `25 25 25 25 25 25 25 25 25 25 25 25 25 25` |

#### Icon

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 4.00 | 25 | 1501 Reflective Hull | 55 | 50 | 10 | 50000 | `1 1 1 1 1` | 4 | 100 | `5 5 5 5` |
| Scout | 4.01 | 30 | 1501 Reflective Hull | 260 | 150 | 15 | 70000 | `1 2 2 1 1` | 6 | 100 | `5 5 5 5 5 5` |
| Fighter | 4.02 | 32 | 1502 Quarter Shields | 580 | 250 | 20 | 80000 | `2 2 2 2 2` | 8 | 5 | `5 5 5 5 5 5 5 5` |
| Assault Scout | 4.03 | 35 | 1502 Quarter Shields | 960 | 350 | 30 | 100000 | `2 2 2 2 2` | 8 | 5 | `5 5 5 5 5 5 5 5` |
| Patrol Craft | 4.04 | 47 | 1502 Quarter Shields | 1000 | 450 | 40 | 105000 | `2 3 3 2 2` | 10 | 5 | `5 5 5 5 5 5 5 5 5 5` |
| Corvette | 4.05 | 55 | 1503 Binary Shield | 2110 | 550 | 50 | 125000 | `3 3 3 3 3` | 12 | 5 | `5 5 5 5 5 5 5 5 5 5 5 5` |
| Frigate | 4.06 | 65 | 1503 Binary Shield | 3130 | 650 | 60 | 150000 | `3 3 3 3 3` | 12 | 5 | `5 5 5 5 5 5 5 5 5 5 5 5` |
| Lt. Destroyer | 4.07 | 75 | 1504 Torus Shield | 4350 | 750 | 70 | 160000 | `3 4 4 3 3` | 14 | 5 | `5 5 5 5 5 5 5 5 5 5 5 5 5 5` |
| Hv. Destroyer | 4.08 | 85 | 1504 Torus Shield | 5137 | 650 | 80 | 175000 | `4 4 4 4 4` | 16 | 5 | `5 5 5 5 5 5 5 5 5 5 5 5 5 5 5 5` |
| Lt. Cruiser | 4.09 | 90 | 1505 Helical Field | 7150 | 550 | 90 | 180000 | `4 5 5 4 4` | 18 | 5 | `5 5 5 5 5 5 5 5 5 5 5 5 5 5 5 5 5 5` |
| Hv. Cruiser | 5.00 | 100 | 1509 Terminex Projection | 8000 | 650 | 250 | 250000 | `5 5 5 5 5` | 20 | 25 | `25 25 25 25 25 25 25 25 25 25 25 25 25 25 25 25 25 25 25 25` |

#### The Guild

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 4.00 | 20 | 1501 Reflective Hull | 100 | 350 | 55 | 50000 | `1 0 0 1 0` | 2 | 100 | `5 5` |
| Scout | 4.01 | 25 | 1501 Reflective Hull | 200 | 400 | 77 | 60000 | `1 0 0 1 0` | 2 | 100 | `5 5` |
| Fighter | 4.02 | 35 | 1502 Quarter Shields | 350 | 450 | 100 | 60000 | `1 0 0 1 0` | 2 | 5 | `5 5` |
| Assault Scout | 4.03 | 100 | 1502 Quarter Shields | 750 | 500 | 130 | 65000 | `2 0 0 1 0` | 3 | 5 | `5 5 5` |
| Patrol Craft | 4.04 | 45 | 1503 Binary Shield | 1250 | 550 | 150 | 70000 | `2 1 1 0 0` | 4 | 10 | `10 10 10 10` |
| Corvette | 4.05 | 55 | 1503 Binary Shield | 1500 | 575 | 180 | 70000 | `2 2 2 0 0` | 6 | 20 | `20 20 20 20 20 20` |
| Frigate | 4.06 | 65 | 1504 Torus Shield | 1750 | 600 | 200 | 80000 | `2 1 1 2 0` | 6 | 25 | `25 25 25 25 25 25` |
| Lt. Destroyer | 4.07 | 55 | 1504 Torus Shield | 2000 | 650 | 230 | 90000 | `2 1 1 2 0` | 6 | 30 | `30 30 30 30 30 30` |
| Hv. Destroyer | 4.08 | 45 | 1506 Stasis Generator | 2500 | 670 | 250 | 100000 | `2 2 2 2 0` | 8 | 35 | `35 35 35 35 35 35 35 35` |
| Lt. Cruiser | 4.09 | 35 | 1506 Stasis Generator | 3000 | 700 | 270 | 130000 | `3 2 2 2 1` | 9 | 40 | `40 40 40 40 40 40 40 40 40` |
| Hv. Cruiser | 5.00 | 25 | 1507 Null Stasis Array | 3500 | 750 | 300 | 150000 | `4 2 2 3 1` | 11 | 50 | `50 50 50 50 50 50 50 50 50 50 50` |

#### Phaedor Moch

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 5.00 | 100 | 1501 Reflective Hull | 500 | 5000 | 200 | 70000 | `2 1 0 0 0` | 3 | 100 | `5 5 5` |
| Scout | 5.01 | 95 | 1501 Reflective Hull | 550 | 3220 | 212 | 80000 | `2 5 1 2 5` | 10 | 100 | `10 10 10 10 10 10 10 10 10 10` |
| Fighter | 5.02 | 90 | 1501 Reflective Hull | 400 | 1200 | 214 | 90000 | `2 2 2 2 0` | 8 | 100 | `38 38 38 38 38 38 38 38` |
| Assault Scout | 5.03 | 85 | 1502 Quarter Shields | 900 | 950 | 218 | 95000 | `3 2 2 2 0` | 9 | 29 | `29 29 29 29 29 29 29 29 29` |
| Patrol Craft | 5.04 | 80 | 1502 Quarter Shields | 500 | 850 | 222 | 100000 | `3 2 2 3 0` | 10 | 40 | `40 40 40 40 40 40 40 40 40 40` |
| Corvette | 5.05 | 75 | 1503 Binary Shield | 2100 | 750 | 216 | 130000 | `3 3 3 3 1` | 12 | 28 | `28 28 28 28 28 28 28 28 28 28 28 28` |
| Frigate | 5.06 | 70 | 1503 Binary Shield | 1200 | 700 | 200 | 170000 | `4 3 3 3 1` | 13 | 37 | `37 37 37 37 37 37 37 37 37 37 37 37 37` |
| Lt. Destroyer | 5.07 | 65 | 1503 Binary Shield | 1600 | 650 | 194 | 175000 | `4 3 3 4 2` | 14 | 25 | `25 25 25 25 25 25 25 25 25 25 25 25 25 25` |
| Hv. Destroyer | 5.08 | 60 | 1504 Torus Shield | 1800 | 600 | 180 | 180000 | `4 4 4 4 2` | 16 | 65 | `65 65 65 65 65 65 65 65 65 65 65 65 65 65 65 65` |
| Lt. Cruiser | 5.09 | 55 | 1504 Torus Shield | 2400 | 550 | 174 | 190000 | `5 4 4 4 3` | 17 | 40 | `40 40 40 40 40 40 40 40 40 40 40 40 40 40 40 40 40` |
| Hv. Cruiser | 6.00 | 100 | 1504 Torus Shield | 3000 | 500 | 158 | 200000 | `0 1 3 5 3` | 9 | 50 | `50 50 50 50 50 50 50 50 50` |

#### Void Dwellers

| Class | Tech | Skill | Shield | Hull | Accel | Regen | Range (km) | Gun nodes | Active | Start level | Initial charges |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|---:|---|
| Shuttle | 4.00 | 20 | 1501 Reflective Hull | 10 | 25 | 5 | 50000 | `1 0 0 1 0` | 2 | 100 | `5 5` |
| Scout | 4.01 | 22 | 1501 Reflective Hull | 20 | 50 | 7 | 60000 | `1 0 0 1 0` | 2 | 100 | `5 5` |
| Fighter | 4.02 | 24 | 1502 Quarter Shields | 35 | 100 | 10 | 60000 | `1 0 0 1 0` | 2 | 5 | `5 5` |
| Assault Scout | 4.03 | 26 | 1502 Quarter Shields | 75 | 175 | 13 | 65000 | `2 0 0 1 0` | 3 | 5 | `5 5 5` |
| Patrol Craft | 4.04 | 28 | 1503 Binary Shield | 125 | 225 | 15 | 70000 | `2 1 1 0 0` | 4 | 10 | `10 10 10 10` |
| Corvette | 4.05 | 30 | 1503 Binary Shield | 200 | 275 | 18 | 70000 | `2 2 2 0 0` | 6 | 20 | `20 20 20 20 20 20` |
| Frigate | 4.06 | 32 | 1504 Torus Shield | 250 | 400 | 20 | 80000 | `2 1 1 2 0` | 6 | 25 | `25 25 25 25 25 25` |
| Lt. Destroyer | 4.07 | 34 | 1504 Torus Shield | 300 | 600 | 23 | 90000 | `2 1 1 2 0` | 6 | 30 | `30 30 30 30 30 30` |
| Hv. Destroyer | 4.08 | 36 | 1505 Helical Field | 400 | 550 | 25 | 100000 | `2 2 2 2 0` | 8 | 35 | `35 35 35 35 35 35 35 35` |
| Lt. Cruiser | 4.09 | 38 | 1505 Helical Field | 500 | 400 | 27 | 130000 | `3 2 2 2 1` | 9 | 40 | `40 40 40 40 40 40 40 40 40` |
| Hv. Cruiser | 5.00 | 40 | 1506 Stasis Generator | 600 | 300 | 30 | 150000 | `4 2 2 3 1` | 11 | 50 | `50 50 50 50 50 50 50 50 50 50 50` |


## Appendix E: Data file formats

```text
WEAPON.DTA   864 bytes  = 72 records x 12 bytes
  int16 damage; int16 energy; byte dmgtype[4]; int32 range
  record 1..57 = offensive weapons
  record 58..71 = shield IDs 1500..1513
  record 72 = alien generic weapon

CARGO.DTA    3550 bytes = 142 records x 25 bytes
  string[20] name; uint16 size; uint16 index

SHIPS.DTA    8954 bytes = 121 records x 74 bytes
  int32 relx,rely,relz,range; int16 techlevel,skill,shield,
  battery,shieldlevel,hulldamage,dx,dy,dz,maxhull,accelmax,
  regen,picx; byte damages[7]; byte gunnodes[5]; byte charges[20]

CONTACT0.DTA 341 bytes = 11 records x 31 bytes
  string[15] name; int16 techmin,techmax,anger,congeniality,
  victory,id,conindex; byte war
```

## Appendix F: Reproduction commands

```powershell
python tools/softlib.py install/IS.EXE install/IS.002 install/IS.003 extracted
python tools/generate_tables.py
python analysis/combat_math.py
```

The generated CSVs remain as machine-readable companions, but this markdown file is self-contained.
