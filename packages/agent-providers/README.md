# agent-providers

Mallisovittimet yhden rajapinnan (`agent_spec.ModelProvider`) takana. Sama agenttisilmukka voidaan ajaa eri malleilla vaihtamalla yksi merkkijono, esimerkiksi `mistral:mistral-small-latest` tai `ollama:llama3.2`.

Riippuu vain paketista [`agent-spec`](../agent-spec/README.md).

## Kolme tapaa päästä malliin

| Tapa | Milloin | Valmiit profiilit | Työkalukutsut |
|---|---|---|---|
| **API-avain** | Maksat käytön mukaan tarjoajan rajapinnasta | `anthropic`, `openai`, `mistral` | Natiivit |
| **Paikallinen** | Malli pyörii omalla koneella tai omassa verkossa | `ollama` | Natiivit, tai kehotepohjaiset jos malli ei tue työkaluja |
| **Tilaus** | Sinulla on kuukausitilaus (esim. Claude Pro/Max), ei API-avainta | `claude-cli` | Kehotepohjaiset |

Mallin viite on muotoa `profiili:malli`. Pelkkä `profiili` valitsee mallin specin `model.tier`-kentän perusteella, jos profiilissa on tasot määritelty.

## Pika-aloitus

```bash
# Mitä profiileja on ja ovatko tunnukset paikallaan
agent-providers list

# Elävä yhteensopivuustesti: teksti, työkalukutsu, työkalun tulos, tokenit
agent-providers check mistral:mistral-small-latest ollama:llama3.2 claude-cli:sonnet

# Aja referenssiagentti yhdellä tehtävällä oikealla mallilla
agent-suite run examples/reference-agent.yaml "What are the core hours?" --model ollama:llama3.2
```

Aja `check` aina ennen kuin luotat vertailuun, jossa malli on mukana. Jos malli ei osaa työkalukutsuja, kaikki muut tulokset ovat merkityksettömiä.

## API-avain

Avain luetaan ympäristömuuttujasta. Sitä ei kirjoiteta mihinkään tiedostoon.

| Profiili | Ympäristömuuttuja | Huomioita |
|---|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` | Käyttää virallista Anthropic-SDK:ta. Myös `ant auth login` -profiili kelpaa. |
| `openai` | `OPENAI_API_KEY` | Anna malli aina itse: `openai:<malli>` |
| `mistral` | `MISTRAL_API_KEY` | La Plateformen avain |

```bash
export MISTRAL_API_KEY=...
agent-providers check mistral:mistral-small-latest
```

`openai` ja `mistral` käyttävät samaa sovitinta (OpenAI-yhteensopiva Chat Completions). Sama sovitin toimii useimmille muillekin tarjoajille ja yhdyskäytäville, kun lisäät profiilin omalla `base_url`-osoitteella.

## Paikallinen Ollama

```bash
ollama serve
ollama pull llama3.2
agent-providers check ollama:llama3.2
```

- Avainta ei tarvita. Oletusosoite on `http://localhost:11434/v1`. Ollaman oma muuttuja `OLLAMA_HOST` (esim. `ollama:11434` tai `http://gpu-kone:11434`) siirtää sen, mikä riittää kontissa ajettavalle agentille. Profiilin `base_url` providers-tiedostossa menee tämän edelle.
- Natiivit työkalukutsut vaativat mallin, joka tukee niitä. Jos `check` kaatuu kohtaan "tool call", aseta profiiliin `tool_mode: prompted`.
- Pienillä paikallisilla malleilla oletuskonteksti voi olla lyhyt, jolloin pitkä keskustelu katkeaa hiljaa. Tarkista mallin asetukset, jos tulokset heikkenevät ajon edetessä.

## Tilaus

Kuukausitilaukset eivät sisällä API-avainta. Tilauksella pääsee malliin tarjoajan oman komentorivityökalun kautta, johon on kirjauduttu tilauksella. Silta ajaa työkalun kerran jokaista mallivuoroa kohden ja käyttää sitä pelkkänä tekstimallina: työkalun omat työkalut kytketään pois komentorivillä, ja agentin työkalukutsut hoidetaan kehotteessa.

```bash
claude            # kirjaudu kerran tilauksella
agent-providers check claude-cli:sonnet
```

Hyvä tietää:

