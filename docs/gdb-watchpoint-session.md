# GDB watchpoint session: find the gravity and take-off code (TODO item 19)

Use this guide for one live session. Stop the game each time it writes the kart's vertical movement, log which code did the write, then read that code in the disassembly. The aim is three answers:

1. Where the gravity of -0.1441 per update squared comes from: a constant, a kart field or a direction such as the chassis down axis. The last would explain the 5% spread between flights.
2. What decides that the kart leaves or meets the road (the take-off and landing rule).
3. Why the vertical movement settles over two or three updates at landing.

Nothing in this guide has been run yet. The facts marked **source** were read in the pinned Suyu source and are untested. Treat everything else as a plan.

## Rules for this session

- **Read only.** Use GDB only to insert and remove watchpoints (`Z2`/`z2`, and `Z3`/`Z4` for reads), read registers and memory, interrupt and continue. Never write guest memory or registers: no `set var`, `set $reg`, `call`, `return` or `jump`. Never use `kill`: the stub turns `k` into an emulator shutdown (**source**, `gdbstub.cpp`).
- Keep game code out of Git. The disassembly, the image and any copied instructions go under `decomp/` (ignored) or the session scratchpad. The report quotes addresses, offsets, constants and a one-line description of what the code does, never code listings.
- Everything learned from the code is a hypothesis until a capture confirms it. Do not change a model in this session. A model change afterwards follows `AGENTS.md`: freeze the change, then record a fresh evaluation session.
- Record the Suyu revision (`2b16baf506886ab7df9c4df0b48ae43e047aa593+mk8lab.2`), the `main` build ID (`2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000`) and the runtime base of `main` with every address.
- Do not use captures from this session to score a model. Watchpoint stops slow the game down, so key timing in host time no longer matches a normal run.

## What the pinned Suyu does (**source**, not tested)

| Fact | Where |
| --- | --- |
| Settings `use_gdbstub` (default off) and `gdbstub_port` (default 6543), in the `[Debugging]` section of the config file | `src/common/settings.h`, `settings.cpp` |
| With the stub on, the game's main thread starts suspended. **The game does not boot until a GDB client connects and continues.** | `k_process.cpp`, `RequestSuspend(SuspendType::Debug)` |
| A client connecting pauses every guest thread | `debugger.cpp`, `AcceptConnection` → `PauseEmulation` |
| Write, read and access watchpoints (`Z2`, `Z3`, `Z4`) are supported. A hit stops with `T05watch:<addr>;` | `gdbstub.cpp` |
| 64-bit guest code checks every callback memory access against the watchpoints and halts on a match | `arm_dynarmic_64.cpp`, `CheckMemoryAccess` |
| Pages with a watchpoint are marked as debug memory | `k_process.cpp`, `MarkRegionDebug` |
| The register description includes the standard `org.gnu.gdb.aarch64.fpu` feature, so GDB should offer `$v0`–`$v31` and the `$s0`-style views | `gdbstub_arch.cpp` |
| There is no detach (`D`) handler, and a closed connection does not resume the game. If GDB leaves while the game is stopped, the game stays frozen. | `debugger.cpp`, `gdbstub.cpp` |

Still unknown, to check in the smoke test:

- whether the bridge socket opens while the main thread is suspended;
- whether the reported PC is the store instruction, the one after it or the start of the JIT block;
- how much the stops slow the game.

## Preparation (offline)

1. **Disassembly at runtime addresses.** The runtime base of `main` was `0x80004000` in `captures/suyu-discovery-fw225-air-v2/inventory.v1.ndjson`. Check the base in the new session's inventory, and redo this step if it differs.

   ```sh
   python3 tools/nso_image.py decomp/exefs/main decomp/main.img     # prints TEXT_SIZE 0xb55750
   aarch64-linux-gnu-objdump -D -b binary -m aarch64 --adjust-vma=0x80004000 \
       --stop-address=$((0x80004000 + 0xb55750)) decomp/main.img > decomp/main.S
   ```

   The lifted C in `decomp/generated/main/main_*.c` names each function `f_<address>`, using base `0x7000000000`. The C address is the runtime PC − `0x80004000` + `0x7000000000`. Prefer `main.S`; the C is only a second view.

2. **Launcher flag.** `build/` is untracked, so add the flag by hand:
   - In `build/suyu-discovery-drive.py`, add an argument `--gdbstub`. When it is set, append this to `config.ini`:

     ```
     [Debugging]
     use_gdbstub=true
     use_gdbstub\default=false
     gdbstub_port=6543
     gdbstub_port\default=false
     ```

   - Make `build/suyu-launch-detached.py` pass extra arguments through to the drive script.
   - The drive script waits 90 s for the bridge socket. Attach GDB and continue well inside that time (see below), or raise the deadline for this flag.

   The existing `--gdb` flag is something else: it runs the host GDB on the emulator process.

3. **GDB.** Fedora's `gdb` 18.1 accepts `set architecture aarch64`, so no cross GDB is needed.

