//! 静态 SVG 是统一的中间表示。字体发现独立于 JS 生命周期，只在位图路径发生。
use super::{Code, Control, Error, Request, Result};
use image::{
    codecs::{jpeg::JpegEncoder, png::PngEncoder},
    ExtendedColorType, ImageEncoder,
};
use resvg::{tiny_skia, usvg};
use rquickjs::{CatchResultExt, Context, Function, Runtime};
use std::{
    cell::RefCell,
    rc::Rc,
    sync::{Arc, OnceLock},
};

pub struct Fonts {
    dir: String,
    db: OnceLock<[Arc<usvg::fontdb::Database>; 2]>,
}
impl Fonts {
    pub fn new(dir: &str) -> Result<Self> {
        if !dir.is_empty() && !std::path::Path::new(dir).is_dir() {
            return Err(Error::invalid("invalid font directory"));
        }
        Ok(Self {
            dir: dir.to_owned(),
            db: OnceLock::new(),
        })
    }
    fn get(&self, ascii: bool) -> Arc<usvg::fontdb::Database> {
        self.db.get_or_init(|| {
            let mut db = usvg::fontdb::Database::new();
            if !self.dir.is_empty() {
                db.load_fonts_dir(&self.dir)
            }
            db.load_system_fonts();
            // 大型 CJK 字体集合在纯英文图上解析成本较高。两份索引共享原始字体文件。
            let mut latin = db.clone();
            if let Some(name) = ["Arial", "Liberation Sans", "DejaVu Sans"]
                .into_iter()
                .find(|name| {
                    db.faces()
                        .any(|f| f.families.iter().any(|(n, _)| n == name))
                })
            {
                latin.set_sans_serif_family(name);
            }
            let fallback = [
                "Noto Sans CJK SC",
                "Microsoft YaHei",
                "WenQuanYi Zen Hei",
                "Arial",
                "DejaVu Sans",
                "Liberation Sans",
            ]
            .into_iter()
            .find(|name| {
                db.faces()
                    .any(|f| f.families.iter().any(|(n, _)| n == name))
            });
            if let Some(name) = fallback {
                db.set_sans_serif_family(name)
            }
            [Arc::new(db), Arc::new(latin)]
        })[ascii as usize]
            .clone()
    }
}

pub struct Renderer {
    context: Context,
    // 中断处理器始终在创建 Runtime 的线程上运行。
    active: Rc<RefCell<Option<Control>>>,
    draws: u32,
    runtime: Runtime,
}
impl Renderer {
    pub fn new(memory: usize) -> Result<Self> {
        let rt = Runtime::new().map_err(|e| Error::internal(e.to_string()))?;
        rt.set_memory_limit(memory);
        rt.set_max_stack_size(2 << 20);
        let active = Rc::new(RefCell::new(None::<Control>));
        let t = active.clone();
        rt.set_interrupt_handler(Some(Box::new(move || {
            t.borrow().as_ref().is_some_and(Control::expired)
        })));
        let context = Context::full(&rt).map_err(|e| Error::internal(e.to_string()))?;
        context.with(|ctx| {
            for source in [
                include_str!("../../assets/echarts.min.js"),
                include_str!("../../assets/v5.js"),
                include_str!("../../assets/render.js"),
            ] {
                ctx.eval::<(), _>(source)
                    .catch(&ctx)
                    .map_err(|e| Error::internal(e.to_string()))?;
            }
            Ok::<(), Error>(())
        })?;
        Ok(Self {
            context,
            active,
            draws: 0,
            runtime: rt,
        })
    }

