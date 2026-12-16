<div align="center">

# DockerBrain

**A CLI tool for real-time container monitoring, log analysis, and optimization.**

[![PyPI Downloads](https://static.pepy.tech/personalized-badge/dockerbrain?period=total&units=INTERNATIONAL_SYSTEM&left_color=GRAY&right_color=RED&left_text=PyPI+downloads)](https://pepy.tech/projects/dockerbrain)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-green.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/dockerbrain)](https://pypi.org/project/dockerbrain/)

<p align="center">
  DockerBrain monitors your Docker containers in real time, detects resource issues, and uses LLMs to generate actionable optimizations for running containers and Dockerfiles all in one place.
</p>

---

</div>

## Features

| Feature | Command | LLM Required |
|---|---|:---:|
| Real-time container monitoring | `dockerb monitor` | No |
| AI optimization suggestions | `dockerb suggest` | Yes |
| Curated Dockerfile templates | `dockerb template` | No |
| Environment & config diagnostics | `dockerb env` | No |

---

## Quick Start

You need Python 3.10+ and a running Docker daemon.

```bash
uv tool install "dockerbrain[all]"   # or: pip install "dockerbrain[all]"
dockerb monitor                      # live dashboard, no setup needed
```

`[all]` adds the OpenAI and Anthropic SDKs for the AI features. Use `dockerbrain[openai]` or `dockerbrain[anthropic]` for just one, or plain `dockerbrain` if you only want monitoring and templates.

To turn on the AI features, run the guided setup and then check it:

```bash
dockerb init
dockerb env
```

| Provider | Get an API key |
|---|---|
| OpenAI | [platform.openai.com](https://platform.openai.com/api-keys) |
| Anthropic | [console.anthropic.com](https://console.anthropic.com/settings/keys) |

---

## Usage

### Dashboard

`dockerb monitor` shows every container with live CPU, memory, network and status, plus the logs of the selected one.

| Key | Action |
|---|---|
| `↑` `↓` | Select a container |
| `p` | Start, pause or resume |
| `s` / `t` | Stop / restart |
| `x` | Remove a stopped container (asks first) |
| `i` | Ask the AI why a container crashed or is unhealthy |
| `r` | Refresh, or return from a scan to the logs |
| `e` / `Esc` | Full-screen logs / back |
| `c` | Change sorting (name, CPU, memory) |
| `q` | Quit |

### AI suggestions

```bash
dockerb suggest                       # all containers
dockerb suggest -c my-app -w 60       # one container, last 60 minutes of history
dockerb suggest -f ./Dockerfile       # review a Dockerfile
dockerb suggest --last                # show the previous answer again
```

Metric history is recorded while `dockerb monitor` runs. Without it, `suggest` uses a single live reading.

**What is sent:** container metrics and state, the Dockerfile, or the last 100 log lines go to the provider you configured. Values that look like passwords, tokens or keys are masked first. This is best effort, so review anything highly sensitive yourself.

### Dockerfile templates

```bash
dockerb template            # list all 30 templates
dockerb template fastapi    # create a Dockerfile and .dockerignore
```

### Configuration

Settings live in `~/.dockerbrain/.dockerbrainrc`. Open the file with `dockerb config`.

| `[monitor]` setting | Default | Meaning |
|---|---|---|
| `interval` | `1` | Seconds between polls |
| `alert_memory_pct` | `70` | Memory % that shows `WARNING` (`CRITICAL` is above 85) |
| `alert_cpu_idle` | `0.1` | CPU % below which a container counts as idle |
| `idle_consecutive_polls` | `5` | Idle polls in a row before it shows `IDLE` |
| `history_days` | `7` | Days of metrics to keep (`0` keeps everything) |

---

## Development

```bash
git clone https://github.com/iamPulakesh/DockerBrain.git
cd DockerBrain
uv tool install -e .

make test                              
make lint                              
make clean                    
```

---

See [Changelog.md](Changelog.md) for the full release history.

---

## Contributing

1. Fork the repository
2. Contribute
3. Open a Pull Request

---

## License

Apache-2.0 — see [LICENSE](LICENSE) for details.
