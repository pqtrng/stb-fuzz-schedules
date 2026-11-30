#include <stdlib.h>
#include <string.h>
#include <unistd.h> /* read(): used by __AFL_FUZZ_TESTCASE_LEN fallback path */
#define STB_IMAGE_IMPLEMENTATION
#include "stb_image.h"

__AFL_FUZZ_INIT();

int main(void) {
    unsigned char *shared = __AFL_FUZZ_TESTCASE_BUF;

    while (__AFL_LOOP(1000)) {
        int len = __AFL_FUZZ_TESTCASE_LEN;
        if (len <= 0)
            continue;

        /* Exact-size copy so ASan catches reads past the end of the input;
         * the shared buffer is larger than len and would hide them. */
        unsigned char *buf = malloc((size_t)len);
        if (buf == NULL)
            continue;
        memcpy(buf, shared, (size_t)len);

        int x, y, channels;
        unsigned char *pixels = stbi_load_from_memory(buf, len, &x, &y, &channels, 0);

        if (pixels != NULL) {
            stbi_image_free(pixels);
        }
        free(buf);
    }

    return 0;
}