- **Tarkista käyttöehdot.** Tilaukset on tarkoitettu henkilökohtaiseen käyttöön tarjoajan omilla työkaluilla. Laajamittainen automaattinen ajo tilauksella voi olla ehtojen vastaista tai osua käyttörajoihin. Tarjoajan ehdot ratkaisevat, ja ne muuttuvat. Jatkuvaan ja mittavaan testaukseen API-avain on oikea väline.
- **Ympäristön API-avain ohitetaan.** `claude-cli` poistaa `ANTHROPIC_API_KEY`:n aliprosessin ympäristöstä, koska muuten työkalu laskuttaisi avainta eikä tilausta.
- **Hitaampi ja kalliimpi tokeneissa.** Jokainen vuoro käynnistää prosessin ja lähettää koko keskustelun uudelleen.
- **Tulos ei ole suoraan vertailukelpoinen natiivien työkalukutsujen kanssa.** Kehotepohjainen protokolla on eri tehtävä mallille. Raporteissa tila näkyy (`prompted tool calling`).
- **Vain `claude-cli` on kokeiltu oikeasti.** ChatGPT- ja Mistral-tilausten komentorivityökaluille on esimerkkiprofiilit tiedostossa [`examples/providers.example.yaml`](../../examples/providers.example.yaml), mutta niitä ei ole ajettu. Varmista komento työkalun omasta ohjeesta ja aja `check`.

## Omat profiilit

Profiilit luetaan tiedostosta `./providers.yaml`, ympäristömuuttujan `AGENT_SUITE_PROVIDERS` osoittamasta tiedostosta tai valitsimella `--config`. Samanniminen merkintä yhdistetään valmiin profiilin päälle.

```yaml
profiles:
  ollama:                      # muuta valmista profiilia
    base_url: http://gpu-kone:11434/v1
  oma-yhdyskaytava:            # lisää uusi
    kind: openai-compatible
    base_url: https://llm.example.com/v1
    api_key_env: OMA_AVAIN
    default_model: tuotantomalli
    params:
      temperature: 0
```

| Kenttä | Koskee | Kuvaus |
|---|---|---|
| `kind` | kaikki | `anthropic`, `openai-compatible` tai `cli` |
| `access` | kaikki | `api`, `local` tai `subscription`. Näkyy raporteissa. |
| `default_model`, `tiers` | kaikki | Malli, kun viitteessä on pelkkä profiili |
| `tool_mode` | openai-compatible | `native` (oletus) tai `prompted` |
| `timeout_s` | kaikki | Yhden kutsun aikakatkaisu |
| `base_url`, `api_key_env`, `headers` | openai-compatible | Osoite, avaimen ympäristömuuttuja, kiinteät otsakkeet |
| `params` | openai-compatible | Lisäkentät pyyntöön sellaisenaan, esim. `temperature` tai `max_tokens` |
| `max_output_tokens`, `effort` | anthropic | Vastauksen enimmäispituus ja päättelyn taso |
| `refusal_fallback` | anthropic | Ks. alla. Oletus `false`. |
| `command`, `output`, `unset_env` | cli | Komento paikkamerkeillä `{model}`, `{system}`, `{prompt}`; tulosteen muoto (`text` tai `claude-json`); poistettavat ympäristömuuttujat |

Profiiliin ei voi kirjoittaa avainta: tuntemattomat kentät, kuten `api_key`, hylätään.

## Suunnittelupäätökset

- **Ei oletusparametreja OpenAI-yhteensopivalle sovittimelle.** Tarjoajat ovat eri mieltä kenttien nimistä (esim. vastauksen enimmäispituus), joten sovitin ei lähetä mitään, mitä et itse määritä `params`-kentässä.
- **Claude-malleille ei lähetetä lämpötilaa eikä pakotettua työkaluvalintaa.** Uusimmat mallit hylkäävät ne.
- **Kieltäytymisen varamalli on oletuksena pois.** Claude-rajapinta voi ajaa pyynnön toisella mallilla, jos ensimmäinen kieltäytyy. Vertailussa se vääristäisi tuloksen, koska vastaaja ei olisi se malli, jota mitataan. Kieltäytyminen näkyy tracessa (`finish_reason: refusal`). Varamallin saa päälle kentällä `refusal_fallback: true`.
- **Mallin oma tila säilytetään.** Sovitin voi palauttaa vuoron mukana läpinäkymättömän tilan (`provider_state`), jonka silmukka antaa takaisin sellaisenaan. Claude-sovitin käyttää tätä päättelylohkojen palauttamiseen muuttumattomina.
- **Kehotepohjaisen protokollan keskustelu on JSON-rivejä.** Työkalun tulos ei voi sulkea erotinta ja esiintyä toisena roolina.

## Mitä ei ole vielä

- Suoratoisto, kuvat ja muut kuin tekstisyötteet.
- Hinnat ja kustannuslaskenta. Tokenit kirjataan, eurot eivät.
- Vastausten tallennus ja toisto (tulossa vertailun yhteydessä).
- Bedrock, Vertex ja Foundry omina profiilityyppeinään.
