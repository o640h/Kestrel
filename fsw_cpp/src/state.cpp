#include "state.hpp"

#include <algorithm>
#include <array>
#include <cerrno>
#include <cstdio>
#include <fcntl.h>
#include <sys/types.h>
#include <unistd.h>

namespace kestrel {

namespace {

constexpr std::array<std::uint8_t, 6> STATE_MAGIC{'K', 'S', 'T', 'F', 'S', 'W'};
constexpr std::uint16_t STATE_VERSION = 1;
constexpr std::size_t CRC_SIZE = 4;

/// Standard IEEE 802.3 CRC32 (tableless bitwise form; ~115 KB hashes in about 1 ms).
std::uint32_t crc32(std::span<const std::uint8_t> bytes) noexcept {
    std::uint32_t crc = 0xFFFF'FFFFU;
    for (const std::uint8_t byte : bytes) {
        crc ^= byte;
        for (int bit = 0; bit < 8; ++bit) {
            const std::uint32_t mask = (crc & 1U) != 0 ? 0xEDB8'8320U : 0U;
            crc = (crc >> 1U) ^ mask;
        }
    }
    return ~crc;
}

/// Appends big-endian fields to a buffer. Running out of room makes `ok()` false and stays false.
class Writer {
public:
    explicit Writer(std::span<std::uint8_t> buf) noexcept : buf_(buf) {}

    void bytes(std::span<const std::uint8_t> data) noexcept {
        if (reserve(data.size())) {
            std::ranges::copy(data, buf_.subspan(pos_).begin());
            pos_ += data.size();
        }
    }

    void u8(std::uint8_t value) noexcept {
        integer(value, 1);
    }

    void u16(std::uint16_t value) noexcept {
        integer(value, 2);
    }

    void u32(std::uint32_t value) noexcept {
        integer(value, 4);
    }

    void u64(std::uint64_t value) noexcept {
        integer(value, 8);
    }

    void f64(double value) noexcept {
        integer(std::bit_cast<std::uint64_t>(value), 8);
    }

    void boolean(bool value) noexcept {
        u8(value ? 1 : 0);
    }

    void optional_f64(const std::optional<double>& value) noexcept {
        boolean(value.has_value());
        if (value) {
            f64(*value);
        }
    }

    [[nodiscard]] bool ok() const noexcept {
        return ok_;
    }

    [[nodiscard]] std::span<const std::uint8_t> written() const noexcept {
        return buf_.first(pos_);
    }

private:
    bool reserve(std::size_t size) noexcept {
        ok_ = ok_ && size <= buf_.size() - pos_;
        return ok_;
    }

    void integer(std::uint64_t value, std::size_t size) noexcept {
        if (reserve(size)) {
            write_be(buf_, pos_, value, size);
        }
    }

    std::span<std::uint8_t> buf_;
    std::size_t pos_ = 0;
    bool ok_ = true;
};

/// Reads big-endian fields back. Running out of bytes or `fail()` makes `ok()` false for good, and
/// every read after that returns zero.
class Reader {
public:
    explicit Reader(std::span<const std::uint8_t> buf) noexcept : buf_(buf) {}

    [[nodiscard]] std::span<const std::uint8_t> bytes(std::size_t size) noexcept {
        if (!available(size)) {
            return {};
        }
        const auto data = buf_.subspan(pos_, size);
        pos_ += size;
        return data;
    }

    [[nodiscard]] std::uint8_t u8() noexcept {
        return static_cast<std::uint8_t>(integer(1));
    }

    [[nodiscard]] std::uint16_t u16() noexcept {
        return static_cast<std::uint16_t>(integer(2));
    }

    [[nodiscard]] std::uint32_t u32() noexcept {
        return static_cast<std::uint32_t>(integer(4));
    }

    [[nodiscard]] std::uint64_t u64() noexcept {
        return integer(8);
    }

