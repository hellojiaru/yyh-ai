/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
 * See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
 * third-party platform/lobby integration, and rebranded redistribution are prohibited. */
/* Cross-platform OS abstraction layer (Windows Win32 + macOS / POSIX).
 * Keeps Windows behavior 100% identical while enabling native macOS Apple Silicon / Intel builds. */
#ifndef YYH_PLATFORM_COMPAT_H
#define YYH_PLATFORM_COMPAT_H

#ifdef _WIN32
#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#endif

#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <mmsystem.h>
#include <wchar.h>

#define YYH_EXPORT           __declspec(dllexport)
#define YYH_CDECL            __cdecl
#define YYH_PATH_MAX         1024
#define YYH_PATH_SEP         '\\'
#define YYH_CORE_LIB_NAME    "genesis_plus_gx_hd.dll"
#define YYH_SDL2_LIB_NAME    "SDL2.dll"

typedef HMODULE              yyh_lib_t;
typedef SOCKET               yyh_sock_t;
#define YYH_INVALID_SOCKET   INVALID_SOCKET
#define YYH_SOCKET_ERROR     SOCKET_ERROR

#else /* POSIX / macOS */
#include <unistd.h>
#include <dlfcn.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <strings.h>
#include <time.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <netdb.h>
#ifdef __APPLE__
#include <mach/mach_time.h>
#endif

#ifndef MAX_PATH
#define MAX_PATH             1024
#endif
#define YYH_EXPORT           __attribute__((visibility("default")))
#define YYH_CDECL
#define YYH_PATH_MAX         1024
#define YYH_PATH_SEP         '/'
#ifdef __APPLE__
#define YYH_CORE_LIB_NAME    "libgenesis_plus_gx_hd.dylib"
#define YYH_SDL2_LIB_NAME    "libSDL2.dylib"
#else
#define YYH_CORE_LIB_NAME    "libgenesis_plus_gx_hd.so"
#define YYH_SDL2_LIB_NAME    "libSDL2-2.0.so.0"
#endif

#ifndef _stricmp
#define _stricmp             strcasecmp
#endif
#ifndef _strnicmp
#define _strnicmp            strncasecmp
#endif

typedef void                *yyh_lib_t;
typedef int                  yyh_sock_t;
#define YYH_INVALID_SOCKET   (-1)
#define YYH_SOCKET_ERROR     (-1)
#endif /* _WIN32 */

/* ---- Dynamic Library Helpers ---- */
static inline yyh_lib_t yyh_dlopen_utf8(const char *path_utf8) {
    if (!path_utf8 || !path_utf8[0]) return NULL;
#ifdef _WIN32
    wchar_t wpath[YYH_PATH_MAX];
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path_utf8, -1, wpath, YYH_PATH_MAX) > 0) {
        HMODULE m = LoadLibraryW(wpath);
        if (m) return m;
    }
    if (MultiByteToWideChar(CP_ACP, 0, path_utf8, -1, wpath, YYH_PATH_MAX) > 0) {
        return LoadLibraryW(wpath);
    }
    return NULL;
#else
    return dlopen(path_utf8, RTLD_NOW | RTLD_LOCAL);
#endif
}

static inline void *yyh_dlsym(yyh_lib_t lib, const char *sym) {
    if (!lib || !sym) return NULL;
#ifdef _WIN32
    return (void *)GetProcAddress(lib, sym);
#else
    return dlsym(lib, sym);
#endif
}

static inline void yyh_dlclose(yyh_lib_t lib) {
    if (!lib) return;
#ifdef _WIN32
    FreeLibrary(lib);
#else
    dlclose(lib);
#endif
}

static inline const char *yyh_dlerror_str(char *buf, size_t cap) {
#ifdef _WIN32
    snprintf(buf, cap, "Win32 err=%lu", (unsigned long)GetLastError());
    return buf;
#else
    const char *e = dlerror();
    snprintf(buf, cap, "%s", e ? e : "unknown dlerror");
    return buf;
#endif
}

/* ---- Socket Helpers ---- */
static inline bool yyh_net_startup(void) {
#ifdef _WIN32
    WSADATA wsa;
    return WSAStartup(MAKEWORD(2, 2), &wsa) == 0;
#else
    return true;
#endif
}

static inline void yyh_net_cleanup(void) {
#ifdef _WIN32
    WSACleanup();
#endif
}

static inline bool yyh_sock_is_valid(yyh_sock_t s) {
#ifdef _WIN32
    return s != INVALID_SOCKET && s != 0;
#else
    return s >= 0;
#endif
}

