//! 固定输入模板、动态数据的端到端基准。计时包括排队、JS 执行、编码和返回。
use esr_core::{Config, Engine, Request};
use std::time::Instant;
const SAMPLE: &str = include_str!("../../../tests/fixtures/gradient.js");
fn draw(e: &Engine, i: usize, mode: &str, w: u32) {
    let title = format!("chart-{i}-end");
    let format = if mode == "mixed" {
        ["svg", "jpeg", "png"][i % 3]
    } else {
        mode
    };
    let req = Request {
        option: SAMPLE
            .replace("Gradient Stacked Area Chart", &title)
            .replace("[140,", &format!("[{},", 100 + i % 100)),
        trusted: true,
        format: format.into(),
        width: w,
        height: w * 9 / 16,
        ..Default::default()
    };
    let b = e.render(req).expect("有效任务不应失败");
    match format {
        "svg" => assert!(std::str::from_utf8(&b).unwrap().contains(&title)),
        "png" => assert!(b.starts_with(b"\x89PNG") && b.len() > 1024),
        _ => assert!(b.starts_with(b"\xff\xd8") && b.len() > 1024),
    }
}
fn run(n: usize, total: usize, mode: &str, w: u32) {
    let e = Engine::new(Config {
        workers: n as u32,
        ..Default::default()
    })
    .unwrap();
    std::thread::scope(|s| {
        for _ in 0..n {
            s.spawn(|| {
                for i in 0..4 {
                    draw(&e, i, mode, w)
                }
            });
        }
    });
    let start = Instant::now();
    let mut times = std::thread::scope(|s| {
        let engine = &e;
        (0..n)
            .map(|k| {
                s.spawn(move || {
                    (k..total)
                        .step_by(n)
                        .map(|i| {
                            let t = Instant::now();
                            draw(engine, i, mode, w);
                            t.elapsed().as_secs_f64() * 1000.
                        })
                        .collect::<Vec<_>>()
                })
            })
            .collect::<Vec<_>>()
            .into_iter()
            .flat_map(|h| h.join().unwrap())
            .collect::<Vec<_>>()
    });
    let rate = total as f64 / start.elapsed().as_secs_f64();
    times.sort_by(f64::total_cmp);
    let p = |x: usize| times[(total * x / 100usize).saturating_sub(1)];
    println!(
        "{n} threads {total} {mode} {w}px p50={:.1} p95={:.1} p99={:.1} ms throughput={rate:.1}/s",
        p(50usize),
        p(95),
        p(99)
    );
}
fn main() {
    if std::env::args().any(|v| v == "--stress") {
        run(4, 10000, "mixed", 640);
        return;
    }
    for n in [1, 4] {
        for (m, w) in [("svg", 640), ("png", 640), ("jpeg", 640), ("png", 1280)] {
            run(n, 100, m, w)
        }
    }
}
