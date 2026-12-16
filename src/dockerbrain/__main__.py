"""Entry point. Kept free of imports so the user sees a reaction immediately."""

import gc
import sys

# Shown while a slow command is still loading its libraries.
_LOADING = {
    "monitor": "Starting DockerBrain...",
    "env": "Checking your environment...",
    "suggest": "Starting DockerBrain...",
}


def main() -> None:
    args = sys.argv[1:]
    message = _LOADING.get(args[0], "") if args and sys.stdout.isatty() else ""
    if message:
        # "\r" puts the cursor back at the start, so whatever prints next covers this.
        print(message, end="\r", flush=True)

    # Loading creates many objects and little garbage, so collecting then is wasted time.
    gc.disable()
    from dockerbrain.cli import cli

    try:
        cli()
    finally:
        if message:
            print(" " * len(message), end="\r", flush=True)


if __name__ == "__main__":
    main()
