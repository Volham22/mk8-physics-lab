# Emulator protocol v1

## Transport

Use an `AF_UNIX` stream socket with UTF-8 JSON Lines. Each message is one JSON object terminated by LF and occupies at most 65,536 bytes including LF. Duplicate object keys and nonfinite numbers are invalid. The fake fixture uses a mode-0600 socket. Launch it in a private directory whose path fits Linux's Unix socket pathname limit.

Send one request at a time. Each request carries `version`, a positive integer `id` up to 2⁵³−1, a `method`, and a `params` object. IDs correlate replies and events to requests. Use a fresh ID for each request on a connection. Success replies carry `result` and failures carry an `error` object with a machine-readable `code` and a human-readable `message`.

```jsonl
{"version":1,"id":1,"method":"memory.read","params":{"address":"0x1000","size":4}}
{"version":1,"id":1,"result":{"address":"0x0000000000001000","data_hex":"00010203"}}
```

The endpoint replies in v1 with `version_mismatch` when it can read the request ID but receives another integer protocol version. A malformed line gets `invalid_message` with a null ID. An invalid request ID gets `invalid_request` with a null ID. The fake endpoint resumes at the next line after an ordinary parse error and closes after an oversized line. EOF in a line or before a required reply or end event leaves the operation incomplete. The client closes on transport or protocol errors. Open a new connection to retry.

## Methods

| Method | Parameters | Success result |
| --- | --- | --- |
| `system.info` | `{}` | Endpoint implementation, build, capabilities, and optional settings. The fixture reports its configured drop indices. |
| `game.status` | `{}` | Running state, synthetic flag, game and profile identifiers and versions, game build ID, and available channel names. |
| `memory.read` | `address`, `size` | Canonical address and lowercase byte sequence in `data_hex`. |
| `memory.regions` | Optional `address` and `pages` | An endpoint-specific window of mapped guest pages. Advertised by endpoints that support mapping inspection. |
| `memory.layout` | `{}` | Suyu launch session, guest CPU and pointer representation, entry address, statically loaded module bases and virtual region bounds. |
| `telemetry.subscribe` | `frames`, `channels` | Acknowledgement with `first_frame` and `frames`, followed by ordered events. |
| `capture.start` | `{}` | An active capture summary with its ID and zeroed counters. |
| `capture.status` | `{}` | The active capture summary or `{"state":"idle"}`. |
| `capture.stop` | `{}` | The summary with state `stopped` and final counters. |

Addresses are unsigned 64-bit strings with a `0x` prefix and 1–16 hexadecimal digits. Sizes are integers in 1–4,096. A read requires every byte in the requested range to be mapped. Ill-formed or unmapped addresses return `invalid_address`. The fixture reads only the bytes declared in its synthetic profile.

The Suyu endpoint returns `memory_unavailable` for debugger-tagged pages, GPU-cached pages, failed copies, and mappings that visibly change during a copy. It reports the loaded program ID as `program_id` in `game.status`. A `memory.regions` response gives the application `entry_address`, the scanned half-open interval `[start, end)`, a `next_address` cursor (null at the end of the address space), and contiguous mapped runs with `address`, byte `size`, and `kind` (`ordinary`, `debug`, or `gpu_cached`). With no address supplied, Suyu scans from the entry point. With an address, it rounds down to the containing page. A default window includes up to 256 pages and can contain no mapped runs. Suyu bridge builds from `+mk8lab.2` accept `pages` in 1–16,384 with an explicit address and return at most 256 mapped runs per window. Follow the cursor even when it advances fewer than the requested pages.

Suyu's `memory.layout` reports virtual region reservations and a launch-session identifier. The corresponding startup log records static NSO build IDs and image spans. Use the session marker to associate these with the socket. The legacy `game.status.game_build_id` retains Suyu's global loader value, which can belong to the last NSO loaded. Use the ID for `main` in the [discovery inventory](mk8dx-memory-discovery.md) when identifying the application executable.

## Telemetry and captures

A subscription requests 1–10,000 source frames and a nonempty list of unique channel names. The acknowledgement advertises the half-open frame window `[first_frame, first_frame + frames)`. The fake endpoint's first window starts at frame zero for each connection, and successive windows are contiguous. Fixture drop indices apply relative to the start of each window.

```jsonl
{"version":1,"id":2,"method":"telemetry.subscribe","params":{"frames":2,"channels":["test_signal","unavailable_signal"]}}
{"version":1,"id":2,"result":{"first_frame":0,"frames":2}}
{"version":1,"id":2,"event":"telemetry.sample","sample":{"frame":0,"time_ns":0,"values":{"test_signal":0,"unavailable_signal":null}}}
{"version":1,"id":2,"event":"telemetry.end","emitted":1,"dropped":1}
```

Samples include a strictly increasing frame ID and source-relative nanosecond timestamp, both unsigned 64-bit integers. Each sample's `values` contains the requested channels. A finite number is an available reading, and `null` marks an unavailable channel for that frame. A dropped frame has no sample event. The terminal `telemetry.end` is required even if every frame drops. Its counts must sum to the acknowledged window size and match the number of received sample events.

Suyu advertises `core_timing_periodic` in `system.info.settings.telemetry_source`. Here `frame` is the ordinal of a periodic core timing observation, and `time_ns` is elapsed Linux `CLOCK_MONOTONIC` time since the first observation. The advertised channels include `host_monotonic_ns` (absolute monotonic-clock timestamp), `guest_time_ns` (emulated clock nanoseconds), and `guest_ticks` (emulated CNTPCT). A slow reader can lose sample events when its window falls behind the bounded ring. Gaps and the terminal count report those losses. The capture header records the endpoint's source and period.

An active capture counts emitted and dropped frames across subscriptions on its connection. Only one capture per connection can be active. Starting twice returns `capture_active` and stopping without an active capture returns `capture_not_active`. Disconnecting discards the connection's server-side state. The fixture gets its bytes, timestamps, channels, and synthetic build identity from the versioned profile.

The CLI verifies the requested profile and writes an exclusive-create NDJSON capture. The header records the experiment and endpoint, game, and profile metadata. The subscription acknowledgement and events follow byte-for-byte as received. The footer is written after the end event and matching capture summary. An interrupted run can leave a partial file without a footer. Retain the original capture alongside any derived data.

The [message schema](../schemas/protocol.v1.schema.json) checks individual envelopes and their payload shapes. Correlation IDs, integer token forms, frame ordering, and counter agreement are checked at the protocol layer.
