# Contributing

Thanks for looking. DualHealth is free and open source (MIT), and it is kept small and calm on purpose.

## Issues are welcome

A bug, a controller that behaves oddly, something that was unclear, or an idea: open an issue on
[GitHub Issues](../../issues). A good one says what you did, what you expected, what happened, your operating system
and the app's version (Settings ▸ About ▸ *Copy for a bug report*). Please don't post anything personal.

A security problem goes in privately instead: see [SECURITY.md](SECURITY.md).

## Pull requests

You are welcome to send one, but please know how this project works. Pull requests are reviewed, and may be declined,
even a good one, if it doesn't fit where the app is going. Changes to this project only happen through the maintainer,
and a pull request can't change it by itself. Opening an issue first is the best way to find out whether a change fits.

What helps a pull request: one small, focused change; the tests that cover it; the same plain, short, calm wording the
app already uses; and every user-visible text going through `tr()` so it can be translated.

If you want to change DualHealth for yourself, or in your own way, you can: fork it under the MIT licence.

## Run it and the tests

You need [uv](https://docs.astral.sh/uv/). It installs the right Python by itself.

```sh
uv sync                                          # once
uv run python -m dualsense_health --simulate offset   # the app on a simulated controller, no DualSense needed
uv run ruff check src tests                      # lint
uv run pytest -q                                 # the full suite (long); run parts of it while you work
```

Tests and tools use a scratch data folder and never touch your real history. More in
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
