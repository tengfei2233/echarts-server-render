use esr_core::{Code, Config, Engine, Request};
const AREA: &str = include_str!("../../../tests/fixtures/gradient.js");
const PIE: &str = r#"{"title":{"text":"月度销量"},"series":[{"type":"pie","data":[3,7]}]}"#;

fn request(s: &str) -> Request {
    Request {
        option: s.into(),
        format: "svg".into(),
        width: 480,
        height: 300,
        ..Default::default()
    }
}

#[test]
fn strict_json_and_trusted_functions() {
    let e = Engine::new(Config::default()).unwrap();
    let svg = String::from_utf8(e.render(request(PIE)).unwrap()).unwrap();
    assert!(svg.contains("月度销量") && svg.contains("width=\"480\""));
    assert_eq!(e.render(request(AREA)).unwrap_err().0, Code::Invalid);
    let mut req = request(AREA);
    req.trusted = true;
    assert!(String::from_utf8(e.render(req).unwrap())
        .unwrap()
        .contains("linearGradient"));
    let mut req =
        request("{series:[{type:'pie',data:[42,21],label:{formatter:p=>'value-'+p.value}}]}");
    req.trusted = true;
    assert!(String::from_utf8(e.render(req).unwrap())
        .unwrap()
        .contains("value-42"));
}
#[test]
fn actual_pixels() {
    let e = Engine::new(Config::default()).unwrap();
    for format in ["png", "jpeg"] {
        let mut r = request(AREA);
        r.trusted = true;
        r.format = format.into();
        let data = e.render(r).unwrap();
        let im = image::load_from_memory(&data).unwrap().to_rgba8();
        assert_eq!(im.dimensions(), (480, 300));
        let p = im.get_pixel(2, 295).0;
        if format == "png" {
            assert_eq!(p[3], 0)
        } else {
            assert!(p[0] > 240);
        }
        assert!(im
            .pixels()
            .any(|p| p.0[2] > 150 && p.0[0] < 100 && p.0[3] > 100));
    }
    let mut r = request(PIE);
    r.format = "png".into();
    r.background = "#001122".into();
    let im = image::load_from_memory(&e.render(r).unwrap())
        .unwrap()
        .to_rgba8();
    assert_eq!(im.get_pixel(2, 295).0, [0, 17, 34, 255]);
}
#[test]
fn timeout_and_recovery() {
    let e = Engine::new(Config {
        workers: 1,
        ..Default::default()
    })
    .unwrap();
    for (input, code) in [
        ("{oops:}", Code::Script),
        ("(()=>{for(;;){}})()", Code::Timeout),
    ] {
        let mut r = request(input);
        r.trusted = true;
        r.timeout_ms = 600;
        assert_eq!(e.render(r).unwrap_err().0, code);
        assert!(e.render(request(PIE)).is_ok());
    }
    for dims in [(0, 2), (9000, 9000), (u32::MAX, u32::MAX)] {
        let mut r = request(PIE);
        (r.width, r.height) = dims;
        assert_eq!(e.render(r).unwrap_err().0, Code::Invalid);
    }
}
#[test]
fn parallel_titles_do_not_mix() {
    let engine = Engine::new(Config::default()).unwrap();
    for n in [1, 4, 8, 16, 32] {
        std::thread::scope(|s| {
            for i in 0..n {
                let e = &engine;
                s.spawn(move || {
                    let title = format!("task-{n}-{i}-end");
                    let svg = String::from_utf8(
                        e.render(request(&PIE.replace("月度销量", &title))).unwrap(),
                    )
                    .unwrap();
                    assert!(svg.contains(&title));
                });
            }
        });
    }
}

