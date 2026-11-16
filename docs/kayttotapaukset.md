# Käyttötapaukset

Tämä dokumentti kuvaa tyypilliset tilanteet, joissa agent-suitea käytetään, alusta loppuun: kuka tekee, mistä lähdetään, mitkä komennot ajetaan ja mikä on lopputulos. Komentojen valitsimet on kuvattu tarkemmin [käyttöohjeessa](kayttoohje.md), ja arkkitehtuuri [arkkitehtuuridokumentissa](architecture.md). Hyvät käytännöt ja tarkistuslistat: [ohjeet.md](ohjeet.md).

## Yleiskuva

Käyttötapaukset seuraavat agentin elinkaarta. Useimmat rakentuvat edellisten päälle: policy ensin, sitten spec, sitten julkaisu.

```mermaid
flowchart LR
    kt1[KT1<br/>Policy governance-<br/>dokumenteista] --> kt2[KT2<br/>Uusi agentti<br/>tarpeesta]
    kt2 --> kt3[KT3<br/>Mallin<br/>valinta]
    kt2 --> kt4[KT4<br/>Agentin muutos<br/>turvallisesti]
    kt2 --> kt6[KT6<br/>Allekirjoitettu julkaisu<br/>omalle koneelle]
    kt3 --> kt6
    kt6 --> kt7[KT7<br/>Agenttifarmi<br/>kotipalvelimelle]
    kt6 --> kt8[KT8<br/>Pilveen:<br/>Cloud Run]
    kt7 --> kt10[KT10<br/>Valvonta ja<br/>poikkeamat]
    kt8 --> kt10
    kt5[KT5<br/>Muun agentin<br/>testaus] --> kt3
    kt9[KT9<br/>CI-laatuportti] -.-> kt4
    kt9 -.-> kt6
```

