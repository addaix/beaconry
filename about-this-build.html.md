# About this build

This documentation was built on **2026-12-24 18:43 UTC** from commit e6a29be on branch main, for **beaconry 0.0.21** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.21) is behind the latest release on PyPI (0.0.22): `pip install beaconry` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | e6a29befd5d369d2370fadf32446350f32fdf777 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/beaconry       |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/beaconry                                                               |
| Run          | 51646016613                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | e6a29befd5d369d2370fadf32446350f32fdf777 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                           |
|---------------|---------------------------|
| theme         | auto (Sphinx theme furo)  |
| accent        | #8c4000                   |
| api_generator | autosummary               |
| ignore        | tests/, scrap/, examples/ |
| agent_outputs | true                      |
| aggregates    | md                        |
| ai_artifacts  | true                      |

## Package on PyPI

Latest release: 0.0.22, newer than the documented version (0.0.21).

## Reproduce

```bash
git clone https://github.com/addaix/beaconry && cd beaconry
git checkout e6a29befd5d369d2370fadf32446350f32fdf777
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
