#include "bus.hpp"
#include "state.hpp"

#include <algorithm>
#include <array>
#include <cerrno>
#include <charconv>
#include <cinttypes>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <netinet/in.h>
#include <optional>
#include <span>
#include <string_view>
#include <sys/socket.h>
#include <sys/time.h> // IWYU pragma: keep (POSIX home of timeval)
#include <system_error>
#include <utility>

using namespace kestrel;

namespace {

constexpr int USAGE_ERROR = 2;
constexpr double MAX_IDLE_TIMEOUT_S = 1e9; // ~30 years, and safely inside time_t
constexpr std::size_t PATH_SIZE = 4'096;

struct Config {
    std::uint16_t port = 9001;
    double epoch_s = 0.0;
    std::uint32_t start_orbit = 1;
    double idle_timeout_s = 600.0;
    const char* state_path = nullptr;
    const char* state_dir = nullptr;
    double away_s = 0.0;
};

[[noreturn]] void usage_error(const char* problem, const char* detail) {
    std::fprintf(stderr, "%s%s\n", problem, detail);
    std::exit(USAGE_ERROR);
}

/// Parse the whole of `text` as a number, or exit naming the option it was for.
template <typename Number> Number parse_number(const char* option, const char* text) {
    Number value{};
    const char* const end = text + std::strlen(text);
    const auto [stop, error] = std::from_chars(text, end, value);
    if (error != std::errc{} || stop != end) {
        std::fprintf(stderr, "invalid %s: %s\n", option, text);
        std::exit(USAGE_ERROR);
    }
    return value;
}

Config parse_args(std::span<char* const> args) {
    Config cfg;
    for (std::size_t i = 1; i < args.size(); ++i) {
        const char* const option = args[i];
        const std::string_view name = option;
        const auto value = [&] {
            i += 1;
            if (i == args.size()) {
                usage_error("missing value for ", option);
            }
            return args[i];
        };

        if (name == "--port") {
            cfg.port = parse_number<std::uint16_t>(option, value());
        } else if (name == "--epoch") {
            const char* const text = value();
            cfg.epoch_s = parse_number<double>(option, text);
            if (!std::isfinite(cfg.epoch_s)) {
                usage_error("--epoch must be a finite time: ", text);
            }
        } else if (name == "--orbit") {
            cfg.start_orbit = parse_number<std::uint32_t>(option, value());
        } else if (name == "--idle-timeout") {
            const char* const text = value();
            cfg.idle_timeout_s = parse_number<double>(option, text);
            if (!std::isfinite(cfg.idle_timeout_s) || cfg.idle_timeout_s <= 0.0) {
                usage_error("--idle-timeout must be positive: ", text);
            }
        } else if (name == "--state") {
            cfg.state_path = value();
        } else if (name == "--state-dir") {
            cfg.state_dir = value();
        } else if (name == "--away-s") {
            const char* const text = value();
            cfg.away_s = parse_number<double>(option, text);
            if (!std::isfinite(cfg.away_s) || cfg.away_s < 0.0) {
                usage_error("--away-s must be zero or more: ", text);
            }
        } else {
            usage_error("unknown option: ", option);
        }
    }
    return cfg;
}

timeval to_timeval(double seconds) {
    const double whole = std::floor(std::min(seconds, MAX_IDLE_TIMEOUT_S));
    const double micros = std::min((seconds - whole) * 1e6, 999'999.0);
    // All zeros would mean "wait for ever", so the shortest wait is 1 us
    return {.tv_sec = static_cast<time_t>(whole),
            .tv_usec = static_cast<suseconds_t>(whole > 0.0 ? micros : std::max(micros, 1.0))};
}

/// The sockets API takes every address type through a `sockaddr` pointer.
sockaddr* as_sockaddr(sockaddr_in& addr) noexcept {
    return reinterpret_cast<sockaddr*>(&addr);
}

/// The loopback UDP socket, with the peer that spoke last and a sequence count per packet type.
class UdpLink {
public:
    /// Bind to `port` (0 = any free one). Exits the process if the socket cannot be set up.
    UdpLink(std::uint16_t port, double idle_timeout_s)
        : fd_(::socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0)) {
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(port);
        addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        socklen_t addr_len = sizeof(addr);
        const timeval timeout = to_timeval(idle_timeout_s);
        if (fd_ < 0 || ::bind(fd_, as_sockaddr(addr), addr_len) != 0 ||
            ::setsockopt(fd_, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) != 0 ||
            ::getsockname(fd_, as_sockaddr(addr), &addr_len) != 0) {
            fail("socket");
        }
        port_ = ntohs(addr.sin_port);
    }

    [[nodiscard]] std::uint16_t port() const noexcept {
        return port_;
    }

    /// Wait for the next datagram. Returns nothing if none arrives within the idle timeout.
    [[nodiscard]] std::optional<std::span<const std::uint8_t>> receive() noexcept {
        while (true) {
            socklen_t peer_len = sizeof(peer_);
            const ssize_t n =
                ::recvfrom(fd_, buf_.data(), buf_.size(), 0, as_sockaddr(peer_), &peer_len);
            if (n >= 0) {
                return std::span(buf_).first(static_cast<std::size_t>(n));
            }
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                return std::nullopt;
            }
            if (errno != EINTR) {
                fail("recvfrom");
            }
        }
    }

    /// Reply to the peer that spoke last.
    void send(std::span<const std::uint8_t> data) noexcept {
        while (::sendto(fd_, data.data(), data.size(), 0, as_sockaddr(peer_), sizeof(peer_)) < 0) {
            if (errno != EINTR) {
                fail("sendto");
            }
        }
    }

