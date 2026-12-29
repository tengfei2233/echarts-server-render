//! 跨语言 ABI。只允许调用方在同步调用期间借出指针，返回数据必须由本库释放。
use esr_core::{self as core, Config, Error, Request, Result, MAX_INPUT};
use std::sync::Arc;
use std::{
    ffi::{c_char, CStr},
    ptr, slice,
};
#[repr(C)]
pub struct Buffer {
    data: *mut u8,
    len: usize,
}
#[no_mangle]
pub extern "C" fn esr_abi_version() -> u32 {
    1
}

/// 将所有权交给调用方。使用定长切片避免丢失 Vec 的 capacity。
unsafe fn respond(out: *mut Buffer, f: impl FnOnce() -> Result<Vec<u8>>) -> i32 {
    if out.is_null() {
        return 1;
    }
    let (code, bytes) = match core::guard(f) {
        Ok(v) => (0, v),
        Err(e) => (e.0 as i32, e.1.into_bytes()),
    };
    let len = bytes.len();
    let data = if len == 0 {
        ptr::null_mut()
    } else {
        Box::into_raw(bytes.into_boxed_slice()) as *mut u8
    };
    out.write(Buffer { data, len });
    code
}
unsafe fn string(s: *const c_char) -> Result<String> {
    if s.is_null() {
        return Ok(String::new());
    }
    let text = CStr::from_ptr(s);
    if text.to_bytes().len() > 32768 {
        return Err(Error::invalid("metadata too long"));
    }
    text.to_str()
        .map(str::to_owned)
        .map_err(|_| Error::invalid("UTF-8 required"))
}
/// # Safety
/// handle 和 out 必须指向可写内存，fonts 是有效的零结尾字符串或 NULL。
#[no_mangle]
pub unsafe extern "C" fn esr_create(
    workers: u32,
    capacity: u32,
    memory_mib: u32,
    fonts: *const c_char,
    handle: *mut u64,
    out: *mut Buffer,
) -> i32 {
    respond(out, || {
        if handle.is_null() {
            return Err(Error::invalid("missing handle"));
        }
        handle.write(core::create(Config {
            workers,
            capacity,
            memory_mib,
            fonts: string(fonts)?,
        })?);
        Ok(vec![])
    })
}
/// # Safety
/// 输入指针在返回前必须可读，option 指向 len 字节。out 是未持有结果的独立缓冲区。
#[no_mangle]
pub unsafe extern "C" fn esr_render(
    handle: u64,
    option: *const c_char,
    len: usize,
    width: u32,
    height: u32,
    format: u32,
    trusted: u32,
    timeout_ms: u32,
    quality: u32,
    theme: *const c_char,
    background: *const c_char,
    out: *mut Buffer,
) -> i32 {
    esr_render_cancelable(
        handle,
        option,
        len,
        width,
        height,
        format,
        trusted,
        timeout_ms,
        quality,
        theme,
        background,
        ptr::null(),
        out,
    )
}

/// 不透明令牌只拥有 Arc，工作线程绝不持有 C 端指针。
pub struct Token(Arc<core::Cancellation>);

#[no_mangle]
pub extern "C" fn esr_cancel_new() -> *mut Token {
    Box::into_raw(Box::new(Token(Arc::default())))
}

/// # Safety
/// token 在并发的 render 和 cancel 都返回前必须保持有效。
#[no_mangle]
pub unsafe extern "C" fn esr_cancel(token: *const Token) {
    if let Some(t) = token.as_ref() {
        t.0.cancel();
    }
}

/// # Safety
/// 仅允许归还一次，且所有使用该指针的 C 调用必须已经结束。
#[no_mangle]
pub unsafe extern "C" fn esr_cancel_free(token: *mut Token) {
    if !token.is_null() {
        drop(Box::from_raw(token));
    }
}

/// # Safety
/// out 指向尚未持有结果的可写缓冲区。
#[no_mangle]
pub unsafe extern "C" fn esr_warmup(handle: u64, trusted: u32, out: *mut Buffer) -> i32 {
    respond(out, || {
        if trusted > 1 {
            return Err(Error::invalid("invalid mode"));
        }
        core::warmup(handle, trusted != 0)?;
        Ok(vec![])
    })
}

/// # Safety
/// 其余指针要求与 esr_render 一致。token 可以为空，非空时为单次请求独占。
#[no_mangle]
pub unsafe extern "C" fn esr_render_cancelable(
    handle: u64,
    option: *const c_char,
    len: usize,
    width: u32,
    height: u32,
    format: u32,
    trusted: u32,
    timeout_ms: u32,
    quality: u32,
    theme: *const c_char,
    background: *const c_char,
    token: *const Token,
    out: *mut Buffer,
) -> i32 {
    respond(out, || {
        if len > MAX_INPUT || option.is_null() || trusted > 1 {
            return Err(Error::invalid("invalid input"));
        }

        let cancel = token.as_ref().map(|t| t.0.clone());
        core::submit(handle, len, timeout_ms, cancel, || {
            let option = std::str::from_utf8(slice::from_raw_parts(option.cast(), len))
                .map_err(|_| Error::invalid("invalid UTF-8"))?
                .to_owned();
            let format = ["png", "jpeg", "svg"]
                .get(format as usize)
                .ok_or_else(|| Error::invalid("format"))?
                .to_string();
            Ok(Request {
                option,
                width,
                height,
                format,
                trusted: trusted != 0,
                timeout_ms,
                quality: quality.try_into().map_err(|_| Error::invalid("quality"))?,
                theme: string(theme)?,
                background: string(background)?,
            })
        })
    })
}
#[no_mangle]
pub extern "C" fn esr_destroy(handle: u64) {
    let _ = core::guard(|| {
        core::destroy(handle);
        Ok(())
    });
}
/// # Safety
/// 仅接收本库返回的缓冲区原件，禁止对结构体的副本重复释放。
#[no_mangle]
pub unsafe extern "C" fn esr_free(out: *mut Buffer) {
    if let Some(b) = out.as_mut() {
        if !b.data.is_null() {
            drop(Box::from_raw(ptr::slice_from_raw_parts_mut(b.data, b.len)));
        }
        b.data = ptr::null_mut();
        b.len = 0;
    }
}