    pub fn draw(&mut self, r: &Request, control: &Control) -> Result<String> {
        *self.active.borrow_mut() = Some(control.clone());
        let result = self.context.with(|ctx| {
            // 以函数参数传值，不能把 JSON 直接拼进可执行脚本。
            let draw: Function = ctx
                .globals()
                .get("renderChart")
                .map_err(|e: rquickjs::Error| Error::internal(e.to_string()))?;
            draw.call::<_, String>((
                r.option.as_str(),
                r.trusted,
                r.width,
                r.height,
                r.theme.as_str(),
                r.background.as_str(),
            ))
            .catch(&ctx)
            .map_err(|e| Error(Code::Script, e.to_string()))
        });
        self.active.borrow_mut().take();
        control.check()?;
        let svg = result?;
        // SSR 只支持同步表达式。排队的 Promise 能保留整张图的闭包；
        // 这里不运行未知回调，返回脚本错误并让工作线程丢弃该槽位。
        if self.runtime.is_job_pending() {
            return Err(Error(
                Code::Script,
                "async JavaScript jobs are unsupported in synchronous rendering".into(),
            ));
        }
        // QuickJS 本身仍执行自动 GC，硬堆上限始终有效。
        // 完整堆统计会遍历所有对象，仅周期采样，避免每次小图都付出扫描成本。
        self.draws = self.draws.wrapping_add(1);
        if self.draws % 64 == 0 && self.runtime.memory_usage().memory_used_size > 32 << 20 {
            self.runtime.run_gc();
        }
        Ok(svg)
    }
}

/// 第三方解析器、绘制器和编码器不能在内部任意位置被强停。
/// 在每个阶段之间协作取消，避免为已过期请求继续分配位图或压缩。
pub(super) fn encode(
    r: &Request,
    fonts: &Fonts,
    svg: String,
    control: &Control,
) -> Result<Vec<u8>> {
    control.check()?;
    if r.format == "svg" {
        return Ok(svg.into_bytes());
    }
    let options = usvg::Options {
        fontdb: fonts.get(svg.is_ascii()),
        font_family: "sans-serif".into(),
        // 配置中的图片引用不能让栅格化器读取宿主本地文件。
        image_href_resolver: usvg::ImageHrefResolver {
            resolve_string: Box::new(|_, _| None),
            resolve_data: Box::new(|_, _, _| None),
        },
        ..Default::default()
    };
    let fail = |e: String| Error(Code::Raster, e);
    control.check()?;
    let tree = usvg::Tree::from_str(&svg, &options).map_err(|e| fail(e.to_string()))?;
    drop(svg);
    control.check()?;
    let mut pix = tiny_skia::Pixmap::new(r.width, r.height)
        .ok_or_else(|| fail("invalid pixmap size".into()))?;
    if r.format == "jpeg" {
        pix.fill(tiny_skia::Color::WHITE);
    }
    control.check()?;
    resvg::render(&tree, tiny_skia::Transform::identity(), &mut pix.as_mut());
    control.check()?;
    let mut out = Vec::new();
    if r.format == "png" {
        // tiny-skia 保存预乘 Alpha，PNG 要求直通 Alpha，否则透明边缘会发黑。
        for p in pix.data_mut().chunks_exact_mut(4) {
            let a = p[3] as u32;
            if a != 0 && a != 255 {
                for c in &mut p[..3] {
                    *c = ((*c as u32 * 255 + a / 2) / a).min(255) as u8;
                }
            }
        }
        control.check()?;
        PngEncoder::new(&mut out)
            .write_image(pix.data(), r.width, r.height, ExtendedColorType::Rgba8)
            .map_err(|e| fail(e.to_string()))?;
    } else {
        // 在原缓冲内将不透明的 RGBA 压紧为 RGB，省去第二块整图缓冲区。
        let mut rgb = pix.take();
        let count = rgb.len() / 4;
        for i in 0..count {
            rgb.copy_within(i * 4..i * 4 + 3, i * 3);
        }
        control.check()?;
        JpegEncoder::new_with_quality(&mut out, r.quality)
            .encode(
                &rgb[..count * 3],
                r.width,
                r.height,
                ExtendedColorType::Rgb8,
            )
            .map_err(|e| fail(e.to_string()))?;
    }
    control.check()?;
    Ok(out)
}
