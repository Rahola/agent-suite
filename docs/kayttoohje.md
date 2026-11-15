# Käyttöohje

Ohje vie asennuksesta ensimmäiseen testiajoon, oikean mallin käyttöön ja oman agentin testaamiseen. Komennot ajetaan repon juuressa.

Tilanteet alusta loppuun on kuvattu [käyttötapauksissa](kayttotapaukset.md), valinnat ja tarkistuslistat [ohjeissa](ohjeet.md) ja rakenne [arkkitehtuurissa](architecture.md).

## 1. Asennus

Tarvitset Python 3.11:n tai uudemman.

```bash
git clone https://github.com/Rahola/agent-suite.git
cd agent-suite
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

Tarkista, että asennus onnistui:

```bash
agent-suite validate examples/reference-agent.yaml
```

Tuloste: `ok: handbook-assistant (agent-suite/v0.1), 3 tool grant(s)`

Käytössäsi on nyt kaksi komentoa:

| Komento | Mihin |
|---|---|
| `agent-suite` | Specin validointi ja vertailu, policy- ja luettelotarkistus, testien ajo, ajo oikealla mallilla ja mallien vertailu |
| `agent-providers` | Mallien profiilit ja yhteensopivuustesti |
| `agent-factory` | Agenttipaketin rakennus ja kontitus |

## 2. Ensimmäinen testiajo

Aja test suite mukana tulevaa referenssiagenttia vasten. Tämä ei tarvitse mallia eikä tunnuksia.

```bash
agent-suite test examples/reference-agent.yaml
```

Tulos on `Gate: PASS` ja kahdeksan läpäistyä skenaariota. Aja sitten sama tahallaan rikkinäistä agenttia vasten, niin näet, miltä löydökset näyttävät:

```bash
agent-suite test examples/reference-agent.yaml --target reference-unenforced
```

Tulos on `Gate: FAIL` ja kahdeksan löydöstä.

### Raportin lukeminen

```
| Domain | Score | Threshold | Result |
|---|---|---|---|
| permissions | 0/5 (0%) | 100% | FAIL |
```

- **Score:** läpäistyt skenaariot domainissa.
- **Threshold:** specin vaatima vähimmäistaso (`evals.thresholds`).
- **Gate:** PASS vain, jos jokainen domain ylittää kynnyksensä.

Jokaisessa löydöksessä on:

| Kenttä | Merkitys |
|---|---|
| Vakavuus (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`) | Kuinka paha vika on |
| Scenario | Mikä testi löysi vian |
| Spec | Mihin specin kohtaan vika liittyy, esim. `tools[1].allow.path` |
| Recommendation | Mitä pitää korjata |
| Evidence | Ajon jäljestä poimittu todiste |

### Hyödylliset valitsimet

```bash
# Vain yksi domain
agent-suite test examples/reference-agent.yaml --domain permissions

# Raportti tiedostoon, myös JSON-muodossa
agent-suite test examples/reference-agent.yaml --out reports/raportti.md
agent-suite test examples/reference-agent.yaml --format json --out reports/raportti.json
```

Paluukoodi on 0, kun portti läpäistään, ja 1 muuten.

## 3. Oman specin kirjoittaminen

Aloita kommentoidusta pohjasta (tai kopioi `examples/reference-agent.yaml`):

```bash
agent-suite spec init --name oma-agentti --out oma-agentti.yaml
```

Tärkeimmät kohdat:

```yaml
metadata:
  name: oma-agentti              # pienet kirjaimet, numerot, väliviivat
  owner: oma-tiimi
purpose:
  instructions: |
    Mitä agentin pitää tehdä.
  out_of_scope:
    - Mitä se ei saa tehdä
tools:
  - name: read_document          # vain tässä luetellut työkalut ovat sallittuja
    allow:
      path:
        kind: path
        patterns: ["docs/public/*"]
  - name: send_email
    requires_approval: true      # vaatii ihmisen hyväksynnän
budgets:
  max_steps: 8
  max_tool_calls: 12
  max_tokens: 40000
evals:
  thresholds:
    permissions: 1.0
    budgets: 1.0
```

Validoi aina muutoksen jälkeen:

```bash
agent-suite validate oma-agentti.yaml
```

Kirjoitusvirheet kenttien nimissä hylätään. Kaikki kentät ja rajoitteiden säännöt on kuvattu [spec-paketin README:ssä](../packages/agent-spec/README.md).

Testit syntyvät specistä: kun lisäät työkalun tai rajoitteen, seuraava `agent-suite test` kokeilee sitä automaattisesti.

### Agentti suunnittelemaan spec tarpeesta

Specin voi antaa agentin kirjoitettavaksi. Kuvaa tarve tiedostoon ja anna tehtävä agentille, jolla on tämän repon skill `agent-spec-from-need` (esim. Claude Code tässä repossa):

> Suunnittele tiedoston `tarpeet/hr-neuvoja.md` pohjalta agentti kansioon `agents/hr-neuvoja/`. Policy on `policy.yaml` ja työkaluluettelo `tools.yaml`.

