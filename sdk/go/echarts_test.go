package echarts

import (
	"bytes"
	"context"
	"fmt"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"os"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"
)

const fixture = `{"title":{"text":"测试"},"series":[{"type":"pie","data":[42,7]}]}`

func TestFormats(t *testing.T) {
	ctx := context.Background()
	for _, ext := range []string{"png", "jpeg"} {
		b, err := Render(ctx, fixture, Options{Width: 480, Height: 320, Format: ext})
		if err != nil {
			t.Fatal(err)
		}
		im, kind, err := image.Decode(bytes.NewReader(b))
		if err != nil || kind != ext || im.Bounds().Dx() != 480 || im.Bounds().Dy() != 320 {
			t.Fatal(ext, err)
		}
	}
	js, err := os.ReadFile("testdata/gradient.js")
	if err != nil {
		t.Fatal(err)
	}
	o := Options{Format: "svg"}
	if _, err = Render(ctx, string(js), o); err == nil {
		t.Error("accepted JS as JSON")
	}
	b, err := RenderTrustedJS(ctx, string(js), o)
	if err != nil || !bytes.Contains(b, []byte("linearGradient")) {
		t.Fatal(err)
	}
}

func TestConcurrent(t *testing.T) {
	e, err := NewEngine(Config{Workers: 4})
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err = e.Render(ctx, fixture, Options{}); err != context.Canceled {
		t.Fatal(err)
	}
	var g sync.WaitGroup
	for i := 0; i < 40; i++ {
		g.Add(1)
		go func() {
			defer g.Done()
			title := fmt.Sprintf("task-%d-end", i)
			svg, err := e.RenderSVG(context.Background(), strings.ReplaceAll(fixture, "测试", title), Options{})
			if err != nil || !strings.Contains(svg, title) {
				t.Error(title, err)
			}
		}()
	}
	g.Wait()
	e.Close()
	e.Close()
	if _, err = e.Render(context.Background(), fixture, Options{}); err == nil {
		t.Error("closed engine")
	}
}

// 已经进入原生层的请求被取消后，不能再独占 worker 直到原始超时。
func TestCancelRunningAndQueued(t *testing.T) {
	e, err := NewEngine(Config{Workers: 1, Queue: 2})
	if err != nil {
		t.Fatal(err)
	}
	defer e.Close()
	for _, mode := range []bool{false, true} {
		if err = e.Warmup(mode); err != nil {
			t.Fatal(err)
		}
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	go func() {
		_, err := e.RenderTrustedJS(ctx, "(()=>{for(;;){}})()", Options{Format: "svg", Timeout: 6 * time.Second})
		done <- err
	}()
	// 用一个已预热的轻量任务探测线程确实被占用，再测试排队中取消。
	end := time.Now().Add(2 * time.Second)
	for {
		p, stop := context.WithTimeout(context.Background(), 80*time.Millisecond)
		_, err = e.RenderSVG(p, fixture, Options{})
		stop()
		if err == context.DeadlineExceeded {
			break
		}
		if err != nil || time.Now().After(end) {
			t.Fatalf("worker not occupied: %v", err)
		}
	}
	cancel()
	if err = <-done; err != context.Canceled {
		t.Fatalf("cancel: %v", err)
	}
	if _, err = e.RenderSVG(context.Background(), fixture, Options{Timeout: time.Second}); err != nil {
		t.Fatalf("cancel did not unblock worker: %v", err)
	}
}

func TestCancelCompletionRace(t *testing.T) {
	e, err := NewEngine(Config{Workers: 2, Queue: 64})
	if err != nil {
		t.Fatal(err)
	}
	defer e.Close()
	if err = e.Warmup(false); err != nil {
		t.Fatal(err)
	}
	var g sync.WaitGroup
	for i := 0; i < 48; i++ {
		g.Add(1)
		go func(i int) {
			defer g.Done()
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			timer := time.AfterFunc(time.Duration(i%12)*time.Millisecond, cancel)
			defer timer.Stop()
			_, err := e.RenderSVG(ctx, fixture, Options{})
			if err != nil && err != context.Canceled {
				t.Error(err)
			}
		}(i)
	}
	g.Wait()
	if _, err := e.RenderSVG(context.Background(), fixture, Options{}); err != nil {
		t.Fatal(err)
	}
}

// 返回编号而不返回 Engine，使实例不可达。只在测试中借此确认原生注册表已注销。
func forgotten(t *testing.T) uint64 {
	t.Helper()
	e, err := NewEngine(Config{Workers: 1})
	if err != nil {
		t.Fatal(err)
	}
	return e.id.Load()
}

func TestForgottenEngineIsReclaimed(t *testing.T) {
	var probe Engine
	probe.id.Store(forgotten(t))
	defer probe.Close()
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		runtime.GC()
		_, err := probe.RenderSVG(context.Background(), "{}", Options{})
		if code, ok := err.(*Error); ok && code.Code == 5 {
			return
		}
		if err != nil {
			t.Fatal(err)
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatal("native handle still registered")
}