    [[nodiscard]] double f64() noexcept {
        return std::bit_cast<double>(integer(8));
    }

    [[nodiscard]] bool boolean() noexcept {
        const std::uint8_t raw = u8();
        if (raw > 1) {
            fail();
        }
        return raw == 1;
    }

    [[nodiscard]] std::optional<double> optional_f64() noexcept {
        if (!boolean()) {
            return std::nullopt;
        }
        return f64();
    }

    [[nodiscard]] HeaterMode heater_mode() noexcept {
        const std::optional<HeaterMode> mode = heater_mode_from(u8());
        if (!mode) {
            fail();
        }
        return mode.value_or(HeaterMode::Auto);
    }

    /// Read one whole packet, header included.
    template <typename Packet> [[nodiscard]] Packet packet() noexcept {
        const std::optional<Packet> pkt = Packet::decode(bytes(Packet::ENCODED_SIZE));
        if (!pkt) {
            fail();
        }
        return pkt.value_or(Packet{});
    }

    void fail() noexcept {
        ok_ = false;
    }

    [[nodiscard]] bool ok() const noexcept {
        return ok_;
    }

    [[nodiscard]] bool at_end() const noexcept {
        return pos_ == buf_.size();
    }

private:
    bool available(std::size_t size) noexcept {
        ok_ = ok_ && size <= buf_.size() - pos_;
        return ok_;
    }

    std::uint64_t integer(std::size_t size) noexcept {
        return available(size) ? read_be(buf_, pos_, size) : 0;
    }

