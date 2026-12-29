// 从当前目录读取已审核的 sales.js，生成 sales.svg、sales.png 和 sales.jpg。
package main

import (
	"context"
	"errors"
	"log"
	"os"
	"sync"
	"time"

	echarts "github.com/tengfei2233/echarts-server-render/sdk/go/v3"
)

func main() {
	if err := run(); err != nil {
		var renderErr *echarts.Error
		switch {
		case errors.Is(err, context.Canceled), errors.Is(err, context.DeadlineExceeded):
			log.Fatal("请求取消或超时 ", err)
		case errors.As(err, &renderErr):
			log.Fatalf("渲染错误码 %d，%s", renderErr.Code, renderErr.Message)
		default:
			log.Fatal(err)
		}
	}
}

func run() error {
	option := `{"title":{"text":"季度销量"},"series":[{"type":"pie","data":[120,180,150,220]}]}`
	template, err := os.ReadFile("sales.js")
	if err != nil {
		return err
	}
	e, err := echarts.NewEngine(echarts.Config{Workers: 2, Queue: 32, MemoryMiB: 128})
	if err != nil {
		return err
	}
	// 在 run 返回时执行清理。不要在这里调用 log.Fatal 跳过 defer。
	defer e.Close()
	for _, trusted := range []bool{false, true} {
		if err := e.Warmup(trusted); err != nil {
			return err
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	// 两个调用共享引擎，各写自己的结果。等待所有调用结束后再检查错误。
	var wg sync.WaitGroup
	var svg string
	var jpg []byte
	var svgErr, jpgErr error
	wg.Add(2)
	go func() {
		defer wg.Done()
		svg, svgErr = e.RenderSVG(ctx, option, echarts.Options{Width: 960, Height: 540})
	}()
	go func() {
		defer wg.Done()
		jpg, jpgErr = e.RenderTrustedJS(ctx, string(template), echarts.Options{
			Width: 960, Height: 540, Format: "jpeg", Quality: 85, Background: "#ffffff",
		})
	}()
	wg.Wait()
	if svgErr != nil {
		return svgErr
	}
	if jpgErr != nil {
		return jpgErr
	}
	if err = os.WriteFile("sales.svg", []byte(svg), 0644); err != nil {
		return err
	}
	if err = os.WriteFile("sales.jpg", jpg, 0644); err != nil {
		return err
	}
	return e.Save(ctx, option, "sales.png", echarts.Options{})
}
