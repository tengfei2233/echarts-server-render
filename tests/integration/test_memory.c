/*
 * Linux 内存回归入口。调用侧线程完全退出后再统计泄漏，确保线程局部的
 * Rust 同步原语也跑完析构。可在 Valgrind 下直接运行这个程序。
 */
#include <pthread.h>
#include <assert.h>
#define ESR_TEST_NO_MAIN
#include "test_abi.c"

static void *run_cases(void *data) {
    assert(abi_cases() == 0);
    return data;
}

int main(void) {
    pthread_t caller;
    assert(pthread_create(&caller, NULL, run_cases, NULL) == 0);
    assert(pthread_join(caller, NULL) == 0);
    return 0;
}
