# Project Info

[![pipeline](https://github.com/iamPulakesh/DockerBrain/actions/workflows/dockerbrain.yml/badge.svg)](https://github.com/iamPulakesh/DockerBrain/actions/workflows/dockerbrain.yml) [![github project](https://img.shields.io/badge/github-project-blue.svg?logo=github)](https://github.com/iamPulakesh/DockerBrain) [![PyPI Downloads](https://static.pepy.tech/personalized-badge/dockerbrain?period=total&units=INTERNATIONAL_SYSTEM&left_color=GRAY&right_color=RED&left_text=Downloads)](https://pepy.tech/projects/dockerbrain)

## Core components of DockerBrain

This package contains the command-line based program that allows you to monitor your Docker containers in real time, analyze logs for issues, and use LLMs to generate actionable optimizations for running containers and Dockerfiles right from your terminal.

## Installation

Complete DockerBrain's setup by installing the package via pip. To install this package, run:

**Recommended**:

```bash
uv tool install "dockerbrain[all]"
```

**Or with pip:**

```bash
pip install "dockerbrain[all]"
```

`[all]` includes the OpenAI and Anthropic SDKs for the AI features. Plain `dockerbrain` is enough for monitoring and templates.

```bash
dockerb monitor    # live dashboard
dockerb init       # set up AI features
```

## Contact

For bug reports or feature requests, please open an issue on [GitHub](https://github.com/iamPulakesh/DockerBrain/issues)
