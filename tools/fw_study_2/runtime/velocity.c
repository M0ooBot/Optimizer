/* Study-only velocity products. Retain upstream setup, LU, iterations and output. */
#define _POSIX_C_SOURCE 200809L
#include <dlfcn.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef uint64_t DevicePointer;

extern void dgemm_(const char *, const char *, const int *, const int *, const int *,
                   const double *, const double *, const int *, const double *, const int *,
                   const double *, double *, const int *);

static struct {
    int (*init)(unsigned);
    int (*device_get)(int *, int);
    int (*context_retain)(void **, int);
    int (*context_set)(void *);
    int (*mem_alloc)(DevicePointer *, size_t);
    int (*mem_free)(DevicePointer);
    int (*upload)(DevicePointer, const void *, size_t);
    int (*download)(void *, DevicePointer, size_t);
    int (*synchronize)(void);
    int (*blas_create)(void **);
    int (*blas_version)(void *, int *);
    int (*blas_product)(void *, int, int, int, int, int, const double *, DevicePointer, int,
                        DevicePointer, int, const double *, DevicePointer, int);
} device;

static struct {
    double *matrix[2];
    DevicePointer resident[2], rhs, result[2];
    size_t matrix_capacity, rhs_capacity, result_capacity;
    unsigned generation, prepared_generation, products;
    int rows, columns, is_gpu;
    void *blas;
} cache;

static double now(void) {
    struct timespec value;
    if (clock_gettime(CLOCK_MONOTONIC, &value))
        exit(EXIT_FAILURE);
    return value.tv_sec + value.tv_nsec / 1e9;
}

static void checked(const char *operation, int status) {
    if (status != 0) {
        fprintf(stderr, "STUDY2_ERROR %s %d\n", operation, status);
        exit(EXIT_FAILURE);
    }
}

static void *library(const char *name) {
    void *result = dlopen(name, RTLD_LAZY | RTLD_LOCAL);
    if (result == NULL) {
        fprintf(stderr, "STUDY2_ERROR %s: %s\n", name, dlerror());
        exit(EXIT_FAILURE);
    }
    return result;
}

static void *symbol(void *handle, const char *name) {
    void *result = dlsym(handle, name);
    if (result == NULL) {
        fprintf(stderr, "STUDY2_ERROR %s: %s\n", name, dlerror());
        exit(EXIT_FAILURE);
    }
    return result;
}

static void init_device(void) {
    const double start = now();
    void *driver = library("libcuda.so.1");
    void *blas = library("libcublas.so.12");
    device.init = symbol(driver, "cuInit");
    device.device_get = symbol(driver, "cuDeviceGet");
    device.context_retain = symbol(driver, "cuDevicePrimaryCtxRetain");
    device.context_set = symbol(driver, "cuCtxSetCurrent");
    device.mem_alloc = symbol(driver, "cuMemAlloc_v2");
    device.mem_free = symbol(driver, "cuMemFree_v2");
    device.upload = symbol(driver, "cuMemcpyHtoD_v2");
    device.download = symbol(driver, "cuMemcpyDtoH_v2");
    device.synchronize = symbol(driver, "cuCtxSynchronize");
    device.blas_create = symbol(blas, "cublasCreate_v2");
    device.blas_version = symbol(blas, "cublasGetVersion_v2");
    device.blas_product = symbol(blas, "cublasDgemm_v2");

    int id, version;
    void *context;
    checked("cuInit", device.init(0));
    checked("cuDeviceGet", device.device_get(&id, 0));
    checked("cuDevicePrimaryCtxRetain", device.context_retain(&context, id));
    checked("cuCtxSetCurrent", device.context_set(context));
    checked("cublasCreate", device.blas_create(&cache.blas));
    checked("cublasGetVersion", device.blas_version(cache.blas, &version));
    fprintf(stderr, "STUDY2_CUDA_INIT %.9f %.9f %d\n", start, now(), version);
}

static void allocate(DevicePointer *buffers, int count, size_t *capacity, size_t bytes) {
    if (*capacity >= bytes)
        return;
    for (int index = 0; index < count; ++index) {
        if (buffers[index])
            checked("cuMemFree", device.mem_free(buffers[index]));
        checked("cuMemAlloc", device.mem_alloc(&buffers[index], bytes));
    }
    *capacity = bytes;
}

