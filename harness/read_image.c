#include <stdio.h>
#include <stdlib.h>
#define STB_IMAGE_IMPLEMENTATION
#include "stb_image.h"

int main(int argc, char **argv) {
    if (argc < 2)
        return 0;

    const char *path = argv[1];

    FILE *f = fopen(path, "rb");
    if (f == NULL) {
        return 0;
    }

    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        return 0;
    }

    long size = ftell(f);
    if (size <= 0 || size > 0x7fffffffL) {
        fclose(f);
        return 0;
    }

    if (fseek(f, 0, SEEK_SET) != 0) {
        fclose(f);
        return 0;
    }

    unsigned char *buf = malloc((size_t)size);
    if (buf == NULL) {
        fclose(f);
        return 0;
    }

    size_t got = fread(buf, 1, (size_t)size, f);
    fclose(f);
    if (got != (size_t)size) {
        free(buf);
        return 0;
    }

    int x, y, channels;
    unsigned char *pixels = stbi_load_from_memory(buf, (int)size, &x, &y, &channels, 0);

    if (pixels != NULL) {
        stbi_image_free(pixels);
    }
    free(buf);

    return 0;
}