    void send(const Housekeeping& hk) noexcept {
        send(hk.encode_with_seq(next(seq_hk_)));
    }

    void send(const Event& ev) noexcept {
        send(ev.encode_with_seq(next(seq_event_)));
    }

    void send(const ActuatorCmd& cmd) noexcept {
        send(cmd.encode_with_seq(next(seq_cmd_)));
    }

    void send(const CommandAck& ack) noexcept {
        send(ack.encode_with_seq(next(seq_ack_)));
    }

private:
    [[noreturn]] static void fail(const char* call) noexcept {
        std::perror(call);
        std::exit(EXIT_FAILURE);
    }

    /// The current 14-bit count, moving the counter on for the next packet.
    static std::uint16_t next(std::uint16_t& seq) noexcept {
        const std::uint16_t current = seq;
        seq = (seq + 1U) & 0x3FFFU;
        return current;
    }

    int fd_;
    std::uint16_t port_ = 0;
    sockaddr_in peer_{};
    std::array<std::uint8_t, 512> buf_{};
    std::uint16_t seq_hk_ = 0;
    std::uint16_t seq_event_ = 0;
    std::uint16_t seq_cmd_ = 0;
    std::uint16_t seq_ack_ = 0;
};

/// Save to `<dir>/fsw_state_<tick>.bin` by way of a `.tmp` file. Returns false if it fails.
bool save_state_in(const char* dir, const FlightSoftware& fsw, std::uint64_t tick,
                   std::span<std::uint8_t> buf) noexcept {
    std::array<char, PATH_SIZE> path{};
    std::array<char, PATH_SIZE> tmp_path{};
    const int path_len =
        std::snprintf(path.data(), path.size(), "%s/fsw_state_%" PRIu64 ".bin", dir, tick);
    const int tmp_len = std::snprintf(tmp_path.data(), tmp_path.size(), "%s.tmp", path.data());
    if (path_len < 0 || tmp_len < 0 || std::cmp_greater_equal(path_len, path.size()) ||
        std::cmp_greater_equal(tmp_len, tmp_path.size())) {
        return false;
    }
    return save_state_atomic(fsw, path.data(), tmp_path.data(), buf);
}

/// Answer "CTRL save" with "SAVED <tick>" or "SAVE_ERR".
void handle_save(UdpLink& link, const char* dir, const FlightSoftware& fsw,
                 std::span<std::uint8_t> buf) noexcept {
    const std::uint64_t tick = fsw.last_tick().value_or(0);
    std::array<char, 32> reply{"SAVE_ERR"};
    if (dir != nullptr && save_state_in(dir, fsw, tick, buf)) {
        (void)std::snprintf(reply.data(), reply.size(), "SAVED %" PRIu64, tick);
    }
    const std::string_view text = reply.data();
    link.send(std::span(reinterpret_cast<const std::uint8_t*>(text.data()), text.size()));
}

bool is_save_request(std::span<const std::uint8_t> data) noexcept {
    return std::ranges::equal(data, std::string_view("CTRL save"));
}

} // namespace

int main(int argc, char** argv) {
    const Config cfg = parse_args(std::span(argv, static_cast<std::size_t>(argc)));
    UdpLink link(cfg.port, cfg.idle_timeout_s);
    if (cfg.state_dir != nullptr) {
        std::error_code ignored; // a missing folder shows up as SAVE_ERR
        std::filesystem::create_directories(cfg.state_dir, ignored);
    }

    // Every buffer the loop needs, sized once: nothing below this point uses the heap
    static std::array<std::uint8_t, STATE_BUF_SIZE> state_buf{};
    static std::array<Housekeeping, DUMP_PAGE_SIZE> dump_hk{};
    static std::array<Event, EVENT_LOG_CAP> dump_ev{};
    static FlightSoftware fsw(cfg.epoch_s, cfg.start_orbit);

    std::optional<std::uint64_t> restored_tick;
    if (cfg.state_path != nullptr) {
        if (const auto saved = load_state_file(cfg.state_path, state_buf)) {
            fsw = *saved;
            restored_tick = fsw.last_tick().value_or(0);
        }
    }
    fsw.arm_restored_event(cfg.away_s);

    const unsigned int port = link.port();
    if (restored_tick) {
        std::printf("READY %u RESTORED %" PRIu64 "\n", port, *restored_tick);
    } else {
        std::printf("READY %u FRESH\n", port);
    }
    std::fflush(stdout);

    // Exit cleanly once nothing arrives for the idle timeout: world is gone or was force-killed
    while (const auto data = link.receive()) {
        if (is_save_request(*data)) {
            handle_save(link, cfg.state_dir, fsw, state_buf);
        } else if (const auto sensor = SensorTick::decode(*data)) {
            // Housekeeping first, then any Events, then ActuatorCmd last ("tick finished")
            if (const auto out = fsw.step(*sensor)) {
                link.send(out->hk);
                for (const Event& ev : out->events.events()) {
                    link.send(ev);
                }
                link.send(out->cmd);
            }
        } else if (const auto cmd = Command::decode(*data)) {
            const CommandResult result = fsw.handle_command(*cmd, dump_hk, dump_ev);
            for (const Housekeeping& hk : std::span(dump_hk).first(result.hk_count)) {
                link.send(hk);
            }
            for (const Event& ev : std::span(dump_ev).first(result.event_count)) {
                link.send(ev);
            }
            link.send(result.ack);
        }
    }
    return 0;
}
