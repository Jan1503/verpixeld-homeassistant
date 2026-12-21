// The cards of verpixeld walls on dashboards of Home Assistant. The wall draws them itself; here they show the
// picture the wall would draw, asked of the host through the integration, so a dashboard for the wall can be made
// in the editor. Served and loaded by the integration verpixeld.

const PICTURE = "/api/verpixeld/card_picture";
// One pixel of the wall is this many pixels of the browser.
const LED = 3;
const EVERY_MS = 2000;

const KINDS = {
  home: {
    name: "Home",
    about: "Clock, weather under a moving sky, the warmth of every room, what is on or open",
    rows: 6,
    parts: { sky: "Sky with clock and weather", rooms: "Rooms" },
  },
  room: {
    name: "Room",
    about: "One room: warmth now and over the last day, lights, windows, heating, air, music",
    rows: 4,
    parts: { warmth: "Warmth only" },
  },
  security: {
    name: "Security",
    about: "A shield for all secure, open or alarm; locks, contacts, smoke detectors, what happened last",
    rows: 5,
    parts: { shield: "Shield", tiles: "Tiles", events: "What happened last" },
  },
  energy: {
    name: "Energy",
    about: "Where the power comes from and where it goes, and the hours of today",
    rows: 6,
    parts: {},
  },
};

const GERMAN = {
  "Sky with clock and weather": "Himmel mit Uhr und Wetter",
  Rooms: "Räume",
  "Warmth only": "Nur die Temperatur",
  Shield: "Schild",
  Tiles: "Kacheln",
  "What happened last": "Was zuletzt geschah",
  Room: "Raum",
  "Only a part": "Nur ein Teil",
  "Made-up values": "Erfundene Werte",
  "Count more than what it finds": "Zählen mehr als das Gefundene",
  "Never show": "Nie zeigen",
  "Always show these devices first": "Diese Geräte immer zuerst zeigen",
  "Any of their sensors: power, energy or current": "Irgendein Sensor des Geräts: Leistung, Energie oder Strom",
  "Shown on the verpixeld wall": "Wird auf der verpixeld-Wand gezeigt",
  "All rooms in turn": "Alle Räume nacheinander",
};

class VerpixeldCard extends HTMLElement {
  static kind = "home";

  static getStubConfig(hass) {
    if (this.kind !== "room") return {};
    const area = Object.values(hass?.areas ?? {})[0];
    return area ? { area: area.area_id } : {};
  }

