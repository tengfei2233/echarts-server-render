// Package echarts 在宿主进程内执行静态 ECharts 渲染。
// 使用 CGO 链接随模块分发的静态库，应用无需启动服务或安装 JavaScript 运行时。
package echarts

/*
#cgo linux,amd64 LDFLAGS: ${SRCDIR}/lib/linux_amd64/libesr.a -ldl -lpthread -lm
#cgo windows,amd64 LDFLAGS: ${SRCDIR}/lib/windows_amd64/libesr.a -lws2_32 -luserenv -lbcrypt -lntdll -ladvapi32 -lkernel32 -lmingwex -lmsvcrt -lwinpthread
#include "esr.h"
#include <stdlib.h>
*/
import "C"

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
	"time"
	"unsafe"
)

// Error.Code 对应公共 C 头文件的错误码，允许 errors.As 区分超时等情况。
type Error struct {
	Code    int
	Message string
}

func (e *Error) Error() string { return fmt.Sprintf("render (%d): %s", e.Code, e.Message) }

// Config 的零值使用自动线程数、256 个等待位置和每个 JS 堆 128 MiB。
type Config struct {
	Workers, Queue, MemoryMiB uint32
	Fonts                     string
}

// Options 指定单张图的参数。宽高、质量、超时的零值使用默认值。
type Options struct {
	Width, Height     uint32
	Format            string
	Quality           uint32
	Theme, Background string
	Timeout           time.Duration
}

// Engine 可被多个 goroutine 共享，禁止复制已启用的实例。
type Engine struct {
	id atomic.Uint64
	// 避免微小无指针对象的批量分配延迟该实例的回收。
	_ [16]byte
}

// consume 先拷贝 Rust 返回的二进制结果，再由 Rust 释放其原始分配。
func consume(code C.int32_t, b *C.EsrBuffer) ([]byte, error) {
	defer C.esr_free(b)
	if b.len > 1<<31-1 {
		return nil, fmt.Errorf("result too large")
	}
	data := C.GoBytes(unsafe.Pointer(b.data), C.int(b.len))
	if code != 0 {
		return nil, &Error{int(code), string(data)}
	}
	return data, nil
}

// NewEngine 创建独立线程池。调用者负责 Close。
func NewEngine(cfg Config) (*Engine, error) {
	if C.esr_abi_version() != 1 {
		return nil, fmt.Errorf("incompatible ABI")
	}
	if strings.ContainsRune(cfg.Fonts, 0) {
		return nil, fmt.Errorf("invalid fonts path")
	}
	if cfg.Queue == 0 {
		cfg.Queue = 256
	}
	if cfg.MemoryMiB == 0 {
		cfg.MemoryMiB = 128
	}
	fonts := C.CString(cfg.Fonts)
	defer C.free(unsafe.Pointer(fonts))
	var id C.uint64_t
	var out C.EsrBuffer
	rc := C.esr_create(C.uint32_t(cfg.Workers), C.uint32_t(cfg.Queue), C.uint32_t(cfg.MemoryMiB), fonts, &id, &out)
	if _, err := consume(rc, &out); err != nil {
		return nil, err
	}
	e := new(Engine)
	e.id.Store(uint64(id))
	// 仅作兜底，GC 时间不确定，业务仍应显式 Close。
	runtime.SetFinalizer(e, (*Engine).Close)
	return e, nil
}

// Close 幂等地注销引擎，已取得原生引用的调用可以完成。
func (e *Engine) Close() {
	if id := e.id.Swap(0); id != 0 {
		// 已显式关闭的对象无需再排队等待终结器。只有成功取走句柄的调用会进入此分支。
		runtime.SetFinalizer(e, nil)
		C.esr_destroy(C.uint64_t(id))
	}
}

// Warmup 在返回前等待每个工作线程完成指定模式初始化。
func (e *Engine) Warmup(trusted bool) error {
	defer runtime.KeepAlive(e)
	var out C.EsrBuffer
	var js C.uint32_t
	if trusted {
		js = 1
	}
	_, err := consume(C.esr_warmup(C.uint64_t(e.id.Load()), js, &out), &out)
	return err
}

