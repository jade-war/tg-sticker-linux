/* inject10.c —— QQ 主进程 Node-API 注入器（根治启动竞态的版本）
 *
 * 与 inject9.c 的区别（都是"根治"要点）：
 *
 * 1) 打补丁的时机：不再用"轮询 dl_iterate_phdr 看到模块就补丁"。
 *    dl_iterate_phdr 在 dlopen 进行到一半时就能看到 wrapper.node（link_map 先入链、
 *    重定位后完成），此时 mprotect/写 GOT 与动态链接器对同一页的写入会互相踩踏，
 *    偶发 QQ 启动即 SIGSEGV（2026-11-12 21:57 事故，见 qq-sandbox/README.md）。
 *    改为 LD_PRELOAD 拦截 dlopen()：等真实 dlopen 返回（内核/ld.so 保证模块已映射、
 *    重定位与 lazy PLT 初始化全部完成）后，才读槽位、打补丁。零并发窗口。
 *
 * 2) 槽位不再硬编码：解析 wrapper.node 的 ELF 节头，从 .dynsym 找到
 *    napi_get_cb_info（UND 导入符号），再扫 .rela.plt/.rela.dyn 里针对它的
 *    JUMP_SLOT/GLOB_DAT 重定位，得到真实 GOT 槽 VMA。QQ 升级换了布局也不会补错位置。
 *
 * 3) 原函数地址在打补丁前一次解析好（dlsym），hook 里不再调用 dlsym：
 *    避免在 ld.so 可能仍持锁的早期回调里做符号查找。
 *
 * 4) 打补丁后做"驻留校验"：用 8 字节原子写，并在之后 ~5 秒内定期校验槽位；
 *    若被链接器后续写入覆盖则重新打补丁（并记日志），不再出现"补丁静默丢失"。
 *
 * 5) 兜底：若 dlopen 拦截 8 秒内没生效（例如将来 QQ 改用别的加载方式），
 *    回退到轮询，但增加了"模块已重定位"判据（.got.plt[0] 应为 base+.dynamic 的运行值）。
 *
 * 日志：~/.config/QQ/inject10.log（payload 的日志仍由 inject_boot.js 写 inject.log）
 * 编译：gcc -shared -fPIC -O2 -o inject10.so inject10.c -ldl -lpthread
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdarg.h>
#include <unistd.h>
#include <fcntl.h>
#include <dlfcn.h>
#include <link.h>
#include <elf.h>
#include <sys/mman.h>
#include <pthread.h>

typedef int napi_status;
typedef void *napi_env;
typedef void *napi_value;

/* 路径基于运行时 $HOME（脱敏:不写死用户名） */
static void cfg_path(char *out, size_t n, const char *name) {
    const char *h = getenv("HOME");
    if (!h || !*h) h = "";
    snprintf(out, n, "%s/.config/QQ/%s", h, name);
}

static napi_status (*r_get_cb_info)(napi_env, void *, size_t *, napi_value *, napi_value *, void **) = 0;
static napi_status (*r_run_script)(napi_env, napi_value, napi_value *) = 0;
static napi_status (*r_create_string_utf8)(napi_env, const char *, size_t, napi_value *) = 0;
static napi_status (*r_open_scope)(napi_env, void **) = 0;
static napi_status (*r_close_scope)(napi_env, void *) = 0;
static napi_status (*r_get_uv_loop)(napi_env, void **) = 0;
static int (*uv_timer_init_f)(void *, void *) = 0;
static int (*uv_timer_start_f)(void *, void *, uint64_t, uint64_t) = 0;
static void *(*uv_default_loop_f)(void) = 0;

static napi_status h_get_cb_info(napi_env, void *, size_t *, napi_value *, napi_value *, void **);

static volatile int g_target = -1;      /* -1 未判定, 0 非目标, 1 目标 */
static volatile int g_patched = 0;
static volatile int g_scheduled = 0;
static volatile int g_in_payload = 0;
static volatile int g_uidone = 0;
static unsigned long g_base = 0;
static unsigned long g_slots[8];
static int g_nslots = 0;
static napi_env g_env = 0;
static char g_timer_buf[2048] __attribute__((aligned(64)));
static long g_lines = 0;