/* Both upstream vortex matrix rebuild sites increment this token. Size alone cannot
   establish identity. Resident data is refreshed after LOAD, geometry or Mach changes. */
void study2_matrix_changed_(void) {
    cache.generation++;
    fprintf(stderr, "STUDY2_MATRIX_WRITE %.9f %u\n", now(), cache.generation);
}

static void prepare_matrices(int stride, int rows, int columns,
                             const double *control, const double *vortex) {
    const double start = now();
    const size_t bytes = (size_t)rows * columns * sizeof(double);
    const double *source[2] = {control, vortex};
    for (int index = 0; index < 2; ++index) {
        double *packed = realloc(cache.matrix[index], bytes);
        if (packed == NULL)
            checked("host matrix allocation", -1);
        cache.matrix[index] = packed;
        for (int column = 0; column < columns; ++column)
            memcpy(packed + (size_t)column * rows, source[index] + (size_t)column * stride,
                   rows * sizeof(double));
    }
    const double packed = now();
    if (cache.is_gpu) {
        allocate(cache.resident, 2, &cache.matrix_capacity, bytes);
        for (int index = 0; index < 2; ++index)
            checked("cuMemcpyHtoD matrix", device.upload(cache.resident[index], cache.matrix[index], bytes));
    }
    cache.prepared_generation = cache.generation;
    cache.rows = rows;
    cache.columns = columns;
    fprintf(stderr, "STUDY2_MATRIX %u %d %.9f %.9f %.9f %zu\n", cache.generation, columns,
            start, packed, now(), cache.is_gpu ? 2 * bytes : 0);
}

/* Fortran arrays are column-major, so each product uses the exact upstream order
   of rows and right-hand sides. Output copies directly into the caller's array. */
void study2_velsum_(const int *max_vortex, const int *vortices, const int *rhs_count,
                    const double *control, const double *vortex, const double *rhs,
                    double *control_result, double *vortex_result) {
    const int rows = 3 * *vortices, columns = *vortices, stride = 3 * *max_vortex;
    const int count = *rhs_count;
    const double one = 1.0, zero = 0.0;
    double *result[2] = {control_result, vortex_result};
    if (cache.products == 0) {
        const char *backend = getenv("FW_STUDY2_AVL_BACKEND");
        if (backend == NULL || (strcmp(backend, "cpu") && strcmp(backend, "gpu")))
            checked("expected FW_STUDY2_AVL_BACKEND=cpu or gpu", -1);
        cache.is_gpu = strcmp(backend, "gpu") == 0;
        if (cache.is_gpu)
            init_device();
    }
    if (cache.generation == 0)
        checked("matrix generation missing", -1);
    if (cache.prepared_generation != cache.generation || cache.rows != rows || cache.columns != columns)
        prepare_matrices(stride, rows, columns, control, vortex);

    const double start = now();
    double upload_end = start, product_end;
    const size_t rhs_bytes = (size_t)columns * count * sizeof(double);
    const size_t result_bytes = (size_t)rows * count * sizeof(double);
    if (cache.is_gpu) {
        allocate(&cache.rhs, 1, &cache.rhs_capacity, rhs_bytes);
        allocate(cache.result, 2, &cache.result_capacity, result_bytes);
        checked("cuMemcpyHtoD RHS", device.upload(cache.rhs, rhs, rhs_bytes));
        upload_end = now();
        for (int index = 0; index < 2; ++index)
            checked("cublasDgemm", device.blas_product(cache.blas, 0, 0, rows, count, columns,
                    &one, cache.resident[index], rows, cache.rhs, columns, &zero, cache.result[index], rows));
        checked("cuCtxSynchronize", device.synchronize());
        product_end = now();
        for (int index = 0; index < 2; ++index)
            checked("cuMemcpyDtoH result", device.download(result[index], cache.result[index], result_bytes));
    } else {
        const char trans = 'N';
        for (int index = 0; index < 2; ++index)
            dgemm_(&trans, &trans, &rows, &count, &columns, &one, cache.matrix[index], &rows, rhs, &columns,
                   &zero, result[index], &rows);
        product_end = now();
    }
    cache.products++;
    fprintf(stderr, "STUDY2_PRODUCTS %d %u %d %.9f %.9f %.9f %.9f %zu %zu\n",
            cache.is_gpu, cache.generation, count, start, upload_end, product_end, now(),
            cache.is_gpu ? rhs_bytes : 0, cache.is_gpu ? 2 * result_bytes : 0);
}

