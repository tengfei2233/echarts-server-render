# C 调用与新语言绑定

[返回首页](../../README.md) · [公共头文件](../../native/include/esr.h) · [C 集成测试](../../tests/integration/test_abi.c) · [参数与错误码](options.md)

需要从 C、C++ 或其他支持 FFI 的语言调用时，可通过公共 C ABI 复用同一内核。以下示例使用 ABI 1 和当前版本新增的预热接口。

## 1. 准备头文件和库

Linux x86_64 可以直接使用 Go 离线包附带的 `esr.h` 与 `libesr.a`。该静态库由 Rust 构建，C 调用者无需安装 Go。假设压缩包位于 `dist/`。

```bash
mkdir -p build/c-demo
cd build/c-demo
tar -xzf ../../dist/echarts-server-render-go.tar.gz
```

只有源码时，可在仓库根目录运行 `python3 scripts/native.py`。生成的 C 动态库位于 `sdk/python/echarts_renderer/`，Linux 文件名为 `libesr.so`，Windows 文件名为 `esr.dll`。公共头文件位于 `native/include/`。使用与头文件配套的库，不要将 JNI 库用作 C 入口。

## 2. 渲染一个 SVG 文件

在 `build/c-demo/` 保存以下代码为 `sales.c`。输出缓冲区只有指针和长度，不保证字符串以 NUL 结尾，写文件和读取错误信息都要使用 `out.len`。

```c
#include "esr.h"
#include <stdio.h>

int main(void) {
    const char json[] = "{\"title\":{\"text\":\"季度销量\"},"
                        "\"series\":[{\"type\":\"pie\",\"data\":[120,180,150,220]}]}";
    uint64_t handle = 0;
    EsrBuffer out = {0};
    int status = 1;
    if (esr_abi_version() != 1) {
        fputs("ABI version mismatch\n", stderr);
        return 1;
    }

    int32_t rc = esr_create(2, 32, 128, NULL, &handle, &out);
    if (rc != ESR_OK) goto failed;
    esr_free(&out);

    rc = esr_warmup(handle, 0, &out);
    if (rc != ESR_OK) goto failed;
    esr_free(&out);

    // 格式 2 为 SVG，模式 0 为普通 JSON，超时 5000 毫秒。
    rc = esr_render(handle, json, sizeof(json) - 1, 960, 540,
                    2, 0, 5000, 90, "v5", NULL, &out);
    if (rc != ESR_OK) goto failed;
    FILE *file = fopen("sales.svg", "wb");
    if (!file) {
        perror("sales.svg");
        goto cleanup;
    }
    size_t written = fwrite(out.data, 1, out.len, file);
    int closed = fclose(file);
    if (written == out.len && closed == 0) status = 0;
    goto cleanup;

failed:
    fprintf(stderr, "esr error %d ", (int)rc);
    if (out.len) fwrite(out.data, 1, out.len, stderr);
    fputc('\n', stderr);
cleanup:
    esr_free(&out);
    if (handle) esr_destroy(handle);
    return status;
}
```

用 Linux x86_64 的 GCC 编译运行。成功后在当前目录找到 `sales.svg`。

```bash
gcc -std=c11 -Wall -Wextra -Iecharts-go sales.c echarts-go/lib/linux_amd64/libesr.a -ldl -lpthread -lm -o sales
./sales
```

## 3. 实现其他语言的绑定

| 调用 | 参数约定 |
|---|---|
| `esr_create` | 线程数、排队容量、每个 JS 堆的 MiB 限制、字体目录、句柄输出、结果缓冲。默认配置对应 `0, 256, 128, NULL` |
| `esr_warmup` | 模式 0 为 JSON，1 为可信 JS。按需调用，等待所有线程完成初始化 |
| `esr_render` | option 使用 UTF-8 字节长度，格式 0、1、2 依次为 PNG、JPEG、SVG。必须明确传入正宽高、超时毫秒数和 1～100 的质量值 |
| `esr_free` | 成功和失败都必须调用一次。若宿主要长期保留结果，先复制内容再释放原件 |
| `esr_destroy` | 注销引擎并等待工作线程退出。句柄是 64 位编号，不能作为地址解引用 |

输入中的字体目录、主题和背景色用 NUL 结尾，`NULL` 等价于空串。传 `"v5"` 使用兼容主题。`EsrBuffer.len` 对应 `size_t`，`data` 对应字节指针。每次并发调用独占一个缓冲结构。不要复制结构后分别释放，也不要使用宿主分配器释放 Rust 的内存。

需要从其他线程取消时，先调用 `esr_cancel_new()` 创建单次请求独占的令牌，使用 `esr_render_cancelable` 提交。另一个线程可调用 `esr_cancel(token)`，取消结果对应 `ESR_TIMEOUT`。确认提交调用和所有取消回调都已经返回后，再调用一次 `esr_cancel_free(token)`。如果取消和成功同时发生，调用方也可能已经拿到正常结果。

新绑定可参考 [Python 的缓冲区释放](../../sdk/python/echarts_renderer/__init__.py) 和 [Go 的取消回调与令牌释放](../../sdk/go/echarts.go)。预热和取消是新增符号，兼容早期 ABI 1 库的绑定还应检查目标符号是否存在。