/// 一个 worker 故意忙于可信脚本时，多余任务必须受到队列背压。
#[test]
fn bounded_queue() {
    let e = Engine::new(Config {
        workers: 1,
        capacity: 1,
        ..Default::default()
    })
    .unwrap();
    let barrier = std::sync::Barrier::new(8);
    let codes = std::thread::scope(|scope| {
        let handles: Vec<_> = (0..8)
            .map(|_| {
                scope.spawn(|| {
                    let mut r = request("(()=>{for(;;){}})()");
                    r.trusted = true;
                    r.timeout_ms = 400;
                    barrier.wait();
                    e.render(r).unwrap_err().0
                })
            })
            .collect();
        handles
            .into_iter()
            .map(|t| t.join().unwrap())
            .collect::<Vec<_>>()
    });
    assert!(codes.contains(&Code::Busy));
    assert!(codes.contains(&Code::Timeout));
    assert!(e.render(request(PIE)).is_ok());
}

#[test]
fn invalid_configs_and_repeated_teardown() {
    assert!(Engine::new(Config {
        capacity: 0,
        ..Default::default()
    })
    .is_err());
    for _ in 0..3 {
        let id = esr_core::create(Config {
            workers: 1,
            ..Default::default()
        })
        .unwrap();
        assert!(esr_core::render(id, request(PIE)).is_ok());
        esr_core::destroy(id);
        esr_core::destroy(id);
        assert_eq!(
            esr_core::render(id, request(PIE)).unwrap_err().0,
            Code::Closed
        );
    }
}

#[test]
fn stream_validation_preserves_json_constraints() {
    let engine = Engine::new(Config {
        workers: 1,
        ..Default::default()
    })
    .unwrap();
    for bad in [
        "null",
        "[]",
        "{} true",
        r#"{"n":1e400}"#,
        r#"{"v":"\uDFFF"}"#,
        r#"{"v":[1,]}"#,
        r#"{"foo": [undefined]}"#,
    ] {
        assert_eq!(
            engine.render(request(bad)).unwrap_err().0,
            Code::Invalid,
            "{bad}"
        );
    }
    let deep = format!("{{\"v\":{}0{}}}", "[".repeat(150), "]".repeat(150));
    assert_eq!(engine.render(request(&deep)).unwrap_err().0, Code::Invalid);
    let valid = r#"{"v":[null,true,false,-1,2,1.25,"\u4e2d"],"title":{"text":"valid"}}"#;
    assert!(String::from_utf8(engine.render(request(valid)).unwrap())
        .unwrap()
        .contains("valid"));
}

#[test]
fn modes_keep_separate_contexts_and_discard_pending_jobs() {
    let engine = Engine::new(Config {
        workers: 1,
        memory_mib: 32,
        ..Default::default()
    })
    .unwrap();
    engine.warmup(false).unwrap();
    engine.warmup(true).unwrap();
    let trusted = |text: &str| {
        let mut r = request(text);
        r.trusted = true;
        engine.render(r)
    };
    // 测试专用标记检查切换期间没有重新初始化，应用模板不应依赖全局可变状态。
    trusted("(()=>{globalThis.auditTag='kept';return {}})()").unwrap();
    engine.render(request(PIE)).unwrap();
    let b = trusted("({title:{text:globalThis.auditTag}})").unwrap();
    assert!(String::from_utf8(b).unwrap().contains("kept"));
    let error = trusted(
        "(()=>{const a=new Array(8192).fill(1);Promise.resolve().then(()=>a.length);return {}})()",
    )
    .unwrap_err();
    assert_eq!(error.0, Code::Script);
    assert!(error.1.contains("async"));
    let b = trusted("({title:{text:globalThis.auditTag||'clean'}})").unwrap();
    assert!(String::from_utf8(b).unwrap().contains("clean"));
}

#[test]
fn warmup_is_safe_with_callers_and_shutdown() {
    let id = esr_core::create(Config {
        workers: 2,
        ..Default::default()
    })
    .unwrap();
    std::thread::scope(|scope| {
        for mode in [false, true, false, true] {
            scope.spawn(move || esr_core::warmup(id, mode).unwrap());
        }
        scope.spawn(move || esr_core::render(id, request(PIE)).unwrap());
    });
    esr_core::destroy(id);
    assert_eq!(esr_core::warmup(id, false).unwrap_err().0, Code::Closed);
}