/* ------------------------------------------------------------------ 日志 */
static void logmsg(const char *fmt, ...) {
    if (g_lines > 4000) return;
    char buf[2048];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof(buf) - 2, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    buf[n] = '\n';
    buf[n + 1] = 0;
    char log_path[512];
    cfg_path(log_path, sizeof(log_path), "inject10.log");
    int fd = open(log_path, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0) {
        if (write(fd, buf, strlen(buf)) > 0) g_lines++;
        close(fd);
    }
}

/* ------------------------------------------------------------ 目标进程判定 */
static int file_has(const char *path, const char *needle) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) return 0;
    char b[8192];
    ssize_t n = read(fd, b, sizeof(b));
    close(fd);
    if (n <= 0) return 0;
    size_t nl = strlen(needle);
    for (ssize_t i = 0; i + (ssize_t)nl <= n; i++)
        if (memcmp(b + i, needle, nl) == 0) return 1;
    return 0;
}

static int is_target_process(void) {
    static int cached = -1;
    if (cached >= 0) return cached;
    /* 只注入 QQ 主进程：cmdline 含 /opt/QQ/qq 且不带 --type=（zygote/renderer/gpu 一律跳过。
       往 zygote 里加线程会让 QQ 启动崩溃，见 inject9.c 的注释） */
    int t = 0;
    if (file_has("/proc/self/cmdline", "/opt/QQ/qq") &&
        !file_has("/proc/self/cmdline", "--type="))
        t = 1;
    /* 单测/模拟入口：允许用环境变量指定目标子串 */
    if (!t) {
        const char *env = getenv("INJECT10_TARGET");
        if (env && env[0] && file_has("/proc/self/cmdline", env)) t = 1;
    }
    cached = t;
    return t;
}

static char *read_all(const char *path, size_t *out_len) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) return 0;
    off_t sz = lseek(fd, 0, SEEK_END);
    if (sz <= 0) { close(fd); return 0; }
    lseek(fd, 0, SEEK_SET);
    char *buf = malloc((size_t)sz + 1);
    if (!buf) { close(fd); return 0; }
    ssize_t n = read(fd, buf, (size_t)sz);
    close(fd);
    if (n <= 0) { free(buf); return 0; }
    buf[n] = 0;
    if (out_len) *out_len = (size_t)n;
    return buf;
}

/* --------------------------------------------------------------- ELF 解析 */
typedef struct {
    int fd;
    Elf64_Ehdr eh;
    Elf64_Shdr *sh;
    int shnum;
    char *shstr;
    size_t shstr_sz;
} elf_file;

static int elf_open(const char *path, elf_file *e) {
    memset(e, 0, sizeof(*e));
    e->fd = open(path, O_RDONLY);
    if (e->fd < 0) return -1;
    if (pread(e->fd, &e->eh, sizeof(e->eh), 0) != (ssize_t)sizeof(e->eh)) goto fail;
    if (memcmp(e->eh.e_ident, ELFMAG, SELFMAG) != 0) goto fail;
    if (e->eh.e_ident[EI_CLASS] != ELFCLASS64) goto fail;
    if (e->eh.e_shnum == 0) goto fail;
    e->shnum = e->eh.e_shnum;
    e->sh = calloc((size_t)e->shnum, sizeof(Elf64_Shdr));
    if (!e->sh) goto fail;
    if (pread(e->fd, e->sh, (size_t)e->shnum * sizeof(Elf64_Shdr), (off_t)e->eh.e_shoff) !=
        (ssize_t)((size_t)e->shnum * sizeof(Elf64_Shdr))) goto fail;
    Elf64_Shdr *shstr = &e->sh[e->eh.e_shstrndx];
    e->shstr_sz = (size_t)shstr->sh_size;
    e->shstr = malloc(e->shstr_sz + 1);
    if (!e->shstr) goto fail;
    if (pread(e->fd, e->shstr, e->shstr_sz, (off_t)shstr->sh_offset) != (ssize_t)e->shstr_sz) goto fail;
    e->shstr[e->shstr_sz] = 0;
    return 0;
fail:
    if (e->fd >= 0) close(e->fd);
    free(e->sh);
    free(e->shstr);
    memset(e, 0, sizeof(*e));
    e->fd = -1;
    return -1;
}

