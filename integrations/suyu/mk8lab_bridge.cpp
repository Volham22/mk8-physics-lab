// SPDX-License-Identifier: GPL-2.0-or-later
#include "suyu_cmd/mk8lab_bridge.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cerrno>
#include <charconv>
#include <chrono>
#include <cstring>
#include <filesystem>
#include <initializer_list>
#include <mutex>
#include <optional>
#include <poll.h>
#include <set>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/uio.h>
#include <sys/un.h>
#include <system_error>
#include <thread>
#include <unistd.h>
#include <vector>

#include <fmt/format.h>
#include <nlohmann/json.hpp>

#include "common/page_table.h"
#include "common/logging/log.h"
#include "common/scm_rev.h"
#include "core/core.h"
#include "core/core_timing.h"
#include "core/file_sys/control_metadata.h"
#include "core/file_sys/patch_manager.h"
#include "core/hle/kernel/k_process.h"
#include "core/loader/loader.h"
#include "core/memory.h"

namespace Mk8Lab {
namespace {

using Json = nlohmann::json;
using namespace std::chrono_literals;
constexpr u64 Version = 1;
constexpr u64 MaxId = (1ULL << 53) - 1;
constexpr size_t MaxLine = 65536;
constexpr size_t MaxRead = 4096;
constexpr u64 PageSize = Core::Memory::SUYU_PAGESIZE;
constexpr size_t QueueSize = 64;
constexpr size_t ClientLimit = 4;
constexpr u64 RegionPages = 256;
constexpr auto Period = 16666667ns;
constexpr auto HostClock = CLOCK_MONOTONIC;
constexpr std::array ChannelNames{"host_monotonic_ns", "guest_time_ns", "guest_ticks"};
constexpr std::array Methods{"system.info",    "game.status",         "memory.read", "memory.layout",
                             "memory.regions", "telemetry.subscribe", "capture.start",
                             "capture.status", "capture.stop"};

struct Fd {
    explicit Fd(int descriptor = -1) : value{descriptor} {}
    ~Fd() {
        if (value >= 0) {
            close(value);
        }
    }
    Fd(const Fd&) = delete;
    Fd& operator=(const Fd&) = delete;
    int value;
};

[[noreturn]] void OsError(const char* operation) {
    throw std::system_error(errno, std::generic_category(), operation);
}

class Listener {
  public:
    explicit Listener(const char* path_)
        : path{path_}, fd{socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0)} {
        if (fd.value < 0) {
            OsError("socket");
        }
        sockaddr_un addr{};
        if (!path.is_absolute() || path.native().size() >= sizeof(addr.sun_path)) {
            throw std::runtime_error("MK8LAB_SOCKET must be an absolute Unix socket path");
        }
        struct stat parent {};
        if (stat(path.parent_path().c_str(), &parent) != 0) {
            OsError("stat socket directory");
        }
        if (!S_ISDIR(parent.st_mode) || parent.st_uid != geteuid() || (parent.st_mode & 0077)) {
            throw std::runtime_error(
                "MK8LAB_SOCKET requires a private directory owned by this user");
        }
        addr.sun_family = AF_UNIX;
        std::memcpy(addr.sun_path, path.c_str(), path.native().size() + 1);
        if (bind(fd.value, reinterpret_cast<const sockaddr*>(&addr), sizeof(addr)) != 0) {
            OsError("bind");
        }
        if (lstat(path.c_str(), &bound) != 0 || chmod(path.c_str(), 0600) != 0 ||
            listen(fd.value, ClientLimit) != 0) {
            const int error = errno;
            RemovePath();
            errno = error;
            OsError("initialize bound socket");
        }
    }

    ~Listener() { RemovePath(); }

    int Descriptor() const { return fd.value; }

  private:
    void RemovePath() const {
        struct stat current {};
        if (lstat(path.c_str(), &current) == 0 && current.st_dev == bound.st_dev &&
            current.st_ino == bound.st_ino && S_ISSOCK(current.st_mode)) {
            unlink(path.c_str());
        }
    }