func (e *Engine) call(option string, o Options, trusted bool, token *C.EsrCancel) ([]byte, error) {
	if len(option) > 8<<20 || strings.ContainsRune(o.Theme, 0) || strings.ContainsRune(o.Background, 0) {
		return nil, fmt.Errorf("invalid option or metadata")
	}
	if o.Width == 0 {
		o.Width = 1280
	}
	if o.Height == 0 {
		o.Height = 720
	}
	if o.Quality == 0 {
		o.Quality = 90
	}
	if o.Theme == "" {
		o.Theme = "v5"
	} else if o.Theme == "default" {
		o.Theme = ""
	}
	if o.Timeout == 0 {
		o.Timeout = 10 * time.Second
	}
	if o.Timeout < time.Millisecond || o.Timeout.Milliseconds() > 1<<32-1 {
		return nil, fmt.Errorf("invalid timeout")
	}
	var mode, js C.uint32_t
	switch o.Format {
	case "", "png":
	case "jpeg", "jpg":
		mode = 1
	case "svg":
		mode = 2
	default:
		return nil, fmt.Errorf("invalid format")
	}
	if trusted {
		js = 1
	}
	// C 接口按显式长度借用字节，复制发生在原生准入之后，不再额外分配 C 字符串。
	text := (*C.char)(unsafe.Pointer(unsafe.StringData(option)))
	theme := C.CString(o.Theme)
	defer C.free(unsafe.Pointer(theme))
	bg := C.CString(o.Background)
	defer C.free(unsafe.Pointer(bg))
	var out C.EsrBuffer
	rc := C.esr_render_cancelable(C.uint64_t(e.id.Load()), text, C.size_t(len(option)), C.uint32_t(o.Width), C.uint32_t(o.Height), mode, js, C.uint32_t(o.Timeout.Milliseconds()), C.uint32_t(o.Quality), theme, bg, token, &out)
	runtime.KeepAlive(option)
	return consume(rc, &out)
}

// execute 将取消传递给原生队列和 JS 中断处理器。原生调用的等待端
// 会被唤醒，无需为每个请求再启动一个等待结果的 goroutine。
func (e *Engine) execute(ctx context.Context, option string, o Options, trusted bool) ([]byte, error) {
	defer runtime.KeepAlive(e)
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	if ctx.Done() == nil {
		return e.call(option, o, trusted, nil)
	}

	// 上下文的截止时间由 AfterFunc 精确触发，不截断到毫秒，
	// 避免 DeadlineExceeded 和原生 Timeout 之间的毫秒舍入竞争。
	token := C.esr_cancel_new()
	done := make(chan struct{})
	stop := context.AfterFunc(ctx, func() {
		C.esr_cancel(token)
		close(done)
	})
	defer func() {
		// stop 返回 false 表示回调可能仍在使用指针，必须等待后才能释放。
		if !stop() {
			<-done
		}
		C.esr_cancel_free(token)
	}()
	data, err := e.call(option, o, trusted, token)
	if ctx.Err() != nil {
		return nil, ctx.Err()
	}
	return data, err
}

// Render 仅接收严格 JSON。
func (e *Engine) Render(ctx context.Context, option string, o Options) ([]byte, error) {
	return e.execute(ctx, option, o, false)
}

// RenderTrustedJS 执行可信 JS 对象表达式，禁止直接使用外部脚本。
func (e *Engine) RenderTrustedJS(ctx context.Context, option string, o Options) ([]byte, error) {
	return e.execute(ctx, option, o, true)
}

// RenderSVG 返回 UTF-8 SVG 文本。
func (e *Engine) RenderSVG(ctx context.Context, option string, o Options) (string, error) {
	o.Format = "svg"
	b, err := e.Render(ctx, option, o)
	return string(b), err
}

// RenderBatch 逐项提交，按输入顺序返回，遇到第一个错误即停止。
func (e *Engine) RenderBatch(ctx context.Context, options []string, o Options) ([][]byte, error) {
	images := make([][]byte, 0, len(options))
	for _, s := range options {
		b, err := e.Render(ctx, s, o)
		if err != nil {
			return nil, err
		}
		images = append(images, b)
	}
	return images, nil
}

// Save 从文件名推断编码，调用方控制保存路径。
func (e *Engine) Save(ctx context.Context, option, path string, o Options) error {
	o.Format = strings.TrimPrefix(strings.ToLower(filepath.Ext(path)), ".")
	if o.Format == "" {
		return fmt.Errorf("missing file extension")
	}
	data, err := e.Render(ctx, option, o)
	if err != nil {
		return err
	}
	return os.WriteFile(path, data, 0644)
}

var shared = sync.OnceValues(func() (*Engine, error) { return NewEngine(Config{}) })

// Render 在进程共享引擎中渲染 JSON。
func Render(ctx context.Context, option string, o Options) ([]byte, error) {
	e, err := shared()
	if err != nil {
		return nil, err
	}
	return e.Render(ctx, option, o)
}

// RenderTrustedJS 在共享引擎中执行可信 JS。
func RenderTrustedJS(ctx context.Context, option string, o Options) ([]byte, error) {
	e, err := shared()
	if err != nil {
		return nil, err
	}
	return e.RenderTrustedJS(ctx, option, o)
}