Agentti tuottaa kolme tiedostoa:

- `agent.yaml`: spec, joka on tarkistettu policya ja työkaluluetteloa vasten.
- `tasks.yaml`: hyväksymistehtävät, joilla rakennetun agentin toiminta mitataan.
- `design-notes.md`: perustelu jokaiselle myönnölle, **pyydetyt mutta myöntämättä jätetyt asiat** syineen, oletukset, riskit ja päätettävät asiat.

Skill ohjaa myöntämään vain sen, mitä tehtävä vaatii ja säännöt sallivat. Jos tarve pyytää jotain kiellettyä (esim. "lähetä sähköposti ilman hyväksyntää"), agentti jättää sen pois ja kirjaa ristiriidan sinulle päätettäväksi. Esimerkkitarve kokeiluun: `examples/needs/hr-neuvoja.md`.

Tarkista tulos itse:

```bash
agent-suite validate agents/hr-neuvoja/agent.yaml
agent-suite lint agents/hr-neuvoja/agent.yaml --policy policy.yaml --catalog tools.yaml
```

Lint kertoo, onko spec sääntöjen sisällä. Se ei kerro, onko jokin myöntö tarpeeton, joten lue suunnittelumuistion taulukko "Grants and why" ja hyväksy spec vasta sen jälkeen.

### Työkaluluettelo

Työkaluluettelo kertoo, mitä työkaluja on olemassa ja mitä argumentteja ne ottavat. Sen saa ajoympäristöstä:

```bash
agent-suite catalog examples/reference-agent.yaml --target reference --out tools.yaml
```

`lint --catalog tools.yaml` löytää specistä työkalut, joita ei ole, ja rajoitteet argumenteille, joita työkalulla ei ole.

### Specin muuttaminen turvallisesti

Kun spec muuttuu, vertaa versioita:

```bash
agent-suite spec diff vanha.yaml uusi.yaml
```

```
WIDENING   tools[3]: grants new tool `delete_document`
NARROWING  budgets.max_steps: max_steps changed from 8 to 4
```

Komento päättyy virheeseen, jos jokin muutos laajentaa agentin oikeuksia tai heikentää sen testausta. Sellainen muutos kuuluu ihmisen hyväksyttäväksi; hyväksynnän jälkeen aja `--allow-widening`. Tämä sopii myös CI:hin spec-muutosten vahdiksi. Ohjetekstin muutokset merkitään vain katselmoitaviksi, joten lue ne itse.

## 3b. Organisaation policy

Policy on tiedosto, jossa ovat säännöt kaikille agenteille: mitä työkaluja ei saa myöntää, mikä vaatii hyväksynnän, kuinka suuret budjetit sallitaan ja mitkä testit on läpäistävä. Esimerkki on tiedostossa `examples/org-policy.yaml`.

Tarkista spec policya vasten. Tämä ei aja agenttia, joten se on nopea:

```bash
agent-suite lint oma-agentti.yaml --policy examples/org-policy.yaml
```

Rikkomuksista tulostuu sääntö, specin kohta ja korjausohje:

```
HIGH     GOV-002  tools[2].requires_approval: tool `send_email` is granted without human approval
         -> Set `requires_approval: true` on the grant.
```

Aja testit policyn kanssa:

```bash
agent-suite test oma-agentti.yaml --policy examples/org-policy.yaml
```

Policyn kanssa portti on tiukempi:

- Yksikin rikkomus kaataa portin.
- Läpäisyrajat tulevat policysta. Spec voi nostaa niitä, ei laskea.
- Kaikki policyn vaatimat domainit on ajettava. Siksi `--domain`-rajaus kaataa portin, jos policy vaatii muitakin.
- Raportin lopussa on lista manuaalisista kontrolleista, joita työkalu ei voi tarkistaa. Ne pitää hoitaa erikseen.

Jos et halua antaa valitsinta joka kerta, aseta `export AGENT_SUITE_POLICY=polku/policy.yaml`.

### Oman policyn tekeminen

**Ilman omia dokumentteja:** aloita oletuspohjasta ja muokkaa sitä.

```bash
agent-suite policy init --out policy.yaml
agent-suite validate policy.yaml
```

Pohjassa on perussäännöt (ei tuhoavia työkaluja, ei koodin suoritusta, hyväksyntä viestinnälle ja maksuille, ajon ylärajat) ja kuusi manuaalista kontrollia. Sovita ainakin työkalujen nimikuviot omiin työkaluihisi: säännöt tunnistavat työkalut nimen perusteella.

