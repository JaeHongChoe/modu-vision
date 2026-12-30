/* 시험 서버의 벽시계만 MV_TOUR_SHIFT초 옮긴다. 며칠 전의 검사를 실제 경로로 기록하기 위해서다. 단조 시계는 그대로 둔다. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdlib.h>
#include <sys/time.h>
#include <time.h>
static long shift(void) {
  static long value;
  static int known;
  if (!known) { const char *s = getenv("MV_TOUR_SHIFT"); value = s ? atol(s) : 0; known = 1; }
  return value;
}
int clock_gettime(clockid_t id, struct timespec *t) {
  static int (*real)(clockid_t, struct timespec *);
  if (!real) real = dlsym(RTLD_NEXT, "clock_gettime");
  int r = real(id, t);
  if (!r && (id == CLOCK_REALTIME || id == CLOCK_REALTIME_COARSE)) t->tv_sec += shift();
  return r;
}
int gettimeofday(struct timeval *restrict t, void *restrict zone) {
  struct timespec s;
  (void)zone;
  int r = clock_gettime(CLOCK_REALTIME, &s);
  if (!r && t) { t->tv_sec = s.tv_sec; t->tv_usec = s.tv_nsec / 1000; }
  return r;
}
time_t time(time_t *out) {
  struct timespec s;
  clock_gettime(CLOCK_REALTIME, &s);
  if (out) *out = s.tv_sec;
  return s.tv_sec;
}
