// SPDX-License-Identifier: GPL-3.0-or-later
// Check ABI acceptance of a stack region only, not signal delivery or application behavior.
#include <pthread.h>
#include <signal.h>
#include <sys/mman.h>
#include <unistd.h>
#include <cerrno>
#include <cstdint>
#include <cstdio>

int main() {
  constexpr size_t size = 0x40000, original = 0x2000;
  const size_t page = getpagesize();
  const size_t aligned = (original + page - 1) / page * page;
  void* p = mmap(nullptr, 2 * size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (p == MAP_FAILED) return 1;
  uintptr_t base = (reinterpret_cast<uintptr_t>(p) + size - 1) & ~(size - 1);
  pthread_attr_t attr;
  if (pthread_attr_init(&attr)) return 2;
  for (int i = 0; i < 2; ++i) {
    const size_t offset = i ? aligned : original;
    stack_t ss{}, saved{};
    ss.ss_sp = reinterpret_cast<void*>(base + offset);
    ss.ss_size = size - offset;
    const int thread = pthread_attr_setstack(&attr, ss.ss_sp, ss.ss_size);
    const int alt = sigaltstack(&ss, &saved) == 0 ? 0 : errno;
    if (!alt && sigaltstack(&saved, nullptr)) return 3;
    std::printf("STACK_RESULT %zu %zu %d %d\n", page, offset, thread, alt);
  }
  pthread_attr_destroy(&attr);
  return munmap(p, 2 * size) == 0 ? 0 : 4;
}
