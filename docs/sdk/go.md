# Go SDK 使用指南

[返回首页](../../README.md) · [完整示例](../../examples/reports/main.go) · [参数与错误码](options.md)

支持 Go 1.22+，目标平台为 `linux/amd64` 和 `windows/amd64`。应用编译时需要启用 CGO，并使用目标平台的 C 编译器。Linux 使用 GCC，Windows 使用 64 位 MinGW-w64。发行包已包含静态库，应用开发者无需安装 Rust 或单独启动渲染服务。

## 1. 新建一个可运行的应用

正式发布后在新目录执行下列命令。已有 Go 项目只需执行最后一行，然后使用下方的 main.go。模块名中的 `/v3` 需要保留。从离线切换回公开包时，请移除原有的本地 `replace`。

```bash
mkdir go-demo
cd go-demo
go mod init example.com/sales
go get github.com/tengfei2233/echarts-server-render/sdk/go/v3@v3.0.0
```

### 离线安装

如选择离线包，请从仓库根目录执行以下命令。若只拿到 Go 压缩包，将它放在当前目录的 `dist/` 下即可。请使用新的演示目录，以免覆盖已有的 `go.mod`。

```bash
mkdir -p build/go-demo
cd build/go-demo
tar -xzf ../../dist/echarts-server-render-go.tar.gz
go mod init example.com/sales
go mod edit -require=github.com/tengfei2233/echarts-server-render/sdk/go/v3@v3.0.0
go mod edit -replace=github.com/tengfei2233/echarts-server-render/sdk/go/v3=./echarts-go
```

已有应用可以在 `go.mod` 所在目录解包并执行最后两行。`replace` 指向包含 SDK 自己的 `go.mod`、`esr.h` 和 `lib/` 的目录。请保留完整目录结构，构建机也要有此路径。

### 生成图片

在当前演示目录中创建 `main.go`。

```go
package main

import (
    "context"
    "log"
    "os"

    echarts "github.com/tengfei2233/echarts-server-render/sdk/go/v3"
)

func main() {
    option := `{"title":{"text":"季度销量"},"series":[{"type":"pie","data":[120,180,150,220]}]}`
    png, err := echarts.Render(context.Background(), option, echarts.Options{
        Width: 960, Height: 540, Format: "png",
    })
    if err != nil {
        log.Fatal(err)
    }
    if err := os.WriteFile("sales.png", png, 0644); err != nil {
        log.Fatal(err)
    }
}
```

Linux 下运行 `CGO_ENABLED=1 go run .`，当前目录会生成 960×540 的 `sales.png`。Windows PowerShell 下先执行 `$env:CGO_ENABLED="1"`，再运行 `go run .`。需要交付可执行文件时，在相同环境使用 `go build .`。

## 2. 选择共享入口或独立实例

包级函数只有 `echarts.Render` 和 `echarts.RenderTrustedJS`，共享默认引擎。需要控制并发、预热、写文件、获取 SVG 字符串或批量调用时，使用 `*echarts.Engine`。

下面的函数可以放入上面的 `main.go`，并在导入列表补上 `"time"`。一次性任务可以在函数结束时关闭实例，常驻服务应把创建和预热移到服务启动阶段。

```go
func export(ctx context.Context, option string) error {
    e, err := echarts.NewEngine(echarts.Config{
        Workers: 2, Queue: 32, MemoryMiB: 128, Fonts: "",
    })
    if err != nil {
        return err
    }
    defer e.Close()
    if err := e.Warmup(false); err != nil {
        return err
    }
    opts := echarts.Options{
        Width: 960, Height: 540, Timeout: 5 * time.Second,
        Format: "jpeg", Quality: 85, Background: "#ffffff", Theme: "v5",
    }
    if err := e.Save(ctx, option, "sales.jpg", opts); err != nil {
        return err
    }
    svg, err := e.RenderSVG(ctx, option, opts)
    if err != nil {
        return err
    }
    return os.WriteFile("sales.svg", []byte(svg), 0644)
}
```