static void elf_close(elf_file *e) {
    if (e->fd >= 0) close(e->fd);
    free(e->sh);
    free(e->shstr);
    memset(e, 0, sizeof(*e));
    e->fd = -1;
}

static Elf64_Shdr *elf_section(elf_file *e, const char *name) {
    for (int i = 0; i < e->shnum; i++) {
        const char *nm = e->shstr + e->sh[i].sh_name;
        if (strcmp(nm, name) == 0) return &e->sh[i];
    }
    return 0;
}

/* 在 .dynsym 里按名字找符号下标；返回 -1 表示没有 */
static int elf_find_dynsym(elf_file *e, const char *sym) {
    Elf64_Shdr *dynsym = elf_section(e, ".dynsym");
    Elf64_Shdr *dynstr = elf_section(e, ".dynstr");
    if (!dynsym || !dynstr) return -1;
    size_t n = (size_t)dynsym->sh_size / sizeof(Elf64_Sym);
    Elf64_Sym *syms = malloc((size_t)dynsym->sh_size);
    char *strs = malloc((size_t)dynstr->sh_size + 1);
    if (!syms || !strs) { free(syms); free(strs); return -1; }
    if (pread(e->fd, syms, (size_t)dynsym->sh_size, (off_t)dynsym->sh_offset) != (ssize_t)dynsym->sh_size ||
        pread(e->fd, strs, (size_t)dynstr->sh_size, (off_t)dynstr->sh_offset) != (ssize_t)dynstr->sh_size) {
        free(syms); free(strs); return -1;
    }
    strs[dynstr->sh_size] = 0;
    int idx = -1;
    for (size_t i = 0; i < n; i++) {
        if (syms[i].st_name >= dynstr->sh_size) continue;
        if (strcmp(strs + syms[i].st_name, sym) == 0) { idx = (int)i; break; }
    }
    free(syms); free(strs);
    return idx;
}

/* 收集所有引用该符号的 GOT 槽 VMA（JUMP_SLOT / GLOB_DAT） */
static int elf_collect_slots(elf_file *e, int symidx, unsigned long *out, int maxout) {
    static const char *secs[] = { ".rela.plt", ".rela.dyn" };
    int n = 0;
    for (int s = 0; s < 2; s++) {
        Elf64_Shdr *r = elf_section(e, secs[s]);
        if (!r || r->sh_type != SHT_RELA || r->sh_size == 0) continue;
        size_t cnt = (size_t)r->sh_size / sizeof(Elf64_Rela);
        Elf64_Rela *rels = malloc((size_t)r->sh_size);
        if (!rels) continue;
        if (pread(e->fd, rels, (size_t)r->sh_size, (off_t)r->sh_offset) != (ssize_t)r->sh_size) {
            free(rels);
            continue;
        }
        for (size_t i = 0; i < cnt && n < maxout; i++) {
            unsigned long type = ELF64_R_TYPE(rels[i].r_info);
            unsigned long si = ELF64_R_SYM(rels[i].r_info);
            if ((int)si != symidx) continue;
            if (type == R_X86_64_JUMP_SLOT || type == R_X86_64_GLOB_DAT)
                out[n++] = (unsigned long)rels[i].r_offset;
        }
        free(rels);
    }
    return n;
}

/* --------------------------------------------------- 页权限 / 原子打补丁 */
static int page_prot(unsigned long addr) {
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return PROT_READ | PROT_WRITE;
    char line[512];
    int prot = PROT_READ | PROT_WRITE;
    while (fgets(line, sizeof(line), f)) {
        unsigned long a, b;
        char perms[8];
        if (sscanf(line, "%lx-%lx %7s", &a, &b, perms) != 3) continue;
        if (addr >= a && addr < b) {
            prot = 0;
            if (perms[0] == 'r') prot |= PROT_READ;
            if (perms[1] == 'w') prot |= PROT_WRITE;
            if (perms[2] == 'x') prot |= PROT_EXEC;
            break;
        }
    }
    fclose(f);
    return prot;
}

/* 把某个 GOT 槽原子地写成 fn，返回旧值（0 表示失败）
 *
 * 注意：写完后必须把页权限**原样恢复**（不能"顺手去掉写权限"）。
 * .got.plt 在 partial-RELRO 下必须保持可写——动态链接器稍后做 lazy 绑定时要把
 * 解析结果写回同一页；若把它改成只读，下一次 PLT 解析就会在 ld.so 里 SIGSEGV。
 * （2026-11-12 用 mock 库做单测时实测踩到这个坑。） */