static inline void yyh_sock_close(yyh_sock_t s) {
#ifdef _WIN32
    if (s != INVALID_SOCKET && s != 0) closesocket(s);
#else
    if (s >= 0) close(s);
#endif
}

static inline int yyh_sock_last_error(void) {
#ifdef _WIN32
    return (int)WSAGetLastError();
#else
    return errno;
#endif
}

static inline void yyh_sock_set_nonblock(yyh_sock_t s) {
#ifdef _WIN32
    u_long nb = 1;
    ioctlsocket(s, FIONBIO, &nb);
    /* Suppress Windows SIO_UDP_CONNRESET (ICMP port unreachable turning into WSAECONNRESET) */
    BOOL b_new = FALSE;
    DWORD dw_ret = 0;
    WSAIoctl(s, _WSAIOW(IOC_VENDOR, 12), &b_new, sizeof(b_new), NULL, 0, &dw_ret, NULL, NULL);
#else
    int flags = fcntl(s, F_GETFL, 0);
    if (flags >= 0) fcntl(s, F_SETFL, flags | O_NONBLOCK);
#endif
}

static inline void yyh_sock_set_timeout_ms(yyh_sock_t s, int timeout_ms) {
#ifdef _WIN32
    DWORD tv = (DWORD)timeout_ms;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char *)&tv, sizeof(tv));
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, (const char *)&tv, sizeof(tv));
#else
    struct timeval tv;
    tv.tv_sec  = timeout_ms / 1000;
    tv.tv_usec = (timeout_ms % 1000) * 1000;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
#endif
}

/* ---- UTF-8 File, Path, Env & Directory Helpers ---- */
static inline FILE *yyh_fopen_utf8(const char *path, const char *mode) {
    if (!path || !path[0] || !mode) return NULL;
#ifdef _WIN32
    wchar_t wmode[16];
    size_t ml = strlen(mode);
    if (ml >= 15) ml = 15;
    for (size_t i = 0; i < ml; ++i) wmode[i] = (wchar_t)(unsigned char)mode[i];
    wmode[ml] = L'\0';

    wchar_t wpath[YYH_PATH_MAX];
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wpath, YYH_PATH_MAX) > 0) {
        FILE *f = _wfopen(wpath, wmode);
        if (f) return f;
    }
    if (MultiByteToWideChar(CP_ACP, 0, path, -1, wpath, YYH_PATH_MAX) > 0) {
        return _wfopen(wpath, wmode);
    }
    return NULL;
#else
    return fopen(path, mode);
#endif
}

static inline bool yyh_file_mtime_u64(const char *path, uint64_t *out_mtime) {
    if (!path || !path[0] || !out_mtime) return false;
#ifdef _WIN32
    wchar_t wpath[YYH_PATH_MAX];
    WIN32_FILE_ATTRIBUTE_DATA fad;
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wpath, YYH_PATH_MAX) > 0) {
        if (GetFileAttributesExW(wpath, GetFileExInfoStandard, &fad)) {
            *out_mtime = (((uint64_t)fad.ftLastWriteTime.dwHighDateTime) << 32) |
                         (uint64_t)fad.ftLastWriteTime.dwLowDateTime;
            return true;
        }
    }
    if (MultiByteToWideChar(CP_ACP, 0, path, -1, wpath, YYH_PATH_MAX) > 0) {
        if (GetFileAttributesExW(wpath, GetFileExInfoStandard, &fad)) {
            *out_mtime = (((uint64_t)fad.ftLastWriteTime.dwHighDateTime) << 32) |
                         (uint64_t)fad.ftLastWriteTime.dwLowDateTime;
            return true;
        }
    }
    return false;
#else
    struct stat st;
    if (stat(path, &st) != 0) return false;
#ifdef __APPLE__
    *out_mtime = (uint64_t)st.st_mtimespec.tv_sec * 1000000000ULL + (uint64_t)st.st_mtimespec.tv_nsec;
#else
    *out_mtime = (uint64_t)st.st_mtim.tv_sec * 1000000000ULL + (uint64_t)st.st_mtim.tv_nsec;
#endif
    return true;
#endif
}

static inline void yyh_mkdir_utf8(const char *path) {
    if (!path || !path[0]) return;
#ifdef _WIN32
    wchar_t wpath[YYH_PATH_MAX];
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wpath, YYH_PATH_MAX) > 0) {
        CreateDirectoryW(wpath, NULL);
    } else if (MultiByteToWideChar(CP_ACP, 0, path, -1, wpath, YYH_PATH_MAX) > 0) {
        CreateDirectoryW(wpath, NULL);
    }
#else
    mkdir(path, 0755);
#endif
}

