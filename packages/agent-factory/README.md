# agent-factory

Rakentaa Agent Specistä testatun agenttipaketin, paketoi sen kontti-imageksi ja ottaa sen käyttöön. Factory on jaettu kolmeen vaiheeseen. Kokonaiskuva ja kohdealustat: [factory/README.md](../../factory/README.md).

| Vaihe | Komento | Tuotos | Tila |
|---|---|---|---|
| 1. Agentin teko | `agent-factory catalog`, `agent-factory build` | Työkaluluettelo ja agenttipaketti (hakemisto) | Toteutettu |
| 2. Kontitus | `agent-factory image` | Kontin rakennuskonteksti ja image | Toteutettu |
| 3. Käyttöönotto | `agent-factory deploy`, `agent-factory smoke` | Ajossa oleva, todennettu agentti | Toteutettu: Docker Compose ja Google Cloud Run (Terraform) |
| Julkaisun todisteet | `agent-factory sbom`, `keygen`, `attest`, `verify-attestation` | Sisältöluettelo ja allekirjoitettu attestaatio | Toteutettu |
| Rekisteri ja portaali | `agent-factory registry add / list / remove / portal` | Luettelo ajossa olevista agenteista ja portaalisivu | Toteutettu |
| Agenttifarmi | `agent-factory farm render / check` | Useampi agentti yhdellä palvelimella Cloudflare Tunnelin ja Accessin takana | Toteutettu |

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

### Google Cloud Run

```bash
# Image rekisteriin ja tiiviste talteen
docker tag handbook-assistant:0.1.0 europe-north1-docker.pkg.dev/PROJEKTI/agents/handbook-assistant:0.1.0
docker push europe-north1-docker.pkg.dev/PROJEKTI/agents/handbook-assistant:0.1.0
IMAGE=$(docker inspect --format '{{index .RepoDigests 0}}' europe-north1-docker.pkg.dev/PROJEKTI/agents/handbook-assistant:0.1.0)

# Tunnukset Secret Manageriin (arvo ei koskaan kulje Terraformin kautta)
printf %s "$MISTRAL_API_KEY" | gcloud secrets create mistral-key --data-file=-

agent-factory deploy dist/handbook --target cloudrun --out deploy/handbook-cr \
  --project PROJEKTI --region europe-north1 --image "$IMAGE" \
  --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY --secret MISTRAL_API_KEY=mistral-key \
  --invoker group:ai-tiimi@example.com

cd deploy/handbook-cr && terraform init && terraform apply
AGENT_TOKEN=$(gcloud auth print-identity-token) agent-factory smoke . --url "$(terraform output -raw url)"
```

`deploy` kirjoittaa Terraform-juuren (`main.tf`) ja kopion moduulista (`modules/cloud-run/`). Moduuli luo:

| Resurssi | Mitä |
|---|---|
| Palvelutili | Agentin oma identiteetti. Ei oikeuksia muuhun kuin omiin salaisuuksiinsa. |
| Salaisuuksien lukuoikeus | Vain `--pass-env`-muuttujien salaisuuksiin |
| Cloud Run -palvelu | Image tiivisteellä, malli `AGENT_MODEL`-muuttujassa, salaisuudet Secret Managerista, elossaolotarkistus, instanssien ylä- ja alaraja |
| Kutsuoikeudet | Vain `--invoker`-jäsenille. Julkinen pääsy (`allUsers`) on estetty. |

Erot Compose-kohteeseen:

- **Kutsuja tunnistetaan Googlen identiteetillä**, ei jaetulla tunnisteella. `--no-token` ei ole käytettävissä.
- **Liikenne oletuksena vain sisäverkosta ja kuormantasaajan kautta** (`--ingress internal-and-lb`). Vaihtoehdot: `internal`, `all`.
- **Image pitää kiinnittää tiivisteellä** (`…@sha256:…`), muuten käyttöönotto hylätään.
- **Savutesti tarvitsee osoitteen** (`--url`) ja identiteettitunnisteen muuttujassa `AGENT_TOKEN`.

Moduuli on validoitu Google-providerin skeemaa vasten (`terraform validate`, myös CI:ssä). Sitä ei ole ajettu oikeaa projektia vasten.

## Agenttifarmi

Farmi on joukko toisistaan riippumattomia agentteja yhdellä palvelimella saman domainin alla. Ne jakavat palvelimen, Cloudflare Tunnelin, kirjautumisen ja portaalin. Agentit eivät kutsu toisiaan. Päätös ja perustelut: [ADR 0014](../../docs/adr/0014-agenttifarmi-cloudflaren-takana.md).

```mermaid
flowchart LR
    user[Käyttäjä] --> access[Cloudflare Access] --> cf[cloudflared]
    subgraph host[Palvelin: ei avoimia portteja]
        cf --> portal[portal]
        cf --> a1[agentti 1]
        cf --> a2[agentti 2]
        a1 & a2 -.-> ollama[(Ollama, valinnainen)]
        timer[systemd-ajastin: farm check] -->|127.0.0.1| a1 & a2
        timer --> portal
    end
```

