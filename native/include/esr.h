#ifndef ECHARTS_SERVER_RENDER_H
#define ECHARTS_SERVER_RENDER_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
/* ABI 1. Input strings are borrowed UTF-8. Font directory, theme and background
 * are NUL-terminated. Option has explicit length. Use NULL for empty strings.
 * Every call writes an owned result (including errors) to a fresh out buffer.
 * Copy it and call esr_free once. Do not free data with a host allocator. */
typedef struct { uint8_t *data; size_t len; } EsrBuffer;
enum { ESR_OK, ESR_INVALID, ESR_SCRIPT, ESR_TIMEOUT, ESR_BUSY, ESR_CLOSED, ESR_RASTER, ESR_INTERNAL };
uint32_t esr_abi_version(void);
int32_t esr_create(uint32_t workers, uint32_t queue, uint32_t memory_mib,
                   const char *fonts, uint64_t *handle, EsrBuffer *out);
/* format: 0 PNG, 1 JPEG, 2 SVG. trusted: 0 JSON, 1 trusted JS expression. */
int32_t esr_render(uint64_t handle, const char *option, size_t len,
                   uint32_t width, uint32_t height, uint32_t format,
                   uint32_t trusted, uint32_t timeout_ms, uint32_t quality,
                   const char *theme, const char *background, EsrBuffer *out);
/* Optional ABI 1 extensions. Warm each worker in the requested mode. */
int32_t esr_warmup(uint64_t handle, uint32_t trusted, EsrBuffer *out);
/* One token per request. Cancellation reports ESR_TIMEOUT. Keep the token alive
 * until BOTH cancel and render have returned, then free exactly once. */
typedef struct EsrCancel EsrCancel;
EsrCancel *esr_cancel_new(void);
void esr_cancel(const EsrCancel *token);
void esr_cancel_free(EsrCancel *token);
int32_t esr_render_cancelable(uint64_t handle, const char *option, size_t len,
                   uint32_t width, uint32_t height, uint32_t format,
                   uint32_t trusted, uint32_t timeout_ms, uint32_t quality,
                   const char *theme, const char *background, const EsrCancel *token, EsrBuffer *out);
void esr_destroy(uint64_t handle);
void esr_free(EsrBuffer *buffer);
#ifdef __cplusplus
}
#endif
#endif
