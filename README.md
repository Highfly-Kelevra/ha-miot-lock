# MIoT Lock

[![Tests](https://github.com/Highfly-Kelevra/ha-miot-lock/actions/workflows/tests.yml/badge.svg)](https://github.com/Highfly-Kelevra/ha-miot-lock/actions/workflows/tests.yml)
[![Validate](https://github.com/Highfly-Kelevra/ha-miot-lock/actions/workflows/validate.yml/badge.svg)](https://github.com/Highfly-Kelevra/ha-miot-lock/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/Highfly-Kelevra/ha-miot-lock)](https://github.com/Highfly-Kelevra/ha-miot-lock/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Lock and unlock Xiaomi door locks from Home Assistant, with a real `lock` entity.

![The lock on its device page in Home Assistant, next to the sensors of Xiaomi Miot and the recent activity](docs/device-page.png)

[Xiaomi Miot](https://github.com/al-one/hass-xiaomi-miot) and the official [Xiaomi Home](https://github.com/XiaoMi/ha_xiaomi_home) integration show the sensors of these locks, but neither has a lock entity. The unlock buttons of Xiaomi Home end in "number of action parameters does not match" ([#1779](https://github.com/XiaoMi/ha_xiaomi_home/issues/1779)), because the lock expects a one-time code with every command.

MIoT Lock fetches that code, sends the command and waits until the lock confirms it. You get a normal lock that works in dashboards and automations, and with voice assistants.

## Supported locks

| Model | Lock | Tested on a real lock |
| --- | --- | --- |
| `xiaomi.lock.d100e` | Xiaomi Self-Install Smart Lock (BHR07XDGL) | Yes |

**Your lock isn't listed?** Adding it takes one small YAML file and no Python: [add your lock](CONTRIBUTING.md#add-your-lock).

## Installation

You need Home Assistant 2025.12 or newer and the [Xiaomi Miot](https://github.com/al-one/hass-xiaomi-miot) integration, signed in with the Xiaomi account that owns the lock. Your account stays there, MIoT Lock never sees it.

1. Open this repository in the Marketplace of your Home Assistant. Before version 2026.11, the button opens HACS instead.

   [![Open this repository in your Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Highfly-Kelevra&repository=ha-miot-lock&category=integration)

   You can also do it by hand: **Settings → Marketplace → Add from link**, then enter `Highfly-Kelevra/ha-miot-lock`.

2. Install **MIoT Lock** and restart Home Assistant.

3. Add the integration. Your lock is already in the list.

   [![Add MIoT Lock to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=miot_lock)

The lock entity appears on the device that Xiaomi Miot created.

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| Allow unlocking | off | If this is off, Home Assistant can lock the door but never unlock it. |
| Read the lock every | 60 seconds | How soon Home Assistant notices that somebody used the key or the app. Anything from 15 seconds to 15 minutes. After a command, the lock is read right away. |

## How it protects your door

These locks turn the key for you, so a command at the wrong moment has consequences.

- **Never twice.** If you unlock a door that is already unlocked, the motor pulls the latch and the door springs open. MIoT Lock therefore reads the lock before every command and sends nothing if the bolt is already where it should be. If a command fails, it watches the lock for another 30 seconds before it tries again, because the motor may just be slow.
- **Not while the door is open.** The bolt would hit the frame.
- **Unlocking is off** until you allow it, during setup or later in the options.
- **No guessing.** If the lock doesn't report its position, nothing is sent. If it doesn't confirm a command within 30 seconds, the action fails, so your automation can react.
- **Codes stay secret.** MIoT Lock neither stores nor logs them. If you turn on debug logging for Xiaomi Miot, that integration does write them to the log.

## Example

Lock up at night, and send a message if that doesn't work:

```yaml
alias: Lock up at night
triggers:
  - trigger: time
    at: "23:00:00"
actions:
  - action: lock.lock
    target:
      entity_id: lock.front_door
    continue_on_error: true
  - if:
      - condition: not
        conditions:
          - condition: state
            entity_id: lock.front_door
            state: locked
    then:
      - action: notify.notify
        data:
          message: The front door isn't locked.
```

## Good to know

- Commands and states go through the Xiaomi cloud. Without internet, Home Assistant can't reach the lock.
- Keep a second way in that works without Home Assistant, such as the Xiaomi Home app. A key works from the outside only if your cylinder has an emergency function, because the lock keeps another key in it on the inside.
- Version 0.1 is tested on one real lock. Try it for the first time from the inside, so that you can't lock yourself out, and please [report](https://github.com/Highfly-Kelevra/ha-miot-lock/issues) how it went.

## License

[MIT](LICENSE). This project isn't affiliated with Xiaomi.
