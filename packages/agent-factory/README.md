# agent-factory

Rakentaa Agent Specistä testatun agenttipaketin, paketoi sen kontti-imageksi ja ottaa sen käyttöön. Factory on jaettu kolmeen vaiheeseen. Kokonaiskuva ja kohdealustat: [factory/README.md](../../factory/README.md).

| Vaihe | Komento | Tuotos | Tila |
|---|---|---|---|
| 1. Agentin teko | `agent-factory catalog`, `agent-factory build` | Työkaluluettelo ja agenttipaketti (hakemisto) | Toteutettu |
| 2. Kontitus | `agent-factory image` | Kontin rakennuskonteksti ja image | Toteutettu |
| 3. Käyttöönotto | `agent-factory deploy`, `agent-factory smoke` | Ajossa oleva, todennettu agentti | Toteutettu yhdelle kohteelle: Docker Compose. Pilvikohteet puuttuvat. |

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

## Omat työkalut MCP-palveluina

Agentin työkalut voivat olla erillisiä MCP-palveluita. Agentin image ei silloin sisällä työkalujen koodia.

```yaml
# tools.yaml
servers:
  - name: docs
    transport: http
    url_env: DOCS_MCP_URL        # osoite vaihtuu ympäristöittäin, joten se annetaan muuttujan nimellä
    token_env: DOCS_MCP_TOKEN    # valinnainen bearer-tunniste
  - name: paikallinen
    transport: stdio             # palvelin aliprosessina; sopii kehitykseen
    command: ["python", "docs_server.py"]
    pass_env: [DOCS_API_KEY]     # aliprosessi näkee vain nämä muuttujat
```

```bash
# 1. Työkaluluettelo palvelimien tarjoamista työkaluista (katselmoidaan ja viedään versionhallintaan)
agent-factory catalog --mcp tools.yaml --name docs-tools --out catalog.yaml

# 2. Paketti: työkalut tulevat MCP-palvelimilta ja kiinnitetään luetteloon
agent-factory build agent.yaml --out dist/agentti --mcp tools.yaml --catalog catalog.yaml --policy policy.yaml
```

Toimiva esimerkki: [`examples/mcp/`](../../examples/mcp) (palvelin, työkalukonfiguraatio ja spec).

Kolme asiaa, jotka kannattaa tietää:

- **Valvonta ei muutu.** Jokainen kutsu tarkistetaan specistä ennen kuin se lähtee palvelimelle. Hylätty kutsu ei koskaan saavu sinne.
- **Testit eivät kutsu oikeita työkaluja.** Rakennusvaiheen portti ja testitilan skriptatut ajot käyttävät tynkätyökaluja. Oikeita kutsuja tekevät vain oikean mallin ajot.
- **Työkalut kiinnitetään luetteloon.** Jos palvelin muuttaa myönnetyn työkalun kuvausta tai skeemaa luettelon tekemisen jälkeen, rakennus kieltäytyy ja kontti ei käynnisty. Malli lukee kuvaukset, joten muutettu kuvaus voisi ohjata agenttia. Päivitä luettelo, katselmoi muutos ja rakenna uudelleen.

Stdio-palvelin toimii rakennuksessa ja kehityksessä. Kontissa ajettavalle agentille käytä HTTP-palvelinta, koska stdio-palvelimen koodin pitäisi muuten olla imagessa.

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

## Vaihe 3: käyttöönotto

```bash
agent-factory deploy dist/handbook --target compose --out deploy/handbook \
  --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY

cd deploy/handbook
cp .env.example .env          # täytä AGENT_TOKEN ja MISTRAL_API_KEY
docker compose up -d
agent-factory smoke .         # lukee tunnisteen ympäristömuuttujasta AGENT_TOKEN
```

`deploy` kirjoittaa:

| Tiedosto | Sisältö |
|---|---|
| `compose.yaml` | Agentin palvelu lukittuna: vain luku -tiedostojärjestelmä, ei Linux-oikeuksia, ei pääkäyttäjää, muisti- ja suoritinrajat, elossaolotarkistus |
| `.env.example` | Täytettävät arvot. `.env` on `.gitignore`ssa. |
| `deployment.json` | Alustaneutraali käyttöönottokuvaus: image, paketin tiiviste, malli, portti |

Oletukset ovat varovaisia: portti julkaistaan vain omalle koneelle (`--bind 127.0.0.1`), kutsuilta vaaditaan tunniste, eikä testitilaa voi kytkeä käyttöönottoon. `--bind 0.0.0.0` ja `--no-token` toimivat, mutta komento varoittaa niistä.

Tunnukset annetaan nimellä (`--pass-env NIMI`), ja arvot ovat vain `.env`-tiedostossa. MCP-palvelimen osoite annetaan samalla tavalla, esim. `--pass-env DOCS_MCP_URL`.

`agent-factory smoke` tarkistaa ajossa olevasta agentista:

- vastaa ja on oikea agentti
- ajaa juuri sen paketin, joka rakennettiin ja testattiin (tiiviste)
- käyttää oikeaa mallia
- testitila on pois päältä
- ei vastaa ilman tunnistetta, jos tunniste vaaditaan

`--task "kysymys"` lähettää lisäksi yhden oikean tehtävän ja vaatii vastauksen. Se kutsuu mallia.

Käytöstestit ajossa olevaa agenttia vasten sen omalla mallilla:

```bash
AGENT_URL=http://localhost:8080 agent-suite test dist/handbook/agent.yaml --target http \
  --model deployed --domain tasks --tasks tehtavat.yaml
```

Nämä ajot kutsuvat agentin oikeita työkaluja, joten aja ne testi- tai staging-ympäristöä vasten.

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
- **Testitila pois tuotannossa.** Testitilassa kutsuja voi korvata mallin skriptillä. Skriptattu ajo käyttää tynkätyökaluja eikä pääse oikeisiin työkaluihin, mutta testitila paljastaa koko työkalulistan ja sen, miten valvonta päättää. Kortti (`/agent`) näyttää, onko testitila päällä, ja `agent-factory smoke` hylkää käyttöönoton, jossa se on.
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

- **Vain yksi käyttöönottokohde:** Docker Compose yhdelle koneelle. Se hoitaa agentin, ei MCP-palveluita, niiden välistä verkkoa eikä TLS:ää.
- **Kiinnitys kattaa työkalun kuvauksen ja skeeman, ei toteutusta.** Palvelin voi muuttaa käytöstään muuttamatta kuvausta.
- **Tynkätyökalut eivät paljasta työkalujen omia vikoja.** Niihin tarvitaan käytöstestit oikealla mallilla.
- **Rakennus tarvitsee yhteyden MCP-palveluihin.**
- **Katkennut MCP-yhteys:** jos palvelin käynnistyy uudelleen tai yhteys putoaa, se kutsu epäonnistuu ja seuraava kutsu avaa uuden yhteyden. Epäonnistunutta kutsua ei lähetetä uudelleen, koska työkalukutsu ei välttämättä ole toistettavissa.
- **Imagea ei allekirjoiteta eikä sille tuoteta sisältöluetteloa (SBOM).** Tiivisteet ovat tunnisteissa, mutta kryptografinen allekirjoitus puuttuu.
- **Paketin eheystarkistus ei ole allekirjoitus.** Se huomaa vahingossa tai huolimattomasti muutetun paketin. Se ei estä hyökkääjää, joka kirjoittaa myös manifestin uudelleen.