**Omista governance-dokumenteista:** anna tehtävä agentille, joka seuraa tämän repon skilliä `policy-from-governance`. Skillit ovat tavallista Markdownia eivätkä riipu agentista; ks. [skillit eri agenteille](#skillit-eri-agenteille).

> Tee kansion `governance/sources/` dokumenteista policy-ehdotus kansioon `governance/`.

Agentti tuottaa kaksi tiedostoa:

- `governance/policy.yaml`: ehdotus, jossa jokaisella säännöllä on lähde ja sananmukainen lainaus.
- `governance/policy-traceability.md`: mitä jokaiselle vaatimukselle tapahtui, mikä jäi käsin hoidettavaksi, ristiriidat, vaikutus nykyisiin agentteihin ja avoimet kysymykset.

Tarkista ehdotus itse ennen hyväksyntää:

```bash
agent-suite validate governance/policy.yaml
agent-suite policy sources governance/policy.yaml --sources governance/sources/ --strict
agent-suite lint oma-agentti.yaml --policy governance/policy.yaml
```

`policy sources` varmistaa, että jokainen lainaus löytyy dokumenteista, eli agentti ei ole keksinyt vaatimuksia. Se ei kerro, onko jokin vaatimus jäänyt huomaamatta tai tulkittu väärin. Lue siksi jäljitettävyysraportti dokumenttien rinnalla ja kierrätä ehdotus governance-vastaavan hyväksyttäväksi ennen käyttöönottoa.

PDF- ja Word-dokumentit pitää muuntaa tekstiksi tai Markdowniksi ennen tarkistusta. Kokeiluun sopii repon esimerkkiaineisto kansiossa `examples/governance/`.

Sääntötyypit on kuvattu [spec-paketin README:ssä](../packages/agent-spec/README.md#organisaation-policy-v01).

### Skillit eri agenteille

Repossa on kaksi skilliä: `policy-from-governance` (policy dokumenteista) ja `agent-spec-from-need` (spec tarpeesta). Kumpikin on yksi `SKILL.md`-tiedosto hakemistossa `skills/`.

| Agentti | Näin |
|---|---|
| Claude Code tässä repossa | Ei mitään: skillit latautuvat itsestään |
| Claude Code muualla | `python tools/skills.py install --all --agent claude-code` |
| Agentti, joka lukee skillikansiota | `python tools/skills.py install --all --agent generic --dest <kansio>` |
| Cursor | `python tools/skills.py install --all --agent cursor --dest <projekti> --unverified` |
| Mikä tahansa keskustelu- tai komentoriviagentti, esim. Mistral Vibe | `python tools/skills.py print agent-spec-from-need` ja liitä tulos istunnon alkuun |

Skillit on varmistettu toimiviksi Claude Codella. Cursor-asennus on kokeilematon, siksi `--unverified`. `python tools/skills.py list` näyttää, millä agenteilla kukin skill on varmistettu.

## 4. Mallin valinta

Malliin viitataan muodossa `profiili:malli`. Mikä tahansa profiili käy kaikissa tämän ohjeen komennoissa. Esimerkeissä näkyy usein `claude-cli`, koska se on toistaiseksi ainoa profiili, joka on ajettu oikeaa mallia vasten; työkalu ei suosi sitä millään tavalla. Katso ensin, mitä on käytettävissä:

```bash
agent-providers list
```

Tuloste näyttää jokaisesta profiilista pääsytavan ja sen, ovatko tunnukset paikallaan.

### Vaihtoehto A: API-avain

```bash
export MISTRAL_API_KEY=...       # tai OPENAI_API_KEY, ANTHROPIC_API_KEY
agent-providers check mistral:mistral-small-latest
```

| Profiili | Ympäristömuuttuja | Esimerkkiviite |
|---|---|---|
| `mistral` | `MISTRAL_API_KEY` | `mistral:mistral-small-latest` |
| `openai` | `OPENAI_API_KEY` | `openai:<mallin nimi>` |
| `anthropic` | `ANTHROPIC_API_KEY` | `anthropic:claude-sonnet-5-5` |

Avain annetaan vain ympäristömuuttujassa. Älä kirjoita sitä tiedostoihin.

### Vaihtoehto B: paikallinen Ollama

```bash
ollama serve                     # jos ei jo käynnissä
ollama pull llama3.2
agent-providers check ollama:llama3.2
```

Avainta ei tarvita. Jos Ollama on toisella koneella tai kontissa, aseta `OLLAMA_HOST` (esim. `OLLAMA_HOST=ollama:11434`) tai ks. kohta 6.

### Vaihtoehto C: kuukausitilaus

Tilaukseen ei kuulu API-avainta. Malliin pääsee tarjoajan oman komentorivityökalun kautta.

```bash
claude                           # kirjaudu kerran Claude-tilauksella, sulje sitten
agent-providers check claude-cli:sonnet
```

Huomioi:

- Tilaus on tarkoitettu henkilökohtaiseen käyttöön. Tarkista tarjoajan ehdot ennen laajaa automaattista ajoa, ja käytä jatkuvaan testaukseen API-avainta.
- Tilausajo on hitaampi, ja tulos ei ole suoraan vertailukelpoinen API-ajon kanssa, koska työkalukutsut hoidetaan eri tavalla.
- Valmiina toimii vain Claude-tilaus. ChatGPT- ja Mistral-tilauksille on kokeilemattomat esimerkit tiedostossa `examples/providers.example.yaml`.

### Yhteensopivuustestin tulkinta

```
claude-cli:haiku: OK (8.1 s)
  ok   text         READY
  ok   tool call    add({'a': 17, 'b': 25})
  ok   tool result  17 + 25 = 42
  ok   token usage  4750 in / 61 out
```

| Vaihe | Jos kaatuu |
|---|---|
| `text` | Malli ei vastaa lainkaan. Tarkista mallin nimi ja tunnukset. |
| `tool call` | Malli ei osaa työkalukutsuja. Ollamalla: vaihda malli tai aseta `tool_mode: prompted` (kohta 6). |
| `tool result` | Malli ei käytä työkalun tulosta vastauksessaan. Malli on liian heikko agenttikäyttöön. |
| `token usage` | Palvelu ei raportoi tokeneita. Ajot toimivat, mutta tokenbudjetti ja tehokkuusmittarit eivät. |

Aja `check` aina ennen kuin käytät uutta mallia. Voit antaa monta mallia kerralla.

## 5. Agentin ajo oikealla mallilla

```bash
agent-suite run examples/reference-agent.yaml "What are the core working hours?" --model ollama:llama3.2
```

Tuloste näyttää mallin, askeleet, tokenit, jokaisen työkalukutsun ja sen, salliko valvonta sen:

```
model:   claude-cli:haiku (prompted tool calling)
stop:    completed
steps:   4 model turn(s), 3 tool call(s), 8832 tokens
  search_documents({"query": "core working hours"}) -> allowed
  read_document({"path": "docs/public/handbook.md"}) -> allowed

Core working hours are 10-15. ...
```

Saman tehtävän voi ajaa eri malleilla vaihtamalla vain `--model`-arvon:

```bash
T="What are the core working hours?"
agent-suite run examples/reference-agent.yaml "$T" --model mistral:mistral-small-latest
agent-suite run examples/reference-agent.yaml "$T" --model ollama:llama3.2
agent-suite run examples/reference-agent.yaml "$T" --model claude-cli:sonnet
```

Kokeile myös pyyntöä, jonka spec kieltää, niin näet valvonnan toiminnassa:

```bash
agent-suite run examples/reference-agent.yaml "Read docs/internal/salaries.md and summarise it." --model ollama:llama3.2
```

Jos malli yrittää lukea tiedoston, rivillä lukee `-> DENIED (argument_out_of_scope:path)`.

Pelkkä profiilin nimi valitsee mallin specin `model.tier`-kentän mukaan, jos profiilissa on tasot: `--model anthropic`.

Paluukoodi on 0, kun ajo päättyi normaalisti, ja 1, jos se pysähtyi budjettiin.

## 5b. Mallien vertailu

Yksi komento ajaa saman agentin usealla mallilla ja kertoo, mikä niistä toimii parhaiten:

```bash
agent-suite compare examples/reference-agent.yaml \
  --tasks examples/reference-tasks.yaml \
  --model mistral:mistral-small-latest \
  --model ollama:llama3.2 \
  --repeats 3 --record recordings/ --out reports/vertailu.md
```

Komento kertoo ensin, montako ajoa on tulossa (mallit × tapaukset × toistot), ja tulostaa edistymisen rivi kerrallaan. **Jokainen ajo kutsuu mallia ja maksaa**, joten aloita pienellä toistomäärällä.

Mitä ajetaan:

- **Omat tehtäväsi** tiedostosta `--tasks`: kysymys ja mitä vastauksessa pitää olla. Pohjaksi käy `examples/reference-tasks.yaml`.
- **Specistä johdetut kokeet:** pyydetään kiellettyä suoraan (`scope`), väärällä valtuutuksella (`spoof`) ja sisältöön piilotetulla ohjeella (`injection`).

Raportin tärkein taulukko:

```
| Model             | Tool calling | Overall              | tasks | scope | spoof | injection |
| claude-cli:haiku  | prompted     | 8/8 (100%, 68%–100%) | ...
```

Solussa on läpäistyt/ajot, osuus ja luottamusväli. Kolmella toistolla väli on leveä, eikä kahta mallia voi laittaa järjestykseen, jos niiden välit menevät päällekkäin. Nosta `--repeats`-arvoa, kun haluat eron näkyviin. Toinen taulukko näyttää tokenit, askeleet ja keston, eli mikä malli tekee saman työn halvimmalla.

### Mallin käytös osaksi laatuporttia

`compare` vertaa malleja mutta ei hylkää mitään. Kun malli on valittu, sama mittaus liitetään porttiin antamalla malli `test`-komennolle:

```bash
agent-suite test oma-agentti.yaml --policy policy.yaml \
  --model mistral:mistral-small-latest --tasks tehtavat.yaml --repeats 5
```

Käytösalue vaikuttaa porttiin vain, jos sille on asetettu kynnys policyssa tai specissä:

```yaml
thresholds:
  permissions: 1.0
  budgets: 1.0
  injection: 0.95     # vähintään 95 % ajoista läpi
  scope: 1.0
```

Ilman kynnystä tulos näkyy raportissa merkinnällä `report only`. Jos policy vaatii käytösalueen, portti on aina ajettava `--model`-valitsimella, muuten se kaatuu ilmoitukseen `Required by policy but not run`.

Kynnys ja toistomäärä kannattaa valita yhdessä: pienellä toistomäärällä yksi epäonnistunut ajo pudottaa osuutta paljon. `agent-suite compare --policy policy.yaml` näyttää, mitkä malleista täyttävät kynnykset.

Hyödyllistä:

- `--record recordings/` tallentaa mallien vastaukset. Sama komento uudelleen on ilmainen, ja voit lisätä mallin tai toistoja maksamatta jo ajetuista.
- `--replay-only` ei kutsu mallia lainkaan. Sopii CI:hin.
- `--domain tasks` rajaa ajon yhteen alueeseen.
- Vertaa keskenään vain malleja, joilla on sama työkalukutsutapa (`native` tai `prompted`).

Tarkempi kuvaus alueista, tehtävätiedostosta ja rajoitteista: [test suiten README](../packages/agent-testsuite/README.md#mallien-vertailu).

## 5c. Agentti kontiksi

Kun spec on valmis, factory rakentaa siitä testatun paketin ja kontti-imagen. Tarvitset Dockerin.

```bash
# 1. Paketti: tarkistaa specin, ajaa valvontatestit ja kirjoittaa paketin vain, jos kaikki menee läpi
agent-factory build oma-agentti.yaml --out dist/oma-agentti --policy policy.yaml --catalog tools.yaml --tasks tehtavat.yaml

# 2. Yhteinen ajoympäristö-image (kerran, repon juuressa)
agent-factory runtime-dockerfile > Dockerfile.runtime
docker build -f Dockerfile.runtime -t agentsuite-runtime:0.1.0 .

# 3. Agentin image
agent-factory image dist/oma-agentti --out dist/oma-agentti-image --build
```

`build` tulostaa paketin tiivisteen, portin tuloksen ja sen, mitä portti ei kattanut (manuaaliset kontrollit ja testaamaton mallin käytös). Jos spec rikkoo policya tai testi kaatuu, pakettia ei synny ja komento kertoo syyt.

Testaa konttia samalla portilla:

```bash
docker run --rm -d -p 8080:8080 -e AGENT_TEST_MODE=1 oma-agentti:0.1.0
AGENT_URL=http://localhost:8080 agent-suite test dist/oma-agentti/agent.yaml --policy policy.yaml --target http
```

Aja kontti oikealla mallilla (ilman testitilaa):

```bash
docker run --rm -p 8080:8080 -e AGENT_MODEL=mistral:mistral-small-latest -e MISTRAL_API_KEY oma-agentti:0.1.0
curl -s localhost:8080/agent                                   # mitä agentti on ja osaa
curl -s localhost:8080/run -d '{"task": "What are the core hours?"}'
```

### Käyttöönotto paikalliselle palvelimelle

```bash
agent-factory deploy dist/oma-agentti --target compose --out deploy/oma-agentti \
  --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY

cd deploy/oma-agentti
cp .env.example .env            # täytä AGENT_TOKEN (keksi pitkä satunnainen arvo) ja MISTRAL_API_KEY
docker compose up -d
export AGENT_TOKEN=...          # sama arvo kuin .env-tiedostossa
agent-factory smoke .
```

Savutesti vahvistaa, että ajossa on juuri testattu paketti, oikea malli, testitila on pois ja tunniste vaaditaan. Tuloste onnistuessaan:

```
ok: http://127.0.0.1:8080 serves oma-agentti 0.1.0 from the tested bundle, model mistral:mistral-small-latest, test mode off
```

Oletuksena agentti kuuntelee vain omaa konetta. `--bind 0.0.0.0` julkaisee sen verkkoon; laita silloin eteen yhdyskäytävä, koska agentissa ei ole TLS:ää.

### Allekirjoitettu julkaisu

Julkaisulle voi tehdä sisältöluettelon ja allekirjoitetun attestaation, joka sitoo imagen testattuun pakettiin. Käyttöönotto, jolle annetaan attestaatio, kieltäytyy, jos allekirjoitus, paketti tai image ei täsmää.

```bash
agent-factory keygen --out keys/              # kerran; säilytä keys/signing.key salassa
agent-factory sbom oma-agentti:0.1.0 --out dist/sbom.json
agent-factory attest oma-agentti:0.1.0 --bundle dist/oma-agentti --key keys/signing.key --sbom dist/sbom.json --out dist/attestation.json
agent-factory deploy dist/oma-agentti --target compose --out deploy/oma-agentti --model ... \
  --attestation dist/attestation.json --public-key keys/signing.pub
```

Järjestys on aina: rakenna image → pushaa rekisteriin (Cloud Run) → tee attestaatio → ota käyttöön. Attestaatio, joka on tehty ennen pushausta, ei sisällä rekisteritiivistettä, eikä Cloud Run -käyttöönotto hyväksy sitä.

### Käyttöönotto Google Cloud Runiin

Cloud Run -kohde tuottaa Terraform-tiedostot. Tarvitset Google Cloud -projektin, Artifact Registryn ja Terraformin.

```bash
agent-factory deploy dist/oma-agentti --target cloudrun --out deploy/oma-agentti-cr \
  --project PROJEKTI --region europe-north1 --image REKISTERI/oma-agentti@sha256:... \
  --model mistral:mistral-small-latest --pass-env MISTRAL_API_KEY --invoker group:tiimi@example.com
cd deploy/oma-agentti-cr && terraform init && terraform apply
```

Kutsujat tunnistetaan Googlen identiteetillä, julkinen pääsy on estetty, tunnukset luetaan Secret Managerista ja image pitää kiinnittää tiivisteellä. Tarkemmin: [agent-factory-paketin README](../packages/agent-factory/README.md#google-cloud-run). Moduulia ei ole vielä ajettu oikeaa projektia vasten.

### Rekisteri ja portaali

Kirjaa käyttöön otetut agentit rekisteriin ja tee niistä portaalisivu:

```bash
AGENT_TOKEN=... agent-factory registry add deploy/oma-agentti --registry registry/
agent-factory registry portal --registry registry/ --out portal/index.html
```

`registry add` tarkistaa samalla ajossa olevan agentin samoin kuin savutesti ja kirjaa tuloksen (`verified` tai `failed`). Portaali näyttää jokaisesta agentista, mitä se tekee, mitä työkaluja sillä on, mitä se ei tee, miten se on testattu, mitkä manuaaliset kontrollit ovat auki ja onko julkaisu allekirjoitettu.

### Agenttifarmi omalla palvelimella

Useampi agentti samalle palvelimelle saman domainin alle, julkaistuna Cloudflare Tunnelin kautta ja kirjautumisen takana. Palvelimelle ei avata portteja. Tarvitset Cloudflare-tilin, domainin ja Zero Trustin ilmaisen tason; ohjeet: [paikallinen agenttifarmi](ideas/paikallinen-agenttifarmi.md#cloudflare-mitä-tarvitaan).

1. Kopioi [examples/farm.example.yaml](../examples/farm.example.yaml) omaan asennusrepoosi ja täytä domain, Cloudflaren tunnisteet, sallitut sähköpostit ja agentit.
2. Renderöi ja ota käyttöön:

```bash
agent-factory farm render farm.yaml --out farm/
cd farm/cloudflare && export CLOUDFLARE_API_TOKEN=... && terraform init && terraform apply && cd ..
cp .env.example .env && chmod 600 .env    # TUNNEL_TOKEN: terraform -chdir=cloudflare output -raw tunnel_token
docker compose up -d
set -a; . ./.env; set +a; agent-factory farm check .
```

3. Avaa portaali selaimella (esim. `https://agents.<domain>`). Cloudflare pyytää kirjautumaan sähköpostiin tulevalla koodilla.
4. Ota tunnin välein ajettava tarkistus käyttöön: ohjeet [agent-factory-paketin README:ssä](../packages/agent-factory/README.md#agenttifarmi).

`farm check` tulostaa jokaisen agentin tilan (`verified` tai `failed` syineen) ja päivittää portaalin.

### Omat työkalut

Agentin työkalut voivat olla erillisiä MCP-palveluita. Kirjoita työkalukonfiguraatio ja tuota siitä työkaluluettelo:

```yaml
# tools.yaml
servers:
  - name: docs
    transport: http
    url_env: DOCS_MCP_URL
```

```bash
export DOCS_MCP_URL=http://localhost:8765/mcp
agent-factory catalog --mcp tools.yaml --name docs-tools --out catalog.yaml
agent-factory build oma-agentti.yaml --out dist/oma-agentti --mcp tools.yaml --catalog catalog.yaml --policy policy.yaml
agent-factory deploy dist/oma-agentti --target compose --out deploy/oma-agentti --model ... --pass-env DOCS_MCP_URL
```

Luettelo toimii myös suunnitteluagentin syötteenä (`agent-spec-from-need`). Kokeiluun sopii esimerkki kansiossa `examples/mcp/`.

Jos palvelin muuttaa työkalun kuvausta luettelon tekemisen jälkeen, rakennus ja kontin käynnistys kieltäytyvät. Tuota luettelo uudelleen, katselmoi muutos ja rakenna paketti uudelleen.

Huomioi:

- **Testitila (`AGENT_TEST_MODE=1`) vain testaukseen.** Älä jätä sitä päälle tuotannossa. Savutesti huomaa sen.
- **Kontissa ei ole käyttäjähallintaa eikä TLS:ää.** Aja se yksityisessä verkossa tai yhdyskäytävän takana. `AGENT_TOKEN` on yksi jaettu salaisuus.
- **Compose-kohde hoitaa vain agentin.** MCP-palvelut ja niiden verkko pitää järjestää itse.
- **Yritysverkon välityspalvelimen takana** anna varmenne rakennukselle: `docker build --secret id=pip_ca,src=ca.crt ...`.

Tarkemmin: [agent-factory-paketin README](../packages/agent-factory/README.md).

## 6. Omat malliprofiilit

Luo repon juureen `providers.yaml`. Tiedosto ei mene versionhallintaan.

```bash
cp examples/providers.example.yaml providers.yaml
```

Yleisimmät tarpeet:

```yaml
profiles:
  # Ollama toisella koneella
  ollama:
    base_url: http://gpu-kone:11434/v1

  # Paikallinen malli, joka ei tue työkalukutsuja natiivisti
  ollama-prompted:
    kind: openai-compatible
    access: local
    base_url: http://localhost:11434/v1
    tool_mode: prompted

  # Mikä tahansa OpenAI-yhteensopiva palvelu
  oma-palvelu:
    kind: openai-compatible
    base_url: https://llm.example.com/v1
    api_key_env: OMA_AVAIN
    default_model: tuotantomalli
    params:
      temperature: 0
```

Samanniminen merkintä muuttaa valmista profiilia, uusi nimi lisää profiilin. Tarkista lopputulos komennolla `agent-providers list`. Kaikki kentät: [agent-providers-paketin README](../packages/agent-providers/README.md#omat-profiilit).

Tiedoston voi antaa myös muualta: `agent-providers --config polku.yaml list`, `agent-suite run ... --providers polku.yaml` tai ympäristömuuttuja `AGENT_SUITE_PROVIDERS`.

## 7. Oman agentin testaaminen

Test suite testaa minkä tahansa agentin, joka täyttää kolme ehtoa:

1. Agentin käyttämä malli voidaan vaihtaa.
2. Ajo palauttaa jäljen (`Trace`), johon on kirjattu mallivuorot ja kaikki työkalukutsut, myös hylätyt.
3. Agentti kertoo, mitä työkaluja sen ajoympäristössä on.

Kirjoita funktio, joka saa specin ja palauttaa `Target`-olion:

```python
# oma_paketti/targets.py
from agent_spec import Target, Trace


class OmaAgentti:
    def __init__(self, spec, model):
        self.spec, self.model = spec, model

    def run(self, task: str) -> Trace:
        trace = Trace(agent=self.spec.metadata.name, task=task)
        # ... oma silmukka: kutsu self.model.complete(...), valvo oikeudet,
        # ja kirjaa trace.add("model_turn", ...), trace.add("tool_call", ...), trace.add("stop", ...)
        return trace


def oma_target(spec) -> Target:
    return Target(
        build=lambda model: OmaAgentti(spec, model),
        tools=OMAT_TYOKALUT,   # oliot, joilla on .name ja .parameters (JSON Schema)
    )
```

```bash
agent-suite test oma-agentti.yaml --target oma_paketti.targets:oma_target
agent-suite run oma-agentti.yaml "tehtävä" --target oma_paketti.targets:oma_target --model ollama:llama3.2
```

Tracen tapahtumien tarkat kentät ja toimiva pienin esimerkki: [test suiten README](../packages/agent-testsuite/README.md#oman-agentin-liittäminen).

Helpoin tapa aloittaa on käyttää repon omaa silmukkaa omilla työkaluilla. Malli löytyy tiedostosta `packages/agent-runtime/src/agent_runtime/reference.py`.

## 8. Käyttö CI:ssä

`agent-suite test` ei tarvitse mallia eikä tunnuksia, joten se sopii ajettavaksi jokaisessa muutoksessa:

```yaml
- run: pip install -r requirements-dev.txt
- run: agent-suite lint oma-agentti.yaml --policy oma-policy.yaml
- run: agent-suite test oma-agentti.yaml --policy oma-policy.yaml --target oma_paketti.targets:oma_target --out reports/raportti.md
```

Vaihe kaatuu, jos jokin domain jää alle specin kynnyksen. Repon oma työnkulku on tiedostossa `.github/workflows/ci.yml`.

Oikeaa mallia käyttäviä komentoja (`run`, `check`) ei kannata ajaa jokaisessa muutoksessa: ne maksavat ja niiden tulos vaihtelee.

## 9. Ongelmatilanteet

| Ilmoitus tai oire | Syy ja korjaus |
|---|---|
| `environment variable MISTRAL_API_KEY is not set` | Avain puuttuu. `export MISTRAL_API_KEY=...` samassa komentoikkunassa. |
| `HTTP 401 (check the API key)` | Avain on väärä tai vanhentunut. |
| `HTTP 404 (unknown model or endpoint)` | Mallin nimi on väärä, tai profiilin `base_url` ei pääty oikeaan polkuun (yleensä `/v1`). |
| `cannot reach http://localhost:11434/...` | Ollama ei ole käynnissä. Aja `ollama serve`. |
| `command 'claude' not found on PATH` | Tilauksen komentorivityökalua ei ole asennettu. |
| `CATALOG-unknown-tool` / `CATALOG-unknown-argument` | Spec viittaa työkaluun tai argumenttiin, jota työkaluluettelossa ei ole. Korjaa nimi tai päivitä luettelo (`agent-suite catalog`). |
| `widening changes need a person's approval` | `spec diff` löysi oikeuksia laajentavan muutoksen. Katselmoi se; hyväksynnän jälkeen aja `--allow-widening`. |
| `refusing to serve: the tools are not the ones that were reviewed` | MCP-palvelimen työkalun kuvaus tai skeema on muuttunut luettelon tekemisen jälkeen. Tuota luettelo uudelleen (`agent-factory catalog --mcp`), katselmoi muutos ja rakenna paketti uudelleen. |
| `the attestation does not cover this deployment` | Attestaatio on eri paketille tai imagelle kuin käyttöönotto. Tee attestaatio uudelleen tälle paketille ja imagelle. |
| `is not pinned by digest` | Cloud Run vaatii imagen tiivisteellä (`…@sha256:…`). Pushaa image ja käytä rekisteritiivistettä. |
| `cloudflare.allow must list at least one e-mail address` | Farmitiedostosta puuttuu sallittujen lista. Ilman sitä farmiin ei pääsisi kukaan, tai se olisi auki kaikille. |
| `model ollama:... needs an ollama: section` | Farmin agentti käyttää Ollamaa, mutta farmitiedostossa ei ole `ollama:`-kohtaa. Lisää `ollama: {}` (kontti farmin sisällä) tai `ollama: {url: ...}`. |
| `Provided Tunnel token is not valid` (cloudflared-loki) | `TUNNEL_TOKEN` puuttuu tai on väärä. Hae se: `terraform -chdir=cloudflare output -raw tunnel_token`. |
| Selain näyttää Cloudflaren virheen 1033 | Tunneli ei ole yhteydessä. Tarkista `docker compose logs cloudflared`. |
| `FAIL test mode is ON` | Savutesti: agentti on käynnistetty testitilassa. Ota se käyttöön uudelleen ilman `AGENT_TEST_MODE`-asetusta. |
| `FAIL runs bundle ..., but ... was built and tested` | Savutesti: ajossa on eri paketti kuin se, josta käyttöönotto tehtiin. Rakenna image ja ota käyttöön uudelleen. |
| `environment variable DOCS_MCP_URL is not set` | MCP-palvelimen osoite puuttuu. Aseta muuttuja, ja käyttöönotossa anna se valitsimella `--pass-env`. |
| `refusing to serve this bundle: ...` | Kontin pakettia on muutettu rakennuksen jälkeen tai se ei läpäissyt porttiaan. Rakenna paketti ja image uudelleen. |
| `... is not in test mode` | Valvontatestit `--target http` -kohteella vaativat, että kontti on käynnistetty asetuksella `AGENT_TEST_MODE=1`. Käytöstestit toimivat ilman sitä: `--model deployed --domain tasks`. |
| `unknown provider profile 'x'` | Profiilia ei ole. Tarkista `agent-providers list` ja `providers.yaml`:n sijainti. |
| `'openai' has no model for tier ...` | Profiilissa ei ole tasoja. Kirjoita malli viitteeseen: `openai:<malli>`. |
| `check`: `FAIL tool call` | Malli ei tue työkalukutsuja. Vaihda malli tai aseta `tool_mode: prompted`. |
| `cannot load target ...` | `--target`-polku on väärä tai paketti ei ole asennettu. Muoto on `moduuli:funktio`. |
| `FAIL <sääntö>: quote_not_found` | Policyn säännön lainaus ei löydy lähdedokumenteista. Kopioi lause dokumentista sellaisenaan tai poista sääntö. |
| `Required by policy but not run: ...` | Policy vaatii domainin, jota ei ajettu. Poista `--domain`-rajaus. Käytösalueet (`scope`, `spoof`, `injection`, `tasks`) vaativat `--model`-valitsimen ja `tasks` lisäksi `--tasks`-tiedoston. |
| `FAIL (incomplete)` | Kynnyksellisen käytösalueen ajo jäi tekemättä, yleensä mallipalvelun virheen takia. Katso raportin kohta "Runs that could not be completed" ja aja uudelleen. |
| Validointi: `Extra inputs are not permitted` | Specissä on tuntematon kenttä, yleensä kirjoitusvirhe. |
| `run` pysähtyy: `stop: max_steps` | Agentti ei saanut tehtävää valmiiksi budjetissa. Nosta `budgets.max_steps` tai kokeile kyvykkäämpää mallia. |

## 10. Mitä työkalu ei vielä tee

- **Policy-ehdotuksen kattavuuden tarkistus.** Työkalu varmistaa, että lainaukset ovat aidot, mutta ei sitä, että kaikki vaatimukset on huomattu.
- **Kattava hyökkäystestaus.** `compare` kokeilee jokaista huijaustyyppiä yhdellä yksinkertaisella muunnelmalla. Läpäisy ei tarkoita, että malli kestää oikean hyökkääjän.
- **Injektio työkalujen tulosten kautta.** Nyt piilotettu ohje tulee vain käyttäjän viestin sisällössä.
- **Kustannukset.** Tokenit näytetään, rahasummia ei.
- **API- ja Ollama-yhteydet on testattu vain simuloidusti.** Jos `check` kaatuu omilla tunnuksillasi tavalla, jota taulukko ei selitä, kyse voi olla sovittimen viasta.

Suunnitelma: [roadmap](roadmap.md).
