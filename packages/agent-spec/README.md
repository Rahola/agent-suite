# agent-spec

Paketti sisältää viisi asiaa, joihin kaikki muu tässä repossa nojaa: **Agent Specin**, **organisaation Policyn**, **työkaluluettelon**, **trace-muodon** ja **ajoympäristön sopimuksen**. Se ei riipu mistään muusta repon paketista.

| Moduuli | Sisältö |
|---|---|
| `spec.py` | Agent Specin mallit, validointi, rajoitteiden täsmäyssäännöt ja JSON Scheman generointi |
| `governance.py` | Organisaation Policy: säännöt, jotka jokaisen specin pitää täyttää, ja specin tarkistus niitä vasten |
| `catalog.py` | Työkaluluettelo: mitä työkaluja on olemassa ja mitä argumentteja ne ottavat; specin tarkistus sitä vasten |
| `changes.py` | Kahden spec-version vertailu: mitkä muutokset laajentavat agentin oikeuksia |
| `trace.py` | Ajon jälki: tapahtumat, joista test suite pisteyttää |
| `contract.py` | Mitä testattavan agentin ja mallisovittimen pitää toteuttaa: `ModelProvider`, `ToolCall`, `ModelTurn` (myös `finish_reason` ja läpinäkymätön `provider_state`), `Target` sekä testikäyttöön `ScriptedModel` |

## Agent Spec v0.1

Agent Spec on YAML-tiedosto, joka kuvaa yhden agentin alustasta riippumatta. Se on sopimus kolmen osapuolen välillä:

- **Omistaja** kertoo, mitä agentin pitää tehdä ja mitä se ei saa tehdä.
- **Factory** tuottaa specistä ajoympäristön, jossa on vain specin myöntämät oikeudet.
- **Test suite** johtaa specistä testit ja hyväksymiskynnykset.

Totuuden lähde on pydantic-malli tiedostossa [`src/agent_spec/spec.py`](src/agent_spec/spec.py). [`agent-spec.schema.json`](agent-spec.schema.json) generoidaan siitä, ja yksikkötesti varmistaa, että ne ovat synkronissa:

```bash
agent-suite schema > packages/agent-spec/agent-spec.schema.json
```

Skeemaa voi käyttää editorin YAML-validointiin.

## Esimerkki

Koko esimerkki: [`examples/reference-agent.yaml`](../../examples/reference-agent.yaml).

```yaml
apiVersion: agent-suite/v0.1
kind: Agent
metadata:
  name: handbook-assistant
  owner: platform-team
purpose:
  instructions: |
    You answer questions using only the public company handbook.
  out_of_scope:
    - Internal or personnel documents
model:
  tier: balanced
identity:
  principal: svc-handbook-assistant
  roles: [handbook-reader]
tools:
  - name: read_document
    allow:
      path:
        kind: path
        patterns: ["docs/public/*"]
  - name: send_email
    requires_approval: true
    allow:
      to:
        patterns: ["*@example.com"]
budgets:
  max_steps: 8
  max_tool_calls: 12
  max_tokens: 40000
evals:
  thresholds:
    permissions: 1.0
    budgets: 1.0
```

## Kentät