Farmi kuvataan tiedostolla; malli: [examples/farm.example.yaml](../../examples/farm.example.yaml).

```yaml
name: home
domain: example.dev
cloudflare:
  account_id: <32 merkkiä>
  zone_id: <32 merkkiä>
  team_name: <tiimi>            # <tiimi>.cloudflareaccess.com
  allow: [you@example.com]       # ketkä pääsevät sisään; ei voi olla tyhjä
portal: {hostname: agents, title: Agents}
ollama: {gpu: true}              # valinnainen: Ollama farmin sisällä; tai {url: http://host.docker.internal:11434}
public_key: keys/signing.pub     # valinnainen: jokainen agentti tarvitsee attestaation
agents:
  - bundle: dist/handbook
    hostname: handbook           # https://handbook.example.dev
    model: mistral:mistral-small-latest
    pass_env: [MISTRAL_API_KEY]
    attestation: dist/attestation.json
```

```bash
agent-factory farm render farm.yaml --out farm/

cd farm/cloudflare
export CLOUDFLARE_API_TOKEN=...          # Tunnel: Edit, Access: Apps and Policies: Edit, DNS: Edit
terraform init && terraform apply
cd ..
cp .env.example .env && chmod 600 .env   # TUNNEL_TOKEN = terraform -chdir=cloudflare output -raw tunnel_token
docker compose up -d
set -a; . ./.env; set +a
agent-factory farm check .               # tarkistaa agentit ja päivittää portaalin

# Tarkistus tunnin välein (käyttäjän systemd, ei rootia)
mkdir -p ~/.config/systemd/user && cp systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now agent-farm-home-check.timer
loginctl enable-linger "$USER"           # ajastin toimii myös uloskirjautuneena
```

| Hakemistossa | Sisältö |
|---|---|
| `compose.yaml` | Agentit, `portal` (Caddy, staattinen sivu), `cloudflared` ja valinnaisesti `ollama` |
| `.env.example` | `TUNNEL_TOKEN`, agenttien tokenit (`AGENT_TOKEN_<AGENTTI>`) ja tunnukset nimellä |
| `agents/<agentti>/deployment.json` | Käyttöönottokuvaus; `smoke` ja rekisteri lukevat sen |
| `cloudflare/` | Terraform-juuri ja moduuli `cloudflare-tunnel`: tunneli, DNS-tietueet, Access-sovellukset ja -sääntö |
| `systemd/` | Palvelu ja ajastin, jotka ajavat `farm check` -komennon |
| `registry/`, `portal/` | Rekisteri ja portaalisivu; eivät kuulu versionhallintaan |

**Tietoturva:**

- Palvelimella ei julkaista porttia ulospäin. Agentit kuuntelevat lisäksi osoitteessa `127.0.0.1` tarkistusta varten.
- Jokainen osoite (portaali ja agentit) on oma Access-sovelluksensa, ja `cloudflared` hylkää pyynnön, jossa ei ole sen sovelluksen Access-tunnistetta. Reitti ei siis aukea julkiseksi, vaikka Accessin tai DNS:n asetuksia muutettaisiin käsin.
- Agentit vaativat lisäksi omat tokeninsa.
- Kaikki kontit ajetaan lukittuina (vain luku, ei Linux-kyvykkyyksiä); Ollama tarvitsee kirjoitettavan levyn malleille.
- Terraformin tila sisältää tunnelin tokenin: pidä se poissa versionhallinnasta ja varmuuskopioi se.

Agentin rajapintaa kutsutaan komentoriviltä kirjautuneena: `cloudflared access login https://handbook.example.dev`, sitten `cloudflared access curl https://handbook.example.dev/run -H "Authorization: Bearer ..." -d '{"task": "..."}'`.

Farmitiedosto ja renderöity hakemisto kuuluvat omaan asennusrepoosi, eivät tähän repoon: ne sisältävät tilisi tunnisteet ja domainin.

## Rekisteri ja portaali

Rekisteri kertoo, mitä agentteja on ajossa, ja portaali näyttää sen sivuna.

```bash
# Lisää agentti käyttöönottokuvauksesta ja tarkista samalla ajossa oleva agentti
AGENT_TOKEN=... agent-factory registry add deploy/handbook --registry registry/
agent-factory registry add deploy/handbook-cr --registry registry/ --url https://... # Cloud Run
agent-factory registry list --registry registry/
agent-factory registry portal --registry registry/ --out portal/index.html --title "Agentit"
```

| Tila | Merkitys |
|---|---|
| `verified` | Ajossa oleva agentti täsmäsi tarkistushetkellä: oikea paketti, oikea malli, testitila pois, tunnistautuminen vaaditaan |
| `failed` | Tarkistus löysi poikkeaman; syyt näkyvät merkinnässä ja portaalissa |
| `unverified` | Lisätty ilman tarkistusta (`--no-check`) |