| 方法 | 行为 |
|---|---|
| `e.Render(ctx, json, opts)` | 返回 `([]byte, error)`，普通入口只收 JSON 字符串 |
| `e.RenderSVG(ctx, json, opts)` | 返回 `(string, error)`，强制使用 SVG，保留宽高等参数 |
| `e.Save(ctx, json, path, opts)` | 返回 `error`，路径后缀覆盖 `opts.Format` |
| `e.RenderBatch(ctx, []string{a, b}, opts)` | 返回 `([][]byte, error)`，逐项按序提交，首个失败返回 `nil, err` |
| `e.RenderTrustedJS(ctx, js, opts)` | 返回 `([]byte, error)`，只用于可信表达式，支持函数和渐变 |
| `e.Warmup(false)` / `e.Warmup(true)` | 分别预热普通 JSON 和可信 JS，返回 `error` |
| `e.Close()` | 停止接单并等待原生线程退出，可以重复调用 |

`echarts.Config{}` 和 `echarts.Options{}` 均可直接使用。`Width`、`Height`、`Quality` 和 `Timeout` 的零值采用默认值。`Format` 可用 `"png"`、`"jpeg"`、`"jpg"`、`"svg"`。`Theme: ""` 表示 v5。要使用 ECharts 当前默认主题，显式传 `"default"`。

## 3. 超时和错误处理

在文件导入列表中加入 `"errors"` 和 `"time"`。下面的函数接收服务已有的引擎和请求上下文。

```go
func renderRequest(parent context.Context, e *echarts.Engine, option string) ([]byte, error) {
    ctx, cancel := context.WithTimeout(parent, 3*time.Second)
    defer cancel()
    data, err := e.Render(ctx, option, echarts.Options{Timeout: 2 * time.Second})
    if err == nil {
        return data, nil
    }
    var re *echarts.Error
    switch {
    case errors.Is(err, context.Canceled), errors.Is(err, context.DeadlineExceeded):
        return nil, err
    case errors.As(err, &re) && re.Code == 4:
        log.Print("渲染队列已满")
    case errors.As(err, &re) && re.Code == 3:
        log.Print("渲染引擎超时")
    }
    return nil, err
}
```

`Options.Timeout` 是原生单张任务的预算，单位为 `time.Duration`，最小非零值为 1 毫秒。`context` 控制整个调用链，外部取消会通知排队任务和 JS 中断处理器。若在批量方法中使用带截止时间的上下文，整批共享该截止时间。部分参数错误和文件错误是普通的 `error`，不要假定所有错误都可以转换为 `*echarts.Error`。

## 4. 并发导出与渐变

多个 goroutine 可以共享同一个 `*echarts.Engine`。不要按值复制引擎。先等待所有任务返回，再调用 `Close`。模板用 `os.ReadFile` 读取后，通过 `e.RenderTrustedJS(ctx, string(template), opts)` 渲染并自行写出图片。避免对未审核的表达式调用此方法。

[完整示例](../../examples/reports/main.go)并发渲染普通 SVG 和渐变 JPEG，同时演示预热、超时、错误分类和 PNG 文件导出。从仓库根目录执行以下命令。

```bash
mkdir -p build/go
cp examples/reports/main.go examples/reports/sales.js build/go/
cd build/go
tar -xzf ../../dist/echarts-server-render-go.tar.gz
go mod init example.com/report
go mod edit -require=github.com/tengfei2233/echarts-server-render/sdk/go/v3@v3.0.0
go mod edit -replace=github.com/tengfei2233/echarts-server-render/sdk/go/v3=./echarts-go
CGO_ENABLED=1 go run .
```

若编译时报找不到包或静态库，检查 `go env GOOS GOARCH CGO_ENABLED CC`、`go.mod` 中的本地路径及 `echarts-go/lib/<平台>_amd64/libesr.a`。源码检出目录中的静态库由构建脚本生成，直接使用发行包可省去这个步骤。