static inline bool yyh_get_temp_dir_utf8(char *out, size_t cap) {
    if (!out || cap < 8) return false;
    out[0] = '\0';
#ifdef _WIN32
    wchar_t wtmp[MAX_PATH];
    DWORD n = GetTempPathW(MAX_PATH, wtmp);
    if (n == 0 || n >= MAX_PATH) return false;
    int u8 = WideCharToMultiByte(CP_UTF8, 0, wtmp, -1, out, (int)cap, NULL, NULL);
    return u8 > 1;
#else
    const char *td = getenv("TMPDIR");
    if (!td || !td[0]) td = "/tmp";
    size_t len = strlen(td);
    if (len + 2 >= cap) return false;
    strcpy(out, td);
    if (out[len - 1] != '/') {
        out[len] = '/';
        out[len + 1] = '\0';
    }
    return true;
#endif
}

static inline bool yyh_getenv_utf8(const char *name, char *out, size_t cap) {
    if (!name || !out || cap < 2) return false;
    out[0] = '\0';
#ifdef _WIN32
    wchar_t wname[128];
    if (MultiByteToWideChar(CP_UTF8, 0, name, -1, wname, 128) <= 0) return false;
    const wchar_t *wv = _wgetenv(wname);
    if (!wv || !wv[0]) return false;
    int u8 = WideCharToMultiByte(CP_UTF8, 0, wv, -1, out, (int)cap, NULL, NULL);
    return u8 > 1;
#else
    const char *v = getenv(name);
    if (!v || !v[0]) return false;
    strncpy(out, v, cap - 1);
    out[cap - 1] = '\0';
    return true;
#endif
}

static inline FILE *yyh_popen_write_utf8(const char *cmd_utf8) {
    if (!cmd_utf8 || !cmd_utf8[0]) return NULL;
#ifdef _WIN32
    wchar_t wcmd[2048];
    if (MultiByteToWideChar(CP_UTF8, 0, cmd_utf8, -1, wcmd, 2048) <= 0) return NULL;
    return _wpopen(wcmd, L"wb");
#else
    return popen(cmd_utf8, "w");
#endif
}

static inline int yyh_pclose(FILE *f) {
    if (!f) return -1;
#ifdef _WIN32
    return _pclose(f);
#else
    return pclose(f);
#endif
}

static inline bool yyh_get_self_dir_utf8(char *out, size_t cap, const void *addr_in_module) {
    if (!out || cap < 8) return false;
    out[0] = '\0';
#ifdef _WIN32
    HMODULE hm = NULL;
    GetModuleHandleExW(
        GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
        (LPCWSTR)addr_in_module,
        &hm
    );
    if (!hm) hm = GetModuleHandleW(NULL);
    wchar_t wbuf[MAX_PATH];
    if (GetModuleFileNameW(hm, wbuf, MAX_PATH) == 0) return false;
    wchar_t *sl = wcsrchr(wbuf, L'\\');
    if (sl) *sl = L'\0';
    return WideCharToMultiByte(CP_UTF8, 0, wbuf, -1, out, (int)cap, NULL, NULL) > 1;
#else
    Dl_info dli;
    memset(&dli, 0, sizeof(dli));
    if (dladdr(addr_in_module, &dli) && dli.dli_fname && dli.dli_fname[0]) {
        char resolved[YYH_PATH_MAX];
        const char *src = realpath(dli.dli_fname, resolved);
        if (!src) src = dli.dli_fname;
        strncpy(out, src, cap - 1);
        out[cap - 1] = '\0';
        char *sl = strrchr(out, '/');
        if (sl) *sl = '\0';
        return true;
    }
    if (getcwd(out, cap)) return true;
    return false;
#endif
}

static inline void yyh_path_parent(const char *path, char *out, size_t cap) {
    if (!out || cap == 0) return;
    if (!path) { out[0] = '\0'; return; }
    strncpy(out, path, cap - 1);
    out[cap - 1] = '\0';
    size_t n = strlen(out);
    while (n > 1 && (out[n - 1] == '/' || out[n - 1] == '\\')) out[--n] = '\0';
    char *s1 = strrchr(out, '/');
    char *s2 = strrchr(out, '\\');
    char *sl = (s1 > s2) ? s1 : s2;
    if (sl) *sl = '\0';
}

