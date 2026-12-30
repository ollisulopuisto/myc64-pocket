FROM debian:bookworm-slim

RUN apt-get update -qq && \
    apt-get install -y -qq clang llvm lld bsdmainutils make git && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /src

CMD ["bash", "-c", "clang tests/test_c64_shortcuts.c -o test_shortcuts && ./test_shortcuts && clang tests/test_d64_gcr.c -o test_d64_gcr && ./test_d64_gcr && clang++ -std=c++17 tests/test_irq_guarded_writes.cpp -o test_irq_guarded_writes && ./test_irq_guarded_writes && clang tests/test_g64_track_ack.c -o test_g64_track_ack && ./test_g64_track_ack && cd src/bios && make clean && make"]
