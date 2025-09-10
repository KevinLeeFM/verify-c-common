# Build instructions

1. Follow the main build instruction first to build `aws-c-common`.
2. Run the following from the root
```
cd seahorn
cmake .
```
    - This builds all the constants needed by the tests, such as `MAX_BUFFER_SIZE`. A `config.h` will generate as a result in `seahorn/include`.
