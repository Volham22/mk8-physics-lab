# Linux Suyu instrumentation bridge

## Source evaluation and integration points

The lab's initial commit `ca6ea4a` had no Suyu checkout, submodule, or recorded Suyu revision. This integration pins the archived Suyu v0.0.3 release at `2b16baf506886ab7df9c4df0b48ae43e047aa593` (tag object `cc0f37161d643f8af9304716d069b751c941adcb`). The checkout is under the lab's ignored `build/` directory. [Suyu v0.0.3 release](https://git.eden-emu.dev/suyu/suyu/releases/tag/v0.0.3)

| Pinned source | Observed interface and integration |
| --- | --- |
| `README.md`, `.ci/scripts/linux/docker.sh`, `CMakeLists.txt`, `externals/CMakeLists.txt` | Linux builds use CMake/Ninja, C++20, SDL2 for the CLI, FFmpeg, shader tooling, and external libraries at gitlink revisions. Build `suyu-cmd` and retain Vulkan support for a future title run. |
| `src/suyu_cmd/suyu.cpp`, `src/suyu_cmd/CMakeLists.txt` | Add Linux-only bridge sources to `suyu-cmd`. The frontend owns `Core::System`. Start the bridge after successful `Load` and GPU startup, before `Run`. Stop and join it before `ShutdownMainProcess`. Route the instrumented guest-exit callback through the SDL quit event to reach frontend teardown. |
| `src/core/core.{h,cpp}`, `src/core/hle/kernel/k_process.h`, `src/core/file_sys/patch_manager.h`, `src/common/scm_rev.h` | Read program ID, title, update-aware display version, NSO build ID if present, and process entry address via actual loader and process metadata. Snapshot identity on the frontend thread. |
| `src/core/hle/kernel/k_process_page_table.h`, `src/core/hle/kernel/k_page_table_base.cpp`, `src/common/page_table.h`, `src/core/memory.cpp` | `KProcess::GetPageTable().GetImpl()` provides atomic tagged page entries. Normal entries store the host DRAM pointer biased by virtual page address. `QueryInfo` takes a kernel-thread-owned lock. `ReadBlock` can download rasterizer data. The bridge worker will inspect ordinary pages using the atomic entries, perform a bounded Linux self-read, and recheck the tags. Region reporting will use bounded scans of the same page table. |
| `src/core/cpu_manager.cpp`, `src/core/hle/kernel/physical_core.cpp`, `src/core/arm/` | Host workers run guest threads through the selected per-process ARM backend. Debugger single-step is a guest instruction operation. |
| `src/core/core_timing.{h,cpp}`, `src/core/hle/kernel/svc/svc_tick.cpp` | Schedule one periodic callback through `ScheduleLoopingEvent` and remove it with waiting `UnscheduleEvent` on teardown. Sample `GetClockTicks` in the callback to handle both multicore and single-core timing. Hand samples off through a fixed-capacity ring with a nonblocking producer. |
| `src/core/debugger/{debugger,gdbstub}.cpp` | GDB exposes memory, mappings, breakpoints, and stop/resume. The stub's control and reads are unnecessary for the bridge. |
| `src/input_common/main.cpp`, `src/input_common/drivers/{sdl_driver,tas_input,virtual_gamepad}.cpp`, `src/hid_core/` | SDL, TAS, and virtual gamepad are registered input engines feeding emulated HID. Leave them outside the bridge. |
| `src/video_core/renderer_{null,opengl,vulkan}/`, `src/core/frontend/emu_window.h` | Renderer notifications depend on presentation. The bridge uses guest timing observations and advertises their source explicitly so clients can distinguish them from rendered or physics frames. |
| `src/core/loader/nro.cpp` | The loader accepts an unencrypted original NRO. Use an AArch64 fixture that updates a counter in its mapped data segment, with the SDL dummy video driver and Suyu's Null renderer. |

The initial configure on Fedora 44 with CMake 4.3.0 and GCC 16.2.1 stopped because Boost.Context development files were absent. The archived dependency mirrors resolved the required gitlinks. The build uses libraries staged under `build/` to avoid modifying system packages.

## Build and apply the bridge

Run from the lab root. The checkout and build artifacts stay under `build/`.

```sh
git clone --branch v0.0.3 --single-branch --depth 1 \
    https://git.eden-emu.dev/suyu/suyu.git build/suyu
git -C build/suyu -c url.https://git.eden-emu.dev/suyu/.insteadOf=https://git.suyu.dev/suyu/ \
    submodule update --init --recursive --jobs 8 --depth 1 -- \
    externals/Vulkan-Headers externals/Vulkan-Utility-Libraries \
    externals/VulkanMemoryAllocator externals/dynarmic externals/enet \
    externals/ffmpeg/ffmpeg externals/mbedtls externals/nx_tzdb/tzdb_to_nx \
    externals/opus externals/simpleini externals/sirit externals/xbyak
integrations/suyu/apply.sh build/suyu

# Upstream's pinned Dynarmic tree includes fmt 10.1.0. Suyu's
# custom formatters fail against Fedora 44's system fmt 11.
LAB_ROOT=$PWD
cmake -S build/suyu/externals/dynarmic/externals/fmt -B build/suyu-fmt -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$LAB_ROOT/build/suyu-fmt-prefix" \
    -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DFMT_TEST=OFF
cmake --build build/suyu-fmt --target install

cmake -S build/suyu -B build/suyu-linux -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DCMAKE_POLICY_DEFAULT_CMP0167=NEW \
    -Dfmt_DIR="$LAB_ROOT/build/suyu-fmt-prefix/lib/cmake/fmt" \
    -DENABLE_QT=OFF -DENABLE_WEB_SERVICE=OFF -DENABLE_LIBUSB=OFF -DENABLE_CUBEB=OFF \
    -DSUYU_USE_EXTERNAL_SDL2=OFF -DSUYU_USE_BUNDLED_FFMPEG=ON \
    -DSUYU_CHECK_SUBMODULES=OFF -DSUYU_TESTS=ON
cmake --build build/suyu-linux --target suyu-cmd tests -j 8
ctest --test-dir build/suyu-linux --output-on-failure
```

The configure above expects Boost.Context, SDL2, LZ4, zlib, zstd, OpenSSL, nlohmann/json, Catch2 v3 and ordinary C/C++ toolchain headers. It also needs `glslangValidator`, `nasm`, `autoconf`, `make` and Python. On this Fedora host, the SDL2 compatibility development package supplied SDL2. For a local dependency prefix, add its executable directory to `PATH`, pass `CMAKE_PREFIX_PATH` and `CMAKE_LIBRARY_PATH`, and add the staged include directory to `CMAKE_CXX_FLAGS` as an `-isystem` path. Stage fmt separately or leave it to the pinned fmt command above.

Fedora's Boost 1.90 moved the pinned source's `boost/process/async_pipe.hpp` into `boost/process/v1/`. The patch keeps the upstream GDB backend and selects the matching async pipe header and namespace in `src/core/debugger/debugger.cpp` at compile time.

GCC 16 reports `-Werror=maybe-uninitialized` on the outputs of `BucketTree::GetOffsets` when inlined into AES-CTR and compressed-storage code. In `src/core/file_sys/fssystem/fssystem_bucket_tree.h`, the compatibility patch initializes the out-parameter on all paths and retains the result and bounds checks.

Boost 1.90 also removes the old Asio `io_service` type alias. The CemuHook UDP driver and its calibration test use `io_context` in `src/input_common/drivers/udp_client.cpp` and `src/tests/input_common/calibration_configuration_job.cpp`. `externals/CMakeLists.txt` treats the pinned SimpleIni headers as system headers so its template warnings do not trip Suyu's GCC 16 warning policy.

## Run the synthetic workload

```sh
clang --target=aarch64-none-elf -c integrations/suyu/smoke_guest.S -o build/smoke_guest.o
llvm-objcopy -O binary --only-section=.text build/smoke_guest.o build/smoke_guest.nro
PYTHONPATH=. python3 integrations/suyu/smoke.py \
    build/suyu-linux/bin/suyu-cmd build/smoke_guest.nro captures/suyu-smoke
```

Pass a fresh output path for each run. The script boots the original NRO with the Null renderer before opening a client. It checks socket permissions, identity, JSON framing and version negotiation, mapped and unmapped reads, cross-page reads, timestamps, capture totals, progress under backpressure, and socket cleanup after SIGTERM. It keeps the ordinary client capture, the backpressure subscription transcript, and the Suyu startup log.

## Collect timing and inspect mappings

```sh
LAB_RUN=$(mktemp -d)
printf '%s\n' "$LAB_RUN"
MK8LAB_SOCKET="$LAB_RUN/emu.sock" build/suyu-linux/bin/suyu-cmd /path/to/title
```

```sh
# Use the LAB_RUN directory printed or shared from the launch terminal.
python3 -m mk8lab --socket "$LAB_RUN/emu.sock" info
python3 -m mk8lab --socket "$LAB_RUN/emu.sock" status
python3 -m mk8lab --socket "$LAB_RUN/emu.sock" regions
python3 -m mk8lab --socket "$LAB_RUN/emu.sock" subscribe 10 guest_ticks host_monotonic_ns
```

Use `MK8LAB_SYNTHETIC=1` only with the original smoke guest. The smoke profile records its fixture offsets relative to the runtime entry point. Normal runs use the timing-only `suyu-timing-v1` profile. Missing title metadata is reported as `unknown`.

The timing callback drops a sample if the ring is busy and overwrites old slots after 64 observations. Four socket workers handle requests and output independently. The callback performs a clock read and a nonblocking ring publish. Memory reads and JSON serialization run on workers. Reads are live and may observe guest writes between bytes or pages. A page-tag recheck detects visible remaps around the copy. Region entries represent runs of equal Suyu page type within the scanned window. Region scans can race with guest remapping and carry no guest memory permission claims. Periodic timing observations have no established alignment to Mario Kart physics or renderer frames.

## Validation results

The patched x86-64 release build used Fedora 44, GCC 16.2.1, CMake 4.3.0, bundled FFmpeg 5.1.git and fmt 10.1.0, and SDL2 compatibility 2.32.74. Endpoint build `2b16baf506886ab7df9c4df0b48ae43e047aa593+mk8lab.1` reported the expected source revision. The built `suyu-cmd` SHA-256 was `879542bd34099a614b9c0ae19b6ef458c9ab664eb93d6f1d5bb4b05bda37046b`. The original smoke NRO SHA-256 was `993dc5891747532648b06c9e66af5c18c44b7403385497d38fa90d7a56e54589`.

| Run | Observation |
| --- | --- |
| Original NRO, normal stream | 12 emitted, 0 dropped. The guest counter advanced and a cross-page read returned the expected bytes. Host and guest timing channels advanced. |
| Original NRO, stopped reader | 139 emitted, 81 dropped over 220 observations. While the client was unread for 2.6 seconds, the guest counter advanced 2,403 times. The measured rates were 924 counter updates per host second both before the test and during backpressure. This is a short guest-progress check. |
| Original NRO, SIGTERM during subscription | Emulator exited with status 0 and removed its socket. |
| Regression checks | Suyu's CTest passed with local socket access. Rust format, Clippy, and workspace tests passed. Ruff and all 16 Python tests passed. The ordinary and backpressure wire transcripts validated against the v1 schema. |

The original synthetic capture and backpressure transcript are under `captures/suyu-smoke-current/`. The experiment measured bridge behavior. It introduced no vehicle model assumptions or calibration changes.

### Mario Kart XCI loader diagnosis

The initial Vulkan and Null renderer attempts both exited with SIGSEGV before binding the bridge socket. A host backtrace points from `Loader::AppLoader_XCI::IdentifyType` through `FileSys::NcaFileSystemDriver::CreatePatchMetaStorage` to `FileSys::IntegrityVerificationStorage::Initialize`.

In `src/core/file_sys/fssystem/fssystem_nca_file_system_driver.cpp`, the caller fills the intermediate hash slots and sets the final data storage through `SetDataStorage`. In `src/core/file_sys/fssystem/fssystem_hierarchical_integrity_verification_storage.cpp`, the final layer indexed an intermediate slot unless the tree used all seven layers. The compatibility change uses the named data slot and handles a two-layer tree as a direct master-hash-to-data pair. Add a regression case to Suyu's `src/tests/CMakeLists.txt` using original byte fixtures and the upstream storage API.

After correcting the layer lookup, the Vulkan CLI booted the supplied image and reported `Mario Kart 8 Deluxe` v1.0.0. This run emitted 120 timing samples with zero drops, returned a four-byte guest read at the process entry point, and shut down cleanly. Suyu logged a guest instruction fault during a later part of the run.

The supplied image is labeled v4.0.0. The pinned Qt frontend registers package entries into a `FrontendManual` content-provider slot in `src/suyu/main.cpp`, `GMainWindow::ConfigureFilesystemProvider`, before `Load`. The pinned SDL frontend creates a provider union and leaves that slot empty. The instrumented SDL launch will register entries from the selected XCI secure partition before `Load` using the same `ManualContentProvider` interface. This also gives the bridge access to the update's control metadata.

With package registration enabled, Vulkan booted Mario Kart 8 Deluxe **4.0.0** (program ID `0x0100152000022000`, reported executable build ID `ba520906609c503227871a314a94fb5f6ccbe444000000000000000000000000`). The loader applied the bundled ExeFS and RomFS update, and the title called `NotifyRunning`. The bridge returned four bytes at the runtime entry point, emitted all 120 requested timing observations, and removed the socket on exit. The raw timing transcript and launch evidence are under `captures/suyu-mario-kart-packed/`. This validates startup, rendering activity and timing collection. Race behavior and alignment with the physics tick remain unverified. The subsequent per-module inventory identified this build ID as the SDK's loader value and recorded the actual `main` ID. [MK8DX build and discovery report](mk8dx-memory-discovery.md#observed-build-and-memory-layout)

At about 8.8 seconds Suyu reported a guest instruction fetch from an unmapped address. Vulkan pipeline activity continued afterward. A control build of the same source kept package registration and disabled bridge construction. It reproduced the same fault at about 8.8 seconds with no socket, memory reads, or timing callback. The control executable SHA-256 was `d7799af981944368be10c22814a192c0ba9615d447b0febc150298e3aba2aea8` and its log is under `captures/suyu-mario-kart-control/`.
