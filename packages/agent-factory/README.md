# agent-factory

Rakentaa Agent Specistä testatun agenttipaketin ja paketoi sen kontti-imageksi. Factory on jaettu kolmeen vaiheeseen, joista tämä paketti toteuttaa kaksi ensimmäistä. Kokonaiskuva ja kohdealustat: [factory/README.md](../../factory/README.md).

| Vaihe | Komento | Tuotos | Tila |
|---|---|---|---|
| 1. Agentin teko | `agent-factory build` | Agenttipaketti (hakemisto) | Toteutettu |
| 2. Kontitus | `agent-factory image` | Kontin rakennuskonteksti ja image | Toteutettu |
| 3. Käyttöönotto | | Ajossa oleva agentti kohdealustalla | Ei vielä |

Riippuu paketeista `agent-spec` ja `agent-testsuite`. Ajoympäristöä se ei tuo, vaan lataa sen sovittimen nimellä.

## Pika-aloitus

```bash
# 1. Tarkista ja testaa spec, kirjoita paketti
agent-factory build examples/reference-agent.yaml --out dist/handbook \
  --policy examples/org-policy.yaml --catalog examples/tool-catalog.yaml --tasks examples/reference-tasks.yaml

# 2. Rakenna yhteinen ajoympäristö-image kerran (repon juuressa)
agent-factory runtime-dockerfile > Dockerfile.runtime
docker build -f Dockerfile.runtime -t agentsuite-runtime:0.1.0 .

# 3. Rakenna agentin image paketista
agent-factory image dist/handbook --out dist/handbook-image --build

# 4. Aja kontti testitilassa ja aja sama laatuportti sitä vasten
docker run --rm -d -p 8080:8080 -e AGENT_TEST_MODE=1 handbook-assistant:0.1.0
AGENT_URL=http://localhost:8080 agent-suite test dist/handbook/agent.yaml --policy examples/org-policy.yaml --target http
```

## Vaihe 1: agenttipaketti

`agent-factory build` ei kirjoita mitään, ellei kaikki mene läpi:

1. Spec, policy, työkaluluettelo ja tehtävätiedosto ovat kelvollisia.
2. Spec täyttää policyn ja työkaluluettelon (sama tarkistus kuin `agent-suite lint`).
3. Agentti läpäisee valvontatestit sellaisena kuin ajoympäristö sen tarjoilee.

Jos jokin kaatuu, komento kertoo syyt ja palauttaa virhekoodin.

Paketin sisältö:

| Tiedosto | Sisältö |
|---|---|
| `agent.yaml` | Spec |
| `policy.yaml`, `catalog.yaml`, `tasks.yaml` | Mitä vasten spec tarkistettiin ja millä se mitataan (jos annettu) |
| `report.json`, `report.md` | Laatuportin raportti |
| `bundle.json` | Manifesti: jokaisen tiedoston tiiviste, paketin tiiviste, ajoympäristö, portin tulos |

Paketti on toistettava: sama syöte tuottaa saman tiivisteen. Siinä ei ole aikaleimoja.

`agent-factory verify dist/handbook` tarkistaa, että paketti on koskematon ja läpäissyt porttinsa. Muutettu, lisätty tai puuttuva tiedosto kaataa tarkistuksen.

Manifesti kertoo myös, mitä portti **ei** kattanut: manuaaliset kontrollit, jotka odottavat ihmistä, ja sen, ettei mallin käytöstä ole testattu. Läpäisty portti ei ole valmis julkaisu.

## Vaihe 2: kontti-image

Image on kaksikerroksinen:

| Kerros | Sisältö | Rakennetaan |
|---|---|---|
| Ajoympäristö (`agentsuite-runtime`) | Python, agenttisilmukka, valvonta, mallisovittimet, HTTP-palvelin | Kerran, ja uudelleen tietoturvapäivityksissä |
| Agentti | Agenttipaketti hakemistossa `/agent` | Jokaiselle agentille ja versiolle |

`agent-factory image` tarkistaa paketin ja kirjoittaa rakennuskontekstin: `Dockerfile` ja paketin kopio. Specin ja policyn vapaat tekstikentät (esim. omistaja) suojataan ennen kuin ne päätyvät Dockerfileen, ja rivinvaihdon tai muun ohjausmerkin sisältävä arvo hylätään. Valitsin `--build` ajaa myös `docker build`. Imageen tulevat tunnisteet (labels) paketin ja specin tiivisteistä sekä policysta, joten ajossa olevasta kontista näkee, mistä se on rakennettu.

