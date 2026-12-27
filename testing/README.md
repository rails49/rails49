# rails49-testing

Test helpers shared by the rails49 repositories that run a real `mosquitto` in
their tests.

- `rails49_testing.ports`: `free_port()`, a port below the kernel's ephemeral
  range. No other process on the machine is given it while this one runs,
  whichever run or folder it belongs to.
- `rails49_testing.broker`: `Broker`, a `mosquitto` on a port of its own that
  can be stopped, stalled, killed and started again on the same port; the
  `broker` fixture, a started `Broker`; the `tries_at_once` fixture, under
  which a paho client does not wait between two tries to connect; `listening`,
  `until` and `no_broker`.
- `rails49_testing.subscriber`: `Subscriber`, a client subscribed to every
  topic that records each `Received` message.
- `rails49_testing.waits`: `stopped_in_a_wait`, which stops a loop while it
  waits and gives the length of every wait it begins after that.

Without `mosquitto` the `broker` fixture skips, except under `CI`, where it
fails. A `mosquitto` that is installed but will not start is an error.

## Use

Add it as a dev dependency by path, as a uv path source of the folder beside yours (see `control/pyproject.toml`):

```toml
[tool.uv.sources]
rails49-testing = { path = "../testing", editable = true }
```

A change here reaches each consumer in the same pull request, so there is no version to move.

Load the fixture in `conftest.py`:

```python
pytest_plugins = ["rails49_testing.broker"]
```

## What belongs here

Helpers with no domain knowledge. Nothing here names a topic, takes an
`MqttBus` or states a bus promise; that code stays in its repository. If a
change here keeps needing a matching change in a consumer at the same time,
that code belongs in the consumer.

## Development

`scripts/check.sh` is the gate CI runs: Ruff, Black, Pyright and pytest.