    std::filesystem::path path;
    Fd fd;
    struct stat bound {};
};

bool WaitFd(int fd, short events, std::stop_token stop) {
    while (!stop.stop_requested()) {
        pollfd slot{fd, events, 0};
        const int count = poll(&slot, 1, 50);
        if (count > 0) {
            return (slot.revents & events) != 0;
        }
        if (count < 0 && errno != EINTR) {
            return false;
        }
    }
    return false;
}

Json ParseLine(std::string_view line) {
    // Keep nesting bounded and detect duplicate names before the parser replaces them.
    bool invalid = false;
    std::array<std::set<std::string>, 17> names;
    const auto callback = [&](int depth, Json::parse_event_t event, Json& value) {
        if (depth >= static_cast<int>(names.size()) - 1) {
            throw std::runtime_error("JSON nesting limit");
        }
        if (event == Json::parse_event_t::object_start) {
            names[depth + 1].clear();
        } else if (event == Json::parse_event_t::key) {
            auto& keys = names[depth];
            const auto& key = value.get_ref<const std::string&>();
            if (!keys.insert(key).second) {
                invalid = true;
            }
        }
        return true;
    };
    try {
        auto result = Json::parse(line, callback, false);
        if (!invalid && result.is_object()) {
            return result;
        }
    } catch (const std::runtime_error&) {
    }
    return nullptr;
}

class Connection {
  public:
    Connection(int fd_, std::stop_token stop_) : fd{fd_}, stop{stop_} {}

    std::optional<std::string> ReadLine() {
        while (!stop.stop_requested()) {
            const auto end = pending.find('\n');
            if (end != std::string::npos || pending.size() >= MaxLine) {
                const auto length = end == std::string::npos ? MaxLine + 1 : end + 1;
                auto line = pending.substr(0, length);
                pending.erase(0, length);
                if (end == std::string::npos) {
                    return std::string(MaxLine + 1, ' ');
                }
                return line;
            }
            if (!WaitFd(fd, POLLIN, stop)) {
                break;
            }
            std::array<char, 4096> bytes;
            const auto count = recv(fd, bytes.data(), bytes.size(), 0);
            if (count > 0) {
                pending.append(bytes.data(), static_cast<size_t>(count));
            } else if (count == 0 || (errno != EINTR && errno != EAGAIN)) {
                break;
            }
        }
        return std::nullopt;
    }

    bool Send(const Json& message) const {
        auto line = message.dump(-1, ' ', false, Json::error_handler_t::replace);
        line.push_back('\n');
        if (line.size() > MaxLine) {
            return false;
        }
        std::string_view remaining{line};
        while (!remaining.empty() && WaitFd(fd, POLLOUT, stop)) {
            const auto count = send(fd, remaining.data(), remaining.size(), MSG_NOSIGNAL);
            if (count > 0) {
                remaining.remove_prefix(static_cast<size_t>(count));
            } else if (count == 0 || (errno != EAGAIN && errno != EINTR)) {
                return false;
            }
        }
        return remaining.empty();
    }

    bool Reply(const Json& id, Json result) const {
        return Send({{"version", Version}, {"id", id}, {"result", std::move(result)}});
    }

    bool Error(const Json& id, const char* code, const char* message) const {
        return Send(
            {{"version", Version}, {"id", id}, {"error", {{"code", code}, {"message", message}}}});
    }

    bool KeepStreaming() const {
        pollfd slot{fd, 0, 0};
        return !stop.stop_requested() && poll(&slot, 1, 0) <= 0;
    }

    u64 capture_id{};
    u64 emitted{};
    u64 dropped{};

