#ifndef CONFIG_H
#define CONFIG_H

/* libmodbus 精简配置：Windows 与 Linux 共用；不依赖 autotools 生成。 */
#define HAVE_ERRNO_H 1
#define HAVE_FCNTL_H 1
#define HAVE_GETADDRINFO 1
#define HAVE_INTTYPES_H 1
#define HAVE_LIMITS_H 1
#define HAVE_MEMORY_H 1
#define HAVE_MEMSET 1
#define HAVE_STDINT_H 1
#define HAVE_STDLIB_H 1
#define HAVE_STRING_H 1
#define HAVE_SYS_TYPES_H 1
#define STDC_HEADERS 1

#if defined(_WIN32)
#  define HAVE_DECL_TIOCSRS485 0
#  define HAVE_DECL_TIOCM_RTS 0
#  define HAVE_SYS_STAT_H 1
#  define HAVE_WINSOCK2_H 1
#elif defined(__linux__)
#  define HAVE_ARPA_INET_H 1
#  define HAVE_DECL_TIOCSRS485 1
#  define HAVE_DECL_TIOCM_RTS 1
#  define HAVE_GAI_STRERROR 1
#  define HAVE_GETTIMEOFDAY 1
#  define HAVE_LINUX_SERIAL_H 1
#  define HAVE_NETDB_H 1
#  define HAVE_NETINET_IN_H 1
#  define HAVE_NETINET_IP_H 1
#  define HAVE_NETINET_TCP_H 1
#  define HAVE_SYS_IOCTL_H 1
#  define HAVE_SYS_SOCKET_H 1
#  define HAVE_SYS_STAT_H 1
#  define HAVE_SYS_TIME_H 1
#  define HAVE_TERMIOS_H 1
#  define HAVE_TIME_H 1
#  define HAVE_UNISTD_H 1
#else
#  error "The bundled libmodbus config currently supports Windows and Linux only."
#endif

#endif
