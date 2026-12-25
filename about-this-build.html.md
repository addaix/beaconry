# About this build

This documentation was built on **2026-12-25 06:11 UTC** from commit 6e24fdd on branch main, for **beaconry 0.0.22** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 6e24fdd701cea2448d45e290d3228dfebd61d227 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/beaconry       |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/beaconry                                                               |
| Run          | 51737313373                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 6e24fdd701cea2448d45e290d3228dfebd61d227 (in the history of the built commit) |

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

Latest release: 0.0.22, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/addaix/beaconry && cd beaconry
git checkout 6e24fdd701cea2448d45e290d3228dfebd61d227
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
