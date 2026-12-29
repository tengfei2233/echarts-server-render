//! JNI 适配层。在当前 Java 调用线程完成 UTF-8 复制和异常转换。
//! 不把 JNIEnv 或局部引用传递到渲染线程，避免 GC 和线程归属问题。
use esr_core::{self as core, Config, Error, Request, Result};
use jni::{
    objects::{JByteArray, JClass, JObject, JString},
    sys::{jboolean, jbyteArray, jint, jlong},
    JNIEnv,
};
use std::ptr;

fn text(env: &mut JNIEnv, s: JString) -> Result<String> {
    env.get_string(&s)
        .map(Into::into)
        .map_err(|e| Error::invalid(e.to_string()))
}
fn report(env: &mut JNIEnv, e: Error) {
    // JVM 已经抛出的异常（如内存不足）不得被二次异常覆盖。
    if !env.exception_check().unwrap_or(true) {
        let _ = env.throw_new(
            "com/tengfei2233/echarts/RenderException",
            format!("{}:{}", e.0 as i32, e.1),
        );
    }
}
#[no_mangle]
pub extern "system" fn Java_com_tengfei2233_echarts_Native_create(
    mut env: JNIEnv,
    _class: JClass,
    workers: jint,
    queue: jint,
    memory: jint,
    fonts: JString,
) -> jlong {
    match core::guard(|| {
        core::create(Config {
            workers: workers as u32,
            capacity: queue as u32,
            memory_mib: memory as u32,
            fonts: text(&mut env, fonts)?,
        })
    }) {
        Ok(id) => id as jlong,
        Err(e) => {
            report(&mut env, e);
            0
        }
    }
}
#[no_mangle]
pub extern "system" fn Java_com_tengfei2233_echarts_Native_renderWithOwner(
    mut env: JNIEnv,
    _class: JClass,
    id: jlong,
    _owner: JObject,
    option: JByteArray,
    w: jint,
    h: jint,
    format: JString,
    trusted: jboolean,
    timeout: jint,
    quality: jint,
    theme: JString,
    background: JString,
) -> jbyteArray {
    let result = core::guard(|| {
        if timeout <= 0 {
            return Err(Error::invalid("invalid timeout"));
        }
        let len = env
            .get_array_length(&option)
            .map_err(|e| Error::invalid(e.to_string()))? as usize;
        // 仅在队列有名额且字节预算充足时复制 Java 数组。
        let bytes = core::submit(id as u64, len, timeout as u32, None, || {
            let bytes = env
                .convert_byte_array(option)
                .map_err(|e| Error::invalid(e.to_string()))?;
            let req = Request {
                option: String::from_utf8(bytes).map_err(|_| Error::invalid("invalid UTF-8"))?,
                width: w as u32,
                height: h as u32,
                format: text(&mut env, format)?,
                trusted: trusted != 0,
                timeout_ms: timeout as u32,
                quality: quality.try_into().map_err(|_| Error::invalid("quality"))?,
                theme: text(&mut env, theme)?,
                background: text(&mut env, background)?,
            };
            Ok(req)
        })?;
        env.byte_array_from_slice(&bytes)
            .map(|b| b.into_raw())
            .map_err(|e| Error::internal(e.to_string()))
    });
    match result {
        Ok(a) => a,
        Err(e) => {
            report(&mut env, e);
            ptr::null_mut()
        }
    }
}
#[no_mangle]
pub extern "system" fn Java_com_tengfei2233_echarts_Native_destroy(
    _env: JNIEnv,
    _class: JClass,
    id: jlong,
) {
    let _ = core::guard(|| {
        core::destroy(id as u64);
        Ok(())
    });
}

#[no_mangle]
pub extern "system" fn Java_com_tengfei2233_echarts_Native_warmupWithOwner(
    mut env: JNIEnv,
    _class: JClass,
    id: jlong,
    _owner: JObject,
    trusted: jboolean,
) {
    if let Err(e) = core::guard(|| core::warmup(id as u64, trusted != 0)) {
        report(&mut env, e);
    }
}

/// 类加载器卸载前必须先停止所有 Rust 工作线程，不能让它们继续执行即将卸载的代码。
#[no_mangle]
pub extern "system" fn JNI_OnUnload(_vm: *mut jni::sys::JavaVM, _reserved: *mut std::ffi::c_void) {
    let _ = core::guard(|| {
        core::shutdown_library();
        Ok(())
    });
}
