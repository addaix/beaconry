# About this build

This documentation was built on **2026-12-24 09:26 UTC** from commit d51d34b on branch main, for **beaconry 0.0.18** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.18) is behind the latest release on PyPI (0.0.19): `pip install beaconry` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | d51d34bdb88b5acd8cf5e7f7ec16f5c8dd7af4a5 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/beaconry       |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/beaconry                                                               |
| Run          | 51555085905                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | d51d34bdb88b5acd8cf5e7f7ec16f5c8dd7af4a5 (in the history of the built commit) |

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

Latest release: 0.0.19, newer than the documented version (0.0.18).

## Reproduce

```bash
git clone https://github.com/addaix/beaconry && cd beaconry
git checkout d51d34bdb88b5acd8cf5e7f7ec16f5c8dd7af4a5
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