  static getConfigForm() {
    const kind = KINDS[this.kind];
    const schema = [];
    if (this.kind === "room") schema.push({ name: "area", selector: { area: {} } });
    const parts = Object.entries(kind.parts);
    if (parts.length) {
      schema.push({
        name: "show",
        selector: { select: { mode: "dropdown", options: parts.map(([value, label]) => ({ value, label })) } },
      });
    }
    schema.push(
      { name: "use", selector: { entity: { multiple: true } } },
      { name: "leave_out", selector: { entity: { multiple: true } } },
      { name: "demo", selector: { boolean: {} } },
    );
    const labels = {
      area: "Room",
      show: "Only a part",
      use: this.kind === "energy" ? "Always show these devices first" : "Count more than what it finds",
      leave_out: "Never show",
      demo: "Made-up values",
    };
    return {
      schema,
      computeLabel: (item) => say(labels[item.name] ?? item.name),
      computeHelper: (item) =>
        item.name === "area"
          ? say("All rooms in turn")
          : item.name === "use" && this.kind === "energy"
            ? say("Any of their sensors: power, energy or current")
            : undefined,
    };
  }

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("A card needs a configuration");
    this._config = config;
    this._shown = "";
    this._build();
    this._ask(true);
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._ask(true);
  }

  getCardSize() {
    return this._rows();
  }

  getGridOptions() {
    return { columns: 12, rows: this._rows(), min_rows: 2, min_columns: 3 };
  }

  connectedCallback() {
    this._timer ??= setInterval(() => this._ask(false), EVERY_MS);
    this._resized ??= new ResizeObserver(() => this._ask(true));
    if (this._card) this._resized.observe(this._card);
    this._ask(true);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._timer = undefined;
    this._resized?.disconnect();
    this._resized = undefined;
    this._forget();
  }

  _rows() {
    const part = this._config?.show;
    if (part) return part === "events" || part === "shield" || part === "warmth" ? 3 : 4;
    return KINDS[this.constructor.kind].rows;
  }

  _build() {
    if (this._card) return;
    const root = this.shadowRoot ?? this.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = `
      ha-card { height: 100%; min-height: 96px; overflow: hidden; background: #000; position: relative; }
      img { display: block; width: 100%; height: 100%; image-rendering: pixelated; }
      img[hidden] { display: none; }
      .note { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center;
              justify-content: center; gap: 4px; padding: 8px; text-align: center; color: #8fbceb; }
      .note[hidden] { display: none; }
      .name { font-weight: 500; color: #fff; }
      .why { font-size: 12px; opacity: 0.8; }
    `;
    this._card = document.createElement("ha-card");
    this._picture = document.createElement("img");
    this._picture.alt = "";
    this._picture.hidden = true;
    this._note = document.createElement("div");
    this._note.className = "note";
    const name = document.createElement("div");
    name.className = "name";
    this._why = document.createElement("div");
    this._why.className = "why";
    this._note.append(name, this._why);
    this._card.append(this._picture, this._note);
    root.append(style, this._card);
    this._resized?.observe(this._card);
  }

  /** Asks the host for a new picture; when the size or the configuration changed, at once. */
  async _ask(changed) {
    if (!this._hass || !this._config || !this._card || this._busy) return;
    if (!changed && (document.hidden || !this.isConnected)) return;
    const box = this._card.getBoundingClientRect();
    if (box.width < 8) return;
    const height = box.height >= 8 ? box.height : (box.width * this._rows()) / 6;
    const width = Math.max(8, Math.min(512, Math.round(box.width / LED)));
    const high = Math.max(8, Math.min(512, Math.round(height / LED)));
    this._busy = true;
    try {
      const answer = await this._hass.fetchWithAuth(PICTURE, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ card: this._config, width, height: high }),
      });
      if (!answer.ok) {
        const told = await answer.json().catch(() => ({}));
        this._fail(told.message ?? `${answer.status}`);
        return;
      }
      const url = URL.createObjectURL(await answer.blob());
      this._forget();
      this._shown = url;
      this._picture.src = url;
      this._picture.hidden = false;
      this._note.hidden = true;
    } catch (err) {
      this._fail(String(err?.message ?? err));
    } finally {
      this._busy = false;
    }
  }

  /** Without a picture the card says what it is and why there is none. */
  _fail(why) {
    this._forget();
    this._picture.hidden = true;
    this._picture.removeAttribute("src");
    this._note.hidden = false;
    const kind = KINDS[this.constructor.kind];
    const where = this._config?.area ? ` · ${this._config.area}` : "";
    this._note.firstChild.textContent = `verpixeld · ${say(kind.name)}${where}`;
    this._why.textContent = `${say("Shown on the verpixeld wall")} (${why})`;
  }

  _forget() {
    if (this._shown) URL.revokeObjectURL(this._shown);
    this._shown = "";
  }
}

function say(text) {
  const german = (document.querySelector("home-assistant")?.hass?.locale?.language ?? navigator.language).startsWith("de");
  return german ? (GERMAN[text] ?? text) : text;
}

globalThis.customCards = globalThis.customCards ?? [];
for (const [kind, about] of Object.entries(KINDS)) {
  const tag = `verpixeld-${kind}`;
  if (customElements.get(tag)) continue;
  customElements.define(tag, class extends VerpixeldCard {
    static kind = kind;
  });
  globalThis.customCards.push({
    type: tag,
    name: `verpixeld ${about.name}`,
    description: about.about,
    preview: true,
    documentationURL: "https://github.com/Jan1503/verpixeld/blob/main/docs/HA_CARDS.md",
  });
}