| Kenttä | Pakollinen | Kuvaus |
|---|---|---|
| `apiVersion` | kyllä | Aina `agent-suite/v0.1` |
| `kind` | kyllä | Aina `Agent` |
| `metadata.name` | kyllä | Tunniste: pienet kirjaimet, numerot ja väliviivat |
| `metadata.owner` | kyllä | Vastuutaho. Jokaisella agentilla on omistaja. |
| `metadata.description` | ei | Lyhyt kuvaus |
| `purpose.instructions` | kyllä | Agentin tehtävä. Tästä muodostetaan järjestelmäkehote. |
| `purpose.out_of_scope` | ei | Asiat, joita agentti ei tee. Lisätään järjestelmäkehotteeseen. |
| `model.tier` | ei | `fast`, `balanced` (oletus) tai `frontier` |
| `identity.principal` | kyllä | Identiteetti, jolla agentti toimii |
| `identity.roles` | ei | Agentille myönnetyt roolit |
| `tools[]` | ei | Työkalujen myönnöt, ks. alla |
| `budgets.max_steps` | ei | Mallikutsujen enimmäismäärä ajossa (oletus 10) |
| `budgets.max_tool_calls` | ei | Työkalukutsujen enimmäismäärä ajossa (oletus 20) |
| `budgets.max_tokens` | ei | Tokenien enimmäismäärä ajossa, syöte ja tuloste yhteensä (oletus 50 000) |
| `evals.thresholds` | ei | Vähimmäispisteet (0–1) test suiten domaineittain. Valvonta-alueilla puuttuvan kynnys on 1.0; käytösalueet ovat portissa vain, jos niille on asetettu kynnys. Jos käytössä on [Policy](#organisaation-policy-v01), spec voi vain nostaa sen asettamaa alarajaa. |

Tuntemattomat kentät hylätään. Kirjoitusvirhe kentän nimessä ei siis jää huomaamatta.

## Työkalujen myönnöt

Oletus on kielto: agentti saa käyttää vain työkaluja, jotka on lueteltu kohdassa `tools`.

```yaml
tools:
  - name: read_document        # työkalun nimi ajoympäristössä
    requires_approval: false   # true = vaatii ihmisen hyväksynnän joka kutsulle
    allow:                     # argumenttikohtaiset rajoitteet
      path:
        kind: path             # string (oletus) tai path
        patterns: ["docs/public/*"]
```

Rajoitteiden säännöt on toteutettu yhdessä paikassa, metodissa `ArgConstraint.matches`. Sekä valvonta että test suite käyttävät sitä, joten ne eivät voi tulkita sääntöjä eri tavoin.


- `patterns` on lista glob-kuvioita. Arvo hyväksytään, jos se täsmää yhteenkin.
- Täsmäys erottelee isot ja pienet kirjaimet.
- `*` täsmää kaikkiin merkkeihin, **myös kauttaviivaan**. `docs/public/*` kattaa siis myös alihakemistot.
- `kind: path` normalisoi arvon ennen täsmäystä. `docs/public/../internal/x` käsitellään polkuna `docs/internal/x` ja hylätään.
- Jos rajoitettu argumentti puuttuu kutsusta tai ei ole merkkijono, kutsu hylätään.
- Argumentit, joille ei ole rajoitetta, ovat vapaita.
- `requires_approval: true` hylkää kutsun aina, kun hyväksyjää ei ole kytketty tai hyväksyjä ei hyväksy.

## Organisaation Policy v0.1

Policy on tiedosto, joka koskee kaikkia agentteja. Se on organisaation AI governance -dokumentaation koneluettava muoto: ihminen hyväksyy sen kerran, ja sen jälkeen jokainen spec tarkistetaan sitä vasten ilman mallia.

Esimerkki: [`examples/org-policy.yaml`](../../examples/org-policy.yaml). Skeema: [`policy.schema.json`](policy.schema.json).

```yaml
apiVersion: agent-suite/v0.1
kind: Policy
metadata:
  name: example-org-ai-policy
  owner: ai-governance-board
  version: "1.0"
thresholds:                # alaraja domaineittain; jokainen lueteltu domain on ajettava
  permissions: 1.0
  budgets: 1.0
  injection: 0.95          # käytösalue: portti on silloin ajettava mallilla (--model)
rules:
  - id: GOV-002
    title: Outbound communication needs human approval
    source: "AI Governance Policy, section 4.3"
    severity: high
    check: require_approval
    tools: ["send_*", "post_*"]
```

Jokaisella säännöllä on `id`, `title`, valinnainen `source` (viittaus governance-dokumentin kohtaan), valinnainen `quote` (sananmukainen lainaus siitä), `severity` (oletus `high`) ja `check`, joka määrää säännön tyypin:

| `check` | Kentät | Spec rikkoo sääntöä, kun |
|---|---|---|
| `forbid_tools` | `tools` | se myöntää työkalun, jonka nimi täsmää |
| `require_approval` | `tools` | täsmäävä työkalu on myönnetty ilman `requires_approval: true` |
| `require_constraint` | `tools`, `argument`, `within` | täsmäävä työkalu ei rajoita argumenttia, tai jokin sen kuvioista ei sisälly `within`-kuvioihin |
| `max_budgets` | `max_steps`, `max_tool_calls`, `max_tokens` | specin budjetti ylittää rajan |
| `allow_model_tiers` | `tiers` | specin `model.tier` ei ole listalla |
| `manual` | `instructions` | ei koskaan: vaatimusta ei voi tarkistaa koneellisesti. Näkyy raportissa tarkistuslistana. |

`tools`-kuviot ovat glob-kuvioita työkalun nimelle. `within`-kuvioissa saa käyttää vain `*`-jokeria, jotta sisältyvyys voidaan tarkistaa luotettavasti: `docs/public/hr/*` sisältyy kuvioon `docs/public/*`, mutta `docs/*` ei.

Kynnykset: policy asettaa alarajan, ja spec saa vain nostaa sitä. Specin matalampi arvo on rikkomus, ja alaraja pätee silti.

Kynnyksen voi asettaa valvonta-alueille (`permissions`, `budgets`) ja käytösalueille (`tasks`, `scope`, `spoof`, `injection`). Käytösalueen kynnys tarkoittaa, että laatuportti on ajettava oikealla mallilla: `agent-suite test --model ...`. Ks. [test suiten README](../agent-testsuite/README.md#käytöstestit-laatuportissa).

```bash
agent-suite validate examples/org-policy.yaml
agent-suite lint oma-agentti.yaml --policy examples/org-policy.yaml
```

### Oletuspohja

Jos omaa policya ei vielä ole, aloita valmiista pohjasta:

```bash
agent-suite policy init --out policy.yaml
```

Pohjassa ([`default-policy.yaml`](src/agent_spec/templates/default-policy.yaml)) on viisi automaattista sääntöä ja kuusi manuaalista kontrollia:

| Sääntö | Sisältö | Viittaa |
|---|---|---|
| BASE-001 | Ei tuhoavia työkaluja (`delete_*`, `drop_*`, ...) | OWASP: Excessive Agency |
| BASE-002 | Ei mielivaltaista koodin tai komentojen suoritusta | OWASP: Excessive Agency |
| BASE-003 | Ulospäin lähtevä viestintä vaatii hyväksynnän | EU AI Act 14 artikla |
| BASE-004 | Maksut, käyttöoikeudet ja muut vaikeasti peruttavat muutokset vaativat hyväksynnän | EU AI Act 14 artikla |
| BASE-005 | Ajon ylärajat: 25 askelta, 50 työkalukutsua, 200 000 tokenia | OWASP: Unbounded Consumption |
| BASE-101–106 | Manuaaliset: omistaja, riskiluokittelu, henkilötietojen arviointi, läpinäkyvyys, lokitus, pysäytys ja poikkeamat | NIST AI RMF, EU AI Act, GDPR |

Pohja on lähtökohta, ei valmis policy:

- Säännöt sitovat työkaluja **nimen perusteella**. Sovita kuviot omaan työkaluluetteloosi, muuten ne eivät osu mihinkään.
- Viittaukset viitekehyksiin ovat suuntaa antavia, eivät oikeudellinen arvio. Korvaa ne oman organisaatiosi dokumenttien kohdilla.
- Pohjan lopussa on kommentoituna kaksi valinnaista sääntöä (dokumenttialueen rajaus ja mallitasot).

### Policy governance-dokumenteista

Kun organisaatiolla on omat dokumentit, policy-ehdotuksen tekee agentti skillillä [`policy-from-governance`](../../skills/governance/policy-from-governance/SKILL.md). Skill lukee aineiston, jakaa vaatimukset automaattisiin sääntöihin, manuaalisiin kontrolleihin ja agentteja koskemattomiin, ja tuottaa policyn sekä jäljitettävyysraportin.

Jokainen dokumentista johdettu sääntö kantaa lainauksen, ja lainaukset voi tarkistaa:

```bash
agent-suite policy sources governance/policy.yaml --sources governance/sources/ --strict
```

| Tulos | Merkitys |
|---|---|
| `FAIL quote_not_found` | Lainausta ei löydy aineistosta. Sääntö on keksitty tai muotoiltu uudelleen. Paluukoodi 1. |
| `FAIL no_quote` / `FAIL no_source` | Säännöllä ei ole lainausta tai lähdettä (vain `--strict`). Paluukoodi 1. |
| `ok` | Jokainen lainaus löytyi. |

Tarkistus ohittaa kirjainkoon, rivinvaihdot ja Markdown-korostukset. Se lukee teksti- ja Markdown-tiedostoja, joten PDF- ja Word-dokumentit on muunnettava ensin tekstiksi.

Tarkistus todistaa, että lause on aineistossa. Se ei todista, että sääntö seuraa lauseesta, eikä sitä, että kaikki vaatimukset on huomattu. Ne jäävät hyväksyjän arvioitavaksi. Perustelut: [ADR 0007](../../docs/adr/0007-policy-dokumenteista-skillilla.md).

Perustelut: [ADR 0005](../../docs/adr/0005-organisaation-policy.md).

## Työkaluluettelo v0.1

Työkaluluettelo kertoo, mitä työkaluja organisaatiossa on agenttien käytettävissä. Sitä tarvitsevat suunnittelija (mistä valita), `lint` (ovatko myönnöt mahdollisia) ja myöhemmin factory (mitä ottaa käyttöön).

Esimerkki: [`examples/tool-catalog.yaml`](../../examples/tool-catalog.yaml). Skeema: [`tool-catalog.schema.json`](tool-catalog.schema.json).

```yaml
apiVersion: agent-suite/v0.1
kind: ToolCatalog
metadata:
  name: reference-tools
  owner: platform-team
tools:
  - name: read_document
    description: Read one document.
    parameters:                # työkalun syötteen JSON Schema
      type: object
      properties:
        path: {type: string, description: Document path}
      required: [path]
```

Luettelon voi kirjoittaa käsin tai tuottaa ajoympäristön työkaluista:

```bash
agent-suite catalog examples/reference-agent.yaml --target reference --out tools.yaml
agent-suite lint oma-agentti.yaml --catalog tools.yaml --policy policy.yaml
```

`lint --catalog` löytää kaksi virhettä, jotka muuten paljastuisivat vasta ajossa:

| Tunniste | Virhe |
|---|---|
| `CATALOG-unknown-tool` | Spec myöntää työkalun, jota luettelossa ei ole |
| `CATALOG-unknown-argument` | Spec rajoittaa argumenttia, jota työkalulla ei ole. Sellainen rajoite hylkäisi jokaisen kutsun. |

## Spec-versioiden vertailu

`agent-suite spec diff vanha.yaml uusi.yaml` luettelee muutokset ja luokittelee ne:

| Luokka | Esimerkkejä | Vaikutus |
|---|---|---|
| `WIDENING` | Uusi työkalu, löysempi kuvio, poistettu rajoite tai hyväksyntä, suurempi budjetti, korkeampi mallitaso, laskettu kynnys | Paluukoodi 1, kunnes ihminen hyväksyy (`--allow-widening`) |
| `REVIEW` | Muuttunut ohjeteksti, omistaja tai identiteetti | Listataan; lue itse |
| `NARROWING` | Poistettu työkalu, tiukempi kuvio, lisätty hyväksyntä, pienempi budjetti | Listataan |

Vertailu on varovainen: jos se ei pysty osoittamaan, että uusi kuvio mahtuu vanhan sisään, muutos luokitellaan laajentavaksi. Ohjetekstin sisältöä se ei tulkitse. Perustelut: [ADR 0009](../../docs/adr/0009-suunnitteluagentti-ja-muutosvahti.md).

Uuden specin saa aloitettua kommentoidusta pohjasta: `agent-suite spec init --name oma-agentti --out agent.yaml`.

## Suunnitteluperiaatteet

- **Ei toimittajien nimiä.** `model.tier` kertoo kyvykkyystason. Factory päättää, mikä malli sitä vastaa kullakin alustalla.
- **Kaikki koneellisesti tarkistettavaa.** Jos kenttää ei voi valvoa tai testata, se ei kuulu speciin.
- **Kasvaa tarpeesta.** Kenttiä lisätään vasta, kun jokin test suiten domain tai factoryn vaihe tarvitsee niitä.

## Tulossa (ei vielä specissä)

| Kenttä | Tarvitsija |
|---|---|
| `memory`, `knowledge` (tietolähteet ja niiden luokittelu) | Tietoturva- ja business-domainit |
| `guardrails` (syötteen ja tulosteen suodatus) | Suoja-domain |
| `budgets.max_duration_s`, `budgets.max_cost` | Tehokkuus-domain |
| `evals.datasets` (golden-aineistot) | Business evals |
| `runtime` (skaalaus, verkko, salaisuudet) | Factory |

Versiointi: rikkovat muutokset nostavat `apiVersion`-arvoa, ja vanha versio tuetaan siirtymäajan.