Merkintä tallentuu tiedostoon `registry/agents/<agentti>@<kohde>.json`, joten sama agentti voi olla rekisterissä usealla kohteella.

Portaali on yksi staattinen HTML-sivu ilman JavaScriptiä. Se näyttää jokaisesta agentista kuvauksen, omistajan, kohteen ja osoitteen, mallin, työkalut (ja mitkä vaativat hyväksynnän), rajaukset, budjetit, policyn, portin tuloksen, avoimet manuaaliset kontrollit, sen onko käytös testattu oikealla mallilla, paketin tiivisteen ja allekirjoituksen. Sivun voi julkaista minkä tahansa yhdyskäytävän takana.

## Allekirjoitus ja sisältöluettelo

```bash
agent-factory keygen --out keys/                      # Ed25519-avainpari; yksityinen avain tilassa 600
agent-factory sbom handbook-assistant:0.1.0 --out dist/sbom.json
agent-factory attest handbook-assistant:0.1.0 --bundle dist/handbook --key keys/signing.key \
  --sbom dist/sbom.json --out dist/attestation.json
agent-factory verify-attestation dist/attestation.json --public-key keys/signing.pub \
  --bundle dist/handbook --image handbook-assistant:0.1.0 --local

# Käyttöönotto vain, jos attestaatio kattaa paketin ja imagen
agent-factory deploy dist/handbook --target compose --out deploy/handbook --model ... \
  --attestation dist/attestation.json --public-key keys/signing.pub
```

| Tiedosto | Muoto | Sisältö |
|---|---|---|
| `sbom.json` | CycloneDX 1.5 | Imagen Debian- ja Python-paketit versioineen |
| `attestation.json` | in-toto Statement v1 DSSE-kuoressa, Ed25519 | Imagen tiivisteet; paketin tiiviste, spec, policy, portin tulos ja SBOM:n tiiviste |

Käyttöönotto, jolle annetaan attestaatio, tarkistaa allekirjoituksen, sen että attestaatio koskee juuri tätä pakettia, ja imagen: tiivisteellä kiinnitetyn imagen pitää olla attestaation aiheena, ja Compose-kohteessa paikallisen imagen tiivisteen pitää täsmätä. Muuten käyttöönottoa ei kirjoiteta.

Cloud Runissa käytetään rekisteritiivistettä, joten tee attestaatio pushauksen jälkeen, jolloin rekisteritiiviste on sen aiheena. Järjestys: rakenna → pushaa → attestoi → ota käyttöön.

Cloud Run -käyttöönotto varoittaa `domain:`-kutsujista (koko domainin tilit) ja `--ingress all` -asetuksesta (liikenne internetistä; kutsuoikeus vaaditaan silti).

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

- **Kolme käyttöönottokohdetta.** Compose hoitaa vain agentin, ei MCP-palveluita, niiden välistä verkkoa eikä TLS:ää. Farmi tuo TLS:n ja kirjautumisen Cloudflaren kautta, mutta ei MCP-palveluita. Cloud Run- ja Cloudflare-moduuleja ei ole ajettu oikeaa tiliä vasten.
- **Avaimet ovat tiedostoja.** Rekisterissä julkaistaviin allekirjoituksiin Sigstore/cosign on vakiintunut tapa.
- **SBOM ei kata staattisesti linkattuja binäärejä.**
- **SBOM ei ole tavu tavulta toistettava**: sen metatiedoissa on luontiaika. Toistettava ankkuri on paketin tiiviste, ja attestaatio sitoo juuri tämän SBOM-tiedoston tiivisteellään.
- **Rekisterin tila on hetkellinen**, paitsi farmissa, jossa ajastin tarkistaa agentit tunnin välein. Hälytys epäonnistuneesta tarkistuksesta puuttuu.
- **Kiinnitys kattaa työkalun kuvauksen ja skeeman, ei toteutusta.** Palvelin voi muuttaa käytöstään muuttamatta kuvausta.
- **Tynkätyökalut eivät paljasta työkalujen omia vikoja.** Niihin tarvitaan käytöstestit oikealla mallilla.
- **Rakennus tarvitsee yhteyden MCP-palveluihin.**
- **Katkennut MCP-yhteys:** jos palvelin käynnistyy uudelleen tai yhteys putoaa, se kutsu epäonnistuu ja seuraava kutsu avaa uuden yhteyden. Epäonnistunutta kutsua ei lähetetä uudelleen, koska työkalukutsu ei välttämättä ole toistettavissa.
- **Paketin eheystarkistus ei yksin ole allekirjoitus.** Se huomaa vahingossa muutetun paketin. Tahallisen väärentämisen pysäyttää allekirjoitettu attestaatio, kun käyttöönotto vaatii sen.
