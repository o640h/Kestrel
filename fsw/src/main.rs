use std::env;
use std::io::{self, Write};
use std::net::UdpSocket;
use std::process;
use std::time::Duration;

use kestrel_fsw::bus::FlightSoftware;
use kestrel_fsw::events::{EMPTY_EVENT, EVENT_LOG_CAP};
use kestrel_fsw::packets::{Command, SensorTick};
use kestrel_fsw::recorder::{DUMP_PAGE_SIZE, EMPTY_HK};

struct Config {
    port: u16,
    epoch_s: f64,
    start_orbit: u32,
    idle_timeout_s: f64,
}

fn parse_args() -> Config {
    let mut cfg = Config {
        port: 9001,
        epoch_s: 0.0,
        start_orbit: 1,
        idle_timeout_s: 600.0,
    };
    let mut args = env::args().skip(1);

    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--port" => {
                let val = args.next().unwrap_or_else(|| {
                    eprintln!("missing value for --port");
                    process::exit(2);
                });
                cfg.port = val.parse().unwrap_or_else(|_| {
                    eprintln!("invalid --port: {val}");
                    process::exit(2);
                });
            }
            "--epoch" => {
                let val = args.next().unwrap_or_else(|| {
                    eprintln!("missing value for --epoch");
                    process::exit(2);
                });
                cfg.epoch_s = val.parse().unwrap_or_else(|_| {
                    eprintln!("invalid --epoch: {val}");
                    process::exit(2);
                });
            }
            "--orbit" => {
                let val = args.next().unwrap_or_else(|| {
                    eprintln!("missing value for --orbit");
                    process::exit(2);
                });
                cfg.start_orbit = val.parse().unwrap_or_else(|_| {
                    eprintln!("invalid --orbit: {val}");
                    process::exit(2);
                });
            }
            "--idle-timeout" => {
                let val = args.next().unwrap_or_else(|| {
                    eprintln!("missing value for --idle-timeout");
                    process::exit(2);
                });
                cfg.idle_timeout_s = val.parse().unwrap_or_else(|_| {
                    eprintln!("invalid --idle-timeout: {val}");
                    process::exit(2);
                });
                if !(cfg.idle_timeout_s > 0.0 && cfg.idle_timeout_s.is_finite()) {
                    eprintln!("--idle-timeout must be positive: {val}");
                    process::exit(2);
                }
            }
            other => {
                eprintln!("unknown option: {other}");
                process::exit(2);
            }
        }
    }
    cfg
}

fn main() -> io::Result<()> {
    let cfg = parse_args();
    let socket = UdpSocket::bind(("127.0.0.1", cfg.port))?;
    socket.set_read_timeout(Some(Duration::from_secs_f64(cfg.idle_timeout_s)))?;
    let bound_port = socket.local_addr()?.port();

    println!("READY {bound_port}");
    io::stdout().flush()?;

    let mut fsw = FlightSoftware::new(cfg.epoch_s, cfg.start_orbit);
    let mut buf = [0u8; 512];
    // Fixed-size scratch buffers allocated once before the loop (zero heap after startup)
    let mut dump_hk = [EMPTY_HK; DUMP_PAGE_SIZE];
    let mut dump_ev = [EMPTY_EVENT; EVENT_LOG_CAP];
    let mut seq_hk: u16 = 0;
    let mut seq_event: u16 = 0;
    let mut seq_cmd: u16 = 0;
    let mut seq_ack: u16 = 0;

    loop {
        let (n, src) = match socket.recv_from(&mut buf) {
            Ok(pair) => pair,
            Err(err)
                if matches!(
                    err.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut
                ) =>
            {
                // Exit cleanly if world disappears or is force-killed
                break;
            }
            Err(err) => return Err(err),
        };

        if let Some(sensor) = SensorTick::decode(&buf[..n]) {
            let Some(out) = fsw.step(sensor) else {
                continue;
            };

            // Send Housekeeping first, then any Events, then ActuatorCmd last ("tick finished")
            socket.send_to(&out.hk.encode_with_seq(seq_hk), src)?;
            seq_hk = (seq_hk + 1) & 0x3FFF;
            for ev in out.events.as_slice() {
                socket.send_to(&ev.encode_with_seq(seq_event), src)?;
                seq_event = (seq_event + 1) & 0x3FFF;
            }
            socket.send_to(&out.cmd.encode_with_seq(seq_cmd), src)?;
            seq_cmd = (seq_cmd + 1) & 0x3FFF;
        } else if let Some(tc) = Command::decode(&buf[..n]) {
            let (ack, n_hk, n_ev) = fsw.handle_command(tc, &mut dump_hk, &mut dump_ev);
            for hk in &dump_hk[..n_hk] {
                socket.send_to(&hk.encode_with_seq(seq_hk), src)?;
                seq_hk = (seq_hk + 1) & 0x3FFF;
            }
            for ev in &dump_ev[..n_ev] {
                socket.send_to(&ev.encode_with_seq(seq_event), src)?;
                seq_event = (seq_event + 1) & 0x3FFF;
            }
            socket.send_to(&ack.encode_with_seq(seq_ack), src)?;
            seq_ack = (seq_ack + 1) & 0x3FFF;
        }
    }

    Ok(())
}