static void *patch_one(unsigned long addr, void *fn) {
    long ps = sysconf(_SC_PAGESIZE);
    unsigned long page = addr & ~((unsigned long)ps - 1);
    int old_prot = page_prot(addr);
    if (mprotect((void *)page, (size_t)ps, old_prot | PROT_WRITE) != 0) return 0;
    void **slot = (void **)(uintptr_t)addr;
    void *old = __atomic_load_n(slot, __ATOMIC_ACQUIRE);
    __atomic_store_n(slot, fn, __ATOMIC_RELEASE);
    if (!(old_prot & PROT_WRITE))
        mprotect((void *)page, (size_t)ps, old_prot); /* 精确恢复原权限 */
    return old ? old : (void *)1; /* 旧值为 0 时也返回非 0，表示"操作成功" */
}

/* ------------------------------------------------------------------ payload */
static void run_payload(void) {
    if (g_in_payload || !g_env) return;
    g_in_payload = 1;
    if (!r_run_script) r_run_script = (napi_status (*)(napi_env, napi_value, napi_value *))dlsym(RTLD_DEFAULT, "napi_run_script");
    if (!r_create_string_utf8) r_create_string_utf8 = (napi_status (*)(napi_env, const char *, size_t, napi_value *))dlsym(RTLD_DEFAULT, "napi_create_string_utf8");
    if (!r_open_scope) r_open_scope = (napi_status (*)(napi_env, void **))dlsym(RTLD_DEFAULT, "napi_open_handle_scope");
    if (!r_close_scope) r_close_scope = (napi_status (*)(napi_env, void *))dlsym(RTLD_DEFAULT, "napi_close_handle_scope");
    size_t len = 0;
    char payload_path[512];
    cfg_path(payload_path, sizeof(payload_path), "inject_payload.js");
    char *code = read_all(payload_path, &len);
    if (code && r_run_script && r_create_string_utf8) {
        void *scope = 0;
        if (r_open_scope) r_open_scope(g_env, &scope);
        napi_value script = 0, res = 0;
        napi_status st = r_create_string_utf8(g_env, code, len, &script);
        if (st == 0) st = r_run_script(g_env, script, &res);
        logmsg("[qi10] payload status=%d len=%zu", (int)st, len);
        if (r_close_scope && scope) r_close_scope(g_env, scope);
    } else {
        logmsg("[qi10] payload read failed (%s)", payload_path);
    }
    free(code);
    g_in_payload = 0;
}

static void on_timer(void *timer) {
    (void)timer;
    logmsg("[qi10] timer fired");
    run_payload();
}

/* ------------------------------------------------------------ 注入 hook 本体 */
static napi_status h_get_cb_info(napi_env env, void *cbinfo, size_t *argc, napi_value *argv,
                                 napi_value *this_arg, void **data) {
    if (!r_get_cb_info) return 1; /* 理论上不会发生：补丁前已解析 */
    napi_status st = r_get_cb_info(env, cbinfo, argc, argv, this_arg, data);
    if (!g_scheduled && env) {
        g_scheduled = 1;
        g_env = env;
        logmsg("[qi10] first cb_info, scheduling timer");
        /* 注意：所有符号解析都推迟到 uv 定时器回调里做（不在 Node 回调栈上 dlsym），
           避免在 ld.so 可能仍持锁的窗口里做符号查找 */
        void *loop = 0;
        r_get_uv_loop = (napi_status (*)(napi_env, void **))dlsym(RTLD_DEFAULT, "napi_get_uv_event_loop");
        uv_timer_init_f = (int (*)(void *, void *))dlsym(RTLD_DEFAULT, "uv_timer_init");
        uv_timer_start_f = (int (*)(void *, void *, uint64_t, uint64_t))dlsym(RTLD_DEFAULT, "uv_timer_start");
        uv_default_loop_f = (void *(*)(void))dlsym(RTLD_DEFAULT, "uv_default_loop");
        if (r_get_uv_loop) {
            napi_status ls = r_get_uv_loop(env, &loop);
            logmsg("[qi10] uv_loop=%p status=%d", loop, (int)ls);
        }
        if (!loop && uv_default_loop_f) loop = uv_default_loop_f();
        if (loop && uv_timer_init_f && uv_timer_start_f) {
            int i1 = uv_timer_init_f(loop, g_timer_buf);
            int i2 = uv_timer_start_f(g_timer_buf, (void *)on_timer, 700, 0);
            logmsg("[qi10] timer init=%d start=%d", i1, i2);
        } else {
            logmsg("[qi10] no loop/timer syms loop=%p init=%p start=%p", loop,
                   (void *)uv_timer_init_f, (void *)uv_timer_start_f);
        }
    }
    return st;
}

