# Contributing

## Add your lock

Every lock model is one YAML file. You need the lock, Home Assistant with Xiaomi Miot, and about half an hour. You don't need Python.

### 1. Find the model

Add the MIoT Lock integration in Home Assistant. If your lock isn't supported yet, the dialog names its model, for example `loock.lock.fcl201`.

### 2. Look up the numbers

Open `https://home.miot-spec.com/spec/` followed by the model. Note these numbers:

| What | Look for | Example |
| --- | --- | --- |
| Is it locked? | a property such as `lock-state`, with the meaning of its values | siid 19, piid 12 |
| Is the door open? | a property such as `door-state`, if the lock has a door sensor | siid 20, piid 1 |
| Lock and unlock | actions such as `remote-lock` and `remote-unlock` | siid 18, aiid 3 and 1 |
| One-time code | an action that returns a `secret`, if lock and unlock ask for one | siid 18, aiid 10 |

`siid` is the number of the service, `piid` of the property, `aiid` of the action.

### 3. Write the file

Copy [xiaomi.lock.d100e.yaml](custom_components/miot_lock/locks/xiaomi.lock.d100e.yaml), change the numbers and save it as `<your model>.yaml` in the folder `miot_lock` next to your `configuration.yaml`.

| Section | Required | Meaning |
| --- | --- | --- |
| `model`, `name` | yes | the model from step 1 and the name of the product |
| `tested` | no | `true` once you have locked and unlocked a real lock with this file |
| `state` | yes | the property to read, and which values mean `locked` and `unlocked`. Any other value counts as unknown. |
| `door` | no | the door sensor, and which values mean `open` |
| `secret` | no | the action that hands out the code. `index` is its place in the answer, starting at 0. |
| `lock` | yes | the action. In `params`, `$secret` stands for the code. |
| `unlock` | no | the same. Leave it out if the lock can't be unlocked remotely. |

### 4. Try it

Stay inside, so that you can't lock yourself out. Restart Home Assistant, add the lock and check:

- The state follows when you lock and unlock by hand.
- Lock works.
- Unlock works.
- A second unlock does nothing. If the door springs open, a value in `state` is wrong.

### 5. Open a pull request

Put the same file into [`custom_components/miot_lock/locks`](https://github.com/Highfly-Kelevra/ha-miot-lock/new/main/custom_components/miot_lock/locks). That works in the browser: GitHub makes the copy and the pull request for you. Add a line to the table in the README. The file is checked automatically.

Stuck? [Open an issue](https://github.com/Highfly-Kelevra/ha-miot-lock/issues/new/choose) with the model, and we'll work it out together.

## Change the code

You need Python 3.14.

```sh
pip install -r requirements-test.txt
pytest
ruff check . && ruff format .
```

The tests run against a simulated lock in [`tests/conftest.py`](tests/conftest.py). It accepts every code once, and a test fails if the key would have turned twice. If you change how commands are sent, extend that simulation first.