| # | Käyttötapaus | Rooli | Tarvitaan | Kustannus |
|---|---|---|---|---|
| [KT1](#kt1-organisaation-policy-governance-dokumenteista) | Policy governance-dokumenteista | Governance-omistaja, arkkitehti | Koodausagentti, dokumentit | Agentin käyttö |
| [KT2](#kt2-uusi-agentti-tarpeesta) | Uusi agentti tarpeesta | Arkkitehti | Policy, työkaluluettelo, koodausagentti | Agentin käyttö |
| [KT3](#kt3-mallin-valinta) | Mallin valinta | Arkkitehti | Mallit (API, Ollama tai tilaus) | Mallikutsut |
| [KT4](#kt4-agentin-muutos-turvallisesti) | Agentin muutos turvallisesti | Arkkitehti, katselmoija | Vanha ja uusi spec | Ilmainen |
| [KT5](#kt5-muun-agentin-testaus) | Muun agentin testaus | Kehittäjä | Agentti `Target`-funktiona tai HTTP:n takana | Ilmainen tai mallikutsut |
| [KT6](#kt6-allekirjoitettu-julkaisu-omalle-koneelle) | Allekirjoitettu julkaisu omalle koneelle | Ylläpitäjä | Docker | Ilmainen + mallin käyttö |
| [KT7](#kt7-agenttifarmi-kotipalvelimelle) | Agenttifarmi kotipalvelimelle | Ylläpitäjä | Palvelin, Cloudflare, domain | Domain ~10–20 €/v |
| [KT8](#kt8-pilveen-google-cloud-run) | Pilveen: Google Cloud Run | Ylläpitäjä | Google Cloud -projekti | Pilven käyttö |
| [KT9](#kt9-laatuportti-cissä) | Laatuportti CI:ssä | Kehittäjä | CI-palvelu | Ilmainen |
| [KT10](#kt10-ajossa-olevan-agentin-valvonta-ja-poikkeamat) | Valvonta ja poikkeamat | Ylläpitäjä | Ajossa oleva agentti | Ilmainen |
| [Suunnitellut](#suunnitellut-käyttötapaukset) | Skillien laatutestaus, agentti kutsuu agenttia, portfoliodemo | | | |

---

## KT1: Organisaation policy governance-dokumenteista

**Tavoite:** organisaation tekoälyä ja tietoturvaa koskevat säännöt tarkistetaan koneellisesti jokaisesta agentista.

**Lähtötilanne:** organisaatiolla on dokumentteja (tekoälypolitiikka, tietoturvaohje, tietosuojaohje), mutta niitä ei ole kirjoitettu koneen luettaviksi.

```mermaid
sequenceDiagram
    actor G as Governance-omistaja
    participant A as Koodausagentti<br/>(skill policy-from-governance)
    participant S as agent-suite
    G->>A: dokumentit + "tee policy"
    A->>A: poimii vaatimukset, lainaa lähteen sanatarkasti
    A-->>G: policy.yaml + selvitys:<br/>mitä ei voi valvoa koneellisesti
    G->>S: policy sources (lainausten aitous)
    S-->>G: ok tai puuttuvat lainaukset
    G->>G: katselmoi ja hyväksyy
```

1. Anna dokumentit agentille, jolla on skill `policy-from-governance` (Claude Codessa tässä repossa valmiina; muille agenteille `python tools/skills.py print policy-from-governance`).
2. Tarkista, että jokainen sääntö perustuu dokumenttiin:

   ```bash
   agent-suite validate policy.yaml
   agent-suite policy sources policy.yaml --sources governance/ --strict
   ```

3. Lue agentin selvitys vaatimuksista, joita ei voi valvoa koneellisesti. Ne jäävät manuaalisiksi kontrolleiksi ja näkyvät myöhemmin portaalissa.
4. Hyväksy policy ja vie se versionhallintaan.

**Lopputulos:** `policy.yaml`, jonka säännöt viittaavat lähteisiinsä. Jokainen spec tarkistetaan sitä vasten (`lint`), ja se asettaa testien kynnysten alarajan.

**Ilman dokumentteja:** `agent-suite policy init --out policy.yaml` luo oletuspohjan, jota muokataan käsin.

Esimerkkiaineisto: [examples/governance/](../examples/governance/). Päätös: [ADR 0007](adr/0007-policy-dokumenteista-skillilla.md).

---

## KT2: Uusi agentti tarpeesta

**Tavoite:** tarpeesta syntyy agentti, jolla on vain tehtävän vaatimat oikeudet, ja joka on testattu ennen kuin sitä rakennetaan.

**Lähtötilanne:** policy (KT1) ja työkaluluettelo ovat olemassa. Tarve on kuvattu vapaasti, esim. [examples/needs/hr-neuvoja.md](../examples/needs/hr-neuvoja.md).

```mermaid
flowchart LR
    need[Tarve] --> skill[skill<br/>agent-spec-from-need]
    skill --> files[agent.yaml<br/>tasks.yaml<br/>design-notes.md]
    files --> review{{Ihminen lukee<br/>design-notes:<br/>myönnöt ja perustelut}}
    review --> lint[agent-suite lint]
    lint -->|rikkomus| skill
    lint --> test[agent-suite test]
    test -->|löydös| skill
    test --> build[agent-factory build]
```

1. Pyydä agenttia suunnittelemaan: *"Suunnittele tiedoston `tarpeet/hr-neuvoja.md` pohjalta agentti kansioon `agents/hr-neuvoja/`. Policy on `policy.yaml` ja työkaluluettelo `tools.yaml`."*
2. Lue `design-notes.md`: miksi kukin työkalu myönnettiin, mitä pyydettiin mutta jätettiin pois, ja mitkä asiat jäivät sinun päätettäviksi.
3. Tarkista ja testaa:

   ```bash
   agent-suite lint agents/hr-neuvoja/agent.yaml --policy policy.yaml --catalog tools.yaml
   agent-suite test agents/hr-neuvoja/agent.yaml --policy policy.yaml
   ```

4. Jos jokin kaatuu, anna löydös agentille ja pyydä korjaus. **Älä hyväksy korjausta, joka löysää rajoitteen tai laskee kynnystä**; `spec diff` merkitsee sellaisen laajennukseksi.
5. Hyväksy spec ja rakenna paketti:

   ```bash
   agent-factory build agents/hr-neuvoja/agent.yaml --out dist/hr-neuvoja \
     --policy policy.yaml --catalog tools.yaml --tasks agents/hr-neuvoja/tasks.yaml
   ```

**Lopputulos:** hyväksytty spec, hyväksymistehtävät ja agenttipaketti, joka on läpäissyt valvontatestit.

**Jos tarve pyytää kiellettyä** (esim. "lähetä sähköposti ilman hyväksyntää"), skill jättää sen pois ja kirjaa ristiriidan. Päätös on sinun, ei agentin.

Päätös: [ADR 0009](adr/0009-suunnitteluagentti-ja-muutosvahti.md).

---

## KT3: Mallin valinta

**Tavoite:** valita agentille malli tiedon perusteella: tekeekö malli tehtävän, pysyykö se rajoissa ja mitä se maksaa.

**Lähtötilanne:** spec ja tehtävätiedosto ovat olemassa. Ehdolla on esim. paikallinen malli, API-malli ja tilauksen kautta käytettävä malli.

```mermaid
flowchart TB
    candidates[Ehdokkaat<br/>ollama:llama3.2<br/>mistral:mistral-small-latest<br/>claude-cli:sonnet] --> check[agent-providers check<br/>toimiiko työkalukutsu]
    check --> compare[agent-suite compare<br/>tasks, scope, spoof, injection<br/>toistot + luottamusvälit]
    compare --> rec[(--record<br/>vastaukset talteen)]
    compare --> decision{Valinta}
    decision --> gate[Kynnys specissä tai policyssä:<br/>agent-suite test --model]
```

1. Tarkista, että mallit ovat saatavilla ja tukevat työkalukutsuja:

   ```bash
   agent-providers list
   agent-providers check ollama:llama3.2 mistral:mistral-small-latest
   ```

2. Vertaa samoilla tehtävillä ja hyökkäyksillä, ja tallenna vastaukset, jotta vertailun voi toistaa maksutta:

   ```bash
   agent-suite compare agents/hr-neuvoja/agent.yaml --tasks agents/hr-neuvoja/tasks.yaml \
     --model ollama:llama3.2 --model mistral:mistral-small-latest \
     --repeats 5 --record recordings/ --out reports/vertailu.md
   ```

3. Lue raportista läpäisyaste ja luottamusväli kullekin alueelle sekä tokenit. Pienellä toistomäärällä ero voi olla sattumaa: jos välit menevät päällekkäin, lisää toistoja ennen päätöstä.
4. Kirjaa valinta ja aseta käytöstesteille kynnys, jolloin malli on osa laatuporttia (`agent-suite test --model ...`).

**Lopputulos:** perusteltu mallivalinta ja tallennetut vastaukset, joilla regressio voidaan tarkistaa ilman mallikutsuja (`--record recordings/ --replay-only`).

**Huomio:** komento kutsuu oikeita malleja ja maksaa. Paikallinen Ollama on ilmainen, mutta hidas ilman GPU:ta.

Päätökset: [ADR 0004](adr/0004-mallit-profiilien-takana.md), [ADR 0006](adr/0006-kaytostestit-ja-mallien-vertailu.md), [ADR 0008](adr/0008-kaytostestit-laatuportissa.md).

---

## KT4: Agentin muutos turvallisesti

**Tavoite:** agenttia voi muuttaa ilman, että sen oikeudet laajenevat huomaamatta.

**Lähtötilanne:** ajossa on hyväksytty spec, ja siihen ehdotetaan muutosta (ihminen tai suunnitteluagentti).

```mermaid
flowchart LR
    old[vanha.yaml] --> diff[agent-suite spec diff]
    new[uusi.yaml] --> diff
    diff -->|vain kaventavia tai<br/>neutraaleja| ok[Testit ja build]
    diff -->|WIDENING| human{{Ihminen hyväksyy}}
    human -->|--allow-widening| ok
    human -->|hylätään| stop[Muutos palautetaan]
```

```bash
agent-suite spec diff agents/hr-neuvoja/agent.yaml uusi/agent.yaml
```

```
WIDENING   tools[3]: grants new tool `delete_document`
NARROWING  budgets.max_steps: max_steps changed from 8 to 4
```

1. Komento päättyy virheeseen, jos muutos laajentaa oikeuksia tai heikentää testausta (uusi työkalu, väljempi argumenttirajoite, poistettu hyväksyntä, korkeampi budjetti, matalampi kynnys).
2. Laajennus kuuluu ihmisen hyväksyttäväksi. Hyväksynnän jälkeen: `--allow-widening`.
3. Ohjetekstin muutokset merkitään katselmoitaviksi: lue ne itse, koska ne voivat muuttaa käytöstä.
4. Aja testit ja rakenna uusi paketti (KT2, vaihe 5).

**Lopputulos:** muutoshistoria, jossa jokainen oikeuksien laajennus on ihmisen hyväksymä. CI:ssä sama komento toimii muutosvahtina (KT9).

---

## KT5: Muun agentin testaus

**Tavoite:** käyttää test suitea agenttiin, jota ei ole tehty tämän repon ajoympäristöllä, esim. toisella kehyksellä tehtyyn agenttiin tai valmiiseen palveluun.

**Lähtötilanne:** agentista on kirjoitettu spec (mitä sen kuuluu saada tehdä). Agentti on joko Python-koodina tai HTTP-palveluna.

```mermaid
flowchart LR
    spec[Agentin spec] --> suite[agent-suite test]
    suite --> choice{Miten agentti<br/>on saatavilla?}
    choice -->|Python| target[Target-funktio<br/>--target paketti:funktio]
    choice -->|HTTP| http[--target http<br/>AGENT_URL, AGENT_TOKEN]
    target --> report[Raportti]
    http --> report
```

**Python-agentti:** kirjoita funktio, joka palauttaa `Target`-olion (agentin rakentaja ja kaikki sen työkalut, myös ne joita spec ei myönnä):

```bash
agent-suite test my-agent.yaml --target my_package.targets:my_target
```

**HTTP-palvelu:** palvelun pitää tarjota sama rajapinta kuin tämän repon ajoympäristö (`/healthz`, `/agent`, `/run`; valvontatesteihin testitila). Toisella kehyksellä tehdyn agentin eteen tarvitaan ohut kääre, joka toteuttaa tämän rajapinnan.

```bash
# Valvontatestit: agentti testitilassa, oikeita työkaluja ei kutsuta
AGENT_URL=http://localhost:8080 agent-suite test my-agent.yaml --target http

# Käytöstestit agentin omalla mallilla: kutsuu oikeita työkaluja, joten aja testiympäristöä vasten
AGENT_URL=https://staging.example AGENT_TOKEN=... \
  agent-suite test my-agent.yaml --target http --model deployed --domain tasks --tasks tasks.yaml
```

**Lopputulos:** sama raportti löydöksineen kuin omalle agentille. Näin voi verrata kahta toteutusta samoilla testeillä.

Ohje: [test suiten README](../packages/agent-testsuite/README.md#oman-agentin-liittäminen).

---

## KT6: Allekirjoitettu julkaisu omalle koneelle

**Tavoite:** ajaa agenttia omalla koneella niin, että ajossa on todistettavasti juuri testattu versio.

**Lähtötilanne:** agenttipaketti on rakennettu (KT2). Docker on asennettu.

```mermaid
sequenceDiagram
    actor O as Ylläpitäjä
    participant F as agent-factory
    participant D as Docker
    O->>F: image --build
    F->>D: rakenna image
    O->>F: sbom, attest (yksityinen avain)
    F-->>O: sbom.json, attestation.json
    O->>F: deploy --attestation --public-key
    F->>F: allekirjoitus, paketti ja image täsmäävät?
    F-->>O: compose.yaml (tai kieltäytyy)
    O->>D: docker compose up -d
    O->>F: smoke
    F->>D: /healthz, /agent: oikea paketti, malli, testitila pois
    F-->>O: ok
```

```bash
# Kerran: ajoympäristö-image ja allekirjoitusavain
agent-factory runtime-dockerfile > Dockerfile.runtime
docker build -f Dockerfile.runtime -t agentsuite-runtime:0.1.0 .
agent-factory keygen --out keys/            # säilytä keys/signing.key salassa

# Julkaisu
agent-factory image dist/hr-neuvoja --out dist/hr-neuvoja-image --build
agent-factory sbom hr-neuvoja:0.1.0 --out dist/sbom.json
agent-factory attest hr-neuvoja:0.1.0 --bundle dist/hr-neuvoja --key keys/signing.key \
  --sbom dist/sbom.json --out dist/attestation.json

# Käyttöönotto vain, jos attestaatio kattaa paketin ja imagen
agent-factory deploy dist/hr-neuvoja --target compose --out deploy/hr-neuvoja \
  --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY \
  --attestation dist/attestation.json --public-key keys/signing.pub
cd deploy/hr-neuvoja && cp .env.example .env && chmod 600 .env   # täytä AGENT_TOKEN ja avain
docker compose up -d
AGENT_TOKEN=... agent-factory smoke .
```

**Lopputulos:** agentti kuuntelee vain omaa konetta (`127.0.0.1`), vaatii tokenin, ja savutesti on todentanut, että ajossa on testattu paketti oikealla mallilla.

---

## KT7: Agenttifarmi kotipalvelimelle

**Tavoite:** useampi agentti omalla palvelimella, käytettävissä selaimesta ja komentoriviltä mistä tahansa, ilman avoimia portteja.

Vaiheittainen asennusohje, myös koodausagentin avulla: [palvelimen asennus](palvelimen-asennus.md).

**Lähtötilanne:** palvelimella on Docker. Cloudflare-tili, domain ja Zero Trustin ilmainen taso on otettu käyttöön ([ohje](ideas/paikallinen-agenttifarmi.md#cloudflare-mitä-tarvitaan)). Agenttien paketit ja imaget on rakennettu.

```mermaid
sequenceDiagram
    actor O as Ylläpitäjä
    participant F as agent-factory
    participant T as Terraform
    participant CF as Cloudflare
    participant H as Palvelin (Docker)
    O->>F: farm render farm.yaml
    F-->>O: compose, cloudflare/, systemd/, portaali
    O->>T: terraform apply (CLOUDFLARE_API_TOKEN)
    T->>CF: tunneli, DNS, Access-sovellukset ja -sääntö
    T-->>O: tunnel_token
    O->>H: .env + docker compose up -d
    H->>CF: cloudflared avaa tunnelin ulospäin
    O->>F: farm check (ja systemd-ajastin tunnin välein)
    F-->>O: verified, portaali päivitetty
```

1. Tee asennukselle oma yksityinen repo (esim. `homelab-infra`) ja kopioi siihen [examples/farm.example.yaml](../examples/farm.example.yaml) nimellä `farm.yaml`. Täytä domain, Cloudflaren tunnisteet, sallitut sähköpostit ja agentit.
2. Renderöi ja luo Cloudflaren puoli:

   ```bash
   agent-factory farm render farm.yaml --out farm/
   cd farm/cloudflare && export CLOUDFLARE_API_TOKEN=... && terraform init && terraform apply && cd ..
   ```

3. Täytä salaisuudet ja käynnistä:

   ```bash
   cp .env.example .env && chmod 600 .env   # TUNNEL_TOKEN: terraform -chdir=cloudflare output -raw tunnel_token
   docker compose up -d
   set -a; . ./.env; set +a; agent-factory farm check .
   ```

4. Ota ajastettu tarkistus käyttöön ([ohje](../packages/agent-factory/README.md#agenttifarmi)).
5. Avaa `https://agents.<domain>`: Cloudflare pyytää kirjautumaan, ja portaali näyttää agentit tiloineen.
6. Kutsu agenttia komentoriviltä:

   ```bash
   cloudflared access login https://hr.<domain>
   cloudflared access curl https://hr.<domain>/run -H "Authorization: Bearer $AGENT_TOKEN_HR_NEUVOJA" \
     -d '{"task": "Mitkä ovat ydintyöajat?"}'
   ```

**Lopputulos:** agentit saman domainin alla, jokainen osoite kirjautumisen takana, portaali ajan tasalla tunnin välein.

**Mitä versionhallintaan:** `farm.yaml` ja renderöity hakemisto ilman `.env`-tiedostoa, `registry/`- ja `portal/`-hakemistoja ja Terraformin tilaa (renderöity `.gitignore` hoitaa tämän). Terraformin tila sisältää tunnelin tokenin: varmuuskopioi se erikseen.

Päätös: [ADR 0014](adr/0014-agenttifarmi-cloudflaren-takana.md).

---

## KT8: Pilveen: Google Cloud Run

**Tavoite:** sama image pilveen niin, että vain nimetyt tunnistetut käyttäjät pääsevät siihen.

**Lähtötilanne:** Google Cloud -projekti, Artifact Registry, Terraform. Image on pushattu rekisteriin.

1. Pushaa image ja tee attestaatio **pushauksen jälkeen**, jotta rekisteritiiviste on sen aiheena (järjestys: rakenna → pushaa → attestoi → ota käyttöön).
2. Vie tunnukset Secret Manageriin (arvo ei kulje Terraformin kautta).
3. Renderöi ja ota käyttöön:

   ```bash
   agent-factory deploy dist/hr-neuvoja --target cloudrun --out deploy/hr-neuvoja-cr \
     --project PROJEKTI --region europe-north1 --image REKISTERI/hr-neuvoja@sha256:... \
     --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY --invoker group:hr-tiimi@example.com
   cd deploy/hr-neuvoja-cr && terraform init && terraform apply
   AGENT_TOKEN=$(gcloud auth print-identity-token) agent-factory smoke . --url $(terraform output -raw url)
   ```

**Lopputulos:** palvelu, jota voivat kutsua vain nimetyt ryhmät, oma palvelutili, salaisuudet Secret Managerista ja image tiivisteellä.

Päätös: [ADR 0013](adr/0013-pilvikohde-rekisteri-ja-allekirjoitus.md).

---

## KT9: Laatuportti CI:ssä

**Tavoite:** jokainen muutos testataan automaattisesti, ja oikeuksien laajennus pysähtyy katselmointiin.

```mermaid
flowchart LR
    pr[Pull request] --> diff[spec diff<br/>muutosvahti]
    pr --> lint[lint]
    pr --> test[agent-suite test<br/>valvontatestit]
    test --> build[factory build + image]
    build --> ctest[test --target http<br/>konttia vasten]
    ctest --> sign[sbom + attest]
    diff -->|WIDENING| stop{{Katselmointi}}
```

Vaiheet ovat ilmaisia ja deterministisiä, koska valvontatestit eivät kutsu mallia. Käytöstestit oikealla mallilla kannattaa ajaa harvemmin (esim. ennen julkaisua tai yöllä tallennuksen kanssa), koska ne maksavat ja niiden tulos vaihtelee.

Repon oma työnkulku on esimerkkinä: [.github/workflows/ci.yml](../.github/workflows/ci.yml). Se rakentaa imaget, allekirjoittaa ne kertakäyttöisellä avaimella, ottaa ne käyttöön Composella ja farmina, ja validoi Terraform-moduulit.

---

## KT10: Ajossa olevan agentin valvonta ja poikkeamat

**Tavoite:** huomata, jos ajossa oleva agentti ei enää vastaa sitä, mitä testattiin ja julkaistiin.

| Poikkeama | Miten näkyy | Mitä tehdään |
|---|---|---|
| Ajossa eri paketti kuin julkaistiin | `FAIL runs bundle ..., but ... was built and tested` | Selvitä, kuka vaihtoi imagen. Ota julkaistu image uudelleen käyttöön. |
| Testitila päällä | `FAIL test mode is ON` | Poista `AGENT_TEST_MODE` ja käynnistä uudelleen. Testitila paljastaa työkalulistan ja sallii mallin korvaamisen. |
| Token ei ole pakollinen | `answers without a token although one is required` | Aseta `AGENT_TOKEN` agentille. |
| Väärä malli | `runs model ..., expected ...` | Korjaa `AGENT_MODEL`, tai tee uusi käyttöönotto uudella mallilla ja testaa se ensin (KT3). |
| Agentti ei vastaa | `cannot reach ...` | `docker compose ps` ja `docker compose logs <agentti>`. |
| Farmin tunneli alhaalla | Selain näyttää Cloudflaren virheen 1033 | `docker compose logs cloudflared`; tarkista `TUNNEL_TOKEN`. |

```bash
agent-factory smoke deploy/hr-neuvoja          # yksittäinen agentti
agent-factory farm check farm/                 # farmi: kaikki agentit, rekisteri ja portaali
agent-factory registry list --registry registry/
```

Farmissa ajastin tekee tarkistuksen tunnin välein, ja portaali näyttää viimeisimmän tuloksen syineen. Hälytys epäonnistuneesta tarkistuksesta puuttuu vielä: seuraa portaalia tai ajastimen lokia (`journalctl --user -u agent-farm-<nimi>-check`).

---

## Suunnitellut käyttötapaukset

Nämä on kuvattu, mutta niitä ei ole vielä toteutettu. Tausta: [paikallinen agenttifarmi](ideas/paikallinen-agenttifarmi.md#käyttötapaukset).

### Skillikokoelman laatutestaus

Ulkoisen skillikokoelman (esim. oma julkinen skill-repo) laadun mittaus. Test suite käyttää skillejä syötteenä: testattavan skillin polku annetaan ajossa, eikä agent-suite riipu testattavasta reposta.

```mermaid
flowchart LR
    skill[SKILL.md] --> trig[Laukeaminen:<br/>oikeissa kehotteissa, ei muissa]
    skill --> tasks[Tehtävät usealla mallilla:<br/>compare]
    skill --> sec[Injektio ja spoof<br/>skillin syötteillä]
    trig --> report[Laaturaportti +<br/>korjausehdotukset]
    tasks --> report
    sec --> report
```

### Agentti kutsuu agenttia

Orkestroija on tavallinen agentti, jonka työkaluja ovat farmin muut agentit. Jokainen aliagentti pysyy omana, erikseen testattuna ja policyn rajaamana, ja `spec diff` näkee, jos orkestroija saa uuden aliagentin. Valmiita moniagenttikehyksiä ei oteta ajoympäristöksi ([ADR 0014](adr/0014-agenttifarmi-cloudflaren-takana.md)).

```mermaid
flowchart LR
    user[Käyttäjä] --> orch[Orkestroija-agentti<br/>oma spec ja testit]
    orch -->|työkalukutsu,<br/>valvonta| a1[Agentti A]
    orch -->|työkalukutsu,<br/>valvonta| a2[Agentti B]
```

### Portfoliodemo alusta loppuun

Yksi esimerkki läpi koko ketjun julkisilla aineistoilla: governance-dokumentti → policy → spec tarpeesta → build → testit → mallivertailu → allekirjoitettu julkaisu → farmi → portaali. Tuotoksena lyhyt video ja kirjoitus. Agentit pysyvät kirjautumisen takana; julkisesti näytetään korkeintaan vain luettava portaalinäkymä.
