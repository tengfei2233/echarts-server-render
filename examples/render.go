// 通过进程共享引擎生成静态 SVG。
package main

import (
	"context"
	echarts "github.com/tengfei2233/echarts-server-render/sdk/go/v3"
	"log"
	"os"
)

func main() {
	option := `{"title":{"text":"季度销量"},"series":[{"type":"pie","data":[1,2,3]}]}`
	data, err := echarts.Render(context.Background(), option, echarts.Options{Format: "svg"})
	if err != nil {
		log.Fatal(err)
	}
	if err = os.WriteFile("sales.svg", data, 0644); err != nil {
		log.Fatal(err)
	}
}
