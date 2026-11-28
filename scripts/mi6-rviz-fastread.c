/* Process-local VirtualGL GL backend adapter for the Adreno 540/Mesa path.
 * Keep BGRA API output unchanged, but read matching RGBA pixels from the GPU
 * and swap red/blue in normal CPU memory. Never preload into the desktop.
 */
#define _GNU_SOURCE
#include <GL/gl.h>
#include <GL/glx.h>
#include <dlfcn.h>
#include <link.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef __aarch64__
#include <arm_neon.h>
#endif

static pthread_once_t once = PTHREAD_ONCE_INIT;
static void (*real_read)(GLint, GLint, GLsizei, GLsizei, GLenum, GLenum, void *);
static void (*real_get)(GLenum, GLint *);
static __GLXextFuncPtr (*real_proc)(const GLubyte *);
static int enabled;

static void init(void)
{
    /* VirtualGL's optional dlopen interposer redirects app requests for libGL.
     * Resolve the real library in the existing namespace without that hook. */
    void *gl = dlmopen(LM_ID_BASE, "libGL.so.1", RTLD_NOW | RTLD_LOCAL);
    if (gl) {
        real_read = dlsym(gl, "glReadPixels");
        real_get = dlsym(gl, "glGetIntegerv");
        real_proc = dlsym(gl, "glXGetProcAddressARB");
    }
    if (!real_read || !real_get || !real_proc) {
        fprintf(stderr, "[Mi6 readback] Cannot resolve system OpenGL backend.\n");
        abort();
    }
    const char *value = getenv("MI6_RVIZ_FAST_READBACK");
    enabled = value && strcmp(value, "1") == 0;
    if (enabled)
        fprintf(stderr, "[Mi6 readback] BGRA output via native RGBA read + CPU channel swap enabled.\n");
}

void glReadPixels(GLint x, GLint y, GLsizei w, GLsizei h,
                  GLenum format, GLenum type, void *data)
{
    pthread_once(&once, init);
    if (enabled && format == GL_BGRA && type == GL_UNSIGNED_BYTE && data && w > 0 && h > 0) {
        GLint pbo = 0, row_length = 0, skip_rows = 0, skip_pixels = 0, align = 4;
        real_get(GL_PIXEL_PACK_BUFFER_BINDING, &pbo);
        real_get(GL_PACK_ROW_LENGTH, &row_length);
        real_get(GL_PACK_SKIP_ROWS, &skip_rows);
        real_get(GL_PACK_SKIP_PIXELS, &skip_pixels);
        real_get(GL_PACK_ALIGNMENT, &align);
        /* Unhandled layouts retain their original driver implementation. */
        if (!pbo && !row_length && !skip_rows && !skip_pixels &&
            (align == 1 || align == 2 || align == 4 || align == 8)) {
            real_read(x, y, w, h, GL_RGBA, type, data);
            size_t stride = ((size_t)w * 4 + align - 1) & ~((size_t)align - 1);
            for (GLsizei row = 0; row < h; ++row) {
                unsigned char *p = (unsigned char *)data + row * stride;
                GLsizei col = 0;
#ifdef __aarch64__
                const uint8_t order[16] = {2,1,0,3,6,5,4,7,10,9,8,11,14,13,12,15};
                uint8x16_t index = vld1q_u8(order);
                for (; col + 4 <= w; col += 4, p += 16)
                    vst1q_u8(p, vqtbl1q_u8(vld1q_u8(p), index));
#endif
                for (; col < w; ++col, p += 4) {
                    unsigned char r = p[0]; p[0] = p[2]; p[2] = r;
                }
            }
            return;
        }
    }
    real_read(x, y, w, h, format, type, data);
}

__GLXextFuncPtr glXGetProcAddressARB(const GLubyte *name)
{
    pthread_once(&once, init);
    if (strcmp((const char *)name, "glReadPixels") == 0)
        return (__GLXextFuncPtr)glReadPixels;
    return real_proc(name);
}

__GLXextFuncPtr glXGetProcAddress(const GLubyte *name)
{
    return glXGetProcAddressARB(name);
}
