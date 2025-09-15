# Build instructions

1. Follow the main build instruction first to build `aws-c-common`.
2. Run the following from the root
```
cd seahorn
cmake .
```
- This builds all the constants needed by the tests, such as `MAX_BUFFER_SIZE`. A `config.h` will generate as a result in `seahorn/include`.
3. Go into any clone of SeaHorn and add the following to `include/seahorn/seahorn.h`

```c
#ifndef MAX_BUFFER_SIZE
#define MAX_BUFFER_SIZE 10
#endif

#ifndef MAX_LINKED_LIST_ITEM_ALLOCATION_SIZE
#define MAX_LINKED_LIST_ITEM_ALLOCATION_SIZE 5
#endif

#ifndef MAX_INITIAL_ITEM_ALLOCATION_FUZZ
#define MAX_INITIAL_ITEM_ALLOCATION_FUZZ 10
#endif

#ifndef MAX_STRING_LEN
#define MAX_STRING_LEN 16
#endif

#ifndef KLEE_MAX_SIZE
#define KLEE_MAX_SIZE 3
#endif

#ifndef MAX_ITEM_SIZE
#define MAX_ITEM_SIZE 2
#endif

#ifndef MAX_ITEM_SIZE_FUZZ
#define MAX_ITEM_SIZE_FUZZ 256
#endif

#ifndef MAX_INITIAL_ITEM_ALLOCATION
#define MAX_INITIAL_ITEM_ALLOCATION 9223372036854775808ULL
#endif

#ifndef MAX_TABLE_SIZE
#define MAX_TABLE_SIZE 4
#endif

#ifndef MAX_PRIORITY_QUEUE_ITEMS
#define MAX_PRIORITY_QUEUE_ITEMS 5
#endif

#ifndef MAX_HEAP_HEIGHT
#define MAX_HEAP_HEIGHT 3
#endif
```
4. Go into run.py (in this folder) and modify these user-specific constants to point to where they are actually located.
```py
# The clone of SeaHorn mentioned earlier with the modified seahorn.h
SEAHORN_INCLUDE = Path("~/seahorn/include").expanduser()

CLANG_PATHS = {
    14: Path("/usr/bin/clang-14"),
    15: Path("/home/k323lee/llvm-project/build/bin/clang-15"),
}

SEADSA_PATHS = {
    14: Path("/home/k323lee/sea-dsa-14/build/run/bin/seadsa"),
    15: Path("/home/k323lee/sea-dsa/build/run/bin/seadsa"),
}
```

These steps are untested. If you run into any issue, let me know.