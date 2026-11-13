# agent-spec

Paketti sisältää kolme asiaa, joihin kaikki muu tässä repossa nojaa: **Agent Specin**, **trace-muodon** ja **ajoympäristön sopimuksen**. Se ei riipu mistään muusta repon paketista.

| Moduuli | Sisältö |
|---|---|
| `spec.py` | Agent Specin mallit, validointi, rajoitteiden täsmäyssäännöt ja JSON Scheman generointi |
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
| `evals.thresholds` | ei | Vähimmäispisteet (0–1) test suiten domaineittain. Puuttuvan domainin kynnys on 1.0. |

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
