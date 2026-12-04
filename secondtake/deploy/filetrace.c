/* LD_PRELOAD file-access logger (no ptrace needed). Appends every path passed to open/fopen/stat/access/opendir
   to $ST_TRACE_LOG. Used once at image build time to list the engine files the pipeline actually touches. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <dirent.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

static void logp2(const char *kind, const char *p)
{
    const char *log = getenv("ST_TRACE_LOG");
    if (!log || !p)
        return;
    char buf[4200];
    char cwd[4096];
    if (p[0] != '/' && getcwd(cwd, sizeof cwd))
        snprintf(buf, sizeof buf, "%s %s/%s\n", kind, cwd, p);
    else
        snprintf(buf, sizeof buf, "%s %s\n", kind, p);
    int fd = (int)syscall(SYS_openat, AT_FDCWD, log, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0)
    {
        syscall(SYS_write, fd, buf, strlen(buf));
        syscall(SYS_close, fd);
    }
}

#define logp(p) logp2(__func__, p)
#define NEXT(name)                                                                                                     \
    static __typeof__(name) *real_##name;                                                                              \
    if (!real_##name)                                                                                                  \
    real_##name = dlsym(RTLD_NEXT, #name)

int open(const char *p, int f, ...)
{
    NEXT(open);
    mode_t m = 0;
    if (f & O_CREAT)
    {
        va_list a;
        va_start(a, f);
        m = va_arg(a, int);
        va_end(a);
    }
    logp(p);
    return real_open(p, f, m);
}
int open64(const char *p, int f, ...)
{
    NEXT(open64);
    mode_t m = 0;
    if (f & O_CREAT)
    {
        va_list a;
        va_start(a, f);
        m = va_arg(a, int);
        va_end(a);
    }
    logp(p);
    return real_open64(p, f, m);
}
int openat(int d, const char *p, int f, ...)
{
    NEXT(openat);
    mode_t m = 0;
    if (f & O_CREAT)
    {
        va_list a;
        va_start(a, f);
        m = va_arg(a, int);
        va_end(a);
    }
    logp(p);
    return real_openat(d, p, f, m);
}
FILE *fopen(const char *p, const char *m)
{
    NEXT(fopen);
    logp(p);
    return real_fopen(p, m);
}
FILE *fopen64(const char *p, const char *m)
{
    NEXT(fopen64);
    logp(p);
    return real_fopen64(p, m);
}
int stat(const char *p, struct stat *s)
{
    NEXT(stat);
    logp(p);
    return real_stat(p, s);
}
int lstat(const char *p, struct stat *s)
{
    NEXT(lstat);
    logp(p);
    return real_lstat(p, s);
}
int access(const char *p, int m)
{
    NEXT(access);
    logp(p);
    return real_access(p, m);
}
DIR *opendir(const char *p)
{
    NEXT(opendir);
    logp(p);
    return real_opendir(p);
}