Kontti ajetaan käyttäjänä 10001, ei rootina.

**Yritysverkon välityspalvelin:** jos verkossasi on TLS-liikennettä avaava välityspalvelin, anna sen varmenne ajoympäristön rakennukselle salaisuutena. Se ei tallennu imageen:

```bash
docker build --secret id=pip_ca,src=/polku/ca.crt -f Dockerfile.runtime -t agentsuite-runtime:0.1.0 .
```

## Kontin rajapinta

| Polku | Kuvaus |
|---|---|
| `GET /healthz` | Elossaolotarkistus |
| `GET /agent` | Agentin kortti: nimi, tarkoitus, myönnetyt työkalut, budjetit, paketin tiiviste, policy, malli |
| `POST /run` | `{"task": "..."}` → `{"output": "...", "trace": {...}}` |
| `GET /tools` | Ajoympäristön työkalut. Vain testitilassa. |

| Ympäristömuuttuja | Merkitys |
|---|---|
| `AGENT_MODEL` | Malli muodossa `profiili:malli`, tai pelkkä profiili, jolloin taso tulee specistä. Tunnukset profiilin ympäristömuuttujista (esim. `MISTRAL_API_KEY`). |
| `AGENT_PROVIDERS` | Polku omaan profiilitiedostoon |
| `AGENT_TOKEN` | Jos asetettu, kutsuilta vaaditaan `Authorization: Bearer <token>` |
| `AGENT_TEST_MODE` | `1` sallii testisuiten korvata mallin skriptillä ja avaa `/tools`-polun |
| `PORT` | Kuunneltava portti (oletus 8080) |

Kontti tarkistaa paketin käynnistyessään ja kieltäytyy käynnistymästä, jos pakettia on muutettu rakennuksen jälkeen tai se ei läpäissyt porttiaan. Myös ylimääräinen tiedosto lasketaan muutokseksi, joten älä liitä (bind mount) mitään hakemistoon `/agent`.

### Tietoturvahuomiot

- **Palvelimessa ei ole käyttäjähallintaa eikä TLS:ää.** Se on tarkoitettu yhdyskäytävän taakse tai yksityiseen verkkoon. `AGENT_TOKEN` on yksi jaettu salaisuus, ei käyttäjäkohtainen tunnistautuminen.
- **Testitila pois tuotannossa.** Testitilassa kutsuja voi korvata mallin skriptillä. Valvonta pätee silti, mutta kutsuja voi ajaa myönnettyjä työkaluja ilman oikean mallin harkintaa. Kortti (`/agent`) näyttää, onko testitila päällä.
- **Sama image testiin ja tuotantoon.** Ero on vain ympäristömuuttujissa, joten testattu image on se, joka julkaistaan.

## Toisen ajoympäristön tuki

Factory lataa ajoympäristön sovittimen nimellä (`--adapter`, oletus `agent_runtime.adapter`). Sovitin on moduuli, jossa on:

| Nimi | Tarkoitus |
|---|---|
| `NAME` | Ajoympäristön nimi manifestiin |
| `DEFAULT_TOOLS` | Oletustyökalujen viite `moduuli:funktio` |
| `target(spec, tools_ref)` | Agentti testattavana kohteena, sellaisena kuin se tarjoillaan |
| `RUNTIME_DOCKERFILE` | Yhteisen ajoympäristö-imagen Dockerfile |

## Rajoitteet

- **Työkalut ovat Python-funktioita ajoympäristön sisällä.** Omat työkalut annetaan valitsimella `--tools moduuli:funktio`, ja moduulin pitää olla asennettuna ajoympäristö-imageen. Työkalut erillisinä MCP-palveluina eivät ole vielä mukana, joten valmiina toimivat vain referenssityökalut.
- **Käytöstestit kontin yli eivät ole vielä mukana.** HTTP-kohde ajaa valvontatestit. Mallin käytöstä mittaavat alueet ajetaan toistaiseksi prosessin sisäisellä kohteella.
- **Imagea ei allekirjoiteta eikä sille tuoteta sisältöluetteloa (SBOM).** Tiivisteet ovat tunnisteissa, mutta kryptografinen allekirjoitus puuttuu.
- **Käyttöönottovaihetta ei ole.** Image ajetaan käsin (`docker run`) tai omilla työkaluillasi.
- **Paketin eheystarkistus ei ole allekirjoitus.** Se huomaa vahingossa tai huolimattomasti muutetun paketin. Se ei estä hyökkääjää, joka kirjoittaa myös manifestin uudelleen.
