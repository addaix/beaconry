# About this build

This documentation was built on **2026-12-25 09:57 UTC** from commit ed0bd44 on branch main, for **beaconry 0.0.25** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.25) is ahead of the latest release on PyPI (0.0.24): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | ed0bd4402676176fa4e2808bf7ab48da327d43ac |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/beaconry       |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/beaconry                                                               |
| Run          | 51766559133                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | ed0bd4402676176fa4e2808bf7ab48da327d43ac (in the history of the built commit) |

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

Latest release: 0.0.24, older than the documented version (0.0.25).

## Reproduce

```bash
git clone https://github.com/addaix/beaconry && cd beaconry
git checkout ed0bd4402676176fa4e2808bf7ab48da327d43ac
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
