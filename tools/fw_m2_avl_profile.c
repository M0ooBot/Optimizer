/* Diagnostic stock-only link wrappers. The candidate uses no instrumentation. */
#include <stdio.h>
#include <time.h>

extern void __real_dgetrf_(int *, int *, double *, int *, int *, int *);
extern void __real_dgetrs_(char *, int *, int *, double *, int *, int *, double *, int *, int *, size_t);

static double factor_s, solve_s;
static unsigned factor_calls, solve_calls;

static double monotonic_seconds(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return now.tv_sec + now.tv_nsec / 1e9;
}

void __wrap_dgetrf_(int *m, int *n, double *a, int *lda, int *pivot, int *info) {
    double start = monotonic_seconds();
    __real_dgetrf_(m, n, a, lda, pivot, info);
    factor_s += monotonic_seconds() - start;
    factor_calls++;
    fprintf(stderr, "M2 AVL DGETRF n=%d info=%d\n", *n, *info);
}

void __wrap_dgetrs_(char *trans, int *n, int *nrhs, double *a, int *lda,
                    int *pivot, double *b, int *ldb, int *info, size_t trans_len) {
    double start = monotonic_seconds();
    __real_dgetrs_(trans, n, nrhs, a, lda, pivot, b, ldb, info, trans_len);
    solve_s += monotonic_seconds() - start;
    solve_calls++;
    if (*info != 0)
        fprintf(stderr, "M2 AVL DGETRS info=%d\n", *info);
}

__attribute__((destructor)) static void report(void) {
    fprintf(stderr, "M2 AVL DGETRF calls=%u elapsed_s=%.9f DGETRS calls=%u elapsed_s=%.9f\n",
            factor_calls, factor_s, solve_calls, solve_s);
}

/* Vortex assembly and repeated aerodynamic stages, all called across objects. */
extern void __real_vvor_(void *, void *, void *, void *, void *, void *, void *,
                         void *, void *, void *, void *, void *, void *, void *,
                         void *, void *, void *, void *);
extern void __real_velsum_(void);
extern void __real_aero_(void);

static double vortex_s, velocity_s, aero_s;
static unsigned vortex_calls, velocity_calls, aero_calls;

void __wrap_vvor_(void *a, void *b, void *c, void *d, void *e, void *f, void *g,
                  void *h, void *i, void *j, void *k, void *l, void *m, void *n,
                  void *o, void *p, void *q, void *r) {
    double start = monotonic_seconds();
    __real_vvor_(a, b, c, d, e, f, g, h, i, j, k, l, m, n, o, p, q, r);
    vortex_s += monotonic_seconds() - start;
    vortex_calls++;
}

void __wrap_velsum_(void) {
    double start = monotonic_seconds();
    __real_velsum_();
    velocity_s += monotonic_seconds() - start;
    velocity_calls++;
}

void __wrap_aero_(void) {
    double start = monotonic_seconds();
    __real_aero_();
    aero_s += monotonic_seconds() - start;
    aero_calls++;
}

__attribute__((destructor)) static void report_stages(void) {
    fprintf(stderr, "M2 AVL VVOR calls=%u elapsed_s=%.9f VELSUM calls=%u elapsed_s=%.9f AERO calls=%u elapsed_s=%.9f\n",
            vortex_calls, vortex_s, velocity_calls, velocity_s, aero_calls, aero_s);
}
