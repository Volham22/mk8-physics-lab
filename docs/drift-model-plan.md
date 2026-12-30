# Plan: a better drift model for mk8-physics-lab

For Claude Code, working in this repository. Read `AGENTS.md`, `post_mortem.md`, the drift items in `TODO.md` and the drift sections of `docs/mk8dx-memory-discovery.md` first.

## Goal

The drift in the simulation should feel like Mario Kart 8 Deluxe 4.0.0. The user reports that it turns "too hard". The current model (`models/mk8dx-4.0.0-drift.v1.json`, `crates/kart-dynamics/src/drift.rs`) fits measured curves with lookup tables (yaw kick, yaw target per stick, slip target per stick, release yaw template). The aim is a model built on the game's own state variables, with fewer special cases.

## Rules (from `AGENTS.md`, do not relax)

- Label every statement as observation, hypothesis or verified fact.
- Change one physics subsystem at a time: path, then yaw, then entry, then release.
- All `u*`, `v*`, `e*`, `f*` windows are now training data. Freeze and commit the model and plans before recording new evaluation data.
- Never change reference measurements. Keep tolerances: timing 4 updates, radius 15%, heading 8 degrees, position 40 units.
- No game code, assets or keys in the repository. Record addresses, offsets, constants and short descriptions only.
- Live sessions need the user present. Ask first.

## Step 1: camera change (viewer only, not a physics change)

**Hypothesis:** part of the "turns too hard" feeling comes from the chase camera. It follows the chassis heading, which points 45 to 50 degrees inside the direction of travel during a drift. The heading also turns about 30 degrees in the first 16 updates.

In `crates/kart-viewer/src/main.rs`, function `chase_camera`, replace the `let forward = ...` line with:

```rust
let mut forward = Vec3::new(h.sin() as f32, 0.0, h.cos() as f32);
let s = sim.kart.state();
if s.drift.is_some() {
    let travel = Vec3::new(s.movement[0] as f32, 0.0, s.movement[2] as f32)
        .normalize_or(forward);
    forward = forward.lerp(travel, 0.7).normalize_or(forward);
}
```

- This code has not been compiled. Run fmt, clippy and tests.
- `0.7` is a taste setting, not a measurement. Make it a named constant.
- **Stop and ask the user to test it** (`cargo run -p kart-viewer`). Record the verdict before judging the physics by feel.

Related facts for the user's test: on a keyboard, holding the arrow toward the drift gives the tightest turn. Releasing it widened the measured radius from about 185 to about 340 units (entry speed 7.1).

## What an offline test already showed

### Candidate path structure (hypothesis)

A drift angle ramps toward a constant target, and the direction of travel follows `heading - angle` with a first-order lag:

```
at landing (press + 15):  path = path held during the hop
                          angle = dir * wrap(heading - path)
each update:              angle -> target   (+rate below it, -2 deg above it)
                          path += (1 - keep) * wrap(heading - dir * angle - path)
```

Fitted on `u*` only, from landing to release: `target = 43.51 deg`, `rate = 1.514 deg/update`, `keep = 0.840`. The stick does not appear.

Slip angle RMSE in degrees, with the **recorded heading as input**:

| Set | Candidate (3 parameters) | Re-implementation of the v1 path law |
|---|---|---|
| `u*` (fit) | 0.46 | 0.81 |
| `v*` | 0.51 | 0.74 |
| `e*` (7 windows) | 0.99 | 0.98 |
| `f*` (8 windows) | 0.85 | 1.03 |

Why this is plausible: with a lag, steady slip is `target + keep / (1 - keep) * yaw`, about `43.5 + 5.25 * yaw`. That gives 45.1 at yaw 0.305 and 50.6 at yaw 1.35, close to the measured 45.15 and 50.5 to 50.7. So the per-stick slip table may only be a side effect of the yaw rate.

**Limits of this test:**

- The v1 re-implementation gives 0.81 degrees where the report gives 0.58. Find out why (windows or initialisation) before claiming an improvement. Compare inside `simulation-runner`.
- It tests the path only, not the yaw law.
- `v*` had already been looked at, so it is not blind.
- **The release is not solved.** A constant angle decrement (0.92 per update) gave 2.1 degrees on `u*` and 3.1 on `v*`.

The script is in the appendix.

### Hints from Mario Kart Wii (not MK8DX evidence)