## GDB control through a FIFO

Run one GDB process for the whole session and feed it commands through a FIFO, so that each step is one command:

```sh
OUT=captures/suyu-discovery-fw225-gdb-v1
mkfifo "$OUT/gdb.in"
(tail -f "$OUT/gdb.in" | gdb -nx -q > "$OUT/gdb.log" 2>&1 &)
send() { printf '%s\n' "$@" >> "$OUT/gdb.in"; }

send 'set pagination off' 'set confirm off' 'set architecture aarch64' \
     'set can-use-hw-watchpoints 1' 'target remote localhost:6543' 'continue &'
```

`continue &` resumes the game and leaves GDB reading commands. `send interrupt` stops the game again. If background execution is refused, use `continue` and interrupt with `kill -INT <gdb pid>`. Check which one works in the smoke test.

## Session steps

1. **Smoke test (no race).** Launch with `--gdbstub`, then attach and `continue &` straight away. Check that:
   - the title screen appears and the bridge socket and `inventory.v1.ndjson` exist;
   - `send interrupt` freezes the picture and `send 'continue &'` resumes it.

   If the game stays black, the main thread is still suspended: send `continue &`. Also run `info registers s0` once while the game is stopped, to see whether the stub exposes the floating-point registers and under which name.
2. **Get to the course.** Go to Excitebike Arena Time Trial, 150cc, Mario, standard equipment, zero coins. Use the navigation in the live-session notes that TODO item 19 points to. Keys work only after the user accepts the desktop remote-access prompt, so ask them to be present.
3. **Find and confirm the address.** In the race, take an inventory and run the address scan as in `air-v2`. The kart group has been at `0x2163113c88` in both Excitebike sessions, with movement at `0x2163113dbc`. Read it at rest (z 1912.41, speed 0) before trusting it. The vertical movement is movement + 4, so expect `0x2163113dc0`.
4. **Writers at rest.** Interrupt the game first, then send:

   ```
   watch *(float *)0x2163113dc0
   commands
   silent
   printf "W pc=%lx lr=%lx fp=%lx old=%g\n", $pc, $x30, $x29, *(float *)0x2163113dc0
   continue &
   end
   continue &
   ```

   An error inside `commands` aborts the list before its `continue &`, and the game stays stopped. So add the float registers (for example `$s0.f` or `$v0.s.f[0]`, depending on what `info registers s0` printed in the smoke test) only once they print cleanly by hand.

   GDB must answer `Hardware watchpoint 1`. If it says only `Watchpoint 1`, it fell back to single-stepping: delete it and stop. Let the game run 2 s, then interrupt. Note the PCs and how many hits each update produces.
5. **Writers in flight.** Start the telemetry capture as usual (`tools/steering_capture.py` with the run's `profile.json`). Then run one flight plan through the driver, for example the first plan of `tools/plans/flight-v2.json` with `tools/run_flight_plan.sh`, and give it more time than usual because the game is slowed. Match each `W` line to the captured height to sort the PCs into ground, take-off, flight and landing.
6. **Optional: read watchpoint and position.** `rwatch` on the same address finds the code that reads the vertical movement, for example to project it or test it for take-off. A write watchpoint on position y (`0x216310d5c8` if the orientation is still at `0x216310d5a0`) finds the integrator.
7. **End.** Send `interrupt`, then `delete`, then end the session with a `["stop"]` command file, which terminates the emulator. Quit GDB only after that. Do not try to detach.

## Reading the code afterwards

- Find each PC in `decomp/main.S`. The enclosing function starts after the previous `ret`, usually at a `stp x29, x30, [sp, ...]`. If the PC is not a store to the watched address, look a few instructions back: what the stub reports is still unknown.
- Follow the stored register backwards through `fadd`, `fsub` and `fmadd` to the gravity term. If the term is loaded from `[xN, #off]`, read that memory at the next stop (`x/4fw $xN+off`) and record it as base plus offset. If it is multiplied by three floats that form a unit vector, compare that vector with the orientation rows. The 5% spread between flights should show up there.
- For take-off and landing, look for the branch that chooses between the ground writer and the air writer, and the comparison feeding it: a distance, a contact count or a timer. A counter of two or three updates would explain the landing settle.
- Record each finding as a module offset (PC − runtime base), which stays the same across launches, plus the runtime address and the session.

## Report

- Captures go in `captures/suyu-discovery-fw225-gdb-v1/` (ignored): `gdb.log`, `gdb.in`, `emulator.log`, the inventories, `profile.json`, `result.json` and the telemetry files.
- Add a section to `docs/mk8dx-memory-discovery.md` with:
  - the setup;
  - each writer PC (module offset), its flight phase and its hit count;
  - each identified term, marked as an observation or a hypothesis;
  - what stays unknown.
- Then update TODO item 19 with the next step: a frozen prediction scored on a fresh, normal session (without the stub).
