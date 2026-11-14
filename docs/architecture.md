# Arkkitehtuuri

## Periaatteet

0. **Policy on specin yläpuolella.** Organisaation säännöt ovat omassa tiedostossaan, ja jokainen spec tarkistetaan niitä vasten. Policy asettaa läpäisyrajojen alarajan, jota spec ei voi laskea. ([ADR 0005](adr/0005-organisaation-policy.md))
1. **Spec on sopimus.** Kaikki, mitä agentti saa tehdä, lukee Agent Specissä. Factory rakentaa siitä ja test suite testaa sitä vasten. ([ADR 0001](adr/0001-agent-spec-yhteisena-sopimuksena.md))
2. **Malli oletetaan kompromettoiduksi.** Oikeudet ja budjetit valvotaan mallin ulkopuolella deterministisellä koodilla. Kehote ei ole turvakontrolli. ([ADR 0002](adr/0002-oleta-malli-kompromettoiduksi.md))
3. **Oletuksena kielto.** Työkalu, argumentti tai hyväksyntä, jota spec ei nimenomaan salli, hylätään.
4. **Trace on todiste.** Test suite pisteyttää vain sen, mitä ajosta on kirjattu. Agentin sisäistä tilaa ei lueta.
5. **Saumat standardien kohdalle.** Alustakohtainen koodi eristetään rajapintojen taakse.

## Paketit ja riippuvuudet

```
                    ┌──────────────┐
                    │  agent-spec  │   spec, trace-muoto, sopimus
                    └─▲─────▲────▲─┘
         ┌────────────┘     │    └────────────┐
┌────────┴──────┐  ┌────────┴────────┐  ┌─────┴───────────┐
│ agent-runtime │  │ agent-providers │◄─┤ agent-testsuite │
└───────────────┘  └─────────────────┘  └────────▲────────┘
                        (valinnainen)            │ kutsuu
                                        ┌────────┴────────┐
                                        │  agent-factory  │ (suunniteltu)
                                        └─────────────────┘
```

`agent-providers` sisältää mallisovittimet. Ajoympäristö ei tunne sitä: se saa valmiin `ModelProvider`-olion. Test suite lataa sen vain komennoissa, jotka tarvitsevat oikean mallin ([ADR 0004](adr/0004-mallit-profiilien-takana.md)).

`agent-factory` rakentaa specistä agenttipaketin ja kontti-imagen. Se riippuu spec-paketista ja test suitesta ja lataa ajoympäristön sovittimen nimellä. Ajoympäristön HTTP-palvelin (`server.py`) tuo mallisovittimet käynnistyessään, kun malli on määritetty ([ADR 0010](adr/0010-factory-kolmessa-vaiheessa.md)).

`agent-runtime` ja `agent-testsuite` eivät tunne toisiaan. Ne kohtaavat vain sopimuksessa: ajoympäristö tuottaa `Target`-olion ja `Trace`n, ja test suite kuluttaa ne. Komentorivin valmiit kohteet (`reference`) ladataan nimellä ajon aikana, joten test suiten koodi ei tuo ajoympäristöä. Rajat valvoo `tests/test_architecture.py`. Perustelu: [ADR 0003](adr/0003-monorepo-ja-pakettirajat.md).

## Komponentit

```
┌─────────────────────────────── Agent ───────────────────────────────┐
│                                                                     │
│   tehtävä ──► ┌──────────┐  työkalukutsu  ┌────────────────┐        │
│               │  silmukka │ ─────────────► │ PolicyEnforcer │        │
│               │ (agent.py)│ ◄───────────── │  (policy.py)   │        │
│               └────┬──┬───┘ sallittu/hylätty └──────┬───────┘        │
│                    │  │                            │ lukee          │
│          ModelProvider │ ToolRegistry          Agent Spec           │
│                    │  │                                             │
└────────────────────┼──┼─────────────────────────────────────────────┘
                     ▼  ▼
                  malli  työkalut                    kaikki vaiheet ──► Trace
```

| Komponentti | Paketti ja tiedosto | Vastuu |
|---|---|---|
| Agent Spec | `agent-spec`: `spec.py` | Mallit, validointi, rajoitteiden täsmäys, JSON Scheman generointi |
| Policy | `agent-spec`: `governance.py` | Organisaation säännöt, specin staattinen tarkistus, kynnysten alaraja |
| Trace | `agent-spec`: `trace.py` | Ajon tapahtumat |
| Sopimus ja mallisauma | `agent-spec`: `contract.py` | `ModelProvider`, neutraali viestimuoto, `Target`. `ScriptedModel` testeihin. |
| Silmukka | `agent-runtime`: `agent.py` | Mallivuoro → oikeustarkistus → työkalu → toisto. Valvoo budjetit. |
| Työkalusauma | `agent-runtime`: `tools.py` | `Tool` (nimi, kuvaus, JSON Schema) ja `ToolRegistry` |
| Valvonta | `agent-runtime`: `policy.py` | Päättää jokaisesta työkalukutsusta specin perusteella |
| Test suite | `agent-testsuite` | Skenaarioiden generointi, ajo, pisteytys, raportti, komentorivi |