[Kinoko](https://github.com/vabold/Kinoko) (MIT) reimplements MKWii physics; see `source/game/kart/KartMove.cc`. MK8DX drifting is not the same, so use it only to decide what to look for. Do not copy its constants.

| Kinoko (MKWii) | What it could replace here |
|---|---|
| Outside drift angle with a target; movement direction follows heading plus this angle | slip target table and path law |
| Direction is frozen during the hop; rotation is multiplied by 1.4 mid-hop; the angle turned during the hop seeds the drift angle | yaw kick table and the "wrong way" path swing |
| Yaw = tightness x filtered stick, remapped in a drift to `0.6 + 0.4 * x` | yaw target table |
| Stick passes through a first-order "reactivity" filter | yaw approach factor |
| Angle decreases by a fixed amount after release | release law (failed in the simple test above) |
| Charge +2 per frame, +5 when the stick is over 0.4 toward the drift | matches the measured +2/+5 |

Checks against our data:

- Measured yaw targets for stick in, neutral, out (1.3255, 0.8324, 0.3054) have ratios 1 / 0.63 / 0.23. The Kinoko formula gives 1 / 0.6 / 0.2.
- **Half stick does not fit:** the formula predicts about 1.06 and 0.53; we measured 0.97 and 0.44. Also, `d` charges at +2, so the MK8DX threshold or stick mapping differs.
- The measured yaw jump (0.65 per unit of stick) is not explained by a simple filter.

## Step 2: analyse the existing memory blocks (offline, TODO item 35)

`captures/suyu-discovery-fw225-drift-v5/*.block.ndjson` holds 2048 bytes from `0x216372CE00`, polled every 4 ms, for `fA` to `fH`. The captures are ignored by Git, so check that they are still on disk. The kart object was at `0x216372CE68` in the wall sessions, which is block offset 104. Verify this holds for `drift-v5` (position and charge must read correctly).

| Field | Kart offset | Block offset |
|---|---|---|
| velocity remainder `o` (vec3) | +88 | 192 |
| direction `d` (vec3) | +764 | 868 |
| speed `s` | +892 | 996 |
| movement (vec3) | +1364 | 1468 |
| forward speed | +1396 | 1500 |
| drift charge | +1672 | 1776 |

Write a `tools/` script that:

1. Aligns block samples to game updates.
2. Compares `d` with the movement direction and with the chassis heading, during and outside drifts. Is `d` the direction of travel?
3. Compares `s` with the movement length and with the forward speed.
4. Scans every float (and vec3 or quaternion) for a drift angle candidate: flat at rest, ramps after landing toward about 43 degrees (or 0.76 rad, or its sine or cosine), returns after release, mirrors between left and right.
5. Scans for a filtered stick value and a hop-direction vector.

Report found and not found. If there is no candidate, the angle may live in another object: go to step 3.

## Step 3: GDB watchpoints (live, ask the user first)

Start from `tools/gdb/wall-v2.gdb` and `docs/gdb-watchpoint-session.md`. Read only, at most 4 watchpoints. Verify every address after launch (`$kart+44` reads about (185.6, 1000, 60) on the grid).

```
set $kart=0x216372ce68
# drift charge: leads into the drift code
watch -location *(float*)($kart+1672)
commands
silent
printf "C pc=%lx lr=%lx %g\n", $pc, $x30, *(float*)($kart+1672)
continue &
end
# chassis forward x (profile orientation + 24): leads to the kart angle
watch -location *(float*)0x2163726bb8
commands
silent
printf "F pc=%lx lr=%lx %g\n", $pc, $x30, *(float*)0x2163726bb8
continue &
end
```

- The reported PC is the instruction after the store. GDB hides writes that do not change the value.
- The orientation matrix is probably a render copy. Walk back from copy to copy to the source value in the physics state.
- Also watch `d` (+764) during a drift.
- The charge writer may not compute the rotation. Follow callers.
- A previous static read found no access to offset 1672 in `0x80180000` to `0x80195000`, so expect code outside that range.
- Watchpoints slow the game. These captures are training data only.

Questions to answer: which variable holds the chassis yaw rate; how the stick is filtered and remapped in a drift; where the drift angle is stored and how it changes (ramp, clamp, decay); what happens at hop, landing and release; which constants come from `PRMT` or other parameter tables (`tools/game_params.py`).

## Step 4: model v2

- New file `models/mk8dx-4.0.0-drift.v2.json`. Keep v1 for comparison.
- Replace one law at a time. Order: path, yaw, hop and entry, release.
- Prefer variables and constants seen in memory or code over fitted tables. Mark anything taken from code as a hypothesis until a capture confirms it.
- After each change, run `simulation-runner score` on every scenario file and `tools/drift_perception.py`. Non-drift outputs must stay byte-identical.
- Accept a change if it is no worse on every drift set and removes parameters or special cases, or clearly lowers the error. Otherwise reject it and record why.

## Step 5: fresh evaluation

Freeze and commit, then record new plans with conditions not used before: other stick pairs, stick changes, other entry speeds, chains. Handle late keys as in TODO items 31 and 32. Stages 2 and 3 and their boosts are still unmeasured and need a larger flat area (item 26). A better path or yaw law does not cover them.

## Report after each step

Experiments run, metrics before and after, regression results, remaining discrepancies, assumptions added.

## Appendix: offline test script

Run from the repository root:

```sh
python3 -I theta.py experiments/mk8dx-4.0.0-drift-scenarios.v1.ndjson \
  experiments/mk8dx-4.0.0-drift-eval-scenarios.v1.ndjson \
  experiments/mk8dx-4.0.0-drift-eval2-scenarios.v1.ndjson
```

It reads only windows whose id ends in `-drift`, and only the first drift of each.

```python
import json,math,sys,itertools
def wrap(a): return (a+180)%360-180
def load(path):
    out=[]
    for l in open(path):
        d=json.loads(l)
        if 'inputs' not in d or not d['id'].endswith('-drift'): continue
        v=[r['values'] for r in d['reference']]
        H=[x['heading_deg'] for x in v]
        P=[math.degrees(math.atan2(x['movement_x'],x['movement_z'])) for x in v]
        I=d['inputs']
        press=next(i for i,x in enumerate(I) if x['drift'])
        rel=next((i for i in range(press,len(I)) if not I[i]['drift']),len(I))
        dr=next(x['steer'] for x in I[press:] if x['steer'])
        X=[x['steer']*dr*(0.5 if x.get('half_stick') else 1) for x in I]
        n=min(len(H),len(I))
        out.append(dict(id=d['id'],H=H,P=P,X=X,L=press+15,R=min(rel,n),n=n,dr=dr))
    return out
def theta_model(w,target,rate,k,delta=None):
    H,P,dr=w['H'],w['P'],w['dr']; L=w['L']
    path=P[L-1]; th=dr*wrap(H[L-1]-path); res={}
    end=w['n'] if delta is not None else w['R']
    for i in range(L,end):
        if i<w['R']:
            th = min(th+rate,target) if th<target else max(th-2,target)
        else: th=max(th-delta,0)
        path+= (1-k)*wrap(H[i]-dr*th-path)
        res[i]=path
    return res
TAB={-1:45.2,-0.5:46.0,0:47.85,0.5:48.4,1:50.5}
def interp(x):
    ks=sorted(TAB)
    for a,b in zip(ks,ks[1:]):
        if x<=b: return TAB[a]+(TAB[b]-TAB[a])*(x-a)/(b-a)
    return TAB[1]
def current(w):
    H,P,dr=w['H'],w['P'],w['dr']; L=w['L']
    path=P[L-1]; rate=0; res={}
    for i in range(L,w['R']):
        r=dr*wrap(H[i]-H[i-1]); slip=dr*wrap(H[i]-path)
        rate+=0.22*(r+0.06*(slip-interp(w['X'][i]))-rate)
        path+=dr*rate; res[i]=path
    return res
def rmse(ws,f,phase='drift'):
    s=0;n=0
    for w in ws:
        res=f(w)
        for i,p in res.items():
            if (i<w['R'])==(phase=='drift'):
                s+=wrap(p-w['P'][i])**2;n+=1
    return math.sqrt(s/n),n
ws=load(sys.argv[1])
fit=[w for w in ws if w['id'][0]=='u']; held=[w for w in ws if w['id'][0]=='v']
def search(x0,steps,obj,it=60):
    x=list(x0);best=obj(x)
    for _ in range(it):
        moved=False
        for j in range(len(x)):
            for s in (steps[j],-steps[j]):
                y=list(x);y[j]+=s;v=obj(y)
                if v<best: x,best,moved=y,v,True;break
        if not moved:
            steps=[s/2 for s in steps]
    return x,best
x,_=search([45,1.0,0.75],[2,0.2,0.04],lambda p: rmse(fit,lambda w: theta_model(w,p[0],p[1],min(max(p[2],0),0.98)))[0])
print('angle model params: target=%.2f rate=%.3f keep=%.3f'%tuple(x))
for name,s in (('fit',fit),('held',held)):
    print(name,'angle model (3 params)',rmse(s,lambda w:theta_model(w,*x)),' current law',rmse(s,current))
y,_=search([1.0,0.8],[0.3,0.05],lambda p: rmse(fit,lambda w: theta_model(w,x[0],x[1],x[2] if p[1]<0 else x[2],p[0]),'release')[0])
print('release delta=%.3f'%y[0])
for name,s in (('fit',fit),('held',held)):
    print(name,'release angle model',rmse(s,lambda w:theta_model(w,x[0],x[1],x[2],y[0]),'release'))
if len(sys.argv)>2:
    for f in sys.argv[2:]:
        t=load(f)
        print(f.split('/')[-1],len(t),'angle',rmse(t,lambda w:theta_model(w,*x)),'current',rmse(t,current))
        for w in t:
            print('   ',w['id'],'angle %.2f current %.2f'%(rmse([w],lambda w:theta_model(w,*x))[0],rmse([w],current)[0]))
```
