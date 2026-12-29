# verpixeld for Home Assistant

Custom integration for LED walls driven by a [verpixeld](https://github.com/Jan1503/verpixeld) host. Every wall becomes a device. It talks to the host directly in the local network; no MQTT and no cloud.

> This is a custom integration. It is not part of Home Assistant and not in the HACS default list.

## What you get per wall

| Entity | What it does |
|---|---|
| **Light** | Wall on or off, brightness |
| **Media player** | What plays, with cover; play, pause, next, volume, mute, seek, shuffle and repeat for folders. Songs can be searched and put in a queue, messages are heard over the music. Sources are the saved radio stations. The media browser shows stations, favorites, remembered songs, dashboards, presets, extensions, layouts and the media of Home Assistant |
| **Camera** | Live picture of the wall |
| **Select: Layout** | Load a saved layout |
| **Select: Extension** | Put an extension, a preset or a dashboard over the whole wall, or take it away (`off`) |
| **Notify** | Message as a toast at the bottom of the wall |
| **Switch: Night mode schedule** | Follow the night schedule or not |
| **Binary sensor: Night** | The night schedule dims the wall right now |
| **Switch: Alarm** | The radio alarm clock of the wall, all its alarms. Switched on again, those ring that were on before |
| **Sensor: Next alarm** | When it rings |
| **Event: Alarm rings** | For automations that go with the alarm; its attribute `alarm` is the name of the alarm |
| **Switch: Spectrum** | Levels of the music on the wall; needs an audio panel that shows this wall and plays its sound |
| **Number: Sleep timer** | Minutes until the music stops |
| **Button** | Remember the song that plays; stop the alarm; show the name of the wall on the wall; restart the process of this wall |
| **Sensor** | Content on display; frame rate and memory (off by default) |

### Actions

They are aimed at the light of a wall.

| Action | Fields |
|---|---|
| `verpixeld.show_extension` | `extension`, optional `duration` and `options` |
| `verpixeld.show_dashboard` | `dashboard` (title or address), optional `view`, `interval` and `duration` |
| `verpixeld.show_entities` | `entities`, optional `title`, `graphs` and `duration` |
| `verpixeld.show_camera` | `camera`, optional `title` and `duration` |
| `verpixeld.show_image` | `image` (from the media browser, or an address), optional `title` and `duration` |
| `verpixeld.hide_extension` | Takes away an extension, a camera or a picture |
| `verpixeld.call_method` | `method`, optional `extension` and `arguments`: something a running extension offers, like the next picture. Needs verpixeld 2026.12.18 or newer |
| `verpixeld.set_alarm` | `time`, optional `days`, `station`, `volume`, `fade`, `name` and `enabled`. Changes the alarm with this name or adds it |
| `verpixeld.show_message` | `message`, optional `title`, `severity` (`info`, `success`, `warning`, `error`) and `duration` |

What is shown this way lies over the whole wall. The layout below goes on and is back when it ends. The host ends it by itself, also when Home Assistant restarts meanwhile. The schedule may change the layout below; a layout you pick ends it. The options are the parameters of the extension by their names in the API of the host (`/api/extensions/available`). It is easier to use a preset.

### Dashboards

Make a dashboard in Home Assistant as you always do, and the wall shows it: **Settings → Dashboards → Add dashboard**, fill it with cards, then pick it in the list **Extension** of the wall. The host draws the cards itself, in letters that are sharp on LEDs. It reads them over the connection to Home Assistant it already has for its tiles (set it up in the settings of the host). What you save in the editor is on the wall at once.

- **Arranging:** the order, the width and the sections come from Home Assistant. A wall cannot scroll, so everything is made as large as it fits. If that would be too small to read, it goes to several pages that take turns, and so do several views.
- **Cards it knows:** tile, entity, sensor, light, button, heading with badges, entities, glance, gauge, history graph, weather forecast, thermostat, media control, clock, markdown without templates, and grids, stacks and conditional cards. Conditions for visibility count on the wall too. Cards from HACS are drawn as a tile, a list or a graph of their entities. Anything else leaves a gray note, and a view of nothing but such cards is left out.
- **Several views** are shown in turn, 15 seconds each. The list also has every view by itself (`Dashboard: Home - Energy`), which then stays. For another pace, or none, use `interval` in the action, or a preset of **HA Dashboard** with its own *Seconds Per Page* (0 = no turning). Picking views needs verpixeld 2026.12.4.
- **Nothing to set up:** from verpixeld 2026.12.5 on the list also has `Dashboard: Home (automatic)` and `Dashboard: Energy (automatic)`, from 2026.12.6 on `Security (automatic)` and `Room (automatic)` as well, the latter also for every room by itself (`Dashboard: Room (automatic) - Kitchen`). They find rooms, weather, doors, lights and the energy dashboard by themselves. All are there as a demo with made-up values too.
- **Your own arrangement:** from verpixeld 2026.12.9 on the same pictures are cards for your own dashboard: `custom:verpixeld-home`, `custom:verpixeld-room`, `custom:verpixeld-security` and `custom:verpixeld-energy`, also in parts such as only the sky with the clock or only the shield. How, with examples to copy: [HA_CARDS.md](https://github.com/Jan1503/verpixeld/blob/main/docs/HA_CARDS.md). From 1.3.0 on (with verpixeld 2026.12.10) the cards are in the card picker of Home Assistant with fields for their settings, and the editor shows the picture the wall draws, asked of the host.
- **To keep it there,** put the extension **HA Dashboard** into a layout of the wall instead.
- A dashboard that Home Assistant makes by itself has no cards of its own. Use **Take control** first, or a new one.

```yaml
# The energy view for ten minutes
- action: verpixeld.show_dashboard
  target:
    entity_id: light.verpixeld_hallway
  data:
    dashboard: dashboard-wall
    view: Energy
    duration: "00:10:00"
```

```yaml
# A few values without any dashboard
- action: verpixeld.show_entities
  target:
    entity_id: light.verpixeld_hallway
  data:
    title: Solar
    entities:
      - sensor.collector_temperature
      - sensor.pump_speed
      - sensor.power
    duration: "00:05:00"
```

### Presets

A preset is an extension with settings of its own, for example "Fireplace in the evening". **Settings → Devices & services → verpixeld → Add preset** asks for a name and an extension and then shows a form with all its settings. The preset stands under its name in the list **Extension**, in the media browser, and can be used in `verpixeld.show_extension`. Lists among the settings cannot be edited in the form.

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
# Who is at the door, for a minute
- action: verpixeld.show_camera
  target:
    entity_id: light.verpixeld_hallway
  data:
    camera: camera.front_door
    duration: "00:01:00"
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

```yaml
# A song for later, found by its name
- action: media_player.play_media
  target:
    entity_id: media_player.verpixeld_hallway_player
  data:
    media_content_type: music
    media_content_id: Miles Davis So What
    enqueue: add
```

```yaml
# Wake up with light
triggers:
  - trigger: state
    entity_id: event.verpixeld_hallway_alarm_ringing
    not_from: unavailable
actions:
  - action: light.turn_on
    target:
      area_id: bedroom
    data:
      brightness_pct: 30
```

### Announcements

Speech (`tts.speak`) and everything played with `announce: true` is heard over what plays: music, film or radio gets quiet, goes on underneath and is loud again afterwards. This needs an audio panel that plays the sound of the wall; without one the message replaces what plays. The message can have its own volume in percent:

```yaml
- action: media_player.play_media
  target:
    entity_id: media_player.verpixeld_hallway_player
  data:
    media_content_type: music
    media_content_id: media-source://tts/tts.home_assistant_cloud?message=Dinner+is+ready
    announce: true
    extra:
      volume: 60
```

## Requirements

- Home Assistant 2026.10 or newer
- A verpixeld host, 2026.12.2 or newer. Older ones work too, but lack what came later: dashboards before 2026.12.2, and alarm clock, queue, announcements, cameras and pictures before 2026.12.1; Home Assistant then has an entry under **Repairs**.
- The host must be able to reach Home Assistant if it should play media or speech or show pictures from there. Cameras are read from their own stream where they have one, so the host must reach the camera too. Set the local address under **Settings → System → Network**.

## Installation

**With HACS:** HACS → three dots → **Custom repositories** → `https://github.com/Jan1503/verpixeld-homeassistant`, type **Integration** → download → restart Home Assistant.

**By hand:** copy `custom_components/verpixeld` into the folder `custom_components` next to your `configuration.yaml` → restart Home Assistant.

Then **Settings → Devices & services**. A host that is itself connected to Home Assistant (for its tiles) is found by itself if Home Assistant has MQTT; just confirm it. Otherwise **Add integration → verpixeld** and enter the address of the host as in the browser, with `https` and port. Leave the certificate check off if the host uses its own self-signed certificate.

**To remove it:** delete the entry on the page of the integration, then the download in HACS, and restart Home Assistant. Nothing stays at the host.

## Instead of the MQTT devices

The host can also register its walls over MQTT (**Register devices over MQTT** in its settings). Both work side by side, but then every wall is there twice. This integration has everything the MQTT devices have, so you can switch them off once your automations and dashboards use the new entities:

| MQTT device | Here |
|---|---|
| Notify Wall, text Toast | Notify, or the action `verpixeld.show_message` |
| Sensor Last toast | not there |
| Number Brightness | Light |
| Select Layout | Select: Layout |
| Switch Night mode schedule | Switch: Night mode schedule |
| Binary sensor Night active | Binary sensor: Night |
| Number Volume, switch Mute | Media player |
| Sensors Now playing and Playback | Media player |
| Select Radio station | Source of the media player |
| Buttons Play/pause, Stop, Next, Previous | Media player |
| Button Remember song | Button: Remember song |
| Number Sleep timer | Number: Sleep timer |
| Switch Alarm, sensor Next alarm | Switch: Alarm, sensor: Next alarm |
| Switch Wall spectrum | Switch: Spectrum |
| Binary sensor Board online | not there; Spectrum is unavailable without an audio panel |

## Good to know

- Every wall sends its changes, so a button at the panel is seen in Home Assistant at once. If that connection breaks, the state is read every five seconds until it is back.
- With an older host the timer of `show_extension` runs in Home Assistant. After a restart of Home Assistant the extension stays until you take it away.
- If the host gets another address, use **Reconfigure** on the page of the integration, or add the host again with the new address. Devices and entities stay.
- The queue takes songs and files. Radio stations and favorites start at once and cannot wait in it.
- A wall you add at the host appears by itself. The device of a wall you removed goes away.
- **Download diagnostics** on the page of the integration gives a report for bug reports. It holds no addresses, names or titles.

## Development

`pytest` runs the integration in a real Home Assistant against a host that only pretends (`pip install -r requirements_test.txt`, Linux). The same runs on GitHub together with `hassfest`, the HACS check, `ruff` and `mypy --strict`.

## License

GPL-3.0, see [LICENSE](LICENSE).
