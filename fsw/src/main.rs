use std::env;
use std::io::{self, Write};
use std::net::UdpSocket;
use std::process;

use kestrel_fsw::bus::FlightSoftware;
use kestrel_fsw::packets::SensorTick;

fn parse_args() -> (u16, f64) {
    let mut port: u16 = 9001;
    let mut epoch_s: f64 = 0.0;
    let mut args = env::args().skip(1);

    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--port" => {
                let val = args.next().unwrap_or_else(|| {
                    eprintln!("missing value for --port");
                    process::exit(2);
                });
                port = val.parse().unwrap_or_else(|_| {
                    eprintln!("invalid --port: {val}");
                    process::exit(2);
                });
            }
            "--epoch" => {
                let val = args.next().unwrap_or_else(|| {
                    eprintln!("missing value for --epoch");
                    process::exit(2);
                });
                epoch_s = val.parse().unwrap_or_else(|_| {
                    eprintln!("invalid --epoch: {val}");
                    process::exit(2);
                });
            }
            other => {
                eprintln!("unknown option: {other}");
                process::exit(2);
            }
        }
    }
    (port, epoch_s)
}

fn main() -> io::Result<()> {
    let (port, epoch_s) = parse_args();
    let socket = UdpSocket::bind(("127.0.0.1", port))?;
    let bound_port = socket.local_addr()?.port();

    println!("READY {bound_port}");
    io::stdout().flush()?;

    let mut fsw = FlightSoftware::new(epoch_s);
    let mut buf = [0u8; 512];

    loop {
        let (n, src) = socket.recv_from(&mut buf)?;
        let Some(sensor) = SensorTick::decode(&buf[..n]) else {
            continue;
        };

        let Some((hk, cmd)) = fsw.step(sensor) else {
            continue;
        };

        // Send Housekeeping first, then ActuatorCmd last ("tick finished")
        socket.send_to(&hk.encode(), src)?;
        socket.send_to(&cmd.encode(), src)?;
    }
}
