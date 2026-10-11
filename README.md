# Prezzi Carburante Italia per Home Assistant

Integrazione custom per Home Assistant, basata sull'API pubblica descritta in
[dstmrk/prezzi-carburante](https://github.com/dstmrk/prezzi-carburante).

La ricerca di una stazione accetta un CAP italiano tramite Nominatim; le coordinate sono richieste solo se il CAP non viene specificato. La geocodifica è inviata su richiesta, memorizzata in cache e attribuita a © OpenStreetMap contributors. L'istanza pubblica è soggetta alla [policy d'uso di Nominatim](https://operations.osmfoundation.org/policies/nominatim/).

## Installazione manuale

1. Copia `custom_components/prezzi_carburante` in `<config>/custom_components/`.
2. Copia `www/prezzi-carburante-card.js` in `<config>/www/`.
3. Riavvia Home Assistant e aggiungi **Prezzi Carburante Italia** da Impostazioni → Dispositivi e servizi.
4. Apri le opzioni dell'integrazione e scegli **Aggiungi un distributore** o **Rimuovi un distributore**. Per aggiungerne uno, inserisci nome e carburante, poi un CAP italiano oppure latitudine e longitudine. Il CAP viene risolto su Nominatim solo quando invii il modulo; se restituisce più località, scegli quella corretta. Se la ricerca trova più distributori compatibili, scegli dall'elenco verificando indirizzo, gestore, distanza e ID. Geocodifica © OpenStreetMap contributors.
5. Registra la risorsa Lovelace `/local/prezzi-carburante-card.js` come tipo **Modulo JavaScript**. Poi aggiungi una scheda manuale:

```yaml
type: custom:prezzi-carburante-card
title: Distributori vicini
location_entity: device_tracker.telefono
fuel: benzina
radius: 10
results: 5
```

Il pulsante richiama `prezzi_carburante.search_nearby` solo quando viene premuto. Il servizio restituisce una risposta strutturata (`stations`, `fuel`, coordinate); inoltre emette l'evento `prezzi_carburante_nearby_updated`. Le ricerche dei vicini non vengono pianificate né ripetute automaticamente.

I sensori dei distributori configurati singolarmente interrogano invece il prezzo ogni ora (intervallo modificabile, da 15 a 1440 minuti). L'endpoint scelto è `/api/prezzo` e restituisce prezzo e metadati.

## API

L'URL API predefinito è `https://prezzi-carburante.onrender.com`; durante l'aggiunta di una stazione è possibile specificare un endpoint alternativo compatibile.