  private:
    int fd;
    std::stop_token stop;
    std::string pending;
};

bool UnsignedBetween(const Json& value, u64 minimum, u64 maximum) {
    return value.is_number_unsigned() && value.get<u64>() >= minimum && value.get<u64>() <= maximum;
}

bool Keys(const Json& value, std::initializer_list<std::string_view> keys) {
    return value.is_object() && value.size() == keys.size() &&
           std::ranges::all_of(keys, [&](auto key) { return value.contains(key); });
}

std::optional<u64> ParseAddress(const Json& address) {
    if (!address.is_string()) {
        return {};
    }
    const auto& text = address.get_ref<const std::string&>();
    if (!text.starts_with("0x") || text.size() < 3 || text.size() > 18) {
        return {};
    }
    u64 result;
    const auto end = text.data() + text.size();
    const auto parsed = std::from_chars(text.data() + 2, end, result, 16);
    return parsed.ec == std::errc{} && parsed.ptr == end ? std::optional{result} : std::nullopt;
}

std::string Address(u64 address) { return fmt::format("0x{:016x}", address); }

std::string Hex(std::span<const u8> data) {
    constexpr std::string_view digits = "0123456789abcdef";
    std::string result(data.size() * 2, '0');
    for (size_t i = 0; i < data.size(); ++i) {
        result[2 * i] = digits[data[i] >> 4];
        result[2 * i + 1] = digits[data[i] & 15];
    }
    return result;
}

const char* RegionKind(Common::PageType type) {
    switch (type) {
    case Common::PageType::Memory:
        return "ordinary";
    case Common::PageType::DebugMemory:
        return "debug";
    case Common::PageType::RasterizerCachedMemory:
        return "gpu_cached";
    case Common::PageType::Unmapped:
        return "unmapped";
    }
    return "unknown";
}

struct Sample {
    u64 sequence{};
    u64 host_ns{};
    u64 source_ns{};
    u64 guest_ns{};
    u64 guest_ticks{};
};

class Samples {
  public:
    void Publish(u64 guest_ns, u64 guest_ticks) {
        const u64 sequence = next.load(std::memory_order_relaxed);
        timespec time{};
        if (clock_gettime(HostClock, &time) == 0) {
            const u64 host_ns = static_cast<u64>(time.tv_sec) * 1000000000 + time.tv_nsec;
            if (host_ns > previous_host_ns) {
                if (origin_host_ns == 0) {
                    origin_host_ns = host_ns;
                }
                std::unique_lock lock{mutex, std::try_to_lock};
                if (lock.owns_lock()) {
                    entries[sequence % QueueSize] = {sequence, host_ns, host_ns - origin_host_ns,
                                                     guest_ns, guest_ticks};
                }
                previous_host_ns = host_ns;
            }
        }
        next.store(sequence + 1, std::memory_order_release);
    }

    u64 Next() const { return next.load(std::memory_order_acquire); }

    std::optional<Sample> Get(u64 sequence) {
        std::scoped_lock lock{mutex};
        const auto& observed = entries[sequence % QueueSize];
        if (observed.sequence == sequence && observed.host_ns != 0) {
            return observed;
        }
        return {};
    }

  private:
    std::mutex mutex;
    std::array<Sample, QueueSize> entries{};
    std::atomic<u64> next{};
    u64 previous_host_ns{};
    u64 origin_host_ns{};
};

} // namespace

struct Bridge::Impl {
    Impl(Core::System& system_, const char* path, bool synthetic)
        : system{system_}, process{*system.ApplicationProcess()},
          table{process.GetPageTable().GetImpl()}, entry{GetInteger(process.GetEntryPoint())},
          listener{path} {
        static_assert(std::atomic<u64>::is_always_lock_free);
        std::string game;
        if (system.GetGameName(game) != Loader::ResultStatus::Success || game.empty()) {
            game = process.GetName();
        }
        const u64 program_id = system.GetApplicationProcessProgramID();
        const FileSys::PatchManager patches{program_id, system.GetFileSystemController(),
                                            system.GetContentProvider()};
        const auto metadata = patches.GetControlMetadata();
        std::string game_version;
        if (metadata.first) {
            game_version = metadata.first->GetVersionString();
        } else {
            FileSys::NACP control;
            if (system.GetAppLoader().ReadControlData(control) == Loader::ResultStatus::Success) {
                game_version = control.GetVersionString();
            }
        }
        const auto& build = system.GetApplicationProcessBuildID();
        Loader::AppLoader::Modules loaded_modules;
        auto modules = Json::array();
        if (system.GetAppLoader().ReadNSOModules(loaded_modules) == Loader::ResultStatus::Success) {
            for (const auto& [base, name] : loaded_modules) {
                modules.push_back({{"base", Address(base)}, {"name", name}});
            }
        }
        const auto& pages = process.GetPageTable();
        const auto range = [](auto start, size_t size) {
            return Json{{"address", Address(GetInteger(start))}, {"size", size}};
        };
        layout = {{"session", fmt::format("{}-{}", getpid(),
                          std::chrono::steady_clock::now().time_since_epoch().count())},
                  {"architecture", process.Is64Bit() ? "aarch64" : "aarch32"},
                  {"pointer_bits", process.Is64Bit() ? 64 : 32},
                  {"byte_order", "little"},
                  {"module_bases", std::move(modules)},
                  {"entry_address", Address(entry)},
                  {"regions", {{"address_space", range(pages.GetAddressSpaceStart(), pages.GetAddressSpaceSize())},
                               {"heap", range(pages.GetHeapRegionStart(), pages.GetHeapRegionSize())},
                               {"alias", range(pages.GetAliasRegionStart(), pages.GetAliasRegionSize())},
                               {"stack", range(pages.GetStackRegionStart(), pages.GetStackRegionSize())},
                               {"kernel_map", range(pages.GetKernelMapRegionStart(), pages.GetKernelMapRegionSize())},
                               {"code", range(pages.GetCodeRegionStart(), pages.GetCodeRegionSize())},
                               {"alias_code", range(pages.GetAliasCodeRegionStart(), pages.GetAliasCodeRegionSize())}}}};
        LOG_INFO(Frontend, "mk8lab session={}", layout["session"].get_ref<const std::string&>());
        identity = {{"game", game.empty() ? "unknown" : game},
                    {"program_id", Address(program_id)},
                    {"game_version", game_version.empty() ? "unknown" : game_version},
                    {"game_build_id", std::ranges::any_of(build, [](u8 byte) { return byte != 0; })
                                          ? Hex(build)
                                          : "unknown"},
                    {"profile_id", synthetic ? "suyu-nro-smoke-v1" : "suyu-timing-v1"},
                    {"profile_version", 1},
                    {"synthetic", synthetic},
                    {"channels", ChannelNames}};
        info = {{"implementation", "suyu-mk8lab"},
                {"build", fmt::format("{}+mk8lab.2", Common::g_scm_rev)},
                {"capabilities", Methods},
                {"settings",
                 {{"telemetry_source", "core_timing_periodic"},
                  {"sample_period_ns", Period.count()},
                  {"queue_samples", QueueSize},
                  {"client_limit", ClientLimit},
                  {"memory_read_scope", "ordinary_pages"}}}};

        event = Core::Timing::CreateEvent(
            "MK8 Lab sample", [this](s64 scheduled, std::chrono::nanoseconds late) {
                samples.Publish(static_cast<u64>(scheduled + late.count()),
                                system.CoreTiming().GetClockTicks());
                return std::nullopt;
            });
        for (auto& worker : workers) {
            worker = std::jthread([this](std::stop_token stop) { Serve(stop); });
        }
        system.CoreTiming().ScheduleLoopingEvent(Period, Period, event);
    }

