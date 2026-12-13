# verpixeld for Home Assistant

Custom integration for LED walls driven by a [verpixeld](https://github.com/Jan1503/verpixeld) host. Every wall becomes a device. It talks to the host directly in the local network; no MQTT and no cloud.

> Early version, made for trying things out. It is not part of Home Assistant and not in the HACS default list.

## What you get per wall

| Entity | What it does |
|---|---|
| **Light** | Wall on or off, brightness |
| **Media player** | What plays, with cover; play, pause, next, volume, mute, seek. Sources are the saved radio stations. The media browser shows stations, favorites and the media of Home Assistant |
| **Camera** | Live picture of the wall |
| **Select: Layout** | Load a saved layout |
| **Select: Extension** | Put an extension over the whole wall, or take it away (`off`) |
| **Notify** | Message as a toast at the bottom of the wall |
| **Switch: Night mode schedule** | Follow the night schedule or not |
| **Number: Sleep timer** | Minutes until the music stops |
| **Button** | Remember the song that plays; restart the process of this wall |
| **Sensor** | Content on display; frame rate and memory (off by default) |

### Actions

They are aimed at the light of a wall.

| Action | Fields |
|---|---|
| `verpixeld.show_extension` | `extension`, optional `duration` and `options` |
| `verpixeld.hide_extension` | |
| `verpixeld.show_message` | `message`, optional `title` and `severity` (`info`, `success`, `warning`, `error`) |

An extension shown this way lies over the whole wall. The layout below goes on and is back when the extension ends. The host ends it by itself, also when Home Assistant restarts meanwhile. The schedule may change the layout below; a layout you pick ends it. The options are the parameters of the extension by their names in the API of the host (`/api/extensions/available`).

```yaml
# The fireplace for two hours, on a dimmed wall
- action: light.turn_on
  target:
    entity_id: light.verpixeld_hallway
  data:
    brightness_pct: 40
- action: verpixeld.show_extension
  target:
    entity_id: light.verpixeld_hallway
  data:
    extension: Fireplace
    duration: "02:00:00"
    options:
      FlameSpeed: 40
```

```yaml
# A spoken message
- action: tts.speak
  target:
    entity_id: tts.home_assistant_cloud
  data:
    media_player_entity_id: media_player.verpixeld_hallway_player
    message: The washing machine is done
```

## Requirements

- Home Assistant 2026.10 or newer
- A verpixeld host. With version 2026.12.1 or newer changes arrive at once, the host is recognized when its address changes, and it ends what it shows for a while. Older ones work too, but are asked every five seconds.
- The host must be able to reach Home Assistant if it should play media or speech from there. Set the local address under **Settings → System → Network**.

## Installation

**With HACS:** HACS → three dots → **Custom repositories** → `https://github.com/Jan1503/verpixeld-homeassistant`, type **Integration** → download → restart Home Assistant.

**By hand:** copy `custom_components/verpixeld` into the folder `custom_components` next to your `configuration.yaml` → restart Home Assistant.

Then **Settings → Devices & services → Add integration → verpixeld** and enter the address of the host as in the browser, with `https` and port. Leave the certificate check off if the host uses its own self-signed certificate.

## Together with MQTT

The host can also announce its walls over MQTT (**Expose as HA device**). Both work side by side, but then there are two devices per wall. The MQTT device has the alarm clock and the wall spectrum, which this integration does not have yet.

## Good to know

- Every wall sends its changes, so a button at the panel is seen in Home Assistant at once. If that connection breaks, the state is read every five seconds until it is back.
- With a host from before 2026.12.1 the timer of `show_extension` runs in Home Assistant. After a restart of Home Assistant the extension stays until you take it away.
- If the host gets another address, use **Reconfigure** on the page of the integration, or add the host again with the new address. Devices and entities stay.
- Speech and music replace what plays; the radio does not come back by itself.
- A wall you add at the host appears by itself. The device of a wall you removed goes away.
- **Download diagnostics** on the page of the integration gives a report for bug reports. It holds no addresses, names or titles.

## Development

`pytest` runs the integration in a real Home Assistant against a host that only pretends (`pip install -r requirements_test.txt`, Linux). The same runs on GitHub together with `hassfest`, the HACS check, `ruff` and `mypy --strict`.

## License

GPL-3.0, see [LICENSE](LICENSE).
