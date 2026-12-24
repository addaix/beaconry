# beaconry.util

What several modules share: the one time format of every record, and the warning line.

### Functions

| [`iso_utc`](#beaconry.util.iso_utc)(ts)   | An epoch time as ISO-8601 UTC with a `Z`.                             |
|----------------------------------------------------------------|-----------------------------------------------------------------------|
| [`warn`](#beaconry.util.warn)(msg)     | Say on stderr that something went wrong without stopping the monitor. |

### beaconry.util.iso_utc(ts)

An epoch time as ISO-8601 UTC with a `Z`.

```pycon
>>> iso_utc(0)
'1970-01-01T00:00:00Z'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.util.warn(msg)

Say on stderr that something went wrong without stopping the monitor.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)