    ~Impl() {
        for (auto& worker : workers) {
            worker.request_stop();
        }
        system.CoreTiming().UnscheduleEvent(event);
        for (auto& worker : workers) {
            worker.join();
        }
    }

    void Serve(std::stop_token stop) {
        while (WaitFd(listener.Descriptor(), POLLIN, stop)) {
            Fd client{
                accept4(listener.Descriptor(), nullptr, nullptr, SOCK_CLOEXEC | SOCK_NONBLOCK)};
            if (client.value < 0) {
                if (errno != EAGAIN && errno != EINTR) {
                    std::this_thread::sleep_for(50ms);
                }
                continue;
            }
            ucred peer{};
            socklen_t size = sizeof(peer);
            if (getsockopt(client.value, SOL_SOCKET, SO_PEERCRED, &peer, &size) != 0 ||
                peer.uid != geteuid()) {
                continue;
            }
            Connection connection{client.value, stop};
            while (const auto line = connection.ReadLine()) {
                if (line->size() > MaxLine) {
                    connection.Error(nullptr, "frame_too_large",
                                     "maximum line length is 65536 bytes");
                    break;
                }
                if (!Handle(connection, ParseLine(*line))) {
                    break;
                }
            }
        }
    }

    bool Handle(Connection& connection, const Json& request) {
        if (!request.is_object()) {
            return connection.Error(nullptr, "invalid_message", "expected one UTF-8 JSON object");
        }
        if (!request.contains("id") || !UnsignedBetween(request["id"], 1, MaxId)) {
            return connection.Error(nullptr, "invalid_request", "invalid request id");
        }
        const auto& id = request["id"];
        if (request.contains("version") && request["version"].is_number_integer() &&
            !UnsignedBetween(request["version"], Version, Version)) {
            return connection.Error(id, "version_mismatch", "endpoint speaks protocol version 1");
        }
        if (!Keys(request, {"version", "id", "method", "params"}) ||
            !UnsignedBetween(request["version"], Version, Version) ||
            !request["method"].is_string() || !request["params"].is_object()) {
            return connection.Error(id, "invalid_request", "invalid request envelope");
        }
        const auto& method = request["method"].get_ref<const std::string&>();
        const auto& params = request["params"];
        if (method == "memory.read") {
            return ReadMemory(connection, id, params);
        }
        if (method == "memory.regions") {
            return Regions(connection, id, params);
        }
        if (method == "telemetry.subscribe") {
            return Subscribe(connection, id, params);
        }
        if (std::ranges::find(Methods, method) == Methods.end()) {
            return connection.Error(id, "method_not_found", "method is unavailable");
        }
        if (!params.empty()) {
            return connection.Error(id, "invalid_params", "expected an empty params object");
        }
        if (method == "system.info") {
            return connection.Reply(id, info);
        }
        if (method == "game.status") {
            auto status = identity;
            status["state"] = system.IsPaused() ? "paused" : "running";
            return connection.Reply(id, std::move(status));
        }
        if (method == "memory.layout") {
            return connection.Reply(id, layout);
        }
        return Capture(connection, id, method);
    }

