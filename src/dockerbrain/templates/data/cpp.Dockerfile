FROM debian:bookworm-slim AS builder
# Same base as the final image, so the compiled binary finds matching libraries

WORKDIR /usr/src/app
RUN apt-get update && apt-get install -y --no-install-recommends g++ make cmake && rm -rf /var/lib/apt/lists/*

COPY . .
RUN cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build

FROM debian:bookworm-slim
WORKDIR /app
# Copy the compiled binary (replace 'app_binary' with your target name)
COPY --from=builder /usr/src/app/build/app_binary .

CMD ["./app_binary"]