    std::span<const std::uint8_t> buf_;
    std::size_t pos_ = 0;
    bool ok_ = true;
};

// Each write_* below has a read_* twin that takes the same fields in the same order.

void write_orbit(Writer& w, const OrbitSnapshot& orbit) noexcept {
    w.u32(orbit.orbit_num);
    w.boolean(orbit.prev_sample.has_value());
    if (orbit.prev_sample) {
        w.f64(orbit.prev_sample->utc_s);
        w.f64(orbit.prev_sample->lat_deg);
    }
    w.optional_f64(orbit.last_asc_node_s);
    w.optional_f64(orbit.measured_period_s);
}

OrbitTracker read_orbit(Reader& r) noexcept {
    OrbitSnapshot orbit;
    orbit.orbit_num = r.u32();
    if (r.boolean()) {
        OrbitSample sample;
        sample.utc_s = r.f64();
        sample.lat_deg = r.f64();
        orbit.prev_sample = sample;
    }
    orbit.last_asc_node_s = r.optional_f64();
    orbit.measured_period_s = r.optional_f64();
    return OrbitTracker(orbit);
}

// One byte: 0 = no tick seen yet, 1 = sunlit, 2 = in eclipse
void write_eclipse(Writer& w, const std::optional<bool>& in_eclipse) noexcept {
    if (!in_eclipse) {
        w.u8(0);
    } else {
        w.u8(*in_eclipse ? 2 : 1);
    }
}

std::optional<bool> read_eclipse(Reader& r) noexcept {
    const std::uint8_t raw = r.u8();
    if (raw > 2) {
        r.fail();
    }
    if (raw == 0) {
        return std::nullopt;
    }
    return raw == 2;
}

void write_heaters(Writer& w, const HeaterController& heaters) noexcept {
    w.boolean(heaters.battery.on);
    w.boolean(heaters.tank.on);
    w.u8(static_cast<std::uint8_t>(heaters.battery.mode));
    w.u8(static_cast<std::uint8_t>(heaters.tank.mode));
    w.u32(heaters.battery.override_ticks);
    w.u32(heaters.tank.override_ticks);
}

HeaterController read_heaters(Reader& r) noexcept {
    HeaterController heaters;
    heaters.battery.on = r.boolean();
    heaters.tank.on = r.boolean();
    heaters.battery.mode = r.heater_mode();
    heaters.tank.mode = r.heater_mode();
    heaters.battery.override_ticks = r.u32();
    heaters.tank.override_ticks = r.u32();
    return heaters;
}

void write_event_log(Writer& w, const EventLog& log) noexcept {
    w.u16(static_cast<std::uint16_t>(log.len()));
    for (const Event& ev : log.events()) {
        w.bytes(ev.encode());
    }
}

EventLog read_event_log(Reader& r) noexcept {
    EventLog log;
    const std::size_t len = r.u16();
    if (len > EVENT_LOG_CAP) {
        r.fail();
    }
    for (std::size_t i = 0; i < len && r.ok(); ++i) {
        log.push(r.packet<Event>());
    }
    return log;
}

void write_recorder(Writer& w, const TelemetryRecorder& recorder) noexcept {
    w.u16(static_cast<std::uint16_t>(recorder.len()));
    w.u16(static_cast<std::uint16_t>(recorder.head()));
    for (const Housekeeping& hk : recorder.slots()) {
        w.bytes(hk.encode());
    }
}

TelemetryRecorder read_recorder(Reader& r) noexcept {
    const std::size_t len = r.u16();
    const std::size_t head = r.u16();
    std::array<Housekeeping, RECORDER_CAP> slots{};
    if (len > slots.size()) {
        r.fail();
    }
    for (std::size_t i = 0; i < len && r.ok(); ++i) {
        slots[i] = r.packet<Housekeeping>();
    }
    TelemetryRecorder recorder;
    if (r.ok() && !recorder.restore(std::span(slots).first(len), head)) {
        r.fail();
    }
    return recorder;
}

void write_last_reply(Writer& w, const std::optional<StepOutput>& reply) noexcept {
    w.boolean(reply.has_value());
    if (!reply) {
        return;
    }
    w.u64(reply->hk.tick);
    w.bytes(reply->hk.encode());
    w.bytes(reply->cmd.encode());
    w.u64(reply->events.tick());
    w.f64(reply->events.utc_s());
    w.u8(static_cast<std::uint8_t>(reply->events.len()));
    for (const Event& ev : reply->events.events()) {
        w.bytes(ev.encode());
    }
}

std::optional<StepOutput> read_last_reply(Reader& r) noexcept {
    if (!r.boolean()) {
        return std::nullopt;
    }
    StepOutput reply;
    const std::uint64_t tick = r.u64();
    reply.hk = r.packet<Housekeeping>();
    reply.cmd = r.packet<ActuatorCmd>();
    const std::uint64_t events_tick = r.u64();
    const double events_utc_s = r.f64();
    reply.events = TickEvents(events_tick, events_utc_s);
    const std::size_t count = r.u8();
    if (count > MAX_EVENTS_PER_TICK || tick != reply.hk.tick) {
        r.fail();
    }
    for (std::size_t i = 0; i < count && r.ok(); ++i) {
        const auto ev = r.packet<Event>();
        reply.events.push_limit(ev.event_id, ev.severity, ev.limit, ev.value);
    }
    return reply;
}

void write_last_ack(Writer& w, const std::optional<CommandAck>& ack) noexcept {
    w.boolean(ack.has_value());
    if (ack) {
        w.u32(ack->seq_id);
        w.u16(ack->cmd_id);
        w.bytes(ack->encode());
    }
}

std::optional<CommandAck> read_last_ack(Reader& r) noexcept {
    if (!r.boolean()) {
        return std::nullopt;
    }
    const std::uint32_t seq_id = r.u32();
    const std::uint16_t cmd_id = r.u16();
    const auto ack = r.packet<CommandAck>();
    if (seq_id != ack.seq_id || cmd_id != ack.cmd_id) {
        r.fail();
    }
    return ack;
}

// POSIX calls rather than fopen or std::ofstream, which allocate their buffers on the heap.

bool write_all(int fd, std::span<const std::uint8_t> data) noexcept {
    while (!data.empty()) {
        const ssize_t n = ::write(fd, data.data(), data.size());
        if (n < 0 && errno == EINTR) {
            continue;
        }
        if (n <= 0) {
            return false;
        }
        data = data.subspan(static_cast<std::size_t>(n));
    }
    return true;
}

/// Fill `buf` from the file, stopping at its end. Returns the bytes read, or nothing on an error.
std::optional<std::size_t> read_all(int fd, std::span<std::uint8_t> buf) noexcept {
    std::size_t len = 0;
    while (len < buf.size()) {
        const auto rest = buf.subspan(len);
        const ssize_t n = ::read(fd, rest.data(), rest.size());
        if (n < 0 && errno == EINTR) {
            continue;
        }
        if (n < 0) {
            return std::nullopt;
        }
        if (n == 0) {
            break;
        }
        len += static_cast<std::size_t>(n);
    }
    return len;
}

} // namespace

std::optional<std::size_t> encode_state(const FlightSoftware& fsw,
                                        std::span<std::uint8_t> buf) noexcept {
    const FlightState& s = fsw.state();
    Writer w(buf);
    w.bytes(STATE_MAGIC);
    w.u16(STATE_VERSION);
    w.f64(s.epoch_s);
    w.u64(s.steps_executed);
    write_orbit(w, s.orbit.snapshot());
    write_eclipse(w, s.prev_in_eclipse);
    write_heaters(w, s.heaters);
    w.u32(s.limits.flags());
    write_event_log(w, s.event_log);
    write_recorder(w, s.recorder);
    write_last_reply(w, s.last_reply);
    write_last_ack(w, s.last_ack);
    w.u32(crc32(w.written()));
    if (!w.ok()) {
        return std::nullopt;
    }
    return w.written().size();
}

std::optional<FlightSoftware> decode_state(std::span<const std::uint8_t> bytes) noexcept {
    if (bytes.size() < CRC_SIZE) {
        return std::nullopt;
    }
    const auto payload = bytes.first(bytes.size() - CRC_SIZE);
    if (Reader(bytes.last(CRC_SIZE)).u32() != crc32(payload)) {
        return std::nullopt;
    }

    Reader r(payload);
    if (!std::ranges::equal(r.bytes(STATE_MAGIC.size()), STATE_MAGIC) || r.u16() != STATE_VERSION) {
        return std::nullopt;
    }
    FlightState s;
    s.epoch_s = r.f64();
    s.steps_executed = r.u64();
    s.orbit = read_orbit(r);
    s.prev_in_eclipse = read_eclipse(r);
    s.heaters = read_heaters(r);
    s.limits = LimitMonitor(r.u32());
    s.event_log = read_event_log(r);
    s.recorder = read_recorder(r);
    s.last_reply = read_last_reply(r);
    s.last_ack = read_last_ack(r);
    if (!r.ok() || !r.at_end()) {
        return std::nullopt;
    }
    return FlightSoftware(s);
}

bool save_state_atomic(const FlightSoftware& fsw, const char* path, const char* tmp_path,
                       std::span<std::uint8_t> buf) noexcept {
    const std::optional<std::size_t> len = encode_state(fsw, buf);
    if (!len) {
        return false;
    }
    const int fd = ::open(tmp_path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0666);
    if (fd < 0) {
        return false;
    }
    const bool on_disk = write_all(fd, buf.first(*len)) && ::fsync(fd) == 0;
    const bool closed = ::close(fd) == 0;
    return on_disk && closed && std::rename(tmp_path, path) == 0;
}

std::optional<FlightSoftware> load_state_file(const char* path,
                                              std::span<std::uint8_t> buf) noexcept {
    const int fd = ::open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        return std::nullopt;
    }
    const std::optional<std::size_t> len = read_all(fd, buf);
    ::close(fd);
    if (!len) {
        return std::nullopt;
    }
    return decode_state(buf.first(*len));
}

} // namespace kestrel