    u64 AddressLimit() const { return table.pointers.size() * PageSize; }

    bool ReadMemory(const Connection& connection, const Json& id, const Json& params) const {
        if (!Keys(params, {"address", "size"}) || !UnsignedBetween(params["size"], 1, MaxRead)) {
            return connection.Error(id, "invalid_params", "expected address and size in 1..4096");
        }
        const auto address = ParseAddress(params["address"]);
        const auto size = params["size"].get<size_t>();
        if (!address || *address >= AddressLimit() || size > AddressLimit() - *address) {
            return connection.Error(id, "invalid_address",
                                    "range is outside the guest address space");
        }

        std::array<u8, MaxRead> bytes;
        std::array<iovec, 2> remote;
        std::array<uintptr_t, 2> tags;
        size_t count = 0;
        for (u64 pos = *address, end = pos + size; pos < end;) {
            const auto tag = table.pointers[pos / PageSize].Raw();
            const auto type = Common::PageTable::PageInfo::ExtractType(tag);
            if (type == Common::PageType::Unmapped) {
                return connection.Error(id, "invalid_address",
                                        "range includes unmapped guest memory");
            }
            if (type != Common::PageType::Memory) {
                return connection.Error(id, "memory_unavailable",
                                        "range includes a special guest page");
            }
            const auto length = std::min(end - pos, PageSize - pos % PageSize);
            const auto pointer = Common::PageTable::PageInfo::ExtractPointer(tag);
            remote[count] = {reinterpret_cast<void*>(pointer + pos), length};
            tags[count++] = tag;
            pos += length;
        }
        const iovec local{bytes.data(), size};
        // The kernel copy is fault-contained and does not enter Suyu's rasterizer or JIT.
        if (process_vm_readv(getpid(), &local, 1, remote.data(), count, 0) !=
            static_cast<ssize_t>(size)) {
            return connection.Error(id, "memory_unavailable", "guest memory could not be copied");
        }
        for (size_t i = 0; i < count; ++i) {
            if (table.pointers[*address / PageSize + i].Raw() != tags[i]) {
                return connection.Error(id, "memory_unavailable",
                                        "guest mapping changed during read");
            }
        }
        return connection.Reply(
            id, {{"address", Address(*address)}, {"data_hex", Hex(std::span{bytes}.first(size))}});
    }

    bool Regions(const Connection& connection, const Json& id, const Json& params) const {
        const bool extended = Keys(params, {"address", "pages"});
        if ((!params.empty() && !Keys(params, {"address"}) && !extended) ||
            (extended && !UnsignedBetween(params["pages"], 1, 16384))) {
            return connection.Error(id, "invalid_params", "expected optional address and page count in 1..16384");
        }
        const auto address =
            params.empty() ? std::optional{entry} : ParseAddress(params["address"]);
        if (!address || *address >= AddressLimit()) {
            return connection.Error(id, "invalid_address",
                                    "address is outside the guest address space");
        }
        const u64 first = *address / PageSize;
        const u64 page_count = extended ? params["pages"].get<u64>() : RegionPages;
        const u64 limit = std::min<u64>(first + page_count, table.pointers.size());
        auto regions = Json::array();
        u64 end = first;
        for (u64& page = end; page < limit && regions.size() < RegionPages;) {
            const auto type = table.pointers[page].Type();
            const auto start = page++;
            while (page < limit && table.pointers[page].Type() == type) {
                ++page;
            }
            if (type != Common::PageType::Unmapped) {
                regions.push_back({{"address", Address(start * PageSize)},
                                   {"size", (page - start) * PageSize},
                                   {"kind", RegionKind(type)}});
            }
        }
        return connection.Reply(
            id, {{"entry_address", Address(entry)},
                 {"start", Address(first * PageSize)},
                 {"end", Address(end * PageSize)},
                 {"next_address",
                  end == table.pointers.size() ? Json(nullptr) : Json(Address(end * PageSize))},
                 {"regions", std::move(regions)}});
    }

