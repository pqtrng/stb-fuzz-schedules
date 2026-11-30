# Runs inside the AFL++ container (see README). Binaries are Linux ELF.

BUILD   := build
STB_DIR := third_party/stb
STB_H   := $(STB_DIR)/stb_image.h
SEEDS   := $(wildcard seeds/*.png)

AFL_CC  := afl-clang-fast
CC      := clang
# No -O here: afl-clang-fast picks its own default optimisation level.
CFLAGS  := -Wall -Wextra -I $(STB_DIR)

.PHONY: all check clean fuzz_read fuzz_persistent read_image

all: fuzz_read fuzz_persistent read_image

# Short names: `make fuzz_read` etc.
fuzz_read: $(BUILD)/fuzz_read
fuzz_persistent: $(BUILD)/fuzz_persistent
read_image: $(BUILD)/read_image

$(STB_H):
	@echo "error: $(STB_H) not found (submodule not checked out). Run:" >&2
	@echo "    git submodule update --init" >&2
	@exit 1

$(BUILD):
	mkdir -p $@

# File-mode harness (baseline): input path via argv, run with @@.
$(BUILD)/fuzz_read: harness/read_image.c $(STB_H) | $(BUILD)
	AFL_USE_ASAN=1 $(AFL_CC) $(CFLAGS) $< -o $@

# Persistent + shared-memory harness: same build, different source.
$(BUILD)/fuzz_persistent: harness/fuzz_persistent.c $(STB_H) | $(BUILD)
	AFL_USE_ASAN=1 $(AFL_CC) $(CFLAGS) $< -o $@

# Plain clang + ASan, no AFL instrumentation: replays crash files by hand.
$(BUILD)/read_image: harness/read_image.c $(STB_H) | $(BUILD)
	$(CC) $(CFLAGS) -fsanitize=address -g $< -o $@

# Every seed must decode with exit code 0 and no sanitizer report.
check: $(BUILD)/read_image
	@test -n "$(SEEDS)" || { echo "FAIL: no seeds in seeds/" >&2; exit 1; }
	@fail=0; \
	for s in $(SEEDS); do \
		if $(BUILD)/read_image "$$s" 2> $(BUILD)/check.stderr \
			&& ! grep -q 'Sanitizer' $(BUILD)/check.stderr; then \
			echo "ok   $$s"; \
		else \
			echo "FAIL $$s"; cat $(BUILD)/check.stderr; fail=1; \
		fi; \
	done; \
	rm -f $(BUILD)/check.stderr; \
	test $$fail -eq 0 && echo "check: $(words $(SEEDS)) seeds ok"

# Only build/. Never touches out*/ (measurement results).
clean:
	rm -rf $(BUILD)