/* Scan regular files in `dir_utf8` whose filename ends with `suffix` (case-insensitive). */
static inline void yyh_scan_dir_suffix(
    const char *dir_utf8,
    const char *suffix,
    void (*cb)(const char *full_path_utf8, void *ud),
    void *ud
) {
    if (!dir_utf8 || !dir_utf8[0] || !suffix || !cb) return;
    size_t suf_len = strlen(suffix);
#ifdef _WIN32
    char pat_u8[YYH_PATH_MAX];
    snprintf(pat_u8, sizeof(pat_u8), "%s\\*%s", dir_utf8, suffix);
    wchar_t wpat[YYH_PATH_MAX];
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, pat_u8, -1, wpat, YYH_PATH_MAX) <= 0) {
        if (MultiByteToWideChar(CP_ACP, 0, pat_u8, -1, wpat, YYH_PATH_MAX) <= 0) return;
    }
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(wpat, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) {
            char name_u8[512];
            if (WideCharToMultiByte(CP_UTF8, 0, fd.cFileName, -1, name_u8, sizeof(name_u8), NULL, NULL) > 1) {
                char full[YYH_PATH_MAX];
                snprintf(full, sizeof(full), "%s/%s", dir_utf8, name_u8);
                cb(full, ud);
            }
        }
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    (void)suf_len;
#else
    DIR *d = opendir(dir_utf8);
    if (!d) return;
    struct dirent *ent;
    while ((ent = readdir(d)) != NULL) {
        const char *nm = ent->d_name;
        if (nm[0] == '.' && (nm[1] == '\0' || (nm[1] == '.' && nm[2] == '\0'))) continue;
        size_t nlen = strlen(nm);
        if (nlen < suf_len) continue;
        if (_stricmp(nm + (nlen - suf_len), suffix) != 0) continue;
        char full[YYH_PATH_MAX];
        snprintf(full, sizeof(full), "%s/%s", dir_utf8, nm);
        struct stat st;
        if (stat(full, &st) == 0 && S_ISREG(st.st_mode)) {
            cb(full, ud);
        }
    }
    closedir(d);
#endif
}

/* ---- Monotonic Clocks ---- */
static inline uint64_t yyh_now_us(void) {
#ifdef _WIN32
    static uint64_t s_qpc_freq = 0;
    LARGE_INTEGER li;
    QueryPerformanceCounter(&li);
    if (s_qpc_freq == 0) {
        LARGE_INTEGER fq;
        QueryPerformanceFrequency(&fq);
        s_qpc_freq = (uint64_t)fq.QuadPart;
    }
    return (uint64_t)((double)li.QuadPart * 1000000.0 / (double)s_qpc_freq);
#elif defined(__APPLE__)
    static mach_timebase_info_data_t s_tb = { 0, 0 };
    if (s_tb.denom == 0) mach_timebase_info(&s_tb);
    uint64_t t = mach_absolute_time();
    return (uint64_t)(((double)t * (double)s_tb.numer) / ((double)s_tb.denom * 1000.0));
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000ULL + (uint64_t)(ts.tv_nsec / 1000L);
#endif
}

static inline uint32_t yyh_tick_ms(void) {
#ifdef _WIN32
    return (uint32_t)GetTickCount();
#else
    return (uint32_t)(yyh_now_us() / 1000ULL);
#endif
}

/* ---- Pure C11 UTF-8 -> Unicode Codepoint Decoder (Zero OS Dependency) ---- */
static inline int yyh_utf8_to_codepoints(const char *utf8, uint32_t *out, int cap, bool upper_ascii) {
    if (!utf8 || !out || cap <= 1) return 0;
    const uint8_t *p = (const uint8_t *)utf8;
    int k = 0;
    while (*p && k + 1 < cap) {
        uint32_t cp = 0;
        if (*p < 0x80u) {
            cp = *p++;
        } else if ((*p & 0xE0u) == 0xC0u && p[1]) {
            cp = ((uint32_t)(p[0] & 0x1Fu) << 6) | (uint32_t)(p[1] & 0x3Fu);
            p += 2;
        } else if ((*p & 0xF0u) == 0xE0u && p[1] && p[2]) {
            cp = ((uint32_t)(p[0] & 0x0Fu) << 12) |
                 ((uint32_t)(p[1] & 0x3Fu) << 6) |
                 (uint32_t)(p[2] & 0x3Fu);
            p += 3;
        } else if ((*p & 0xF8u) == 0xF0u && p[1] && p[2] && p[3]) {
            cp = ((uint32_t)(p[0] & 0x07u) << 18) |
                 ((uint32_t)(p[1] & 0x3Fu) << 12) |
                 ((uint32_t)(p[2] & 0x3Fu) << 6) |
                 (uint32_t)(p[3] & 0x3Fu);
            p += 4;
        } else {
            p++;
            continue;
        }
        if (upper_ascii && cp >= 'a' && cp <= 'z') cp = (cp - 'a') + 'A';
        out[k++] = cp;
    }
    out[k] = 0;
    return k;
}

#endif /* YYH_PLATFORM_COMPAT_H */