    bool Subscribe(Connection& connection, const Json& id, const Json& params) {
        if (!Keys(params, {"frames", "channels"}) || !UnsignedBetween(params["frames"], 1, 10000) ||
            !params["channels"].is_array() || params["channels"].empty()) {
            return connection.Error(id, "invalid_params",
                                    "expected frames in 1..10000 and channels");
        }
        std::vector<std::string> channels;
        std::set<std::string> unique;
        size_t encoded_names = 0;
        for (const auto& name : params["channels"]) {
            if (!name.is_string() || name.get_ref<const std::string&>().empty() ||
                !unique.insert(name.get_ref<const std::string&>()).second) {
                return connection.Error(id, "invalid_params",
                                        "channel names must be nonempty and unique");
            }
            encoded_names += name.dump().size() + 32;
            if (encoded_names > MaxLine - 512) {
                return connection.Error(id, "invalid_params",
                                        "channels exceed the sample line budget");
            }
            channels.push_back(name.get<std::string>());
        }
        const u64 first = samples.Next();
        const u64 frames = params["frames"].get<u64>();
        if (!connection.Reply(id, {{"first_frame", first}, {"frames", frames}})) {
            return false;
        }
        u64 emitted = 0;
        for (u64 sequence = first; sequence < first + frames; ++sequence) {
            while (samples.Next() <= sequence) {
                if (!connection.KeepStreaming()) {
                    return false;
                }
                std::this_thread::sleep_for(4ms);
            }
            // Stop promptly even if the client fell far behind.
            if (!connection.KeepStreaming()) {
                return false;
            }
            const auto sample = samples.Get(sequence);
            if (!sample) {
                continue;
            }
            auto values = Json::object();
            for (const auto& channel : channels) {
                auto& value = values[channel];
                if (channel == ChannelNames[0]) {
                    value = sample->host_ns;
                } else if (channel == ChannelNames[1]) {
                    value = sample->guest_ns;
                } else if (channel == ChannelNames[2]) {
                    value = sample->guest_ticks;
                }
            }
            if (!connection.Send({{"version", Version},
                                  {"id", id},
                                  {"event", "telemetry.sample"},
                                  {"sample",
                                   {{"frame", sequence},
                                    {"time_ns", sample->source_ns},
                                    {"values", std::move(values)}}}})) {
                return false;
            }
            ++emitted;
        }
        const auto dropped = frames - emitted;
        if (connection.capture_id != 0) {
            connection.emitted += emitted;
            connection.dropped += dropped;
        }
        return connection.Send({{"version", Version},
                                {"id", id},
                                {"event", "telemetry.end"},
                                {"emitted", emitted},
                                {"dropped", dropped}});
    }

    bool Capture(Connection& connection, const Json& id, std::string_view method) {
        const bool stopping = method == "capture.stop";
        if (method == "capture.start") {
            if (connection.capture_id != 0) {
                return connection.Error(id, "capture_active", "capture is already active");
            }
            connection.capture_id = id.get<u64>();
            connection.emitted = connection.dropped = 0;
        }
        if (connection.capture_id == 0) {
            if (stopping) {
                return connection.Error(id, "capture_not_active", "no active capture");
            }
            return connection.Reply(id, {{"state", "idle"}});
        }
        const bool sent = connection.Reply(id, {{"capture_id", connection.capture_id},
                                                {"state", stopping ? "stopped" : "active"},
                                                {"emitted", connection.emitted},
                                                {"dropped", connection.dropped}});
        if (stopping) {
            connection.capture_id = 0;
        }
        return sent;
    }

    Core::System& system;
    const Kernel::KProcess& process;
    const Common::PageTable& table;
    u64 entry;
    Listener listener;
    Json identity;
    Json info;
    Json layout;
    Samples samples;
    std::shared_ptr<Core::Timing::EventType> event;
    std::array<std::jthread, ClientLimit> workers;
};

Bridge::Bridge(Core::System& system, const char* path, bool synthetic)
    : impl{std::make_unique<Impl>(system, path, synthetic)} {}

Bridge::~Bridge() = default;

} // namespace Mk8Lab
