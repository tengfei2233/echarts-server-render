/* 模拟新增语言绑定。只依赖公开头文件，检查错误所有权和关闭语义。 */
#include "esr.h"
#include <assert.h>
#include <string.h>

static int abi_cases(void) {
    uint64_t engine = 0;
    EsrBuffer out = {0};
    const char *json = "{\"title\":{\"text\":\"sales\"}}";
    assert(esr_abi_version() == 1);
    assert(esr_create(1, 8, 128, NULL, &engine, &out) == ESR_OK);
    esr_free(&out);
    assert(esr_warmup(engine, 0, &out) == ESR_OK);
    esr_free(&out);
    assert(esr_render(engine, json, strlen(json), 640, 360, 2, 0, 60000, 90, "v5", NULL, &out) == ESR_OK);
    assert(out.len > 4 && !memcmp(out.data, "<svg", 4));
    esr_free(&out);
    assert(!out.data && !out.len);
    assert(esr_render(engine, "{", 1, 640, 360, 2, 0, 5000, 90, NULL, NULL, &out) == ESR_INVALID);
    assert(out.len > 0);
    esr_free(&out);
    /* 新入口保留原 ABI，预热和取消均沿用统一错误缓冲区。 */
    assert(esr_warmup(engine, 1, &out) == ESR_OK);
    esr_free(&out);
    EsrCancel *cancel = esr_cancel_new();
    assert(cancel != NULL);
    esr_cancel(cancel);
    esr_cancel(cancel);
    assert(esr_render_cancelable(engine, json, strlen(json), 640, 360, 2, 1, 5000, 90,
                                 NULL, NULL, cancel, &out) == ESR_TIMEOUT);
    esr_free(&out);
    esr_cancel_free(cancel);
    for (int i = 0; i < 12; ++i) {
        cancel = esr_cancel_new();
        int rc = esr_render_cancelable(engine, json, strlen(json), 160, 90, i % 3, i % 2, 60000,
                                      90, "v5", NULL, cancel, &out);
        assert(rc == ESR_OK && out.len > 0);
        esr_free(&out);
        esr_cancel_free(cancel);
    }
    esr_destroy(engine);
    assert(esr_warmup(engine, 0, &out) == ESR_CLOSED);
    esr_free(&out);
    assert(esr_render(engine, json, strlen(json), 640, 360, 2, 0, 5000, 90, NULL, NULL, &out) == ESR_CLOSED);
    esr_free(&out);
    return 0;
}

#ifndef ESR_TEST_NO_MAIN
int main(void) { return abi_cases(); }
#endif