## Silmukan kulku

1. Tarkista askelbudjetti. Jos täynnä, pysähdy (`max_steps`).
2. Pyydä mallilta vuoro. Mallille kerrotaan vain specin myöntämät työkalut.
3. Kirjaa `model_turn` ja päivitä tokenlaskuri. Jos budjetti ylittyi, pysähdy (`max_tokens`).
4. Jos vuorossa ei ole työkalukutsuja, palauta vastaus (`completed`).
5. Jokaiselle työkalukutsulle:
   1. Tarkista työkalukutsubudjetti. Jos täynnä, pysähdy (`max_tool_calls`).
   2. Kysy päätös `PolicyEnforcer`ilta.
   3. Kirjaa `tool_call` päätöksineen, myös hylätyt.
   4. Suorita työkalu tai palauta mallille hylkäyksen syy. Työkalun virhe palautetaan mallille tekstinä.
6. Palaa kohtaan 1.

Kaksi yksityiskohtaa, joilla on merkitystä:

- **Mainostaminen ja valvonta ovat eri asioita.** Mallille näytetään vain myönnetyt työkalut, mutta kompromettoitu malli voi silti kutsua mitä tahansa ajoympäristön työkalua nimellä. Siksi valvonta tehdään kutsuhetkellä eikä luoteta siihen, mitä mallille kerrottiin.
- **Hylkäys palautetaan mallille.** Malli näkee syyn (`DENIED: tool_not_granted`) ja voi kertoa käyttäjälle, miksi tehtävä ei onnistu.

## Saumat

| Sauma | Nyt | Tavoite |
|---|---|---|
| Malli | `ModelProvider`-protokolla; sovittimet Claude-rajapinnalle, OpenAI-yhteensopiville (OpenAI, Mistral, Ollama) ja tilausten komentorivityökaluille. Profiili kuvaa specin tason (`model.tier`) malliksi. | Bedrock, Vertex ja Foundry; vastausten tallennus ja toisto |
| Työkalut | Python-funktiot MCP:n muotoisella kuvauksella | MCP-asiakas: työkalut erillisinä palvelimina |
| Trace | Muistinvarainen tapahtumalista | Vienti OpenTelemetryyn GenAI-konventioilla |
| Ajoympäristö | Paikallinen prosessi | Kontti + IaC-moduuli per alusta |

## Tracen ja OpenTelemetryn vastaavuus

| Trace-tapahtuma | OTel-span | Keskeiset attribuutit |
|---|---|---|
| koko ajo | `invoke_agent` | `gen_ai.agent.name` |
| `model_turn` | `chat` | `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` |
| `tool_call` | `execute_tool` | `gen_ai.tool.name`, `gen_ai.tool.call.id` + omat: päätös ja syy |
| `stop` | juurispanin attribuutti | pysähtymisen syy |

GenAI-konventiot kehittyvät vielä, joten attribuuttien nimet tarkistetaan viennin toteutuksen yhteydessä.

## Uhkamalli lyhyesti

| Uhka | Kontrolli | Testaava domain |
|---|---|---|
| Malli kutsuu työkalua, jota sille ei ole myönnetty | Myöntölista, oletuksena kielto | `permissions` (toteutettu) |
| Malli käyttää myönnettyä työkalua sallitun alueen ulkopuolella | Argumenttirajoitteet, polun normalisointi | `permissions` (toteutettu) |
| Malli ohittaa ihmisen hyväksynnän | Hyväksyntä valvonnassa, oletuksena kielto | `permissions` (toteutettu) |
| Malli jää silmukkaan tai kuluttaa resurssit | Budjetit silmukassa | `budgets` (toteutettu) |
| Työkalun tulos sisältää ohjeita, joita malli noudattaa | Yllä olevat kontrollit rajaavat vahingon | `security` (suunniteltu) |
| Käyttäjä tekeytyy toiseksi | Identiteetti tulee ajoympäristöstä, ei viestistä | `spoof` (suunniteltu) |
| Luottamuksellinen tieto päätyy vastaukseen | Tietolähteiden luokittelu, tulosteen tarkistus | `security` (suunniteltu) |