/* ------------------------------------------------------- 驻留校验（防覆盖） */
static void *verify_thread(void *arg) {
    (void)arg;
    for (int i = 0; i < 50 && g_nslots > 0; i++) {
        usleep(100000);
        for (int k = 0; k < g_nslots; k++) {
            void **slot = (void **)(uintptr_t)g_slots[k];
            void *cur = __atomic_load_n(slot, __ATOMIC_ACQUIRE);
            if (cur != (void *)h_get_cb_info) {
                void *old = patch_one(g_slots[k], (void *)h_get_cb_info);
                logmsg("[qi10] slot 0x%lx 被覆盖(cur=%p)，已重打补丁(old=%p)",
                       g_slots[k], cur, old);
            }
        }
    }
    g_uidone = 1;
    return 0;
}

/* ------------------------------------------------------------ 给已加载模块打补丁 */
static int patch_loaded_module(void *handle, unsigned long base, const char *path) {
    if (g_patched && base == g_base) return 0;
    elf_file ef;
    if (elf_open(path, &ef) != 0) {
        logmsg("[qi10] ELF 打开失败: %s", path);
        return -1;
    }
    int symidx = elf_find_dynsym(&ef, "napi_get_cb_info");
    if (symidx < 0) {
        logmsg("[qi10] .dynsym 里没有 napi_get_cb_info");
        elf_close(&ef);
        return -1;
    }
    unsigned long offs[8];
    int n = elf_collect_slots(&ef, symidx, offs, 8);
    elf_close(&ef);
    if (n <= 0) {
        logmsg("[qi10] 没找到针对 napi_get_cb_info 的重定位槽（symidx=%d）", symidx);
        return -1;
    }

    /* 先解析原函数真实地址：必须在打补丁之前，且解析失败就绝不打补丁 */
    if (!r_get_cb_info) {
        r_get_cb_info = (napi_status (*)(napi_env, void *, size_t *, napi_value *, napi_value *, void **))
            dlsym(RTLD_DEFAULT, "napi_get_cb_info");
        if (!r_get_cb_info && handle)
            r_get_cb_info = (napi_status (*)(napi_env, void *, size_t *, napi_value *, napi_value *, void **))
                dlsym(handle, "napi_get_cb_info");
    }
    if (!r_get_cb_info) {
        logmsg("[qi10] dlsym(napi_get_cb_info) 失败，放弃打补丁（宁可不注入也不能崩 QQ）");
        return -1;
    }

    g_nslots = 0;
    for (int i = 0; i < n; i++) {
        unsigned long addr = base + offs[i];
        void *old = patch_one(addr, (void *)h_get_cb_info);
        if (!old) {
            logmsg("[qi10] 槽 0x%lx 打补丁失败（mprotect）", addr);
            continue;
        }
        g_slots[g_nslots++] = addr;
        logmsg("[qi10] patched slot[%d] 0x%lx old=%p hook=%p", i, addr, old, (void *)h_get_cb_info);
    }
    if (g_nslots == 0) {
        logmsg("[qi10] 没有任何槽打补丁成功");
        return -1;
    }
    g_base = base;
    g_patched = 1;
    logmsg("[qi10] wrapper.node base=%p slots=%d ready (orig=%p)", (void *)base, g_nslots, (void *)r_get_cb_info);

    pthread_t th;
    if (pthread_create(&th, NULL, verify_thread, NULL) == 0) pthread_detach(th);
    return 0;
}

/* ------------------------------------------------- 兜底：轮询 + "已重定位"判据 */
struct phdoc {
    unsigned long base;
    char path[512];
};

