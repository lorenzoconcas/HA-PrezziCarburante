/* Custom Lovelace card for on-demand nearby fuel searches. */
class PrezziCarburanteCard extends HTMLElement {
  setConfig(config) {
    if (!config.location_entity) throw new Error("Configura location_entity");
    this.config = {
      title: "Distributori vicini",
      fuel: "benzina",
      radius: 5,
      results: 5,
      ...config,
    };
  }

  set hass(hass) {
    this._hass = hass;
    this.render();
  }

  getCardSize() { return 4; }

  async search() {
    this.loading = true;
    this.error = "";
    this.render();
    try {
      const response = await this._hass.callWS({
        type: "call_service",
        domain: "prezzi_carburante",
        service: "search_nearby",
        service_data: {
          location_entity: this.config.location_entity,
          fuel: this.config.fuel,
          radius: this.config.radius,
          results: this.config.results,
        },
        return_response: true,
      });
      this.stations = response?.response?.stations ?? response?.stations ?? [];
    } catch (err) {
      this.error = err.message || "Ricerca non riuscita";
    }
    this.loading = false;
    this.render();
  }

  render() {
    if (!this._hass || !this.config) return;
    const rows = (this.stations || []).map((station) => `
      <div class="station">
        <div class="name">${this.escape(station.gestore || station.nome || "Distributore")}</div>
        <div>${this.escape(station.indirizzo || "")}</div>
        <div class="details"><b>${Number(station.prezzo).toFixed(3)} €/L</b>
          · ${this.escape(station.distanza)} km · ${station.self ? "Self" : "Servito"}</div>
        <div class="date">Prezzo comunicato: ${this.escape(station.data || "n/d")}</div>
      </div>`).join("");
    this.innerHTML = `
      <ha-card header="${this.escape(this.config.title)}">
        <div class="content">
          <div class="summary">${this.escape(this.config.fuel)} · raggio ${this.config.radius} km · fino a ${this.config.results}</div>
          <mwc-button raised id="search" ${this.loading ? "disabled" : ""}>
            ${this.loading ? "Ricerca…" : "Cerca distributori"}
          </mwc-button>
          ${this.error ? `<div class="error">${this.escape(this.error)}</div>` : ""}
          ${rows ? `<div class="results">${rows}</div>` : ""}
          ${this.stations && this.stations.length === 0 ? "<div>Nessun distributore trovato nel raggio.</div>" : ""}
        </div>
      </ha-card>
      <style>
        .content { padding: 16px; } .summary { color: var(--secondary-text-color); margin-bottom: 12px; text-transform: capitalize; }
        .results { margin-top: 12px; } .station { padding: 12px 0; border-top: 1px solid var(--divider-color); }
        .name { font-weight: 600; } .details { margin-top: 4px; } .date { color: var(--secondary-text-color); font-size: 0.85em; margin-top: 3px; }
        .error { color: var(--error-color); padding-top: 12px; }
      </style>`;
    this.querySelector("#search")?.addEventListener("click", () => this.search());
  }

  escape(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[char]);
  }
}

if (!customElements.get("prezzi-carburante-card")) {
  customElements.define("prezzi-carburante-card", PrezziCarburanteCard);
}
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "prezzi-carburante-card")) window.customCards.push({
  type: "prezzi-carburante-card",
  name: "Prezzi Carburante: vicini",
  description: "Cerca su richiesta i distributori più vicini.",
});