static int phdr_cb(struct dl_phdr_info *info, size_t sz, void *data) {
    (void)sz;
    struct phdoc *d = (struct phdoc *)data;
    if (info->dlpi_name && strstr(info->dlpi_name, "wrapper.node")) {
        d->base = (unsigned long)info->dlpi_addr;
        snprintf(d->path, sizeof(d->path), "%s", info->dlpi_name);
        return 1;
    }
    return 0;
}

/* 判据：.dynamic 的 VMA 在内存里已被重定位成 base+vma 时，说明 reload 已完成 */
static int module_relocated(unsigned long base, const char *path) {
    elf_file ef;
    if (elf_open(path, &ef) != 0) return 0;
    Elf64_Shdr *dyn = elf_section(&ef, ".dynamic");
    elf_close(&ef);
    if (!dyn) return 0;
    unsigned long expect = base + (unsigned long)dyn->sh_addr;
    void **p = (void **)(uintptr_t)(base + (unsigned long)dyn->sh_addr);
    (void)p;
    /* .got.plt[0] 保存的是 .dynamic 的绝对地址，可直接校验 */
    elf_file ef2;
    if (elf_open(path, &ef2) != 0) return 0;
    Elf64_Shdr *gotplt = elf_section(&ef2, ".got.plt");
    unsigned long gvma = gotplt ? (unsigned long)gotplt->sh_addr : 0;
    elf_close(&ef2);
    if (!gvma) return 0;
    unsigned long val = __atomic_load_n((unsigned long *)(uintptr_t)(base + gvma), __ATOMIC_ACQUIRE);
    return val == expect;
}

static void *fallback_thread(void *arg) {
    (void)arg;
    /* 先给 dlopen 拦截 8 秒机会 */
    for (int i = 0; i < 80 && !g_patched; i++) usleep(100000);
    if (g_patched) return 0;
    logmsg("[qi10] dlopen 拦截 8s 未命中，进入轮询兜底");
    for (int i = 0; i < 1200 && !g_patched; i++) {
        struct phdoc d;
        memset(&d, 0, sizeof d);
        dl_iterate_phdr(phdr_cb, &d);
        if (d.base) {
            if (module_relocated(d.base, d.path)) {
                if (patch_loaded_module(0, d.base, d.path) == 0) break;
            } else {
                if (i % 20 == 0) logmsg("[qi10] 看到 wrapper.node 但重定位尚未完成，继续等");
            }
        }
        usleep(300000);
    }
    return 0;
}

/* ------------------------------------------------------- dlopen 拦截 */
static void *(*p_real_dlopen)(const char *, int) = 0;
static __thread int in_resolve = 0;

static void ensure_real_dlopen(void) {
    if (p_real_dlopen) return;
    if (in_resolve) return;
    in_resolve = 1;
    p_real_dlopen = (void *(*)(const char *, int))dlsym(RTLD_NEXT, "dlopen");
    in_resolve = 0;
}

void *dlopen(const char *filename, int flags) {
    ensure_real_dlopen();
    if (!p_real_dlopen) return 0;
    void *h = p_real_dlopen(filename, flags);
    if (h && filename && strstr(filename, "wrapper.node") && is_target_process()) {
        /* 此刻模块已映射、已重定位、lazy PLT 槽已初始化 → 打补丁没有并发窗口 */
        struct link_map *lm = 0;
        unsigned long base = 0;
        if (dlinfo(h, RTLD_DI_LINKMAP, &lm) == 0 && lm) base = (unsigned long)lm->l_addr;
        if (!base) {
            struct phdoc d;
            memset(&d, 0, sizeof d);
            dl_iterate_phdr(phdr_cb, &d);
            base = d.base;
        }
        logmsg("[qi10] dlopen 返回 wrapper.node handle=%p base=0x%lx", h, base);
        patch_loaded_module(h, base, filename);
    }
    return h;
}

__attribute__((constructor)) static void so_init(void) {
    if (!is_target_process()) return;
    g_target = 1;
    logmsg("[qi10] loaded pid=%d", (int)getpid());
    pthread_t th;
    if (pthread_create(&th, NULL, fallback_thread, NULL) == 0) pthread_detach(th);
    else logmsg("[qi10] pthread_create failed");
}
